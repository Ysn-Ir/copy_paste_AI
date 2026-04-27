# ClipboardAI 🤖📋

A lightweight Python background utility that lets you send any copied text to an AI model and paste the answer back — all without leaving your current window.

---

## How It Works

```
Copy any text  →  Press Ctrl+Alt+Space  →  Paste → get the AI answer
```

1. **Copy** any text to your clipboard.
2. Press **`Ctrl+Alt+Space`** — a notification pops up: *"Sending to AI…"*
3. The app sends your clipboard to Gemini (or Groq / OpenAI).
4. The AI answer **overwrites your clipboard** — another notification: *"Done — answer copied!"*
5. **Paste** anywhere you like (`Ctrl+V`).
6. Press **`Ctrl+Alt+Z`** to undo and get your original clipboard back.

---

## Quick Setup (5 minutes)

### 1 — Install dependencies

```bash
cd path\to\copy-paste
pip install -r requirements.txt
```

### 2 — Create your `.env` file

```bash
copy .env.example .env
```

Open `.env` and paste **at least one** API key:

| Backend | Key variable | Where to get it |
|---------|-------------|-----------------|
| **Google Gemini** ⭐ | `GEMINI_API_KEY` | [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey) — free, no billing |
| Groq | `GROQ_API_KEY` | [console.groq.com/keys](https://console.groq.com/keys) — free tier |
| OpenAI | `OPENAI_API_KEY` | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) |

### 3 — (Optional) Edit `config.json`

The defaults work out of the box with Gemini. Change anything you like:

```json
{
  "backend": "gemini",           // gemini | groq | openai
  "model":   "gemini-2.0-flash", // see comments in config.json for alternatives
  "system_prompt": "Answer concisely and clearly in the same language as the question.",
  "hotkey":       "ctrl+alt+space",
  "hotkey_undo":  "ctrl+alt+z",
  "timeout_seconds": 10,
  "log_file": "log.txt"
}
```

### 4 — Run it

```bash
python main.py
```

You'll see something like:
```
2026-04-27 12:00:00  INFO     ClipboardAI started.
2026-04-27 12:00:00  INFO       Main hotkey : <ctrl>+<alt>+<space>
2026-04-27 12:00:00  INFO       Undo hotkey : <ctrl>+<alt>+<z>
2026-04-27 12:00:00  INFO       Backend     : gemini
2026-04-27 12:00:00  INFO     Listening… (press Ctrl+C in this terminal to quit)
```

Leave this terminal running in the background and use any other app normally.

---

## Hotkeys

| Combo | Action |
|-------|--------|
| `Ctrl+Alt+Space` | Send clipboard to AI → paste answer |
| `Ctrl+Alt+Z` | Restore previous clipboard (undo) |

All hotkeys are configurable in `config.json`.

---

## Switching AI Backends

Edit **`config.json`** — change `backend` and `model`, save the file, restart `main.py`.

### Gemini (default, recommended)
```json
"backend": "gemini",
"model":   "gemini-2.0-flash"
```

### Groq (free, very fast)
```json
"backend": "groq",
"model":   "llama3-8b-8192"
```
Other Groq models: `mixtral-8x7b-32768`, `llama-3.1-70b-versatile`

### OpenAI
```json
"backend": "openai",
"model":   "gpt-4o-mini"
```

### Local Ollama
```json
"backend": "openai",
"model":   "mistral"
```
And in `.env`:
```
OPENAI_API_KEY=ollama
OPENAI_BASE_URL=http://localhost:11434/v1
```

---

## Files

```
copy-paste/
├── main.py          ← main application (all logic in one file)
├── config.json      ← backend, model, hotkeys, system prompt
├── .env             ← your API keys (never commit this!)
├── .env.example     ← template for .env
├── requirements.txt ← pip dependencies
├── log.txt          ← auto-created; one entry per query/response
└── README.md        ← this file
```

---

## Run at Startup (Windows)

### Option A — Task Scheduler (recommended, runs without a visible window)

1. Open **Task Scheduler** → *Create Task*
2. **General** tab:
   - Name: `ClipboardAI`
   - ✅ *Run whether user is logged on or not* (or leave default)
   - ✅ *Run with highest privileges* (needed for global hotkeys)
3. **Triggers** tab → New → *At log on*
4. **Actions** tab → New:
   - Program: `pythonw.exe` (use `where pythonw` to find the full path, e.g. `C:\Python312\pythonw.exe`)
   - Arguments: `"C:\Users\you\path\to\copy-paste\main.py"`
   - Start in: `C:\Users\you\path\to\copy-paste`
5. Click OK, enter your Windows password if prompted.

> `pythonw.exe` runs the script without a console window. Logs still go to `log.txt`.

### Option B — Startup folder shortcut

1. Press `Win+R` → type `shell:startup` → Enter
2. Create a new shortcut:
   - Target: `pythonw.exe "C:\path\to\copy-paste\main.py"`
   - Start in: `C:\path\to\copy-paste`

---

## Run at Startup (Linux — systemd)

Create `~/.config/systemd/user/clipboardai.service`:

```ini
[Unit]
Description=ClipboardAI hotkey assistant

[Service]
ExecStart=/usr/bin/python3 /home/YOU/copy-paste/main.py
WorkingDirectory=/home/YOU/copy-paste
Restart=on-failure
Environment=DISPLAY=:0

[Install]
WantedBy=default.target
```

Enable:
```bash
systemctl --user enable clipboardai
systemctl --user start  clipboardai
```

---

## Run at Startup (macOS — launchd)

Create `~/Library/LaunchAgents/com.user.clipboardai.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>             <string>com.user.clipboardai</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/local/bin/python3</string>
    <string>/Users/YOU/copy-paste/main.py</string>
  </array>
  <key>WorkingDirectory</key>  <string>/Users/YOU/copy-paste</string>
  <key>RunAtLoad</key>         <true/>
  <key>KeepAlive</key>         <true/>
</dict>
</plist>
```

Load it:
```bash
launchctl load ~/Library/LaunchAgents/com.user.clipboardai.plist
```

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| `No module named 'pynput'` | Run `pip install -r requirements.txt` |
| Hotkey not working | On Windows, try running as Administrator |
| `GEMINI_API_KEY missing` | Make sure `.env` exists and has the key |
| Notification not showing | Try `pip install plyer` or `pip install win10toast` |
| API timeout | Increase `timeout_seconds` in `config.json` |
| `pyperclip` error on Linux | Run `sudo apt install xclip` or `xsel` |

---

## Privacy Note

Your clipboard text is sent to the AI provider you configure. Do **not** copy sensitive data (passwords, private keys, etc.) before pressing the hotkey.

---

*Built with `pynput` · `pyperclip` · `google-generativeai` · `plyer`*
