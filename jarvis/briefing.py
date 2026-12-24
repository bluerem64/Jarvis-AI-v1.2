"""How the computer is doing, and what there is to say in the morning.

Jarvis says a sentence or two, and the numbers are on the card (card.py). It takes a moment, so it runs in a thread of its own.
The weather comes from open-meteo.com, which needs no key. Only the name of the town goes there, and only if one is in Settings.
"""

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from . import win
from .here import here

log = logging.getLogger("jarvis")

HIGH_LOAD, HIGH_MEMORY, HIGH_DISK, LOW_BATTERY = 88, 88, 90, 20  # percent. Beyond that he mentions it
LONG_RUNNING = 14 * 24 * 3600  # seconds since the computer was started
GB = 2 ** 30
DISK_GB = here(2 ** 30, 10 ** 9)  # as the system itself counts
PC = here("PC", "Mac")
WEATHER_SECONDS = 5  # to wait for it
SKIES = {  # the numbers weather services use, up to the next: how it is said, and how it is written
    0: ("and clear", "Clear"), 1: ("and mostly clear", "Mostly clear"), 2: ("with scattered clouds", "Scattered clouds"),
    3: ("and overcast", "Overcast"), 45: ("with fog", "Fog"), 51: ("with drizzle", "Drizzle"), 61: ("with rain", "Rain"),
    66: ("with freezing rain", "Freezing rain"), 71: ("with snow", "Snow"), 80: ("with showers", "Showers"),
    85: ("with snow showers", "Snow showers"), 95: ("with thunderstorms", "Thunderstorms"),
}


@dataclass(frozen=True)
class Row:
    name: str
    value: str
    share: float  # of the line under it, from 0 to 1
    alarm: str = ""  # "High" or the like, when it needs attention


@dataclass(frozen=True)
class Report:
    words: str
    title: str = ""  # large, at the left, and at the right
    under: str = ""
    right: str = ""
    right_under: str = ""
    rows: tuple[Row, ...] = ()


@dataclass(frozen=True)
class Weather:
    town: str
    degrees: int
    most: int
    rain: int  # the chance of it today, in percent
    sky: int

    def words(self) -> str:
        said = f"The weather in {self.town} is {self.degrees} degrees {_sky(self.sky)[0]}."
        more = [f"it goes up to {self.most}"] if self.most > self.degrees else []
        if self.rain >= 40 and self.sky < 51:
            more.append(f"the chance of rain is {self.rain} percent")
        return said + (f" Today {' and '.join(more)}." if more else "")


def _sky(number: int) -> tuple[str, str]:
    return SKIES[max(code for code in SKIES if code <= max(0, number))]


def clock(now: datetime) -> str:
    return now.strftime("%I:%M %p").lstrip("0")


def measure() -> tuple[tuple[Row, ...], list[str]]:
    """Rows for the card, and a sentence for each thing that is wrong. What can't be found out is left out."""
    rows, trouble = [], []

    def processor() -> None:
        load = win.processor_load()
        rows.append(Row("Processor", f"{load:.0f} %", load / 100, "High" if load > HIGH_LOAD else ""))
        if load > HIGH_LOAD:
            trouble.append(f"The processor is at {load:.0f} percent.")

    def memory() -> None:
        used, total = win.memory()
        rows.append(Row("Memory", f"{used:.0f} % of {total / GB:.0f} GB", used / 100, "High" if used > HIGH_MEMORY else ""))
        if used > HIGH_MEMORY:
            most = next(iter(win.heaviest(1)), None)
            trouble.append(f"The memory is {used:.0f} percent full." + (
                f" {most[0].capitalize()} takes the most of it, {most[1] / GB:.1f} GB." if most else ""))

    def disk() -> None:
        usage = shutil.disk_usage(Path.home().anchor)
        used, free = 100 * (1 - usage.free / usage.total), usage.free / DISK_GB
        rows.append(Row("Disk", f"{free:.0f} GB free", used / 100, "Nearly full" if used > HIGH_DISK else ""))
        if used > HIGH_DISK:
            trouble.append(f"The disk is nearly full, with {free:.0f} GB left.")

    def battery() -> None:
        percent, plugged = win.battery()
        if percent is not None:
            low = percent < LOW_BATTERY and not plugged
            rows.append(Row("Battery", f"{percent} %" + (", plugged in" if plugged else ""), percent / 100, "Low" if low else ""))
            if low:
                trouble.append(f"The battery is down to {percent} percent.")

    def network() -> None:
        there = win.online()
        rows.append(Row("Network", "Online" if there else "Offline", float(there), "" if there else "No connection"))
        if not there:
            trouble.append("There is no internet connection.")

    for ask in (processor, memory, disk, battery, network):
        try:
            ask()
        except Exception as err:  # one of them is no reason to say nothing about the others
            log.info("Could not find out about the %s: %s", ask.__name__, type(err).__name__)
    return tuple(rows), trouble


def status() -> Report:
    """"Status report"."""
    rows, trouble = measure()
    words = " ".join(trouble) or "All systems are running normally."
    try:
        days = win.running_for() / 86400
        if days * 86400 > LONG_RUNNING:
            words += f" The {PC} has been on for {days:.0f} days, so a restart would do it good."
    except Exception as err:
        log.info("Could not find out how long it is running: %s", type(err).__name__)
    return _with_clock(Report(words, rows=rows))


def _with_clock(report: Report) -> Report:
    now = datetime.now()
    return replace(report, title=clock(now), under=f"{now:%A}, {now:%B} {now.day}")


def greeting(address: str = "") -> str:
    hour = datetime.now().hour
    words = "Good morning" if 4 <= hour < 12 else "Good afternoon" if 12 <= hour < 18 else "Good evening"
    return f"{words}, {address.strip()}." if address.strip() else f"{words}."


def briefing(address: str, town: str, fahrenheit: bool, reminders: list[str]) -> Report:
    """"Good morning": the time, the weather if there is a town in Settings, what to remember, and only what is wrong."""
    now, sky, trouble = datetime.now(), None, []
    said = [greeting(address), f"It's {clock(now)} on {now:%A}, {now:%B} {now.day}."]
    if town.strip():
        try:
            sky = weather(town, fahrenheit)
            said.append(sky.words())
        except Exception as err:
            log.info("No weather: %s", type(err).__name__)
            said.append("I couldn't get the weather.")
    if reminders:
        said.append("You have a reminder: " + reminders[0] + "." if len(reminders) == 1 else
                    f"You have {len(reminders)} reminders: " + ", ".join(reminders[:-1]) + f" and {reminders[-1]}.")
    rows, trouble = measure()
    report = _with_clock(Report(" ".join(said + trouble), rows=tuple(row for row in rows if row.alarm)))
    return replace(report, right=f"{sky.degrees}°", right_under=f"{sky.town}, {_sky(sky.sky)[1].lower()}") if sky else report


def outside(town: str, fahrenheit: bool) -> Report:
    """"What's the weather?\""""
    sky = weather(town, fahrenheit)
    return Report(sky.words(), title=f"{sky.degrees}°", under=f"{sky.town}, {_sky(sky.sky)[1].lower()}",
                  right=f"{sky.most}°", right_under="At most today")


def _fetch(address: str, about: dict) -> dict:
    import httpx2 as httpx

    answer = httpx.get(address, params=about, timeout=WEATHER_SECONDS)
    answer.raise_for_status()
    return answer.json()


@lru_cache(maxsize=8)
def _place(town: str) -> tuple[str, float, float]:
    """"Portland, Oregon" finds the one in Oregon: the service only knows the first part."""
    name, _comma, where = (part.strip() for part in town.partition(","))
    found = _fetch("https://geocoding-api.open-meteo.com/v1/search", {"name": name, "count": 10, "language": "en"}).get("results") or []
    if not found:
        raise LookupError("No such town")
    fits = [one for one in found if where and where.lower() in " ".join(
        str(one.get(part, "")) for part in ("admin1", "admin2", "country", "country_code")).lower()]
    best = (fits or found)[0]
    return best["name"], best["latitude"], best["longitude"]


def weather(town: str, fahrenheit: bool, fetch: Callable[[str, dict], dict] | None = None) -> Weather:
    name, north, east = _place(" ".join(town.split()))
    seen = (fetch or _fetch)("https://api.open-meteo.com/v1/forecast", {
        "latitude": north, "longitude": east, "current": "temperature_2m,weather_code",
        "daily": "temperature_2m_max,precipitation_probability_max", "forecast_days": 1, "timezone": "auto",
        "temperature_unit": "fahrenheit" if fahrenheit else "celsius"})
    now, today = seen["current"], seen["daily"]
    return Weather(name, round(now["temperature_2m"]), round(today["temperature_2m_max"][0]),
                   round(today["precipitation_probability_max"][0] or 0), int(now["weather_code"]))


def for_the_ai() -> str:
    """The same in words and numbers, with the programs that take the most memory."""
    rows, _trouble = measure()
    lines = [f"{row.name}: {row.value}{f' ({row.alarm})' if row.alarm else ''}" for row in rows]
    try:
        lines.append(f"Running for {win.running_for() / 3600:.0f} hours.")
        lines.append("Most memory: " + ", ".join(f"{name} {size / GB:.1f} GB" for name, size in win.heaviest(8)))
    except Exception as err:
        log.info("Could not find out what is running: %s", type(err).__name__)
    return "\n".join(lines)