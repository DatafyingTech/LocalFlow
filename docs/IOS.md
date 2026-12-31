# LocalFlow Mobile, for iPhone

A keyboard with a dot that dictates into any app on your iPhone. **It works by itself:** no PC, no account, no
internet once it is set up, and what you say never leaves the phone. If you use LocalFlow on a PC, the
iPhone can also let that PC do the work.

> **Status.** Being tested, not released yet. This page describes how it is meant to work. How fast it is,
> how much memory it takes and how long it stays alive in the background has not been measured on a real iPhone.
> If something misbehaves, see [What to report](#what-to-report).

## Good to know first

LocalFlow is not in the App Store. Apple lets you install such an app for free with your own Apple ID, but
**it then runs for 7 days** and has to be renewed. A small helper app called AltStore does the renewing by itself.
Your settings and the speech model stay on the phone.

Without the 7 days there is only Apple's paid developer account (99 US dollars a year; an app installed with it runs for a year).

## Install in six steps

You need the iPhone, its cable, a Windows PC, and about 20 minutes. This way uses **AltStore Classic**
([why this one](#other-ways-to-install)). Its own instructions, with pictures, are
[here](https://faq.altstore.io/altstore-classic/how-to-install-altstore-windows).

1. **On the PC: two programs.** Install [iTunes](https://apps.microsoft.com/detail/9pb2mz1zmb1s) and
   [AltServer](https://cdn.altstore.io/file/altstore/altinstaller.zip) (open the ZIP, run `Setup.exe`). Search for
   *AltServer* in the Windows menu, right-click it, choose **Run as administrator**, and allow **private networks**
   if Windows asks. It sits as a small icon at the bottom right.
2. **Connect the iPhone** with the cable, unlock it and tap **Trust**. In iTunes, sign in with your Apple ID, click the
   little phone, and switch on **Sync with this iPhone over Wi-Fi**.
3. **Put AltStore on the iPhone.** Click the AltServer icon → **Install AltStore** → your iPhone, and type an Apple ID and its
   password ([is that safe?](#is-it-safe-to-type-my-apple-id-there)).
4. **Allow it on the iPhone.** Two places in Settings:
   - General → **VPN & Device Management** → your Apple ID → **Trust**.
   - Privacy & Security → at the very bottom **Developer Mode** → on. The iPhone restarts; unlock it and confirm.
5. **Install LocalFlow.** On the iPhone, download `LocalFlow.ipa` from the newest green run on
   [this page](https://github.com/DatafyingTech/LocalFlow/actions/workflows/ios.yml?query=branch%3Aios-app) (until
   it is released you need a GitHub account for that, and the file is inside a ZIP: tap it once in the Files app).
   Then open AltStore → **My Apps** → **+** → `LocalFlow.ipa`. AltStore says that the *App Contains Extensions*:
   choose **Keep App Extensions**. The keyboard is one of them.
6. **Open LocalFlow** and follow [First setup](#first-setup).

**If something is blocked**

- *"Your account information was entered incorrectly (-20970)", and the password is right:* AltServer or AltStore is too old.
  Apple changed its sign-in at the end of December 2026; AltServer 1.8.8 and AltStore 2.3.5 or newer work.
- *Developer Mode is not in the list:* it appears only after step 3. Do that first, then look again.
- *The iPhone does not show up in AltServer:* unlock it, use another cable or socket, and keep iTunes open. If it still
  does not, take iTunes [from Apple](https://support.apple.com/en-us/106372) instead of the Microsoft Store.
- *"Maximum App ID limit":* Apple allows ten a week per free Apple ID, and LocalFlow needs three. Wait until the week is over.
- *"3 apps":* Apple allows three such apps on one iPhone at a time; AltStore is one of them, LocalFlow another.

## Renewing every 7 days

AltStore does it by itself while it can reach its helper. Choose one of two ways:

| | What it needs | Set it up |
|---|---|---|
| **With your PC** | The PC is on, AltServer runs, and the iPhone is in the same Wi-Fi now and then | [Let AltServer start with Windows](https://faq.altstore.io/altstore-classic/altserver): its menu has an entry for that. In AltStore → Settings, leave **Background Refresh** on |
| **Without a PC** | Wi-Fi (not mobile data) and the free app LocalDevVPN, switched on while it renews | AltStore → Settings → **Set up Remote AltServer…** and follow the steps ([instructions](https://faq.altstore.io/altstore-classic/remote-altservers)) |

iOS decides when AltStore may work in the background, so do not rely on it blindly. **Once a week, open AltStore → My
Apps and look at the number of days** next to LocalFlow. Tapping it, or **Refresh All**, starts again at 7. A weekly
reminder on the phone is a good idea.

**You missed a week?** LocalFlow and its keyboard do not open any more. Nothing is lost:

- AltStore still opens: tap the button with the days next to LocalFlow.
- AltStore does not open either: connect the iPhone to the PC and choose AltServer → **Install AltStore** again, then renew
  LocalFlow in it.
- **Do not delete LocalFlow or AltStore.** Installing over them keeps everything; deleting LocalFlow deletes its settings
  and the speech model (a download of up to 1 GB).

Always use the same Apple ID. With another one LocalFlow becomes a second, empty app.

## First setup

LocalFlow lists what is still missing; the headline at the top always names the next step.

1. **Get the speech model.** Tap **Download** (about 1 GB, once, over Wi-Fi). You can close the app meanwhile.
2. **Allow the microphone.**
3. **Add the keyboard.** Tap **Open Settings** → **Keyboards** and switch on **LocalFlow** and
   **Allow Full Access**. (No *Keyboards* there? Settings → General → Keyboard → Keyboards → Add New Keyboard.)
4. **Try it here.** The app has a field to practise in. The tick next to *Full Access* comes when you have opened the
   LocalFlow keyboard once.

iOS shows a warning about Full Access: a keyboard that has it *could* send away what you type. That is Apple's text for every
such keyboard. LocalFlow needs it for one thing, which is to exchange the start signal and the finished text with the
LocalFlow app. The keyboard does not record, store or send what you type, and it does not use the internet.
iOS itself switches back to Apple's keyboard in password fields.

## Using it

1. Tap into a text field and hold the **globe key** until the list appears; choose **LocalFlow**. iOS remembers it.
2. **Tap the dot.** The first time, LocalFlow opens: it has to, because Apple gives a keyboard no microphone. Go back to
   your app: tap its name at the top left, or swipe right along the bottom edge.
3. **Tap the dot again and talk.** Tap the **✓** when you are done, or the **✕** to throw it away. The text appears at the cursor.

From then on the dot records at once, without opening the app, for as long as LocalFlow goes on listening.

| Do this | What happens |
|---|---|
| **Tap** the dot | Hands-free: talk as long as you like (up to 20 minutes). Tap the ✓ or the waveform when done, the ✕ to discard |
| **Hold** the dot, talk, **release** | Push-to-talk. Slide onto the **✕** before letting go to throw the recording away |
| Say "**press enter**" at the end | LocalFlow leaves the words out and presses the Return key for you, if the switch in the app is on (it is by default) |

The marks are the same as on Android and on the PC:

| Dot | Meaning |
|---|---|
| Small white light | Ready |
| Small grey ring | The microphone is off; a tap opens LocalFlow |
| Red voice bars | Recording while you hold it |
| Orange with dark voice bars | Hands-free is on, until you tap |
| Three blue dots | It is being written down |
| Green tick | Text inserted |
| Red exclamation mark | Something went wrong. If the mark **stays**, your recording is kept: tap the dot to send it again |
| Turning blue arc, grey moon | Only with a PC: it is still loading, or LocalFlow is paused on it |

### The orange light, and how long LocalFlow listens

To start at once when you tap the dot, LocalFlow keeps the microphone open for a while after a dictation. **iOS shows its
orange light during that time.** What the microphone picks up outside a dictation is thrown away at once: it is not
stored, not written down and not sent. You choose how long: 5 minutes, **15 minutes** (the setting you start with), 1 hour, or
until you switch it off. After that the light goes out and the next tap on the dot opens the app again.

You can also switch it on and off yourself, with **Keep the microphone ready** in the app, with the *Off* button on the Lock
Screen, or with LocalFlow's switch in Control Center. **Start LocalFlow** can be put on the Action button (Settings →
Action Button → Shortcut); then the dot works without opening the app first.

It uses some battery. A phone call, Siri or another app that takes the microphone ends the listening; tap the dot to start again.

## Who writes it down

The same card as on Android, with the same three choices:

| Choice | What happens |
|---|---|
| **This phone** | The iPhone does everything. Works anywhere, also in flight mode |
| **My PC** | The recording goes to LocalFlow on your PC over your own Tailscale network. Nothing to download |
| **My PC, or this phone when the PC is away** | The PC while it answers. When it is off, busy or out of reach, the iPhone takes over by itself |

| Model (English) | Download | |
|---|---|---|
| **More accurate**: Cohere Transcribe 2.0 Nano | 1.0 GB | For an iPhone 15 Pro, any 16 and newer (8 GB of memory) |
| **Faster, for older phones**: Parakeet TDT 0.6B v2 | 0.7 GB | For the rest |

The words then go through the same rules as on the PC and on Android: spoken punctuation, fillers, corrections such as
"Tuesday, no, Wednesday", numbers, lists.

**To use your PC:** right-click the LocalFlow tray icon → **Phone setup** → **Copy setup line**, get that line onto the iPhone
(a note or a message to yourself), copy it there and tap **Paste setup line** in the app. Both need
[Tailscale](https://tailscale.com/download), and the address must be the name that ends in `.ts.net`: iOS refuses a plain
number such as `100.x.y.z`.
[ANDROID.md](ANDROID.md#connect-it-to-your-pc) explains the rest; it works the same way.

## What is different from Android, and why

| Android | iPhone | Reason |
|---|---|---|
| A floating dot over every app | The dot is in the LocalFlow keyboard | iOS does not let an app draw over others or type into them |
| The dot records at any time | The app has to be opened when it is not listening | Apple gives keyboards no microphone, and an app may only start recording while it is on the screen |
| No light while idle | The orange light stays on for as long as you chose | The app has to keep the microphone open to be able to start at once |
| Move the dot around | It has a fixed place in the keyboard | It cannot leave the keyboard |
| Tick when the text was read back from the field | The same, as far as iOS lets a keyboard see the text around the cursor | |
| *Recent insertions* names the app and the way the text got in | *Recent dictations* shows the text and whether it arrived, and forgets it when the app closes | iOS does not tell a keyboard which app it types into. The PC does not learn it either |
| Works in every field | Not in password fields and in apps that forbid other keyboards | iOS shows Apple's own keyboard there |
| Accessibility service, overlay and battery permissions | Keyboard and Full Access instead | They do not exist on iOS |
| Installed once | Renewed every 7 days | Apple's rule for free Apple IDs |

## Other ways to install

All of them use the same file, and Apple's limits are the same for all: 7 days, three such apps, ten App IDs a week
([Apple](https://developer.apple.com/support/compare-memberships/)).

| | Renews by itself | Keyboard and app can talk | For whom |
|---|---|---|---|
| **[AltStore Classic](https://altstore.io)** | Yes: with the PC in the same Wi-Fi, or without a PC over LocalDevVPN | Yes: it registers the App Group they need | **Our choice for a Windows PC.** Needs iOS 17.4 |
| **[SideStore](https://docs.sidestore.io)** | Yes, without a PC; needs a VPN app switched on | Yes, the same way | People who have no PC at hand after the first day. The setup has more steps, and its version 0.7.0 had trouble signing in at the end of December 2026 |
| **[Sideloadly](https://sideloadly.io)** | Yes: a helper on the PC, over Wi-Fi or cable | **Not certain.** With a free Apple ID it has been reported to leave out the App Group | Simplest to start with. Never tick *Remove Extensions*, and use iTunes and iCloud from Apple's website, not from the Microsoft Store |
| **Xcode** | No | Yes | People with a Mac: `cd ios`, see [Building it yourself](#building-it-yourself) |

Switching from one to another: with the same Apple ID try it over the old one first, and do not delete LocalFlow before.

### Is it safe to type my Apple ID there?

AltStore needs it to have Apple sign the app for you. It is
[sent only to Apple](https://faq.altstore.io/altstore-classic/how-to-install-altstore-windows), says AltStore, and its
[source code](https://github.com/altstoreio/AltStore) is public. If you would rather not use your own, make a second, free Apple
ID just for this: it does not have to be the one the iPhone is signed in with. LocalFlow itself never asks for an Apple ID.

## Troubleshooting

| Symptom | Fix |
|---|---|
| LocalFlow or the keyboard does not open, or says it is no longer available | The 7 days are over: [renew it](#renewing-every-7-days) |
| LocalFlow is not in the list behind the globe key | Settings → Apps → LocalFlow → Keyboards. Not there either? The extensions were removed at the installation: install it again and choose **Keep App Extensions** |
| The keyboard asks for Full Access | Switch on **Allow Full Access** in the same place |
| LocalFlow says that the app and the keyboard cannot reach each other | The tool you installed it with left out the App Group. Install it with AltStore |
| Every tap on the dot opens the app | LocalFlow has stopped listening. Choose a longer time in the app, and do not swipe LocalFlow away in the app switcher: that ends it |
| "Unable to verify app" | The iPhone needs the internet once, right after the installation |
| Nothing is typed in a password field | iOS uses its own keyboard there |

## What to report

Open an issue at <https://github.com/DatafyingTech/LocalFlow/issues> with:

- iPhone model and iOS version (Settings → General → About).
- What you installed it with (AltStore, SideStore, Sideloadly, Xcode) and its version.
- What you did (tap, hold, ✓, ✕), what the dot showed, and the exact message.
- The app you were dictating into, and whether **Recent dictations** in LocalFlow has a tick for it.
- Which choice is set under *Who writes it down*, which speech model, and whether LocalFlow was already listening.
- With a PC: what **Diagnose** prints.

Please do not post the setup line: it contains the password of your PC's LocalFlow.

## Licences

LocalFlow is MIT. The app also contains or downloads: sherpa-onnx (Apache-2.0) with ONNX Runtime (MIT), the
Silero voice detector (MIT), Python (PSF) in the build by BeeWare (MIT), NumPy (BSD), Cohere Transcribe 2.0
Nano (Apache-2.0) and NVIDIA Parakeet TDT 0.6B v2 (CC BY 4.0).

## Building it yourself

GitHub's Macs build and test every push (`.github/workflows/ios.yml`). On a Mac with Xcode 26 or newer:

```
brew install xcodegen
cd ios
xcodegen
open LocalFlow.xcodeproj      # choose your team for all three targets, then Run
```

Without a paid account Xcode wants names of your own: change `tech.datafying` and `LOCALFLOW_GROUP` in `project.yml`.
`scripts/pack.sh` turns a build for a real iPhone into the IPA and checks it.
