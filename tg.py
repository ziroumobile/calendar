"""Telegram Bot 通知（app 的綁定／測試訊息與排程的 notify.py 共用），只用標準函式庫。
需要向 @BotFather 申請 bot token，見 NOTIFY_SETUP.md。"""
import json
import urllib.error
import urllib.request


def _call(token, method, **params):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(params).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    # 錯誤訊息只帶 Telegram 的說明，不帶網址（網址裡有 token）
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as ex:
        try:
            desc = json.load(ex).get("description", "")
        except ValueError:
            desc = ""
        raise RuntimeError(f"Telegram {method} 失敗（{ex.code}）{desc}") from None
    except urllib.error.URLError as ex:
        raise RuntimeError(f"連不到 Telegram：{ex.reason}") from None


def send_telegram(token, chat_id, text):
    _call(token, "sendMessage", chat_id=chat_id, text=text[:4096])


def bot_username(token):
    return _call(token, "getMe")["username"]


def find_chat_id(token, code):
    """找出誰對 bot 送了「/start <code>」，回傳他的 chat id；找不到回傳 None。"""
    # offset=-100：只看最新的 100 則，避免舊訊息堆積後看不到剛送出的那則
    for u in reversed(_call(token, "getUpdates", offset=-100)):
        m = u.get("message") or {}
        if m.get("chat", {}).get("type") == "private" and m.get("text", "").strip() == f"/start {code}":
            return str(m["chat"]["id"])
    return None
