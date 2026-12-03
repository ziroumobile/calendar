"""好友功能：用帳號直接邀請，對方接受後，「共同空閒」可直接選好友，不用互傳 CSV。

隱私：好友只會被讀取「忙碌時段」（日期、時間、重複規則），標題與備註完全不會取出。
資料表 friends（見 friends_setup.sql）：requester 邀請 addressee，status = pending / accepted。
"""

TABLE = "friends"
# 只取算「有沒有空」需要的欄位，不碰 title / note
_BUSY_COLS = "id,date,start_time,end_time,cat,repeat,repeat_until,exdates,hidden_dates"


def _rows(sb, me):
    out = sb.table(TABLE).select("*").eq("requester", me).execute().data
    inn = sb.table(TABLE).select("*").eq("addressee", me).execute().data
    return out, inn


def overview(sb, me):
    """回傳 (好友清單, 收到的邀請, 我送出的邀請)，皆為帳號名稱 list。"""
    out, inn = _rows(sb, me)
    friends = {r["addressee"] for r in out if r["status"] == "accepted"} | \
              {r["requester"] for r in inn if r["status"] == "accepted"}
    incoming = {r["requester"] for r in inn if r["status"] == "pending"}
    outgoing = {r["addressee"] for r in out if r["status"] == "pending"}
    return sorted(friends), sorted(incoming), sorted(outgoing)


def list_friends(sb, me):
    return overview(sb, me)[0]


def send_request(sb, me, target):
    """送出好友邀請。回傳 (成功與否, 訊息)。對方若已先邀請你，會直接成為好友。"""
    target = (target or "").strip()
    if not target:
        return False, "請輸入對方帳號"
    if target == me:
        return False, "不能加自己為好友"
    if not sb.table("users").select("username").eq("username", target).execute().data:
        return False, f"找不到帳號「{target}」"
    out, inn = _rows(sb, me)
    for r in out:
        if r["addressee"] == target:
            return False, ("你們已經是好友" if r["status"] == "accepted"
                           else "已經送出邀請，等對方接受")
    for r in inn:
        if r["requester"] == target:
            if r["status"] == "accepted":
                return False, "你們已經是好友"
            accept(sb, me, target)
            return True, f"「{target}」也邀請了你，你們現在是好友了"
    sb.table(TABLE).insert({"requester": me, "addressee": target, "status": "pending"}).execute()
    return True, f"已向「{target}」送出邀請"


def accept(sb, me, requester):
    (sb.table(TABLE).update({"status": "accepted"})
       .eq("requester", requester).eq("addressee", me).eq("status", "pending").execute())


def remove(sb, me, other):
    """拒絕邀請 / 取消邀請 / 解除好友，三者都是刪除雙方之間的紀錄。"""
    sb.table(TABLE).delete().eq("requester", me).eq("addressee", other).execute()
    sb.table(TABLE).delete().eq("requester", other).eq("addressee", me).execute()


def busy_events(sb, me, friend):
    """讀取好友的忙碌時段（格式同 app.py 的事件，但標題一律是「忙碌」）。
    不是已接受的好友就回傳空清單。"""
    if friend not in list_friends(sb, me):
        return []
    rows = sb.table("events").select(_BUSY_COLS).eq("username", friend).execute().data
    return [{"id": r["id"], "title": "忙碌", "date": r["date"], "start": r["start_time"][:5],
             "end": r["end_time"][:5], "cat": r["cat"], "repeat": r["repeat"] or "無",
             "until": r.get("repeat_until") or "", "note": "", "important": False,
             "notify": None, "exdates": r.get("exdates") or "",
             "hidden": r.get("hidden_dates") or ""} for r in rows]