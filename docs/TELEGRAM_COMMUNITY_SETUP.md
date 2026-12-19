# Create the real community group on Telegram (about 10 minutes)

Goal: when someone taps **Join the community**, they get a working link to a real Telegram group, and the bot can post the weekly prompt there.
You need a bot already (from @BotFather) and `TELEGRAM_BOT_TOKEN` in your `.env`.

## 1. Create the group in Telegram (you can't do this from code)

Bots cannot create groups. You create it, then add the bot.

**On the phone:** open Telegram, tap the pencil/compose button (Android) or the compose icon (iPhone), choose **New Group**.
**On desktop:** menu (☰) > **New Group**.

1. When Telegram asks you to **add members**, search for your **bot's username** (for example `domainbridge_bot`) and tick it.
   *This is the trick if "I can't create a group": Telegram needs at least one member to start a group, and you can pick your bot even if you have no contacts.*
2. Tap **Next**, name the group (for example **DomainBridge Community**), and tap **Create**.

If Telegram says the bot can't be added to groups: open **@BotFather**, send `/mybots`, choose your bot, **Bot Settings > Allow Groups?** and turn it on.

## 2. Make the bot an administrator

1. Open the group, tap the group name at the top, then the pencil (**Edit**) > **Administrators** > **Add Administrator**.
2. Choose your bot. Make sure **Invite users via link** (and **Pin messages**) are switched on. Save.

## 3. Let DomainBridge read the group and create the invite link

1. **Stop** `run_telegram.py` if it is running (two programs cannot read Telegram updates at the same time).
2. In the project folder run:

```bash
python tools/setup_group.py
```

It finds the group, checks that the bot is an admin, creates a permanent invite link, saves the link and the group id into `data/community.json`
(under `homes.all`, which every domain uses unless you give a domain its own group), and posts a welcome message with the rules in the group.

To give one domain its own group, create another group and run `python tools/setup_group.py web_frontend` (use the domain ids in `data/packs/`).

3. Start the programs again: `python run_telegram.py` and `streamlit run app_streamlit.py`.

## 4. Check that it is real

1. In the web app open the sidebar **🔧 Setup check** > **Run setup check**. The "Group" line should be ✅ and say the bot is an administrator.
2. In the web app go to **Community > Join the community**, create a nickname and PIN. The last message should contain the `https://t.me/+...` link.
3. Open that link on **another Telegram account** (a friend's phone, or a second account) and join. The bot should post a welcome message in the group.
4. Link your own Telegram: **Community > Get Telegram notifications**, then send `/link CODE` to the bot. The bot replies "Linked!" and shows the group link.
5. On Monday (or any time you test by changing your computer's date), `run_telegram.py` posts the weekly focus in the group.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| "I can't see any group yet" | The bot must be a member. Remove it and add it again, and make sure `run_telegram.py` is stopped. |
| "The bot is 'member'... Make it an administrator" | Step 2: add the bot as an administrator with "Invite users via link". |
| "Could not create an invite link: not enough rights" | Same as above: the admin permission is missing. |
| Conflict: terminated by other getUpdates request | Two programs are running with the same bot token. Stop `run_telegram.py`, or any old copy, then retry. |
| "Webhook is set" in the setup check | Run `python tools/setup_group.py --delete-webhook`. |
| You want the group id by hand | Start `run_telegram.py` and type `/chatid` in the group. The bot replies with the id (a negative number). |

## Running the community well

- Pin the rules (the welcome message does this). Ask one or two trusted people to be moderators.
- Beginners and money scams go together: remove anyone who sells courses or asks for private details, and remind members never to share PINs or passwords.
- Start with one group for everyone; split by domain once a domain has enough active members.
