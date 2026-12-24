"""What Jarvis does at once, without asking the AI: open an app, change the volume, tell the time, set a timer and the like.

Only when the whole sentence is one of these. "Open Spotify" is; "open Spotify and play some jazz" goes to the AI. Nothing
here sends or types text, or deletes anything but his own notes, which can be brought back. Keys are never pressed in a command
window: there the AI takes over, which asks first. Dictation (dictation.py) is begun here, and only ever adds text.
"""

import random
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import quote_plus

from . import win
from .desktop import ActionError, Desktop
from .here import MAC, here
from .wording import plain

SITES = {
    "youtube": "youtube.com", "google": "google.com", "gmail": "mail.google.com", "google docs": "docs.google.com",
    "google drive": "drive.google.com", "google calendar": "calendar.google.com", "google maps": "maps.google.com",
    "google classroom": "classroom.google.com", "reddit": "reddit.com", "github": "github.com", "netflix": "netflix.com",
    "amazon": "amazon.com", "wikipedia": "wikipedia.org", "twitter": "x.com", "instagram": "instagram.com",
    "facebook": "facebook.com", "tiktok": "tiktok.com", "twitch": "twitch.tv", "linkedin": "linkedin.com",
    "chatgpt": "chatgpt.com", "claude": "claude.ai", "canvas": "canvas.instructure.com", "quizlet": "quizlet.com",
}
SEARCHES = {"google": "https://www.google.com/search?q=", "youtube": "https://www.youtube.com/results?search_query=",
            "wikipedia": "https://en.wikipedia.org/w/index.php?search=", "amazon": "https://www.amazon.com/s?k="}
FOLDERS = {f"{name.lower()} folder": name for name in ("Downloads", "Documents", "Pictures", "Desktop")}
WEARS = {"scarf": "scarf", "bow": "bow", "ribbon": "bow", "headphones": "headphones", "headset": "headphones", "collar": "collar"}
ANIMALS = {"kitten": "cream", "cat": "cream", "black cat": "onyx", "black kitten": "onyx", "fox": "ember", "arctic fox": "snow",
           "white fox": "snow", "bunny": "blush", "rabbit": "blush", "panda": "bamboo", "robot": "midnight",
           "core": "core", "orb": "core", "hologram": "core", "golden core": "core", "arc reactor": "arc", "reactor": "arc", "blue core": "arc",
           "blue orb": "arc", "white core": "ivory", "white orb": "ivory"}
_CMD = here("ctrl", "cmd")
KEYS = {  # what is said: the keys, and what he answers
    r"(?:open )?(?:a )?new tab": (f"{_CMD}+t", "New tab."),
    r"(?:go to |switch to )?(?:the )?next tab": ("ctrl+Tab", "Next tab."),
    r"(?:go to |switch to )?(?:the )?previous tab": ("ctrl+shift+Tab", "The tab before."),
    r"(?:open )?(?:a )?new window": (f"{_CMD}+n", "New window."),
    r"close (?:this|the|that) tab": (f"{_CMD}+w", "Closed the tab."),
    r"(?:reopen|bring back) (?:the |that |my )?(?:last |closed )?tab": (f"{_CMD}+shift+t", "It's back."),
    r"(?:refresh|reload)(?: (?:this|the|that|it))?(?: page| tab)?": (f"{_CMD}+r", "Reloaded."),
    r"go back(?: (?:a|one) page)?": (here("alt+Left", "cmd+["), "Back."),
    r"go forward(?: (?:a|one) page)?": (here("alt+Right", "cmd+]"), "Forward."),
    r"undo(?: (?:that|this|it))?": (f"{_CMD}+z", "Undone."),
    r"redo(?: (?:that|this|it))?": (here("ctrl+y", "cmd+shift+z"), "Done again."),
    r"copy(?: (?:that|this|it))?": (f"{_CMD}+c", "Copied."),
    r"select (?:all|everything)": (f"{_CMD}+a", "Selected."),
    r"zoom in": (f"{_CMD}+=", "Closer."),
    r"zoom out": (f"{_CMD}+-", "Farther out."),
    r"(?:go )?(?:to )?full ?screen|exit full ?screen|leave full ?screen": (here("F11", "ctrl+cmd+f"), "Done."),
    **here({}, {r"minimi[sz]e (?:this|the|that)(?: window)?": ("cmd+m", "Out of the way.")}),  # on Windows, see WINDOWS
    r"scroll (?:all the way )?(?:to the )?top|go to the top": (here("ctrl+Home", "cmd+Up"), "At the top."),
    r"scroll (?:all the way )?(?:to the )?bottom|go to the (?:bottom|end)": (here("ctrl+End", "cmd+Down"), "At the end."),
}
_ALL = r"(?:everything|all(?: of)?(?: (?:the|my))?(?: open)? windows|every window)"
WINDOWS = {  # what is said: what happens to the window, and what he answers. The AI does it on a Mac
    r"minimi[sz]e (?:this|the|that|my)(?: window| app)?": ("minimize", "Out of the way."),
    r"maximi[sz]e (?:this|the|that|my)(?: window| app)?": ("maximize", "As large as it gets."),
    r"(?:restore|unmaximi[sz]e) (?:this|the|that) window": ("restore", "Back to its size."),
    r"(?:snap|put|move) (?:this|the|that)(?: window)? (?:to|on) the left(?: side| half)?(?: of the screen)?": ("left", "On the left."),
    r"(?:snap|put|move) (?:this|the|that)(?: window)? (?:to|on) the right(?: side| half)?(?: of the screen)?": ("right", "On the right."),
    r"(?:move|put|send|throw) (?:this|the|that)(?: window| app)? (?:over )?(?:to|on|onto) (?:the |my )?(?:other|next|second) "
    r"(?:screen|monitor|display)": ("over", "It's on the other screen."),
    rf"(?:minimi[sz]e|clear away) {_ALL}": ("all away", "All out of the way."),
    rf"(?:bring|put) {_ALL} back|bring back {_ALL}|restore all(?: of)?(?: (?:the|my))? windows": ("all back", "Everything is back."),
}
NUMBERS = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
    "nineteen".split())} | {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90, "a": 1, "an": 1,
                            "a couple of": 2, "twenty five": 25, "forty five": 45}
_NUMBER = r"(\d+(?:\.\d+)?|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + ")"
_LENGTH = rf"(?:{_NUMBER} (hours?|minutes?|mins?|seconds?|secs?)|(half an hour)|(an hour and a half))"
_POLITE = re.compile(r"^(?:(?:please|okay|ok|alright|so|now|just|and|then|(?:can|could|would|will) you|i (?:want|need) you to|go ahead and) )+"
                     r"|(?: (?:please|thanks|thank you|for me|right now|now|real quick|quickly))+$")


@dataclass
class Order:
    kind: str
    value: object = None


def _seconds(match: re.Match, first: int = 1) -> float:
    number, unit, half, more = match.group(first, first + 1, first + 2, first + 3)
    if half or more:
        return 1800 if half else 5400
    amount = float(NUMBERS.get(number, 0) or (number if number[0].isdigit() else 0))
    return amount * (3600 if unit.startswith("hour") else 60 if unit.startswith("min") else 1)


def _one_length(said: str) -> str:
    """"1 hour and 30 minutes" becomes "90 minutes", and "two and a half minutes" "2.5 minutes"."""
    def value(number: str) -> float:
        return float(NUMBERS.get(number, 0) or (number if number[0].isdigit() else 0))
    said = re.sub(rf"\b{_NUMBER} and a half (hour|minute)s?\b", lambda m: f"{value(m[1]) + 0.5:g} {m[2]}s", said)
    said = re.sub(rf"\b{_NUMBER} (hour|minute)s? and a half\b", lambda m: f"{value(m[1]) + 0.5:g} {m[2]}s", said)
    said = re.sub(rf"\b{_NUMBER} hours? (?:and )?{_NUMBER} (?:minutes?|mins?)\b", lambda m: f"{value(m[1]) * 60 + value(m[2]):g} minutes", said)
    return re.sub(rf"\b{_NUMBER} minutes? (?:and )?{_NUMBER} (?:seconds?|secs?)\b", lambda m: f"{value(m[1]) * 60 + value(m[2]):g} seconds", said)


def spoken(seconds: float) -> str:
    """'1 hour and 30 minutes'"""
    seconds = round(seconds)
    parts = [(seconds // 3600, "hour"), (seconds % 3600 // 60, "minute"), (seconds % 60, "second")]
    words = [f"{n} {name}{'' if n == 1 else 's'}" for n, name in parts if n]
    return " and ".join(words[:2]) or "0 seconds"


def _as_said(words: str, text: str) -> str:
    """The same words with the capitals and signs they had: 'c tutorial' was 'C++ tutorial'."""
    first, last = re.escape(words.split()[0]), re.escape(words.split()[-1])
    for start in reversed(list(re.finditer(rf"\b{first}\b", text, re.IGNORECASE))):
        rest = text[start.start():]
        if plain(rest).startswith(words):
            found = re.match(rf"{first}\b.*\b{last}\b\S*" if " " in words else rf"{first}\b\S*", rest, re.IGNORECASE)
            return found[0].rstrip(".!?,") if found else words
    return words


def _search(where: str, words: str, text: str) -> Order | None:
    """Unless it points at something ("google that") or goes on ("... and tell me what you find")."""
    if re.search(rf"\b{where}[.-]\S", text, re.IGNORECASE):  # youtube.com is an address
        return None
    if words.split()[0] in ("it", "this", "that", "them", "these", "those", "him", "her", "what's", "whatever") and len(words.split()) < 3 \
            or re.search(r" and (?:then |also )?(?:tell|play|open|show|find|read|give|write|send|copy|click|make|save|let|put|summari[sz]e) ", words + " "):
        return None
    return Order("search", (where, _as_said(words, text)))


def understand(text: str, find_app: Callable[[str], str | None]) -> Order | None:
    """What to do, if the sentence is only that. `find_app` gives the installed app that is called exactly this."""
    if len(text) > 160:
        return None
    said = plain(text)
    if re.fullmatch(r"(?:(?:great|perfect|awesome|nice|cool|okay|ok|alright|all right|got it|good job|well done) )?(?:thanks|thank you)"
                    r"(?: (?:so much|very much|a lot|again|for that|for (?:your|the) help|for helping(?: me)?))*", said):
        return Order("thanks")
    while (shorter := _POLITE.sub("", said).strip()) != said:
        said = shorter
    said = _one_length(said)
    whole = lambda pattern: re.fullmatch(pattern, said)

    if whole(r"what time is it|what(?:'s| is) the time|(?:tell me )?the time|time"):
        return Order("time")
    if whole(r"what(?:'s| is) (?:the date|today's date)(?: today)?|what (?:day|date) is (?:it|today)(?: today)?|what's today"):
        return Order("date")
    if whole(r"(?:how much|what's my|what is my|how's my|how is my) battery(?: (?:level|do i have|is left|left|have i got|percentage|doing|at))*"):
        return Order("battery")

    if match := whole(r"(?:open(?: up)?|pull up|bring up|launch|start(?: up)?|go to|take me to|show me) (the |my |this |that )?(.+?)(?: app| website)?"):
        name, app = match[2], None if said.startswith(("go to", "take", "show")) else find_app(match[2])
        if app and (not match[1] or app.lower() == name):  # "open the book" isn't about Font Book
            return Order("app", app)
        if (place := re.sub(r"^(downloads|documents|pictures)$", r"\1 folder", name)) in FOLDERS:
            return Order("folder", FOLDERS[place])
        name = re.sub(r"(?<=\w) (?:dot )?com$", "", name)  # "Reddit, com" is how it is written down at times
        if name in SITES:
            return Order("site", (name, SITES[name]))
        address = text.lower().rstrip(" .!?").split()[-1]
        if re.fullmatch(r"(?:[a-z0-9-]+\.)+(?:com|org|net|edu|gov|io|ai|dev|app|tv|co|uk|de|ca|au)", address) \
                and len(name.split()) == len(re.split(r"[.-]", address)):
            return Order("site", (address, address))
    if match := (whole(r"(google|youtube) (.+)") or whole(r"search (google|youtube|wikipedia|amazon) for (.+)")):
        if match[2].split()[0] not in ("is", "and", "drive", "docs", "maps", "calendar", "classroom", "video", "videos"):
            return _search(match[1], match[2], text)
    if match := (whole(r"(?:search(?: for)?|look up|find) (.+) on (google|youtube|wikipedia|amazon)")
                 or whole(r"search the (?:web|internet) for (.+)")):
        return _search(match[2] if match.lastindex == 2 else "google", match[1], text)

    if match := whole(r"(?:(?:set|turn|put|change) )?(?:the |my )?(?:volume|sound)(?: (?:to|at))? (\d{1,3})(?: percent)?"):
        return Order("volume", min(100, int(match[1]))) if int(match[1]) <= 100 else None
    if whole(r"(?:turn (?:it|(?:the |my )?(?:volume|sound|music)) up|turn up (?:the |my )?(?:volume|sound|music)|(?:the )?volume up"
             r"|(?:make it )?louder|raise the volume)(?: (?:a (?:bit|little)|more|some more))*"):
        return Order("louder", 12)
    if whole(r"(?:turn (?:it|(?:the |my )?(?:volume|sound|music)) down|turn down (?:the |my )?(?:volume|sound|music)|(?:the )?volume down"
             r"|(?:make it )?quieter|lower the volume)(?: (?:a (?:bit|little)|more|some more))*"):
        return Order("louder", -12)
    if whole(r"(?:max|full|maximum) volume|(?:turn )?(?:the )?volume (?:all the way up|to the max|to max)"):
        return Order("volume", 100)
    if whole(rf"(?:mute|silence) (?:the |my )?(?:sound|volume|audio|computer|{here('pc', 'mac')})|turn off (?:the |my )?(?:sound|volume|audio)"):
        return Order("silent", True)
    if whole(rf"unmute (?:the |my )?(?:sound|volume|audio|computer|{here('pc', 'mac')})|turn on (?:the |my )?(?:sound|volume|audio)"):
        return Order("silent", False)
    if whole(r"(?:pause|resume|unpause|play)(?: (?:the |this |my )?(?:music|song|video|it|playback))?|stop the (?:music|song|video)|paws"):
        return Order("media", "play")
    if whole(r"(?:next|skip)(?: (?:the |this |that )?(?:song|track|one|video))?|play the next (?:song|one|track)"):
        return Order("media", "next")
    if whole(r"(?:previous|last) (?:song|track)|go back a (?:song|track)|play (?:that|the (?:last|previous) (?:one|song|track))(?: again)?"):
        return Order("media", "previous")

    if match := whole(r"(?:set|start|give me|make) (?:a |an |me a )?(?:timer (?:for|of) )?" + _LENGTH + r"(?: timer)?"):
        if "timer" in said and _seconds(match):
            return Order("timer", (_seconds(match), ""))
    if match := whole(r"timer (?:for )?" + _LENGTH):
        return Order("timer", (_seconds(match), "")) if _seconds(match) else None
    if match := whole(r"remind me in " + _LENGTH + r"(?: (?:to|that|about) (.+))?"):
        return Order("timer", (_seconds(match), _yours(_as_said(match[5], text) if match[5] else ""))) if _seconds(match) else None
    if match := whole(r"remind me (?:to|about|that) (.+) in " + _LENGTH):
        return Order("timer", (_seconds(match, 2), _yours(_as_said(match[1], text)))) if _seconds(match, 2) else None
    if whole(r"(?:cancel|stop|delete|remove|clear) (?:the|my|all|that|every)(?: of)?(?: my| the)? (?:timers?|reminders?|alarms?)"):
        return Order("no timers")
    if whole(r"how (?:much|long)(?: time)?(?: is)?(?: left| to go| remaining)(?: on (?:the|my) timer)?|(?:check|how's) (?:the|my) timer"):
        return Order("timers")

    if whole(r"(?:you can |you may |just )?(?:stop|quit|end|cancel) (?:(?:the )?(?:screen )?watch(?:ing)?|monitoring|keeping (?:an eye|watch)(?: on)?)"
             r"(?: (?:it|this|that|everything|(?:(?:my|the|this|that|both|all) )?(?:(?:second|other|first|main|left|right) )?(?:screen|display|monitor)s?))?"
             r"(?: any ?more)?"):
        return Order("no watch")
    if whole(r"(?:what are you|are you(?: still)?) (?:watching|monitoring)(?: for)?"
             r"(?: (?:it|(?:my |the )?(?:(?:second|other) )?(?:screen|display|monitor)))?(?: for)?"):
        return Order("watching")

    if match := whole(r"scroll (up|down)(?: (a (?:bit|little)|a lot|more))?|page (up|down)"):
        return Order("scroll", (match[1] or match[3], {"a bit": 3, "a little": 3, "a lot": 20}.get(match[2], 8)))
    if not MAC:
        for pattern, (what, answer) in WINDOWS.items():
            if whole(pattern) and (what not in ("left", "right") or "window" in said or said.startswith("snap")):
                return Order("window", (what, answer))
    if whole(rf"lock (?:the |my |this )?(?:computer|screen|laptop|{here('pc', 'mac')}|it)"):
        return Order("lock")
    if whole(r"(?:take|grab|get) (?:a |me a )?(?:screenshot|screen shot)(?: of (?:this|my screen|the screen))?|screenshot"):
        return Order("picture")
    if whole(r"(?:(?:give me|run|show me) )?(?:a |the |your )?(?:full )?(?:status report|(?:system|systems) (?:status|check|report)|diagnostics?)"
             rf"|how(?:'s| is) (?:the|my) (?:computer|system|laptop|{here('pc', 'mac')})(?: doing| running| holding up)?"):
        return Order("status")
    if whole(r"good (?:morning|afternoon|evening)|(?:(?:give|read) me )?(?:my |the |a )?(?:(?:morning|daily) )?briefing|brief me"):
        return Order("briefing")
    if whole(r"(?:what's|what is|how's|how is) the weather(?: (?:like|today|outside))*|(?:is it going to|will it) rain(?: today)?"):
        return Order("weather")
    if whole(r"(?:(?:take|start|begin)(?: a| the| some)? )?dictation|(?:start|begin) dictating|(?:type|write)(?: down)? what i say"):
        return Order("dictate")
    if whole(r"what can you do|what (?:else )?can i (?:say|ask)(?: you)?|show me what you can do|what are you able to do"):
        return Order("help")
    if whole(r"read (?:me )?(?:what i(?: just|'ve(?: just)?)? copied|(?:my |the )?clipboard)(?: (?:to me|out loud|aloud))*"
             r"|what did i (?:just )?copy|what(?:'s| is) (?:on|in) (?:my|the) clipboard"):
        return Order("clipboard")
    if whole(r"(?:read|show|tell|give)(?: me)? my notes|what(?:'s| is| are)(?: in)? my notes|do i have (?:any )?notes|what did i note(?: down)?"):
        return Order("notes")
    if match := whole(r"(?:delete|remove|erase) (?:(?:my|the|that) )?(?:(?:last )?note|note (?:number )?(\d+|" + "|".join(NUMBERS) + r"))"):
        number = match[1]
        return Order("no note", 0 if not number else NUMBERS.get(number) or int(number) if number in NUMBERS or number.isdigit() else 0)
    if whole(r"(?:bring back|restore|undelete) (?:my |the |that )?(?:last |deleted )?note"):
        return Order("note back")
    if match := whole(r"(?:take|make|add|(?:write|jot) down)(?: me)?(?: down)? a (?:quick |new )?note(?: (?:that|saying))?(?: (.+))?"
                      r"|(?:a )?note to self(?: (.+))?"):
        words = match[1] or match[2] or ""
        if words.startswith("to ") and not match[2]:  # "Make a note to call Sam", but not "Add a note to the slides" or "Make a note to Sam"
            words = words[3:]
            if said.startswith("add") or re.match(r"(?:my|the|your|our|his|her|him|them|a|an|this|that|everyone|mom|dad|mr|mrs|ms|dr)\b", words) or (
                    _as_said(words, text)[:1].isupper()):
                return None
        if words and (re.match(r"(?:of|about|on|in|from|for|with|this|these|those|what|here|it)\b", words) or re.search(
                r"\b(?:in|into|to) (?:my |the |a )?(?:\w+ )?(?:notepad|notes|word|onenote|notion|obsidian|docs?|document|file)$", words)):
            return None  # "Make a note of what's on this page", "Add a note in Word"
        return Order("note", _as_said(words, text) if words else "")
    if whole(r"(?:say|repeat) (?:that|it)(?: (?:again|one more time))?|read (?:that|it) again|repeat|what did you (?:just )?say|come again"):
        return Order("again")
    if whole(r"(?:ignore|forget|disregard) (?:that|what (?:he|she|they) (?:just )?said)|(?:that|it) wasn't (?:me|for you)"
             r"|that was(?:n't me| not me| someone else)|i wasn't talking to you|(?:i'm |i was )not talking to you|not you"):
        return Order("not me")
    if whole(r"(?:i'm|i am|we're|we are) in public|(?:there are|there's) (?:other )?(?:people|others|someone) (?:around|here|near ?by)"
             r"|(?:others|people) are (?:around|here|near ?by)|(?:turn on )?public mode(?: on)?"):
        return Order("public", True)
    if whole(r"(?:i'm|i am) (?:alone|home|by myself)(?: again| now)?|(?:turn off |leave |stop )public mode|public mode off"):
        return Order("public", False)
    if match := whole(rf"(?:put on|wear|try on|change into) (?:your |the |a |some )?(?:\w+ )?({'|'.join(WEARS)})"):
        return Order("looks", {"outfit": WEARS[match[1]]})
    if whole(rf"take off (?:your |the )?(?:\w+ )?(?:{'|'.join(WEARS)})"):
        return Order("looks", {"outfit": "collar"})
    if match := whole(rf"(?:be|become|turn into|change (?:in)?to|switch to) (?:a |an |the )({'|'.join(ANIMALS)})"):
        return Order("looks", {"finish": ANIMALS[match[1]]})
    if whole(r"(?:just )?be yourself(?: again)?|(?:change|go|turn) back (?:in)?to yourself|look like (?:yourself|in the (?:films|movies))"):
        return Order("looks", {"finish": "core"})
    if whole(r"(?:learn|remember|recogni[sz]e) my voice(?: again)?"):
        return Order("learn")
    if whole(r"(?:only|just) listen to (?:me|my voice)|listen (?:only|just) to (?:me|my voice)|ignore (?:other|everyone else's) voices"):
        return Order("only me", True)
    if whole(r"listen to (?:everyone|everybody|anyone|others)(?: too| again)?"):
        return Order("only me", False)
    if whole(r"forget my voice"):
        return Order("forget voice")
    for pattern, (keys, answer) in KEYS.items():
        if whole(pattern):
            return Order("keys", (keys, answer))
    return None


def complete(text: str, find_app: Callable[[str], str | None]) -> bool:
    """Nothing is missing, so there is no need to wait whether more is said.

    What to search, remember or play may still come, and so may the minutes after an hour, and a request after a thank you.
    """
    order, said = understand(text, find_app), plain(text)
    return order is not None and order.kind not in ("search", "thanks", "note", "briefing") and "remind" not in said and not re.search(r"\b(?:hours?|play)$", said)


def _yours(words: str) -> str:
    """'call my mom' becomes 'call your mom', as he would say it."""
    turn = {"my": "your", "me": "you", "i": "you", "i'm": "you're", "myself": "yourself", "mine": "yours"}
    return " ".join(turn.get(word.lower(), word) for word in words.split())


APP = {"looks", "timer", "timers", "no timers", "again", "not me", "public", "learn", "only me", "forget voice", "status", "briefing", "weather",
       "dictate", "help", "clipboard", "note", "notes", "no note", "note back", "watching", "no watch"}  # the app does these itself
WHILE_LOCKED = {"thanks", "time", "date", "battery", "volume", "louder", "silent", "media", "timer"}  # anyone could be asking
ANYTIME = {"thanks", "time", "date", "battery", "volume", "louder", "silent", "media"}  # also while he is working on something
ANSWERS = {"thanks", "time", "date", "battery"}  # worth saying out loud. For the rest, the person sees or hears that it happened


HELP = """Ask me about anything on your screen, or tell me what to do. These I do at once:

- “Open Spotify”, “Go to YouTube”, “Google pancake recipes”
- “Volume to 30”, “Pause the music”, “Next song”
- “Set a timer for ten minutes”, “Remind me in an hour to call Sam”
- “Take a note”, “Read my notes”, “Take dictation”
- “What are you watching?”, “Stop watching my screen”
- “Good morning”, “Status report”
""" + here('- “Snap this window to the left”, “Minimize everything”\n', "") + """- “Be the core”, “Be a fox”

Ask me to watch your screen, and I'll tell you when something happens there. “Stop” stops me, and “That will be all” sends me away."""


class NotNow(Exception):
    """Better left to the AI."""


def do(order: Order, desktop: Desktop) -> str:
    """Does it, and gives back what he says. Runs in a thread of its own."""
    kind, value = order.kind, order.value
    now = datetime.now()
    if kind == "thanks":
        return random.choice(("You're welcome.", "Any time.", "My pleasure."))
    if kind == "time":
        return f"It's {now.strftime('%I:%M %p').lstrip('0')}."
    if kind == "date":
        return f"It's {now:%A}, {now:%B} {now.day}."
    if kind == "battery":
        percent, plugged = win.battery()
        if percent is None:
            return "This computer has no battery."
        return f"{percent} percent" + (", and it's plugged in." if plugged else ", on battery.")
    if kind == "volume":
        win.set_volume(value)
        return f"Volume at {value} percent." if value else "Silent."
    if kind == "louder":
        level = win.change_volume(value)
        return "Louder." if value > 0 and level is None else "Quieter." if level is None else f"Volume at {level} percent."
    if kind == "silent":
        win.silence(value)
        return "The sound is off." if value else "The sound is on."
    if kind == "media":
        win.media_key(value)
        return {"play": "Done.", "next": "Next one.", "previous": "Going back."}[value]
    if kind == "lock":
        win.lock_screen()
        return "Locked."

    desktop.begin()
    if kind == "app":
        desktop.open_app(value, wait=0)
        return f"Opening {value}."
    if kind == "folder":
        desktop.open_folder(value)
        return f"Opening {value}."
    if kind == "site":
        desktop.open_url(value[1], wait=0)
        return f"Opening {value[0]}."
    if kind == "search":
        desktop.open_url(SEARCHES[value[0]] + quote_plus(value[1]), wait=0)
        return f"Searching {value[0].capitalize()} for “{value[1]}”."
    if kind == "picture":
        return f"It's in your Pictures folder: “{desktop.save_picture()}”."
    if kind == "window":
        what, answer = value
        if what.startswith("all"):
            win.all_windows(what == "all away")
            return answer
        hwnd = desktop._target_window()
        if not hwnd or win.window_class(hwnd) in win.DESKTOP:
            raise NotNow  # there is none
        if what == "over" and len(win.monitors()) < 2:
            return "There is only one screen."
        win.arrange_window(hwnd, what)
        return answer
    if desktop.is_risky_input():
        raise NotNow
    desktop.before_batch()
    if kind == "scroll":
        for _ in range(value[1]):  # where the mouse is, as with one's own hand
            win.wheel(1 if value[0] == "up" else -1)
            desktop.sleep(0.015)
        return f"Scrolled {value[0]}."
    if kind == "keys":
        desktop.act("key", {"text": value[0]})
        return value[1]
    raise ActionError(f"There is no quick way to {kind}")


def ends_at(seconds: float) -> str:
    return (datetime.now() + timedelta(seconds=seconds)).strftime("%I:%M %p").lstrip("0")
