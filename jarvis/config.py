"""Settings. Preferences live in data/settings.json; API keys do not.

Keys are kept in Windows Credential Manager or the Mac's Keychain (via keyring), so they are never
written to a plain-text file in this folder.
"""

import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import keyring

from .here import here
from .mouse import STYLES
from .pet import FINISHES, OUTFITS, SIZES

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SETTINGS_FILE = DATA / "settings.json"

log = logging.getLogger("jarvis")

# What Jarvis runs on
CONNECTIONS = {
    "claude_plan": "Claude, on my Claude plan",
    "claude_api": "Claude, with an API key",
    "chatgpt_plan": "GPT, on my ChatGPT plan",
    "gpt": "GPT, with an API key",
    "gemini": "Gemini, with an API key",
    "deepseek": "DeepSeek, with an API key",
}
KEY_PROVIDER = {"claude_api": "anthropic", "gpt": "openai", "gemini": "gemini", "deepseek": "deepseek"}  # connection -> whose key it needs
KEY_NAMES = {"anthropic": "Claude", "openai": "OpenAI", "gemini": "Gemini", "deepseek": "DeepSeek"}

# id -> (label, input, output, cache read) in US dollars per million tokens
MODELS = {
    "claude-opus-5-6": ("Opus 5.6 (smartest)", 4.00, 20.00, 0.20),
    "claude-sonnet-5-6": ("Sonnet 5.6 (uses half as much)", 2.00, 10.00, 0.10),
    "claude-haiku-5-5": ("Haiku 5.5 (uses the least)", 0.10, 0.50, 0.01),
}
GEMINI_MODELS = {
    "gemini-helium": ("Gemini Helium (recommended)", 1.50, 7.50, 0.075),
    "gemini-4-carbon": ("Gemini Carbon (smartest, no free tier)", 4.00, 20.00, 0.20),
    "gemini-3.5-flash-lite": ("Gemini 3.5 Flash-Lite (cheapest)", 0.30, 2.50, 0.03),
}
GPT_MODELS = {
    "gpt-6.2-sol": ("GPT-6.2 Sol (recommended)", 2.00, 10.00, 0.10),
    "gpt-6.3-astra": ("GPT-6.3 Astra (smartest)", 8.00, 40.00, 0.40),
    "gpt-6.1-terra": ("GPT-6.1 Terra (quick, good with the screen)", 1.00, 5.00, 0.05),
    "gpt-6-luna": ("GPT-6 Luna (cheapest)", 0.10, 0.50, 0.01),
}
DEEPSEEK_MODELS = {  # the only one that can see the screen. At busy hours it costs twice this
    "deepseek-flash": ("DeepSeek Flash (sees your screen)", 0.15, 0.60, 0.003),
}
SHAPES = {"pet": "Small, beside your work", "bar": "The glass bar"}  # what Jarvis looks like
EFFORTS = {"low": "Quick", "medium": "Balanced", "high": "Careful"}
SPEEDS = {"deliberate": "Deliberate", "balanced": "Balanced", "fast": "Fast"}
VOICE_MODELS = {
    "small.en": "English, accurate (480 MB)",
    "base.en": "English, faster (145 MB)",
    "small": "Any language (480 MB)",
}

SPOKEN_VOICES = {
    "bm_george": "George (British)",
    "bm_fable": "Fable (British)",
    "bm_lewis": "Lewis (British)",
    "bm_daniel": "Daniel (British)",
    "bf_emma": "Emma (British)",
    "am_michael": "Michael (American)",
    "am_fenrir": "Fenrir (American)",
    "af_heart": "Heart (American)",
}


@dataclass
class Settings:
    connection: str = "claude_plan"
    model: str = "claude-opus-5-6"
    gemini_model: str = "gemini-helium"
    gpt_model: str = "gpt-6.2-sol"
    chatgpt_model: str = "gpt-6.2-sol"  # on the plan, OpenAI decides which there are, so any name is allowed
    deepseek_model: str = "deepseek-flash"
    effort: str = "medium"
    action_speed: str = "balanced"
    custom_instructions: str = ""  # also holds what the person approved for Jarvis to remember
    address: str = ""  # what Jarvis calls the person
    town: str = ""  # for the weather. Without one, nothing is asked anywhere
    hotkey: str = here("Ctrl+Space", "Alt+Space")  # the way Qt writes it
    always_listen: bool = True  # wait for the name all the time, also while hidden
    voice_model: str = "small.en"
    speak_replies: bool = False  # turning it on downloads the voice once
    speak_voice: str = "bm_george"
    auto_continue: bool = False  # confirmations proceed by themselves after 5 s
    pause_every_usd: float = 1.0
    text_color: str = "#EAF2F5"
    background_color: str = "#11181D"
    mouse_style: str = "halo"  # the light around the mouse while Jarvis works
    mouse_color: str = ""  # empty for the style's own colours
    shape: str = "pet"
    pet_finish: str = "cream"
    pet_size: str = "medium"
    pet_outfit: str = "collar"
    pet_stays: bool = True  # on the screen while he isn't needed, asleep
    pet_place: list = field(default_factory=list)  # display, and how far across and down it; empty for the usual place
    bar_place: list = field(default_factory=list)
    in_public: bool = False  # others are around: his name every time, no voice, no spoken approvals
    only_owner: bool = False  # nobody else's voice counts, once he has learned the owner's

    @classmethod
    def load(cls) -> "Settings":
        try:
            raw = json.loads(SETTINGS_FILE.read_text("utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError):
            log.exception("Could not read settings; using defaults")
            return cls()
        raw = raw if isinstance(raw, dict) else {}
        known = {f.name for f in fields(cls)}
        usual = cls()
        settings = cls(**{k: v for k, v in raw.items() if k in known and _same_kind(v, getattr(usual, k))})
        for name, allowed in (
            ("connection", CONNECTIONS),
            ("model", MODELS),
            ("gemini_model", GEMINI_MODELS),
            ("gpt_model", GPT_MODELS),
            ("deepseek_model", DEEPSEEK_MODELS),
            ("effort", EFFORTS),
            ("action_speed", SPEEDS),
            ("voice_model", VOICE_MODELS),
            ("speak_voice", SPOKEN_VOICES),
            ("mouse_style", STYLES),
            ("shape", SHAPES),
            ("pet_finish", FINISHES),
            ("pet_size", SIZES),
            ("pet_outfit", OUTFITS),
        ):
            if getattr(settings, name) not in allowed:
                setattr(settings, name, getattr(cls, name))
        animals = {"midnight": "onyx", "pearl": "cream", "mark": "ember", "glass": "snow", "rose": "blush"}
        if "in_public" not in raw and raw.get("pet_finish") in animals:  # from before there were animals, when he was a robot
            settings.pet_finish, settings.shape = animals[settings.pet_finish], "pet"  # shown once, also to who has the bar
        for name in ("pet_place", "bar_place"):
            place = getattr(settings, name)
            if not (isinstance(place, list) and len(place) == 3 and all(isinstance(at, (int, float)) for at in place[1:])):
                setattr(settings, name, [])
        return settings

    def save(self) -> None:
        DATA.mkdir(exist_ok=True)
        fresh = SETTINGS_FILE.with_suffix(".new")  # in one go: a crash halfway must not lose the settings
        fresh.write_text(json.dumps(asdict(self), indent=2), "utf-8")
        fresh.replace(SETTINGS_FILE)


def _same_kind(value: object, usual: object) -> bool:
    if isinstance(usual, bool) or isinstance(value, bool):
        return isinstance(usual, bool) and isinstance(value, bool)
    return isinstance(value, (int, float) if isinstance(usual, float) else type(usual))


# One entry per provider, so the keys sit side by side.
def get_api_key(provider: str) -> str:
    saved = keyring.get_password("Jarvis", f"{provider}_api_key")
    return _clean(saved or os.environ.get(f"{provider.upper()}_API_KEY", ""))


def _clean(key: str) -> str:
    """Without the spaces, line breaks and invisible signs that come along when a key is copied."""
    return "".join(letter for letter in key if "!" <= letter <= "~")


def set_api_key(key: str, provider: str) -> None:
    keyring.set_password("Jarvis", f"{provider}_api_key", _clean(key))
