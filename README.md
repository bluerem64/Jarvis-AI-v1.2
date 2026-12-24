# Jarvis

An assistant for Windows and Mac that sees your screen, listens or reads what you type, and works your computer for you.
It works like ChatGPT Skydive, with the manner of the Jarvis from the Iron Man films, and runs on your own
Claude or ChatGPT plan, or an API key.

## Start

1. The first time, double-click **Set up on Windows**, or **Set up on Mac** on a Mac. It says what it downloads and asks first. `Start here.txt`
   has every step, also for the warnings that Windows and macOS show.
2. After that, double-click **Jarvis** in this folder. You can copy that shortcut to your desktop or pin it.
3. Say "Jarvis" and what you want, in one breath if you like: "Jarvis, open Spotify and play some jazz." Or type it.

It keeps running when you hide it, so you can call it at any time. **Start with Windows** in Settings makes that so after
a restart too.

## On a Mac

The rest of this page describes Windows. A Mac does the same, except for this:

1. The first time, double-click **Set up on Mac**. You need a Mac with Apple silicon (M1 or newer) and macOS 14 or newer. After that, double-click
   **Jarvis** in the same folder.
2. Jarvis's own Settings opens. Click **Allow** next to each permission, and turn on the switch next to Jarvis in the Mac's
   System Settings, which opens by itself. After "See the screen", click **Reopen Jarvis**.
3. For your Claude plan, click **Sign in** in Jarvis's Settings.

| On Windows | On a Mac |
|---|---|
| Ctrl+Space | Option+Space |
| Ctrl+D | Command+D |
| The icon near the clock | The icon in the menu bar at the top |
| Start with Windows | Start when you log in |
| Windows' microphone icon | The orange dot in the menu bar |
| Windows Credential Manager | The Keychain |
| `& "$env:USERPROFILE\.local\bin\claude.exe" update` | `~/.local/bin/claude update` |

- **If you move this folder**, double-click **Set up on Mac** again. The Mac then asks for the permissions again too.
- **On battery with the screen off**, Jarvis stops listening so that the Mac can sleep. He listens again as soon as the
  screen is on or the Mac is plugged in.
- **While he watches your screen**, macOS shows its sign for screen recording in the menu bar. That is him.
- **Screenshots that you take yourself** and screen sharing may show the panel on a Mac. Jarvis's own never do.

## The pet and the bar

Jarvis is small and sits on your screen, or he is a long glass bar. Choose under **What Jarvis looks like** in Settings,
in the menu (**Change to the small one**), or tell him: "Be a pet", "Be the panda", "Be the core", "Go to the bottom left".

| Do this with the pet | To |
|---|---|
| Say "Jarvis" | Wake him. He listens, and his answer appears beside him |
| Click him | Open the place to type, with what he is doing, step by step. Click again to close it |
| Drag him | Put him anywhere, on any display. He remembers it. The conversation opens where there is room |
| Right-click him | Open the menu |
| Stroke him with the mouse, back and forth | Make him happy |
| Leave him alone | He falls asleep after a while, and wakes when you call or come near. He can also disappear until you call: turn off **Stays on the screen while you don't need him** |

You can see from him what is going on: his ears prick up and colors run around his head while he listens, a light circles him
while he works, his mouth moves while he speaks, the light turns amber when he has a question, and his ears hang down while
the microphone is off.

He can be a kitten (Cream, Smoke or Onyx), a fox (Ember or Snow), a bunny (Blush), a panda (Bamboo), or the robot from before
(Midnight, Pearl, Mark, Glass or Rose gold), in three sizes. The animals wear a gem collar, a cashmere scarf, a silk bow or
headphones, whose rings light up while he listens. Choose in Settings, or say it: "Jarvis, put on your scarf", "Turn into a panda".

Or he can be **the core**, like Jarvis in the films: rings of light that turn around a glowing center, in gold, arc blue or ivory.
They widen while he listens, turn faster while he works and swell with his voice, and rest while he sleeps. The core
suits itself to what is behind it, so you can see it on a white page too. Say "Be the core", "Be the arc reactor" or "Be yourself".

On Windows, he makes way by himself while a game, a film or a presentation fills his display. He comes back when it is over, or
when you call. Quit him before you play a game with anti-cheat, such as Rainbow Six Siege: it could object to a program that can
move the mouse.

Drag the **bar** anywhere too. In the lower half of the screen it opens upward. A double-click on the glass puts it back at
the top.

## What it runs on

Pick one under **Runs on** in Settings. You can switch at any time.

| Choice | You need | What it costs |
|---|---|---|
| Claude, on my Claude plan | To be signed in. Settings shows this and has a **Sign in** button | Nothing extra. It uses your plan's limits, which your Claude chats share |
| Claude, with an API key | [A Claude key](https://platform.claude.com/settings/keys) and API credit | Billed per use by Anthropic, separately from a plan |
| GPT, on my ChatGPT plan | To click **Continue with ChatGPT** and allow it on OpenAI's page | Nothing extra. It uses your plan's limits. OpenAI calls this a preview, so it can change |
| GPT, with an API key | [An OpenAI key](https://platform.openai.com/api-keys) and API credit | Billed per use by OpenAI, separately from a ChatGPT plan |
| DeepSeek, with an API key | [A DeepSeek key](https://platform.deepseek.com/api_keys) and credit | Billed per use by DeepSeek. The cheapest |
| Gemini, with an API key | [A Gemini key](https://aistudio.google.com/apikey) | Free within Google's free tier limits for some models, otherwise billed per use by Google. The free limit can be as low as 20 requests a day, and every step he takes is one |

- **Your Claude plan** works through Claude Code, Anthropic's own program, which Jarvis runs in the background with
  its own tools turned off. This is for your personal use: don't share a copy of Jarvis that runs on your plan.
  Jarvis stops Claude Code from updating itself while it runs it, so update it now and then:
  `& "$env:USERPROFILE\.local\bin\claude.exe" update`
- **Privacy on your Claude plan** follows your [Claude privacy setting](https://claude.ai/settings/data-privacy-controls).
  If it allows model training, that covers what Jarvis sends, including screenshots, and Anthropic keeps it for up to
  5 years. If not, it is kept for 30 days.
- **On Gemini's free tier**, Google can use what you send, including screenshots, to improve its products.
  The paid tier doesn't.
- **OpenAI** doesn't train on what is sent through its API unless you allow it, and keeps it for up to 30 days to look for
  abuse. On your ChatGPT plan, your ChatGPT settings count.
- **DeepSeek** keeps what you send, including screenshots, on servers in China. Its privacy policy allows training with it
  unless you opt out. Don't use it with anything private on the screen.
- **A Gemini plan** can't be used: Google doesn't allow other programs to use it. A Gemini key works, also a free one.
- The panel shows how much of your plan's limit is used, or an estimate of the API cost. On an API key, Jarvis also
  pauses to check with you every $1.

## Using it

| Do this | To |
|---|---|
| Say "Jarvis" | Call it, also when it's hidden or another app is in front |
| Just keep talking, after its answer | Go on with the conversation, for 4 seconds. With its voice off, only when it has asked you something |
| "That wasn't me", or "Ignore that" | Make it stop and forget what it just heard, when someone else said it |
| "I'm in public" | With others around: it needs its name every time, doesn't speak, and approvals are by click only. "I'm alone" ends it. Also in the menu, as **Others are around** |
| "Learn my voice" | Make it leave out voices that clearly aren't yours. You read five sentences, and the words light up as it hears them, so take your time. If it ever takes you for someone else, it says so: say it again with "Jarvis", and it counts. "Listen to everyone" or "Forget my voice" undoes it |
| "That will be all" | End everything: it stops what it's saying and doing, and leaves without a reply |
| Read the answer | It leaves by itself when you've had time to read it: 4 seconds for a few words, about 20 for a long paragraph, a minute at most. It stays while the mouse is on it or you're writing something, and a reminder stays until you're back. Click him to see the last answer again |
| "Hide yourself" | Send it out of sight. It keeps working on what it's doing |
| Talk while it speaks | Interrupt it. "Stop" ends what it's doing. After a "right" or "mhm" it carries on. Anything else is your next request |
| "Turn off TTS" or "Mute yourself" | Turn its voice off. It still answers on screen. "Turn your voice back on" undoes it |
| "Turn off", "Quit" or "Shut down" | Close Jarvis completely, microphone included. Open it again with its shortcut. **Quit Jarvis** in the menu does the same |
| "Change my mouse to Flow", "Make my mouse green" | Change the light around the mouse. Settings has the same choice |
| "Don't listen for an hour", in the menu | Turn the microphone off for an hour. **Listen again** ends it sooner |
| The up arrow, in the text field | Bring back what you typed before |
| Ctrl+Space | Open or hide Jarvis. While it's open and working, stop it |
| Ctrl+D | Talk without saying its name, or stop listening |
| Esc twice, or the round button with the square | Stop |
| Esc once, in the text field, when he isn't busy | Close the conversation |
| Move the mouse | Take over. Jarvis waits until you let go |
| Drag the pet or the bar | Put it anywhere |

Say these in your own way: "All right, that'll be all for today, thank you" works too. It acts on them at once if there is
nothing else in the sentence. Otherwise the AI works out what you mean.

### Done at once

These don't go through the AI, so they happen about a third of a second after you've said them, and cost nothing. The whole
sentence must be one of them: "Open Spotify" is, and "Open Spotify and play some jazz" goes to the AI.

| Say | For example |
|---|---|
| Apps, sites and folders | "Open Spotify", "Go to YouTube", "Open my downloads", "Google pancake recipes", "Search YouTube for lofi" |
| Windows (not on a Mac) | "Snap this window to the left", "Maximize this", "Move this to the other screen", "Minimize everything", "Bring everything back" |
| Your day | "Good morning" (the time, the weather and your reminders), "What's the weather?", "Status report" (how the computer is doing) |
| Notes | "Take a note: the plumber comes on Friday", "Read my notes", "Delete my last note", "Bring back that note" |
| Writing | "Take dictation", and then just talk. See below |
| What you copied | "Read what I copied" |
| Sound | "Louder", "Volume to 30", "Mute the sound", "Pause the music", "Next song" |
| Time | "What time is it?", "Set a timer for 10 minutes", "Remind me in an hour to call Sam", "How much time is left?", "Cancel the timer" |
| Pages | "Scroll down", "New tab", "Next tab", "Close this tab", "Go back", "Reload", "Copy that", "Undo" |
| The computer | "Lock the screen", "Take a screenshot" (it goes into Pictures), "How much battery do I have?" |
| Him | "Say that again", "What can you do?", "What are you watching?", "Stop watching my screen" |

Timers ring also after a restart of Jarvis, but only while he runs. In the last hour before one rings, he keeps the computer from
going to sleep by itself. A later one rings when the computer is woken.

**Dictation.** Click where the text should go and say "Jarvis, take dictation". From then on he writes what you say. "New line", "new
paragraph" and "scratch that" do what they say. "Stop dictation", Esc twice, his name, or 45 seconds of quiet end it. Your words are
turned into text on this computer and don't go to the AI. He never presses Enter by itself, which would send a message in many apps, and
doesn't write in command windows.

**The weather** needs your town in Settings. When you ask, its name goes to [Open-Meteo](https://open-meteo.com), a free weather service, and
nothing else about you does. Without a town, nothing is sent, and the AI answers instead.

**While the computer is locked**, he only does harmless things, such as the time, the music and timers. Everything else waits until you
have unlocked it, because anyone could be talking.

### Watching your screen

Tell him what to look out for, and do something else meanwhile:

- "Watch my second screen and tell me when the download is done."
- "Tell me when Sam texts back." For every message, and not only the next one: "Keep watching this chat and tell me what comes in."
- "Watch this chat and suggest replies." He shows a reply with each message, and **sends it only after your yes** to exactly those words. Say no,
  or say what he should write instead. After ten minutes without an answer he drops it.

While he watches, a small lens glows at the pet's side, and it stays awake. The bar leaves the lens in its place when it goes. **"Stop watching"**
ends it, and so does the menu. "Stop" does too, when he isn't doing anything else. "That will be all" and hiding him don't: like a timer, it goes on. Ask
"What are you watching?" to be sure.

- **It costs little.** Your computer compares small pictures by itself every second or two. The AI gets a picture only when something has changed there, and
  a small, cheap model looks first. A page that moves all the time, such as a video, is looked at every minute and a half or less often. On Gemini's
  free tier, each of those looks is one of your requests for the day. With an API key, he stops and tells you when another $1 is used.
- **He sees only what you could see.** The window must be on the screen and not behind another one. A message that pops up counts, also if it goes
  again after a few seconds. While the computer is locked, asleep or its screen is off, he sees nothing. He goes on when you are back.
- **It ends by itself** after three hours, or after as long as you say, up to twelve. He can watch for three things at once. After he has quit, he has forgotten them.
- He can be wrong about what he sees. Don't rely on him for anything that matters a lot.

### Studying

He explains, makes flashcards, quizzes you one question at a time, and goes through practice tests and homework with you, on
your screen too. Try "Quiz me on this page". In a graded or proctored exam he won't answer for you. He'll teach you the topic.

Things to try:

- "What does this error mean?"
- "Open Notepad and write a packing list for a weekend trip."
- "Show me where to change my wallpaper." It circles the place instead of clicking.
- "Remember that my music app is Spotify." It asks you first. You can edit what it remembers in Settings.
- While it's working: "Actually, use Edge instead."

## What to know

- **What it sees.** Jarvis sends a screenshot when you make a request and after each step, not a constant video.
  Nothing is sent while it's idle. Only when you have asked it to watch the screen does it also send pictures of that display, each time something changes there. Anthropic keeps what is sent to Opus 5.6 through the API for 30 days, and Jarvis asks
  Google not to store Gemini conversations. Close anything private first.
- **The microphone is always on** while Jarvis runs, and Windows shows its microphone icon for that. Until it hears its
  name, Jarvis only checks each phrase for "Jarvis" and forgets it. This happens on this PC: no sound is uploaded or
  kept. After its name, your words are sent to the AI as text, like something you typed. It can mistake something else
  for its name now and then; if so, it goes back to waiting by itself. After a request it listens for another second and a
  half, and after a spoken answer or a question of its own for some seconds; then say its name again. It follows the nearest voice, but a TV or people as loud
  as you can still get into your sentence: say "That wasn't me", or Ctrl+D or the microphone button ends it. To turn this off,
  clear **Always listen for "Jarvis"** in Settings, in the panel's menu or on the icon near the clock. The microphone is then on only after you
  click it. Turning speech into text needs a voice model of about 480 MB, which is downloaded once.
- **Your voice.** When Jarvis has learned it, he compares every request with it. This happens on this PC, and he keeps a few
  numbers, not the sound. It isn't a lock: it would rather let someone else through than shut you out, so in a test with made-up
  voices about every second short sentence of a stranger got through. When you open the conversation with a click or the
  shortcut, everything counts, and it learns a little more of your voice from it.
- **Wireless headsets.** Many Bluetooth headsets sound worse while their microphone is on. If yours does, choose another
  microphone in Windows' sound settings, or turn off always listening.
- **Spoken replies.** Off until you say "turn on your voice", or turn on "Read replies out loud" in Settings or the panel's menu. The voice is
  [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), a free AI voice that runs on this PC, so nothing is uploaded and
  there is no limit. It is a 354 MB download, once, and uses about 0.5 GB of memory while it's on. Settings has eight
  voices to choose from. You can talk over it because Windows takes the PC's own sound out of what the microphone hears.
  Where Windows can't do that, Jarvis doesn't listen while it speaks: press Esc twice, Ctrl+Space or the stop button.
- **The light around your mouse** shows while Jarvis works. Its styles are Halo (the normal one), Aura, Comet, Flow, Pulse,
  Moon, Prism, Fire and Storm, each in its own colors or in one you pick. Point at a style in Settings to see it on your mouse.
- **Approvals.** It asks before sending, buying, deleting or installing. The AI decides when to ask, so keep an eye on
  it. Typing into a command window always asks, whatever the AI decides.
- **Screenshots.** The panel doesn't appear in screenshots or screen sharing. That is how Jarvis sees what's behind it.
- **Limits.** It can't control windows that run as administrator, or sign-in and permission prompts.

## Files

| Path | What it is |
|---|---|
| `jarvis/brain.py` | What every AI shares: instructions, tools, approvals, stopping |
| `jarvis/claude_plan.py`, `tool_server.py` | Claude on your plan, through Claude Code |
| `jarvis/claude_api.py`, `gemini.py` | Claude and Gemini with an API key |
| `jarvis/responses_api.py`, `chatgpt.py` | GPT and DeepSeek, and signing in with a ChatGPT plan |
| `jarvis/pet.py`, `animals.py`, `core.py` | The pet, and how the animals and the core are drawn |
| `jarvis/quick.py`, `timers.py` | What is done at once without the AI, and timers |
| `jarvis/watch.py`, `lens.py` | Watching the screen for you, and the sign for it |
| `jarvis/briefing.py`, `card.py` | The status report, the weather and "Good morning", and the card they are shown on |
| `jarvis/notes.py`, `dictation.py` | Your notes, and writing what you say |
| `jarvis/who.py`, `voices.npz` | Telling voices apart |
| `jarvis/desktop.py`, `win.py` | Screenshots, mouse and keyboard |
| `jarvis/voice.py`, `microphone.py` | Hearing its name and turning speech into text |
| `jarvis/speech.py` | Reading replies out loud |
| `jarvis/wording.py` | The commands it understands without the AI, such as "stop" and "that will be all" |
| `jarvis/panel.py`, `overlay.py`, `settings_ui.py` | The conversation (beside the pet, or the bar), the marks on the screen and Settings |
| `jarvis/mouse.py` | The styles for the light around the mouse |
| `jarvis/look.py`, `glass.py`, `light.py`, `reply.py`, `controls.py`, `sheet.py` | What those are drawn with |
| `jarvis/startup.py` | Starting with Windows |
| `jarvis/mac*.py`, `here.py` | The same for a Mac, in place of `win.py`, `microphone.py` and `startup.py` |
| `Start here.txt`, `Set up on Windows.bat`, `Set up on Mac.command` | Setting him up, on each system. Safe to run again |
| `windows/`, `mac/` | What those two use: the setup for Windows, and what `Jarvis.app` is made from |
| `tools/make_zip.py` | Makes `Jarvis.zip`, the one download for both systems, without anything private |
| `check.py`, `Check Jarvis` | Tests everything and writes a report that an AI can repair him with |
| `data/` | Your settings, timers, notes, the voice and an error log. API keys are in Windows Credential Manager, not here |
| `tests/` | `test_*.py` run anywhere; `live_*.py` briefly take over the screen or mouse |

**When something is wrong**, double-click **Check Jarvis**. It takes about a minute, clicks and downloads nothing, and writes
`Jarvis check.md`, without keys, names or anything you said. Then open Codex or Claude Code in this folder and say:
"Read Jarvis check.md and repair what failed."

To set him up again, or after moving this folder, double-click **Set up on Windows** or **Set up on Mac**. It only does what is missing.
Your settings stay. For the Claude plan, also install [Claude Code](https://claude.com/code).

**To give him to another computer**, use **Code > Download ZIP** on his GitHub page, or run `.venv\Scripts\python tools\make_zip.py` here
(on a Mac `.venv/bin/python tools/make_zip.py`), which makes `Jarvis.zip`. Don't zip this folder yourself: your settings are in it.
