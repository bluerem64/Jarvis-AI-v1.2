"""What Jarvis understands by himself, at once and without asking the AI: stop, goodbye, hide, quit and the like.

People wrap these in other words: "All right, that'll be all for today, thank you so much." So a command counts when
everything around it is politeness or small talk. If there is anything else in the sentence, as in "Turn off the
music", the AI reads it, and it can do all of this too.
"""

import re

YES = {"yes", "yes please", "yeah", "yep", "approve", "approved", "go ahead", "yes go ahead", "yes go ahead and do it", "do it", "yes do it",
       "send it", "yes send it", "confirm", "continue", "keep going", "yup", "yes sure", "yes please do", "yes of course",
       "yes absolutely", "sure go ahead", "okay go ahead", "ok go ahead"}
# A yes when it is typed or said with his name. Else it may be for someone else
MAYBE = {"sure", "okay", "ok", "alright", "all right", "of course", "absolutely", "please do", "go for it"}
NO = {"no", "nope", "no thanks", "cancel", "decline", "don't", "do not", "don't do it", "no don't"}
# Said while he talks, these mean "go on"
NODS = YES | {"right", "sure", "okay", "ok", "alright", "all right", "good", "great", "nice", "cool", "wow", "perfect", "exactly",
              "true", "i see", "got it", "really", "interesting", "makes sense", "thanks", "thank you"}
# Said about what he has just said or done, these ask for nothing
REMARKS = {"okay", "ok", "alright", "all right", "right", "good", "great", "nice", "cool", "wow", "perfect", "awesome", "exactly", "true",
           "i see", "oh i see", "got it", "interesting", "makes sense", "good job", "nice one", "well done", "oh", "oh okay", "oh nice"}


def _any(*ways: str) -> str:
    return "(?:" + "|".join(ways) + ")"


AGREEING = _any("yeah", "yes", "yep", "yup", "sure", "right", "fine", "got it", "go ahead(?: and)?")
SMALL_TALK = _any(
    "alright|okay|ok|well|so|and|oh|um|uh|no|nah|nope|now|just|hey|jarvis|please|then|like|maybe|actually|basically|pretty much",
    "thanks|thank you|very much|so much|a lot|again|for (?:that|everything|helping(?: me)?|(?:all )?(?:the|your) (?:help|time))",
    "great|perfect|cool|nice|good|awesome|excellent|wonderful|amazing|(?:sounds|looks) good|well done",
    "(?:good|great|nice|amazing) (?:job|work|stuff|one)|you did (?:great|good|well|amazing)",
    "(?:i )?(?:really )?appreciate (?:it|you|that|(?:the|your) help)|have a (?:good|great|nice) (?:one|day|night|evening|weekend)",
    "sir|man|bro|bruh|dude|buddy|mate|pal|my (?:friend|man)|i (?:think|guess|believe|said)|you know|i mean|kind of|sort of",
    "(?:can|could|would|will) you|you (?:can|may|should)|i (?:want|need) you to|i'd like you to|if you (?:can|could|want)",
    "right now|real quick|quickly|immediately|already|completely|for (?:now|today|tonight|(?:a|one) (?:bit|while|second|sec|minute|moment))",
)

_FOR_NOW = " (?:for|from) (?:now|today|tonight|me|you|the (?:day|night|moment))"
_NEED = r"(?: (?:that )?(?:i|we) (?:need|needed|want|wanted|have|had|got)(?: (?:help with|you for|you to do))?)?"
_FINAL = rf"(?:that|this|it)(?: will|'ll| would|'d| should)(?: probably| just)? be (?:all|it|everything){_NEED}(?:{_FOR_NOW})*"
_THATS = "(?:that's|that is|thats)"
_VOICE = "(?:your |the )?(?:tts|t t s|text to speech|voice|spoken replies)"

# The strongest first: in "Stop, that will be all", he leaves.
COMMANDS = {
    "quit": _any(
        "(?:quit|shut ?down|shut off|turn off|switch off|power (?:off|down))(?: (?:yourself|jarvis|all the way))?",
        "(?:shut|power) (?:yourself|jarvis) (?:off|down)|(?:turn|switch) (?:yourself|jarvis) off|(?:close|exit) (?:yourself|jarvis)",
    ),
    "dismiss": _any(
        _FINAL,
        rf"{_THATS} (?:all|everything){_NEED}(?:{_FOR_NOW})*",
        rf"{_THATS} (?:it|enough)(?:{_FOR_NOW}| thanks| thank you)+",
        "(?:that will|that'll) do(?: it)?",
        "goodbye|bye(?: bye)?|good ?night|(?:i'll |i will )?(?:see|talk to|catch) (?:you|ya)(?: later| soon| tomorrow| around)",
        "(?:you're |you are )?dismissed",
        rf"(?:i'm|i am) (?:done|finished|good|all set)(?: with you|{_FOR_NOW}| thanks| thank you)+",  # alone, it may answer him
        "(?:no|nah|nope)(?: thanks| thank you)? i'm (?:good|all set)",
        rf"(?:we're|we are) (?:done|finished|good|all set)(?: here| with you|{_FOR_NOW})*",
        "nothing (?:else|more)|no (?:more|further|other) questions",
        "(?:i |we )?(?:don't|do not) need (?:anything (?:else|more)|(?:any more|more) help|you(?: anymore| any more| right now| now)?)",
        "(?:you can|you may) (?:go|leave|rest)|go(?: back)? to sleep|stop listening|take a break|leave me alone",
    ),
    "hide": _any(
        "(?:go )?hide(?: yourself| your (?:panel|window))?(?: (?:from|off) my screen)?|go away|get lost|disappear|vanish",
        "get (?:off|out of) (?:my|the) (?:screen|way|face)|minimi[sz]e yourself",
    ),
    "mute": _any(
        f"(?:turn|switch) off {_VOICE}|(?:turn|switch) {_VOICE} off|(?:mute|disable) {_VOICE}|{_VOICE} off",
        "mute(?: yourself)?|go (?:silent|mute)|silent mode|(?:stop|quit) (?:reading|talking|speaking) out loud",
    ),
    "unmute": _any(
        f"(?:turn|switch) (?:back )?on {_VOICE}|(?:turn|switch) {_VOICE} (?:back )?on|(?:unmute|enable) {_VOICE}|{_VOICE} on",
        "unmute(?: yourself)?|(?:start )?(?:talk|talking|speak|speaking) (?:again|out loud)",
    ),
    "stop": _any(
        "stop(?: it| that| this| now| talking| speaking| everything| right there)?|cancel(?: that| it)?|never ?mind|forget (?:about )?it",
        f"(?:be )?quiet|shut up|hush|shush|silence|enough|{_THATS} enough",
    ),
}


def _pattern(name: str) -> re.Pattern:
    """The command, once or more, among small talk and weaker commands."""
    names = list(COMMANDS)
    around = _any(SMALL_TALK, *([] if name == "quit" else [AGREEING]),  # "Yes, shut down" may answer a question about the PC
                  *(COMMANDS[weaker] for weaker in names[names.index(name) + 1:] if (name, weaker) != ("mute", "unmute")))
    return re.compile(rf"(?:{around} )*{COMMANDS[name]}(?: (?:{around}|{COMMANDS[name]}))*")


_PATTERNS = {name: _pattern(name) for name in COMMANDS}
_LEAVING = re.compile(rf"\b{_FINAL}\b")


def plain(text: str) -> str:
    """Lower case, no punctuation, without a leading or trailing 'Jarvis'."""
    words = re.sub(r"[^\w' ]+", " ", text.lower().replace("\u2019", "'")).split()
    while words and words[0] in ("hey", "jarvis"):
        words.pop(0)
    while words and words[-1] == "jarvis":
        words.pop()
    if len(set(words)) == 1:  # "stop stop stop"
        del words[1:]
    return " ".join(words)


def command(text: str) -> str:
    """Which of the COMMANDS this is, if it is nothing else: "" for anything the AI should read."""
    said = plain(text).replace("all right", "alright")  # which also keeps "that will be all right" out
    if len(said) > 200:
        return ""
    name = next((name for name, pattern in _PATTERNS.items() if pattern.fullmatch(said)), "")
    if name in ("quit", "dismiss") and "?" in text and "you" not in said.split():
        return ""  # "That's all?"
    return name


def leaving(text: str) -> bool:
    """Whether this is a goodbye in words that people don't say in passing: "That will be all"."""
    return command(text) == "dismiss" and _LEAVING.search(plain(text)) is not None


_ANSWER = re.compile(r"(?:yes|yeah|yep|yup|no|nope|nah|not|sure|ok|okay|do|don't|wait|hold|instead|actually|rather|use|make|change|put|add|"
                     r"remove|leave|keep|try|pick|choose|write|say|send|only|just|but|first|also|better|skip|go|with|without)\b|.*\binstead\b")


_NOT = re.compile(r"\b(?:no|not|never|don't|doesn't|isn't|wrong|cancel|stop|wait)\b")
_REFUSING = re.compile(r"(?:(?:no|nope|nah|not now|not yet|not today|never ?mind|wait|hold on|(?:please )?(?:stop|cancel|leave)(?: it| that| this)?|"
                       r"(?:please )?don't(?: (?:do )?(?:it|that|this))?|(?:absolutely|definitely|certainly) not|i said|i don't want (?:it|that|this|to)|"
                       r"thanks|thank you|please|okay|ok|well|enough|that's enough|it's fine|(?:maybe )?later)(?: |$))+")


def an_answer(text: str) -> bool:
    """Whether this could be meant for a question of his. While he waits for a yes, people nearby go on talking.

    A few words with a "not" in them always could: to go on after a no would be worse than to stop for nothing."""
    said = plain(text)
    return _ANSWER.match(said) is not None or len(said.split()) <= 6 and _NOT.search(said) is not None


def refusal(text: str) -> bool:
    """Whether this says no and nothing else: "No, don't do that". "No, open my mail" is more than that."""
    said = plain(text)
    return said in NO or len(said.split()) <= 8 and _REFUSING.fullmatch(said) is not None and re.search(
        r"\b(?:no|nope|nah|not|never ?mind|don't|wait|hold|stop|cancel|leave|later|enough)\b", said) is not None


def wants_an_answer(reply: str) -> bool:
    """He has asked or offered something, so that even "great" or "thanks" can mean yes."""
    end = re.split(r"(?<=[.!?])\s+", reply.strip())[-2:]
    return any(re.search(r"\?\W*$|\bif you(?:'d| would)? (?:like|want|prefer)\b|\bsay (?:so|yes|the word)\b", part, re.IGNORECASE) for part in end)
