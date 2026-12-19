"""Turn a Telegram group you created into the real community home group:
    1. create the group in Telegram and add your bot to it (see docs/TELEGRAM_COMMUNITY_SETUP.md)
    2. STOP run_telegram.py (two programs cannot read Telegram updates at once)
    3. python tools/setup_group.py            (or: python tools/setup_group.py web_frontend)
It finds the group, checks the bot is an admin, creates the invite link, saves both into data/community.json,
and posts the welcome message and rules in the group. Use '--delete-webhook' if a webhook is blocking updates."""
import json
import sys
sys.path.insert(0, ".")
from channels.telegram import TelegramSender
from core import config, groupsetup

args = [a for a in sys.argv[1:] if not a.startswith("--")]
domain = args[0] if args else "all"
if not config.TELEGRAM_BOT_TOKEN:
    raise SystemExit("Set TELEGRAM_BOT_TOKEN in .env first.")
tg = TelegramSender(config.TELEGRAM_BOT_TOKEN)
me = tg.api("getMe")
if not me.get("ok"):
    raise SystemExit(f"Telegram rejected the token: {me.get('description') or me.get('error')}")
bot = me["result"]
print(f"Bot: @{bot['username']}")
if "--delete-webhook" in sys.argv:
    print("Webhook removed:", tg.api("deleteWebhook").get("ok"))
groups = groupsetup.find_groups(tg.api)
if not groups:
    raise SystemExit("I can't see any group yet.\n- Make sure the bot is a member of your group.\n- If you just added it, remove it and add it again, then run this again.\n- Stop run_telegram.py while running this tool.")
for i, g in enumerate(groups, 1):
    print(f"  {i}. {g['title']}  (id {g['id']})")
pick = groups[0] if len(groups) == 1 else groups[int(input("Which group? Number: ")) - 1]
admin, mem = groupsetup.bot_is_admin(tg.api, pick["id"], bot["id"])
if not admin:
    raise SystemExit(f"The bot is '{mem.get('status', 'not in the group')}' in '{pick['title']}'. Make it an administrator (group name > Administrators > Add) with 'Invite users via link' allowed, then run this again.")
link, err = groupsetup.make_invite_link(tg.api, pick["id"])
if not link:
    raise SystemExit("Could not create an invite link: " + err)
groupsetup.write_home(config.COMMUNITY_PATH, domain, link, pick["id"])
topic_id = 0
is_forum, can_topics = groupsetup.forum_status(tg.api, pick["id"], bot["id"])
if is_forum:
    if not can_topics:
        print("\nTopics are on, but the bot cannot manage topics. In the group: Administrators > your bot > switch on 'Manage topics', then run this again to create them.")
    else:
        from core.domain import DomainRegistry
        reg = DomainRegistry()
        data = json.loads(open(config.COMMUNITY_PATH, encoding="utf-8").read())["homes"]
        existing = {"general": data.get("all", {}).get("topics", {}),
                    "domains": {d: int(h["telegram_topic_id"]) for d, h in data.items() if str(h.get("telegram_topic_id") or "").isdigit() and d != "all"}}
        topics, errs = groupsetup.create_topics(tg.api, pick["id"], {d: p.label for d, p in reg.packs.items()}, existing)
        groupsetup.write_topics(config.COMMUNITY_PATH, pick["id"], topics)
        topic_id = topics["general"].get("announcements", 0)
        print(f"Topics ready: {len(topics['general'])} general + {len(topics['domains'])} domain topics.")
        for e in errs:
            print("  could not create:", e)
else:
    print("\nThis group does not use Topics yet. In Telegram: group name > Edit > Topics (switch on), then run this again to create the topics.")
posted = tg.api("sendMessage", {"chat_id": pick["id"], "text": groupsetup.WELCOME, **({"message_thread_id": topic_id} if topic_id else {})})
if posted.get("ok"):
    tg.api("pinChatMessage", {"chat_id": pick["id"], "message_id": posted["result"]["message_id"]})
print(f"\nDone. '{pick['title']}' is now the community home for '{domain}'.\nInvite link: {link}\nSaved to data/community.json. Restart the web app and run_telegram.py.")
