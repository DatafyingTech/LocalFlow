# Changelog

All notable changes to LocalFlow are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/).

## [0.6.3] - 2026-12-29

### Fixed

- **A dictation no longer waits for the clipboard.** LocalFlow keeps what you had copied and puts it back after pasting. When the program it was
  copied from did not hand it over, the three dots went on for half a minute or longer, and further dictations queued up behind it. Now the
  text is typed after a moment instead.
- **A dictation that gets stuck says so.** The dots stop, the recording is kept, and the log says what it was waiting for.
- **A call gets its transcript even when a dictation is stuck.** It could wait for ever.
- **"Open log" and "Open config.yaml" work on every PC.** Where Windows has no program for such files nothing happened; now Notepad opens them.
- **The setup works without administrator rights.** On some PCs the download of the speech model stopped with "A required privilege is not held
  by the client".

## [LocalFlow Mobile 0.3.0] - 2026-12-29

### Added

- **The phone app works without a PC**, and is now called LocalFlow Mobile. The speech model runs on the phone itself, with the PC's own rules for punctuation, corrections,
  numbers and lists. It needs no account and, after one download, no internet. It starts writing while you are still talking.
- A choice on the setup screen, *Who writes it down*: this phone, your PC, or your PC with this phone as a stand-in. Whoever had connected a PC keeps using it.
- One address that always gives the newest app: https://github.com/DatafyingTech/LocalFlow/releases/download/mobile/LocalFlow-Mobile.apk

### Changed

- The app needs a 64-bit phone and is larger, because it contains the speech library.

## [0.6.2] - 2026-12-25

### Changed

- **A new icon that matches the dot**: glowing voice bars on a dark tile, for the shortcuts, the right-click menu for files and the
  windows for call notes. Shortcuts showed the logo of Python before. The next start gives the icon to the shortcuts you already have,
  pinned ones too; one with an icon that you chose keeps it.
- **The tray icon looks like the dot**, with the same mark for each state, and is drawn for the exact size your taskbar uses, so it is
  no longer blurred.
- A new install of the full version puts LocalFlow in the Start menu, as Lite does. `install.bat -NoShortcuts` leaves it out.

## [0.6.1] - 2026-12-25

### Added

- **The tour has a page of bonus features**: turn a recording into text with a right-click, change the sounds, pause LocalFlow when
  the computer is slow, and dictate on your phone. To see the tour: right-click the dot, **Show the tour**.

- **The version for laptops has a name: LocalFlow Lite.** It is a download of its own, for every computer without an NVIDIA card. The README
  says who needs which version. Its setup tells you when the full version would suit your computer better, and never replaces a full one.

### Changed

- **"Transcribe with LocalFlow" is in the right-click menu of audio and video files from the first start on.** You no longer have to
  switch it on. After an update it is added once, and a message says so. To take it out: right-click the dot, **Right-click a file to
  transcribe**. It then stays out. `ui.add_file_menu: false` in `config.yaml`, before the first start, keeps it from being added.
- The demo clip shows how to transcribe a file from Explorer, and the README begins with a list of everything LocalFlow can do.

### Fixed

- When the graphics card was busy for a moment, dictation could stay on the slower processor for two minutes instead of a few seconds.

## [0.6.0] - 2026-12-25

### Added

- **A new speech model for PCs with an NVIDIA card**, Cohere Transcribe 2.0 Nano. On 151 real dictations it got
  2.5 % of the words wrong, the old one 4.9 %; on read-aloud text they are level. It needs about 0.6 GB of video memory instead of 3 GB. It is
  downloaded once (0.5 GB). If it cannot run, the old model, Parakeet, does the work as before. A model that you
  chose yourself stays.
- **A setup for laptops without an NVIDIA card**, made for work computers: one ZIP, no administrator rights.
- **Common IT words are written right**, in dictation and in call transcripts, when the words around them are clearly about IT.
- **A short tour after a new install.** Speech bubbles point at the dot, the headphones and the menu,
  and there is a field to try dictation in. It starts by itself once, never after an update, and never over a
  full-screen program or a call. To see it at any time: right-click the dot, **Show the tour**.
- **A new dot.** Smooth edges, real transparency, and a mark that changes shape with what LocalFlow is
  doing: bars that move with your voice, three dots while it thinks, a tick when the text is in. Every
  state can be told apart without colour.
- **The dot opens when the mouse is over it.** It stretches to the side with room and shows a pair of
  headphones to caption a call, and the last transcript once there is one. The box with **Call** is gone.
- A button says what it does when the mouse rests on it.
- **Call transcripts are named after what is in them**: the time, the caller, a few words about the call and
  the date. Everything happens on your computer. `call.name_files: false` keeps the old names.
- **When a call ends, its transcript opens** and the captions close. `call.open_when_done: false` turns
  that off.
- **The volume of the sounds can be set**: right-click the dot, **Sounds**. They are soft notes now, much
  quieter than the old beeps.
- **The captions can be hidden and shown again** during a call, from the dot and from the menu.
- **A trial, off by default: work notes and an e-mail after a call.** Right-click the dot, **Call notes > Try call notes**. A notepad
  beside the dot then lets an AI model on your computer draft notes for your ticket and, when the problem was solved, an e-mail to
  the caller. The drafts contain mistakes, so every line has to be read. It asks before it downloads the model (2.8 GB) and needs about
  3.8 GB of free memory while it writes. Passwords, codes and card numbers are left out.

### Changed

- **Faster after a break.** The card is woken up while you begin to talk. After a few seconds of rest, a short phrase
  used to take about 0.3 seconds, and takes less than a tenth now.
- **Longer speech is mostly transcribed while you are still talking**, so little is left to do when you let go of the
  key, with and without a card.
- **When the card is busy or full, the processor steps in** instead of making you wait.
- **The built-in rules clean up the text by default.** The AI model for that is an optional extra now. Whoever had it keeps it.
- **Rambling is cleaned up without an AI model.** "The thing is, the thing is that ..." is written once, broken-off starts and stutters
  go, and one endless sentence is cut where a new one begins. Fillers such as "um" and "you know" go only where the sentence is
  complete without them.
- **More lists and steps are recognised**: headings without a colon, items announced with "dash", "next item" or "number one", "First ... Next ... Finally", and "mustard, no, ketchup"
  corrects the item.
- **Numbers are written as digits where one expects them**: phone numbers, codes, money, percentages, times and dates. "One of us"
  stays as it is.
- Sign-offs with a team, a phone number or an address stay together, and file names and web addresses can be spoken.
- **Pause (free GPU)** is now called **Pause LocalFlow (frees memory)**, because it helps without a graphics card too.
- The dot moves with quiet voices too.
- The dot stays sharp on a scaled display, and comes back to its place on a second monitor.
- It follows the Windows setting **Animation effects**, and draws nothing while nothing changes.

### Fixed

- **Clear speech no longer comes back empty on computers without an NVIDIA card.** When you began to talk before the key was down,
  Parakeet sometimes left out a phrase or everything, or made a sentence up. LocalFlow now notices that and listens again. Should it still
  find no words, it tells you.
- **A picture, file or table that you had copied is still on the clipboard after a dictation.** Only text was put back before.
- **Two dictations in a row no longer run together** ("at 10.Thank you."). The second one gets a space when the cursor has not moved since.
  `inject.join_dictations: false` turns that off.
- **A headset that is unplugged and plugged in again works again without a restart**, and so does a microphone after the computer slept.
  LocalFlow tells you when the microphone is lost while you speak, and when none can be opened.
- **Corrections work the way people speak**: "starting at 9. Sorry, starting at 10" and "June third sorry, June tenth" are carried out too.
  Sentences that only sound like one ("It ended at 9. Sorry, 10 people are waiting") stay.
- **More lists, times and paragraphs in natural speech**: "Agenda for Monday. Introductions. Budget review. ..." becomes a list, "at 7.30" becomes "at 7:30",
  and long dictations get paragraphs where a new subject begins.
- Words that developers use are written right (Dockerfile, webhook, docstring, FastAPI, .env and others).
- "My signature is hard to read" no longer puts a signature into the sentence.
- LocalFlow tells you when a long text was cut in a full-screen program.
- Words could get lost in a long speech when the same wording came back later.
- The installer could end with "The unit tests failed" although everything was in place. It checks now that every part can be loaded,
  which takes a second instead of minutes.
- Should a text rule ever fail, the text is typed as it was heard instead of being lost.
- Five packages that LocalFlow uses were updated because their makers had fixed security problems or crashes in them.
- A breath, a bump or a key held by accident could type "Okay." or "Thank you.". A few words are typed only when
  there was a voice.
- The phone could not reach the PC after Windows started when Tailscale was slower than LocalFlow. It keeps
  trying now until Tailscale is there.
- **Show captions** did nothing while the captions were already showing. It is a switch now.
- The menu of the tray icon could be out of date and offer to start a call that was already running.
- The dot went back to looking ready when the speech engine could not be loaded. The error stays now.

## [0.5.1] - 2026-12-23

### Fixed

- **The Call button now shows when you hover over the dot.** The panel opened behind the window you
  were using, so it could only be seen over an empty desktop.

## [0.5.0] - 2026-12-23

**Call mode: live captions of both sides of a call, and a transcript when it ends.** Hover over the
dot and press **Call**. Dictation is also much faster on computers without an NVIDIA GPU.

### Added

- **Call mode.** It listens to your speakers and your microphone, so it works with any softphone,
  Teams, Zoom or browser call. A caption window shows **Caller** and **Me** as they speak, and a plain
  text transcript is saved when you press **Stop**. Everything runs on your computer, and no audio is
  saved. Dictation keeps working during a call and goes first. Use a headset: with loudspeakers, words
  you say while the caller is talking can be missing.
- **A panel on the dot** with **Call** and **Last transcript**, or **Stop** and **Captions** during a
  call, shown while the mouse is over it. The same entries are in the menu.
- **A transcript survives a crash.** A call that was cut off is restored at the next start, up to the
  last few seconds. When the folder for transcripts cannot be used, the default one is; when neither
  can, LocalFlow says so and lets you copy the text.
- **`llm.enabled`** (`auto`, `true` or `false`) decides whether AI cleanup is used at all.
- **`--doctor` checks call mode** and says whether AI cleanup is used, and why not.

### Changed

- **Without an NVIDIA GPU, the compact (int8) speech model is the default** and uses three processor
  threads. Existing installs download it once (about 0.7 GB) and use it from the next start. To keep
  full precision, set `asr.parakeet_quantization: fp32`. The same goes for installs made with `-CPU`.
- **Without an NVIDIA GPU, AI cleanup is timed once**, when you have not dictated for half a minute. If
  the model cannot start answering in time, it is switched off and Ollama is no longer contacted, so
  dictations stop waiting for it. With an NVIDIA GPU nothing changes.
- **Updating an install without an NVIDIA GPU no longer asks** whether to continue in CPU mode. The
  new answer applies from the update after this one.

### Fixed

- **The speech model is downloaded at a fixed revision.** Its repository changed this month, so new
  installs were getting different files than the ones LocalFlow was tested with.
- **Switching between normal and Low VRAM mode no longer breaks dictation.** When the other model was
  not on disk yet, the switch failed and left LocalFlow without a speech engine. The model is now
  downloaded first, while you keep dictating, and if that fails nothing changes.
- **A switch made while LocalFlow is paused now applies when you resume**, not only after a restart.
- **Quick dictations in a row are no longer lost.** One that you started before the text of the previous
  ones appeared could be cut off or dropped.
- **A recording is kept when anything goes wrong with a dictation**, in
  `%LOCALAPPDATA%\LocalFlow\failed_audio`, and a notification says so. Until now this only happened when
  the speech engine failed.
- **`cleanup.level: none` no longer starts, probes or warms up Ollama.**
- **A cleanup model that never answers is no longer asked every 38 seconds for ever.** The checks get
  rarer, and after a quarter of an hour happen only when you dictate.

### Notes

- Many places require everyone's consent before a call is recorded or transcribed.
- Without an NVIDIA GPU, live captions use NVIDIA's streaming FastConformer model (131 MB, CC-BY-4.0),
  downloaded once.
- `update.bat` is all an existing install needs.

## [0.4.1] - 2026-12-22

Fixes for right-click transcription, found in a second review of 0.4.0.

### Fixed

- **Files with old-style accented tags open.** An MP3, WAV or AVI whose title or artist was not saved
  as UTF-8 failed with `UnicodeDecodeError` before any audio was read.
- **A damaged or half-downloaded recording says so.** It was reported as a plain success even when
  half the audio was missing. The message now says how much was readable, for formats that record
  their full length (not WAV, AVI, OGG, AAC or MPEG).
- **An error part-way through keeps the text so far.** If the speech engine failed late in a long
  file, everything already transcribed was thrown away.
- **An interrupted first download of the speech model can recover.** Without its largest file, the
  full-precision model still counted as downloaded, so LocalFlow went offline and never fetched it.
- **The right-click menu no longer shows as off** when LocalFlow was started from a path typed in a
  different upper or lower case.
- **Clearer messages** when the model cannot be downloaded, and when the transcript had to be saved
  in another folder.

### Changed

- **Documentation:** using another language needs `asr.language` as well as `asr.engine: whisper`,
  which the guide left out. Memory use for file transcription is now listed.
- Code comments describe what the code does; notes about past bugs were removed.

## [0.4.0] - 2026-12-17

**Right-click a video or audio file to transcribe it.** Turn it on once from the dot's menu
(**Right-click a file to transcribe**). Then right-click a recording in Explorer, choose
**Transcribe with LocalFlow**, and a `.txt` appears next to it.

### Added

- **File transcription from Explorer** for 22 audio and video file types. It runs in its own window
  on the CPU, so dictation keeps working and no video memory is used. Long files are streamed and
  cut at pauses; a 12.5-minute recording took about 55 seconds, or 35 with the int8 model. FFmpeg
  does not have to be installed.
- **`--transcribe FILE`** does the same from a terminal, and **`--explorer-menu on|off|status`**
  controls the right-click entry.
- **`--doctor` checks the right-click entry** and warns if it points at a folder LocalFlow was moved
  from.

### Fixed

- **Installing or updating no longer leaves a stray file behind.** A self-test run by the installer
  wrote a tiny WAV into `%LOCALAPPDATA%\LocalFlow\failed_audio` each time.

### Notes

- The menu entry is off until you turn it on, and is stored for your Windows account only.
- Existing files are never overwritten, and transcripts are not added to `history.jsonl`.
- No new packages and no new settings. `update.bat` is all you need; the phone app is unchanged.

## [0.3.3] - 2026-10-12

### Fixed

- **Cleanup no longer drops parts of what you said.** At the `high` level (the default for
  hands-free and phone dictation) the instructions asked the model to rewrite "for clarity and
  brevity", and gemma3:4b took that as permission to summarize. It kept one sentence of two, cut
  the end off a question, or turned "skip today and shoot for Monday" into "shoot for Monday".
  The `high` level now has to keep every sentence, question and detail, and never summarize.
- **A dictated question is no longer answered.** Two more examples show the model that "help me
  understand…" or "can you write…" are text to tidy, not requests to it. At `medium` it had
  answered a dictated question ("…is the resolution").
- **New check: the cleaned text must keep your words.** If the model's output is missing more
  than 20% of your content words, it is thrown away and the rule-cleaned text is typed instead.
  Fillers, number words and the words right around a self-correction ("Friday, actually make
  that Thursday") don't count against it. Replayed over 321 real cleanups, it caught all 13
  outputs that had dropped content and rejected none that hadn't.


## [0.3.2] - 2026-10-11

**Phone app 0.1.5 types straight into the text box again.** In apps built with Jetpack Compose
or React Native (Claude, ChatGPT, Discord, Messages, YouTube), the phone could not set the
field's text, so dictations landed on the clipboard and you had to paste them. On Android 13 and
later the phone app now hands text to the field through the same input connection the keyboard
and Google's voice typing use. Setting the text, pasting and the clipboard remain as fallbacks, in
that order. The phone app shows how each of the last 15 dictations was delivered and has a
**Test typing** button. It tells the PC how the previous result was delivered (`last_insert`), so
repeated clipboard fallbacks show up as a warning in the desktop log. After updating, turn the
LocalFlow accessibility service off and on again once.

**Speech model: still Parakeet TDT 0.6B v2, on purpose.** Newer open models were benchmarked on
this hardware. On 73 real recordings (LibriSpeech, 1,150 words), v2 made 2.9% word errors
against 4.0% for the Parakeet v3 "Ultra" retrain, at the same speed. Ultra won on a small set of
IT jargon, but it heard the spoken command "comma" as "Kama". Leaderboard leaders (Granite,
Canary-Qwen, Qwen3-ASR, Cohere) need PyTorch and several times the VRAM. To fix words v2 mishears,
add them to `cleanup.dictionary` in `config.yaml`.


Fast results between fallbacks. Every way the cleanup model, the GPU or the phone could make you
wait was triggered on purpose, with real recordings, through both the desktop pipeline and the
phone API, and timed. These are the ones that were slow or lost text, and what changed.

### Fixed

- **A hung Ollama no longer makes every dictation wait.** When Ollama was running and accepting
  connections but not answering (a wedged model runner), each dictation waited out the whole
  per-word timeout — 3.3 to 4.0 seconds measured — before falling back to the rule-cleaned text,
  and then the *next* dictation waited all over again, because a timeout was not treated as a
  problem. A hands-free speech waited 60 seconds per segment. Now the cleanup model has to start
  answering within `llm.first_token_ms` (default 1500 ms), counted from the moment the cleanup step
  begins rather than from when the request is sent; Ollama's reply is read as a stream so the
  first word proves it is alive. A stall or timeout opens a "circuit breaker": for `llm.breaker_s`
  (default 30 s) dictations skip the model with no wait at all, while a background check sends it a
  tiny request and closes the breaker the moment it answers. Measured: first dictation after the
  hang about 1.7 s to text instead of 4.5 s, every one after it about 0.1–0.4 s instead of 4.5 s.
- **A dead Ollama costs one third of a second, not two.** The "is the model loaded?" question now
  gives up after 0.3 s instead of 1 s, and remembers that nothing answered so the cleanup call right
  after it does not knock again. Phone requests no longer re-probe Ollama synchronously before
  transcribing (that alone cost about 1.8 s per request while Ollama was down); the check runs in
  the background. `/v1/health` still re-probes as before.
- **Two-minute hands-free speeches are no longer lost.** Parakeet looks at the whole recording at
  once, so its GPU memory grows with the square of the length: a 2-minute speech ran out of the
  3 GB the speech engine is allowed, failed again after the automatic engine reload, and the speech
  was gone (on the phone: a 500 after 38 s). Long recordings are now transcribed in pieces of up to
  30 seconds (`asr.max_chunk_s`), each cut at the quietest moment between 20 and 30 seconds in, so
  at a pause rather than in a word. Whisper is unchanged (it windows long audio itself).
- **Nothing is thrown away when the speech engine cannot recover.** If transcription still fails
  after the automatic reload, the recording is saved to `%LOCALAPPDATA%\LocalFlow\failed_audio\`
  and the notification says where. The reload itself also skips its separate warm-up run (the
  retried transcription is the warm-up), so recovering from "CUDA failure 999" is quicker.
- **Phone requests are served first come, first served, and never wait past their own timeout.**
  Ten phone requests at once (or a phone and a desktop dictation) were served in whatever order the
  operating system picked. The pipeline lock is now strictly first-in, first-out. And a phone
  request queued behind a long speech used to sit there until the phone's own 30-second read
  timeout fired, after which the PC did the work for nobody; it now waits at most 15 s (60 s for a
  hands-free request) and then gets an immediate `503` whose error starts with `busy`, so the phone
  keeps the recording and can retry.
- **A phone that disconnects mid-request is handled cleanly.** Writing the answer to a phone that
  had already gone raised an error that was printed to a console that does not exist under
  `pythonw`; it is now one line in the log (and the text is in `history.jsonl` as always). A phone
  that sends its headers and then goes silent is dropped after 30 seconds instead of holding a
  server thread forever. The pipeline lock is always released.
- **Restart from the menu no longer drops the dictation in progress.** Restarting while a phone
  request was being transcribed killed it mid-way: the phone got a connection reset and nothing
  reached history. Restart now answers new phone requests with `503` ("LocalFlow is restarting"),
  lets queued desktop dictations and the one in flight finish and be delivered (for up to 8
  seconds, so a wedged pipeline still cannot block a restart), and only then restarts.
- **"Friday question mark?" no longer comes out as "Friday??"** in the rule-cleaned text. The
  speech engine often adds its own question mark after the spoken one; the two are now merged.

### Added

- **`last_insert` on `POST /v1/dictate`** (docs/API.md): the phone reports how it delivered the
  previous result (`commit`, `settext`, `paste`, `clipboard` or `none`). It is shown on that
  dictation's log line (`| prev insert: clipboard`) and stored in its history record as
  `prev_insert`. Every fifth clipboard or paste fallback in a row from the same app is logged as a
  warning naming the app, so a regression in phone typing is obvious from the desktop log.
- New optional config keys, with their defaults: `llm.first_token_ms: 1500`,
  `llm.breaker_s: 30` (0 turns the breaker off), `asr.max_chunk_s: 30` (0 turns chunking off).

## [0.3.1] - 2026-09-22

### Fixed

- **Choosing the Whisper engine no longer kills LocalFlow on startup.** Setting
  `asr.engine: whisper` (from the menu or the config file) and restarting produced an app that
  closed and did not come back. The startup check that decides whether LocalFlow needs the
  internet only knew about Parakeet: for any other engine it answered "the model is cached"
  as soon as *any* `.onnx` file existed under `models`, which a Parakeet cache always satisfies.
  LocalFlow then set `HF_HUB_OFFLINE=1`, faster-whisper could never fetch its own weights, and
  the load died with `LocalEntryNotFoundError` / `OfflineModeIsEnabled`. The check is now
  engine-aware: for Whisper it looks for that model's own snapshot (`models--<org>--<name>`)
  and for a real `model.bin` inside it, so an interrupted download does not count either. When
  the model is missing LocalFlow stays online and prints the same one-line
  "Downloading the speech model (about 1.5 GB). This happens once." with Whisper's own size.
  This is the same class of bug that was fixed for the int8 Parakeet weights in 0.3.0, and it
  is now fixed for every engine. Verified end to end: with an empty model folder and
  `engine: whisper`, LocalFlow downloads the 1.6 GB model and starts.
- **A speech model that cannot load no longer takes the whole app down.** Whatever the cause —
  no internet on a first run, a missing CUDA DLL, a full disk — LocalFlow now stays up in its
  error state instead of disappearing: the dot and the tray icon stay put, a notification names
  the real reason and what to do about it ("The Whisper model could not be downloaded (no
  internet…). LocalFlow is running but cannot transcribe. Right-click the dot → Restart
  LocalFlow to try again, or pick a different engine…"), and the whole menu keeps working, so
  the engine can be switched back and the log opened without hunting for a process to kill.
  `/v1/health` answers with `ready: false` and a new `error` field carrying the same sentence,
  and the reason is written to `last_error.json` so `--doctor` reports it afterwards ("Last
  start: the speech engine failed to load at … "). Nothing on the startup thread can escape any
  more.
- **A stray control character no longer lands in your text.** The replacement in the spoken-
  punctuation tidy-up had been written into `cleanup.py` as a literal control byte instead of the
  backreference it was meant to be, so saying "is that right comma question mark" pasted
  "Is that right" followed by an invisible ^A instead of the question mark. Found while checking
  the source files for stray bytes.

### Changed

- **Dictation no longer waits for a cold cleanup model.** Two patterns in the log wasted real
  time and then threw the work away: waits of 6,277, 7,216, 8,530 and 10,332 ms that ended in
  `(skipped)` — the user sat through the whole timeout and still got the rules-only text — and
  blocking cold loads such as `llm 18364 ms` for the single word "Okay.". Measured on a free GPU
  with the model already warm, the same cleanup takes 251, 346 and 580 ms, so the code was never
  the problem: a cold or contended model was. Before each cleanup call LocalFlow now asks Ollama
  whether the model is actually in VRAM (`/api/ps`, a few milliseconds, cached for two seconds so
  a segmented speech asks once). If it is not, it does not wait: the rules-cleaned text is used
  for this utterance, the model is warmed in the background, and the next dictation gets it —
  logged as `cleanup skipped: model was not loaded (warming it for next time)`. The same check
  runs at the start of a whole hands-free speech, so a long speech cannot block on a cold model
  either. Turn it off with `llm.skip_when_cold: false`. Measured on the phone API with the model
  evicted: the first dictation came back in 435 ms (skip logged) while the background warm took
  8,879 ms, and the next one used the model in 178 ms.
- **`llm.timeout_ms` now defaults to 2500 instead of 6000.** With a cold model skipped rather
  than waited for, the interactive budget only has to cover a warm model, which measures
  150–600 ms. `llm.timeout_per_word_ms`, `llm.timeout_max_ms` for long text and the generous
  `llm.handsfree_timeout_ms` are unchanged, and the rules-only fallback is exactly as it was:
  nothing you say is ever lost.

### Added

- **A slow transcription now says why it might be slow.** Recognition normally takes 85–400 ms;
  the log also holds spikes of 4,509 and 5,428 ms, which is another program using the GPU rather
  than anything LocalFlow did. Anything over 1,000 ms is now logged as
  `slow transcription (N ms) — something else may be using the GPU`.
- **The README documents what the two speech engines actually cost**, measured on the same four
  recordings, because the engine was switched in the hope that Whisper would be faster and it is
  about three times slower.
- `--doctor` reports whether the model the *configured* engine needs is cached, and whether the
  speech engine failed to load the last time LocalFlow started.

## [0.3.0] - 2026-09-21

### Added

- **One-click updates: `update.bat`.** Double-click it and LocalFlow fetches the latest files over
  its own folder — `git pull --ff-only` if you cloned the project, otherwise the ZIP from GitHub —
  re-runs the installer, and starts LocalFlow again if it was running. It prints the old and the
  new version number. Your `config.yaml`, history, log, downloaded models and `.venv` are not part
  of the download, so nothing of yours is touched, and your "Start with Windows" choice is left
  exactly as it was. (The updater overwrites the two files that are running it, so the whole batch
  body is one parenthesised block and the installer is run from a copy in your temp folder;
  without that, cmd.exe reads the replaced file from where it left off and fails with garbage.)
- **Low VRAM mode.** A new tray/dot menu item, **Low VRAM mode (frees 2.4 GB, slower)**, swaps the
  speech model for its compact int8 build and reloads it in the background. Measured on an RTX
  4070 SUPER over four real recordings: full precision uses 3,019 MB and takes 74 ms per
  dictation, int8 uses 625 MB and takes 429 ms, and the transcripts were word-for-word identical
  on all four. So it hands about 2.4 GB back to your games for about a third of a second per
  dictation. `install.ps1` now reads your card's total video memory and turns the mode on by
  itself below 6 GB, explaining why; `-LowVram` and `-FullPrecision` force either choice.
- **LocalFlow starts Ollama when Ollama has not started itself.** Ollama's Windows Startup shortcut
  does not always fire, and when it does not, cleanup silently drops to the rules-only pass. If a
  health probe fails, the host is this machine, cleanup is not switched off, and Ollama is
  installed but no `ollama*` process is running, LocalFlow launches it (the tray app if present,
  otherwise `ollama serve`) — hidden, detached, at most three times per session and five minutes
  apart, with every attempt and its outcome in the log. Turn it off with
  `llm.autostart_ollama: false`.
- `--doctor` reports which speech-model precision is active and what it costs in video memory,
  the configured `llm.num_ctx`, and whether LocalFlow will start Ollama for you.

### Changed

- **`llm.num_ctx` now defaults to 4096 instead of 8192.** The largest request LocalFlow can ever
  send is one full 400-word segment at level `high`: 835 prompt tokens plus at most 1,040 tokens of
  output, about 1,875 in total. 4096 therefore leaves more than twice the headroom that is ever
  used, while taking gemma3:4b from 4,060 MB of video memory down to 3,832 MB — about 230 MB back,
  with no change in speed. Long hands-free speeches are unaffected because they are already cleaned
  in 400-word segments rather than one giant request. The only reason to raise it is raising
  `llm.segment_words`, and LocalFlow now logs a warning at startup if those two are set so that a
  segment can no longer fit.

### Fixed

- **An Ollama that vanished mid-session was often mistaken for a slow one.** When nothing is
  listening on the port, the connection attempt usually times out before Windows gets around to
  refusing it, and LocalFlow filed that as an ordinary "the GPU is busy" timeout. So `llm_ok`
  stayed `true`, the health re-probe never started, and every dictation quietly fell back to the
  rules pass until the app was restarted. A connection that is never answered is now reported as
  what it is, which is also what lets the new "start Ollama for me" behaviour above notice.
- **`asr.parakeet_quantization: int8` could never work on a fresh machine.** The "is the model
  already downloaded?" check looked for any `.onnx` file at all, so a cache holding only the
  full-precision weights counted as a hit; LocalFlow then switched Hugging Face into offline mode
  and the int8 weights could never be fetched ("cached snapshot ... is incomplete: 2 file(s) are
  missing"). The check now names the exact files each precision needs, and the one-line
  "Downloading the speech model" message quotes the right size (about 0.7 GB for int8, about
  2.5 GB for full precision).

## [0.2.6] - 2026-09-21

### Fixed

- **Install failed on Python 3.11.** `numpy` was pinned to 2.5.2, which has no Python 3.11 build
  (numpy 2.5 dropped 3.11), so `install.bat` stopped at the first package for anyone on 3.11 even
  though 3.11 is documented as supported. The pin now selects 2.4.6 on Python 3.11 and 2.5.2 on
  3.12 and newer. Every pin in both requirements files was re-checked against the real resolver
  on 3.11, 3.12 and 3.13, and a full install plus the speech self-test was run on Python 3.11.

### Changed

- CI now runs the whole `tests` directory instead of one file, and Windows runners execute the
  hotkey, text-injection and phone-API tests. That change is what exposed the bug above.

## [0.2.5] - 2026-09-21

### Fixed

- **Pressing Ctrl on its own could start a recording.** The set of held keys was built only from
  key-down and key-up events, and Windows does not deliver a key-up in several ordinary
  situations: locking the PC with Win+L, a UAC prompt, or an administrator window in front. The
  Windows key then stayed "held" forever, so the next lone Ctrl looked like Ctrl+Win. The only
  cure was to tap Ctrl+Win again. LocalFlow now checks the real keyboard state before acting on
  a press and drops any key Windows says is up, and a watchdog does the same every 150 ms.
- The mirror image of the same bug: a recording that never stopped because the key-up was
  swallowed mid-hold now ends on its own within about a third of a second.
- First tests for the hotkey state machine (`tests/test_hotkeys.py`).
- **Dictations lost after the PC wakes from sleep.** When the GPU context dies ("CUDA failure
  999", after sleep or a display-driver reset) every transcription failed until the models were
  reloaded by hand with Pause then Resume, and each failed dictation was thrown away. LocalFlow
  now reloads the speech engine by itself and transcribes the same audio again, so nothing is
  lost; it only reports an error if the reload does not help.

### Added

- **Restart LocalFlow** in the tray and dot menu. It starts a fresh copy and forces the old one
  out if it has not exited within a few seconds, so it works even when the app is wedged.

## [0.2.4] - 2026-09-14

A friend with a gaming PC and no developer habits tried to install LocalFlow from the README. He
got Python 3.14 from python.org's big yellow button, the installer told him "No supported Python
found" while a Python sat right there on his PATH, and that was the end of the attempt. This
release is that walk-through, fixed.

### Fixed

- **The Python link handed out a version LocalFlow cannot use.** The README now links the
  Python **3.12** release page directly, says plainly not to press the big yellow Download button,
  and reminds you to tick *Add python.exe to PATH* (the Microsoft Store's Python 3.12 works too and
  has no checkbox to forget).
- **"No supported Python found" now says what it found.** The installer looks at every Python it
  can reach and reports it by version and path — *Found Python 3.14.0 at C:\... but LocalFlow needs
  3.11 to 3.13* — instead of implying there is no Python at all.
- **Autostart registration was broken in the installer.** A stray control character had crept into
  the path to `tools\autostart.ps1`, so every install said *cannot register the task* no matter how
  you answered. The tray menu's **Start with Windows** was unaffected.
- **A small C: drive could fail the install halfway through.** pip unpacks every wheel in `%TEMP%`,
  which lives on C: even when LocalFlow does not, and the CUDA wheels alone are about 2 GB. The
  installer now points pip's temporary folder at the LocalFlow drive for the duration and warns if
  C: is short anyway.
- **`install.bat` no longer depends on PATH** to find PowerShell; it calls it by full path, so a
  damaged PATH gives a real install instead of "powershell is not recognized".
- **The blue dot is documented.** LocalFlow is blue, not grey, while the speech model loads. The
  README's dot table, the install banner and the first-launch instructions now all say *a blue dot
  appears while it loads; when it turns grey, you're ready*.
- **Uninstall said the wrong thing.** It claimed nothing is installed into Windows (the autostart
  task is), told you to delete a `shell:startup` shortcut that no version has created since 0.2.3,
  and did not mention the 3.3 GB Ollama model left behind. All three corrected, with turning
  autostart off as step 0.
- **CPU mode no longer looks broken.** Installing with `-CPU` (or setting
  `asr.allow_cpu_fallback: true`) had the smoke test print *ERROR ... CUDAExecutionProvider not
  available* and *WARNING ... CUDA provider will fail*, and `--doctor` answered with three
  warnings. Choosing CPU is not a fault: those lines are now a single INFO —
  *CPU mode (as configured): running without CUDA* — and the NVIDIA, ONNX Runtime, ORT-wheel and
  cuDNN rows read `[OK] ... CPU mode, as configured`, so the report ends with *Everything checks
  out.* The warnings still appear for anyone who did **not** choose CPU and has no CUDA — which
  really is a problem.
- **The one-time model download is readable again.** It used to scroll past an
  *unauthenticated requests to the HF Hub* notice and about eighty `INFO httpx: HTTP Request: GET
  https://huggingface.co/...` lines full of signed tokens. LocalFlow now turns the `httpx` and
  `huggingface_hub` loggers down to WARNING, sets `HF_HUB_VERBOSITY=warning` and
  `HF_HUB_DISABLE_TELEMETRY=1`, and prints one plain line — *Downloading the speech model (about
  2.5 GB). This happens once.* — above the progress bar, which is untouched.
- **A misspelt installer flag is no longer ignored.** `install.bat -cpu-only` used to run a full
  GPU install as though nothing had been typed. `install.ps1` now declares `[CmdletBinding()]`, so
  an unknown switch stops the install in under a second with PowerShell's *A parameter cannot be
  found that matches parameter name 'cpu-only'* and nothing is created.
- **Unattended runs no longer answer their own questions.** With input redirected
  (`install.bat < nul`, a CI job, a management tool) `Read-Host` returns an empty string, and the
  autostart prompt's default *yes* registered the scheduled task without anyone agreeing to it —
  the winget Python offer could install Python the same way. The installer now detects redirected
  input (`[Console]::IsInputRedirected`) and, unless `-Autostart`/`-NoAutostart` said otherwise,
  skips the prompt, registers nothing and prints *Not starting automatically (no interactive
  console). Turn it on later from the tray menu: Start with Windows.* Python is never installed
  unattended either: it prints the download link unless the new `-InstallPython` switch was passed.

### Added

- **The installer offers to install Python for you.** When no usable Python is found and Windows'
  package manager is available, it asks (Enter for yes) and installs Python 3.12 with winget,
  refreshes PATH in place and carries on with the install. `-NoPythonInstall` skips the offer,
  `-InstallPython` accepts it without asking (the only way to install Python in an unattended run);
  `-Python <path>` still wins.
- **`doctor.bat`** — double-click it to run the full self-check and read the report in a window
  that stays open. It is what the README, the install banner and the About box now point at, and
  there is a **Run doctor** item in the dot and tray menus that opens it.
- **`uninstall-autostart.bat`** — one double-click removes the scheduled task, for people who would
  rather not hunt through a menu before deleting the folder.

### Changed

- **Honest numbers and clearer prompts in the installer.** The package step says *about 2-3 GB,
  5-15 minutes on a normal connection* rather than "a few hundred MB"; the speech model download
  announces its size before it starts; and the autostart question reads *Start LocalFlow
  automatically when you sign in to Windows? Press Enter for yes, or type n then Enter for no*,
  explaining that it restarts LocalFlow if it crashes and that Quit from the menu is respected.
- **The README leads with the desktop.** A line under the tagline points straight at the three
  install steps and says the phone half is optional; the phone bullet moved to the end of
  Highlights and is marked optional; and the ZIP instructions now warn about the second
  `LocalFlow-main` folder inside the first, with the SmartScreen "Run anyway" note where you
  actually meet it.

## [0.2.3] - 2026-09-14

Windows logged a user's session out and straight back in (Winlogon 7002/7001, four seconds
apart). That closed LocalFlow and Ollama, nothing brought either back, and the phone spent the
rest of the day saying "PC not reachable, is Tailscale on?" — while Tailscale was fine. This
release removes all three reasons that took a day to work out.

### Added

- **Autostart.** `install.bat` now offers (default **yes**) to register a per-user scheduled
  task named `LocalFlow`: at sign-in, 20 s delay, restarts up to 10 times a minute apart, no
  execution time limit, a second launch ignored. `-Autostart` / `-NoAutostart` answer it
  non-interactively, and re-running updates the task instead of adding another. The tray and dot
  menus gained a **Start with Windows** tick that registers or removes exactly the same task
  (no elevation: it is a per-user task). The definition lives in one place,
  `tools/autostart.ps1`, so the installer and the app cannot drift apart.
- **`--doctor` reports autostart**: whether the `LocalFlow` task exists and its state, and
  whether Ollama has a startup entry of its own (Startup folder `Ollama.lnk` or `HKCU\Run`).
- **Single-instance guard.** Starting LocalFlow a second time used to give you two dots and two
  hotkey listeners. The second copy now logs it, says *LocalFlow is already running*, and exits 0.

### Fixed

- **`llm_ok` recovers on its own.** Ollama was probed once, at startup, so a LocalFlow that came
  up before Ollama reported `llm_ok: false` on `/v1/health` forever and silently ran rules-only
  cleanup until someone restarted it. Reachability is now live: a light background timer
  re-probes every 30 s while it is false (and stops once it is true), every dictation and every
  `/v1/health` and `/v1/warm` re-probe on demand, and a request that fails because Ollama went
  away flips it back to false and restarts the timer. When Ollama returns, the normal warmup runs
  once and the log says `Ollama is back; cleanup re-enabled`. All existing fallback behaviour is
  unchanged: cleanup never waits for the LLM and never loses your text.

### Android (0.1.4)

- **"PC not reachable, is Tailscale on?" is gone**, replaced by the three things that actually
  happen, each with its own toast: *Tailscale is off on this phone, or the PC name is wrong*
  (the name did not resolve), *The PC is on the network but LocalFlow is not running on it*
  (connection refused — the exact incident above), and *The PC is offline or asleep* (connect
  timeout or no route).
- **Tapping the red ring repeats the last error message**, which previously vanished with the
  toast after two seconds.
- **Diagnose** button on the setup screen: runs the health call and prints which of the three it
  was plus the raw exception class, for bug reports.

## [0.2.2] - 2026-09-12

### Fixed

- **`install.bat` run on its own, or from inside the ZIP, no longer fails with a confusing
  "No such file or directory: requirements.txt".** The installer now checks that it is inside a
  complete copy of the project. If the files are missing it downloads them next to itself and
  carries on; if it was launched from inside the ZIP (Windows runs it from a temp folder), it
  says so and tells you to extract first. `-FetchOnly` downloads the files and stops.

## [0.2.1] - 2026-09-12

### Added

- `POST /v1/warm` on the phone API. The PC unloads its cleanup model after idling and reloading
  it takes several seconds; the desktop hides that behind the hotkey key-down, but a phone gave
  the PC no such signal, so the first dictation after a pause waited 4 to 9 s. The phone app
  (0.1.3) now calls this the moment recording starts and when a text field gains focus, so the
  reload overlaps with speaking. Contract in `docs/API.md`.

## [0.2.0] - 2026-09-11

### Added

- **Phone access.** A small HTTP API on the PC (`server.enabled`, off by default) lets another
  device send audio and get back the same cleaned text the desktop hotkey produces. It listens
  only on `127.0.0.1:8770`; `tailscale serve` exposes it on your Tailscale name with no firewall
  change. Bearer-token auth, WAV or raw PCM input with resampling, `mode=ptt` or `handsfree`,
  the same one-at-a-time lock as the desktop path. Tray menu gains **Enable phone access** and
  **Phone setup** (copies a `URL|TOKEN` line for the phone). Contract in `docs/API.md`.
- **Android app** (`android/`, released separately as `android-v*` tags). A floating dot over
  every app: hold for one phrase, tap for hands-free with a live waveform and discard/send
  buttons, same colours as the desktop. Text is typed at the cursor through an accessibility
  service, with clipboard fallback. Setup guide in `docs/ANDROID.md`. Compiled and unit-tested;
  first device runs are by the community.
- `run_pipeline` in `localflow/__main__.py`: the transcribe-and-clean pipeline as a reusable,
  side-effect-free function shared by the hotkey path and the API.

### Changed

- The privacy statement now distinguishes "never leaves this machine" (default) from "never
  leaves your own devices" (phone access on).

## [0.1.1] - 2026-09-11

### Changed

- **Hands-free now records the whole speech** and transcribes it in one pass when you stop
  (`audio.handsfree_mode: whole`, the new default). Nothing is pasted while you talk. The result
  is cleaned at the new `cleanup.handsfree_level` (default `high`), the same enhanced pass the
  polish hotkey uses. The previous chunk-at-every-pause behaviour is still available as
  `audio.handsfree_mode: chunked`.
- `audio.handsfree_vad_threshold` default lowered from `0.008` to `0.002` for chunked mode. The
  old value sat above a normal speaking level (around 0.003 RMS), so real speech was classified as
  silence: chunks closed while the speaker was still talking and the "only silence so far" buffer
  trim discarded words. This was the root cause of hands-free dropping words during continuous
  speech.

### Added

- **Segmented cleanup for long speech** (`llm.cleanup_long`). A transcript is split at sentence
  boundaries into segments of about `llm.segment_words` (new, default 400) words, each cleaned
  with `llm.handsfree_timeout_ms` (new, default 60000), then joined. A segment whose cleanup fails
  or times out falls back to the rules-based Backtrack for that segment alone, so one slow request
  no longer throws a whole speech back to raw text.
- Sentences opening with a spoken correction ("No, no, wait.", "I meant to say", "scratch that",
  "actually", "oops") are glued to the sentence before them, so a correction is never split from
  what it corrects by a segment boundary.
- `llm.num_ctx` (new, default 8192) raises the cleanup model's context window so about 25 minutes
  of speech fits. This costs roughly 0.5 GB more VRAM for gemma3:4b than the 4096 default; the
  README's VRAM guidance now says to set it back to 4096 on 4 GB and 6 GB cards.
- A real-voice demo recording in the README, produced by `python -m tools.record_demo`.

### Fixed

- A spoken "question mark" at the end of a sentence the recogniser had already punctuated produced
  `??`. Duplicate terminal punctuation is now collapsed, with ellipsis (`...`) preserved.

## [0.1.0] - 2026-09-09

First public release. A fully local push-to-talk dictation app for Windows: hold a hotkey, talk,
release, and cleaned text appears in whatever text field has focus. Nothing leaves the machine.

### Added

- **Push-to-talk dictation** (`Ctrl+Win` by default) with a 400 ms pre-roll buffer, so the start
  of a phrase is never clipped. Release finalizes and pastes the whole utterance.
- **Hands-free mode** - double-tap the PTT chord, press `Ctrl+Win+Space`, or click the dot;
  chunks are transcribed and pasted at every ~700 ms pause while you keep talking.
- **Speech recognition on the GPU**: NVIDIA Parakeet TDT 0.6B v2 via `onnx-asr` on the ONNX
  Runtime CUDA provider (~40 ms for a 5.8 s clip on an RTX 4070 SUPER), with
  faster-whisper large-v3-turbo as a selectable fallback engine and an optional CPU mode.
- **Deterministic rules cleanup** (~1 ms, no LLM required): filler removal, spoken punctuation,
  self-correction "Backtrack" ("scratch that", "no no, I meant ..."), duplicate-word collapse,
  a personal dictionary, snippet expansion, spoken-list formatting, and a trailing
  "press enter" command (the only way Enter is ever pressed).
- **Optional local LLM cleanup** through Ollama (`gemma3:4b`) at four levels
  (none / light / medium / high) with scaled timeouts, a strict edit-only prompt and a sanity
  guard; any failure, timeout or suspicious output falls back to the rules text, so an
  utterance is never lost. A separate polish hotkey (`Ctrl+Win+Alt`) runs the high-quality pass.
- **Text injection** by clipboard paste with clipboard restore, or per-key scan-code `SendInput`
  typing for games that ignore synthetic `Ctrl+V` (auto-selected for fullscreen apps and
  `inject.type_apps`).
- **Flow Dot overlay** - a 22 px always-on-top, draggable, click-to-toggle status dot that never
  steals keyboard focus - plus a tray icon with the same menu (cleanup level, ASR engine,
  microphone, pause/resume, sounds, config/history/log shortcuts).
- **GPU citizenship**: capped ONNX Runtime VRAM arena, `keep_alive`-based LLM eviction, manual
  "Pause (free GPU)", optional auto-pause and dot-hiding while a fullscreen app is in front.
- **Local JSONL history** with per-utterance latency breakdown, plus a rotating log file.
- **Configuration** in `config.yaml`, seeded from the documented `config.example.yaml`, with
  per-app cleanup levels and deep-merged defaults so partial files are fine.
- **Installer**: `install.bat` / `install.ps1` with Python auto-detection, pre-flight checks
  (OS, 64-bit, driver version, disk space, Ollama), a no-GPU CPU mode, and an ASR smoke test.
- **Diagnostics**: `python -m localflow --version` and `python -m localflow --doctor`
  (Python, OS, GPU and driver, ONNX Runtime providers, cuDNN DLLs, Ollama and its models,
  audio input devices, config and model paths).
