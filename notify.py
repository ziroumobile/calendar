"""行事曆通知排程：由 GitHub Actions 每 10 分鐘執行一次（.github/workflows/notify.yml）。
找出「開始前 N 分鐘」落在現在這個時間點的事件，寄 Email／Telegram 訊息給該帳號（有登記哪種就寄哪種）。
環境變數：SUPABASE_URL、SUPABASE_KEY（service_role）、GMAIL_USER、GMAIL_APP_PASSWORD、TELEGRAM_BOT_TOKEN（選填）
"""
import calendar
import os
import sys
from datetime import date, datetime, time, timedelta, timezone

from supabase import create_client

from mailer import send_mail
from tg import send_telegram

TZ = timezone(timedelta(hours=8))  # 台灣時間（無日光節約時間）
HOLIDAY = "放假"
WEEKDAYS = "一二三四五六日"


def occurs_on(e, day):
    """與 app.py 的 occurs_on 相同邏輯：事件 e 是否在 day 這天出現。"""
    d0 = date.fromisoformat(e["date"])
    if day < d0:
        return False
    if e.get("repeat_until") and day > date.fromisoformat(e["repeat_until"]):
        return False
    if day.isoformat() in (e.get("exdates") or "").split(","):  # 單獨刪除的那幾天
        return False
    if day == d0:
        return True
    rep = e.get("repeat") or "無"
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


def lead_text(m):
    if m >= 1440 and m % 1440 == 0:
        return f"{m // 1440} 天後"
    if m >= 60 and m % 60 == 0:
        return f"{m // 60} 小時後"
    return f"{m} 分鐘後"


def main():
    now = datetime.now(TZ).replace(tzinfo=None)
    need = ["SUPABASE_URL", "SUPABASE_KEY", "GMAIL_USER", "GMAIL_APP_PASSWORD"]
    missing = [k for k in need if not os.environ.get(k, "").strip()]
    if missing:
        sys.exit(f"❌ GitHub Secrets 沒設定或是空的：{', '.join(missing)}"
                 "（Settings → Secrets and variables → Actions → New repository secret）")
    sb = create_client(os.environ["SUPABASE_URL"].strip(), os.environ["SUPABASE_KEY"].strip())
    gmail_user, gmail_pw = os.environ["GMAIL_USER"].strip(), os.environ["GMAIL_APP_PASSWORD"].replace(" ", "")
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()

    try:
        # 用 * 讀取：還沒執行 telegram_setup.sql 時，Email 通知照常運作
        users = sb.table("users").select("*").execute().data
        emails = {u["username"]: u["email"] for u in users if u.get("email")}
        chats = ({u["username"]: u["telegram_chat_id"] for u in users if u.get("telegram_chat_id")}
                 if tg_token else {})
        events = sb.table("events").select("*").gt("notify_min", 0).execute().data
    except Exception as ex:
        sys.exit(f"❌ 讀取 Supabase 失敗：{ex}\n"
                 "常見原因：SUPABASE_KEY 不是 service_role 金鑰，或 setup.sql 的新欄位"
                 "（users.email、events.notify_min、notified_for…）還沒執行。")
    print(f"現在（台灣時間）{now:%Y-%m-%d %H:%M}；有登記 Email 的帳號 {len(emails)} 個、"
          f"Telegram {len(chats)} 個；有設提醒的事件 {len(events)} 個")
    for e in events:
        print(f"  - {e['username']} / {e['title']} / {e['date']} {e['start_time'][:5]}"
              f" 提前 {e['notify_min']} 分 / 已通知到 {e.get('notified_for')} / "
              f"{'有' if emails.get(e['username']) else '沒有'}登記 Email / "
              f"{'有' if chats.get(e['username']) else '沒有'}綁定 Telegram")
    holidays = {}
    for h in sb.table("events").select("username,date").eq("cat", HOLIDAY).execute().data:
        holidays.setdefault(h["username"], set()).add(h["date"])

    sent = failed = 0
    for e in events:
        to, chat = emails.get(e["username"]), chats.get(e["username"])
        if not (to or chat) or e.get("cat") == HOLIDAY:
            continue
        for k in range(e["notify_min"] // 1440 + 2):  # 提醒最久提前 7 天，往後多看幾天
            d = now.date() + timedelta(days=k)
            if d.isoformat() in holidays.get(e["username"], ()) or not occurs_on(e, d):
                continue
            if d.isoformat() in (e.get("hidden_dates") or "").split(","):  # 當天被隱藏就不通知
                continue
            start = datetime.combine(d, time.fromisoformat(e["start_time"][:5]))
            end = datetime.combine(d, time.fromisoformat(e["end_time"][:5]))
            # GitHub 排程常延遲，所以只要「已到提醒時間、事件還沒結束」且還沒通知過就寄
            if not (start - timedelta(minutes=e["notify_min"]) <= now < end):
                continue
            if e.get("notified_for") and e["notified_for"] >= d.isoformat():
                continue  # 這一天的這個事件已經通知過
            star = "⭐ " if e.get("important") else ""
            subject = f"⏰ {star}{e['title']}（{d.month}/{d.day} {e['start_time'][:5]}）"
            body = (f"{star}{e['title']}\n"
                    f"時間：{d.year}/{d.month}/{d.day}（週{WEEKDAYS[d.weekday()]}）"
                    f" {e['start_time'][:5]}–{e['end_time'][:5]}\n"
                    f"分類：{e['cat']}　（{lead_text(e['notify_min'])}開始）\n")
            if e.get("note"):
                body += f"備註：{e['note']}\n"
            jobs = []
            if to:
                jobs.append(("Email", lambda: send_mail(gmail_user, gmail_pw, to, subject, body)))
            if chat:
                jobs.append(("Telegram", lambda: send_telegram(tg_token, chat, f"⏰ {body}")))
            ok = 0
            for channel, job in jobs:
                try:
                    job()
                    ok += 1
                except Exception as ex:  # 單一則失敗不影響其他人，最後讓 Action 顯示失敗
                    failed += 1
                    print(f"{channel} 寄送失敗 {e['id']}: {ex}", file=sys.stderr)
            sent += ok
            if ok:  # 任一管道成功就記下，避免每 10 分鐘重複通知；全部失敗則下次重試
                try:
                    sb.table("events").update({"notified_for": d.isoformat()}).eq("id", e["id"]).execute()
                except Exception as ex:
                    failed += 1
                    print(f"更新通知紀錄失敗 {e['id']}: {ex}", file=sys.stderr)
    print(f"{now:%Y-%m-%d %H:%M} 寄出 {sent} 則，失敗 {failed} 則")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
