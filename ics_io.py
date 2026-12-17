"""ICS（iCalendar, RFC 5545）匯入 / 匯出：可與 Google 日曆、Apple 行事曆、Outlook 互通。

純標準函式庫。事件格式（dict）與 app.py 相同：
    title, date(YYYY-MM-DD), start(HH:MM), end(HH:MM), cat, repeat(無/每天/每週/每月/每年),
    until, note, important, notify(提前幾分鐘), exdates, hidden（逗號分隔的 YYYY-MM-DD）
所有時間一律以台灣時間（Asia/Taipei，無日光節約）處理。
"""
import calendar
import io
import re
import zipfile
from datetime import date, datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

TW = timezone(timedelta(hours=8))
TZID = "Asia/Taipei"
PRODID = "-//Calendar Streamlit App//ZH-TW//"
UID_SUFFIX = "@calendar-app"
REPEAT_TO_FREQ = {"每天": "DAILY", "每週": "WEEKLY", "每月": "MONTHLY", "每年": "YEARLY"}
FREQ_TO_REPEAT = {v: k for k, v in REPEAT_TO_FREQ.items()}
MAX_EVENTS = 3000      # 單次匯入上限
MAX_EXPAND = 366       # 複雜重複規則最多展開幾筆
MAX_ZIP_BYTES = 20 * 1024 * 1024
WD = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
WIN_TZ = {"Taipei Standard Time": "Asia/Taipei", "China Standard Time": "Asia/Shanghai",
          "Tokyo Standard Time": "Asia/Tokyo", "Pacific Standard Time": "America/Los_Angeles",
          "Eastern Standard Time": "America/New_York", "Central Standard Time": "America/Chicago",
          "Mountain Standard Time": "America/Denver", "GMT Standard Time": "Europe/London",
          "Singapore Standard Time": "Asia/Singapore", "Korea Standard Time": "Asia/Seoul"}

_VTIMEZONE = ["BEGIN:VTIMEZONE", f"TZID:{TZID}", "BEGIN:STANDARD",
              "DTSTART:19700101T000000", "TZOFFSETFROM:+0800", "TZOFFSETTO:+0800",
              "TZNAME:CST", "END:STANDARD", "END:VTIMEZONE"]


# ============================ 匯出 ============================
def _esc(t):
    return (str(t).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n"))


def _fold(line):
    """每行最多 75 bytes（UTF-8），超過就換行並以空白開頭。"""
    if len(line.encode("utf-8")) <= 75:
        return line
    out, cur, n = [], "", 0
    for ch in line:
        w = len(ch.encode("utf-8"))
        if n + w > 75:
            out.append(cur)
            cur, n = " " + ch, 1 + w
        else:
            cur += ch
            n += w
    out.append(cur)
    return "\r\n".join(out)


def _days(s):
    """'2026-12-04,2026-12-11' → [date, ...]（忽略壞掉的）。"""
    out = []
    for x in (s or "").split(","):
        try:
            out.append(date.fromisoformat(x.strip()))
        except ValueError:
            pass
    return out


def export_ics(events, calname="行事曆"):
    """把事件輸出成 .ics（bytes）。UID 固定為「事件 id@calendar-app」，重複匯入不會產生重複事件。"""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN",
         "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(calname)}", f"X-WR-TIMEZONE:{TZID}"] + _VTIMEZONE
    for e in sorted(events, key=lambda e: (e["date"], e["start"])):
        try:
            d = date.fromisoformat(e["date"])
            hs, he = e["start"][:5], e["end"][:5]
        except (KeyError, ValueError):
            continue
        all_day = e.get("cat") == "放假" or (hs == "00:00" and he == "23:59")
        rep = e.get("repeat") or "無"
        until = _days(e.get("until"))
        ex = sorted(set(_days(e.get("exdates")) + _days(e.get("hidden"))))
        L += ["BEGIN:VEVENT", f"UID:{e.get('id') or id(e)}{UID_SUFFIX}", f"DTSTAMP:{stamp}"]
        if all_day:
            L += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}"]
        else:
            L += [f"DTSTART;TZID={TZID}:{d:%Y%m%d}T{hs.replace(':', '')}00",
                  f"DTEND;TZID={TZID}:{d:%Y%m%d}T{he.replace(':', '')}00"]
        if rep in REPEAT_TO_FREQ:
            rule = f"FREQ={REPEAT_TO_FREQ[rep]}"
            if until:
                # 有 TZID 的事件，UNTIL 必須是 UTC：台灣當天 23:59:59 = UTC 15:59:59
                rule += f";UNTIL={until[0]:%Y%m%d}" if all_day else f";UNTIL={until[0]:%Y%m%d}T155959Z"
            L.append(f"RRULE:{rule}")
            if ex:
                if all_day:
                    L.append("EXDATE;VALUE=DATE:" + ",".join(f"{x:%Y%m%d}" for x in ex))
                else:
                    L.append(f"EXDATE;TZID={TZID}:" + ",".join(f"{x:%Y%m%d}T{hs.replace(':', '')}00" for x in ex))
        L.append(f"SUMMARY:{_esc(e.get('title', ''))}")
        if e.get("note"):
            L.append(f"DESCRIPTION:{_esc(e['note'])}")
        if e.get("cat"):
            L.append(f"CATEGORIES:{_esc(e['cat'])}")
        if e.get("important"):
            L.append("PRIORITY:1")
        if e.get("notify"):
            L += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(e.get('title', ''))}",
                  f"TRIGGER:-PT{int(e['notify'])}M", "END:VALARM"]
        L.append("END:VEVENT")
    L.append("END:VCALENDAR")
    return ("\r\n".join(_fold(x) for x in L) + "\r\n").encode("utf-8")


# ============================ 匯入 ============================
def read_ics_files(name, data):
    """上傳的檔案 → [(檔名, bytes)]。.zip（Google 日曆匯出的格式）會取出裡面所有 .ics。"""
    if not name.lower().endswith(".zip"):
        return [(name, data)]
    z = zipfile.ZipFile(io.BytesIO(data))
    infos = [i for i in z.infolist() if i.filename.lower().endswith(".ics")]
    if sum(i.file_size for i in infos) > MAX_ZIP_BYTES:
        raise ValueError("壓縮檔解開後超過 20MB")
    return [(i.filename.rsplit("/", 1)[-1], z.read(i)) for i in infos]


def _unesc(t):
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), t)


def _unfold(text):
    lines = []
    for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if ln[:1] in (" ", "\t") and lines:
            lines[-1] += ln[1:]
        else:
            lines.append(ln)
    return lines


def _prop(line):
    """'DTSTART;TZID=Asia/Taipei:20261204T100000' → ('DTSTART', {'TZID': 'Asia/Taipei'}, '20261204T100000')"""
    q = False
    for i, ch in enumerate(line):
        if ch == '"':
            q = not q
        elif ch == ":" and not q:
            head, val = line[:i], line[i + 1:]
            break
    else:
        return None
    parts = head.split(";")
    params = {}
    for p in parts[1:]:
        k, _, v = p.partition("=")
        params[k.upper()] = v.strip('"')
    return parts[0].upper(), params, val


def _components(lines):
    events, cur, alarm = [], None, None
    for ln in lines:
        u = ln.strip().upper()
        if u == "BEGIN:VEVENT":
            cur, alarm = {"props": {}, "alarms": []}, None
        elif cur is None:
            continue
        elif u == "END:VEVENT":
            events.append(cur)
            cur = alarm = None
        elif u == "BEGIN:VALARM":
            alarm = {}
        elif u == "END:VALARM":
            if alarm is not None:
                cur["alarms"].append(alarm)
            alarm = None
        else:
            p = _prop(ln)
            if p:
                name, params, val = p
                if alarm is not None:
                    alarm.setdefault(name, (params, val))
                else:
                    cur["props"].setdefault(name, []).append((params, val))
    return events


def _zone(tzid):
    tzid = WIN_TZ.get(tzid, tzid)
    if "taipei" in tzid.lower():
        return TW
    if ZoneInfo:
        for cand in (tzid, "/".join(tzid.split("/")[-2:])):
            try:
                return ZoneInfo(cand)
            except Exception:
                pass
    return TW  # 不認得的時區就當作台灣時間


def _parse_dt(val, params):
    """→ (台灣時間的 naive datetime, 是否為整天事件)"""
    val = val.strip()
    if params.get("VALUE", "").upper() == "DATE" or re.fullmatch(r"\d{8}", val):
        return datetime.strptime(val[:8], "%Y%m%d"), True
    m = re.fullmatch(r"(\d{8})T(\d{2})(\d{2})(\d{2})?(Z)?", val.upper())
    if not m:
        raise ValueError(f"無法解析時間：{val}")
    dt = datetime.strptime(m[1] + m[2] + m[3], "%Y%m%d%H%M") + timedelta(seconds=int(m[4] or 0))
    if m[5]:
        dt = dt.replace(tzinfo=timezone.utc).astimezone(TW).replace(tzinfo=None)
    elif params.get("TZID"):
        dt = dt.replace(tzinfo=_zone(params["TZID"])).astimezone(TW).replace(tzinfo=None)
    return dt, False


def _duration(s):
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", s.strip().upper())
    if not m:
        return None
    w, d, h, mi, sec = (int(x or 0) for x in m.groups()[1:])
    td = timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=sec)
    return -td if m[1] == "-" else td


def _rule(val):
    r = {}
    for part in val.split(";"):
        k, _, v = part.partition("=")
        if k:
            r[k.upper()] = v
    return r


def _byday(v):
    out = []
    for tok in v.split(","):
        m = re.fullmatch(r"([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)", tok.strip().upper())
        if m:
            out.append((int(m[1]) if m[1] else None, WD[m[2]]))
    return out


def _month_cands(y, m, byday, bymd, default_day):
    last = calendar.monthrange(y, m)[1]
    out = []
    if byday:
        for n, wd in byday:
            days = [d for d in range(1, last + 1) if date(y, m, d).weekday() == wd]
            if n is None:
                out += days
            elif days and -len(days) <= n <= len(days) and n != 0:
                out.append(days[n - 1] if n > 0 else days[n])
    elif bymd:
        out = [v if v > 0 else last + v + 1 for v in bymd]
    else:
        out = [default_day]
    return [date(y, m, d) for d in sorted(set(out)) if 1 <= d <= last]


def _gen_dates(first, rule, until, hard_end):
    """依 RRULE 產生日期清單（涵蓋 INTERVAL、COUNT、BYDAY、BYMONTHDAY、BYMONTH）。"""
    freq = rule.get("FREQ", "")
    interval = max(int(rule.get("INTERVAL") or 1), 1)
    count = int(rule["COUNT"]) if rule.get("COUNT", "").isdigit() else None
    byday = _byday(rule.get("BYDAY", ""))
    bymd = [int(x) for x in rule.get("BYMONTHDAY", "").split(",") if re.fullmatch(r"[+-]?\d+", x)]
    bymon = [int(x) for x in rule.get("BYMONTH", "").split(",") if x.isdigit()]
    limit = min(x for x in (until, hard_end) if x)
    out, i = [], 0
    while i < 20000:
        if freq == "DAILY":
            anchor = first + timedelta(days=i * interval)
            cands = [anchor]
        elif freq == "WEEKLY":
            anchor = first - timedelta(days=first.weekday()) + timedelta(weeks=i * interval)
            wds = sorted({wd for _, wd in byday}) or [first.weekday()]
            cands = [anchor + timedelta(days=w) for w in wds]
        elif freq == "MONTHLY":
            idx = first.year * 12 + first.month - 1 + i * interval
            y, mth = idx // 12, idx % 12 + 1
            anchor = date(y, mth, 1)
            cands = _month_cands(y, mth, byday, bymd, first.day)
        elif freq == "YEARLY":
            y = first.year + i * interval
            anchor = date(y, 1, 1)
            cands = []
            for mth in sorted(bymon) or [first.month]:
                cands += _month_cands(y, mth, byday, bymd, first.day)
        else:
            raise ValueError(f"不支援的重複類型：{freq or '（空）'}")
        if anchor > limit:
            break
        for d in cands:
            if d < first:
                continue
            if d > limit:
                return out
            out.append(d)
            if count and len(out) >= count:
                return out
        i += 1
    return out


def _is_simple(rule, first):
    """規則是否可直接對應 app 內建的重複（每天/週/月/年，間隔 1）。"""
    if (rule.get("INTERVAL") or "1") != "1":
        return False
    if set(rule) - {"FREQ", "INTERVAL", "UNTIL", "COUNT", "BYDAY", "BYMONTHDAY", "BYMONTH", "WKST"}:
        return False
    byday, bymd = _byday(rule.get("BYDAY", "")), rule.get("BYMONTHDAY", "")
    bymon = rule.get("BYMONTH", "")
    f = rule.get("FREQ")
    if f == "DAILY":
        return not (byday or bymd or bymon)
    if f == "WEEKLY":
        return not (bymd or bymon) and (not byday or byday == [(None, first.weekday())])
    if f == "MONTHLY":
        return not (byday or bymon) and first.day <= 28 and (not bymd or bymd == str(first.day))
    if f == "YEARLY":
        return (not byday and not (first.month == 2 and first.day == 29)
                and (not bymon or bymon == str(first.month)) and (not bymd or bymd == str(first.day)))
    return False


def _until_date(v):
    dt, all_day = _parse_dt(v, {})
    return dt.date()


def _strip_html(t):
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    return re.sub(r"</?[a-zA-Z][^>]*>", "", t)


def _first(props, name):
    return props[name][0] if props.get(name) else (None, None)


def _alarm_minutes(alarms):
    for a in alarms:
        params, val = a.get("TRIGGER", ({}, ""))
        if params.get("RELATED", "").upper() == "END":
            continue
        td = _duration(val) if val else None
        if td is not None and td < timedelta(0):
            mins = int(-td.total_seconds() // 60)
            if 1 <= mins <= 10080:  # app 最久只能提前 7 天
                return mins
    return None


def _build(item, extra_ex, valid_cats, holiday, default_cat):
    """一個 VEVENT → (事件清單, 提醒訊息清單)。"""
    P, notes = item["props"], []
    p, v = _first(P, "DTSTART")
    if v is None:
        raise ValueError("缺少開始時間")
    sdt, all_day = _parse_dt(v, p)
    p, v = _first(P, "DTEND")
    if v:
        edt, _ = _parse_dt(v, p)
    else:
        p, v = _first(P, "DURATION")
        td = _duration(v) if v else None
        edt = sdt + (td if td is not None else (timedelta(days=1) if all_day else timedelta(0)))

    if all_day:
        span = max((edt.date() - sdt.date()).days, 1)
        s_t, e_t = "00:00", "23:59"
    else:
        span = 1
        s_t = sdt.strftime("%H:%M")
        if edt.date() > sdt.date():
            e_t = "23:59"
            notes.append("跨日事件，已截到當天 23:59")
        else:
            e_t = edt.strftime("%H:%M")
        if e_t <= s_t:  # 零長度或倒反：補成 1 小時
            h = sdt + timedelta(hours=1)
            e_t = h.strftime("%H:%M") if h.date() == sdt.date() else "23:59"
            if e_t <= s_t:
                raise ValueError("時間無法轉換（開始時間太接近午夜）")

    title = _unesc(_first(P, "SUMMARY")[1] or "").strip() or "（無標題）"
    note = _strip_html(_unesc(_first(P, "DESCRIPTION")[1] or "")).strip()
    loc = _unesc(_first(P, "LOCATION")[1] or "").strip()
    if loc:
        note = (note + "\n" if note else "") + f"地點：{loc}"
    cat = default_cat
    raw_cats = _first(P, "CATEGORIES")[1]
    if raw_cats:
        for c in raw_cats.split(","):
            c = _unesc(c).strip()
            if c in valid_cats or c == holiday:
                cat = c
                break
    prio = _first(P, "PRIORITY")[1]
    important = bool(prio and prio.strip().isdigit() and 1 <= int(prio) <= 4)
    base = {"title": title, "cat": cat, "note": note[:2000], "important": important,
            "notify": _alarm_minutes(item["alarms"]), "uid": _first(P, "UID")[1] or ""}

    first = sdt.date()
    ex = set(extra_ex)
    for params, val in P.get("EXDATE", []):
        for x in val.split(","):
            if x.strip():
                try:
                    ex.add(_parse_dt(x, params)[0].date())
                except ValueError:
                    pass

    out = []

    def mk(d, **kw):
        out.append({**base, "date": d.isoformat(), "start": s_t, "end": e_t, "repeat": "無",
                    "until": "", "exdates": "", "hidden": "", **kw})

    rr = _first(P, "RRULE")[1]
    if not rr:
        for k in range(min(span, 60)):
            mk(first + timedelta(days=k))
        if span > 60:
            notes.append("連續超過 60 天，只匯入前 60 天")
        return out, notes

    rule = _rule(rr)
    if span > 1:
        notes.append("多日事件的重複規則，只匯入每次的第一天")
    until = _until_date(rule["UNTIL"]) if rule.get("UNTIL") else None
    if until and until < first:
        return out, notes
    has_end = bool(until or rule.get("COUNT"))
    if _is_simple(rule, first):
        last = until
        if rule.get("COUNT"):
            dates = _gen_dates(first, rule, until, first + timedelta(days=366 * 100))
            if len(dates) <= 1:
                mk(first)
                return out, notes
            last = dates[-1]
        mk(first, repeat=FREQ_TO_REPEAT[rule["FREQ"]], until=last.isoformat() if last else "",
           exdates=",".join(sorted(d.isoformat() for d in ex if d >= first and (not last or d <= last))))
        return out, notes

    # 複雜規則（每兩週、每週一三五、每月第二個週二…）：展開成一筆一筆的事件
    dates = [d for d in _gen_dates(first, rule, until, first + timedelta(days=366)) if d not in ex]
    if len(dates) > MAX_EXPAND:
        dates = dates[:MAX_EXPAND]
        notes.append(f"重複次數過多，只匯入前 {MAX_EXPAND} 筆")
    else:
        notes.append(f"重複規則較複雜{'且沒有結束日，只展開未來一年' if not has_end else '，已展開'}"
                     f"成 {len(dates)} 筆個別事件")
    for d in dates:
        mk(d)
    return out, notes


def parse_ics(data, existing=(), valid_cats=(), holiday="放假", default_cat="其他"):
    """解析 .ics。回傳 (新事件清單, 訊息清單)。
    與既有事件重複者略過：UID 是本 app 匯出的（id@calendar-app）且 id 已存在，或標題/日期/時間/重複都相同。"""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("big5")
        except UnicodeDecodeError:
            text = data.decode("utf-8", errors="replace")
    if "BEGIN:VCALENDAR" not in text.upper():
        return [], ["這不是有效的 .ics 檔案（找不到 BEGIN:VCALENDAR）"]
    comps = _components(_unfold(text))
    if not comps:
        return [], ["檔案裡沒有任何事件"]

    # 修改過單次的重複事件（RECURRENCE-ID）：原本那天要從主事件排除，修改後的版本另外匯入成單次事件
    overrides, items = {}, []
    for n, c in enumerate(comps, start=1):
        c["n"] = n
        status = (_first(c["props"], "STATUS")[1] or "").strip().upper()
        p, rid = _first(c["props"], "RECURRENCE-ID")
        uid = _first(c["props"], "UID")[1] or ""
        if rid:
            try:
                overrides.setdefault(uid, set()).add(_parse_dt(rid, p)[0].date())
            except ValueError:
                pass
            c["props"].pop("RRULE", None)
        if status == "CANCELLED":
            continue
        items.append(c)

    ids = {e.get("id") for e in existing if e.get("id")}
    key = lambda e: (e["title"], e["date"], e["start"], e["end"], e["repeat"])
    seen = {key(e) for e in existing if all(k in e for k in ("title", "date", "start", "end", "repeat"))}
    added, msgs = [], []
    for c in items:
        uid = _first(c["props"], "UID")[1] or ""
        if uid.endswith(UID_SUFFIX) and uid[:-len(UID_SUFFIX)] in ids:
            continue
        try:
            evs, notes = _build(c, overrides.get(uid, ()) if "RRULE" in c["props"] else (),
                                valid_cats, holiday, default_cat)
        except (ValueError, KeyError, TypeError, OverflowError) as ex:
            title = _unesc(_first(c["props"], "SUMMARY")[1] or "").strip()
            msgs.append(f"第 {c['n']} 個事件{f'「{title}」' if title else ''}：{ex}")
            continue
        for m in notes:
            msgs.append(f"第 {c['n']} 個事件「{evs[0]['title'] if evs else ''}」：{m}")
        for e in evs:
            e.pop("uid", None)
            if key(e) in seen:
                continue
            seen.add(key(e))
            added.append(e)
        if len(added) > MAX_EVENTS:
            msgs.append(f"事件超過 {MAX_EVENTS} 筆上限，後面的沒有匯入")
            return added[:MAX_EVENTS], msgs
    return added, msgs