<p align="center">
  <img src="brand/readme/readme-banner-1280x420.png" alt="FreeFlow — Speak freely. Local-first dictation for Windows." width="860">
</p>

<h1 align="center">FreeFlow</h1>

<p align="center"><strong>Speak freely.</strong> Free, open-source, local-first dictation for Windows.</p>

<p align="center">
  <a href="https://github.com/xAaronEXE/FreeFlow/releases/latest"><img src="https://img.shields.io/github/v/release/xAaronEXE/FreeFlow?style=flat-square&label=release&color=4F7BFF" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-5FE3C0?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-1F49D6?style=flat-square" alt="Windows 10 and 11">
</p>

Hold a hotkey, speak, release: clean text lands in the text box you clicked. No account, no subscription, no cloud by default.

FreeFlow has an **Electron desktop app** with a clean Hub window, a slim floating bar on the right edge of the screen, and fully custom keybinds. At rest the bar is a tiny outlined capsule. When you move the mouse over it, it opens into a black label (`Dictate Ctrl+Alt`), a tall microphone button, and a small round button that opens the Hub. The speech engine is local Python (faster-whisper) and ships inside the installer, so users do not need Python or Node.js.

FreeFlow is an independent project. It is not affiliated with Wispr Flow. It implements the same core idea with free and open components.

## Download

### Cross-platform builds (preview)

The automated release workflow builds each target on its native operating system and only publishes a tag after all five jobs pass.

| Platform | Release assets | Integration |
| --- | --- | --- |
| Windows 10/11 x64 | `FreeFlow-Setup-<version>.exe` | Existing global shortcuts, clipboard paste and installer updater |
| Linux x64 / ARM64 | `FreeFlow-Linux-<version>-<arch>.deb` / `.AppImage` | X11 global shortcuts and typing; use microphone button and copy from History on Wayland |
| macOS Intel / Apple silicon | `FreeFlow-macOS-<version>-<arch>.dmg` / `.zip` | Preview; allow microphone, Accessibility and Input Monitoring where prompted |
| ChromeOS x64 / ARM64 | Matching Linux `.deb` | Enable the Linux development environment and its microphone permission; record and copy/paste manually across the ChromeOS boundary |

For Linux, install PortAudio (`sudo apt install libportaudio2` on Debian/Ubuntu), then `sudo apt install ./FreeFlow-Linux-<version>-<arch>.deb` or use the matching AppImage. ChromeOS uses the Debian package inside its Linux environment. Run `uname -m` in Terminal: `x86_64` is x64 and `aarch64` is ARM64. AppImage may need FUSE. No root access is needed to run the application.

On macOS, drag the app from the DMG into Applications. These preview builds are not Developer ID notarized. Enable microphone and input permissions in System Settings if prompted. Linux and macOS update checks open the release page rather than running a Windows installer.

Existing Windows users retain their current settings and history. New OS integrations require real-machine testing; GitHub Actions verifies packaging and frozen backend startup, not microphone or cross-application input permissions.

To run from source on Linux/macOS, install Python 3.12 and Node.js 22, install PortAudio on Linux, then run `./install.sh` and `./run.sh`. For packaging, install PyInstaller in `.venv` and run `npm run dist` in `desktop` on the target OS. Tag the matching package version as `v<version>` to publish all release assets plus SHA256SUMS.txt.

- **Windows installer (v0.6.3)**: build it with `release.cmd` or `build-desktop.cmd` (output: `desktop\release\FreeFlow-Setup-0.6.3.exe`), or download `FreeFlow-Setup-0.6.3.exe` from the [GitHub Releases page](https://github.com/xAaronEXE/FreeFlow/releases/latest).
- **Source code**: [github.com/xAaronEXE/FreeFlow](https://github.com/xAaronEXE/FreeFlow).

The installer is not code-signed, so Windows SmartScreen may ask for confirmation. The speech model downloads once on first start (about 145 MB for `base.en`). After that, dictation works offline.

## Screenshots

<p align="center">
  <img src="docs/screenshots/bar-idle.png" width="400" alt="FreeFlow bar at rest: thin outlined capsule on the right edge">
  <img src="docs/screenshots/bar-hover.png" width="400" alt="FreeFlow bar on mouse hover: Dictate Ctrl+Alt label, mic button, and round Hub button with a teal dot">
</p>
<p align="center">
  <img src="docs/screenshots/bar-recording.png" width="400" alt="FreeFlow bar while listening: red mic button and Listening hands-free label">
  <img src="docs/screenshots/hub-home.png" width="400" alt="FreeFlow Hub: Dictate view with words today, dictations, insert time and average pace">
</p>
<p align="center">
  <img src="docs/screenshots/hub-insights.png" width="640" alt="FreeFlow Hub: Insights view with average pace, time saved against your tested typing speed, the Typing vs. FreeFlow card and weekly recap">
</p>
<p align="center">
  <img src="docs/screenshots/hub-onboarding.png" width="400" alt="FreeFlow welcome guide: profile questions, microphone check, push-to-talk keys, practice and the fair speed test step">
  <img src="docs/screenshots/speed-test-result.png" width="400" alt="FreeFlow fair speed test result: 51 wpm typing, 154 wpm with FreeFlow, 3× faster, 43.4 s saved">
</p>
<p align="center">
  <img src="docs/screenshots/hub-insights-vocab.png" width="640" alt="FreeFlow Hub Insights: Grow your vocabulary card with three words to try, better word swaps and filler tips">
</p>
<p align="center">
  <img src="docs/screenshots/update-popup.png" width="400" alt="FreeFlow quick update pop-up: Update v9.9.9 available with an Update now button and Dismiss">
  <img src="docs/screenshots/hub-settings-update.png" width="400" alt="FreeFlow Hub top bar with a yellow Update v9.9.9 button and its status light">
</p>

## What you get

- **Slim right-edge bar**: a floating bar on the right side of the primary screen. At rest it is a tiny outlined capsule (about 9 × 52 px) that stays out of the way and lets mouse clicks pass through. When the mouse moves over it, it opens into a black label (`Dictate` plus your current push-to-talk keys), a tall rounded microphone button, and a small round button with a teal status dot. Click the microphone button to start or stop hands-free dictation; click the round button to open the Hub. The bar changes color and icon for listening (red), transcribing or inserting (amber), inserted (green check), and error (alert).
- **Caption card**: a small non-interactive card that appears right next to the bar's label pill, almost touching it (6 px of visible space), while you speak. The bar tells Electron where its visible label starts, so the card stays close when the label text changes. It shows the live transcript, the final text, or the error. Settings let you pick the screen, the bar position (right edge middle, top right, bottom right) and the caption text size (small, medium, large). While hands-free recording is paused, the bar and caption show a paused state.
- **Custom keybinds**: record any key or chord in **Shortcuts**, including modifier-only chords such as `Ctrl+Alt`. Set push-to-talk, hands-free, pause, cancel, the short-tap threshold, and the cancel window. Keybind capture, validation, and saving work from the UI.
- **Push-to-talk**: hold the keys, speak, release. Text appears at the cursor.
- **Hands-free**: press the hands-free keys to start, press again to stop. Double-tap push-to-talk also locks hands-free. **Pause shortcut** (`Ctrl+Shift+P` by default) pauses and resumes the microphone during hands-free recording. **Stop after silence** can end hands-free recording and insert after 1.5, 2, 3 or 5 seconds of silence. **Continuous mode** starts listening again right after each insert; press the cancel key to stop.
- **Cancel**: the cancel key discards the recording. It also stops a transcription or pending insertion before text is pasted. Clicking the bar while it is transcribing does the same.
- **Offline speech recognition**: faster-whisper with CTranslate2. `base.en` is the default. The model runs on your computer. Nothing is uploaded. Selection lists English-only and multilingual models.
- **Free cleanup**: removes fillers (`um`, `uh`, repeated words), resolves spoken self-corrections (`X, actually Y` -> `Y`), fixes punctuation spacing and capitalization, and expands snippets and dictionary corrections. No AI model needed. If nothing but fillers was said, FreeFlow reports "No speech detected" instead of pasting `um`.
- **Spoken edit commands**: say `period` or `full stop`, `comma`, `question mark`, `exclamation mark` or `exclamation point`, `colon`, `semicolon`, `new line`, `new paragraph`, and `scratch that` or `delete that` (removes the last sentence). Turn this off in Settings -> Cleanup.
- **Use last dictation again**: the result card on Dictate and each History row have an **Insert again** button. FreeFlow hides the Hub and inserts that text into the app you used before.
- **Guided first run and local profile**: on a new install the Dictate view shows a five-step guide. Step 1, **Make it yours**, asks for your name, what you write most (messages, documents, code, or a mix) and how fast you type. The answers build a local profile that stays in your config on this PC. Steps 2–4 test the microphone, your push-to-talk keys and a practice dictation. Step 5, **Don’t believe us? Test your speed**, opens the fair speed test. You can skip the guide or open it again from Settings. With a profile name set, the Dictate view greets you by first name.
- **Fair speed test**: type a passage, then say the same passage with FreeFlow. Round 1 is copy-typing: the passage stays visible, the clock runs from your first key to your last key, and paste is blocked. Round 2 uses the real FreeFlow dictation flow inside the Hub: the clock is your speaking time (hotkey press to release), then insert time is added for time saved. Both rounds use the same words and the same scoring: a word counts when it matches the passage, ignoring capitals and punctuation; net speed is correct words per minute; at least 60% of the passage words must be right; typing under 5 seconds or over 250 wpm, voice under 1 second or over 350 wpm, or either round below 10 wpm, does not count. Passages are plain English with no digits or spoken edit commands, and a retake uses the next passage. The result screen shows both speeds, accuracy, the speedup and time saved on the passage. The spoken round uses the normal dictation flow, so keep the cursor in the test box; the round never goes into History or Insights. Start or repeat the test from onboarding, **Insights -> Typing vs. FreeFlow**, or **Settings -> Typing speed baseline**.
- **Typing baseline for Time saved**: after a speed test, Insights uses your measured typing wpm instead of the default average of 40 wpm for **Time saved**. The Typing vs. FreeFlow card in Insights and the Settings row show which baseline is active. You can switch back to the default 40 wpm and restore your tested speed at any time.
- **Language choice and auto-detect**: pick a language in Settings or leave **Auto detect** (default). The result and History store the detected language code. English-only models work best for English; pick a multilingual model for other languages.
- **Optional AI cleanup**: connect any OpenAI-compatible chat completions API with your own key. It is off by default. It falls back to the rule text on timeout or error. A guard rejects answers that add or repeat words beyond the raw transcript; a dictionary term may only replace one similar-sounding raw word.
- **Dictionary and snippets**: editors in the Hub. Teach names, jargon, and exact casing. Save long replies behind spoken trigger phrases. **Suggested from your history** lists names, acronyms and mixed-case terms you use often so you can add them with one click. Snippets can include variables `{date}`, `{time}`, `{day}`, `{datetime}` and `{clipboard}`, and the snippet list has a search box.
- **Per-app rules**: in Settings -> Per-app rules, give one app its own dictionary words, snippets and insert method (`clipboard` or `type`, or keep the main method). Rules match the app name shown in History (for example `slack`, `code`, `notepad`).
- **Export, backup and restore**: Settings -> Export & backup saves History as CSV, Insights as Markdown, or a full JSON backup (settings, dictionary, snippets, history). Restore shows the dictation count before you confirm and preserves chronological order. A missing history list stops the restore. An explicitly empty list clears history. CSV exports prefix formula-like cells with an apostrophe to keep them as text.
- **Update channel and check**: FreeFlow reads public releases from the GitHub repository (`xAaronEXE/FreeFlow`). It checks about 5 seconds after start and again every 6 hours, and from Settings -> Updates and the tray menu. Pick **Stable channel** (newest full release) or **Beta channel** (newest public release, including pre-releases). Checks only look for a newer release; they never install anything by themselves.
  - **Update installs from the app**: when a newer release with a Windows installer is found, press **Update** in the pop-up, the Hub top bar, the bar or the tray menu. FreeFlow downloads `FreeFlow-Setup-<version>.exe` from this repository's GitHub release, checks its size and SHA-256 against the release asset, then launches Windows setup directly. FreeFlow closes only after the installer starts. Setup restarts the app, which checks its version and removes the installer after a successful upgrade. If the old version is still running on the next launch, FreeFlow offers a link to download the installer. Hub, bar, pop-up and tray show download progress and the restart step. If the download fails, the app stays open and shows the error with **Retry update**. Portable builds, development runs (`npm start`) and releases without a matching installer, valid size and SHA-256 digest open the release page in your browser instead.
  - **Quick update pop-up**: when a newer version is found, a small card appears at the top right of the screen. It does not take keyboard focus or stop your work. **Update now** starts the download and install; **Dismiss** or 12 seconds hides it. The card stays open while an update downloads or installs. It shows at most once per version in each app session.
  - **Update button in every Hub view**: the top bar has a button with an update icon and a status light. The light is **green** when FreeFlow is up to date, **yellow** when an update is available (click to install it), orange with a progress percentage while downloading, blue while restarting, and gray while checking or after a failed check. Click it to check again when no update is available.
  - **Bar and tray**: the bar has a small round update button next to the Hub button with the same lights. Click it to install an available update or to open the Hub. The tray menu also shows **Check for updates**, **Update available (vX)**, **Downloading update (NN%)…** or **Restarting to update…**.
- **Release gate**: run `release.cmd` (or `.venv\Scripts\python.exe scripts\release_gate.py`) to check versions, compile and run all Python tests, check JavaScript syntax, run the desktop backend check, build the core and installer, run the packaged smoke test, copy the installer to `desktop\release`, print its SHA-256, and scan the build folders with Windows Defender when available.
- **Paste into the text box you click**: while you speak, you can click any text box, in the same window or in another normal app. When dictation ends, FreeFlow reads the focused window again and pastes the text into the text box that has focus. Known password managers stay blocked. If focus changes during the final paste step, the text stays on the clipboard instead.
- **Password manager guard**: FreeFlow refuses to insert text into known password managers. It matches exact executable names (1Password, Bitwarden, KeePassXC, Keeper, NordPass, and others), not window titles.
- **Local history and stats**: recent dictations, word counts, average insert time and words per minute, stored only on this PC. Audio is never saved.
- **Words per minute**: FreeFlow times each dictation from hotkey press to release. When text lands, the bar shows `Inserted 145 wpm`, the caption shows `Inserted · 145 wpm · 412 ms`, the result card shows method, pace and insert time, each History row gets a WPM chip, and the Dictate view adds an **Avg. pace** card. A clip needs at least 3 words and 1 second of speech to get a pace value; shorter clips show insert time only. Entries saved before v0.4.0 have no timing, so pace starts with your next dictation.
- **Insights and talk profile**: a local **Insights** view with average, median, fastest and latest pace, a 60–210 wpm scale, a chart of the last 16 timed dictations, total words, time saved (against typing at 40 wpm by default, or your tested typing speed from the fair speed test), day streak, a **Typing vs. FreeFlow** speed-test card, a **weekly recap** with an 8-week word trend chart, a 14-day word chart, peak day, most active time of day and top apps. A **talk profile** is built with simple word counts from your saved transcripts: a short summary, traits such as `Quick pace`, `Short and direct`, `Question asker`, `Polite`, `Thinking out loud`, `Team player` or `Varied vocabulary`, plus average sentence length, question rate, filler rate from the raw transcript, vocabulary variety, polite words, hedges, top words, repeated phrases and filler words. A **Grow your vocabulary** card uses Insights to suggest three new words each day (with a short meaning, an example and **Add to dictionary**), better words for common words you repeat, and short tips for your filler words. It is rule-based, stays on this PC, and does not use an AI model. Existing history counts for totals, activity and most of the profile; only pace needs timed entries.
- **Remote WebSocket mode**: stream audio to any service that follows the small documented wire protocol. A local fake server is included for testing.
- **System tray**: FreeFlow runs in the Windows notification area (system tray). The tray tooltip and menu show the state. Click or double-click the tray icon to open the Hub; the tray menu starts or stops dictation, copies the last transcript, and has a **Start with Windows (system tray)** switch that stays in sync with the Settings checkbox. Closing or minimizing the Hub hides it to the tray and shows a tray notice the first time. Use **Quit FreeFlow** in the tray menu to exit fully. On Windows 11, new tray icons may sit under the `^` arrow; drag the FreeFlow icon onto the taskbar to keep it visible.

## Install and run

### Windows installer

Build `FreeFlow-Setup-0.6.3.exe` with `release.cmd` or `build-desktop.cmd` (output: `desktop\release\FreeFlow-Setup-0.6.3.exe`), or download it from [GitHub Releases](https://github.com/xAaronEXE/FreeFlow/releases/latest). It installs the Electron app and the bundled Python speech engine. No Python or Node.js is needed on the target PC.

- The installer is not code-signed, so Windows SmartScreen may ask for confirmation.
- On first start the speech model downloads once (about 145 MB for `base.en`) into your user cache. After that, dictation works offline.

### Run from the repository

1. Double-click `run.cmd`. It starts the packaged Electron app if it was built, else the Electron dev copy. If neither is present, it runs `install.cmd` first.
2. On first start, wait for the model chip to show **Ready**. Then click into any text field and hold `Ctrl+Alt`.

To set up from source, double-click `install.cmd`. It creates `.venv` with the Python core, installs Electron in `desktop\`, and downloads the Electron runtime.

```bat
install.cmd
run.cmd
```

Start the Electron UI directly for development:

```bat
cd desktop
npm start
```

### Build the installer from source

```bat
build-desktop.cmd
```

That script installs PyInstaller, packs the brand icons and Sora font (`scripts\make_icons.py`, from `brand/icons/`), runs `npm run dist`, builds the Python core with PyInstaller into `dist-core\freeflow-core\`, and builds the NSIS installer with electron-builder into `desktop\release\`. You can also run the steps by hand:

```bat
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe scripts\make_icons.py
cd desktop
npm install
npm run dist
```

`npm run pack` creates an unpacked app in `desktop\release\win-unpacked\` without an installer. `npm run dist:portable` creates a single portable `.exe`.

### Python tools (optional)

The Python package is the speech engine for the Electron app. The CLI tools remain available:

```bat
.venv\Scripts\python.exe -m freeflow diagnose
.venv\Scripts\python.exe -m freeflow transcribe sample.wav
.venv\Scripts\python.exe -m freeflow fake-server --port 8765
```

## Using FreeFlow

| Action | Default | Notes |
| --- | --- | --- |
| Push-to-talk | hold `Ctrl+Alt` | Release either key to insert. A tap shorter than 0.5 s is ignored. |
| Hands-free start/stop | `Ctrl+Alt+Space` | Or click the bar, or use the Hub button, or double-tap push-to-talk. |
| Pause hands-free | `Ctrl+Shift+P` | During hands-free recording, pauses and resumes the microphone. |
| Cancel | `Esc` | Discards the recording. During "Transcribing" or a pending insert it cancels the session. |
| Open Hub | Tray icon click, or double-click | History, Insights, dictionary, snippets, shortcuts, settings. |
| Start hands-free from tray | Tray menu | The Hub hides first. Click the text box you want and speak. |
| Copy last transcript | Tray menu | Copies the last inserted text, or the newest history entry. |

**Shortcuts pause while the Hub window has focus.** This keeps typing in the Hub from starting a recording. They resume when the Hub loses focus or hides. The Hub's **Start hands-free** button and **Stop & insert** button hide the Hub first. Then click the text box you want; when dictation ends, FreeFlow pastes the text there.

**Click any text box before you finish speaking.** FreeFlow reads the focused window again just before it inserts, so text goes to the text box that has focus when dictation ends. This also works when you start from the Hub or the tray and then click a text box in another app.

### The floating bar and caption

- **Bar**: fixed to the right side of the primary screen, vertically near the middle. It is always on top and does not take keyboard focus. The bar window is mostly transparent and click-through while idle, so it does not block apps behind it.
  - **Idle**: a small outlined capsule (about 9 × 52 px) near the right edge, with a thin light outline and a dark translucent fill. Settings can move the bar to the top right or bottom right of the chosen screen.
  - **Mouse over**: the capsule opens into a cluster: a black pill label (`Dictate` plus your current push-to-talk keys in bold), a tall rounded dark button with a white microphone icon, and below it a small round dark button with a white ring icon and a teal badge dot at its top-right. Move the mouse away and the bar closes back to the capsule. The window takes mouse clicks only while the pointer is on the visible controls.
    - Click the **microphone button** to toggle hands-free dictation: start, stop and insert, or cancel while transcribing.
    - Click the **round button** to open the Hub.
  - **Listening**: the bar stays open. The label shows `Listening` with `hands-free` or your push-to-talk keys. The microphone button has a pulsing red outline and the badge dot turns red. Clicking the microphone button stops and inserts; the round button still opens the Hub.
  - **Transcribing / inserting**: amber outline, spinner in the microphone button, amber badge dot. The label shows `Transcribing…` or `Inserting…`.
  - **Inserted**: green check mark for about 1.4 s, with `Inserted` and your pace in wpm (or the insert time in ms when the clip had fewer than 3 words or under 1 second of speech).
  - **Error or offline**: red outline and alert icon. A clip with only filler words shows `No speech detected`; other failures show `Not inserted`. While the engine starts the label shows `Starting…`; a fatal engine failure shows `Engine offline`; a model load failure shows `Model error`.
- **Caption card**: sits right next to the bar's label pill, almost touching it, and centered on the microphone button. The bar renderer reports where its visible label starts, so the card moves closer as the label text changes. It shows `Listening` with live partial text and "Esc cancels", `Transcribing`, `Inserting`, then `Inserted · 145 wpm · 412 ms` with the final text, or the error message. It ignores mouse input, so the bar controls keep working, and it hides itself after a short delay.
- Turn the bar off in **Settings -> Data, overlay & about -> Show floating bar**. The setting applies immediately.

### Hub views

- **Dictate**: on a new install, a **Welcome to FreeFlow** guide card with five steps: 1 **Make it yours** (name, main use and typing self-rating for your local profile), 2 test microphone, 3 press push-to-talk keys, 4 start practice, and 5 **Don’t believe us? Test your speed** (shows the last test summary and opens the fair speed test), plus Skip and Finish setup. Below it: live status card with state, keycaps for the current shortcuts, and context buttons (Start hands-free, Stop & insert, Cancel). Below that: today's word count, dictation count, average insert time, average pace (words per minute, with a count of timed dictations), the last result with **Insert again** and Copy buttons (method, pace, insert time), and recent dictations with pace.
- **History**: searchable local history with time, app, not-inserted badge, WPM chip, latency, text, and per-item **Insert again** and copy. **Clear history** asks for confirmation.
- **Insights**: summary cards (avg. pace, words dictated, time saved with its typing baseline, day streak), **Typing vs. FreeFlow** (your tested typing speed, FreeFlow voice speed, accuracy, active baseline, Test again, and Use default 40 wpm or Use my tested wpm), **Weekly recap** (this week, comparison with last week, streak, and 8-week word trend bars), **Your pace** (average, 60–210 wpm scale, median, fastest, latest, average words per dictation, and bars for the last 16 timed dictations), **Your talk profile** (summary, trait cards, six metrics, top words, repeated phrases, filler words), **Activity** (14-day word chart, peak day, most active time of day, peak time) and **Where you dictate** (top apps by words). With no history yet the view shows a getting-started message and still shows the Typing vs. FreeFlow card. A locally saved history without timing shows "No timed dictations yet" in the pace card and still fills the other cards.
- **Dictionary**: **Suggested from your history** chips above the table; click one to add it as a row, then save. Table of **Heard as** -> **Write as** rows with add/remove. Leave **Write as** empty to keep the word as written. Terms are sent to the speech model as hints and also replace wrong spellings during cleanup.
- **Snippets**: search box that filters rows by trigger or text, then **When you say** -> **Write this** rows. The spoken trigger must match the full phrase. Line breaks are kept. Variables `{date}`, `{time}`, `{day}`, `{datetime}` and `{clipboard}` are filled when the snippet runs.
- **Shortcuts**: four shortcut cards (push-to-talk, hands-free, pause hands-free, cancel) with keycaps and Change buttons, timing sliders, a Reset to defaults button, and usage tips. Click **Change**, hold the keys, release: the chord appears in the card. Press **Save shortcuts** to apply. A conflict (same keys for push-to-talk and hands-free, or pause using the same keys) is flagged before saving; the cancel key must be a single key.
  - Capture accepts modifier-only chords (`Ctrl+Alt`), regular chords (`Ctrl+Shift+Space`), single keys (`F8`), and `Esc` for the cancel key. `Esc` closes the capture dialog for the two dictation shortcuts.
  - Saving restarts the global keyboard hook at once. No app restart is needed.
- **Settings**:
  - Speech recognition: Local & offline or Remote WebSocket; model, language (including Auto detect), device, precision, beam size, silence filter, live preview, dictionary hints; WebSocket URL, token, and timeouts.
  - Microphone & insertion: input device picker with Refresh, insert method (Auto, Clipboard paste, Type as Unicode keys), restore clipboard.
  - Hands-free: stop after silence (Off, 1.5, 2, 3 or 5 seconds), continuous mode, and a link to the pause shortcut.
  - Cleanup: master switch, fillers, spoken corrections, spoken edit commands, capitalization, optional AI cleanup with base URL, model, API key, timeout.
  - Per-app rules: one or more app rules with an insert method, dictionary lines (`said => write`) and snippet lines (`trigger => text`).
  - Bar & caption: screen picker, bar position (right edge, top right, bottom right), caption text size (small, medium, large).
  - Data, overlay & about: export History CSV or Insights Markdown, back up data, restore backup, your profile summary, a typing speed baseline row with **Test my speed** or **Test again**, update channel (Stable or Beta), check for updates, show the setup guide again (with profile questions and the speed test), history limit, save history, show floating bar, **Start FreeFlow when I sign in** (runs hidden in the system tray, installed app only), open data folder, version and engine info. Closing or minimizing the Hub keeps FreeFlow in the tray.

All settings, dictionary rows, snippets, and shortcuts save to the same local `config.json` used by the Python core. Model or engine changes reload in the background; the model chip shows progress.

### Cleanup examples

| Raw transcript | Cleaned text |
| --- | --- |
| `Um, hello everyone, this is a test.` | `Hello everyone, this is a test.` |
| `Let's meet at 6pm, actually let's do 7pm.` | `Let's do 7pm.` |
| `the the cat sat` | `The cat sat` |
| `I had had enough` | `I had had enough` (kept: real English) |
| `um, uh` | nothing inserted: "No speech detected" |

Rule cleanup is deliberately careful. It does not invent words. Its self-correction rule only fires on `..., actually ...`, `..., no, I mean ...`, `..., I mean, ...`, and `..., sorry, ...`. Use the optional LLM step if you need broader rewriting.

## Remote WebSocket ASR (optional)

In **Settings -> Speech recognition**, choose **Remote WebSocket** and enter the URL, token, and timeouts. The client streams one-second WAV packets as you speak, then commits and waits for the final text. The exact schema, error codes, timeout rules, and test cases are in [`docs/websocket-contract.md`](docs/websocket-contract.md).

Test it locally with the included fake server, which returns canned text without any speech recognition:

```bat
.venv\Scripts\python.exe -m freeflow fake-server --port 8765
```

Then set the URL to `ws://127.0.0.1:8765/v1/dictation`, the token to `test-token`, and Save.

Error behavior:
- Connection errors, rejected tokens, bad protocol messages, and timeouts appear in the caption card and the Hub, and are written to the log.
- No text is inserted on error.
- Pasting into the focused text box and the password manager guard also apply to remote ASR.

## Privacy

- **Local by default.** Audio goes from the microphone to memory to the local faster-whisper model. It is never written to disk and never uploaded.
- **No screen reading.** FreeFlow reads only the foreground window title and process name, to classify the app and to block password managers. It reads the foreground window again right before inserting, so text goes to the text box that has focus then. It does not read text from other apps.
- **History** is in `%APPDATA%\FreeFlow\history.jsonl`. Turn it off or clear it in the Hub. Each new entry also stores speaking time (ms), word count and pace (wpm).
- **Insights** are computed on this PC from that same history when the Hub asks for them. No extra files, no network calls and no AI model are used for pace or the talk profile.
- **Profile and speed test** are stored only in `config.json` on this PC: your name, main use, typing self-rating, the last test record and the typing baseline. The spoken round uses the normal local dictation pipeline and is not saved to History; audio is not saved.
- **Backups and exports** are written only to the file you choose in the save dialog. A backup contains settings (including API keys and tokens in plain text), dictionary, snippets and history. Restore replaces them after a confirmation.
- **Update check and install**: the update check sends a request to `api.github.com` for the public FreeFlow release list. It sends no audio, text, or personal data. Only when you press Update does the app download the installer from this repository's GitHub release, check its size and SHA-256, and run it silently. The request carries no personal data.
- **Optional LLM cleanup** sends the text transcript and dictionary terms to the API endpoint you configure. Audio is not sent.
- **Optional remote ASR** sends live audio packets to the WebSocket URL you configure.
- **Config** is at `%APPDATA%\FreeFlow\config.json`, including any API key or WebSocket token in plain text. Protect it like any other local credential file.
- **Electron renderer** runs with context isolation, sandbox, no Node.js integration, and a Content Security Policy. Only the preload bridge talks to the main process. Navigation and new windows are blocked; external links open in the system browser.
- Logs in `%APPDATA%\FreeFlow\logs\` (`freeflow.log` for the core, `desktop.log` for Electron) contain session metadata and character counts, not transcript text.

## How it works

```
Electron main (desktop/src/main.js)
  ├─ Hub window     renderer/hub.html + hub.js (vanilla JS, 7 views)
  ├─ Bar window     renderer/bar.html + bar.js (280 × 116 transparent, click-through when idle, focusable: false)
  ├─ Caption window renderer/caption.html + caption.js (click-through)
  ├─ Update notice  renderer/update.html + update.js (small, no focus, auto-hides)
  ├─ Tray + global IPC bridge (preload.js, context isolation + sandbox)
  └─ BackendClient (backend.js) ── stdin/stdout JSON lines ──► Python core
                                                               freeflow.bridge
                                                                  │
Ctrl+Alt hold ──► HotkeyStateMachine ──► DictationEngine (pipeline.py)
                                             │
               ┌─────────────────────────────┼──────────────────────────────┐
               ▼                             ▼                              ▼
        AudioCapture              ContextCollector                   AsrProvider
   16 kHz mono float32       foreground app, window handle,     local faster-whisper
   20 ms frames -> 1 s       dictionary terms (no screen text)   or WebSocket client
   WAV packets (32044 B)                                           │
               │                                                   ▼
               └──────────────► final audio ──► Transcript ──► TextCleaner
                                                               rules + optional LLM + guard
                                                                   │
                                                                   ▼
                                                             TextInjector
                                                     focus + password-manager guards
                                                     clipboard paste, or Unicode typing
                                                                   │
                                                                   ▼
                                                           History (JSONL, local)
```

The Electron main process starts the core (`freeflow-core.exe` in the packaged app, or `.venv\Scripts\python.exe -m freeflow.bridge` in development) and exchanges one JSON object per line: requests with an `id` and `cmd` (`status`, `config.update`, `devices.list`, `history.list`, `insights.get`, `speedtest.info`, `speedtest.score`, `speedtest.save`, `speedtest.phase`, `engine.start`, `engine.commit`, `engine.cancel`, `engine.toggle`, `engine.pause.toggle`, `text.insert`, `audio.test`, `data.export`, `data.restore`, `hotkeys.pause`, `hotkeys.resume`), responses, and events (`ready`, `state`, `level`, `partial`, `result`, `error`, `model`, `config`, `hands_free`, `paused`, `history.restored`). The core keeps the global keyboard hook, audio capture, ASR, cleanup, and text insertion; Electron owns all windows and visuals. If the core stops, Electron restarts it up to four times in a minute.

| Module | Role |
| --- | --- |
| `freeflow/hotkey.py` | Pure push-to-talk / hands-free / pause state machine plus the `keyboard` hook adapter. |
| `freeflow/commands.py` | Spoken edit commands (punctuation, new line, new paragraph, scratch that). |
| `freeflow/bridge.py` | Headless JSON bridge for Electron: config, hotkeys, model preload, history, engine commands. |
| `freeflow/audio.py` | `sounddevice` capture, streaming resampler, WAV packet encoder, file loader. |
| `freeflow/asr/local.py` | Offline `faster-whisper` provider with partial previews. |
| `freeflow/asr/ws.py` | WebSocket client that implements the v1 wire contract. |
| `freeflow/cleanup.py` | Rule cleanup, snippets, dictionary, optional LLM cleanup, faithfulness guard. |
| `freeflow/context.py` | Foreground app name/type/handle and restricted-app detection. |
| `freeflow/inject.py` | Win32 clipboard, paste and Unicode typing through `SendInput`. |
| `freeflow/pipeline.py` | Threaded session controller and event stream; measures speaking time and words per minute. |
| `freeflow/insights.py` | Local pace, activity and talk profile from saved history (no network, no AI model), plus the typing baseline for Time saved. |
| `freeflow/speedtest.py` | Fair speed test: passages, word scoring, fairness limits and the saved test record. |
| `freeflow/fake_ws.py` | Contract-following fake WebSocket server for tests and manual checks. |
| `desktop/src/main.js` | Electron windows, tray, overlay state, IPC handlers, backend lifecycle, smoke mode. |
| `desktop/src/backend.js` | Line-delimited JSON client for the Python core, with timeouts and restarts. |
| `desktop/src/preload.js` | Narrow `contextBridge` API (`window.freeflow`). |
| `desktop/renderer/hub.*` | Hub window markup, styles, and logic (no framework). |
| `desktop/renderer/bar.*`, `caption.*`, `update.*` | Slim floating bar, caption card and quick update notice. |
| `freeflow/cli.py` | `transcribe`, `diagnose`, `fake-server`; `run` prints how to start the Electron app. |
| `packaging/freeflow-core.spec` | PyInstaller one-folder build of the Python core. |

### Local speech model

- Engine: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with CTranslate2.
- Default model: `base.en`, CPU, int8. It loads in about 0.6–0.8 s on this class of PC and transcribes a 10 s utterance in roughly 0.3–1.3 s on an AMD Ryzen 7 7800X3D (measured here; the first run includes extra warmup).
- First use downloads the model from Hugging Face into your user cache. After that it works offline.
- English-only models: `tiny.en`, `base.en`, `small.en`, `medium.en`. Multilingual models: `tiny`, `base`, `small`, `medium`, `large-v3-turbo`, `distil-large-v3`, `large-v3`. Use a multilingual model with a non-English language.
- An NVIDIA GeForce RTX 5070 Ti class GPU can use `device=cuda` with `compute_type=float16` if the CUDA runtime libraries are installed; otherwise `auto` falls back to CPU.
- Partials are snapshots of the growing audio buffer once per second; final accuracy comes from the release-time pass. This is not a streaming transducer.
- Near-silent clips return no text instead of hallucinated words.

### Text insertion details

1. FreeFlow reads the foreground window again just before inserting. The text goes to the text box that has focus then, even if you clicked a different app while speaking. If focus changes during the final paste step, FreeFlow does not paste; it copies the text to the clipboard and reports this.
2. Known password managers are blocked at that point too.
3. FreeFlow checks the clipboard first. If it holds an image, files or other non-text data, FreeFlow does not touch it. This also applies when an insert is blocked: it will not replace an image just to leave text there.
4. Clipboard method: save clipboard text, write the result, send `Ctrl+V`, then restore the saved text after 250 ms. In `auto` mode, a non-text clipboard switches to Unicode typing instead. In `clipboard` mode it refuses and says why.
5. `type` method: sends text as Unicode key events, which avoids clipboard use. Useful when the clipboard is busy or holds files.
6. `auto` tries clipboard paste, skips it for non-text clipboards, and falls back to Unicode typing when the paste fails.

## Limitations

- **Windows only** for the desktop app, hotkeys, capture, tray, and text insertion. Linux and macOS need platform layers.
- **Bar placement** can use the primary screen or a chosen screen at the right middle, top right or bottom right. Drag-to-move is not available.
- **No installer code signing.** SmartScreen may warn on first run. An installed copy installs updates in place when you press Update; a release without an installer asset, a portable build or a development run opens the release page instead. Update checks never install without your click.
- **Elevated apps**: Windows does not allow a normal-privilege app to send `Ctrl+V` or keystrokes into an app running as administrator. Run FreeFlow as administrator if you need that, or copy from History.
- **The keyboard hook does not see admin windows** unless FreeFlow is elevated.
- **Insertion follows keyboard focus.** Text goes to whatever text box has focus when dictation ends, in any normal app. A known password manager is always blocked. If focus changes during the final paste step, FreeFlow copies the text to the clipboard instead of pasting.
- **Clipboard restore saves text only.** FreeFlow checks for non-text clipboard formats (images, files) and will not overwrite them: `auto` types instead and `clipboard` mode reports a message. If the clipboard changes to new content during the short paste window, the saved text can overwrite it.
- **No context reading**: FreeFlow does not read text around your cursor, so it cannot choose spacing from the target field by itself.
- **Rule cleanup is conservative**: it handles fillers, simple self-corrections, capitalization, dictionary terms, and snippets. Complex rewrites need the optional LLM.
- **LLM cleanup** is single-shot, sends only text, and rejects answers that add or repeat words beyond the raw transcript. This is safe at the cost of rejecting creative rewrites.
- **No streaming local ASR**: the final pass starts after you release the hotkey. Latency depends on CPU and utterance length.
- **Unsaved edits**: the Hub does not ask before closing with unsaved dictionary, snippet, shortcut, or settings changes. Use the Save button in each view.
- **App size**: the installer and bundled Python core are large because they include CTranslate2, ONNX Runtime, and the faster-whisper stack. The speech model downloads separately.
- **Insights are rule-based counts.** The talk profile uses simple word lists tuned for English; other languages still get pace, activity and raw counts, but fewer profile traits. Short history can make traits noisy. WPM is measured from hotkey press to release, so it includes any pause before you start speaking. A clip under 3 words or under 1 second gets no WPM value in the bar, caption, History or Insights, and shows insert time only. "Time saved" uses your typing speed from the fair speed test, or the default 40 wpm if you have not taken it or have reset the baseline. The test uses one short passage per round, so it is a sample, and the typing round is copy-typing, which favors typing. A round below 10 wpm does not count. Entries saved before v0.4.0 have no speaking time, so they do not count for pace or time saved.
- **Per-app rules** match the app name from History (lowercase executable name, for example `slack` or `code`). They do not match window titles.
- **No mobile apps, no meeting notetaker, no account sync.**

## Development and tests

Run the Python test suite from this folder:

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The suite has **242 tests** covering:
- hotkey state machine (hold, short tap, double-tap lock, hands-free toggle, pause action in hands-free mode, cancel rules including cancel while idle/processing, custom combos),
- cleanup rules, snippets (including repeated triggers and `{date}`, `{time}`, `{day}`, `{datetime}`, `{clipboard}` variables), dictionary, spoken edit commands (punctuation, new line/paragraph, scratch that), LLM guard (added words, repeated words, dictionary terms) and fallback,
- app classification and the exact-executable restricted-app list,
- WAV packet format, resampling, live capture buffering and max length,
- WebSocket provider happy paths, padding, batching, auth failure, server errors, timeouts, connection refused, cancel, and raw protocol validation including WAV header fields,
- pipeline success, errors, cancel, cleanup crash fallback, filler-only "No speech", history, restricted apps, per-app dictionary/snippets/insert method, language in results and history, hands-free auto-stop after silence, continuous mode restart, pause/resume, and following the text box clicked while speaking (target switch, real `TextInjector` password-manager block, refresh exception fallback, and an empty snapshot from a failed foreground read keeping the start context),
- injector decisions (clipboard restore, typing fallback, non-text clipboard guard, focus guard, blocked apps),
- pipeline pace (press-to-release duration, word count and WPM in the result event and saved history),
- insights (pace average/median/best/latest, time saved, legacy entries without timing, 20-session chart cap, 14-day activity, streaks, peak hour/period, top apps, talk profile fillers from raw speech vs. words from cleaned text, traits, repeated phrases, pronoun style, malformed entries, 8-week trends/recap, dictionary suggestions),
- vocabulary learning (`tests/test_vocabulary.py`, 7 tests): three words picked per day with meaning and example, the same day gives the same words and a new day rotates them, words already in the dictionary (keys or values) or already used in history are skipped, word upgrades need a repeated common word and stop at four, filler tips come from the profile fillers, and empty history gives no upgrades or filler tips,
- fair speed test (`tests/test_speedtest.py`, 44 tests; plus one pipeline test that a suppressed dictation round is not saved to History): passages have no digits or spoken edit commands, word scoring ignores case and punctuation, typing and voice timing and fairness limits (5 s minimum typing, 250 wpm typing cap, 1 s minimum speech, 350 wpm voice cap, 10 wpm minimum for either round, 60% accuracy), slow rounds rejected at scoring and never saved, a result at the 10 wpm floor surviving normalization and config reload, record building and normalization, profile and config defaults and clamping, typing baseline in Insights (test vs. default, reset to 0, invalid values), and bridge commands `speedtest.info`, `speedtest.score`, `speedtest.save`, `speedtest.phase` (valid save, attempt increment, typing-only result, invalid round rejected, History suppression flag),
- config load/save and migration, dictionary/snippet line formats, per-app rules, history (including timing fields, detected language, atomic replace), backup restore,
- the Electron bridge: ready event, ping/status, config persistence, pause hotkey validation, WebSocket URL validation, model events, pause/resume, history list/clear, insights summary, `text.insert`, `audio.test`, `engine.pause.toggle`, `data.export`, `data.restore`, unknown commands, device listing, clean shutdown.

### Electron smoke mode

`desktop` includes a hidden smoke run used for checks and UI screenshots. Test runs never show a window, dialog or popup on your screen: smoke windows are offscreen, the single-instance lock is skipped, links and tray balloons are off, export/backup/restore dialogs are blocked, and main-process crashes are written to `smoke-result.json` instead of an error dialog. It launches the real windows offscreen, connects the real backend, waits for the speech model, checks the seeded insights (pace, weekly recap, 8-week trend bars, talk profile, activity and top apps) and the Home Avg. pace card, verifies the onboarding card is hidden after setup, switches through all seven Hub views, checks 4 shortcut cards and the pause card, checks the dictionary suggestions area and snippet search filter, checks the new Settings controls (spoken commands, hands-free auto-stop and continuous mode, per-app rules, display/bar/caption options, export/backup/restore buttons, update check), opens the keybind capture dialog, captures a synthetic `Ctrl+Alt+K` chord, saves it through the UI, verifies it reaches the core config, checks the bar starts as a collapsed capsule, expands when a synthetic mouse move enters the capsule (label reads `Dictate Ctrl+Alt`, mic and Hub buttons present), and collapses when the pointer leaves, clicks the round Hub button and confirms the Hub opens, checks the Windows tray icon exists with on-screen bounds, checks the Start with Windows API responses (without writing the registry in smoke mode), confirms closing the Hub hides it to the tray while the tray stays alive, checks the update channel setting and simulates a newer release to check the always-visible Hub update button (yellow available, green up to date, idle), the bar update light and the quick update pop-up (appears, shows the version, hides on Dismiss), checks the update window preload API has only update calls, simulates live recording/paused/transcribing/inserting/result overlay states, checks caption size and paused labels, checks the caption window sits 6 px from the bar's label pill and centered on the mic button (measured from real window bounds plus the cluster offset reported by the bar renderer), checks that a simulated result shows `138 wpm` in the bar and `Inserted · 138 wpm · 412 ms` in the caption, checks the Hub-only v0.5 preload APIs are absent from the bar and caption windows, and writes `smoke-result.json` plus PNG captures.

```bat
cd desktop
set FREEFLOW_HOME=%TEMP%\freeflow_smoke_home
set FREEFLOW_SMOKE_DIR=%TEMP%\freeflow_smoke_shots
set FREEFLOW_CORE_EXE=C:\path\to\FreeFlow\dist-core\freeflow-core\freeflow-core.exe
npm run smoke
```

To force a specific core (for example the PyInstaller build), set `FREEFLOW_CORE_EXE` to the full path. Relative paths resolve from the current folder. Without it the smoke run uses `.venv\Scripts\python.exe -m freeflow.bridge`. The smoke run also checks that each window gets only its own preload API (the Hub has config/history access; the bar and caption do not). The bar has its own `barHover` and `openHub` calls; the caption has neither. Only the Hub has the Start with Windows API (`getStartAtLogin`, `setStartAtLogin`, and `onStartAtLoginChanged`), so tray and Settings startup changes stay in sync.

Desktop backend lifecycle check (no Electron window needed):

```bat
cd desktop
node scripts/check-backend.js
```

It checks that a missing core path and an invalid core file report a visible fatal error instead of hanging, and that the dev core starts, answers `status`, and stops cleanly. The smoke run uses the temporary `FREEFLOW_HOME`, so it does not touch your real settings.

Update channel check (no Electron window or network needed):

```bat
cd desktop
node scripts/check-updater.js
```

It checks stable/beta release selection, pre-release ordering (for example `0.6.0` is newer than `0.6.0-rc.1`, and `0.6.0-beta.10` is newer than `0.6.0-beta.2`), release normalization, release-link validation, installer asset selection (only `FreeFlow-Setup-<latest>.exe` from this repo's release download path, with its size and SHA-256 digest), the download with a fake HTTPS layer (redirect to GitHub's file host, progress, size limit, SHA-256 pass and mismatch, untrusted link and redirect rejection, HTTP error) and the GitHub request shape.

### Updating from v0.6.1 or v0.6.2

If Update closes FreeFlow and the old version comes back, download [the current Windows installer](https://github.com/xAaronEXE/FreeFlow/releases/latest) and run it once. Version 0.6.3 replaces the old PowerShell update helper.

### Windows release checks for v0.6.2

All 242 Python tests passed, including new cases for backup order, invalid history and Unicode. JavaScript syntax, backend lifecycle, CSV and updater checks passed. The packaged app passed the offscreen smoke test. Windows Defender reported no threats in the speech engine, unpacked app or installer at build time.

The local base.en model transcribed a generated 16 kHz speech sample offline. Live microphone input, installation and a silent upgrade on a user machine remain untested. The Windows installer is unsigned.

### Previous checks through v0.6.1

- **239 Python tests pass**: 7 new tests in `tests/test_vocabulary.py` cover the vocabulary learning card (daily words with meaning and example, dictionary and used-word skipping, repeated-word upgrades capped at four, filler tips). The earlier 232 tests include 45 v0.6.0 tests covering the fair speed test, profile/config normalization, the typing baseline in Insights, the bridge speedtest commands and History suppression for the test's dictation round (44 in `tests/test_speedtest.py`, 1 in `tests/test_pipeline.py`), and 187 earlier tests including 29 v0.5 tests in `tests/test_v05.py` covering spoken edit commands, hands-free pause/resume, auto-stop after silence, continuous mode restart, per-app dictionary/snippets/insert method, detected language in results and history, snippet variables, 8-week trends and weekly recap, dictionary suggestions, config migration and update-channel clamping, atomic history replace, backup export/restore, re-insert, microphone test and the new bridge commands. Earlier tests cover pace and insights (press-to-release timing, WPM, legacy untimed entries, streaks, activity, top apps, talk profile) and following the text box clicked while speaking (target switch, password-manager block, failed foreground read fallback). One Windows run of the suite can fault in native audio/model DLL teardown after unittest already printed `OK`; `release_gate.py` retries only that Windows fatal exit status once.
- **Desktop backend lifecycle check passes**: missing core path and invalid core file emit a fatal error and clear the process; the dev core starts, answers, and stops cleanly.
- **Update channel check passes** (`node scripts/check-updater.js`): pre-release ordering (`0.6.0` > `0.6.0-rc.1` > `0.6.0-beta.10` > `0.6.0-beta.2`), Stable picks the newest full release, Beta accepts pre-releases but ignores drafts, a beta user on `0.6.0-beta.2` is offered final `0.6.0`, release URLs are restricted to the GitHub repo, installer asset selection (only `FreeFlow-Setup-<latest>.exe` from this repo's release download path, with its size and SHA-256 digest), the download with a fake HTTPS layer (redirect to GitHub's file host, progress, size limit, SHA-256 pass and mismatch, untrusted link and redirect rejection, HTTP error), and the public releases-list request shape with a fake fetch. A live fetch through `src/updater.js` returned `v0.6.0` for both channels after v0.6.0 was published.
- **Release gate passed for v0.6.1** (`release.cmd` / `scripts/release_gate.py`): versions agree at 0.6.1, `py_compile` passes (39 files), 239 Python tests pass, all desktop and renderer JS files pass `node --check`, the backend lifecycle check and updater check pass, PyInstaller builds the core, electron-builder builds `FreeFlow-Setup-0.6.1.exe`, the packaged offscreen smoke run passes in 29.8 s (with the installed v0.6.0 app running at the same time: no window or popup on screen, including the onboarding profile, fair speed test flow with saved test 51 wpm typing and 154 wpm FreeFlow, update download 42% and restarting states, and the vocabulary card with **Add to dictionary** saving `tentative`), and Windows Defender folder scans report no threats for `dist-core/freeflow-core`, the packaged `win-unpacked` folder and a folder copy of the installer. The gate copies the installer and blockmap to `desktop/release`: 208,967,845 bytes, SHA-256 `6485a98265c1a4366ae42a95a68e630145852eb7c0890c76c1385d38d5096570`. The installer, `FreeFlow.exe` and `freeflow-core.exe` report version 0.6.1. Earlier gates: v0.6.0 (`FreeFlow-Setup-0.6.0.exe`, 208,956,908 bytes, SHA-256 `72d0566253a32f3c5bf3ce7a6b3c61b9e800285cfe136558e8801881dd5096d8`) and v0.5.0 (`FreeFlow-Setup-0.5.0.exe`, 208,936,360 bytes, SHA-256 `3f4af5ceb289501b9f39c2caf7a09eddfd20e4e8a70e17757c7d653a680f9e64`).
- **Windows Defender check**: earlier unsigned PyInstaller cores from the v0.3.1 session were quarantined by Defender's ML heuristic (`Trojan:Win32/Bearfoos.A!ml`, ThreatID 2147731250). The engine now embeds FreeFlow version info, icon, and manifest metadata. Final v0.5.0, v0.6.0 and v0.6.1 folder scans are clean (see release gate above). Defender detection history shows no detections after the old December 24 20:15 builds from the earlier session.
- **Electron smoke run passes** with the Python dev core and with the PyInstaller core inside the packaged app (v0.6.1, including the onboarding profile, fair speed test flow, update download/restart states and the vocabulary card). It verified: backend ready, model `base.en` loaded on CPU/int8, preload bridge, restricted per-window preload APIs (Hub-only v0.5 calls absent from bar and caption; update window has only update calls), seven views, view switching, the Home Avg. pace card, onboarding hidden after setup, Insights from 24 seeded entries (4 summary cards, 143 wpm average across 23 timed dictations, weekly recap with 3 lines, 8 weekly trend bars, talk-profile summary and 4 traits, 12 top words, 6 app rows, 14 activity bars, 16 pace bars), the Insights vocabulary card (three daily words with meaning and example, word upgrades, filler swaps, and **Add to dictionary** which saves the word to the config dictionary and replaces it with the next suggested word), dictionary suggestion area, snippet search (`1 of 2` for `email`), 4 shortcut cards including pause, all new Settings controls, update channel `stable`, a simulated newer release showing the Hub update button `Update v9.9.9` (yellow/available) and Up to date (green/current) and idle states, the bar update light in matching states, the quick update pop-up (appears at top right, shows `Update v9.9.9 available` with an `Update now` button, download progress at 42% and a `Restarting to update…` state with the button hidden in Hub, bar, pop-up and tray state payloads, hides on Dismiss), keybind capture modal with a captured `Ctrl+Alt+K` chord saved through UI → IPC → bridge → config, the bar capsule at rest, bar expansion on hover with the `Dictate Ctrl+Alt` label plus mic, Hub and update buttons, collapse on mouse leave, the round Hub button opening the Hub window, the Windows tray icon with on-screen bounds and click handlers, the Start with Windows API and its Settings row (shown in the packaged app, hidden in dev), the Hub closing to the tray without quitting, simulated recording/paused/transcribing/inserting/result states, caption size `large` and paused labels (`Paused` / `Paused · hands-free`), caption position (6 px visible gap to the label pill, 0 px vertical center offset), a simulated result showing `138 wpm` in the bar and `Inserted · 138 wpm · 412 ms` in the caption, microphone test IPC (simulated), zero renderer console errors, and clean exit. The smoke run also reopens onboarding, checks the prefilled profile (Alex, messages, average), the 5 numbered steps and the saved test summary, edits the profile answers and confirms they save when the test starts, checks the intro rules, blocks paste in the typing round, auto-finishes typing when the passage matches (55 words in 64.8 s → 51 wpm), checks the speaking round (`Typed: 51 wpm net · 100% accuracy`, push-to-talk keycaps, `speedTestPhase = 'dictating'` in main), simulates a dictation result (54 of 55 words in 21.0 s + 380 ms insert → 154 wpm, 98% accuracy, `3× faster`, `43.4 s` saved), checks the saved record (`typing_wpm` 51, `attempt` 2, passage `team`) and the onboarding step update, checks the Insights Typing vs. FreeFlow card and `vs. your 51 wpm typing` hint, resets the baseline to the default 40 wpm and restores 51 wpm, clicks Finish setup (profile saved, guide hidden, greeting `Ready when you are, Alex`), and checks the Settings profile and typing baseline rows.
- **Brand checked**: `build-brand.cmd` rebuilds the whole brand in one step: `scripts/make_brand_svgs.py` writes the SVG logos, GitHub preview, README banner, and brand sheet; `scripts/render_brand.js` (Electron offscreen) renders all 16 PNG exports; `scripts/make_icons.py` packs `brand/icons/` into `icon.png`, a nine-size `icon.ico` (16–256 px), `tray.png`, `tray@2x.png`, copies the master mark SVG to `desktop/assets/brand-mark.svg` for the Hub, and copies the Sora fonts. The icons were reviewed at 16, 24, 32, 48, 64, 128, and 256 px on dark and light surfaces. Earlier v0.4.0 builds, and the final v0.5.0, v0.6.0 and v0.6.1 `FreeFlow.exe`, `freeflow-core.exe` and `FreeFlow-Setup-0.6.1.exe`, show the tile icon and the correct version information. The packaged Hub shows the mark and the Sora wordmark with no CSP or console errors. The avatar, social preview, README banner, and brand sheet PNGs were reviewed.
- **Screenshots reviewed** for Dictate (idle with the Avg. pace card, and live), History (with WPM chips), Insights (summary cards, weekly recap, 8-week trend, pace card, talk profile, top words/phrases/fillers, activity and top apps), Dictionary (with suggestions card), Snippets (including search filter), Shortcuts (normal with 4 cards and capture modal), Settings (including hands-free, per-app rules, bar & caption, export/backup and update channel), the quick update pop-up, the Hub update button in yellow and green states, the bar in idle capsule, hover (with update icon), recording, paused, transcribing and inserted (`138 wpm`) states, and the caption in recording, paused, transcribing, inserting and result (`Inserted · 138 wpm · 412 ms`) states. After the speed test changes: onboarding with the profile step and saved test summary, the speed test intro, typing and speaking screens, the result screen (`FreeFlow is 3× faster than your typing`, 51 vs. 154 wpm, `43.4 s` saved), the Insights Typing vs. FreeFlow card and the Settings profile and typing baseline rows. After the vocabulary and updater changes: the Insights Grow your vocabulary card (`hub-insights-vocab.png`), the updated quick update pop-up with `Update now`, and the updated hub-insights and hub-settings-update screenshots.
- Earlier core checks: real offline transcription of a synthetic speech clip (9.7 s audio in about 1.35 s on first try); engine end to end with the real local model and a fake capture produced cleaned text with partial previews and 368 ms release-to-insert latency; `python -m freeflow diagnose` passed microphone, clipboard, keyboard hook, and model load; Win32 clipboard round-trip and Unicode typing through `SendInput` into a focused text box.

### Not verified live here

- A full dictation in the running desktop app with real hotkey presses, real microphone speech, and insertion into another app. The core paths are unit tested and the UI paths are covered by the smoke run, but no physical key press or live microphone dictation through Electron was performed.
- Hovering and clicking the bar with a real mouse (the smoke run uses synthetic mouse moves; native click-through and hover forwarding were not exercised live), clicking the tray icon or tray menu with a real mouse, and live Ctrl+V paste into an external text box clicked during dictation. Another app held the foreground focus during earlier checks. Following the focused text box, the password manager guard, and clipboard paths are unit tested; the tray icon bounds and close-to-tray behavior are checked in smoke.
- Writing the real Windows startup list with **Start with Windows**. Smoke mode blocks registry writes. The IPC, Settings row, and tray menu checkbox are wired, but the registry entry was not set on this PC.
- The first-time tray notice balloon was not viewed live (the smoke run does not display it).
- Running the new installer (`FreeFlow-Setup-0.6.1.exe`) to install the new version was not done here. The unpacked packaged app and the installer's icon and version fields were checked.
- The real in-app update download and silent install were not run end to end from an installed app against a published release, because that needs a newer published release than the installed version. The updater module check covers installer asset selection and the download with a fake HTTPS layer (redirect, progress, size and SHA-256 checks, untrusted links), and the smoke run covers the Update now button, download and restart states in Hub, bar, pop-up and the install IPC in smoke mode. The 4-second startup check, the 15-minute retry and the 6-hour interval were not observed live. The update window's buttons were clicked only in the offscreen smoke run, so real mouse clicking on the non-focusable pop-up was not tested.
- The caption card's on-screen distance from the bar label was measured from window bounds in the offscreen smoke run (6 px) and reviewed in screenshots; it was not viewed on a live monitor. WPM timing was checked with unit tests and simulated overlay data, not with a real microphone dictation through Electron (see above).
- The fair speed test's speaking round with a live microphone and real hotkey presses inside the focused Hub window. The smoke run used a simulated dictation result for that round (as it does for other dictation checks) and checked the `speedTestPhase = 'dictating'` state plus the keycaps; the typing round, paste block, auto-finish, scoring, saving, baseline switch and finish step went through the real renderer, IPC and Python backend. History suppression for that round is covered by the pipeline and bridge tests, not by a live microphone dictation.
- GitHub avatar and social preview upload were not done here. GitHub has no REST API for the repository social preview image, and the account avatar is a profile setting. Use `brand/github/avatar-1024.png` and `brand/github/social-preview-1280x640.png` as described in `brand/BRAND.md`.
- Electron's native title-bar buttons (minimize, maximize, close) were not visually inspected because the smoke run captures the renderer offscreen; they use the standard Windows titleBarOverlay.
- Elevated target apps.
- CUDA (`device=cuda`) model loading; CPU was used.
- Cancel after a paste has already started: FreeFlow stops waiting for the result, but Windows cannot recall the keystroke.

## Troubleshooting

- **Hotkey does nothing**: the Hub may have focus (shortcuts pause while it is active). Click the target app, or use the tray/bar. Another app may own the combo; change it in **Shortcuts**. Run as administrator if you need to capture from elevated apps.
- **"Engine offline" or the bar is missing**: if the core cannot start, the Hub shows **Engine offline** with the reason and a **Restart engine** button. Open the tray menu and choose **Open FreeFlow**; read `%APPDATA%\FreeFlow\logs\desktop.log` and `freeflow.log`.
- **Model failed to load**: check your internet connection for the first download, free disk space in your user cache, and that the selected model fits your memory. Try `base.en` on CPU. `python -m freeflow diagnose` checks the Python core.
- **"No speech detected"**: check the selected microphone in **Settings -> Microphone** and Windows input volume.
- **Text is not inserted**: click into the text box before or while you speak, and keep that window in front. If the target runs as administrator, FreeFlow cannot send keys to it. Known password managers are blocked on purpose. If insertion is blocked, the text is copied to the clipboard and kept in History.
- **Tray icon not visible**: look under the `^` arrow in the Windows taskbar notification area. Drag the FreeFlow icon onto the taskbar to keep it visible. Closing or minimizing the Hub keeps FreeFlow running in the tray and shows a tray notice the first time. Use **Quit FreeFlow** in the tray menu to exit fully.
- **Antivirus warning**: global keyboard hooks, simulated input, and an unsigned installer are normal for dictation tools. Windows Defender's ML heuristic can flag fresh, unsigned PyInstaller builds as `Trojan:Win32/Bearfoos.A!ml`. The speech engine now carries FreeFlow version, icon, and manifest metadata to reduce this. If Defender removes `freeflow-core.exe`, compare the release SHA-256 on the Releases page, restore the file from Protection history only if you trust the build, and report it at Microsoft's file submission portal. Build from source in your own environment and review `freeflow/hotkey.py`, `freeflow/inject.py`, and `desktop/src/`.
- **PortAudio error opening the mic**: close other apps that locked the device or pick another device in Settings.

## Brand

The FreeFlow mark is a wave-shaped white **F** in a blue tile with a mint signal dot: speech in motion that becomes text. The tagline is **Speak freely.** Read [`brand/BRAND.md`](brand/BRAND.md) for the full brand guide, logo rules, colors, type, and GitHub setup.

<p align="center">
  <img src="brand/brand-sheet.png" width="820" alt="FreeFlow brand sheet: primary lockup, app icon, color palette, type, and icon scale">
</p>

- **Rebuild:** run `build-brand.cmd` to regenerate the brand SVGs, PNG exports, icons, and Hub assets in one step (needs `fonttools`).
- **Logo sources:** `brand/logo/` (SVG: tile mark, white and ink marks, wordmark, horizontal and stacked lockups, avatar).
- **App and tray icons:** `desktop/assets/icon.ico` (16–256 px), `desktop/assets/icon.png`, `desktop/assets/tray.png`, `tray@2x.png`. `scripts/make_icons.py` packs them from `brand/icons/`.
- **GitHub:** `brand/github/avatar-1024.png` for the account avatar (safe inside the circular crop) and `brand/github/social-preview-1280x640.png` for **Settings → General → Social preview**. The README banner is `brand/readme/readme-banner-1280x420.png`.
- **Palette:** Flow Blue `#4F7BFF`, Blue Light `#6D9BFF`, Deep Blue `#1F49D6`, Flow Mint `#5FE3C0`, Ink `#070B16`, Ink 2 `#0C1326`, Paper `#F4F7FF`, Text Muted `#A6B5D6`.
- **Type:** Sora for brand display, wordmark, and the Hub brand name (SIL Open Font License 1.1, `brand/fonts/OFL.txt`). The product UI keeps Segoe UI Variable.

## License

MIT. See `LICENSE`. Third-party packages keep their own licenses; see the package metadata in `.venv` and `desktop/node_modules`. Sora is used under the SIL Open Font License 1.1 (`brand/fonts/OFL.txt`).
