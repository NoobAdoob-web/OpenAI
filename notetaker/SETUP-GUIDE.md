# Notetaker: step-by-step setup guide

Follow these steps in order. You don't need any technical knowledge. Set aside **about 1 hour**,
most of which is waiting for downloads.

**What you'll end up with**
- A notetaker that joins your **Google Meet** and **Microsoft Teams** calls and writes minutes that show **who said what**.
- A **Telegram bot** on your phone: paste a meeting link and the notetaker joins. You get a message when the notes are ready.
- The Notetaker page on your **phone**, from anywhere (optional).
- **Nothing installed on your work laptop.** Everything runs on your personal laptop.

**You need**
- Your **personal laptop** (Mac or Windows) with **16 GB of memory** and **at least 20 GB of free space**
- Your **phone** with Telegram (free)
- Good internet for the first setup (about 8 GB of downloads)

> ✅ Tick each box as you go.

---

## Part 1: Get your laptop ready (5 minutes)

- [ ] **1.1 Check your laptop's memory**
  - **Mac:** Apple menu  → **About This Mac** → look at **Memory**.
  - **Windows:** **Start** → **Settings** → **System** → **About** → look at **Installed RAM**.
  - You need **16 GB** or more.

- [ ] **1.2 Stop the laptop from sleeping while it's plugged in.** The notetaker only works while the laptop is awake.
  - **Mac:** **System Settings** → **Battery** (or **Energy**) → **Options** → turn on
    **"Prevent automatic sleeping on power adapter when the display is off"**.
  - **Windows:** **Start** → **Settings** → **System** → **Power & battery** → **Screen, sleep & hibernate timeouts** →
    set **"When plugged in, put my device to sleep after"** to **Never**.
  - On meeting days, **keep the laptop plugged in with the lid open.** Closing the lid usually makes it sleep.

---

## Part 2: Install Docker Desktop (15 minutes)

Docker is free software that runs the notetaker's "mini computer" inside your laptop.

- [ ] **2.1** Go to **https://www.docker.com/products/docker-desktop/** and click **Download Docker Desktop**.
  - **Mac:** pick **"Mac with Apple chip"** if your About This Mac shows *Chip: Apple M1/M2/M3/M4*.
    Pick **"Mac with Intel chip"** if it shows *Processor: Intel*.
  - **Windows:** pick **"Windows – AMD64"**.
- [ ] **2.2 Install it**
  - **Mac:** open the downloaded `Docker.dmg` and drag **Docker** into **Applications**. Then open **Docker** from Applications.
  - **Windows:** run `Docker Desktop Installer.exe` and keep the default options (including **"Use WSL 2"**).
    **Restart the laptop** when it asks.
- [ ] **2.3** Open Docker Desktop. Accept the terms. When it asks you to sign in, click **Skip** or
  **Continue without signing in**. You can also skip any survey.
- [ ] **2.4** Wait until the bottom-left corner of Docker Desktop shows **"Engine running"** (a green dot).
- [ ] **2.5** In Docker Desktop, click **⚙️ Settings** → **General** → tick **"Start Docker Desktop when you sign in to your computer"** → **Apply**.

> ℹ️ **Windows:** if Docker says *"Virtualization is not enabled"* or *"WSL needs updating"*, see **Troubleshooting** at the end.
>
> ℹ️ **About Docker's licence:** Docker Desktop is free for personal use. Docker's terms require large
> companies to pay for it when it's used for their work. If that's a concern, the free alternative
> **Rancher Desktop** (https://rancherdesktop.io, choose the "dockerd (moby)" engine during setup) works the same way with these steps.

---

## Part 3: Install Ollama, the AI that writes minutes (5 minutes)

- [ ] **3.1** Go to **https://ollama.com/download** and download Ollama for your laptop.
- [ ] **3.2** Install it.
  - **Mac:** open the download and move **Ollama** to Applications.
  - **Windows:** run the installer.
- [ ] **3.3** Open **Ollama** once. A small llama icon appears in your menu bar (Mac) or system tray (Windows).
  It then starts by itself whenever the laptop starts.

You don't need to download an AI model. Notetaker does that automatically (about 4.7 GB) after your first meeting.

---

## Part 4: Download Notetaker (5 minutes)

- [ ] **4.1** On your personal laptop, sign in to **GitHub** in your web browser. The project is in your private repository.
- [ ] **4.2** Open this link to download the latest version as a ZIP file:
  **https://github.com/NoobAdoob-web/OpenAI/archive/refs/heads/claude/ecstatic-einstein-2gw4wf.zip**
- [ ] **4.3** Unzip it. Double-click the ZIP on Mac. On Windows, right-click → **Extract All**.
- [ ] **4.4** Inside, find the folder called **`notetaker`**. Move it into your **Documents** folder.

---

## Part 5: Start Notetaker and create your PIN (15 minutes the first time)

- [ ] **5.1** Make sure Docker Desktop shows **"Engine running"**.
- [ ] **5.2** Open the `notetaker` folder and double-click the start file:
  - **Mac:** **`Start Notetaker (Mac).command`**
    - If the Mac says it *"can't be opened"* or is *"from an unidentified developer"*: click **Done**, then go to
      **System Settings** → **Privacy & Security**, scroll down, and click **Open Anyway** next to the message about the file.
      Double-click it again and click **Open**.
    - Still blocked? Open the **Terminal** app, type `bash ` (with a space), drag the start file into the
      Terminal window, and press **Enter**.
  - **Windows:** **`Start Notetaker (Windows).bat`**
    - If you see *"Windows protected your PC"*, click **More info** → **Run anyway**.
- [ ] **5.3** A window with lots of text appears. That's normal. **The first time takes 5–10 minutes.**
  When it's done, your browser opens **http://localhost:8080** by itself.
- [ ] **5.4 Choose a PIN** of 6–12 digits, type it twice, and click **Save PIN and continue**.
  You'll use this PIN on your laptop and phone, so remember it.
- [ ] **5.5** **Bookmark** the page (http://localhost:8080).
- [ ] **5.6** Click **Settings** (top right). Change **"Notetaker's name in meetings"** to something people will recognise,
  e.g. **Nisheeth's Notetaker**. Click **Save**.

---

## Part 6: Set up the Telegram bot (10 minutes)

This lets you send meeting links from your phone, and tells you when the bot joins and when notes are ready.

- [ ] **6.1** Install **Telegram** on your phone (App Store or Google Play) and sign up with your phone number.
- [ ] **6.2** In Telegram, tap the search icon and search for **BotFather**. Open the one with the **blue tick ✔️**.
- [ ] **6.3** Tap **Start**, then send the message: `/newbot`
- [ ] **6.4** BotFather asks for a **name**. Send something like: `Nisheeth Notetaker`
- [ ] **6.5** BotFather asks for a **username**. It must end in `bot` and nobody else can already have it,
  e.g. `nisheeth_notes_bot`. If it's taken, try another.
- [ ] **6.6** BotFather replies with a long **token** that looks like `7123456789:AAH4kd9…`.
  **Copy it.** Treat it like a password and don't share it.
  - To get it onto your laptop easily: on the laptop, open **https://web.telegram.org**, sign in, open BotFather and copy the token there.
- [ ] **6.7** On the laptop, open Notetaker → **Settings** → **Telegram**. Paste the token and click **Connect**.
  It should show **Bot: @your_bot · Working**.
- [ ] **6.8** On your phone, search Telegram for **your bot's username** (e.g. `@nisheeth_notes_bot`), open it and tap **Start**.
- [ ] **6.9** Send it the **6-digit code** shown in Notetaker's Settings. The bot replies **"✅ Connected!"**

> 🔒 **Privacy choice:** in Settings → Telegram, the switch **"Send the full minutes and transcript to Telegram"** is **off** by default.
> When it's off, Telegram only says "notes are ready", and the notes stay on your laptop.
> Turn it on only if you're comfortable with meeting content passing through Telegram, for example for non-confidential calls.

**Using the bot:**
| Send this | What happens |
|---|---|
| A Meet or Teams link | The notetaker joins right away |
| Link + words, e.g. `https://meet.google.com/abc-defg-hij Acme weekly` | Joins, and names the meeting "Acme weekly" |
| Link + `in 10` | Joins in 10 minutes |
| `/status` | What the notetaker is doing |
| `/stop` | Make it leave a call |
| `/last` | The most recent meeting's notes |

> 💡 **Copying a Teams link from Outlook on your phone:** open the invite, press and hold
> **"Join the meeting now"** → **Copy link**, then paste it to your bot.

---

## Part 7 (optional): Open Notetaker on your phone from anywhere (10 minutes)

Telegram covers sending links and getting notes. Do this part if you also want to **browse all your notes on your phone**.
It uses **Tailscale**, a free app that securely links *your own* devices. Nothing goes on your work laptop.

- [ ] **7.1** On your **personal laptop**, go to **https://tailscale.com/download**, install Tailscale and **sign in**
  (with Google or Microsoft, using your personal account).
- [ ] **7.2** On your **phone**, install **Tailscale** from the App Store or Google Play and sign in with the **same account**.
  Allow the VPN permission when asked. This is Tailscale's private link, not a normal VPN.
- [ ] **7.3** In the Tailscale app on your phone, find your **laptop** in the list. Note its address, which starts with **100.**
  (e.g. `100.101.102.103`).
- [ ] **7.4** In your phone's browser, open **`http://100.101.102.103:8080`**, using your laptop's address. Enter your **PIN**.
- [ ] **7.5** Add it to your home screen so it works like an app:
  - **iPhone (Safari):** Share button → **Add to Home Screen**.
  - **Android (Chrome):** ⋮ menu → **Add to Home screen**.

> At home on the same Wi-Fi, this also works without Tailscale, using your laptop's Wi-Fi address. Tailscale is just simpler because one address works everywhere.

---

## Part 8: Your first test (10 minutes)

- [ ] **8.1** On your phone, open **Google Meet** with your **personal Gmail** and start a new meeting (**New meeting → Start an instant meeting**).
- [ ] **8.2** Copy the meeting link and send it to **your Telegram bot**.
- [ ] **8.3** Within about 30 seconds, Meet shows **"Nisheeth's Notetaker wants to join"**. Tap **Admit**.
  Telegram says **"✅ joined… taking notes"**.
- [ ] **8.4** Talk for a minute. Say something like *"Let's launch the campaign on the 15th. Priya will send the plan by Friday."*
- [ ] **8.5** End the call for everyone. Telegram says the meeting is over.
- [ ] **8.6** The first time, wait **5–10 minutes**, because the speech and AI models are being downloaded. Later meetings are faster.
  Telegram says **"✅ Notes are ready"**. Open Notetaker to read them.
- [ ] **8.7** Repeat with a **Teams** meeting if you can. Ask a colleague or client who hosts one to admit the notetaker.

🎉 **You're set up.** If anything didn't work, open the meeting in Notetaker → **Details** → **What the bot saw**.
That screenshot shows exactly where it got stuck, so share it to get it fixed.

---

## Everyday use: cheat sheet

1. **Before a call:** send the meeting link to your Telegram bot, or paste it on the Notetaker page.
2. **In the call:** someone clicks **Admit** for the notetaker. At the start, say *"I've got an AI notetaker on, is that OK?"*
3. **Don't need notes this time?** Don't send it. For meetings already added, flip the switch to **Off**.
4. **Want it to leave early?** Tap **Leave now** in Telegram, or flip the switch off.
5. **After the call:** Telegram tells you when notes are ready. Open them to copy the minutes or the follow-up email.

**Who said what:** the notetaker turns on the meeting's live captions to see who's talking, so the transcript shows
`Priya: …`, `Rahul: …`. If a meeting doesn't allow captions, you still get the transcript, just without names.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| **http://localhost:8080 won't open** | Open Docker Desktop and wait for "Engine running", then double-click the Start file again. |
| **Forgot your PIN** | Open the `notetaker` folder, open the `.env` file with TextEdit (Mac) or Notepad (Windows), change `RESET_PIN=no` to `RESET_PIN=yes`, save, and run the Start file. Create a new PIN, then change it back to `no` and run Start again. *(Mac: the `.env` file is hidden. Press **Cmd + Shift + .** in Finder to show it.)* |
| **"Minutes AI: not running"** at the top of the page | Open the Ollama app. Then open the meeting and click **Write minutes again**. |
| **The bot says "Couldn't join"** | Open **Details → What the bot saw**. Usually the meeting doesn't allow guests, or nobody admitted the bot within 15 minutes. |
| **Telegram bot doesn't reply** | Check that the laptop is awake and Docker is running. In Notetaker → Settings → Telegram, the status should say **Working**. |
| **Phone can't open the page (Tailscale)** | Make sure Tailscale is **connected** on both phone and laptop, and that you typed `http://` (not https) and `:8080` at the end. On Windows, if Windows Firewall asks whether to allow Docker, click **Allow**. |
| **Windows: "Virtualization is not enabled"** | Virtualisation has to be switched on in the laptop's start-up settings (BIOS). Search the web for *"enable virtualization"* plus your laptop model, or ask someone technical to help with this one step. |
| **Windows: "WSL needs updating"** | Open **Command Prompt** and type `wsl --update`, press Enter, then restart. |
| **Laptop was asleep and a meeting was missed** | It shows as **Missed**. Check the sleep settings in Part 1.2. |

### Updating to a new version later
1. Double-click **Stop Notetaker**.
2. Download the new ZIP (same link as step 4.2) and unzip it.
3. From your **old** `notetaker` folder, copy the **`data`** folder (your notes) and the **`.env`** file (your settings) into the **new** `notetaker` folder.
4. Replace the old folder with the new one, then double-click **Start Notetaker**.
