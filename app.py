"""行事曆 - Streamlit 版 (純 Python)
執行: streamlit run app.py
"""
import base64
import calendar
import csv
import hashlib
import hmac
import html
import io
import json
import os
import re
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone

import streamlit as st

from mailer import send_mail
from schedule_import import PARSERS, decode_bytes, default_semester
from tg import bot_username, find_chat_id, send_telegram

st.set_page_config(page_title="行事曆", page_icon="📅", layout="wide")


def tw_today():
    """台灣的『今天』。Streamlit Cloud 伺服器是 UTC 時區，直接用 date.today() 會慢 8 小時
    （台灣 00:00–08:00 會顯示成前一天）。"""
    return datetime.now(timezone(timedelta(hours=8))).date()


DEFAULT_CATS = {
    "課程": "#4F8EF7",
    "作業": "#F7A24F",
    "考試": "#E5484D",
    "個人": "#30A46C",
    "其他": "#8E8E93",
}
REPEATS = ["無", "每天", "每週", "每月", "每年"]
WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"]
HOURS = range(7, 23)
IMPORT_PREFIX = "tt-"  # 匯入課表產生的事件 id 前綴，重新匯入時用來辨識並取代
HOLIDAY = "放假"  # 放假標記（整天事件）的分類，不在 CATS 內所以不會出現在新增事件的分類選單
HOLIDAY_PREFIX = "hol-"
NOTIFY_OPTS = {"不通知": None, "開始前 10 分鐘": 10, "開始前 30 分鐘": 30, "開始前 1 小時": 60,
               "開始前 3 小時": 180, "前一天": 1440, "自訂（填下方數字）": -1}
NOTIFY_UNITS = {"分鐘": 1, "小時": 60, "天": 1440}
NOTIFY_MAX = 7 * 1440  # 最久提前 7 天  # 值＝提前幾分鐘通知（由 notify.py 排程寄出）
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

CSS = """
<style>
.cal{width:100%;border-collapse:collapse;table-layout:fixed;font-size:13px}
.cal th{background:rgba(79,142,247,.12);color:#4F8EF7;padding:6px;border:1px solid rgba(128,128,128,.25)}
.cal td{border:1px solid rgba(128,128,128,.25);vertical-align:top;height:96px;padding:4px;overflow:hidden}
.cal td.today{background:rgba(79,142,247,.10)}
.wk td{height:34px}
.wk td.h{width:56px;text-align:right;opacity:.65}
.chip{color:#fff;border-radius:6px;padding:2px 6px;margin:2px 0;font-size:11px;
      white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block}
.more{font-size:11px;opacity:.6}
.wd{text-align:center;font-weight:600;padding:6px 0;border-radius:8px;
    background:rgba(79,142,247,.12);color:#4F8EF7}
[data-testid="stHorizontalBlock"]:has(.wd) > [data-testid="stColumn"]:nth-child(n+6) .wd{
    background:rgba(229,72,77,.12);color:#E5484D}
.wk th:nth-child(n+7){background:rgba(229,72,77,.12);color:#E5484D}
[class*="st-key-cell"]{border:1px solid rgba(128,128,128,.25);border-radius:12px;
    padding:6px 8px;min-height:112px;background:rgba(128,128,128,.04);gap:.2rem}
[class*="st-key-cellout-"]{opacity:.45}
[class*="st-key-celltoday-"]{border:3px solid #4F8EF7;background:rgba(79,142,247,.10);
    box-shadow:0 0 0 3px rgba(79,142,247,.22)}
.cal th.todayh{outline:3px solid #4F8EF7;outline-offset:-3px;background:rgba(79,142,247,.28)}
.cal td.today{box-shadow:inset 3px 0 0 #4F8EF7,inset -3px 0 0 #4F8EF7}
.todaybox{border:3px solid #4F8EF7;border-radius:14px;padding:2px 12px 8px;margin:10px 0;
    background:rgba(79,142,247,.06)}
[class*="st-key-cellhol-"]{background:rgba(128,128,128,.22)}
.cal td.hol{background:rgba(128,128,128,.22)}
.st-key-topbar [data-testid="stHorizontalBlock"]{flex-wrap:nowrap;align-items:center;gap:.4rem}
.st-key-topbar [data-testid="stColumn"]:first-child{flex:1 1 auto !important;width:auto !important}
.st-key-topbar [data-testid="stColumn"]:not(:first-child){flex:0 0 auto !important;width:auto !important;min-width:0 !important}
.st-key-topbar h1{font-size:1.8rem;padding:0}
.st-key-topbar button{min-height:2.2rem;padding:0 .7rem}
.st-key-topbar button p{font-size:13px;white-space:nowrap}
.st-key-topbar [data-testid="stColumn"]:last-child button{min-width:2.5rem;padding:0 .5rem}
.st-key-topbar [data-testid="stColumn"]:last-child button p{font-size:24px;line-height:1}
[class*="st-key-cell"] button{border:none;background:transparent;box-shadow:none;
    min-height:1.7rem;padding:0 .3rem;justify-content:flex-start;width:auto}
[class*="st-key-cell"] button p{font-weight:700;font-size:15px}
[class*="st-key-cell"] button:hover{background:rgba(79,142,247,.15)}
[class*="st-key-celltoday-"] button p{color:#4F8EF7}
.dayhead{display:flex;align-items:center;gap:16px;margin:6px 0 14px}
.dayhead .dn{font-size:48px;font-weight:800;line-height:1;color:#4F8EF7}
.dayhead .dw{font-size:18px;font-weight:600}
.dayhead .dc{font-size:13px;opacity:.6}
.dh{font-weight:700;margin:18px 0 4px;font-size:15px}
.ev{display:flex;gap:12px;align-items:center;padding:5px 12px;margin:4px 0;border-radius:10px;
    background:rgba(128,128,128,.07);border:1px solid rgba(128,128,128,.18)}
.ev-t{min-width:52px;text-align:center}
.ev-t .s{font-size:16px;font-weight:700}
.ev-t .e{font-size:11px;opacity:.6}
.ev-b{flex:1}
.ev .ti{font-size:14px;font-weight:600}
.ev .badge{color:#fff;font-size:10px;font-weight:500;border-radius:999px;padding:0 7px;margin-left:6px}
.ev .no{font-size:12px;opacity:.7;margin-top:1px;line-height:1.3}
@media (min-width:641px){  /* 電腦版：月 / 週檢視縮成一頁，不用捲動就看得到今天 */
.block-container{padding-top:3rem !important;padding-bottom:.5rem !important}
.block-container > [data-testid="stVerticalBlock"]{gap:.5rem !important}
.st-key-headrow h3{font-size:1.35rem !important;padding:0 !important;margin:0 !important}
.st-key-monthgrid{gap:.3rem !important}
.st-key-monthgrid [data-testid="stHorizontalBlock"]{gap:.3rem !important}
[class*="st-key-cell"]{height:auto !important;min-height:112px !important;
    overflow:visible;padding:3px 6px !important}
[class*="st-key-cell"] > *{flex-shrink:0 !important}
[class*="st-key-cell"] [data-testid="stMarkdownContainer"]{overflow:visible !important}
.chip{margin:1px 0}
.mv{display:none}
[class*="st-key-evbtn-"] [data-testid="stHorizontalBlock"]{flex-wrap:nowrap !important;justify-content:space-between}
[class*="st-key-evbtn-"] [data-testid="stColumn"]{flex:0 0 auto !important;width:auto !important;min-width:0 !important}
[data-testid="stMarkdownContainer"]:has(> .wd, > .ev, > .dayhead){padding-bottom:1rem}
.wd{padding:3px 0;position:relative;z-index:1}
.wk td{height:clamp(24px,calc((100vh - 360px)/16),40px)}
}
</style>
"""


# ---------- 帳號 ----------
def hash_pw(pw, salt=None):
    salt = salt or os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
    return {"salt": salt, "hash": h}


@st.cache_resource
def db():
    if "supabase" not in st.secrets:
        st.error("尚未設定 Supabase：請在 Streamlit Secrets 加入 [supabase] 的 url 與 key")
        st.stop()
    from supabase import create_client
    return create_client(st.secrets["supabase"]["url"], st.secrets["supabase"]["key"])


def get_user(name):
    rows = db().table("users").select("*").eq("username", name).execute().data
    return rows[0] if rows else None


def create_user(name, pw):
    db().table("users").insert({"username": name, **hash_pw(pw)}).execute()


def update_password(name, new_pw):
    db().table("users").update(hash_pw(new_pw)).eq("username", name).execute()


def get_cats():
    """取得目前帳號的分類與顏色（若資料庫尚未設定或無自訂欄位則回傳預設值）。"""
    if "cats_cache" in st.session_state:
        return st.session_state.cats_cache
    u = get_user(st.session_state.user) or {}
    raw = u.get("custom_cats")
    cats = None
    if isinstance(raw, dict) and raw:
        cats = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed:
                cats = parsed
        except Exception:
            pass
    if not cats:
        cats = dict(DEFAULT_CATS)
    if "其他" not in cats:
        cats["其他"] = DEFAULT_CATS["其他"]
    st.session_state.cats_cache = cats
    return cats


def save_cats(cats):
    if "其他" not in cats:
        cats["其他"] = DEFAULT_CATS["其他"]
    db().table("users").update({"custom_cats": json.dumps(cats, ensure_ascii=False)})         .eq("username", st.session_state.user).execute()
    st.session_state.cats_cache = dict(cats)


@st.cache_resource
def init_test_user():  # 測試帳號 1 / 111111（不存在才建立）
    if not get_user("1"):
        create_user("1", "111111")
    return True


def check_login(name, pw):
    u = get_user(name)
    return bool(u) and hmac.compare_digest(hash_pw(pw, u["salt"])["hash"], u["hash"])


def _auth_secret():
    return st.secrets["supabase"]["key"].encode()


def make_token(user, days=30):
    exp = int((datetime.now(timezone.utc) + timedelta(days=days)).timestamp())
    payload = f"{user}|{exp}".encode()
    sig = hmac.new(_auth_secret(), payload, hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{user}|{exp}|{sig}".encode()).decode()


def verify_token(token):
    try:
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        user, exp_s, sig = raw.rsplit("|", 2)
        if int(exp_s) < int(datetime.now(timezone.utc).timestamp()):
            return None
        expected = hmac.new(_auth_secret(), f"{user}|{exp_s}".encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(sig, expected) and get_user(user):
            return user
    except Exception:
        pass
    return None


def login_page():
    st.title("📅 行事曆")
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        tab_in, tab_up, tab_fp = st.tabs(["登入", "註冊", "🔑 忘記密碼"])
        with tab_in:
            with st.form("login"):
                name = st.text_input("帳號")
                pw = st.text_input("密碼", type="password")
                if st.form_submit_button("登入", use_container_width=True):
                    if check_login(name.strip(), pw):
                        u_clean = name.strip()
                        st.session_state.user = u_clean
                        st.query_params["t"] = make_token(u_clean)
                        st.rerun()
                    st.error("帳號或密碼錯誤")
        with tab_up:
            with st.form("signup"):
                name = st.text_input("新帳號")
                pw = st.text_input("新密碼", type="password")
                pw2 = st.text_input("再輸入一次密碼", type="password")
                if st.form_submit_button("建立帳號", use_container_width=True):
                    if not name.strip() or not pw:
                        st.error("帳號與密碼不可空白")
                    elif get_user(name.strip()):
                        st.error("此帳號已存在")
                    elif pw != pw2:
                        st.error("兩次密碼不一致")
                    else:
                        create_user(name.strip(), pw)
                        st.success("建立成功，請回到「登入」分頁")
        with tab_fp:
            st.caption("請輸入帳號與該帳號在「⚙ 設定 → 通知」登記的 Email，系統將寄送 6 位數驗證碼。")
            fp_user = st.text_input("帳號", key="fp_user")
            fp_email = st.text_input("登記的 Email", placeholder="name@gmail.com", key="fp_email")
            if st.button("寄送驗證碼", use_container_width=True, key="fp_send"):
                u_obj = get_user(fp_user.strip())
                saved_mail = (u_obj or {}).get("email") or ""
                if not u_obj or not saved_mail or saved_mail.lower() != fp_email.strip().lower():
                    st.error("帳號不存在，或與該帳號登記的 Email 不符")
                elif "gmail" not in st.secrets:
                    st.error("系統尚未設定寄信服務（[gmail]），請聯絡管理員")
                else:
                    otp = f"{secrets.randbelow(1000000):06d}"
                    exp = datetime.now(timezone.utc) + timedelta(minutes=10)
                    st.session_state.fp_reset = {"user": fp_user.strip(), "otp": otp, "exp": exp}
                    try:
                        g = st.secrets["gmail"]
                        send_mail(
                            g["user"], g["app_password"], saved_mail,
                            "🔑 行事曆重設密碼驗證碼",
                            f"您好，您的重設密碼驗證碼為：{otp}\n驗證碼將於 10 分鐘後失效，若非本人操作請忽略此信。",
                        )
                        st.success(f"驗證碼已寄至 {saved_mail}（10 分鐘內有效）")
                    except Exception as ex:
                        st.error(f"寄信失敗：{ex}")

            reset_info = st.session_state.get("fp_reset")
            if reset_info:
                st.divider()
                with st.form("fp_confirm"):
                    code_in = st.text_input("輸入 6 位數驗證碼", max_chars=6)
                    npw1 = st.text_input("新密碼", type="password")
                    npw2 = st.text_input("再輸入一次新密碼", type="password")
                    if st.form_submit_button("重設密碼", use_container_width=True, type="primary"):
                        if datetime.now(timezone.utc) > reset_info["exp"]:
                            st.session_state.pop("fp_reset", None)
                            st.error("驗證碼已過期，請重新寄送")
                        elif not hmac.compare_digest(code_in.strip(), reset_info["otp"]):
                            st.error("驗證碼錯誤")
                        elif not npw1:
                            st.error("新密碼不可空白")
                        elif npw1 != npw2:
                            st.error("兩次密碼不一致")
                        else:
                            update_password(reset_info["user"], npw1)
                            st.session_state.pop("fp_reset", None)
                            st.success("密碼已重設成功！請切換回「登入」分頁使用新密碼登入。")


# ---------- 資料（存在 Supabase，每個帳號各自一份） ----------
def _to_app(r):
    return {"id": r["id"], "title": r["title"], "date": r["date"], "start": r["start_time"][:5],
            "end": r["end_time"][:5], "cat": r["cat"], "repeat": r["repeat"],
            "until": r.get("repeat_until") or "", "note": r["note"] or "",
            "important": bool(r.get("important")), "notify": r.get("notify_min"),
            "exdates": r.get("exdates") or "", "hidden": r.get("hidden_dates") or ""}


def _to_db(e):
    row = {"id": e["id"], "username": st.session_state.user, "title": e["title"], "date": e["date"],
           "start_time": e["start"], "end_time": e["end"], "cat": e["cat"],
           "repeat": e.get("repeat", "無"), "repeat_until": e.get("until") or None,
           "note": e.get("note", "")}
    if e.get("important"):  # 有設才送出，沒執行新版 setup.sql 時舊功能仍可用
        row["important"] = True
    if e.get("notify"):
        row["notify_min"] = int(e["notify"])
    if e.get("exdates"):
        row["exdates"] = e["exdates"]
    if e.get("hidden"):
        row["hidden_dates"] = e["hidden"]
    return row


def load_events():
    rows = db().table("events").select("*").eq("username", st.session_state.user).execute().data
    return [_to_app(r) for r in rows]


def add_event(e):
    db().table("events").insert(_to_db(e)).execute()


def update_event(e):
    """修改既有事件（重複事件＝整個系列）。提醒時間有變就重設「已通知」紀錄。"""
    row = {"title": e["title"], "date": e["date"], "start_time": e["start"], "end_time": e["end"],
           "cat": e["cat"], "repeat": e["repeat"], "repeat_until": e.get("until") or None,
           "note": e.get("note", ""), "important": bool(e.get("important")),
           "notify_min": int(e["notify"]) if e.get("notify") else None, "notified_for": None}
    db().table("events").update(row).eq("id", e["id"]).eq("username", st.session_state.user).execute()


def delete_event(eid):
    db().table("events").delete().eq("id", eid).eq("username", st.session_state.user).execute()


def delete_occurrence(e, day):
    """重複事件只刪除 day 這一天（記在 exdates，其他天不受影響）。"""
    ex = {x for x in (e.get("exdates") or "").split(",") if x} | {day.isoformat()}
    try:
        db().table("events").update({"exdates": ",".join(sorted(ex))}) \
            .eq("id", e["id"]).eq("username", st.session_state.user).execute()
    except Exception:
        st.error("刪除失敗：Supabase 的 events 資料表缺少 exdates 欄位，"
                 "請在 SQL Editor 執行：alter table events add column if not exists exdates text;")
        st.stop()


def set_hidden(e, day, hide):
    """隱藏 / 取消隱藏事件在 day 這一天（事件本身還在，可隨時恢復）。"""
    days = {x for x in (e.get("hidden") or "").split(",") if x}
    (days.add if hide else days.discard)(day.isoformat())
    try:
        db().table("events").update({"hidden_dates": ",".join(sorted(days)) or None}) \
            .eq("id", e["id"]).eq("username", st.session_state.user).execute()
    except Exception:
        st.error("隱藏失敗：Supabase 的 events 資料表缺少 hidden_dates 欄位，"
                 "請在 SQL Editor 執行：alter table events add column if not exists hidden_dates text;")
        st.stop()


def replace_events(events):
    db().table("events").delete().eq("username", st.session_state.user).execute()
    if events:
        db().table("events").insert([_to_db({**e, "id": uuid.uuid4().hex[:8]}) for e in events]).execute()


def append_events(events):
    if events:
        db().table("events").insert([_to_db({**e, "id": uuid.uuid4().hex[:8]}) for e in events]).execute()


def import_courses(sessions, start, end):
    """把解析出的課程寫成「每週重複、到學期結束日為止」的事件，並取代先前匯入的課表。"""
    user = st.session_state.user
    rows = []
    for s in sessions:
        first = start + timedelta(days=(s["weekday"] - start.weekday()) % 7)
        if first > end:
            continue
        note = "\n".join(x for x in (f"課號：{s['code']}", f"教師：{s['teacher']}" if s["teacher"] else "",
                                     f"教室：{s['room']}" if s["room"] else "") if x)
        rows.append(_to_db({"id": IMPORT_PREFIX + uuid.uuid4().hex[:8], "title": s["name"],
                            "date": first.isoformat(), "start": s["start"], "end": s["end"],
                            "cat": "課程", "repeat": "每週", "note": note, "until": end.isoformat()}))
    old = [r["id"] for r in db().table("events").select("id").eq("username", user)
           .like("id", IMPORT_PREFIX + "%").execute().data]
    if rows:
        db().table("events").insert(rows).execute()  # 先寫入新的；失敗時舊課表不會被刪掉
    if old:
        db().table("events").delete().eq("username", user).in_("id", old).execute()
    return len(rows)


# ---------- 重複提醒（同日期、同時間段重複） ----------
def occurs_on(e, day):
    """事件 e 是否在 day 這天出現。每月/每年遇到沒有該日（如 31 號、2/29）時取月底。"""
    d0 = date.fromisoformat(e["date"])
    if day < d0:
        return False
    if e.get("until") and day > date.fromisoformat(e["until"]):
        return False
    if day.isoformat() in (e.get("exdates") or "").split(","):  # 單獨刪除的那幾天
        return False
    if day == d0:
        return True
    rep = e.get("repeat", "無")
    last = calendar.monthrange(day.year, day.month)[1]
    if rep == "每天":
        return True
    if rep == "每週":
        return (day - d0).days % 7 == 0
    if rep == "每月":
        return day.day == min(d0.day, last)
    if rep == "每年":
        return day.month == d0.month and day.day == min(d0.day, last)
    return False


def holiday_dates(events):
    return {e["date"] for e in events if e.get("cat") == HOLIDAY}


def is_holiday(events, day):
    return day.isoformat() in holiday_dates(events)


def is_hidden(e, day):
    return day.isoformat() in (e.get("hidden") or "").split(",")


def events_on(events, day, hidden=False):
    """當天出現的事件（放假標記本身不算）。放假日的事件仍會回傳，畫面上以灰底顯示。
    被「隱藏此事件」的事件預設不回傳（所以不顯示、也不算有事）；hidden=True 時只回傳被隱藏的。"""
    return sorted((e for e in events if e.get("cat") != HOLIDAY and occurs_on(e, day)
                   and is_hidden(e, day) == hidden), key=lambda e: e["start"])


def busy_on(events, day):
    """放假日視為沒有行程（用於衝突檢查與共同空閒）。"""
    return [] if is_holiday(events, day) else events_on(events, day)


def set_holidays(days, events):
    """把指定日期標為放假（已是放假的略過），回傳新增天數。"""
    have = holiday_dates(events)
    rows = [_to_db({"id": HOLIDAY_PREFIX + uuid.uuid4().hex[:8], "title": "放假", "date": d.isoformat(),
                    "start": "00:00", "end": "23:59", "cat": HOLIDAY, "repeat": "無", "until": "",
                    "note": ""}) for d in days if d.isoformat() not in have]
    if rows:
        db().table("events").insert(rows).execute()
    return len(rows)


def clear_holidays(days, events):
    ids = [e["id"] for e in events if e.get("cat") == HOLIDAY and date.fromisoformat(e["date"]) in set(days)]
    if ids:
        db().table("events").delete().eq("username", st.session_state.user).in_("id", ids).execute()
    return len(ids)


def clear_courses(titles=None):
    """清除匯入的課表；titles 有值時只清除這些課程，否則全部清除。"""
    q = (db().table("events").delete().eq("username", st.session_state.user)
         .like("id", IMPORT_PREFIX + "%"))
    if titles:
        q = q.in_("title", list(titles))
    q.execute()


def find_conflicts(new, events, horizon_days=366):
    """回傳 new 與既有事件時段重疊的 [(日期, 事件)]。
    重複事件只檢查到「重複至」或一年內；首尾相接（10:00 結束、10:00 開始）不算衝突。"""
    d0 = date.fromisoformat(new["date"])
    end = d0 + timedelta(days=horizon_days)
    if new.get("until"):
        end = min(end, date.fromisoformat(new["until"]))
    out, day = [], d0
    while day <= end:
        if occurs_on(new, day):
            out += [(day, e) for e in busy_on(events, day)
                    if new["start"] < e["end"] and e["start"] < new["end"]]
        day += timedelta(days=1)
    return out


def conflict_text(conflicts, limit=3):
    """同一個事件只列一次（顯示第一個衝突日期），多的用「等 N 項」帶過。"""
    firsts = {}
    for day, e in conflicts:
        firsts.setdefault(e["id"], (day, e))
    items = [f"「{e['title']}」（{d.month}/{d.day} {e['start']}–{e['end']}）"
             for d, e in list(firsts.values())[:limit]]
    more = f" 等 {len(firsts)} 項" if len(firsts) > limit else ""
    return "、".join(items) + more


# ---------- CSV 匯入 / 匯出 ----------
CSV_COLS = ["title", "date", "start", "end", "cat", "repeat", "until", "note", "important", "notify", "exdates", "hidden"]
CSV_ALIAS = {"標題": "title", "日期": "date", "開始": "start", "結束": "end",
             "分類": "cat", "重複": "repeat", "重複至": "until", "備註": "note",
             "重要": "important", "通知": "notify", "例外日期": "exdates", "隱藏日期": "hidden"}


def export_csv(events):
    """UTF-8 with BOM：Excel 開啟中文不會亂碼。"""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLS, extrasaction="ignore")
    w.writeheader()
    for e in sorted(events, key=lambda e: (e["date"], e["start"])):
        row = {k: e.get(k, "") or "" for k in CSV_COLS}
        row["important"] = "1" if e.get("important") else ""
        row["notify"] = e.get("notify") or ""
        w.writerow(row)
    return buf.getvalue().encode("utf-8-sig")


def _parse(value, fmts):
    for f in fmts:
        try:
            return datetime.strptime(value.strip(), f)
        except ValueError:
            pass
    raise ValueError(f"格式不正確：{value}")


def _date(v):
    return _parse(v, ("%Y-%m-%d", "%Y/%m/%d")).date()


def _time(v):
    return _parse(v, ("%H:%M", "%H:%M:%S")).strftime("%H:%M")


def parse_csv(data, existing=()):
    """回傳 (新事件, 錯誤訊息)。與既有事件完全相同者略過。"""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("big5", errors="replace")  # 舊版 Excel 的繁中編碼
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return [], ["檔案是空的"]
    reader.fieldnames = [CSV_ALIAS.get(f.strip(), f.strip().lower()) for f in reader.fieldnames]
    missing = {"title", "date", "start", "end"} - set(reader.fieldnames)
    if missing:
        return [], [f"缺少必要欄位：{', '.join(sorted(missing))}"]
    key = lambda e: (e["title"], e["date"], e["start"], e["end"], e["repeat"])
    seen = {key(e) for e in existing}
    added, errors = [], []
    for n, row in enumerate(reader, start=2):  # 第 1 列是欄位標題
        try:
            title = (row.get("title") or "").strip()
            if not title:
                raise ValueError("標題不可空白")
            d, s, t = _date(row["date"]), _time(row["start"]), _time(row["end"])
            if t <= s:
                raise ValueError("結束時間需晚於開始時間")
            rep = (row.get("repeat") or "無").strip() or "無"
            if rep not in REPEATS:
                raise ValueError(f"重複需為 {'/'.join(REPEATS)}")
            until = (row.get("until") or "").strip()
            until = _date(until).isoformat() if until else ""
            if until and until < d.isoformat():
                raise ValueError("重複至不可早於日期")
            cat = (row.get("cat") or "").strip()
            imp = (row.get("important") or "").strip().lower() in ("1", "true", "yes", "y", "是", "⭐")
            nt = (row.get("notify") or "").strip()
            notify = int(nt) if nt.isdigit() and int(nt) > 0 else None
            exd = ",".join(_date(x).isoformat() for x in (row.get("exdates") or "").split(",") if x.strip())
            hid = ",".join(_date(x).isoformat() for x in (row.get("hidden") or "").split(",") if x.strip())
            ev = {"title": title, "date": d.isoformat(), "start": s, "end": t,
                  "cat": cat if (cat in get_cats() or cat == HOLIDAY) else "其他", "repeat": rep, "until": until,
                  "note": (row.get("note") or "").strip(), "important": imp, "notify": notify, "exdates": exd, "hidden": hid}
        except (ValueError, TypeError) as ex:
            errors.append(f"第 {n} 列：{ex}")
            continue
        if key(ev) in seen:
            continue
        seen.add(key(ev))
        added.append(ev)
    return added, errors


def finish_add(ev):
    add_event(ev)
    st.session_state.cur = date.fromisoformat(ev["date"])
    if st.session_state.get("selected"):
        st.session_state.selected = st.session_state.cur
    st.rerun()


@st.dialog("⚠️ 時段重複")
def confirm_dialog(ev, text):
    st.write(f"與 {text} 時段重複。")
    st.write(f"確認要新增「{ev['title']}」嗎？")
    b1, b2 = st.columns(2)
    if b1.button("仍要新增", use_container_width=True, type="primary"):
        finish_add(ev)
    if b2.button("取消", use_container_width=True):
        st.rerun()


def chip(e, with_time=True, off=False):
    t = f'{e["start"]} ' if with_time else ""
    bg = "#B5B5BA" if off else get_cats().get(e["cat"], "#8E8E93")
    extra = ";opacity:.75;text-decoration:line-through" if off else ""
    return (f'<span class="chip" style="background:{bg}{extra}" '
            f'title="{html.escape(e.get("note", ""))}">{t}{"⭐ " if e.get("important") else ""}{html.escape(e["title"])}</span>')


# ---------- 檢視 ----------
def event_card(e, off=False):
    color = "#B5B5BA" if off else get_cats().get(e["cat"], "#8E8E93")
    dim = ";opacity:.6" if off else ""
    rep = ""
    if e.get("repeat", "無") != "無":
        rep = f" · 🔁 {e['repeat']}" + (f"（至 {e['until']}）" if e.get("until") else "")
    note = (f"<div class='no'>備註: {html.escape(e['note']).replace(chr(10), '<br>')}</div>"
            if e.get("note") else "")
    return (f"<div class='ev' style='border-left:6px solid {color}{dim}'>"
            f"<div class='ev-t'><div class='s'>{e['start']}</div><div class='e'>{e['end']}</div></div>"
            f"<div class='ev-b'><div class='ti'>{'⭐ ' if e.get('important') else ''}{html.escape(e['title'])}"
            f"<span class='badge' style='background:{color}'>{html.escape(e['cat'])}</span>{rep}</div>"
            f"{note}</div></div>")


def filter_and_search_bar(events):
    """搜尋欄 + 分類篩選器：回傳篩選後的 events（供月/週/清單檢視使用），若有輸入關鍵字則顯示搜尋結果。"""
    sc1, sc2 = st.columns([3.5, 1.5])
    q = sc1.text_input("🔍 搜尋事件", placeholder="🔍 搜尋標題、備註或分類關鍵字...", label_visibility="collapsed")
    cat_opts = ["全部分類"] + list(get_cats().keys())
    picked_cat = sc2.selectbox("🏷 分類篩選", cat_opts, label_visibility="collapsed")

    filtered_events = (
        events if picked_cat == "全部分類"
        else [e for e in events if e.get("cat") == HOLIDAY or e.get("cat") == picked_cat]
    )

    if picked_cat != "全部分類":
        c_hex = get_cats().get(picked_cat, "#4F8EF7")
        st.markdown(
            f"<div style='font-size:13px;margin:-4px 0 4px'>🏷 目前僅顯示分類："
            f"<span class='badge' style='background:{c_hex};font-size:12px'>{html.escape(picked_cat)}</span></div>",
            unsafe_allow_html=True,
        )

    kw = q.strip().lower()
    if kw:
        matches = [
            e for e in filtered_events
            if e.get("cat") != HOLIDAY and (
                kw in e["title"].lower()
                or kw in (e.get("note") or "").lower()
                or kw in e["cat"].lower()
            )
        ]
        matches.sort(key=lambda e: (e["date"], e["start"]))

        with st.container(border=True):
            st.caption(f"搜尋「{q.strip()}」：共找到 {len(matches)} 筆事件")
            if not matches:
                st.info("找不到符合的事件")
            else:
                for idx, e in enumerate(matches):
                    d = date.fromisoformat(e["date"])
                    rep_tag = f"（{e['repeat']}重複）" if e.get("repeat", "無") != "無" else ""
                    c1, c2 = st.columns([5, 1])
                    with c1:
                        st.markdown(
                            f"<div class='dh' style='margin:4px 0'>{d.year}/{d.month}/{d.day}（週{WEEKDAYS[d.weekday()]}）{rep_tag}</div>"
                            + event_card(e),
                            unsafe_allow_html=True,
                        )
                    with c2:
                        st.write("")
                        st.write("")
                        if st.button("前往該日", key=f"jump-{e['id']}-{idx}", use_container_width=True):
                            st.session_state.cur = d
                            st.session_state.selected = d
                            st.rerun()

    return filtered_events


def countdown_panel(events):
    """首頁上方：顯示近期「考試」與「作業」截止倒數（未來 60 天內）。"""
    today, hol = tw_today(), holiday_dates(events)
    upcoming = []
    seen = set()
    for i in range(61):
        d = today + timedelta(days=i)
        if d.isoformat() in hol:
            continue
        for e in events_on(events, d):
            is_target = e.get("cat") in ("考試", "作業") or any(
                k in e["title"].lower() for k in ("考試", "期末", "期中", "截止", "作業", "deadline", "due")
            )
            if is_target and (e["id"], d) not in seen:
                seen.add((e["id"], d))
                upcoming.append((i, d, e))
    if not upcoming:
        return

    next_days, next_d, next_ev = upcoming[0]
    if next_days == 0:
        headline = f"⏳ 距離「{next_ev['title']}」就是今天！（{next_ev['start']}）"
    else:
        headline = f"⏳ 距離「{next_ev['title']}」還有 {next_days} 天（{next_d.month}/{next_d.day}）"

    with st.expander(f"{headline}　｜　共 {len(upcoming)} 項考試／截止倒數", expanded=False):
        for diff, d, e in upcoming[:15]:
            badge_txt = "今天" if diff == 0 else f"還有 {diff} 天"
            color = get_cats().get(e["cat"], "#E5484D")
            c1, c2 = st.columns([5, 1])
            with c1:
                st.markdown(
                    f"<div class='ev' style='border-left:6px solid {color}'>"
                    f"<div class='ev-t'><div class='s'>{d.month}/{d.day}</div><div class='e'>週{WEEKDAYS[d.weekday()]}</div></div>"
                    f"<div class='ev-b'><div class='ti'>{html.escape(e['title'])}"
                    f"<span class='badge' style='background:{color}'>{html.escape(e['cat'])}</span>"
                    f"<span class='badge' style='background:#333'>{badge_txt}</span></div>"
                    f"<div class='no'>時間：{e['start']}–{e['end']}</div></div></div>",
                    unsafe_allow_html=True,
                )
            with c2:
                if st.button("前往", key=f"cd-jump-{e['id']}-{d.isoformat()}", use_container_width=True):
                    st.session_state.cur = d
                    st.session_state.selected = d
                    st.rerun()


def important_panel(events):
    """首頁上方：未來 14 天內標為 ⭐ 重要的事項。"""
    today, hol, rows = tw_today(), holiday_dates(events), []
    for i in range(14):
        d = today + timedelta(days=i)
        if d.isoformat() not in hol:
            rows += [(d, e) for e in events_on(events, d) if e.get("important")]
    if not rows:
        return
    with st.expander(f"⭐ 近期重要事項（未來 14 天 · {len(rows)} 項）"):
        out, last = [], None
        for d, e in rows[:20]:
            if d != last:
                out.append(f"<div class='dh'>{d.month}/{d.day}（週{WEEKDAYS[d.weekday()]}）</div>")
                last = d
            out.append(event_card(e))
        st.markdown("".join(out), unsafe_allow_html=True)


def month_view(events, cur):
    with st.container(key="monthgrid"):  # 方便用 CSS 縮小列距，讓整個月一頁看完
        _month_grid(events, cur)


def _fit(items, n):
    """固定顯示 n 行：超過時顯示 n-1 項 + 「+k 更多」。"""
    if len(items) <= n:
        return "".join(items)
    return "".join(items[:n - 1]) + f"<span class='more'>+{len(items) - n + 1} 更多</span>"


def _month_grid(events, cur):
    hol = holiday_dates(events)
    for c, w in zip(st.columns(7), WEEKDAYS):
        c.markdown(f"<div class='wd'>週{w}</div>", unsafe_allow_html=True)
    for week in calendar.Calendar(0).monthdatescalendar(cur.year, cur.month):
        for col, d in zip(st.columns(7), week):
            off = d.isoformat() in hol
            kind = ("celltoday" if d == tw_today() else "cellhol" if off
                    else "cellout" if d.month != cur.month else "cell")
            with col, st.container(key=f"{kind}-{d.isoformat()}"):
                label = f"{d.month}/{d.day}" if (d.month != cur.month or d.day == 1) else str(d.day)
                if st.button(label, key=f"day-{d.isoformat()}"):
                    st.session_state.selected = d
                    st.session_state.cur = d
                    st.rerun()
                evs = events_on(events, d)
                items = (["<span class='more'>🏖 放假</span>"] if off else []) + [chip(e, off=off) for e in evs]
                st.markdown(f"<div class='dv'>{_fit(items, 3)}</div><div class='mv'>{_fit(items, 2)}</div>",
                            unsafe_allow_html=True)


def day_view(events, d):
    evs = events_on(events, d)
    off = is_holiday(events, d)
    st.markdown(f"<div class='dayhead'><div class='dn'>{d.day}</div><div>"
                f"<div class='dw'>{d.year} 年 {d.month} 月 · 週{WEEKDAYS[d.weekday()]}</div>"
                f"<div class='dc'>共 {len(evs)} 項行程</div></div></div>", unsafe_allow_html=True)
    if off:
        st.info("🏖 這天已設為放假，當日行程以灰底顯示。")
    if st.button("↩ 取消放假" if off else "🏖 設為放假", key=f"holtoggle-{d.isoformat()}"):
        if off:
            clear_holidays([d], events)
        else:
            set_holidays([d], events)
        st.rerun()
    hid = events_on(events, d, hidden=True)
    delete_mode = st.session_state.get("delete_mode")
    if delete_mode and evs:
        st.warning("清除模式：請選擇要清除的事件")
    if not evs:
        st.info("這天沒有行程" + ("（有事件被隱藏，見下方）" if hid else ""))
    for e in evs:
        st.markdown(event_card(e, off), unsafe_allow_html=True)
        if not delete_mode:
            with st.container(key=f"evbtn-{e['id']}"):  # 左：隱藏　右：編輯
                bl, br = st.columns(2)
                if bl.button("🙈 隱藏此事件", key=f"hide-{e['id']}"):
                    set_hidden(e, d, True)
                    st.rerun()
                if br.button("✏️ 編輯", key=f"edit-{e['id']}"):
                    edit_dialog(e)
        elif e.get("repeat", "無") == "無":
            if st.button("🗑 刪除", key=f"del-{e['id']}"):
                delete_event(e["id"])
                st.rerun()
        else:
            b1, b2 = st.columns(2)
            if b1.button("🗑 只刪除這天", key=f"delone-{e['id']}", use_container_width=True):
                delete_occurrence(e, d)
                st.rerun()
            if b2.button("🗑 刪除整個重複系列", key=f"del-{e['id']}", use_container_width=True):
                delete_event(e["id"])
                st.rerun()
    if hid:
        with st.expander(f"🙈 已隱藏的事件（{len(hid)}）"):
            st.caption("隱藏只影響這一天：不顯示、不算有事、也不會寄通知；事件本身還在。")
            for e in hid:
                st.markdown(event_card(e, True), unsafe_allow_html=True)
                if st.button("👁 取消隱藏", key=f"unhide-{e['id']}"):
                    set_hidden(e, d, False)
                    st.rerun()


def week_view(events, cur):
    start = cur - timedelta(days=cur.weekday())
    days = [start + timedelta(days=i) for i in range(7)]
    rows = ["<table class='cal wk'><tr><th></th>" + "".join(
        f"<th{' class=todayh' if d == tw_today() else ''}>週{WEEKDAYS[i]}<br>{d.month}/{d.day}</th>"
        for i, d in enumerate(days)) + "</tr>"]
    per_day = {d: events_on(events, d) for d in days}
    hol = holiday_dates(events)
    for h in HOURS:
        rows.append(f"<tr><td class='h'>{h:02d}:00</td>")
        for d in days:
            hit = [e for e in per_day[d]
                   if int(e["start"][:2]) <= h < max(int(e["end"][:2]) + (e["end"][3:] != "00"),
                                                      int(e["start"][:2]) + 1)]
            off = d.isoformat() in hol
            cls = ("today" if d == tw_today() else "") + (" hol" if off else "")
            rows.append(f"<td class='{cls}'>{''.join(chip(e, False, off) for e in hit)}</td>")
        rows.append("</tr>")
    rows.append("</table>")
    st.markdown("".join(rows), unsafe_allow_html=True)


def list_view(events, cur):
    found = False
    hol = holiday_dates(events)
    for day in range(1, calendar.monthrange(cur.year, cur.month)[1] + 1):
        d = date(cur.year, cur.month, day)
        off = d.isoformat() in hol
        evs = events_on(events, d)
        if evs or off:
            found = True
            body = (f"<div class='dh'>{d.month}/{d.day}（週{WEEKDAYS[d.weekday()]}）"
                    + ("　📍 今天" if d == tw_today() else "") + ("　🏖 放假" if off else "") + "</div>"
                    + "".join(event_card(e, off) for e in evs))
            st.markdown(f"<div class='todaybox'>{body}</div>" if d == tw_today() else body,
                        unsafe_allow_html=True)
    if not found:
        st.info("本月沒有事件")


# ---------- 統計頁（日 / 週 / 月 / 各分類使用時間） ----------
def _dur_min(e):
    return max(0, to_min(e["end"]) - to_min(e["start"]))


def stats_view(events, cur):
    st.subheader("📊 時間統計")
    st.caption("統計範圍內「未被隱藏、且非放假日」的事件總時數（會自動展開重複事件）。")

    mode = st.radio("統計範圍", ["日", "週", "月"], horizontal=True, label_visibility="collapsed")
    if mode == "日":
        d1 = d2 = cur
        period_label = f"{cur.year} 年 {cur.month} 月 {cur.day} 日（週{WEEKDAYS[cur.weekday()]}）"
    elif mode == "週":
        d1 = cur - timedelta(days=cur.weekday())
        d2 = d1 + timedelta(days=6)
        period_label = f"{d1.year}/{d1.month}/{d1.day} ～ {d2.year}/{d2.month}/{d2.day}"
    else:
        d1 = cur.replace(day=1)
        last_day = calendar.monthrange(cur.year, cur.month)[1]
        d2 = cur.replace(day=last_day)
        period_label = f"{cur.year} 年 {cur.month} 月"

    st.markdown(f"**統計期間：** {period_label}")

    cats = get_cats()
    cat_mins = {}
    daily_cat_mins = {}
    total_mins = 0
    total_count = 0

    day = d1
    while day <= d2:
        evs = busy_on(events, day)  # 放假日與隱藏事件不計入
        dc = {}
        for e in evs:
            m = _dur_min(e)
            c = e["cat"]
            cat_mins[c] = cat_mins.get(c, 0) + m
            dc[c] = dc.get(c, 0) + m
            total_mins += m
            total_count += 1
        daily_cat_mins[day] = dc
        day += timedelta(days=1)

    m1, m2, m3 = st.columns(3)
    m1.metric("總使用時間", fmt_dur(total_mins) or "0 分")
    m2.metric("事件總數", f"{total_count} 筆")
    days_n = (d2 - d1).days + 1
    avg_m = total_mins // days_n if days_n else 0
    m3.metric("平均每日", fmt_dur(avg_m) or "0 分")

    if total_mins == 0:
        st.info("這個期間內沒有可統計的事件時段。")
        return

    # 1. 各分類使用時間長條與明細
    st.markdown("### 🏷 各分類使用時間")
    sorted_cats = sorted(cat_mins.items(), key=lambda x: x[1], reverse=True)
    for cname, mins in sorted_cats:
        pct = mins / total_mins * 100
        color = cats.get(cname, "#8E8E93")
        st.markdown(
            f"<div style='margin:8px 0'>"
            f"<div style='display:flex;justify-content:space-between;font-size:14px;margin-bottom:3px'>"
            f"<span><span class='badge' style='background:{color};margin-left:0'>{html.escape(cname)}</span></span>"
            f"<span><b>{fmt_dur(mins)}</b>（{pct:.1f}%）</span></div>"
            f"<div style='background:rgba(128,128,128,.18);border-radius:6px;height:12px;overflow:hidden'>"
            f"<div style='background:{color};width:{pct:.1f}%;height:100%'></div></div></div>",
            unsafe_allow_html=True,
        )

    # 2. 週 / 月 每日分佈圖表（Altair 堆疊長條圖：滑鼠提示框全中文）
    if mode in ("週", "月"):
        import altair as alt

        st.markdown("### 📅 每日使用時數（小時）")
        active_cats = [c for c, _ in sorted_cats]
        chart_rows = []
        for d, dc in daily_cat_mins.items():
            d_str = f"{d.month}/{d.day}"
            for c in active_cats:
                hrs = round(dc.get(c, 0) / 60, 2)
                if hrs > 0:
                    chart_rows.append({
                        "日期": d_str,
                        "分類": c,
                        "時數（小時）": hrs,
                    })
        date_order = [f"{d.month}/{d.day}" for d in daily_cat_mins.keys()]
        color_range = [cats.get(c, "#8E8E93") for c in active_cats]

        chart = (
            alt.Chart(alt.Data(values=chart_rows))
            .mark_bar()
            .encode(
                x=alt.X("日期:N", sort=date_order, title="日期"),
                y=alt.Y(
                 "時數（小時）:Q",
                 title="時數（小時）",
                 axis=alt.Axis(tickMinStep=1, format="d"),
             ),
                color=alt.Color(
                    "分類:N",
                    scale=alt.Scale(domain=active_cats, range=color_range),
                    legend=alt.Legend(title="分類"),
                ),
                tooltip=[
                    alt.Tooltip("日期:N", title="日期"),
                    alt.Tooltip("分類:N", title="分類"),
                    alt.Tooltip("時數（小時）:Q", title="時數（小時）"),
                ],
            )
        )
        st.altair_chart(chart, use_container_width=True)

    # 3. 完整統計表格
    with st.expander("📋 查看各分類明細表"):
        rows = [
            {
                "分類": cname,
                "使用時間": fmt_dur(mins),
                "小時數": round(mins / 60, 2),
                "佔比 (%)": round(mins / total_mins * 100, 1),
            }
            for cname, mins in sorted_cats
        ]
        st.dataframe(rows, hide_index=True, use_container_width=True)


# ---------- 共同空閒時段 ----------
def to_min(t):
    h, m = t.split(":")[:2]
    return int(h) * 60 + int(m)


def fmt_min(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def fmt_dur(m):
    h, r = divmod(m, 60)
    return (f"{h} 小時" if h else "") + (f" {r} 分" if r else "")


def common_free(people, d1, d2, w1, w2, min_len):
    """people: 多份事件清單。回傳 [(日期, 起(分), 迄(分))]：所有人在 [w1, w2] 內都沒事、
    且長度 >= min_len 的時段（每份清單都會展開重複事件）。"""
    out, day = [], d1
    while day <= d2:
        busy = sorted((max(to_min(e["start"]), w1), min(to_min(e["end"]), w2))
                      for evs in people for e in busy_on(evs, day))
        cursor, slots = w1, []
        for s, e in busy:
            if e <= s:  # 完全在時間窗之外
                continue
            if s - cursor >= min_len:
                slots.append((cursor, s))
            cursor = max(cursor, e)
        if w2 - cursor >= min_len:
            slots.append((cursor, w2))
        out += [(day, a, b) for a, b in slots]
        day += timedelta(days=1)
    return out


def free_time_view(my_events):
    st.subheader("🤝 共同空閒時段")
    st.caption("匯入其他人用本系統匯出的 CSV（不限人數），檔案只在這次使用中處理，不會存進資料庫。")
    files = st.file_uploader("匯入其他人的行事曆 CSV（可多選）", type="csv",
                             accept_multiple_files=True)
    people = {"我": my_events}
    for f in files or []:
        name, n = os.path.splitext(f.name)[0], 2
        while name in people:  # 檔名重複時加編號
            name, n = f"{os.path.splitext(f.name)[0]}({n})", n + 1
        evs, errors = parse_csv(f.getvalue())
        people[name] = evs
        for m in errors[:3]:
            st.warning(f"{f.name}：{m}")
    picked = st.multiselect("參與的人", list(people), default=list(people))
    if not picked:
        st.info("請至少選擇一位")
        return

    c1, c2, c3 = st.columns(3)
    dr = c1.date_input("日期範圍", value=(tw_today(), tw_today() + timedelta(days=6)))
    w1 = c2.time_input("每天最早", datetime.strptime("08:00", "%H:%M").time())
    w2 = c2.time_input("每天最晚", datetime.strptime("22:00", "%H:%M").time())
    min_len = c3.selectbox("最短空檔（分鐘）", [30, 60, 90, 120, 180], index=1)
    if len(dr) < 2:
        st.info("請選擇範圍的結束日期")
        return
    d1, d2 = dr
    if (d2 - d1).days > 92:
        st.error("日期範圍最多 93 天")
        return
    a, b = to_min(w1.strftime("%H:%M")), to_min(w2.strftime("%H:%M"))
    if b <= a:
        st.error("「最晚」需晚於「最早」")
        return

    slots = common_free([people[p] for p in picked], d1, d2, a, b, min_len)
    st.markdown(f"**{len(picked)} 人**（{'、'.join(picked)}）｜{d1} ～ {d2}｜"
                f"共 **{len(slots)}** 個共同空閒時段")
    if not slots:
        st.info("這個範圍內沒有大家都有空的時段，試試縮短最短空檔或放寬每天時間")
        return
    html_, last = [], None
    for d, s, e in slots:
        if d != last:
            html_.append(f"<div class='dh'>{d.month}/{d.day}（週{WEEKDAYS[d.weekday()]}）</div>")
            last = d
        html_.append(
            "<div class='ev' style='border-left:6px solid #30A46C'>"
            f"<div class='ev-t'><div class='s'>{fmt_min(s)}</div><div class='e'>{fmt_min(e)}</div></div>"
            f"<div class='ev-b'><div class='ti'>全員有空 · {fmt_dur(e - s)}</div></div></div>")
    st.markdown("".join(html_), unsafe_allow_html=True)


# ---------- 課表匯入 ----------
def import_panel():
    mine = [e for e in events if e["id"].startswith(IMPORT_PREFIX)]
    if mine:
        titles = sorted({e["title"] for e in mine})
        st.caption(f"目前已匯入 {len(titles)} 門課")
        pick = st.multiselect("清除課程", titles, placeholder="選擇要清除的課程")
        if pick and st.button("清除所選課程", use_container_width=True):
            clear_courses(pick)
            st.rerun()
        sure = st.checkbox("確認要清除全部已匯入的課程", key="clr_all_ok")
        if st.button("🗑 清除全部課程", use_container_width=True, disabled=not sure):
            clear_courses()
            st.rerun()
        st.divider()
    school = st.selectbox("學校", list(PARSERS), help="目前僅支援北科大，其他學校之後再加入")
    st.caption("北科大：登入「網路加退選系統」→「顯示課表」→ 另存網頁（.html）上傳，"
               "或檢視原始碼全選後貼在下方。")
    f = st.file_uploader("上傳課表 HTML", type=["html", "htm", "txt"], key="tt_file")
    pasted = st.text_area("或貼上 HTML 原始碼", height=80, key="tt_paste")
    raw = decode_bytes(f.getvalue()) if f else (pasted if pasted.strip() else None)
    if not raw:
        return
    sessions, meta = PARSERS[school](raw)
    if not sessions:
        st.error("找不到課程，請確認是「顯示課表」頁面的內容")
        return
    n_course = len({s["code"] for s in sessions})
    st.success(f"解析到 {n_course} 門課、共 {len(sessions)} 個上課時段")
    st.dataframe(
        [{"星期": f"週{WEEKDAYS[s['weekday']]}", "時間": f"{s['start']}-{s['end']}",
          "課程": s["name"], "教室": s["room"]} for s in sessions],
        hide_index=True, use_container_width=True)
    d0, d1 = default_semester(meta)
    tag = f"{meta.get('year')}-{meta.get('sem')}"
    start = st.date_input("學期開始日", d0, key=f"tt_s_{tag}")
    end = st.date_input("學期結束日", d1, key=f"tt_e_{tag}")
    st.caption("課程會每週重複到結束日為止；重新匯入會取代先前匯入的課表。")
    if st.button("匯入課表", use_container_width=True, type="primary"):
        if end < start:
            st.error("結束日不可早於開始日")
            return
        try:
            import_courses(sessions, start, end)
        except Exception as ex:  # 最常見原因：events 資料表還沒有 repeat_until 欄位
            st.error(f"匯入失敗：請確認 Supabase 的 events 資料表有 repeat_until 欄位。（{ex}）")
            return
        today = tw_today()
        if not start <= today <= end:
            st.session_state.cur = start
        st.toast(f"已匯入 {n_course} 門課")
        st.rerun()


# ---------- 新增事件 ----------
@st.dialog("➕ 新增事件")
def add_dialog(cur, events):
    me = get_user(st.session_state.user) or {}
    if not (me.get("email") or me.get("telegram_chat_id")):
        st.caption("🔔 想收到提醒，請先到 ⚙ 設定 → 通知 填寫信箱或綁定 Telegram。")
    with st.form("add", clear_on_submit=True):
        title = st.text_input("標題")
        d = st.date_input("日期", cur)
        c1, c2 = st.columns(2)
        t1 = c1.time_input("開始", datetime.strptime("09:00", "%H:%M").time())
        t2 = c2.time_input("結束", datetime.strptime("10:00", "%H:%M").time())
        cat = st.selectbox("分類", list(get_cats()))
        repeat = st.selectbox("重複（同日期、同時段）", REPEATS)
        until = st.date_input("重複至（可留空＝一直重複）", value=None)
        note = st.text_area("備註", height=70)
        imp = st.checkbox("⭐ 重要事項")
        nlabel = st.selectbox("提醒（Email／Telegram）", list(NOTIFY_OPTS))
        st.caption("自訂提醒：上面選「自訂」才會使用")
        cn1, cn2 = st.columns(2)
        ncustom = cn1.number_input("提前多久", min_value=1, value=15, step=1)
        nunit = cn2.selectbox("單位", list(NOTIFY_UNITS))
        if st.form_submit_button("新增", use_container_width=True, type="primary"):
            if not title.strip():
                st.error("請輸入標題")
            elif t2 <= t1:
                st.error("結束時間需晚於開始時間")
            elif until and until < d:
                st.error("「重複至」不可早於日期")
            elif NOTIFY_OPTS[nlabel] == -1 and ncustom * NOTIFY_UNITS[nunit] > NOTIFY_MAX:
                st.error("提醒最久只能提前 7 天")
            else:
                notify_min = (int(ncustom * NOTIFY_UNITS[nunit]) if NOTIFY_OPTS[nlabel] == -1
                              else NOTIFY_OPTS[nlabel])
                new_ev = {"id": uuid.uuid4().hex[:8], "title": title.strip(),
                          "date": d.isoformat(), "start": t1.strftime("%H:%M"),
                          "end": t2.strftime("%H:%M"), "cat": cat,
                          "repeat": repeat, "until": until.isoformat() if until else "",
                          "note": note, "important": imp, "notify": notify_min}
                if find_conflicts(new_ev, events):
                    st.session_state.pending = new_ev  # 先警告，等使用者確認
                    st.rerun()
                else:
                    finish_add(new_ev)


@st.dialog("✏️ 編輯事件")
def edit_dialog(e):
    if e.get("repeat", "無") != "無":
        st.caption("這是重複事件：修改會套用到整個系列（所有重複的日期）。")
    nm = e.get("notify") or 0
    preset = next((k for k, v in NOTIFY_OPTS.items() if v == (nm or None)), None)
    if preset is None:  # 不在預設選項 → 當作自訂，換算成最適合的單位
        unit = "天" if nm % 1440 == 0 else "小時" if nm % 60 == 0 else "分鐘"
        preset, cval, cunit = "自訂（填下方數字）", nm // NOTIFY_UNITS[unit], unit
    else:
        cval, cunit = 15, "分鐘"
    with st.form(f"edit-{e['id']}"):
        title = st.text_input("標題", e["title"])
        d = st.date_input("日期（重複事件為起算日）", date.fromisoformat(e["date"]))
        c1, c2 = st.columns(2)
        t1 = c1.time_input("開始", datetime.strptime(e["start"], "%H:%M").time())
        t2 = c2.time_input("結束", datetime.strptime(e["end"], "%H:%M").time())
        cats = list(get_cats())
        cat = st.selectbox("分類", cats, index=cats.index(e["cat"]) if e["cat"] in cats else 0)
        repeat = st.selectbox("重複（同日期、同時段）", REPEATS,
                              index=REPEATS.index(e.get("repeat", "無")) if e.get("repeat", "無") in REPEATS else 0)
        until = st.date_input("重複至（可留空＝一直重複）",
                              value=date.fromisoformat(e["until"]) if e.get("until") else None)
        note = st.text_area("備註", e.get("note", ""), height=70)
        imp = st.checkbox("⭐ 重要事項", bool(e.get("important")))
        opts = list(NOTIFY_OPTS)
        nlabel = st.selectbox("提醒（Email／Telegram）", opts, index=opts.index(preset))
        st.caption("自訂提醒：上面選「自訂」才會使用")
        cn1, cn2 = st.columns(2)
        ncustom = cn1.number_input("提前多久", min_value=1, value=int(cval), step=1)
        units = list(NOTIFY_UNITS)
        nunit = cn2.selectbox("單位", units, index=units.index(cunit))
        if st.form_submit_button("儲存修改", use_container_width=True, type="primary"):
            if not title.strip():
                st.error("請輸入標題")
            elif t2 <= t1:
                st.error("結束時間需晚於開始時間")
            elif until and until < d:
                st.error("「重複至」不可早於日期")
            elif NOTIFY_OPTS[nlabel] == -1 and ncustom * NOTIFY_UNITS[nunit] > NOTIFY_MAX:
                st.error("提醒最久只能提前 7 天")
            else:
                notify_min = (int(ncustom * NOTIFY_UNITS[nunit]) if NOTIFY_OPTS[nlabel] == -1
                              else NOTIFY_OPTS[nlabel])
                try:
                    update_event({**e, "title": title.strip(), "date": d.isoformat(),
                                  "start": t1.strftime("%H:%M"), "end": t2.strftime("%H:%M"),
                                  "cat": cat, "repeat": repeat,
                                  "until": until.isoformat() if until else "", "note": note,
                                  "important": imp, "notify": notify_min})
                except Exception as ex:
                    st.error(f"儲存失敗：{ex}")
                    return
                st.toast("已儲存修改")
                st.rerun()


# ---------- 設定（課表匯入、匯入 / 匯出、登出） ----------
@st.dialog("⚙ 設定", width="large")
def settings_dialog(events):
    tab_cat, tab_tt, tab_nt, tab_io, tab_pw = st.tabs(
        ["🏷 分類與顏色", "📥 課表匯入", "🔔 通知", "⇅ 匯入 / 匯出", "🔐 修改密碼"]
    )
    with tab_cat:
        cat_panel()
    with tab_tt:
        import_panel()
    with tab_nt:
        notify_panel()
    with tab_io:
        io_panel(events)
        st.divider()  # 登出放在這一頁最底下
        st.caption(f"👤 目前帳號：{st.session_state.user}")
        if st.button("登出", use_container_width=True):
            for k in ("user", "cur", "selected", "pending", "delete_mode", "cats_cache"):
                st.session_state.pop(k, None)
            st.query_params.clear()
            st.rerun()
    with tab_pw:
        password_panel()


def password_panel():
    user = st.session_state.user
    st.caption(f"目前帳號：**{user}**（建議同時到「🔔 通知」登記 Email，以便日後忘記密碼時接收驗證碼）")
    with st.form("change_pw_form", clear_on_submit=True):
        old_pw = st.text_input("目前密碼", type="password")
        new_pw = st.text_input("新密碼", type="password")
        new_pw2 = st.text_input("確認新密碼", type="password")
        if st.form_submit_button("更新密碼", use_container_width=True, type="primary"):
            if not check_login(user, old_pw):
                st.error("目前密碼不正確")
            elif not new_pw:
                st.error("新密碼不可空白")
            elif new_pw != new_pw2:
                st.error("兩次輸入的新密碼不一致")
            elif old_pw == new_pw:
                st.error("新密碼不可與目前密碼相同")
            else:
                try:
                    update_password(user, new_pw)
                    st.toast("密碼已成功更新")
                    st.success("密碼已更新！下次登入請使用新密碼。")
                except Exception as ex:
                    st.error(f"更新失敗：{ex}")


def cat_panel():
    st.caption("自訂事件分類名稱與標籤顏色（儲存後所有月曆、週曆與清單卡片會同步套用）。")
    cats = dict(get_cats())
    updated = {}
    to_del = None

    for idx, (cname, cval) in enumerate(cats.items()):
        c1, c2, c3 = st.columns([4, 1.5, 1])
        if cname == "其他":
            c1.text_input("分類名稱", value=cname, disabled=True, key=f"cat_n_{idx}", label_visibility="collapsed")
            new_name = "其他"
        else:
            new_name = c1.text_input("分類名稱", value=cname, key=f"cat_n_{idx}", label_visibility="collapsed").strip()
        new_color = c2.color_picker("顏色", value=cval, key=f"cat_c_{idx}", label_visibility="collapsed")
        if cname != "其他":
            if c3.button("🗑", key=f"cat_del_{idx}", help="刪除此分類"):
                to_del = cname
        if new_name:
            updated[new_name] = new_color

    if to_del:
        cats.pop(to_del, None)
        try:
            save_cats(cats)
            st.toast(f"已刪除分類「{to_del}」")
            st.rerun()
        except Exception as ex:
            st.error(f"儲存失敗：請在 Supabase SQL Editor 執行 `alter table users add column if not exists custom_cats text;`（{ex}）")

    if st.button("儲存分類與顏色修改", use_container_width=True, type="primary"):
        try:
            save_cats(updated)
            st.toast("已更新分類與顏色")
            st.rerun()
        except Exception as ex:
            st.error(f"儲存失敗：請在 Supabase SQL Editor 執行 `alter table users add column if not exists custom_cats text;`（{ex}）")

    st.divider()
    st.markdown("**➕ 新增自訂分類**")
    ac1, ac2, ac3 = st.columns([4, 1.5, 2])
    add_name = ac1.text_input("新分類名稱", placeholder="例如：社團、打工、運動", label_visibility="collapsed")
    add_color = ac2.color_picker("新分類顏色", value="#9B51E0", label_visibility="collapsed")
    if ac3.button("新增分類", use_container_width=True):
        nm = add_name.strip()
        if not nm:
            st.error("請輸入分類名稱")
        elif nm == HOLIDAY:
            st.error("此名稱為系統保留字")
        elif nm in cats:
            st.error("此分類已存在")
        else:
            # 保持「其他」在最後一項
            other_c = cats.pop("其他", DEFAULT_CATS["其他"])
            cats[nm] = add_color
            cats["其他"] = other_c
            try:
                save_cats(cats)
                st.toast(f"已新增分類「{nm}」")
                st.rerun()
            except Exception as ex:
                st.error(f"新增失敗：請在 Supabase SQL Editor 執行 `alter table users add column if not exists custom_cats text;`（{ex}）")

    if st.button("↩ 恢復預設分類與顏色", use_container_width=True):
        try:
            save_cats(dict(DEFAULT_CATS))
            st.toast("已恢復預設值")
            st.rerun()
        except Exception as ex:
            st.error(f"重設失敗：{ex}")


def notify_panel():
    user = st.session_state.user
    saved = (get_user(user) or {}).get("email") or ""
    st.caption("事件到了「開始前 N 分鐘」會寄信到這個信箱；新增事件時選擇提醒時間即可。")
    email = st.text_input("通知 Email", saved, placeholder="name@gmail.com")
    if st.button("修改 Email" if saved else "儲存 Email", use_container_width=True, type="primary"):
        email = email.strip()
        if email and not EMAIL_RE.match(email):
            st.error("Email 格式不正確")
            return
        try:
            db().table("users").update({"email": email or None}).eq("username", user).execute()
        except Exception as ex:  # 最常見原因：users 資料表還沒有 email 欄位
            st.error(f"儲存失敗：請確認已執行 setup.sql 新增 users.email 欄位。（{ex}）")
            return
        st.toast("已儲存" if email else "已清除 Email")
        st.rerun()
    if saved and "gmail" in st.secrets:
        if st.button("寄送測試信", use_container_width=True):
            try:
                g = st.secrets["gmail"]
                send_mail(g["user"], g["app_password"], saved, "📅 行事曆測試信",
                          "收到這封信代表 Gmail 寄信設定正確。")
                st.success(f"已寄到 {saved}")
            except Exception as ex:
                st.error(f"寄送失敗：{ex}")
    elif saved:
        st.caption("（要使用「寄送測試信」需在 Streamlit Secrets 加入 [gmail]，見 NOTIFY_SETUP.md）")
    st.divider()
    telegram_panel()


def set_chat_id(user, chat_id):
    try:
        db().table("users").update({"telegram_chat_id": chat_id}).eq("username", user).execute()
    except Exception as ex:  # 最常見原因：users 資料表還沒有 telegram_chat_id 欄位
        st.error(f"儲存失敗：請確認已執行 telegram_setup.sql。（{ex}）")
        return False
    return True


def telegram_panel():
    user = st.session_state.user
    chat_id = (get_user(user) or {}).get("telegram_chat_id")
    st.markdown("**✈️ Telegram 通知**")
    if "telegram" not in st.secrets:
        st.caption("（系統尚未設定 Telegram：需在 Streamlit Secrets 加入 [telegram]，見 NOTIFY_SETUP.md）")
        return
    token = st.secrets["telegram"]["bot_token"]
    if chat_id:
        st.caption("已綁定 Telegram，提醒會同時傳到那裡。")
        if st.button("寄送測試訊息", use_container_width=True):
            try:
                send_telegram(token, chat_id, "📅 收到這則訊息代表行事曆的 Telegram 通知設定正確。")
                st.success("已傳送")
            except Exception as ex:
                st.error(f"傳送失敗：{ex}")
        if st.button("解除綁定", use_container_width=True) and set_chat_id(user, None):
            st.toast("已解除 Telegram 綁定")
            st.rerun()
        return

    # 綁定碼綁在這個登入工作階段與帳號上，別人猜不到也冒用不了
    link = st.session_state.get("tg_link")
    if not link or link["user"] != user:
        try:
            bot = bot_username(token)
        except Exception as ex:
            st.error(str(ex))
            return
        link = st.session_state.tg_link = {"user": user, "bot": bot, "code": secrets.token_urlsafe(16)}
    st.caption("1. 按下面按鈕開啟 Telegram，按「Start」　2. 回到這裡按「完成綁定」")
    st.link_button("開啟 Telegram 綁定", f"https://t.me/{link['bot']}?start={link['code']}",
                   use_container_width=True)
    if st.button("完成綁定", use_container_width=True, type="primary"):
        try:
            found = find_chat_id(token, link["code"])
        except Exception as ex:
            st.error(str(ex))
            return
        if not found:
            st.error("還沒收到，請確認已在 Telegram 按下 Start，再按一次")
        elif set_chat_id(user, found):
            st.session_state.pop("tg_link", None)
            st.toast("Telegram 綁定完成")
            st.rerun()


def io_panel(events):
    st.download_button("匯出 CSV", export_csv(events), "events.csv", "text/csv",
                       use_container_width=True)
    up_csv = st.file_uploader("匯入 CSV（新增，不覆蓋）", type="csv")
    if up_csv and st.button("匯入 CSV", use_container_width=True, type="primary"):
        added, errors = parse_csv(up_csv.getvalue(), events)
        try:
            append_events(added)
        except Exception as ex:  # 資料庫寫入失敗
            st.error(f"寫入失敗：{ex}")
            return
        if not errors:
            st.toast(f"成功匯入 {len(added)} 筆")
            st.rerun()
        st.success(f"成功匯入 {len(added)} 筆（關閉視窗後重新整理即可看到）")
        for m in errors[:10]:
            st.warning(m)
        if len(errors) > 10:
            st.warning(f"另有 {len(errors) - 10} 筆錯誤未顯示")
    with st.expander("JSON（舊格式）"):
        st.download_button("匯出 JSON", json.dumps(events, ensure_ascii=False, indent=2),
                           "events.json", use_container_width=True)
        up = st.file_uploader("匯入 JSON", type="json")
        if up and st.button("匯入並覆蓋", use_container_width=True):
            try:
                data = json.load(up)
                assert isinstance(data, list)
                replace_events(data)
                st.rerun()
            except (json.JSONDecodeError, AssertionError, KeyError, TypeError):
                st.error("檔案格式錯誤")


# ---------- 主程式 ----------
init_test_user()
if "user" not in st.session_state:
    saved_user = verify_token(st.query_params.get("t", ""))
    if saved_user:
        st.session_state.user = saved_user
    else:
        st.query_params.clear()
        login_page()
        st.stop()

events = load_events()
if "cur" not in st.session_state:
    st.session_state.cur = tw_today()
cur = st.session_state.cur

st.markdown(CSS, unsafe_allow_html=True)
from mobile_fix import inject_mobile_css
inject_mobile_css()
sel = st.session_state.get("selected")

# 右上角設定鈕（課表匯入、匯入 / 匯出、登出）；放假只在「點進日期」的當天頁面設定
# 標題 + 新增 + 清除 + 設定 全部放在同一排，省下垂直空間
with st.container(key="topbar"):
    tc = st.columns([8, 1, 1, 1])
    if sel:
        if tc[0].button("← 返回"):
            st.session_state.selected = None
            st.rerun()
    else:
        tc[0].title("📅 行事曆")
    if tc[1].button("➕ 新增"):
        add_dialog(cur, events)
    on = st.session_state.get("delete_mode", False)
    if tc[2].button("✅ 結束清除" if on else "🗑 清除", type="primary" if on else "secondary"):
        st.session_state.delete_mode = not on
        st.rerun()
    if tc[3].button("⚙️", help="設定：課表匯入、匯入 / 匯出、登出"):
        settings_dialog(events)

pend = st.session_state.pop("pending", None)  # 取出即清除，關掉視窗不會再跳
if pend:
    confirm_dialog(pend, conflict_text(find_conflicts(pend, events)))

if sel:
    day_view(events, sel)
    st.stop()

if st.session_state.get("delete_mode"):
    st.warning("🗑 清除模式：點選日期，進入當日後選擇要清除的事件")
head = st.container(key="headrow")  # 年月標題（在「檢視」那一排的上方）
with st.container(key="viewrow"):  # 檢視選項在左，上一個 / 今天 / 下一個在同一排的右側
    vc = st.columns([5, 1, 1, 1])
    view = vc[0].radio("檢視", ["月", "週", "清單", "統計", "共同空閒"], horizontal=True,
                       label_visibility="collapsed")
if view == "共同空閒":
    free_time_view(events)
    st.stop()
if view == "統計":
    head.subheader(f"{cur.year} 年 {cur.month} 月")
    if vc[1].button("◀ 上一個", use_container_width=True):
        st.session_state.cur = (cur.replace(day=1) - timedelta(days=1)).replace(day=1)
        st.rerun()
    if vc[2].button("今天", use_container_width=True):
        st.session_state.cur = tw_today()
        st.rerun()
    if vc[3].button("下一個 ▶", use_container_width=True):
        st.session_state.cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        st.rerun()
    stats_view(events, cur)
    st.stop()
step = {"月": None, "週": 7, "清單": None}[view]

head.subheader(f"{cur.year} 年 {cur.month} 月")
if vc[1].button("◀ 上一個", use_container_width=True):
    st.session_state.cur = (cur - timedelta(days=step)) if step else \
        (cur.replace(day=1) - timedelta(days=1)).replace(day=1)
    st.rerun()
if vc[2].button("今天", use_container_width=True):
    st.session_state.cur = tw_today()
    st.rerun()
if vc[3].button("下一個 ▶", use_container_width=True):
    st.session_state.cur = (cur + timedelta(days=step)) if step else \
        (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
    st.rerun()

countdown_panel(events)
important_panel(events)
view_events = filter_and_search_bar(events)
{"月": month_view, "週": week_view, "清單": list_view}[view](view_events, cur)
已透過程式碼處理及分析