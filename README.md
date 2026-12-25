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

- **Windows installer (v0.3.1)**: [FreeFlow-Setup-0.3.1.exe](https://github.com/xAaronEXE/FreeFlow/releases/latest) on the GitHub Releases page.
- **Source code**: [github.com/xAaronEXE/FreeFlow](https://github.com/xAaronEXE/FreeFlow).

The installer is not code-signed, so Windows SmartScreen may ask for confirmation. The speech model downloads once on first start (about 145 MB for `base.en`). After that, dictation works offline.

## Screenshots

<p align="center">
  <img src="docs/screenshots/bar-idle.png" width="400" alt="FreeFlow bar at rest: thin outlined capsule on the right edge">
  <img src="docs/screenshots/bar-hover.png" width="400" alt="FreeFlow bar on mouse hover: Dictate Ctrl+Alt label, mic button, and round Hub button with a teal dot">
</p>
<p align="center">
  <img src="docs/screenshots/bar-recording.png" width="400" alt="FreeFlow bar while listening: red mic button and Listening hands-free label">
  <img src="docs/screenshots/hub-home.png" width="400" alt="FreeFlow Hub: Dictate view">
</p>

## What you get

- **Slim right-edge bar**: a floating bar on the right side of the primary screen. At rest it is a tiny outlined capsule (about 9 × 52 px) that stays out of the way and lets mouse clicks pass through. When the mouse moves over it, it opens into a black label (`Dictate` plus your current push-to-talk keys), a tall rounded microphone button, and a small round button with a teal status dot. Click the microphone button to start or stop hands-free dictation; click the round button to open the Hub. The bar changes color and icon for listening (red), transcribing or inserting (amber), inserted (green check), and error (alert).
- **Caption card**: a small non-interactive card that appears beside the bar while you speak. It shows the live transcript, the final text, or the error.
- **Custom keybinds**: record any key or chord in **Shortcuts**, including modifier-only chords such as `Ctrl+Alt`. Set push-to-talk, hands-free, cancel, the short-tap threshold, and the cancel window. Keybind capture, validation, and saving work from the UI.
- **Push-to-talk**: hold the keys, speak, release. Text appears at the cursor.
- **Hands-free**: press the hands-free keys to start, press again to stop. Double-tap push-to-talk also locks hands-free.
- **Cancel**: the cancel key discards the recording. It also stops a transcription or pending insertion before text is pasted. Clicking the bar while it is transcribing does the same.
- **Offline speech recognition**: faster-whisper with CTranslate2. `base.en` is the default. The model runs on your computer. Nothing is uploaded. Selection lists English-only and multilingual models.
- **Free cleanup**: removes fillers (`um`, `uh`, repeated words), resolves spoken self-corrections (`X, actually Y` -> `Y`), fixes punctuation spacing and capitalization, and expands snippets and dictionary corrections. No AI model needed. If nothing but fillers was said, FreeFlow reports "No speech detected" instead of pasting `um`.
- **Optional AI cleanup**: connect any OpenAI-compatible chat completions API with your own key. It is off by default. It falls back to the rule text on timeout or error. A guard rejects answers that add or repeat words beyond the raw transcript; a dictionary term may only replace one similar-sounding raw word.
- **Dictionary and snippets**: editors in the Hub. Teach names, jargon, and exact casing. Save long replies behind spoken trigger phrases.
- **Paste into the text box you click**: while you speak, you can click any text box, in the same window or in another normal app. When dictation ends, FreeFlow reads the focused window again and pastes the text into the text box that has focus. Known password managers stay blocked. If focus changes during the final paste step, the text stays on the clipboard instead.
- **Password manager guard**: FreeFlow refuses to insert text into known password managers. It matches exact executable names (1Password, Bitwarden, KeePassXC, Keeper, NordPass, and others), not window titles.
- **Local history and stats**: recent dictations, word counts, and average insert time, stored only on this PC. Audio is never saved.
- **Remote WebSocket mode**: stream audio to any service that follows the small documented wire protocol. A local fake server is included for testing.
- **System tray**: FreeFlow runs in the Windows notification area (system tray). The tray tooltip and menu show the state. Click or double-click the tray icon to open the Hub; the tray menu starts or stops dictation, copies the last transcript, and has a **Start with Windows (system tray)** switch that stays in sync with the Settings checkbox. Closing or minimizing the Hub hides it to the tray and shows a tray notice the first time. Use **Quit FreeFlow** in the tray menu to exit fully. On Windows 11, new tray icons may sit under the `^` arrow; drag the FreeFlow icon onto the taskbar to keep it visible.

## Install and run

### Windows installer

Download `FreeFlow-Setup-0.3.1.exe` from [GitHub Releases](https://github.com/xAaronEXE/FreeFlow/releases/latest), or build it with `build-desktop.cmd` (output: `desktop\release\FreeFlow-Setup-0.3.1.exe`). It installs the Electron app and the bundled Python speech engine. No Python or Node.js is needed on the target PC.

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
| Cancel | `Esc` | Discards the recording. During "Transcribing" or a pending insert it cancels the session. |
| Open Hub | Tray icon click, or double-click | History, dictionary, snippets, shortcuts, settings. |
| Start hands-free from tray | Tray menu | The Hub hides first. Click the text box you want and speak. |
| Copy last transcript | Tray menu | Copies the last inserted text, or the newest history entry. |

**Shortcuts pause while the Hub window has focus.** This keeps typing in the Hub from starting a recording. They resume when the Hub loses focus or hides. The Hub's **Start hands-free** button and **Stop & insert** button hide the Hub first. Then click the text box you want; when dictation ends, FreeFlow pastes the text there.

**Click any text box before you finish speaking.** FreeFlow reads the focused window again just before it inserts, so text goes to the text box that has focus when dictation ends. This also works when you start from the Hub or the tray and then click a text box in another app.

### The floating bar and caption

- **Bar**: fixed to the right side of the primary screen, vertically near the middle. It is always on top and does not take keyboard focus. The bar window is mostly transparent and click-through while idle, so it does not block apps behind it.
  - **Idle**: a small outlined capsule (about 9 × 52 px) near the right edge, with a thin light outline and a dark translucent fill.
  - **Mouse over**: the capsule opens into a cluster: a black pill label (`Dictate` plus your current push-to-talk keys in bold), a tall rounded dark button with a white microphone icon, and below it a small round dark button with a white ring icon and a teal badge dot at its top-right. Move the mouse away and the bar closes back to the capsule. The window takes mouse clicks only while the pointer is on the visible controls.
    - Click the **microphone button** to toggle hands-free dictation: start, stop and insert, or cancel while transcribing.
    - Click the **round button** to open the Hub.
  - **Listening**: the bar stays open. The label shows `Listening` with `hands-free` or your push-to-talk keys. The microphone button has a pulsing red outline and the badge dot turns red. Clicking the microphone button stops and inserts; the round button still opens the Hub.
  - **Transcribing / inserting**: amber outline, spinner in the microphone button, amber badge dot. The label shows `Transcribing…` or `Inserting…`.
  - **Inserted**: green check mark for about 1.4 s, with `Inserted` and the insert time in ms.
  - **Error or offline**: red outline and alert icon. A clip with only filler words shows `No speech detected`; other failures show `Not inserted`. While the engine starts the label shows `Starting…`; a fatal engine failure shows `Engine offline`; a model load failure shows `Model error`.
- **Caption card**: sits just left of the bar. It shows `Listening` with live partial text and "Esc cancels", `Transcribing`, `Inserting`, then `Inserted · 412 ms` with the final text, or the error message. It ignores mouse input, so the bar controls keep working, and it hides itself after a short delay.
- Turn the bar off in **Settings -> Data, overlay & about -> Show floating bar**. The setting applies immediately.

### Hub views

- **Dictate**: live status card with state, keycaps for the current shortcuts, and context buttons (Start hands-free, Stop & insert, Cancel). Below it: today's word count, dictation count, average insert time, the last result with a Copy button, and recent dictations.
- **History**: searchable local history with time, app, not-inserted badge, latency, text, and per-item copy. **Clear history** asks for confirmation.
- **Dictionary**: table of **Heard as** -> **Write as** rows with add/remove. Leave **Write as** empty to keep the word as written. Terms are sent to the speech model as hints and also replace wrong spellings during cleanup.
- **Snippets**: **When you say** -> **Write this** rows. The spoken trigger must match the full phrase. Line breaks are kept.
- **Shortcuts**: three shortcut cards with keycaps and Change buttons, timing sliders, a Reset to defaults button, and usage tips. Click **Change**, hold the keys, release: the chord appears in the card. Press **Save shortcuts** to apply. A conflict (same keys for push-to-talk and hands-free) is flagged before saving; the cancel key must be a single key.
  - Capture accepts modifier-only chords (`Ctrl+Alt`), regular chords (`Ctrl+Shift+Space`), single keys (`F8`), and `Esc` for the cancel key. `Esc` closes the capture dialog for the two dictation shortcuts.
  - Saving restarts the global keyboard hook at once. No app restart is needed.
- **Settings**:
  - Speech recognition: Local & offline or Remote WebSocket; model, language, device, precision, beam size, silence filter, live preview, dictionary hints; WebSocket URL, token, and timeouts.
  - Microphone & insertion: input device picker with Refresh, insert method (Auto, Clipboard paste, Type as Unicode keys), restore clipboard.
  - Cleanup: master switch, fillers, spoken corrections, capitalization, optional AI cleanup with base URL, model, API key, timeout.
  - Data, overlay & about: history limit, save history, show floating bar, **Start FreeFlow when I sign in** (runs hidden in the system tray, installed app only), open data folder, version and engine info. Closing or minimizing the Hub keeps FreeFlow in the tray.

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
- **History** is in `%APPDATA%\FreeFlow\history.jsonl`. Turn it off or clear it in the Hub.
- **Optional LLM cleanup** sends the text transcript and dictionary terms to the API endpoint you configure. Audio is not sent.
- **Optional remote ASR** sends live audio packets to the WebSocket URL you configure.
- **Config** is at `%APPDATA%\FreeFlow\config.json`, including any API key or WebSocket token in plain text. Protect it like any other local credential file.
- **Electron renderer** runs with context isolation, sandbox, no Node.js integration, and a Content Security Policy. Only the preload bridge talks to the main process. Navigation and new windows are blocked; external links open in the system browser.
- Logs in `%APPDATA%\FreeFlow\logs\` (`freeflow.log` for the core, `desktop.log` for Electron) contain session metadata and character counts, not transcript text.

## How it works

```
Electron main (desktop/src/main.js)
  ├─ Hub window     renderer/hub.html + hub.js (vanilla JS, 6 views)
  ├─ Bar window     renderer/bar.html + bar.js (280 × 116 transparent, click-through when idle, focusable: false)
  ├─ Caption window renderer/caption.html + caption.js (click-through)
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

The Electron main process starts the core (`freeflow-core.exe` in the packaged app, or `.venv\Scripts\python.exe -m freeflow.bridge` in development) and exchanges one JSON object per line: requests with an `id` and `cmd` (`status`, `config.update`, `devices.list`, `history.list`, `engine.start`, `engine.commit`, `engine.cancel`, `engine.toggle`, `hotkeys.pause`, `hotkeys.resume`), responses, and events (`ready`, `state`, `level`, `partial`, `result`, `error`, `model`, `config`, `hands_free`). The core keeps the global keyboard hook, audio capture, ASR, cleanup, and text insertion; Electron owns all windows and visuals. If the core stops, Electron restarts it up to four times in a minute.

| Module | Role |
| --- | --- |
| `freeflow/hotkey.py` | Pure push-to-talk / hands-free state machine plus the `keyboard` hook adapter. |
| `freeflow/bridge.py` | Headless JSON bridge for Electron: config, hotkeys, model preload, history, engine commands. |
| `freeflow/audio.py` | `sounddevice` capture, streaming resampler, WAV packet encoder, file loader. |
| `freeflow/asr/local.py` | Offline `faster-whisper` provider with partial previews. |
| `freeflow/asr/ws.py` | WebSocket client that implements the v1 wire contract. |
| `freeflow/cleanup.py` | Rule cleanup, snippets, dictionary, optional LLM cleanup, faithfulness guard. |
| `freeflow/context.py` | Foreground app name/type/handle and restricted-app detection. |
| `freeflow/inject.py` | Win32 clipboard, paste and Unicode typing through `SendInput`. |
| `freeflow/pipeline.py` | Threaded session controller and event stream. |
| `freeflow/fake_ws.py` | Contract-following fake WebSocket server for tests and manual checks. |
| `desktop/src/main.js` | Electron windows, tray, overlay state, IPC handlers, backend lifecycle, smoke mode. |
| `desktop/src/backend.js` | Line-delimited JSON client for the Python core, with timeouts and restarts. |
| `desktop/src/preload.js` | Narrow `contextBridge` API (`window.freeflow`). |
| `desktop/renderer/hub.*` | Hub window markup, styles, and logic (no framework). |
| `desktop/renderer/bar.*`, `caption.*` | Slim floating bar and caption card. |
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
- **Bar placement is fixed** on the primary screen's right edge. Multi-monitor placement and drag-to-move are not configurable yet.
- **No installer code signing and no auto-update.** SmartScreen may warn on first run; update by installing a newer build.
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
- **No mobile apps, no meeting notetaker, no account sync.**

## Development and tests

Run the Python test suite from this folder:

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The suite has **136 checks** covering:
- hotkey state machine (hold, short tap, double-tap lock, hands-free toggle, cancel rules including cancel while idle/processing, custom combos),
- cleanup rules, snippets (including repeated triggers), dictionary, LLM guard (added words, repeated words, dictionary terms) and fallback,
- app classification and the exact-executable restricted-app list,
- WAV packet format, resampling, live capture buffering and max length,
- WebSocket provider happy paths, padding, batching, auth failure, server errors, timeouts, connection refused, cancel, and raw protocol validation including WAV header fields,
- pipeline success, errors, cancel, cleanup crash fallback, filler-only "No speech", history, restricted apps, and following the text box clicked while speaking (target switch, real `TextInjector` password-manager block, refresh exception fallback, and an empty snapshot from a failed foreground read keeping the start context),
- injector decisions (clipboard restore, typing fallback, non-text clipboard guard, focus guard, blocked apps),
- config load/save, dictionary/snippet line formats, history,
- the Electron bridge: ready event, ping/status, config persistence, hotkey conflict validation, WebSocket URL validation, model events, pause/resume, history list/clear, unknown commands, device listing, clean shutdown.

### Electron smoke mode

`desktop` includes a hidden smoke run used for checks and UI screenshots. It launches the real windows offscreen, connects the real backend, waits for the speech model, switches through all six Hub views, opens the keybind capture dialog, captures a synthetic `Ctrl+Alt+K` chord, saves it through the UI, verifies it reaches the core config, checks the bar starts as a collapsed capsule, expands when a synthetic mouse move enters the capsule (label reads `Dictate Ctrl+Alt`, mic and Hub buttons present), and collapses when the pointer leaves, clicks the round Hub button and confirms the Hub opens, checks the Windows tray icon exists with on-screen bounds, checks the Start with Windows API responses (without writing the registry in smoke mode), confirms closing the Hub hides it to the tray while the tray stays alive, simulates live recording/transcribing/inserting/result overlay states, and writes `smoke-result.json` plus PNG captures.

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

### Checks done on this PC

- **136 Python tests pass** (including 11 bridge integration tests). New tests cover following the text box clicked while speaking: the insert target changes from FreeFlow to the clicked app, a clicked password manager is blocked by the real `TextInjector` guard, a failed focus refresh exception keeps the start context, and an empty context returned by a failed foreground read keeps the start context.
- **Desktop backend lifecycle check passes**: missing core path and invalid core file emit a fatal error and clear the process; the dev core starts, answers, and stops cleanly.
- **Windows Defender check (release gate)**: earlier unsigned PyInstaller cores from this session were quarantined by Defender's ML heuristic (`Trojan:Win32/Bearfoos.A!ml`, ThreatID 2147731250) after they had run. The engine now embeds FreeFlow version info, icon, and manifest metadata. After rebuilding, `MpCmdRun -Scan` on the build-folder core, the packaged core, and the installer reported no threats, and a Defender CustomScan of the packaged core folder reported no new detections. The earlier quarantined installers were discarded.
- **Electron smoke run passes** with the Python dev core and again with the PyInstaller `freeflow-core.exe` inside the packaged app. It verified: backend ready, model `base.en` loaded on CPU/int8, preload bridge, restricted per-window preload APIs, six views, view switching, keybind capture modal, a captured `Ctrl+Alt+K` chord saved through UI → IPC → bridge → config, the bar capsule at rest, bar expansion on hover with the `Dictate Ctrl+Alt` label and both buttons, collapse on mouse leave, the round Hub button opening the Hub window, the Windows tray icon with on-screen bounds and click handlers, the Start with Windows API and its Settings row (shown in the packaged app, hidden in dev), the Hub closing to the tray without quitting, overlay DOM states, zero renderer console errors, and clean exit.
- **Brand checked**: `build-brand.cmd` rebuilds the whole brand in one step: `scripts/make_brand_svgs.py` writes the SVG logos, GitHub preview, README banner, and brand sheet; `scripts/render_brand.js` (Electron offscreen) renders all 16 PNG exports; `scripts/make_icons.py` packs `brand/icons/` into `icon.png`, a nine-size `icon.ico` (16–256 px), `tray.png`, `tray@2x.png`, copies the master mark SVG to `desktop/assets/brand-mark.svg` for the Hub, and copies the Sora fonts. The icons were reviewed at 16, 24, 32, 48, 64, 128, and 256 px on dark and light surfaces. The rebuilt `FreeFlow.exe`, `freeflow-core.exe`, and `FreeFlow-Setup-0.3.1.exe` show the new tile icon and 0.3.1 version information. The packaged Hub shows the new mark (loaded from the copied master SVG) and the Sora wordmark with no CSP or console errors. The avatar, social preview, README banner, and brand sheet PNGs were reviewed.
- **Screenshots reviewed** for Dictate (idle and live, with the new brand), History, Dictionary, Snippets, Shortcuts (normal and capture modal), Settings (including the Start with Windows row in the packaged app), the bar in idle capsule, hover, recording, transcribing and inserted states, and the caption in recording/transcribing/inserting/result states.
- Earlier core checks: real offline transcription of a synthetic speech clip (9.7 s audio in about 1.35 s on first try); engine end to end with the real local model and a fake capture produced cleaned text with partial previews and 368 ms release-to-insert latency; `python -m freeflow diagnose` passed microphone, clipboard, keyboard hook, and model load; Win32 clipboard round-trip and Unicode typing through `SendInput` into a focused text box.

### Not verified live here

- A full dictation in the running desktop app with real hotkey presses, real microphone speech, and insertion into another app. The core paths are unit tested and the UI paths are covered by the smoke run, but no physical key press or live microphone dictation through Electron was performed.
- Hovering and clicking the bar with a real mouse (the smoke run uses synthetic mouse moves; native click-through and hover forwarding were not exercised live), clicking the tray icon or tray menu with a real mouse, and live Ctrl+V paste into an external text box clicked during dictation. Another app held the foreground focus during earlier checks. Following the focused text box, the password manager guard, and clipboard paths are unit tested; the tray icon bounds and close-to-tray behavior are checked in smoke.
- Writing the real Windows startup list with **Start with Windows**. Smoke mode blocks registry writes. The IPC, Settings row, and tray menu checkbox are wired, but the registry entry was not set on this PC.
- The first-time tray notice balloon was not viewed live (the smoke run does not display it).
- Running the rebuilt installer (`FreeFlow-Setup-0.3.1.exe`) to install, check shortcuts, or uninstall was not done here. The unpacked packaged app and the installer's embedded icon and version fields were checked.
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
