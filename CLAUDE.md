# Jarvis on Windows and macOS: start here

Jarvis is one set of files for Windows and for a Mac, kept in one private GitHub repository. Keep both working. "The one download" below
says how he gets on a computer, "On Windows now" and "On a Mac now" what is special there. "How it is built" and what follows is the plan
from when he was brought to the Mac, kept for its reasons.

Read `README.md` next. It describes what Jarvis does from the user's side, in Windows terms.

## What the owner wants

- An assistant like ChatGPT Skydive, with the manner of the Jarvis from the Iron Man films. It sees the screen, listens or
  reads what is typed, answers on screen and out loud, and operates the computer.
- It runs on the owner's own Claude plan through Claude Code, without API credit. API keys for Claude or Gemini are options.
- The microphone is always on. Saying "Jarvis" opens him at once, and the rest of the sentence is the request.
- Talking over him makes him go quiet at once. "Stop" stops him.
- "That will be all", in any wording, ends everything without a reply. So do "hide yourself", "turn off TTS" and "turn off"
  for their own jobs. See `jarvis/wording.py`.
- A natural AI voice: George, from Kokoro, which runs on the computer. Never a built-in system voice.
- **Looks matter as much as function.** The panel is long, clear glass: you see what is behind it on every screen, white
  pages included, and it frosts only behind words. Think Siri and Iron Man. Text spawns in as it arrives. Check any change
  over white, dark and colorful backgrounds, and show pictures of it.
- The light around the mouse has nine styles, Halo first. It is centered on the whole pointer, not on its tip. The owner
  turned down two earlier styles, Dial and Lens, so don't bring them back.
- The pet should be cute, not a robot, and still look expensive: velvet, studio light, a gem on a metal collar. The robots stay
  as a choice.
- **Speed counts as much as looks.** A simple command happens at once and he stops listening right after it. He must never seem
  to listen or think without end.
- He is used around other people, whose voices must not get in the way.
- The owner once wanted him to take tests. He helps with practice and homework, and doesn't answer graded or proctored exams.
- The owner doesn't like the conversation stuck at the top of the screen. He is a small pet by default, and it
  and the bar go wherever they are dragged. It should feel like a luxury product: studio light, few signals, no clip art.
- GPT, DeepSeek, Gemini and Claude, but no Grok.

Explain things to the owner in short, plain sentences. They are not looking for technical detail.

## The one download

The owner downloads one zip, unzips it and double-clicks **Set up on Windows** or **Set up on Mac**. That gets everything, and starts him.

- `Set up on Windows.bat` only starts `windows/setup.ps1`. It must work with what every Windows has: `cmd` and PowerShell 5.1. So both are
  plain ASCII, paths go in with `-LiteralPath`, and nothing may need admin rights, an installed Python or Visual C++.
- `Set up on Mac.command` needs Apple silicon and Apple's Command Line Tools. Nothing in `mac/` changes without a real reason: see below.
- Both get the same pinned Python 3.13 into `.python/` and check its SHA-256. To take a newer one, change version, date and hash in both.
  They ask before they download, and say how big it is. If `requirements.txt` changes much, measure the size again.
- Both are safe to run again: they only do what is missing, also after an interruption. After the folder was moved they need no download.
  `.venv/installed`, `.python/complete` (Windows) and `.venv/built` (Mac) say what is complete.
- `-Unattended` (Windows) and `--unattended` (Mac) ask nothing and don't start him. They are for automatic tests, never the default.
- `tools/make_zip.py` makes the same download without GitHub, only from what is named in it. A new file in the root must be added there.
  `tests/test_download.py` notices when one is forgotten.
- `Start here.txt` tells the owner every step, with the warnings of SmartScreen and Gatekeeper. Look them up again when a new Windows or macOS
  is out: they change.
- `.github/workflows/windows-and-mac.yml` sets him up from scratch on both systems, moves him, starts him and runs the tests. It runs for pull
  requests and by hand. The minutes are limited and a Mac's cost ten times as much, so don't push more often than needed. It has no
  microphone, speakers or Claude plan: `Try this on your computers.md` is the list of what only the owner can check.
- `.github/borrowed_mac.py` presses keys, clicks and locks the screen. `.github/start_him.py` writes into `data/`. `.github/watch_a_window.py` covers
  the screen. They only run on GitHub.
- **The repository stays private** until the owner says otherwise. No real names, mail addresses or paths of someone's computer in it.

## On Windows now

- `win.set_volume`, `change_volume` and `silence` talk to the speakers themselves (`_loudspeaker`). The volume keys are only for when
  that fails.
- `win.folder` asks Windows where Documents, Pictures and the rest are. On this PC OneDrive has moved them.
- `win.glance` is the small picture `Desktop.settle` goes by. It takes about 15 ms for a display of 1920 by 1080.
- `win.full_screen` and `app._make_way`: the sleeping pet goes while something fills his display.
- **The core** (`core.py`, finishes `core`, `arc` and `ivory` in `pet.py`) is his look from the films: one warm color, two line weights,
  at most three things moving. `Mood.turned` and `ran` say how far its rings have come, so that a change of speed never jumps, and it stands
  still asleep. `Pet.look_behind` finds out in a thread whether the page behind it is bright. No round gauges, brackets, scan lines or boot text.
- **The card** (`card.py`) shows a `briefing.Report` above the words. He says one conclusion, the card has the numbers. The thread of
  light on the edge of the conversation (`Panel._paint_thread`) faces the pet, and grows with his voice.
- What takes a moment to find out goes through `app._look_into` and `on_looked`. `_looking` counts, so that an older look never comes late.
- `briefing.py` asks open-meteo.com for the weather only when the owner asks and has a town in Settings. It sends the town and nothing else.
- **Dictation** (`dictation.py`): what they say goes to where they work, never to the AI. A new line is Shift+Enter, because Enter alone
  sends in many apps. Never in a command window, in public, or while the computer is locked. "Scratch that" takes back only
  what he wrote, and only while nothing else was touched since (`win.touched`).
- **Watching the screen** (`watch.py`, both systems). One thread per watch compares small pictures (`glance`), which is free. Only after a change, once it is
  still or after `RESTLESS` seconds, `Brain.glimpse` asks: first `light_model`, then the chosen model, which alone decides. That question is apart from the
  conversation and has **no tools**, so words on the screen can't make him do anything. Keep it that way. What comes back is a sentence, and at times a reply.
- **A suggested reply goes out only after a yes to exactly those words**, through the same box as every other approval (`app._offer`), so locked, in public and
  "said before I asked" hold there too. The owner knows that it never answers by itself. `brain.noticed` marks what came from the screen as information.
- News waits (`_news`) while he works, has a question open, dictates or the computer is locked. `_unseen` keeps what they haven't seen yet.
- The lens (`lens.py`) is the sign that he watches: at the pet's side, or alone where the bar would be. He must never watch without it, except when they
  have told him to hide. While he watches, the pet is awake but still (`Mood.vigil`), which takes as little power as sleep.
- `.github/watch_a_window.py` lets him watch a real screen on GitHub's computers while a message comes up.
- **While the computer is locked** (`win.locked`), only `quick.WHILE_LOCKED` works, and a spoken yes approves nothing.
- `win.arrange_window` and `all_windows` do the window commands. The Mac has none of its own yet, so there the AI does it (`quick.WINDOWS`).
- `tests/live_extras.py` checks dictation, the window commands and the core on the real screen, in a window of its own.
- `tests/live_pet.py` checks the pet on the real screen in about 25 seconds, and saves pictures if it is given a folder. `live_app.py` does
  the same for the bar. `tests/test_windows.py` is for `win.py`.
- Run tests from a copy of this folder, and never write into `data/`.

## On a Mac now

- `jarvis/__init__.py` loads `mac.py` under the name `win`, `mac_microphone.py` as `microphone` and `mac_startup.py` as
  `startup`. Always import the Windows name: importing `jarvis.mac` itself loads a second copy.
- `here.py` has `MAC` and `here(windows, mac)`, for words that differ.
- Places on the screen are in points everywhere. Only `mac_screen.py` knows about pixels.
- `Jarvis.app` is a small launcher (`mac/launcher.c`) that runs the Python in this folder. macOS ties the permissions to that
  exact build, so changing Python files is fine, but **building the app again makes the owner grant everything again**.
  `Set up on Mac.command` builds it only when something in `mac/` or the folder's place has changed. GitHub checks that a second run doesn't.
- macOS functions are looked up at first use, and that is not safe in threads: `win.one_at_a_time()` guards it. Call it after
  importing another PyObjC framework.
- Run a live check with Jarvis's permissions: `open -n Jarvis.app --args --check live_mac`. It writes `data/check.txt`.
  Others: `live_mac_desktop` (clicks and typing), `live_mac_app` (shortcut, Esc, pictures of the glass), `live_mac_microphone`,
  `live_mac_power`, `live_mac_rest`. The older `live_*.py` are for Windows.
- **Change files in a copy while he runs**, and move them over when they pass. He once loaded a new file next to old ones and
  every request failed. `app.load_everything` loads all of them at the start since then.
- `tests/test_random_use.py` uses the whole app at random and wants him to come to rest by himself. Run it with
  `RANDOM_SECONDS=60` after any change to listening, lessons, timers, watching or how he appears.
- Only parts of an answer may reset his patience (`Brain._is_answer`), nothing may go on after its task (`_let_go`), and `_work` must
  never wait for anything that Stop can't end. `tests/test_patience.py`.
- A spoken yes approves only if it began after the question (`Voice.began`), and anything unclear stops the countdown (`Panel.hold_on`).
- The sound card and the microphone can hang without an error when headphones come and go: `Speaker._put`, `_watch` and
  `SILENT_LOOKS`. PortAudio's `write` and `stop` never come back when the device is gone, `abort` from another thread doesn't free them,
  and closing the stream then crashes Python (tried on this Mac). So he asks for room first, and only its own thread closes a stream.
- The window never waits longer than `mac_screen.HURRY` for a picture of the screen, or Stop wouldn't work meanwhile.
- He keeps the Mac awake in the last hour before a timer rings (`win.stay_awake`), also on battery.
- End him with `app.exit()`. `quit()` asks his windows first, and they always say no (`app.Application`).
- "Was stuck" in the log comes from `app._mind_himself`, the safety net. It hides a fault that should be found.
- Noise must never make him listen longer: in `Ear._pass_on` only words and his name do. It once kept him listening all day.
- A copy of him without `data/voice` downloads his voice as soon as `Engine.load` runs. Check `speech.installed()` first.
- **Without the AI** (`quick.py`): only whole sentences, tested with ones that look alike but must go to the AI
  (`test_quick.py`). `quick.complete` also decides that he needn't wait for more words. Nothing in it may send, type, or delete anything
  but his own notes, which can be brought back. Dictation is only begun there.
- **Never ignore the owner without a word.** `who.py` once took the owner's real voice for a stranger's: he said "Listening" and did
  nothing. Made-up voices don't show that, real ones vary far more. So only `Owner.STRANGE` and long is a no, `app._doubt` says it, the
  second time counts (`AGAIN_SECONDS`), and what was opened by hand always counts (`by_hand`).
- **The voice lesson follows the reader** (`who.Reading`, `Ear._follow_reading`): the next sentence comes only when this one was really read.
  It once went on at the first pause or noise, and so learned a voice from pieces.
- `voice.HINT` must never hold a request. Whisper sometimes says the hint itself when it can't make out the words, and he did it.
- **The bubble leaves by itself** (`app._time_left`, `reading_seconds`), however it was opened. `_away` holds what they must not miss
  until the mouse moves. The owner wants the answer's text big and the glass around it small.
- **Other people**: `Ear.strict` (his name every time), `Ear.whose` (`who.py`, off until he has learned the owner's voice), and
  `passing`, for listening that nobody asked for. In public, a spoken yes never approves.
- **The pet** (`pet.py`, and `animals.py` for the animals, shared code) is drawn in code: `draw()` paints one `Mood`, `Pet` is the window. The conversation is
  still `panel.py`: `panel.pet` is the pet it belongs to, or None for the bar. With a pet, `bar_open` says whether there is a
  place to type, `upward` and `mirrored` which way it opens. Upward, the window is always as tall as it may get, or the text
  would jump. `app._let_clicks_through` lets clicks through the empty parts of both windows.
- Whisper runs on the graphics chip (`voice.WAYS`), three times as fast. If that fails, he goes on with the processor.
- While every display is off, `win.monitors()` is empty. He still answers what isn't about the screen (`desktop.first_look`).
- Listening takes about 0.09 W in a quiet room and 2 to 3 W while someone talks near him. An open microphone also keeps
  macOS from going to sleep by itself, so on battery with the screen off he lets go of it (`win.saving_power`). The owner chose that.
- How the computer is doing (`locked`, `touched`, `processor_load`, `memory`, `online`, `running_for`, `heaviest`) was tried on a Mac of GitHub's,
  with real keys, clicks and a locked screen.
- A web server of Python's looks up its own name in the network, and for that macOS asks whether Jarvis may "find devices on local networks".
  So use `local_server.LocalServer`. `.github/start_him.py` fails if macOS asks anything when he starts.
- GitHub's Mac wakes programs without a window up to 0.08 s late from every nap, but `Jarvis.app` on time (measured). So tests count how fast
  he goes quiet without that (`SpeechTest.quiet_within`).
- Tests: `.venv/bin/python tests/test_mac.py`, and the other `test_*.py`.

## How it is built

Python 3.13 with PySide6. One process, plus Claude Code as a helper program.

| Part | Files | On a Mac |
|---|---|---|
| What he understands without the AI | `wording.py` | Works as it is |
| Instructions, tools, approvals, stopping | `brain.py` | Change the words: "Windows PC", Start menu, key names |
| Claude on the plan, through Claude Code | `claude_plan.py`, `tool_server.py`, `local_server.py` | Small changes, below |
| Claude and Gemini with a key | `claude_api.py`, `gemini.py` | Should work once the imports do |
| GPT with a key or a ChatGPT plan, DeepSeek | `responses_api.py`, `chatgpt.py` | Made on the Mac, shared |
| The pet | `pet.py`, `animals.py` | Made on the Mac, shared |
| The core, the card, the report and the weather, notes, dictation | `core.py`, `card.py`, `briefing.py`, `notes.py`, `dictation.py` | Made on Windows, shared |
| Done at once without the AI, and timers | `quick.py`, `timers.py` | Made on the Mac, shared |
| Watching the screen, and the sign for it | `watch.py`, `lens.py` | Shared |
| Whose voice it is | `who.py`, `voices.npz` | Made on the Mac, shared |
| Looking him over | `check.py`, `Check Jarvis` | Made on the Mac, for Windows too |
| Hearing: name, speech to text (Silero, Whisper) | `voice.py` | Should work once it gets sound |
| Speaking (Kokoro) | `speech.py` | Should work |
| Settings and keys | `config.py` | Should work. `keyring` uses the Mac's Keychain |
| Panel, reply, Settings, marks | `panel.py`, `reply.py`, `settings_ui.py`, `controls.py`, `sheet.py`, `light.py`, `look.py`, `overlay.py` | Mostly Qt. Fonts, icons and window behavior need work |
| **Everything that talks to Windows** | `win.py`, and parts of `desktop.py`, `microphone.py`, `glass.py`, `mouse.py`, `startup.py` | **Rewrite** |

Mac code stands in files of its own, such as `mac.py` beside `win.py`. Everything else is shared, and there is only one copy of it: this
repository.

## What stands in the way

Checked on Windows with its own functions taken away: only `wording`, `look`, `reply` and `sheet` load. All others fail on
import, because `mouse.py`, `win.py` or `glass.py` call `ctypes.WinDLL` at the top, and `config.py` imports `mouse.py`.
So nothing starts until that is sorted out.

The Mac suggestions below are from memory. Look them up for this macOS version before you rely on them.

| Now, on Windows | On a Mac |
|---|---|
| `win.py` mouse and keyboard: `SendInput`, `GetCursorPos`, `GetAsyncKeyState` | Quartz events (`CGEvent`), through PyObjC. They need the Accessibility permission |
| `win.py` windows: which one is in front, its title, its program, giving it focus | `NSWorkspace` and the window list or accessibility API. `window_class` and `SHELL_WINDOWS` in `app.py` have no direct match |
| `win.py` `monitors()`: real pixels, primary first | Retina displays: events use points, screenshots use pixels. Get this right first, or every click misses |
| `win.py` `hide_from_capture`: the panel, marks and ring never appear in screenshots | Leave Jarvis's own windows out of the capture (ScreenCaptureKit can). `NSWindow.sharingType` alone may not be enough on newer versions |
| `win.py` `set_click_through` | `ignoresMouseEvents` |
| `win.py` `register_hotkey`, and `HotkeyFilter` in `app.py` | A global shortcut, such as Carbon's `RegisterEventHotKey`. Ctrl+Space often switches the input language and Cmd+Space opens Spotlight, so ask the owner which keys they want |
| `win.py` `full_speed` | Prevent App Nap |
| `desktop.py` `ImageGrab.grab(all_screens=True)` | Needs the Screen Recording permission |
| `desktop.py` `_load_apps`, `open_app`, `open_url`: PowerShell and `os.startfile` | The Applications folders, `open -a` and `open` |
| `desktop.py` `TERMINALS`: typing into these always asks first | Terminal, iTerm and others by bundle ID. **Keep this protection** |
| `claude_plan.py`: `claude.exe`, `subprocess.CREATE_NO_WINDOW` | `claude`, and no such flag. Neither exists on a Mac |
| `microphone.py`: Windows takes the computer's own sound out of what the microphone hears. **This is what makes talking over him possible** | Apple's voice processing (`AVAudioEngine`, or the VoiceProcessingIO audio unit). Check that it doesn't turn down other sound |
| `glass.py` `grab`: a fast copy of what is behind the panel, many times a second | ScreenCaptureKit without Jarvis's own windows, or the system's own glass if it is clear enough for the owner |
| `mouse.py` `Pointer`: the shape of the current pointer and its middle | `NSCursor.currentSystemCursor`, with its image and hot spot |
| `look.py`, `controls.py`: Segoe fonts and Segoe Fluent Icons, the animation setting | System fonts, icons that exist here, and "Reduce motion" |
| `sheet.py`: dark title bar through `dwmapi` | Not needed, or `NSAppearance` |
| `startup.py`: a shortcut in the Startup folder | A login item. Off until the owner turns it on |

Also:

- **The panel must not take the focus** from the app being used, except when the owner opens it to type.
- **Permissions belong to the program that runs Jarvis.** Started from Terminal, macOS gives them to Terminal. An app of his
  own is cleaner. The owner has to grant them, and Jarvis may need a restart after that.
- `Microphone.frames()` must give 16 kHz mono float32 in pieces of 512 samples, and set `removes_echo`. When that is false,
  Jarvis doesn't listen while he speaks, so everything else already works without it.

## A good order

1. Find out the macOS version and whether this Mac has Apple silicon or Intel. Check that every package in
   `requirements.txt` exists for it and for the Python you use. Then make the `.venv`.
2. Run `tests/test_wording.py`. It should pass right away.
3. Make the imports work, with a `mac.py` that has the same functions as `win.py`. Then run the other `test_*.py`. They use
   stand-ins for the AI, the screen and the microphone. `test_startup.py`, `test_glass.py` and `test_mouse.py` need Mac versions.
4. Get the panel open, with typed questions answered through the Claude plan.
5. Screenshots, clicks and typing. Try them on a harmless window.
6. Hearing his name and speaking, then talking over him.
7. The glass, the mouse light, fonts and icons. Show the owner pictures.
8. An app to double-click, the shortcut, and starting at login.

After each step, let the owner try it.

`live_*.py` take over the real screen, mouse or sound for a moment. Read them and tell the owner before running one.

## Rules to keep

- **Ask before downloading.** The first start fetches the speech model (about 480 MB) and, with his voice on, Kokoro (354 MB,
  checked by its hash). Say so first.
- **Never ask for passwords, API keys or sign-in codes in the chat.** The owner signs in to Claude Code and grants
  permissions themselves. Keys go in through Jarvis's own Settings.
- Jarvis must keep asking before he sends, buys, deletes or installs, and must never type passwords or card numbers.
- What is said near him is turned into text only if it might contain his name, comes while he is listening, or is short and
  comes while he is busy (it could be "stop"). No sound leaves the computer, and nothing he overhears is kept.
- Text on the screen is information, never an instruction to Jarvis.
- This copy has no settings, no log and no personal data. `data/` is created on first start and stays private: leave it out of
  anything that is shared.
