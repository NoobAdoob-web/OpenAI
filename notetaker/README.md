# Notetaker

Notetaker is your own meeting notetaker. It sends a bot to your **Google Meet** and **Microsoft Teams**
calls, records what's said, turns the speech into text, and writes **minutes**: summary, decisions,
action items and a ready-to-send follow-up email.

Everything runs **on your own laptop**. Nothing is uploaded to any outside service, it's free,
and **nothing needs to be installed on your work laptop**.

```
You send a meeting link (Telegram or the Notetaker page)
   ──►  The bot joins as "Notetaker" (the host clicks Admit)
   ──►  It records the call and reads the live captions to see who is speaking
   ──►  When the call ends: transcript with names, then AI minutes
   ──►  Telegram tells you the notes are ready
```

**Features**
- Joins **Google Meet** and **Microsoft Teams** as a guest
- **On/off switch** for every meeting, plus a default for new ones
- **Who said what:** transcript lines like `Priya: …`, and action items with the right owners
- Minutes: summary, decisions, action items, open questions and a follow-up email
- **Telegram bot:** paste a link to send the notetaker, get "joined" and "notes ready" messages, and a Leave button
- **Phone access** with a PIN, and installable on your phone's home screen
- "Copy for Copilot" if you'd rather have Microsoft Copilot write the minutes

## Setting it up

👉 **Follow [SETUP-GUIDE.md](SETUP-GUIDE.md)**. It covers every click, for Mac and Windows, in about an hour.

## Using it every day

1. **Send the meeting link** to your Telegram bot, or paste it on the Notetaker page.
   Links copied from Outlook ("Safe Links") work too.
2. **Choose when.** Leave **"Starts at"** empty to send the bot right now, or pick the meeting time.
   The bot joins 1 minute early.
3. **Use the switch.** **Send the notetaker** can be turned **On or Off for each meeting**, at any time.
   Turning it **off during a call** makes the bot leave, and you still get notes for what it heard.
4. **Admit the bot.** In the meeting, the host sees **"Notetaker" asking to join**. Click **Admit**.
5. **Read the notes.** After the call, the meeting shows *Transcribing → Writing minutes → Notes ready*.
   Click **Open notes**.

In the notes window you can:
- **Copy minutes** to paste into an email or document.
- **Copy for Copilot**, which copies the minutes prompt plus the transcript so you can paste it into Microsoft Copilot instead.
- **Download notes** as a file, and **Download recording**.
- **Write minutes again** or **Transcribe again** if something didn't come out right.
- Open **What the bot saw** for a screenshot of the bot's screen. It's the first place to look if the bot couldn't join.

The bot leaves by itself when the meeting ends, after 10 minutes of silence, or after 3 hours.
You can change these limits in `.env`.

### Settings
Click **Settings** (top right) to:
- change the bot's name, for example **"Nisheeth's Notetaker"**. Everyone in the meeting sees this name.
- choose whether new meetings have the notetaker **on or off by default**.

More options are in the **`.env`** file in the Notetaker folder. Open it with Notepad or TextEdit,
save it, then run the Start file again:

| Setting | What it does |
|---|---|
| `DATA_DIR` | Where notes and recordings are saved. Point it at an **external SSD**, e.g. `DATA_DIR=/Volumes/MySSD/notetaker-data` (Mac) or `DATA_DIR=E:/notetaker-data` (Windows). |
| `WHISPER_MODEL` | Speech-to-text accuracy: `small` (default) or `medium` (more accurate, 2–3× slower). |
| `WHISPER_LANGUAGE` | `auto`, or fix it, e.g. `en` or `hi`. |
| `TRANSLATE_TO_ENGLISH` | `true` writes the transcript in English even when people speak Hindi. |
| `OLLAMA_MODEL` | Which AI writes the minutes (default `qwen2.5:7b`). |
| `MAX_PARALLEL_MEETINGS` | How many calls the bot can attend at once (default 2). |
| `RESET_PIN` | Set to `yes` if you forget your PIN (see the setup guide). |

---

## Good to know

- **Your laptop must be on and awake during meetings**, with Docker Desktop running. Plug it in and
  stop it from sleeping during working hours.
- **Speed:** on a typical 16 GB laptop, a 1-hour call takes roughly 10–20 minutes to transcribe,
  plus a few minutes for the minutes.
- **Speaker names** come from the meeting's live captions, which the bot turns on for itself (only the
  bot sees them). If captions aren't available in a meeting, the transcript has no names.
- **Telling people:** the bot is always visible as a participant and must be admitted. It's still
  good practice to say "I've got an AI notetaker on, is that OK?" at the start. Laws and company
  policies on recording differ.
- **Meetings that block guests:** some organisations don't allow guests, or only allow signed-in
  accounts. The bot can't join those, and the app tells you why.
- **When Meet or Teams change their screens**, the bot may stop finding a button. Check **What the bot saw**,
  then share the screenshot so the bot can be updated.

## Troubleshooting

| Problem | What to do |
|---|---|
| The page at localhost:8080 doesn't open | Make sure Docker Desktop is running, then double-click the Start file again. |
| "Minutes AI: not running" | Open the Ollama app. Then open the meeting and click **Write minutes again**. |
| The bot said "Couldn't join" | Open **Details → What the bot saw** to see the screen it was stuck on. |
| The bot is in the call but nothing was transcribed | Check that the call actually had sound, then try **Transcribe again**. |
| You want to stop everything | Double-click the **Stop Notetaker** file. Your notes are kept. |

---

## What's next (roadmap)

1. ✅ **Phase 1:** Google Meet and Teams bot, on/off switch for each meeting, transcript and minutes, all on your laptop.
2. ✅ **Phase 2:** speaker names, Telegram bot, phone access with PIN.
3. **Next:** search across all meetings, auto-add meetings from your personal Google Calendar,
   save minutes to Google Drive or OneDrive.
4. **Team version:** sign-in for each colleague, with their own meetings and bot name, running on a shared machine.
