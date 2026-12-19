"""Telegram companion (free, standard library only). It is NOT a second chat app: the web app is where people talk to DomainBridge.
Telegram carries the community: study-buddy invitations (with Accept / Decline), session reminders, and the weekly prompt in the home groups.
Members opt in by linking with a one-time code (/link CODE) and can stop with /stop."""
import json
import time
import urllib.error
import urllib.request
from core import config, notifications
from core.engine import Reply, Session
from core.voice import _multipart  # noqa: F401  (kept for future file sends)


class TelegramSender:
    def __init__(self, token, api=None):
        self.token, self._api = token, api

    def api(self, method, payload=None):
        if self._api:
            return self._api(method, payload or {})
        req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/{method}", data=json.dumps(payload or {}).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": config.USER_AGENT}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except (urllib.error.URLError, OSError, ValueError) as e:
            return {"ok": False, "error": str(e)}

    @staticmethod
    def keyboard(choices):
        rows, row = [], []
        for c in choices:
            btn = {"text": c.label[:60], "callback_data": c.id[:64]}
            if len(c.label) > 24:
                rows.append([btn])
            else:
                row.append(btn)
                if len(row) == 2:
                    rows.append(row)
                    row = []
        if row:
            rows.append(row)
        return {"inline_keyboard": rows}

    def send(self, chat_id, reply):
        ok = True
        msgs = list(reply.messages) or [""]
        for i, text in enumerate(msgs):
            payload = {"chat_id": chat_id, "text": text[:3900]}
            if getattr(reply, "thread_id", 0):
                payload["message_thread_id"] = reply.thread_id
            if i == len(msgs) - 1 and reply.choices:
                payload["reply_markup"] = self.keyboard(reply.choices)
            ok = ok and bool(self.api("sendMessage", payload).get("ok"))
        return ok


def make_notifier(engine, sender):
    """engine.notifier: deliver a Reply to a member through their linked Telegram chat."""
    def notify(member_key, reply):
        m = engine.community.member(member_key)
        return bool(m and m.get("tg_chat") and sender.send(m["tg_chat"], reply))
    return notify


class TelegramBot(TelegramSender):
    def __init__(self, token, engine, api=None):
        super().__init__(token, api)
        self.engine = engine
        engine.notifier = make_notifier(engine, self)

    HELP = ("I'm the DomainBridge companion. I send your study-buddy invitations and session reminders.\n"
            "In the DomainBridge web app: sign in to the community and choose 'Get Telegram notifications' to get a code, then send it here as /link CODE.\n"
            "Send /stop any time to turn notifications off.")

    def handle_update(self, upd):
        cq = upd.get("callback_query")
        if cq:
            chat_id = cq["message"]["chat"]["id"]
            self.api("answerCallbackQuery", {"callback_query_id": cq["id"]})
            self.api("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": cq["message"]["message_id"], "reply_markup": {"inline_keyboard": []}})
            data = cq.get("data", "")
            m = self.engine.storage.member_by_chat(chat_id)
            if not m or not data.startswith(("community:accept:", "community:decline:", "rem:")):
                return self.send(chat_id, Reply(messages=["Link your account first: send /link CODE (get the code in the web app)."]))
            s = Session(f"tg:{chat_id}", "telegram", {"member": m["key"]})
            return self.send(chat_id, self.engine.on_choice(s, data))
        msg = upd.get("message")
        if not msg:
            return False
        group = msg["chat"].get("type") in ("group", "supergroup")
        if msg.get("new_chat_members") and group:
            names = ", ".join(m.get("first_name", "friend") for m in msg["new_chat_members"] if not m.get("is_bot"))
            return self.send(msg["chat"]["id"], Reply(messages=[f"Welcome {names}! 🌉 Introduce yourself: what are you learning, and what's your biggest challenge right now? Please be kind and never share passwords, PINs or phone numbers."])) if names else False
        if "text" not in msg:
            return False
        chat_id, text = msg["chat"]["id"], msg["text"].strip()
        if group and not text.startswith("/chatid"):
            return False                                     # never chatter in the community group
        cmd, _, arg = text.partition(" ")
        cmd = cmd.split("@")[0].lower()
        if cmd == "/chatid":
            thread = msg.get("message_thread_id")
            return self.send(chat_id, Reply(messages=[f"This chat's id is {chat_id}." + (f" This topic's id is {thread}." if thread else "") + " (setup_group.py reads it for you.)"],
                                            thread_id=thread or 0))
        if cmd == "/link":
            m = self.engine.community.link(arg.strip(), chat_id) if arg.strip() else None
            if not m:
                return self.send(chat_id, Reply(messages=["That code isn't valid or has expired. Get a new one in the web app."]))
            home = self.engine.community.home_for(m["domain_id"])
            return self.send(chat_id, Reply(messages=[f"Linked! You'll get notifications as {m['alias']}. Send /stop to turn them off."
                                                       + (f"\nJoin the community group: {home['link']}" if home["link"] else "")
                                                       + (f"\nThen open your topic: {home['topic_link']}" if home["topic_link"] else "")]))
        if cmd == "/stop":
            m = self.engine.storage.member_by_chat(chat_id)
            if m:
                self.engine.community.unlink(m["key"])
            return self.send(chat_id, Reply(messages=["Notifications are off. Your community profile is unchanged."]))
        return self.send(chat_id, Reply(messages=[self.HELP]))

    def run_polling(self, poll_seconds=25, tick_every=60):
        offset, last = None, 0
        print("DomainBridge Telegram companion is running. Press Ctrl+C to stop.")
        while True:
            res = self.api("getUpdates", {"offset": offset, "timeout": poll_seconds})
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                try:
                    self.handle_update(upd)
                except Exception as e:           # one bad update must never stop the companion
                    print("update failed:", type(e).__name__, e)
            if time.time() - last >= tick_every:
                last = time.time()
                try:
                    notifications.tick(self.engine, self.send)
                except Exception as e:
                    print("tick failed:", type(e).__name__, e)
            if not res.get("ok"):
                time.sleep(3)
