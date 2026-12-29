<div align="center">

<img src="docs/images/icon.png" width="112" alt="The icon of LocalFlow: glowing voice bars on a dark tile">

# LocalFlow

**Hold a key. Talk. Let go. Your words appear — cleaned up — in whatever you're typing into.**

**It also turns recordings into text with a right-click, and captions your calls while they happen.**

Free, private voice dictation for Windows PCs, laptops and Android phones.
Everything runs on your own device. No account, no subscription, no cloud, no word limits.

**Get it:** [LocalFlow for PC](#the-full-version) · [LocalFlow Lite for laptops](#localflow-lite) · [LocalFlow Mobile for Android](#localflow-mobile)

[Which one do you need?](#which-version-do-you-need) · [Install](#install) · [Everything it can do](#everything-it-can-do) ·
[Right-click a file to transcribe it](#transcribe-a-file) · [Caption a call](#caption-a-call) · [Use it from your phone](#localflow-mobile)

[![Tests](https://github.com/DatafyingTech/LocalFlow/actions/workflows/tests.yml/badge.svg)](https://github.com/DatafyingTech/LocalFlow/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11–3.13](https://img.shields.io/badge/Python-3.11–3.13-blue.svg)](https://www.python.org/downloads/)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6.svg)](#requirements)

</div>

---

## What it does

![LocalFlow in action](docs/images/demo.gif)

*Watch it sharper as a [video](docs/images/demo.mp4). The dot, its buttons, the captions and the tour are drawn by the app's own code. The
texts and the seconds are what the real models answered on a PC with an NVIDIA card. The desk around them is drawn, and
the people, the call and the meeting are made up. `python -m tools.record_demo` makes the clip again.*

You hold **Ctrl+Win**, say *"send a report to Mark, no no wait, I meant to say send it to Sarah and
CC me"*, and let go. A moment later, this lands in your email, chat box, or code editor:

> Send a report to Sarah and CC me.

The filler words are gone. The punctuation and capitals are there. It understood that you corrected
yourself and kept only what you meant. It never left your computer.

It works in **any** app that accepts typed text — browser, Slack, Word, VS Code, even fullscreen games.

### Everything it can do

| | What you get | How |
|---|---|---|
| **Dictate anywhere** | Clean text in any program, also in full-screen games | Hold **Ctrl+Win**, talk, let go |
| **[Turn a recording into text](#transcribe-a-file)** | A `.txt` next to your video or audio file | Right-click the file → **Transcribe with LocalFlow** (on Windows 11 under **Show more options**) |
| **[Caption a call](#caption-a-call)** | What both sides say, live, and a transcript with the caller's name | Hover over the dot, click the headphones |
| **[Draft notes for a ticket](#notes-for-your-ticket)** (a trial) | Work notes and an e-mail to the caller, for you to check | Right-click the dot → **Call notes** |
| **Talk hands-free** | One clean text after a long speech | Click the dot, or double-tap **Ctrl+Win** |
| **[Correct yourself](#things-you-can-just-say)** | "At 9. Sorry, at 10" becomes "At 10" | Just say it |
| **[Lists, steps and letters](#things-you-can-just-say)** | Bullets, numbers, a greeting and a signature on their own lines | Just say it |
| **[Your own words and phrases](#making-it-yours)** | Names spelled right, and a spoken phrase that becomes a whole text | `dictionary` and `snippets` in `config.yaml` |
| **Get your last text back** | It is pasted again | **Shift+Alt+Z** |
| **[Dictate on your phone](#localflow-mobile)** | The same dot on Android. Works by itself, no PC needed | [Download the app](https://github.com/DatafyingTech/LocalFlow/releases/download/mobile/LocalFlow-Mobile.apk) |
| **Free the memory for a game** | Everything it uses, back in one click | Right-click the dot → **Pause LocalFlow (frees memory)** |

### Which version do you need?

LocalFlow comes in three parts. Each works by itself, and you can use them side by side.

| | **LocalFlow** | **LocalFlow Lite** | **LocalFlow Mobile** |
|---|---|---|---|
| **For** | PCs with an **NVIDIA graphics card** with 4 GB of video memory or more, such as a gaming desktop | **Laptops**, office PCs, and every other Windows PC | **Android phones** |
| **What it does** | Everything in the list above | The same | Dictation into any app, with the same dot and the same rules for punctuation, corrections and lists |
| **Speech recognition** | The larger, more accurate model | A compact model that needs no graphics card. It makes more mistakes, above all when people nearby talk loudly | The larger model, or the compact one for older phones |
| **Your text appears** | In under 0.2 seconds | Usually in about a second | Usually in about a second |
| **Installing** | A few steps, about 3 GB to download | One ZIP and a double-click, about 1 GB to download, no administrator rights | One link, then one download of about 1 GB inside the app |
| **Get it** | **[Install LocalFlow](#install)** | **[Download LocalFlow Lite](https://github.com/DatafyingTech/LocalFlow/releases/latest/download/LocalFlow-Lite.zip)**, then [three steps](#localflow-lite) | **[Download LocalFlow Mobile](https://github.com/DatafyingTech/LocalFlow/releases/download/mobile/LocalFlow-Mobile.apk)** on the phone, then [five steps](#localflow-mobile) |

**Not sure which one for your PC?** Press **Ctrl+Shift+Esc**, open **Performance** and click **GPU**. If the name at the top right begins with
NVIDIA, take the full version. In all other cases, take Lite.

### Why not just use a cloud dictation app?

Commercial dictation apps like Wispr Flow are excellent, and this project is openly inspired by one.
But they send your microphone audio to someone else's servers, cost around $12–15/month, and cap
what you can dictate. LocalFlow does the same job entirely on your own computer.

|  | LocalFlow | Typical cloud dictation app |
|---|---|---|
| **Cost** | Free forever | ~$12–15/month |
| **Word limit** | None | Often ~2,000 words/week on free tiers |
| **Your audio** | Never leaves the machine | Uploaded to a vendor's servers |
| **Works offline** | Yes, completely | No |
| **Speed** | Under 0.2 s with an NVIDIA card, about 1 s on a laptop | ~1–2 s (network round trip) |
| **In fullscreen games** | Yes, types like a real keyboard | Usually not |
| **Setup** | One script, 10-30 minutes | Download and sign in |
| **Needs** | An NVIDIA GPU for full speed | Nothing but internet |

---

## Highlights

- **Push-to-talk or hands-free.** Hold the key for one phrase, or double-tap it and talk for as
  long as you like. Hands-free records the whole speech and delivers one cleaned result when you
  stop, so nothing is cut off mid-sentence.
- **Fixes what you say as you say it.** Say *"no wait"*, *"scratch that"*, *"I meant"*, or *"oops"*
  and the correction is applied instead of transcribed. Only the words you corrected are replaced.
- **Lays out lists, letters and e-mails.** *"For the store I need potatoes, cream cheese, lasagna and
  spaghetti"* comes out as a lead-in line with a bullet list under it. *"Dear Mrs. Alvarez, thank you
  ... Sincerely, Daniel"* gets its greeting, paragraphs and sign-off on their own lines. This needs no
  language model, so it works the same on a laptop.
- **Transcribes your files too.** Right-click a video or audio file in Explorer, choose
  **Transcribe with LocalFlow**, and get a `.txt` next to it. [How it works](#transcribe-a-file).
- **Captions your calls.** Hover over the dot and click the headphones to see what both sides say as they
  say it, and get a transcript when you stop. [How it works](#caption-a-call).
- **Drafts the notes for your ticket (a trial, off by default).** After a support call, an AI model on your own computer turns the
  transcript into work notes and an e-mail to the caller. [How it works](#notes-for-your-ticket).
- **Whisper-quiet input works.** Every clip is volume-normalized before transcription, so you can
  dictate at a near-silent murmur in a shared room.
- **Types into fullscreen games.** Games ignore normal paste; LocalFlow switches to real keystrokes.
  It never presses Enter for you unless you literally say *"press enter"*.
- **Stays out of your GPU's way.** Its speech model needs about 0.6 GB of video memory, dictation needs no language model,
  and one click on **Pause LocalFlow (frees memory)** gives everything back to a game or a slow computer.
- **Shows you around.** The first start offers a tour of about two minutes that points at each thing and lets you try it.
- **A dot, not a window.** A small status dot you can drag anywhere. It never steals focus from
  whatever you're typing into.
- **Your words stay yours.** A local history file you own, and nothing else. No telemetry at all.
- **Works on your phone, also without a PC.** An Android app puts the same dot on your phone screen and
  types into whatever app you are in. The phone does the work itself, even in flight mode, or your own PC
  does it over Tailscale. Nothing goes to anyone else's server.

---

## Requirements

|  | Minimum | Recommended |
|---|---|---|
| **OS** | Windows 10 64-bit, version 1809 | Windows 11 |
| **CPU** | Any 64-bit x86 CPU | 6 cores or more |
| **RAM** | 8 GB | 16 GB |
| **GPU** | None. It runs on the CPU, slower | NVIDIA with **4 GB VRAM** or more, driver 525+ |
| **Disk** | 6 GB free | SSD |
| **Python** | 3.11 | 3.12 |
| **Internet** | Only to install | Not needed afterwards |

**How much video memory it needs.** Measured on an RTX 4070 SUPER:

| What | Video memory |
|---|---|
| Speech model (Cohere, the default with a card) | about 0.6 GB |
| Speech model (Parakeet, if you choose it) | about 3.0 GB, or 0.6 GB in **Low VRAM mode** |
| AI model for clean-up (gemma3:4b, optional, off by default) | about 3.8 GB while in use |

| Your computer | What to expect |
|---|---|
| **NVIDIA card with 8 GB or more** | Everything on, nothing to think about. |
| **NVIDIA card with 4 or 6 GB** | Dictation and captions work well. Leave the optional AI clean-up off, or use a smaller model for it (`ollama pull gemma3:1b`, then set `llm.model: gemma3:1b`). |
| **No NVIDIA card** | Take [LocalFlow Lite](#localflow-lite). It uses the compact Parakeet model on three processor threads: about 0.3 s for a short phrase and 1 s for a long one on a desktop, more on a laptop. |

**AI clean-up without an NVIDIA GPU.** It is off by default everywhere. If you switch it on, LocalFlow times
the model once, as soon as you have not dictated for half a minute, and uses the built-in rules until then. If
the model cannot start answering within 1.5 seconds, LocalFlow stays with the rules and leaves Ollama alone;
the menu and `--doctor` say so. `llm.enabled: true` in `config.yaml` uses the model anyway, `false` never does.

**About `llm.num_ctx`.** It is the context window given to the cleanup model, and it ships at
**4096**. The largest request LocalFlow can ever send is one full segment, about 2,250 tokens
with the answer, so 4096 leaves plenty of room. Dropping it from the old 8192 takes gemma3:4b from 4,060 MB
down to 3,832 MB of VRAM (about 230 MB back) with no change in speed. Long hands-free speeches are
unaffected, because they are cleaned in 400-word segments rather than in one giant request. The
only reason to raise `num_ctx` is if you raise `llm.segment_words`; LocalFlow logs a warning at
startup if you set the two so that a segment can no longer fit.

**Where the space goes.** About 3.5 GB sits next to LocalFlow: 0.5 GB for the speech model (2.5 GB more if you choose
Parakeet) and 2.9 GB for the Python environment. The optional AI model would add 3.3 GB in `%USERPROFILE%\.ollama`, usually on your C: drive.

You do **not** need the CUDA toolkit or Visual Studio. The installer pulls everything through pip.
Do not install PyTorch into this environment; it brings an incompatible cuDNN.

**What is optional.** The built-in rules clean your text: they remove filler words, apply clear corrections and
lay out lists and letters. An AI model through [Ollama](https://ollama.com) can also clean rambling sentences and
reword a text on request. In our tests on 151 real dictations it brought normal dictation only slightly closer
to the wanted text, so it is off by default and nothing of it is installed. AMD and Intel GPUs are not accelerated yet.

**A microphone**, obviously. Anything works, including a laptop's built-in one. Audio is normalized
before transcription, so a cheap mic and a quiet voice are both fine.

### Linux and macOS

**Not supported today, and it is not a small job.** Roughly two thirds of the code is portable:
speech recognition, audio capture, the cleanup rules, the Ollama pass, config and history have no
Windows dependency at all. The parts that do not port are the ones that make it feel instant:

| Piece | Portable? |
|---|---|
| Parakeet / Whisper recognition, audio capture, cleanup, Ollama, config, history | Yes, as-is |
| Global hotkey | Mostly. `pynput` works on X11 and macOS, but Wayland blocks global key grabs |
| Typing into the focused window | No. Rewrites needed for X11 (XTest), Wayland (portals, heavily restricted) or macOS (CGEvent, needs Accessibility permission) |
| Focus and fullscreen detection | No. Win32-only today |
| The status dot staying unfocused | No. Relies on a Win32 window style |

Wayland is the real obstacle: it deliberately prevents applications from reading global keys or
injecting synthetic input into other windows, which is the entire mechanism LocalFlow depends on.
A Linux port is realistic on X11 and macOS, and awkward on Wayland. Contributions welcome, see
[CONTRIBUTING.md](CONTRIBUTING.md).

---

## Install

There are two versions. [Which one do you need?](#which-version-do-you-need)

### LocalFlow Lite

For laptops and PCs without an NVIDIA card.

1. **[Download LocalFlow-Lite.zip](https://github.com/DatafyingTech/LocalFlow/releases/latest/download/LocalFlow-Lite.zip)**, right-click it and choose **Extract All**.
2. Double-click **Install LocalFlow Lite**. It asks for your name, for the notes and e-mails it can draft after a call, and needs a
   few minutes. If Windows says it does not know the file, click **More info**, then **Run anyway**. On a work computer, ask your
   IT department first.
3. When the dot near the bottom of your screen is ready, a short tour shows you everything.

It brings Python along if you have none, and needs no administrator rights. Once installed, it calls itself LocalFlow. To update it, run
the new ZIP: it keeps your settings. To remove it, double-click **Uninstall LocalFlow** in the folder `LocalFlow` in your user folder.

### The full version

For PCs with an NVIDIA card.

**1. Install the prerequisite** (skip it if you already have it):

- [Python 3.12](https://www.python.org/downloads/release/python-3129/) — on that page, scroll to the
  bottom and pick **Windows installer (64-bit)**. **Do not use the big yellow Download button on
  python.org, it gives a newer version LocalFlow cannot use yet.** In the installer, **tick "Add
  python.exe to PATH"** before you click Install. The **Microsoft Store** version of Python 3.12
  works too and has no PATH checkbox to remember. No Python at all? Run `install.bat` anyway — it
  offers to install 3.12 for you with Windows' own package manager.

Nothing else is needed. The [optional AI model](#clean-up-with-or-without-ai) can be added at any time.

**2. Download LocalFlow** — [grab the ZIP](https://github.com/DatafyingTech/LocalFlow/archive/refs/heads/main.zip),
right-click it, choose **Extract All**. That creates a folder named `LocalFlow-main`; open it (there
is a second `LocalFlow-main` inside), and that inner folder is LocalFlow. Or, with git:

```powershell
git clone https://github.com/DatafyingTech/LocalFlow.git
cd LocalFlow
```

**3. Double-click `install.bat`** in that folder and wait. Run it from inside the extracted folder,
not from inside the ZIP. If you only saved `install.bat` on its own, it fetches the rest of the
project for you and carries on.

Windows will probably show **"Windows protected your PC"** the first time: that is SmartScreen
reacting to any script that came from the internet, not to LocalFlow. Click **More info**, then
**Run anyway**. You can avoid it entirely by right-clicking the ZIP *before* extracting, choosing
**Properties**, ticking **Unblock** at the bottom, clicking OK, and extracting after that.

It checks your system, creates an isolated Python environment, writes your `config.yaml`,
downloads the speech model (about 0.5 GB, one time), and runs a self-test.
That is about **3 GB of downloads** and **5 to 20 minutes** on a normal connection. It tells you
plainly if something is missing and what to do about it.

It also offers an optional AI model (3.3 GB, needs Ollama). The answer defaults to no, and dictation does not
need it. `install.bat -WithAI` adds it without asking.

**4. Double-click `run.bat`**, or open **LocalFlow** from the Start menu.

A dot appears near the bottom of your screen, with a blue arc turning in it while it loads. When the arc
becomes a small white light, you're ready.
A tray icon appears by the clock at the same time. The first load takes longest, 5-20 seconds.

Then a **short tour** starts: speech bubbles that point at the dot and its buttons, with a field to try dictation in.
Skip it whenever you like. To see it again, right-click the dot and choose **Show the tour**.

### Keep it running

From 0.2.3 the installer offers to start LocalFlow for you, and the answer defaults to **yes**.
It registers a per-user scheduled task called **LocalFlow** that runs 20 seconds after each
sign-in and restarts the app (up to 10 times, a minute apart) if it ever stops. No administrator
rights are needed and nothing runs as a service.

Why it exists: **signing out of Windows closes every app you own.** Signing back in restores your
desktop but not your apps, so LocalFlow stays down until somebody starts it by hand. This task is
what brings it back. A Windows session can also bounce on its own after an update or a crash, with
no warning.

To turn it on or off: right-click the dot (or the tray icon) and use **Start with Windows**. It
shows a tick when the task exists. From the installer: `install.bat -Autostart` or
`install.bat -NoAutostart` skips the question entirely. `--doctor` reports whether the task
exists and what state it is in.

Starting LocalFlow twice is harmless: the second copy notices the first, says so, and exits
rather than adding a second dot and a second hotkey listener.

### Two things Windows will do that are not bugs

**1. Recording produces nothing at all.**
Check **Settings > Privacy & security > Microphone** and make sure **"Let desktop apps access your
microphone"** is switched on. When it is off Windows does not show an error or a prompt. The
microphone simply returns silence, forever, and LocalFlow looks broken. `--doctor` opens the
microphone and tells you if this is what is happening.

**2. Your antivirus flags LocalFlow.**
LocalFlow watches for a global hotkey and sends synthetic keystrokes, because that is the only way
to hear Ctrl+Win while you are typing in another app and then put text into it. Those two
behaviours are also what a keylogger does, so some antivirus heuristics score them. It is a
heuristic, not a detection of anything LocalFlow actually does: the source is right here, the
keystroke listener never writes keys anywhere, and nothing is sent off the machine. If your AV
quarantines it, add the LocalFlow folder as an exclusion, or read
[`localflow/hotkeys.py`](localflow/hotkeys.py) and
[`localflow/inject.py`](localflow/inject.py) first and decide for yourself.

---

## Using it

Open any text box. Notepad, a browser address bar, Slack, your email. Hold **Ctrl+Win** and talk.

| What you want | How |
|---|---|
| **Dictate one thing** | Hold **Ctrl+Win**, talk, release |
| **Keep dictating** | **Double-tap Ctrl+Win**, press **Ctrl+Win+Space**, or click the dot. Talk as long as you like; nothing is pasted until you stop |
| **Stop dictating** | Tap **Ctrl+Win** again, press **Ctrl+Win+Space**, or click the dot. The whole speech is cleaned in one pass, then pasted. **Esc** stops and throws it away |
| **Throw away what you just said** | **Esc** while still holding |
| **Paste that again** | **Shift+Alt+Z** |
| **Extra-polished version** | Hold **Ctrl+Win+Alt** instead (slower, rewrites for clarity) |
| **The computer is slow, or a game needs the memory** | Right-click the dot → **Pause LocalFlow (frees memory)**. **Resume LocalFlow** brings it back in a few seconds. For a game, **Auto-pause in fullscreen apps** does it by itself |
| **Caption a call** | Hover over the dot and click the headphones; click the square when it is over. [Details](#caption-a-call) |
| **Transcribe a video or audio file** | Right-click the file in Explorer → **Transcribe with LocalFlow**. [Details](#transcribe-a-file) |
| **Update to the latest version** | Double-click `update.bat`. For Lite, [run the new ZIP](#localflow-lite) |
| **It is stuck or misbehaving** | Right-click the dot → **Restart LocalFlow** |
| **Change anything** | Right-click the dot or the tray icon |
| **See how it all works** | Right-click the dot → **Show the tour** |

### Things you can just say

| Say this | Get this |
|---|---|
| "period", "comma", "question mark" | `.` `,` `?` |
| "new line", "new paragraph" | A line break, or a blank line |
| "on Tuesday, no, Wednesday", "no wait", "I meant", "oops" | The word you corrected is replaced |
| "scratch that" | The word or sentence before it is replaced or deleted |
| "press enter" | Your text is sent (the only time Enter is ever pressed) |
| "I need to get milk, eggs and bread", "bullet point ..." | A bulleted list |
| "Step one ... step two ...", "First, ... Second, ... Third, ..." | A numbered list |
| "Dear Anna, ... Best regards, Tom" | A letter with its parts on their own lines |

### What the dot is telling you

![The dot in each of its states](docs/images/dot-states.png)

| Dot | Meaning |
|---|---|
| Blue arc, turning | Loading the speech model, 5-20 s after launch, longer the first time |
| Small white light | Ready and listening for your hotkey |
| Red bars, moving with your voice | Recording |
| Orange disc with bars | Hands-free mode is on. It stays like this for the whole speech, until you stop it |
| Three blue dots | Thinking: your text is coming |
| Green tick | Just pasted |
| Red exclamation mark | Something went wrong (check `localflow.log`) |
| Grey moon | Paused, its memory is free |

Drag the dot anywhere you like; it remembers. Right-click it for the full menu.

While a call is being captioned, the rim of the dot is lit red in every state.

---

## Caption a call

See what both sides of a call say while they say it, and keep a transcript. It works with any
softphone, Teams, Zoom or a call in the browser, because it listens to your speakers and your
microphone, not to the app.

1. **Hover over the dot** and click the headphones. **Start call transcript** in the right-click menu does the same.
2. A caption window opens. Speech from your speakers is labelled **Caller**, your microphone **Me**.
   Drag it, resize it, or press **Hide**; the call goes on without it.
3. Press **Stop** in the window, or the square on the dot. The captions close and the transcript opens.
   (`call.open_when_done: false` keeps the window, with a button to open it.)

The button beside the square hides the captions and shows them again; the call goes on either way.

**The file says what is inside:** `1.35 PM - Pat Lee - Printer offline at reception - 2026-12-23.txt`. The
caller's name comes from how people introduce and greet each other. If Ollama and the optional AI model are installed, it adds
the subject and finds names said in other ways, also on a computer where it is too slow for dictation: it runs
after the call and makes way when you dictate. The model for [notes](#notes-for-your-ticket) adds a subject too, unless the
transcript is already open. What nobody said is left out. Set `call.name_files: false` for
names like `2026-12-23 13-35 call.txt`.

**Tell the people on the call.** Many countries and states require everyone's consent before a
conversation is recorded or transcribed. Asking for it is up to you.

Good to know:

- **Nothing is uploaded, and no audio is saved.** Only the text is kept, in
  `%LOCALAPPDATA%\LocalFlow\calls` (`call.folder` changes that; if your folder cannot be used, the
  transcript goes to the default one and LocalFlow says so). It is not added to `history.jsonl`.
- **Use a headset.** With loudspeakers, your microphone also hears the caller. LocalFlow takes that
  echo out again, but it cannot always tell the voices apart: words you say while the caller is
  talking can be missing from the transcript, one or two words almost always are, and some of the
  caller's words can end up in your line.
- **Everything your speakers play is captioned**, music and notification sounds with words included.
  To listen to one device only, put part of its name in `call.speaker`.
- **It tells you and the other side apart, not the people on the other side** from one another.
- **You can dictate during a call.** Dictation goes first, so without an NVIDIA GPU the corrected text
  of the call can come up to about ten seconds later while you do. What you dictate is also in the
  transcript, because the microphone hears it.
- **If the PC or LocalFlow stops during a call**, the transcript up to the last few seconds is
  restored at the next start.
- **A forgotten call ends by itself** after 15 minutes without speech (`call.auto_stop_min`).
- **Captions are hidden from screen sharing.** Set `call.hide_from_screen_share: false` to show them.
- **English only** with the default engine, like dictation.

Without an NVIDIA GPU, live text comes from a small extra model (about 131 MB, downloaded once), and
each finished phrase is then corrected by the main speech model.

### Notes for your ticket

**This is a trial, and it is off.** It can save typing after a support call, but the AI model makes mistakes: in our tests with made-up
calls about one line in twenty was wrong, mostly about who did a step. Read every line before it goes into a ticket.

Switch it on with a right-click on the dot, **Call notes > Try call notes**. After a call, a notepad is then beside the dot. Click it, and
LocalFlow writes a draft of the work notes and, when the problem was solved, of a short e-mail to the caller. The notes are saved beside
the transcript, with the same name plus ` - notes`, and open when they are ready:

```
Draft, please check before you use it.

WORK NOTES
- Sandra from Lakeside Dental called because the printer at the front desk was offline.
- Restarted the print spooler.
- Caller printed a test page, and it came out fine.

NOT SURE, PLEASE CHECK
- Replaced the network cable.

RESOLUTION EMAIL
Hi Sandra,

Your printer was offline. I restarted the print spooler, and your test page came out fine. If it happens again, please
call us.

Thank you,
Alex Example
Example Support Team
```

**Copy work notes** and **Copy resolution e-mail** in the menu put just that part on the clipboard, with your corrections
if you saved some. Under **NOT SURE** stands what has a number, a name or a step in it that nobody spoke of. There is no e-mail then.

- **It needs an AI model, and asks before it downloads one.** A window says how big it is and what it needs. **Set it up**
  does the rest, without administrator rights: about 2.8 GB from the publishers' pages, checked against a known SHA-256, kept in
  `%LOCALAPPDATA%\LocalFlow\notes-model`. The model is [Qwen3.5-4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF), run by
  [llama.cpp](https://github.com/ggml-org/llama.cpp). It does not need Ollama.
- **It needs about 3.8 GB of free memory (RAM)** while it writes, so better 16 GB in the computer. With less it waits.
- **Everything stays on your computer.** The model runs there, and only while it writes. Then it is closed and its
  memory is free again.
- **Passwords, codes and card numbers** said on the call are taken out before the model reads it, and looked for
  again in what it wrote. They are still in the transcript.
- **You do not wait for it.** It works in the background, for one to several minutes depending on the computer and the call. It
  stops at once when you dictate or start the next call, and goes on later.
- **Only the calls you choose.** Notes are written when you click the notepad. If all your calls are support calls,
  tick **Call notes > Write notes after every call** in the menu (`call.notes: always`). `call.notes_open_when_done: false`
  saves them without opening them.
- **Your name and team** for the end of the e-mail: **Call notes > Your name for e-mails...**, or `call.technician`
  and `call.team`. An empty line is left out.
- **Call notes > Remove the AI model for notes** gives the disk space back.

---

## Transcribe a file

Turn a recorded interview, meeting, voice memo or video into text, from File Explorer.

The entry is there from the first start on. No administrator rights are needed. For any recording:

1. Right-click one audio or video file. On Windows 11, choose **Show more options** first (or hold
   **Shift** while you right-click).
2. Choose **Transcribe with LocalFlow**.
3. Leave the progress window open. A message tells you when the transcript is saved.

The transcript is a plain `.txt` with the same name, next to the file. An existing file is never
overwritten; the new one becomes `name (2).txt`. If the folder cannot be written to, the transcript
goes to `%LOCALAPPDATA%\LocalFlow\transcripts` and the message says so.

**You do not want the entry?** Right-click the dot and untick **Right-click a file to transcribe**. It stays out until you tick it again.

If a recording is damaged or was only partly downloaded, you still get the readable part. For most
formats, including MP4, MOV, MKV, WEBM, M4A, MP3 and FLAC, the message also tells you how much of it
was readable. A WAV, AVI, OGG, AAC or MPEG file that was cut short usually gives no sign of it.

| | |
|---|---|
| **Audio** | WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF |
| **Video** | MP4, M4V, MOV, MKV, AVI, WEBM, WMV, MPEG, MPG, MTS, M2TS, 3GP |
| **Speed** | On a desktop CPU, 12.5 minutes of audio took about a minute with Cohere, the default with an NVIDIA card, and about 35 seconds with the int8 Parakeet that PCs without one use |
| **Needs** | Nothing extra. FFmpeg does not have to be installed |

Good to know:

- **It runs on the CPU**, so you can keep dictating, and a game keeps its video memory. LocalFlow
  itself does not have to be running.
- **It uses the speech engine you chose**, so it is English-only by default. For another language, set
  `asr.engine: whisper` and `asr.language` in `config.yaml` ([how](#making-it-yours)).
- **With Parakeet, files use its faster int8 build** if it is there. Turning on **Low VRAM mode** once downloads it.
- **You get the raw transcript.** No cleanup, summary, speaker names or timestamps. A paragraph
  break every 20 to 30 seconds marks where the audio was cut for the speech model.
- **Only the first audio track** is transcribed.
- **Nothing is uploaded**, and the transcript is not added to `history.jsonl`.

From a terminal in the LocalFlow folder:

```powershell
.\.venv\Scripts\python.exe -m localflow --transcribe "D:\Videos\interview.mp4"
.\.venv\Scripts\python.exe -m localflow --explorer-menu on      # or: off, status
```

---

## Making it yours

Everything lives in `config.yaml`, next to the app. The installer creates it for you, and
LocalFlow creates it on first run if it is missing. Either way it starts as a copy of
`config.example.yaml`, so nothing you see there is a surprise.
[`config.example.yaml`](config.example.yaml) documents every option. The settings people change most:

```yaml
hotkeys:
  ptt: [ctrl, win]        # Conflicts with something? Try [ctrl, alt] or a single key like [f9]

cleanup:
  level: none             # none = built-in rules only | medium = plus the optional AI model
  handsfree_level: none   # The same choice for a whole hands-free speech
  dictionary:             # Names it keeps getting wrong
    local flow: LocalFlow
  snippets:               # Say the phrase, get the text
    "my signature": "Best regards,\nYour Name"

audio:
  device: ""              # Part of your mic's name, or "" for the system default
  handsfree_mode: whole   # whole = one pass when you stop | chunked = the old paste-at-each-pause mode

asr:
  engine: auto            # auto | cohere | parakeet = English | whisper = multilingual
```

**The speech model, and why you probably want the default.** `auto` picks one for your computer, and
the menu (**Speech model**) lets you choose another:

| `asr.engine` | Model | Good for |
|---|---|---|
| `cohere` | Cohere Transcribe 2.0 Nano | English, best with everyday dictation. What `auto` means with an NVIDIA card: it needs about 0.6 GB of video memory |
| `parakeet` | Parakeet TDT 0.6B v2 | English. What `auto` means without a card, where it is the faster one |
| `whisper` | Whisper large-v3-turbo | About 99 languages |

On 151 real dictations by 71 people, Cohere got 2.5 % of the words wrong and Parakeet 4.4 to 4.9 %. On clear,
read-aloud text the two are level (2.4 and 2.1 %), and in loud noise Parakeet is a little better (5.0 and 4.0 %). If Cohere
cannot run on your computer, or its model is not downloaded yet, LocalFlow uses Parakeet by itself.

Whisper is the multilingual option — it is not the fast one. Measured on an RTX 4070
SUPER on the same four recordings, five runs each, median per clip:

| | Parakeet TDT 0.6B v2 | Whisper large-v3-turbo |
|---|---|---|
| "Hey Sarah, can you send me that report by Friday question mark" (4.7 s) | **43 ms** | 135 ms |
| "Send a report to Mark. No, no, wait…" (5.0 s) | **43 ms** | 151 ms |
| "For the store I need potatoes, cream cheese…" (5.9 s) | **46 ms** | 141 ms |
| "Um so this is a test comma scratch that…" (5.8 s) | **41 ms** | 144 ms |
| Video memory while loaded | 3,009 MB | **2,323 MB** |
| Languages | English | ~99 |

So Whisper is about **three times slower** per dictation and saves about 0.7 GB of video memory.
If you switched to it hoping dictation would get faster, switch back. There is a second
difference worth knowing: Whisper punctuates for you and drops what it thinks is noise, so the
spoken commands LocalFlow understands are eaten before they reach it — on the clips above it
turned "…by Friday question mark" into "…by Friday?" and swallowed a leading "Um" and a spoken
"comma". Parakeet transcribes what you actually said and lets the cleanup rules do that work.
Pick Whisper when you dictate in another language than English, and set `asr.language` to
its code (`es`, `de`, `fr`…) or to `null` to detect it: the default is `en`. Otherwise stay on the
default. Changing the engine needs a restart (the menu says so), and the first start on a new
engine downloads its model: about 0.5 GB for Cohere, 1.5 GB for Whisper, and 2.5 GB for Parakeet (0.7 GB
without an NVIDIA card).

A single key such as `[f9]` works fine as the push-to-talk chord. Bear in mind LocalFlow never
swallows the key, so whatever you pick still reaches the app you are typing into. Function keys and
modifier chords are the safe picks; a letter key is not.

### Clean-up with or without AI

**Built-in rules only** is the default, and the fastest. The rules remove fillers, turn spoken punctuation into
marks, apply clear corrections and lay out lists, letters and paragraphs. They need no model and no extra memory.
They also take out "like", "you know" and "I mean" where these are only filler, and correct common IT words that
speech recognition writes as everyday words ("poll request" becomes "pull request" when "merge" and "branch" are near). Names and
house words belong in `cleanup.dictionary`, which always wins over the built-in list.

**Rules, plus AI for messy sentences** also sends the sentences the rules cannot clean (rambling, missing
punctuation, unusual corrections) to a small language model on your own computer. LocalFlow compares its answer
with what you said and uses only the safe edits, so a changed number, a lost "not" or a word you never said does
not get through. To use it:

1. Install [Ollama](https://ollama.com/download) and run `ollama pull gemma3:4b` (3.3 GB).
2. Right-click the dot → **Clean up what I say** → **Rules, plus AI for messy sentences**.

The model takes about 3.8 GB of video memory while in use. It is unloaded after five idle minutes
(`llm.keep_alive`), and at once when a game or another program needs the memory. In `config.yaml` the choice is
`cleanup.level` and `cleanup.handsfree_level`: `none` or `medium` (`light` and `high` are still accepted and do
the same as `medium`). A long speech goes to the model in parts of at most `llm.segment_words` (400) words, and
a part it fails on keeps your own words.

**To have your wording improved**, hold **Ctrl+Win+Alt** instead of Ctrl+Win. This polish hotkey works with
either choice as soon as Ollama and the model are there. It loads the model when you use it, which takes a few
seconds the first time, and says so.

**Updating from an older version?** Your choice stays. Only where the old default was never touched and the AI
model never answered once, LocalFlow moves to the built-in rules, and tells you at the next start.

**No surprises where line breaks do harm.** On the phone every app counts as a chat, except mail and
notes or document apps. Nothing is laid out in a terminal, in a fullscreen game or
with keystroke typing, and in chat apps only what you clearly announce as a list or a letter.

---

## Privacy and your data

Nothing you say or type is transmitted anywhere. There is no account, no telemetry, no crash
reporting, no update check, and no analytics of any kind. LocalFlow opens no listening socket
unless you turn on phone access, and then only on the local machine for Tailscale to reach
(see [LocalFlow Mobile](#localflow-mobile)).

Everything it writes by default lives in the LocalFlow folder:

| File | What is in it |
|---|---|
| `config.yaml` | Your settings. Also your dictionary and snippets, so treat it as yours. |
| `history.jsonl` | **The plain text of every utterance you dictate**, one JSON line each, capped at `history.max_entries` (5000 by default). Each line also records the **window title** of the app you dictated into, which can name a document or a browser tab. |
| `localflow.log` | Timings, errors, state changes, and the name of the foreground program. With `debug: true` it also logs window titles and the full pasted text. |
| `rules_default.json` | A note that your `config.yaml` was looked over once after the built-in rules became the default. No personal data. |
| `llm_trial.json` | Only without an NVIDIA GPU: how fast the cleanup model answered. No personal data. |
| `models/` | The downloaded speech models. No personal data. |

Three things are written elsewhere, only when they apply:

- **the transcript of a call you captioned**, in `%LOCALAPPDATA%\LocalFlow\calls`. It is plain text with
  what everyone said and when. LocalFlow never deletes it, so delete the ones you do not need. The
  [notes](#notes-for-your-ticket) for a call are beside it, and their AI model, if you set it up, in
  `%LOCALAPPDATA%\LocalFlow\notes-model`;
- the transcript of a file you chose to transcribe, next to that file, or in
  `%LOCALAPPDATA%\LocalFlow\transcripts` if that folder is read-only;
- a recording that LocalFlow failed to turn into text, in `%LOCALAPPDATA%\LocalFlow\failed_audio`.

`history.jsonl` is the one to know about. It is readable plain text on your disk, so anyone who
can read your files can read what you dictated. That is a deliberate trade for being able to
re-paste and search your own words. You can delete it at any time (LocalFlow just starts a new
one), or turn it off completely:

```yaml
history:
  enabled: false
```

**The only time LocalFlow uses the network is to install**: pip fetches the Python packages,
and Hugging Face serves each speech model once. Ollama fetches the optional AI model if you ask for it, and the model
for call notes comes from GitHub and Hugging Face when you click **Set it up**. If a speech model is still
missing when the app starts, it is downloaded then. After that the app
sets `HF_HUB_OFFLINE=1` on itself and only ever connects to programs on your own machine: Ollama at
`127.0.0.1:11434`, and the model for call notes while it writes. Unplug the network and everything still works.

---

## Updating

**LocalFlow Lite:** download and run [the new ZIP](#localflow-lite). It keeps your settings.

**The full version: double-click `update.bat`.** That is the whole thing. It fetches the latest files over your
folder (with `git pull` if you cloned, otherwise the ZIP from GitHub), re-runs the installer, and
restarts LocalFlow if it was running. It prints the old and new version numbers when it finishes.

Your `config.yaml`, `history.jsonl`, `localflow.log`, the downloaded models and `.venv` are not part
of the download, so nothing of yours is touched or deleted. Your **Start with Windows** setting is
left exactly as it is — `update.bat` never asks about it and never changes the scheduled task.

**Updating an install older than 0.3.0**, which has no `update.bat` yet:

1. [Download the ZIP](https://github.com/DatafyingTech/LocalFlow/archive/refs/heads/main.zip),
   right-click it → **Properties** → tick **Unblock** → OK, then **Extract All**.
2. Copy everything from the extracted `LocalFlow-main` folder over your old LocalFlow folder and
   choose **Replace the files in the destination**. Your settings, history and downloaded models
   are not in the ZIP, so they are kept.
3. Double-click `install.bat`.

From then on, `update.bat` does all of that for you.

New settings added by an update are filled in from the built-in defaults, so an old `config.yaml`
never stops working.

## Uninstall

**LocalFlow Lite:** double-click **Uninstall LocalFlow** in the LocalFlow folder. Your call transcripts stay.

**The full version:** there is nothing in Add/Remove Programs. In this order:

0. **Turn off the right-click menu:** right-click the dot → untick
   **Right-click a file to transcribe**. If it is already unticked but Explorer still shows the
   entry, tick it and then untick it.
1. **Turn off autostart.** Right-click the dot → untick **Start with Windows** (or
   double-click `uninstall-autostart.bat`). This removes the scheduled task named `LocalFlow`. Do it
   before you delete the folder, otherwise the task stays registered and fails quietly at every
   sign-in.
2. **Take it out of the Start menu.** Find **LocalFlow** there, right-click it, choose **Open file location** and delete the
   shortcut.
3. **Delete the LocalFlow folder.** That takes `.venv`, `models`, your `config.yaml`, your
   `history.jsonl` and `localflow.log` with it.

**What is still on your PC after the folder is gone:** if you added it, the optional AI model, about 3.3 GB in
`%USERPROFILE%\.ollama`. Remove it with `ollama rm gemma3:4b` if you do not use Ollama for anything
else, and uninstall Ollama itself from Windows Settings. Python also stays installed; uninstall it
from Windows Settings if you only added it for LocalFlow. Delete `%LOCALAPPDATA%\LocalFlow` if it
exists; it holds **your call transcripts and notes**, so keep a copy of the ones you need, the AI model for
call notes, and recordings and transcripts that could not be saved anywhere else. Nothing else of
LocalFlow's remains except a few empty registry keys from the right-click menu that do
nothing.

---

## Games and anti-cheat

Games read the keyboard directly and ignore a normal paste, so when a fullscreen game is in front,
LocalFlow types your text **key by key using hardware scan codes** — the same mechanism used by
macro keyboards, AutoHotkey, Steam Input, and accessibility software.

**LocalFlow never touches the game process.** No DLL injection, no hooks in other programs, no
reading game memory, no graphics overlay hooking, no driver, and no messages posted into the game's
window. It only asks Windows which window is in front, then sends keystrokes to whatever has focus.
Keystroke timing is slightly randomized so it doesn't look like a periodic macro, typing is capped
at 500 characters, and **Enter is never pressed unless you say "press enter"**.

That said: this is a tool for typing chat messages, not for automating gameplay. No third-party tool
can promise how a given anti-cheat will behave, and strict kernel-level systems may simply ignore
synthetic input. Use it for chat, and if a game's rules forbid any synthetic input, don't use it there.

**Sharing the GPU with a game.** The default speech model takes about 0.6 GB of video memory. To give back more:

- **Low VRAM mode** (right-click the dot, only with Parakeet as the speech model) uses its int8 build: about
  0.6 GB instead of 3.0 GB, about a third of a second more per dictation, and the same words in our tests.
- **Pause LocalFlow (frees memory)** unloads both models entirely. Nothing dictates until you resume.
- **Auto-pause in fullscreen apps** does that for you whenever a game is in front, and resumes
  about five seconds after you leave it.

---

## LocalFlow Mobile

LocalFlow for Android phones is a floating dot, like the desktop one. **It needs no PC and no account**, and once it is set
up no internet either.

1. **Download.** On your Android phone, open
   **[this link](https://github.com/DatafyingTech/LocalFlow/releases/download/mobile/LocalFlow-Mobile.apk)**.
2. **Install.** Open the downloaded file. Android asks whether your browser may install apps: allow it, go back
   and tap **Install**. If Google Play Protect asks, choose **Install anyway**.
3. **Get the speech model.** Open LocalFlow and tap **Download** (about 1 GB, once, over Wi-Fi).
4. **Allow five things.** The app lists them; tap **Open** next to each: microphone, display over other apps,
   accessibility service (it does the typing), notifications, and running in the background.
5. **Talk.** Switch on **Show the dot**. Tap into any text field, tap the dot, talk, and tap the ✓.

**If something is blocked**

- *The accessibility switch is grey or says "Restricted setting":* open Settings → Apps → LocalFlow, tap **⋮** at the
  top right, choose **Allow restricted settings**, and try again. Android does this to every app that is not from a store.
- *Samsung refuses to install it:* switch off **Auto Blocker** under Settings → Security and privacy, install, and switch
  it on again.

You need Android 8 or newer, a 64-bit phone and about 1.5 GB of free storage. With less than 8 GB of memory,
choose the *Faster* speech model. **To update,** open the same link again: it always gives the newest version, and
your settings stay. It is also the link to send to a friend.

![The dot on Android in each of its states](docs/images/android-dot.png)

- **Long-press and hold** the dot to dictate one phrase. Release to send.
- **Tap** it to start hands-free. It stretches into a bar with your live voice between an ✕ to
  discard and a ✓ to send.
- **Nothing you say is lost** when the PC is asleep, busy or out of reach: the red mark stays, and a
  tap sends the recording again.
- The text is typed at the cursor of whatever field is focused, in any app. If an app blocks
  that, it goes to the clipboard and you paste it.

**Or let your PC do the work.** Choose *My PC* in the app, or *My PC, or this phone when the PC is away*. The
phone then talks to a small API on the PC over [Tailscale](https://tailscale.com), a private network between
your own devices that works from anywhere with a signal. The PC transcribes and cleans exactly as it does for
the desktop hotkey, with your own dictionary and snippets.

1. Install Tailscale on the PC and on the phone, signed in with the **same** account.
2. On the PC, right-click the dot and turn on **Enable phone access**, then open **Phone setup**
   and press **Copy setup line**.
3. In the Android app press **Paste setup line**.

The full guide, with the exact Settings paths on Samsung and stock Android and a
troubleshooting list, is in [docs/ANDROID.md](docs/ANDROID.md). The API the phone uses is
documented in [docs/API.md](docs/API.md), so you can build your own client.

**What this changes about privacy.** When the phone does the work, what you say never leaves it. With phone access on, audio travels between your phone and
your PC through Tailscale, which is encrypted end to end and never sees the content. The PC API
listens only on the local machine and is reachable only through that tunnel, with a token the PC
generates. So the promise becomes "never leaves your own devices" rather than "never leaves this
machine". Phone access is off by default. If the PC is asleep or off, the phone says so, or takes over
itself if you chose that.

**iPhone** is not supported. iOS keyboard extensions cannot draw a floating dot or type into
other apps the way Android's accessibility services can.

---

## When something goes wrong

**Start here.** **Double-click `doctor.bat` and paste what it prints** — it checks every part of the
stack and tells you which one is unhappy. From a terminal, the same thing:

```powershell
.\.venv\Scripts\python.exe -m localflow --doctor
```

<details>
<summary><b>The phone says it cannot reach the PC</b></summary>

From 0.1.4 the phone app names which of the three it is, and they have different fixes:

| The phone says | What actually happened | Fix |
| --- | --- | --- |
| *Tailscale is off on this phone, or the PC name is wrong* | The PC's name did not resolve at all | Turn Tailscale on **on the phone**, or re-paste the setup line (PC tray → **Phone setup**) |
| *The PC is on the network but LocalFlow is not running on it* | The PC answered and refused the connection | Start LocalFlow on the PC, and tick **Enable phone access** in its menu. If this keeps happening after you sign out of Windows, turn on **Start with Windows** |
| *The PC is offline or asleep* | Nothing answered | Wake the PC, or check Tailscale **on the PC** |

The **Diagnose** button on the app's setup screen runs the health check and prints which of the
three it was plus the raw exception name, which is the useful thing to paste into a bug report.
Tapping the red ring on the dot repeats the last message.
</details>

<details>
<summary><b>It seems frozen, or it started recording when I only pressed Ctrl</b></summary>

Right-click the dot or the tray icon and choose **Restart LocalFlow**. It starts a fresh copy and
forces the old one out if needed, so it works even when the app is stuck.

Both causes are fixed from 0.2.5. Windows sometimes never reports that a key was released (after
Win+L, a UAC prompt, or with an administrator window in front), which used to leave the Windows key
"held" so that a lone Ctrl started a recording; LocalFlow now checks the real keyboard state. And
after the PC wakes from sleep the GPU can drop its session, which used to make every dictation fail
until you paused and resumed; LocalFlow now reloads the speech engine itself and keeps what you said.
</details>

<details>
<summary><b>The hotkey does nothing</b></summary>

Another app may already own Ctrl+Win (PowerToys is a common culprit) — change `hotkeys.ptt` in
`config.yaml`. Windows also blocks normal apps from seeing keys while an **administrator** window is
focused; if you dictate into admin apps, run LocalFlow as administrator too.
</details>

<details>
<summary><b>It says it can't use my GPU / fell back to CPU</b></summary>

Update your NVIDIA driver (525 or newer). Then check that the CPU-only ONNX package isn't shadowing
the GPU one: `pip show onnxruntime` should print **nothing**. If it prints something, run
`pip uninstall onnxruntime onnxruntime-gpu` then `pip install --no-deps onnxruntime-gpu==1.24.4`.
Never install PyTorch into this environment — it brings an incompatible cuDNN with it.
</details>

<details>
<summary><b>Text is slow to appear, or comes out messy</b></summary>

Something else is probably using your GPU. A game or video editor competing for VRAM makes the
cleanup model slow, and when it takes too long LocalFlow pastes the simpler rule-based version
instead so you never lose what you said. Use **Pause LocalFlow (frees memory)**
while gaming, or choose **Built-in rules only** in the menu. A transcription that takes longer than a
second is logged as `slow transcription (N ms) — something else may be using the GPU`, so the log
tells you which of the two is happening.

With AI switched on, the first dictation after a long pause is a special case, and since 0.3.1 it no longer costs you
anything. Ollama unloads the cleanup model after `llm.keep_alive`, and loading it back takes
7–19 seconds. Rather than make you wait, LocalFlow checks whether the model is in memory, uses
the rule-cleaned text for that one dictation, and warms the model in the background — the log
says `cleanup skipped: model was not loaded (warming it for next time)` — so everything after it
is fully cleaned again. Set `llm.skip_when_cold: false` if you would rather wait for the model.

If AI is on and the text is merely *plainer* than usual, Ollama is probably not running: LocalFlow falls back
to the rules-only cleanup rather than failing. It re-checks every 30 seconds, and if Ollama is
installed but nothing named `ollama*` is running, it starts Ollama itself (at most three times
per session, five minutes apart) — so this usually fixes itself within a minute, with no restart,
and `/v1/health` flips `llm_ok` back to `true`. Set `llm.autostart_ollama: false` if you would
rather LocalFlow never launched anything.

A *hung* Ollama — running, accepting connections, never answering — used to be the worst case: it
cost 3–4 seconds on every single dictation, and up to a minute on a hands-free speech, before the
rules text arrived. Now the model has to *start* answering within `llm.first_token_ms` (1.5 s,
counted from the start of the cleanup step); if it does not, you get the rule-cleaned text, and the
log says `cleanup model stalled (...); using rules-only text until it answers again`. Until then
dictations skip the model with no wait at all. A background check sends it a tiny request after 30
seconds (`llm.breaker_s`), then less and less often, and after a quarter of an hour only when you
dictate. The moment it answers, the log says `cleanup model is answering again; cleanup
re-enabled`. If that message never comes, restart Ollama from its tray icon.
</details>

<details>
<summary><b>The caption window stays empty, or shows only one side</b></summary>

Run `doctor.bat`. Its **calls** section opens an output and the microphone the way a call does and
says which one fails.

- **No Caller text:** if `call.speaker` is set, the call may be playing on another device. Leave it
  empty to listen to all of them.
- **No text from you:** check the microphone setting in Windows (Settings > Privacy & security >
  Microphone). Muting yourself in the call app does not mute LocalFlow; muting the microphone in
  Windows or on the headset does.
- **Text appears only after each phrase:** the live caption model is not downloaded yet. LocalFlow
  fetches it when it starts, or run `install.bat` again. On a busy computer live text also pauses by
  itself; finished phrases still arrive.
</details>

<details>
<summary><b>The phone says the PC is busy</b></summary>

The PC transcribes one dictation at a time, in the order they arrive (the desktop hotkey and the
phone share the queue). A phone request that would have to wait more than 15 seconds (60 for a
hands-free speech) for the one in front of it gets an immediate *busy* answer instead of timing
out, so the phone keeps the recording and can retry. The desktop log says `PC busy for N s with
another dictation; answered 503 busy`. It normally means a very long speech was being processed,
or something else is saturating the GPU (the log then also shows `slow transcription`).

If the phone keeps pasting through the clipboard instead of typing into an app, the desktop log
shows a warning every fifth time in a row, naming the app: `phone typing into <app> fell back to
the clipboard 5 times in a row`.
</details>

<details>
<summary><b>Nothing gets typed in my game</b></summary>

Right-click the dot and turn on **Force keystroke typing**. If your game isn't detected as
fullscreen, add part of its window title or executable name to `inject.type_apps` in `config.yaml`.
</details>

<details>
<summary><b>Nothing is recorded at all - the dot goes red but no text ever arrives</b></summary>

Almost always the Windows microphone privacy setting. Open **Settings > Privacy & security >
Microphone** and turn on **"Let desktop apps access your microphone"**. Windows gives no error when
this is off; the microphone just returns silence. `--doctor` now opens the microphone for real and
reports exactly what Windows said.
</details>

<details>
<summary><b>Hands-free dropped words / stopped mid-sentence</b></summary>

This was real, and it is fixed. Hands-free used to work in chunks: a voice-activity detector
watched for a 700 ms pause, closed the chunk there, transcribed it and pasted it while you carried
on talking. The detector's loudness threshold sat above a normal speaking level, so quiet speech
was read as silence, chunks closed while you were still talking, and words went missing.

Hands-free now records the whole speech and transcribes it once when you stop, which is the
`audio.handsfree_mode: whole` default. Nothing is pasted until you stop, and nothing is dropped in
between. If you preferred live text arriving as you talk, set `audio.handsfree_mode: chunked` in
`config.yaml`. The detector threshold in that mode is now `0.002` instead of `0.008`, which is
below a quiet speaking voice, so chunked mode works far better than it did. Raise
`audio.handsfree_vad_threshold` again if you are in a noisy room.

A very long hands-free speech (about two minutes or more) used to fail outright with Parakeet: the
speech engine ran out of its GPU memory, failed again after reloading itself, and the speech was
lost. Long recordings are now transcribed in pieces of up to 30 seconds (`asr.max_chunk_s`), cut
at the quietest moment, so a pause between sentences rather than a word. If a dictation ever does
fail for good, the recording is saved to `%LOCALAPPDATA%\LocalFlow\failed_audio\` and the
notification tells you the file name.
</details>

<details>
<summary><b>My quiet speech gets dropped</b></summary>

It shouldn't — audio is normalized before transcription and quiet speech is well supported. If it
still happens, check that `audio.device` names the right microphone, and look at `localflow.log`
for `clip dropped`.
</details>

<details>
<summary><b>"Transcribe with LocalFlow" is missing, or does nothing</b></summary>

On Windows 11 it is under **Show more options**. If it is not there either, right-click the dot and tick
**Right-click a file to transcribe**. It appears only for the file types listed in
[Transcribe a file](#transcribe-a-file), and only with one file selected.

If you moved the LocalFlow folder, the entry still points at the old place and the menu shows it
unticked. Tick **Right-click a file to transcribe** again to repair it. `--doctor` reports this as a
warning.

"No speech was found" means the first audio track is silent or has no words in it.
</details>

Design notes and the engine comparison live in [docs/](docs/). Still stuck? [Open an issue](https://github.com/DatafyingTech/LocalFlow/issues)
and paste your `--doctor` output.

---

## How it works

```
Ctrl+Win ──► record 16 kHz audio ──► normalize ──► speech model (your GPU)
                                                          │
       paste, or type into a game ◄── cleanup rules ◄──────┘
                                            │
                              optional: an AI model
                              (only sentences that need it)
```

**Speech recognition** is [Cohere Transcribe 2.0 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano)
on your graphics card (Vulkan), or NVIDIA's [Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2)
on the processor. Both punctuate on their own. Finished sentences are transcribed while you are still talking, so
little is left to do when you let go of the key.

**Cleanup** is a set of built-in rules. If you switch it on, a local
[gemma3:4b](https://ollama.com/library/gemma3) pass through Ollama follows for messy sentences, with
a strict edit-only prompt and a word-by-word check of its output. If it's slow, unavailable, or returns
something suspicious, your words stay as the rule-based cleanup left them — **you never lose an
utterance**.

Measured on an RTX 4070 SUPER with the GPU otherwise idle:

| Stage | Time |
|---|---|
| Transcription (5.8 s of audio) | ~40 ms |
| Rule-based cleanup and layout | ~1 ms |
| Language model cleanup (10–40 words) | ~265–660 ms |
| Paste | ~90 ms |
| **Total with the built-in rules (default)** | **~150 ms** |
| **Total when a sentence goes to the AI model** | **~250–500 ms** |

Hands-free is a longer job because it holds the whole speech, but it is not a slow one. On the same
machine, 35 seconds of continuous speech (88 words) transcribed in 524 ms with nothing dropped, and
the cleanup of a realistic 215-word dictation took about 2.3 s at either `medium` or `high`.

The reasoning behind each choice — engines benchmarked, models rejected, and why — is written up in
[docs/research/](docs/research/).

---

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the dev setup and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for how we expect people to treat each other. Found a
security problem? Please read [SECURITY.md](SECURITY.md) and report it privately rather than in an
issue.

Things that would help most:

- AMD/Intel GPU acceleration (DirectML or Vulkan)
- More languages (Parakeet is English-only; the Whisper engine is already multilingual)
- A packaged installer so Python isn't a prerequisite

## Credits

Built on [Cohere Transcribe](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) by Cohere,
[transcribe.cpp](https://github.com/handy-computer/transcribe.cpp), [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) and
[FastConformer](https://huggingface.co/nvidia/stt_en_fastconformer_hybrid_large_streaming_multi) by
NVIDIA, [onnx-asr](https://github.com/istupakov/onnx-asr),
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), [Ollama](https://ollama.com),
[faster-whisper](https://github.com/SYSTRAN/faster-whisper),
[llama.cpp](https://github.com/ggml-org/llama.cpp), [Qwen](https://huggingface.co/Qwen/Qwen3.5-4B), and
[pynput](https://github.com/moses-palmer/pynput).

The idea came from using [Wispr Flow](https://wisprflow.ai) and wanting the same convenience without
a subscription or the cloud. If you want a polished cross-platform product with a support team
behind it, go buy theirs. It is genuinely good.

LocalFlow is an independent implementation written from scratch on open-source components. It is not
affiliated with, endorsed by, or sponsored by any commercial dictation product, and contains none of
their code. Product names and trademarks belong to their respective owners.

## License

**LocalFlow's own code is [MIT](LICENSE).** Use it, fork it, ship it commercially.

**The models it downloads are not MIT, and they are not all open source.** The installer fetches
them from third parties, and their terms are yours to follow:

| What | License | What that means in practice |
|---|---|---|
| [Cohere Transcribe 2.0 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) (speech recognition) | Apache-2.0 | Free for commercial use. LocalFlow downloads the [GGUF conversion](https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf) by handy-computer. |
| [Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) (speech recognition) | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) | Free for commercial use. Credit NVIDIA if you redistribute the model or build a product on it. |
| [FastConformer streaming, English](https://huggingface.co/nvidia/stt_en_fastconformer_hybrid_large_streaming_multi) (live captions without an NVIDIA GPU) | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) | The same. LocalFlow downloads the sherpa-onnx int8 conversion of NVIDIA's model. |
| [gemma3:4b](https://ollama.com/library/gemma3) (AI clean-up, optional, not installed by default) | [Gemma Terms of Use](https://ai.google.dev/gemma/terms) | **Not an open-source license.** Google's [prohibited use policy](https://ai.google.dev/gemma/prohibited_use_policy) applies, and you must pass the same restrictions on to anyone you give it to. |
| [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) (call notes, only if you set them up) | Apache-2.0 | No restrictions. LocalFlow downloads the [GGUF conversion](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) by Unsloth. It runs in [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT). |
| [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) (optional fallback) | MIT | No restrictions. |

If the Gemma terms do not work for you, stay with the built-in rules, or point
`llm.model` at any other Ollama model you prefer. Nothing in LocalFlow depends on Gemma specifically.

Among the Python dependencies, [pynput](https://github.com/moses-palmer/pynput) is LGPL-3.0. It is
used as an unmodified library, which is what LGPL allows; if you redistribute a modified pynput you
inherit its terms.

None of this affects you dictating on your own machine. It matters if you redistribute LocalFlow
bundled with the models, or build a product on top of it.
