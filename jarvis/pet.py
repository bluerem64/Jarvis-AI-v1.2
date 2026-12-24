"""Jarvis as something small that stays where the person puts it and shows what he is doing: an animal, a droid, or the core of the films.

It sleeps until it is called. A click opens the conversation next to it (panel.py), a drag moves it anywhere.
The droid is drawn here, the animals in animals.py and the core in core.py, in units of a canvas of WIDTH by HEIGHT, and scaled to the size the person chose.
"""

from __future__ import annotations

import math
import random
import threading
import time
from dataclasses import dataclass, replace
from functools import lru_cache

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QConicalGradient, QCursor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
    QRadialGradient, QTransform,
)
from PySide6.QtWidgets import QWidget

from . import animals, core, glass, lens, win
from .animals import glow as _glow
from .look import BRIGHT, INK, Look, Spring, animations_on, fade, mix, smooth

WIDTH, HEIGHT = 128, 136
HEAD, BODY = QPointF(64, 54), QPointF(64, 100)
HALO = QSizeF(79, 62)  # the light around its head
SIZES = {"small": 0.72, "medium": 0.92, "large": 1.25}
SIZE_NAMES = {"small": "Small", "medium": "Medium", "large": "Large"}
EDGE = 6  # it keeps this far from the edges of the screen
DRAG = 5  # how far the mouse must travel before a click becomes a drag
SLEEPY = 25.0  # seconds without anything to do before it falls asleep
JOY, WAVE, YAWN = 1.7, 1.5, 1.9  # seconds
LIGHTING_UP, PULSE = (1.25, 0.55), 0.95  # seconds for the core: the first time it appears and later, and for one wave of light
TURNING = 9.0  # degrees per second
BRIGHT_PAGE, DARK_PAGE = 0.56, 0.36  # from there on it is one. In between it stays as it was, or it would flicker
ASLEEP_LOOK = 5.0  # seconds between two looks at the page behind the core while he sleeps
NOTICE = 420  # how far away a mouse may be for the pet to follow it with its eyes
LENS, LENS_RADIUS = QPointF(100, 109), 8.5  # its place on the canvas, while he watches the screen


@dataclass(frozen=True)
class Finish:
    name: str
    note: str
    light: str
    middle: str
    dark: str
    trim: str
    eyes: str
    clear: float = 0.0  # how much of what is behind shows through
    kind: str = "droid"  # or core, or an animal: cat, fox, bunny, panda
    soft: str = ""  # an animal's belly and muzzle
    inner: str = ""  # inside its ears, and its nose
    tip: str = ""  # its markings
    sock: str = ""  # its paws, if they have another color
    wool: str = "#8E2B3A"  # its scarf
    silk: str = "#25345F"  # its bow
    wears: str = "collar"  # one of OUTFITS


OUTFITS = {"collar": "Gem collar", "scarf": "Cashmere scarf", "bow": "Silk bow", "headphones": "Headphones"}  # for the animals

FINISHES = {
    "cream": Finish("Cream", "Cream kitten with a champagne collar", "#FFFAF1", "#F3DFC3", "#B68A5E", "#E8C27A", "#4FB6E8", kind="cat",
                    soft="#FFFDF8", inner="#F4A9A4", tip="#E2B988", sock="#FFFDF8", wool="#8E2B3A", silk="#25345F"),
    "smoke": Finish("Smoke", "Blue-grey kitten with silver and amber eyes", "#C9D3DF", "#8593A6", "#3A4456", "#DDE6EE", "#F2A93B", kind="cat",
                    soft="#D6DEE8", inner="#E5A6AE", tip="#5C697C", sock="#E4EAF1", wool="#C48A4C", silk="#7A2036"),
    "onyx": Finish("Onyx", "Black kitten with gold", "#5B6070", "#23262F", "#07080C", "#F0C368", "#FFC83D", kind="cat",
                   soft="#3A3E4B", inner="#C98A95", wool="#E9DDC8", silk="#D6AE63"),
    "ember": Finish("Ember", "Amber fox with a white-tipped tail", "#FFC07A", "#F0803A", "#93380F", "#F2C063", "#7A4A1E", kind="fox",
                    soft="#FFF6EA", inner="#4A2A20", tip="#3A211A", sock="#3A211A", wool="#2F5D4A", silk="#EADFC8"),
    "snow": Finish("Snow", "Arctic fox with ice-blue eyes", "#FFFFFF", "#E3ECF6", "#7F9ABA", "#B9D2E8", "#3FA9F5", kind="fox",
                   soft="#FFFFFF", inner="#F1B9BE", wool="#4B6C9C", silk="#1F2A48"),
    "blush": Finish("Blush", "Rose bunny with rose gold", "#FFF3F0", "#F6CFC9", "#B87C78", "#E9A98F", "#9B5B6E", kind="bunny",
                    soft="#FFFAF8", inner="#F29A9E", sock="#FFFAF8", wool="#EFE2D0", silk="#A23B56"),
    "bamboo": Finish("Bamboo", "Panda with a jade collar", "#FFFFFF", "#F4F1EC", "#A7A29C", "#8FD0AE", "#7A5230", kind="panda",
                     soft="#FFFFFF", inner="#E7A0A0", tip="#23232A", wool="#B0343A", silk="#1F7A5C"),
    "core": Finish("Core", "Jarvis as in the films: rings of golden light in clear glass", "#FFEBC8", "#FFB547", "#E8731A", "#5A2C00", "#FFB547",
                   kind="core"),
    "arc": Finish("Arc", "The same in ice-blue, like the reactor in the suit", "#EAFBFF", "#62D2FF", "#1E7FD6", "#06304F", "#62D2FF", kind="core"),
    "ivory": Finish("Ivory", "The same in white light and platinum", "#FFFFFF", "#E9E4DA", "#A8937A", "#3A3128", "#F3E9D8", kind="core"),
    "midnight": Finish("Midnight", "Robot in black titanium with ice-blue light", "#5A6B7C", "#1E2833", "#070B10", "#8FB4CC", "#8FE6FF"),
    "pearl": Finish("Pearl", "Robot in white ceramic with champagne gold", "#FFFFFF", "#EDEAE4", "#A9A49B", "#D9B777", "#8FE6FF"),
    "mark": Finish("Mark", "Robot in crimson and gold, like the suit", "#FF6A55", "#B3161D", "#3D0408", "#F2C063", "#DDF6FF"),
    "glass": Finish("Glass", "Robot in clear crystal", "#FFFFFF", "#BFD9EA", "#4F6D84", "#FFFFFF", "#8FE6FF", 0.6),
    "rose": Finish("Rose gold", "Robot in brushed rose gold with warm light", "#FFE9DF", "#D79C89", "#5E3329", "#FFE3D3", "#FFE2B8"),
}
GEM = QColor("#6FDCFF")  # an animal's reactor

ON_DARK, ON_BRIGHT = Look("#EAF2F5", "#11181D"), Look(*BRIGHT)  # the light around it has to show on the page behind it
LISTEN, SPEAK, WARM = ON_DARK.listen, ON_DARK.speak, ON_DARK.warm
ORBIT = QColor("#35C4F5")  # shows on white pages, too


def _round(cx: float, cy: float, width: float, height: float, power: float = 2.7) -> QPainterPath:
    """Between a circle and a rounded square, which is what makes it look moulded."""
    path = QPainterPath()
    for i in range(73):
        a = i / 72 * math.tau
        x, y = math.cos(a), math.sin(a)
        point = QPointF(cx + math.copysign(abs(x) ** (2 / power), x) * width / 2, cy + math.copysign(abs(y) ** (2 / power), y) * height / 2)
        path.lineTo(point) if i else path.moveTo(point)
    path.closeSubpath()
    return path


def _torso() -> QPainterPath:
    path = QPainterPath(QPointF(44, 88))
    path.cubicTo(QPointF(46, 82.5), QPointF(82, 82.5), QPointF(84, 88))
    path.cubicTo(QPointF(86, 100), QPointF(75, 117), QPointF(64, 117))
    path.cubicTo(QPointF(53, 117), QPointF(42, 100), QPointF(44, 88))
    return path


HEAD_SHAPE, VISOR, TORSO = _round(HEAD.x(), HEAD.y(), 66, 53, 2.5), _round(HEAD.x(), HEAD.y() + 2, 53, 32, 2.7), _torso()


@dataclass
class Mood:
    """What the face and body are doing, from 0 to 1 unless it says otherwise."""

    open: float = 1.0  # the eyes: 0 closed, 1 open, more is wide
    joy: float = 0.0  # eyes that smile
    asleep: float = 0.0
    listening: float = 0.0
    speaking: float = 0.0
    working: float = 0.0
    asking: float = 0.0
    raised: float = 0.0  # the arms, while it is carried
    wave: float = 0.0
    gaze_x: float = 0.0  # -1 to 1
    gaze_y: float = 0.0
    tilt: float = 0.0  # degrees
    lift: float = 0.0  # how far it hovers above its place
    squash: float = 0.0
    yawn: float = 0.0
    watching: float = 0.0  # the screen, for the person: it has a lens at its side
    vigil: float = 0.0  # that, with nothing else to do: awake and still
    # Only for the core
    pulse: float = 0.0  # its hello, from 0 to 1. The others hop
    born: float = 1.0  # it lights up when it appears
    turned: float = 20.0  # how far its rings have turned, in degrees
    ran: float = 0.0  # how long it has worked, in seconds: then they turn faster


def draw(p: QPainter, finish: Finish, mood: Mood, now: float, level: float = 0.0, deaf: bool = False, bright: bool = False) -> None:
    """The pet on its canvas. `deaf`: the microphone is off, so its ears are dark. `bright`: the page behind it is."""
    _draw(p, finish, mood, now, level, deaf, bright)
    if mood.watching > 0.01:
        color = QColor(finish.middle) if finish.kind == "core" else QColor(finish.eyes) if finish.kind == "droid" else GEM
        lens.draw(p, LENS, LENS_RADIUS, color, mood.watching, 0.5 if mood.vigil > 0.5 else 0.5 + 0.5 * math.sin(now * 1.7))


def _draw(p: QPainter, finish: Finish, mood: Mood, now: float, level: float, deaf: bool, bright: bool) -> None:
    if finish.kind == "core":
        return core.draw(p, finish, mood, now, level, deaf, bright)
    animal = finish.kind != "droid"
    eyes = GEM if animal else QColor(finish.eyes)
    if mood.asking > 0.01:
        eyes = mix(eyes, WARM, 0.85 * mood.asking)
    light = (1 - 0.72 * mood.asleep) * (0.9 + 0.1 * math.sin(now * 2.1))

    lift = max(0.0, mood.lift - 5) if animal else mood.lift  # it stands on its feet, and only leaves the ground to hop
    floor = animals.FEET.y() if animal else 118
    _ground(p, eyes, mood, light, lift, animal)
    p.save()
    p.translate(HEAD.x(), floor)
    p.rotate(mood.tilt * (0.7 if animal else 1))
    p.scale(1 + 0.10 * mood.squash, 1 - 0.13 * mood.squash)
    p.translate(-HEAD.x(), -floor - lift)
    if mood.listening > 0.01 or mood.asking > 0.01:
        p.translate(0, 5 if animal else 0)  # its head is lower
        _halo(p, mood, now, level, bright)
        p.translate(0, -5 if animal else 0)
    if mood.working > 0.01:
        _orbit(p, mood.working, now, ORBIT, behind=True)
    if animal:
        animals.draw(p, finish, mood, now, level, deaf, eyes, light)
    else:
        _arms(p, finish, mood, now, behind=True)
        _body(p, finish, eyes, mood, now, level, light)
        _head(p, finish, eyes, mood, now, level, light, deaf)
        _arms(p, finish, mood, now, behind=False)
    if mood.working > 0.01:
        _orbit(p, mood.working, now, ORBIT, behind=False)
    p.restore()


def _ground(p: QPainter, eyes: QColor, mood: Mood, light: float, lift: float, animal: bool) -> None:
    """Its shadow, and the light of a droid's engine on whatever it hovers over."""
    far = max(0.0, min(1.0, lift / 14))
    if animal:
        _glow(p, QPointF(66, 121.5), 36 - 7 * far, QColor(0, 0, 0), 0.62 - 0.3 * far, 0.17)
        return
    _glow(p, QPointF(64, 125), 30 - 5 * far, QColor(0, 0, 0), 0.5 - 0.2 * far, 0.2)
    _glow(p, QPointF(64, 124), 24, eyes, 0.42 * light, 0.24)


def _shell(p: QPainter, shape: QPainterPath, finish: Finish, eyes: QColor, shine: float = 1.0) -> None:
    """A solid, polished surface: lit from the upper left, with a bounce of its own light from below."""
    box = shape.boundingRect()
    size = max(box.width(), box.height())
    if finish.clear:  # glass: nearly nothing in the middle, and denser where one looks along its wall
        base = QRadialGradient(QPointF(0, 0), 1)
        for at, color, alpha in ((0, finish.middle, 0.06), (0.62, finish.middle, 0.12), (0.86, finish.dark, 0.26), (1, finish.dark, 0.5)):
            base.setColorAt(at, fade(QColor(color), alpha))
        base = QBrush(base)
        base.setTransform(QTransform().translate(box.center().x(), box.center().y()).scale(box.width() * 0.56, box.height() * 0.56))
    else:
        base = QRadialGradient(QPointF(box.center().x() - box.width() * 0.2, box.top() + box.height() * 0.12), size * 0.98)
        for at, color in ((0, finish.light), (0.42, finish.middle), (1, finish.dark)):
            base.setColorAt(at, QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.fillPath(shape, base)
    p.save()
    p.setClipPath(shape)
    under = QRadialGradient(QPointF(box.center().x(), box.bottom() + size * 0.12), size * 0.55)
    under.setColorAt(0, fade(eyes, 0.16))
    under.setColorAt(1, fade(eyes, 0))
    p.fillPath(shape, under)
    edge = QLinearGradient(box.topLeft(), box.bottomRight())
    for at, alpha in ((0, 0.95), (0.3, 0.35), (0.6, 0.05), (0.85, 0.12), (1, 0.5)):
        edge.setColorAt(at, QColor.fromRgbF(1, 1, 1, alpha * shine))
    p.strokePath(shape, QPen(QBrush(edge), 1.7))  # half of it is clipped away
    p.restore()
    p.strokePath(shape, QPen(fade(QColor(finish.dark), 0.42), 0.5))


def _shine(p: QPainter, shape: QPainterPath, at: QPointF, width: float, height: float, turn: float, alpha: float) -> None:
    p.save()
    p.setClipPath(shape)
    p.translate(at)
    p.rotate(turn)
    p.scale(1, height / width)
    soft = QRadialGradient(QPointF(0, 0), width)
    for stop, part in ((0, 1.0), (0.55, 0.62), (0.8, 0.2), (1, 0.0)):
        soft.setColorAt(stop, QColor.fromRgbF(1, 1, 1, alpha * part))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(soft)
    p.drawEllipse(QPointF(0, 0), width, width)
    p.restore()


def _crown(p: QPainter, shape: QPainterPath, inset: float, thick: float, alpha: float) -> None:
    """The reflection of one long lamp: a thin crescent just inside the upper edge, brightest left of the middle."""
    box = shape.boundingRect()
    def sized(by: float) -> QPainterPath:
        turn = QTransform().translate(box.center().x(), box.center().y()).scale(1 - 2 * by / box.width(), 1 - 2 * by / box.height())
        return turn.translate(-box.center().x(), -box.center().y()).map(shape)
    crescent = sized(inset).subtracted(sized(inset).translated(0, thick))
    along = QLinearGradient(QPointF(box.left(), 0), QPointF(box.right(), 0))
    for at, part in ((0.06, 0.0), (0.3, 1.0), (0.45, 0.75), (0.8, 0.0)):
        along.setColorAt(at, QColor.fromRgbF(1, 1, 1, alpha * part))
    p.fillPath(crescent, along)


def _halo(p: QPainter, mood: Mood, now: float, level: float, bright: bool) -> None:
    """While it listens, colors run around its head and swell with the voice. A question makes them amber and still."""
    look, amount = ON_BRIGHT if bright else ON_DARK, max(mood.listening, mood.asking)
    asking = mood.asking > mood.listening
    warm = look.speak[1] if bright else look.warm
    colors = [warm, mix(warm, QColor("white"), 0.3), warm] if asking else [*look.listen, look.listen[0]]
    turning = QConicalGradient(HEAD, 0 if asking else -now * 70)
    for i, color in enumerate(colors):
        turning.setColorAt(i / (len(colors) - 1), fade(color, amount))
    size = 1 + level * 5 / HALO.width()
    glow = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)  # it is soft, so it needs no more pixels
    glow.fill(0)
    q = QPainter(glow)
    q.fillRect(glow.rect(), QBrush(turning))
    q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    q.translate(HEAD)
    q.scale(size, size)
    q.translate(-HEAD)
    q.drawImage(0, 0, _halo_glow())
    q.end()
    before = p.opacity()
    p.setOpacity(before * (0.5 + 0.5 * level))
    p.drawImage(QRectF(0, 0, WIDTH, HEIGHT), glow)
    p.setOpacity(before)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QBrush(turning), 1.7))
    p.drawPath(_round(HEAD.x(), HEAD.y(), HALO.width() * size, HALO.height() * size, 2.35))


@lru_cache(maxsize=1)
def _halo_glow() -> QImage:
    """How strong the light around its head is, everywhere. Only its colors change from picture to picture."""
    image = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for width in (26, 21, 17, 13, 10, 7, 4.5):  # many faint lines on top of each other make one soft glow
        p.setPen(QPen(fade(QColor("white"), 0.12 * (1 - width / 34)), width))
        p.drawPath(_round(HEAD.x(), HEAD.y(), HALO.width(), HALO.height(), 2.35))
    p.end()
    return image


def _orbit(p: QPainter, amount: float, now: float, color: QColor, behind: bool) -> None:
    """While it works, a point of light circles it, passing behind its back."""
    p.save()
    p.translate(64, 74)
    p.rotate(-14)
    def at(a: float) -> QPointF:
        return QPointF(math.cos(a) * 55, math.sin(a) * 15)

    head, steps, tail = now * 3.4 % math.tau, 40, 1.8
    ends = [head - tail * (1 - i / steps) for i in range(steps + 1)]
    half = [i for i in range(steps) if (math.sin((ends[i] + ends[i + 1]) / 2) < 0) == behind]  # in front of it, or behind
    if half:
        upper, lower = [], []
        for i in range(half[0], half[-1] + 2):  # it tapers
            thick = QPointF(0, (0.3 + 1.3 * i / steps) * (0.72 + 0.28 * math.sin(ends[i])))
            upper.append(at(ends[i]) + thick)
            lower.append(at(ends[i]) - thick)
        fading = QConicalGradient(QPointF(0, 0), -math.degrees(head))
        for i in range(9):
            near = 0.72 + 0.28 * math.sin(head - tail * i / 8)
            fading.setColorAt(tail * i / 8 / math.tau, fade(color, (1 - i / 8) ** 1.6 * amount * near))
        fading.setColorAt(tail / math.tau + 0.001, fade(color, 0))
        fading.setColorAt(0.999, fade(color, 0))
        brush = QBrush(fading)
        brush.setTransform(QTransform().scale(1, 15 / 55))  # as flat as its path
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawPolygon(QPolygonF(upper + lower[::-1]))
    if (math.sin(head) < 0) == behind:
        near = 0.72 + 0.28 * math.sin(head)
        _glow(p, at(head), 12, color, 0.8 * amount * near)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fade(QColor("white"), amount * near))
        p.drawEllipse(at(head), 2.3 * near, 2.3 * near)
    p.restore()


def _arms(p: QPainter, finish: Finish, mood: Mood, now: float, behind: bool) -> None:
    """Two small fins that float beside the body. They point down, up while it is carried, and one can wave."""
    wave = mood.wave * (118 + 22 * math.sin(now * 13))
    for side in (-1, 1):
        up = max(135 * mood.raised, wave if side == 1 else 0)
        if (up > 40) == behind:
            continue
        p.save()
        p.translate(64 + side * (23.5 + 2.5 * mood.raised), 90.5)
        p.rotate(-side * (16 + up + 3 * math.sin(now * 1.7 + side)))
        shape = QPainterPath()
        shape.moveTo(-3.4, 1)
        shape.cubicTo(QPointF(-3.6, -2.4), QPointF(3.6, -2.4), QPointF(3.4, 1))
        shape.cubicTo(QPointF(3.6, 9), QPointF(2.4, 16.5), QPointF(0, 17))
        shape.cubicTo(QPointF(-2.4, 16.5), QPointF(-3.6, 9), QPointF(-3.4, 1))
        _shell(p, shape, finish, QColor(finish.eyes))
        p.restore()


def _body(p: QPainter, finish: Finish, eyes: QColor, mood: Mood, now: float, level: float, light: float) -> None:
    _shell(p, TORSO, finish, eyes)
    _shine(p, TORSO, QPointF(55, 88.5), 9, 2.2, -8, 0.4)
    at, pulse = QPointF(64, 98), light * (0.85 + 0.35 * level * max(mood.speaking, mood.listening))
    p.setPen(QPen(QColor(finish.trim), 0.9))
    p.setBrush(QColor("#050A0E"))
    p.drawEllipse(at, 6.1, 6.1)
    _glow(p, at, 12 + 5 * level * mood.speaking, eyes, 0.85 * pulse)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(fade(eyes, 0.95 * light), 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
    turn = now * (150 if mood.working > 0.5 else 14)
    for i in range(3):  # the ring of an arc reactor, in three parts
        p.drawArc(QRectF(at.x() - 4.1, at.y() - 4.1, 8.2, 8.2), round((turn + i * 120) * 16), 88 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fade(mix(eyes, QColor("white"), 0.7), min(1.0, 0.35 + 0.65 * light)))
    p.drawEllipse(at, 1.9, 1.9)


def _head(p: QPainter, finish: Finish, eyes: QColor, mood: Mood, now: float, level: float, light: float, deaf: bool) -> None:
    p.save()
    p.translate(HEAD)
    p.rotate(mood.gaze_x * 2.5)
    p.translate(-HEAD.x() + mood.gaze_x * 1.2, -HEAD.y() + mood.gaze_y * 0.8)

    for side in (-1, 1):  # ears
        at = QPointF(HEAD.x() + side * 33, HEAD.y() + 2)
        ear = QPainterPath()
        ear.addRoundedRect(QRectF(at.x() - 2.6, at.y() - 8, 5.2, 16), 2.6, 2.6)
        _shell(p, ear.subtracted(HEAD_SHAPE), finish, eyes)
        lit = QColor("#6B7780") if deaf else mix(QColor(finish.trim), LISTEN[0], mood.listening)
        p.setPen(QPen(fade(lit, 0.9), 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        reach = 3.6 + 2.6 * level * mood.listening
        p.drawLine(at + QPointF(side * 1.2, -reach), at + QPointF(side * 1.2, reach))

    _shell(p, HEAD_SHAPE, finish, eyes)
    _crown(p, HEAD_SHAPE, 2.0, 3.6, 0.8)

    visor = VISOR.boundingRect()
    p.strokePath(VISOR, QPen(fade(QColor("black"), 0.35), 3.4))  # it sits in the shell
    night = QLinearGradient(visor.topLeft(), visor.bottomLeft())
    night.setColorAt(0, QColor("#121C26"))
    night.setColorAt(0.5, QColor("#070C12"))
    night.setColorAt(1, QColor("#0C1822"))
    p.fillPath(VISOR, night)
    p.save()
    p.setClipPath(VISOR)
    _glow(p, QPointF(HEAD.x(), visor.bottom() + 5), 32, eyes, 0.34 * light, 0.55)
    _face(p, eyes, mood, now, level, light)
    _crown(p, VISOR, 1.6, 4.5, 0.2)
    p.restore()
    trim = QLinearGradient(visor.topLeft(), visor.bottomRight())
    metal = QColor(finish.trim)
    for at, color in ((0, mix(metal, QColor("white"), 0.65)), (0.35, metal), (0.65, mix(metal, QColor("black"), 0.45)),
                      (1, mix(metal, QColor("white"), 0.35))):
        trim.setColorAt(at, color)
    p.strokePath(VISOR, QPen(QBrush(trim), 1.1))
    p.restore()


def _face(p: QPainter, eyes: QColor, mood: Mood, now: float, level: float, light: float) -> None:
    y = HEAD.y() + 2.5 + mood.gaze_y * 4 - 5 * mood.speaking
    scan = math.sin(now * 2.6) * 5.5 * mood.working
    closed = mood.open < 0.18
    for side in (-1, 1):
        at = QPointF(HEAD.x() + side * 11.2 + mood.gaze_x * 5 + scan, y + 1.5 * mood.asleep)
        _glow(p, at, 13, eyes, 0.55 * light)
        if mood.joy > 0.5 or closed:  # a smile, or lids
            up = mood.joy > 0.5
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(fade(mix(eyes, QColor("white"), 0.35), 0.45 + 0.55 * light), 2.6 if up else 2.1,
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            curve = QPainterPath(at + QPointF(-5, 2.6 if up else -0.6))
            curve.quadTo(at + QPointF(0, -6.6 if up else 3.4), at + QPointF(5, 2.6 if up else -0.6))
            p.drawPath(curve)
            continue
        width, height = 7.6 + 0.9 * (mood.open - 1), 13 * mood.open * (1 - 0.38 * mood.working) * (1 - 0.22 * mood.speaking)
        p.save()
        p.translate(at)
        p.rotate(-side * (9 * mood.asking))
        body = QLinearGradient(QPointF(0, -height / 2), QPointF(0, height / 2))
        body.setColorAt(0, mix(eyes, QColor("white"), 0.9))
        body.setColorAt(1, mix(eyes, QColor("white"), 0.12))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(body)
        corner = min(width, height) / 2
        p.drawRoundedRect(QRectF(-width / 2, -height / 2, width, height), corner, corner)
        p.restore()
    if mood.speaking > 0.05:  # its voice, where a mouth would be
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(-2, 3):
            tall = 2.6 + 8.5 * level * mood.speaking * (1 - abs(i) / 3.6) * (0.62 + 0.38 * math.sin(now * 17 + i * 1.9))
            p.setBrush(fade(SPEAK[1], (1 - 0.14 * abs(i)) * mood.speaking))
            p.drawRoundedRect(QRectF(HEAD.x() + i * 4.6 - 1.3, HEAD.y() + 11.2 - tall / 2, 2.6, tall), 1.3, 1.3)


def picture(finish: str, mood: Mood | None = None, scale: float = 1.0, ratio: float = 2.0, now: float = 1.0, level: float = 0.0,
            bright: bool = False, outfit: str = "collar") -> QImage:
    """A still, for Settings and for checks."""
    image = QImage(round(WIDTH * scale * ratio), round(HEIGHT * scale * ratio), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(scale, scale)
    draw(p, replace(FINISHES[finish], wears=outfit), mood or Mood(lift=4), now, level, bright=bright)
    p.end()
    return image


def screen_id(screen) -> str:
    """To remember a display. Two of the same model can have the same name, so where it is belongs to it."""
    return f"{screen.name()} @ {screen.geometry().x()},{screen.geometry().y()}"


def screen_of(remembered: str):
    """That display, or one with its name if they have been moved around, or the main one."""
    screens = QGuiApplication.screens()
    name = str(remembered).rpartition(" @ ")[0] or remembered
    return next((s for s in screens if screen_id(s) == remembered), None) or next(
        (s for s in screens if s.name() == name), None) or QGuiApplication.primaryScreen()


class Pet(QWidget):
    """The window it lives in. It never takes the keyboard."""

    clicked = Signal()
    menu_wanted = Signal(QPoint)
    moved = Signal()  # while it is dragged
    dropped = Signal()  # it has a new place
    _page_seen = Signal(float)  # how bright it is behind the core

    def __init__(self, finish: str = "cream", size: str = "medium", outfit: str = "collar") -> None:
        super().__init__()
        self.setWindowTitle("Jarvis pet")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Jarvis")

        self.state = "off"
        self.level = 0.0
        self.deaf = False
        self.bright = False  # what is behind it, so that its light shows
        self._page_bright: bool | None = None  # the core looks for itself, as all of it depends on that
        self._page_shown = Spring(rate=9)
        self._looking = False
        self._looked_at = -math.inf
        self._page_seen.connect(self._suit_page)
        self._born_at, self._lights_for = -1e9, LIGHTING_UP[0]
        self._turned, self._ran = random.uniform(0, 360), 0.0
        self._other = QImage()
        self._loud = 0.0  # the level, smoothed
        self._press: QPoint | None = None
        self._grip = QPoint()
        self._carried = False
        self._canvas = QImage()
        self._drawn: tuple | None = None
        self._moving = animations_on()
        self._frame_at = self._awake_at = time.monotonic()
        self._joy_until = self._wave_until = self._hop_at = 0.0
        self._blink_at, self._glance_at = self._frame_at + 2, self._frame_at + 3
        self._glance = (0.0, 0.0)
        self._swing = 0.0
        self._last_x = 0
        self.watching: tuple[float, float] | None = None  # where the screen is that he watches, as its eyes see it: -1 to 1 across and down
        self._stroke, self._strokes = 0, []  # which way the mouse last went over it, and when it turned around
        self.setMouseTracking(True)
        self._s = {name: Spring(value, rate) for name, value, rate in (
            ("open", 0.0, 26), ("asleep", 1.0, 5), ("listening", 0.0, 16), ("speaking", 0.0, 14), ("working", 0.0, 10),
            ("asking", 0.0, 14), ("watching", 0.0, 9), ("vigil", 0.0, 4),
            ("raised", 0.0, 18), ("gaze_x", 0.0, 9), ("gaze_y", 0.0, 9), ("tilt", 0.0, 9), ("base", 0.0, 6))}
        self._clock = QTimer(self, interval=33, timerType=Qt.TimerType.PreciseTimer, timeout=self._frame)
        self.wear(finish, size, outfit)

    # --- how it looks ------------------------------------------------------------------

    def wear(self, finish: str, size: str, outfit: str) -> None:
        self.finish, self.scale = replace(FINISHES[finish], wears=outfit), SIZES[size]
        center = self.geometry().center()
        self.setFixedSize(round(WIDTH * self.scale), round(HEIGHT * self.scale))
        if self.isVisible():
            self.move(self._inside(center - self.rect().center()))
            self.moved.emit()
        self._drawn = None
        self.update()
        self.look_behind()

    def accent(self, bright: bool) -> QColor:
        """The color of its light, for what belongs to it. Darker on a bright page, or it couldn't be seen."""
        color = QColor(self.finish.middle) if self.is_core else QColor(self.finish.eyes) if self.finish.kind == "droid" else QColor(GEM)
        return mix(color, INK, 0.45) if bright else color

    @property
    def is_core(self) -> bool:
        return self.finish.kind == "core"

    def look_behind(self, again: bool = False) -> None:
        """The core is clear glass, so on a bright page it is drawn with ink and on a dark one with light. Doesn't wait.
        `again` is for having a look now and then: less often while he sleeps, as every look costs a little power."""
        if not self.is_core or not self.isVisible() or self._looking:
            return
        if again and self.asleep and time.monotonic() - self._looked_at < ASLEEP_LOOK:
            return
        self._looking, self._looked_at = True, time.monotonic()
        spot = glass.spot_on(self.screen(), self.solid(), 0, 0)

        def look() -> None:
            try:
                seen = glass.grab(spot.x, spot.y, spot.width, spot.height, spot.ratio)
                bright = float((glass.TO_LIGHT[seen[::4, ::4]] @ glass.WEIGHTS).mean())
            except Exception:  # the screen may be off or locked
                bright = -1.0
            try:
                self._page_seen.emit(bright)
            except RuntimeError:
                pass  # the window is gone

        threading.Thread(target=look, daemon=True).start()

    def _suit_page(self, brightness: float) -> None:
        self._looking = False
        was = self._page_bright
        if brightness > BRIGHT_PAGE or 0 <= brightness < DARK_PAGE or was is None and brightness >= 0:
            self._page_bright = brightness > (BRIGHT_PAGE + DARK_PAGE) / 2
        if self._page_bright != was:
            self._page_shown.target = float(bool(self._page_bright))
            if was is None or not self._moving:
                self._page_shown.jump(self._page_shown.target)
            self.update()
            self._run()

    def refresh_motion(self) -> None:
        self._moving = animations_on()

    @property
    def asleep(self) -> bool:
        return self._s["asleep"].target > 0.5

    def set_state(self, state: str) -> None:
        """The same words as the orb in the bar: off, waiting, listening, speaking, busy, asking, notice."""
        if state == self.state:
            return
        self.state, self._awake_at = state, time.monotonic()
        if state not in ("off", "waiting"):
            self.wake()
        self.setAccessibleDescription({
            "off": "Ready", "waiting": "Waiting for “Jarvis”", "listening": "Listening", "speaking": "Speaking",
            "asking": "Needs your approval", "notice": "Notice",
        }.get(state, "Working"))
        self._run()

    def wake(self, hello: bool = False) -> None:
        """With `hello` it hops and waves."""
        now = time.monotonic()
        was_asleep, self._awake_at = self.asleep, now
        self._s["asleep"].target = 0.0
        if hello or was_asleep:
            self._hop_at = now
        if hello:
            self._wave_until = now + WAVE
        self._run()

    def rejoice(self) -> None:
        now = time.monotonic()
        self._joy_until, self._hop_at = now + JOY, now
        self._run()

    def sleep(self) -> None:
        self._awake_at = -1e9
        self._run()

    def watch(self, towards: tuple[float, float] | None) -> None:
        """While he watches the screen it doesn't sleep: it sits there and looks that way. None ends that."""
        if self.watching is None and towards is not None:
            self.wake()
        self.watching = towards
        self._run()

    # --- its life ------------------------------------------------------------------------------

    def _run(self) -> None:
        if self.isVisible():
            self._clock.setInterval(33)
            if not self._clock.isActive():
                self._frame_at = time.monotonic()
                self._clock.start()

    def _calm(self, now: float) -> bool:
        return self.state in ("off", "waiting", "notice") and now > max(self._joy_until, self._wave_until) and not self._carried

    def _frame(self) -> None:
        now = time.monotonic()
        dt, self._frame_at = min(now - self._frame_at, 0.1), now
        s, calm = self._s, self._calm(now)
        idle = calm and now - self._awake_at > SLEEPY and not self.solid().contains(QCursor.pos())
        if self.watching is not None:
            s["asleep"].target = 0.0
        elif idle:
            s["asleep"].target = 1.0
        sleeping, vigil = s["asleep"].target > 0.5, idle and self.watching is not None
        s["watching"].target, s["vigil"].target = float(self.watching is not None), float(vigil)

        for name, state in (("listening", "listening"), ("speaking", "speaking"), ("working", "busy"), ("asking", "asking")):
            s[name].target = float(self.state == state)
        s["raised"].target = float(self._carried)
        s["base"].target = 0.5 if sleeping or vigil else 5.0
        if sleeping:
            s["open"].target = 0.0
        elif now >= self._blink_at:
            s["open"].target = 0.05
            if now >= self._blink_at + 0.11:
                self._blink_at = now + random.choice((0.24, 2.5, 3.5, 4.5, 6.0))
        else:
            s["open"].target = 1.16 if self.state in ("listening", "asking") or self._carried else 1.0
        s["gaze_x"].target, s["gaze_y"].target = (0.0, 0.25) if sleeping else self._look(now)
        self._swing *= math.exp(-dt * 7)
        s["tilt"].target = max(-24.0, min(24.0, self._swing)) if self._carried else -5.0 if self.state == "asking" else (
            4.0 if self.state == "listening" else 0.0)
        changing = [spring.step(dt) for spring in (*s.values(), self._page_shown)]
        if self._moving:
            still = max(s["asleep"].value, s["vigil"].value)
            self._turned += dt * TURNING * (1 - still)  # asleep, it stands still, and so it needs no drawing
            self._ran += dt * s["working"].value
        if not self._moving:
            for spring in s.values():
                spring.jump(spring.target)
        self._loud += (min(1.0, self.level * 1.2) - self._loud) * (1 - math.exp(-dt * (24 if self.level > self._loud else 9)))
        self.update()

        busy = any(changing) or not calm or now - self._hop_at < 0.6 or self.is_core and (
            now - self._born_at < self._lights_for or now - self._hop_at < PULSE)
        if not self._moving:
            self._clock.setInterval(200)
            if calm and (sleeping or vigil):
                self._clock.stop()
        elif (sleeping or vigil) and not any(changing):
            self._clock.setInterval(250 if self.is_core else 500)  # only its breath: its light, or a third of a point
        else:
            self._clock.setInterval(33 if busy else 45)

    def _look(self, now: float) -> tuple[float, float]:
        """Where its eyes go: to the mouse when that is near, else here and there."""
        if not self._moving:
            return self.watching or (0.0, 0.0)
        if self.watching is not None and self._s["vigil"].target > 0.5:
            return self.watching
        at = QCursor.pos()
        center = self.geometry().center()
        dx, dy = at.x() - center.x(), at.y() - center.y()
        away = math.hypot(dx, dy)
        if away < NOTICE and self.state != "busy":
            return max(-1.0, min(1.0, dx / 150)), max(-1.0, min(1.0, dy / 150))
        if now >= self._glance_at:
            self._glance_at = now + random.uniform(1.6, 4.5)
            self._glance = random.choice(((0.0, 0.0), (0.0, 0.0), (-0.7, 0.0), (0.7, 0.0), (0.4, -0.5), (-0.4, -0.4)))
        return self._glance if self.state != "busy" else (0.0, -0.1)

    def mood(self, now: float) -> Mood:
        s = {name: spring.value for name, spring in self._s.items()}
        hop = now - self._hop_at
        up = math.sin(math.pi * hop / 0.42) * 9 if 0 <= hop < 0.42 else 0.0
        squash = math.sin(math.pi * (hop - 0.42) / 0.18) if 0.42 <= hop < 0.6 else 0.0
        if not self._moving:
            up = squash = 0.0
        slow = 0.7 + 0.3 * math.sin(now * 1.15) if max(s["asleep"], s["vigil"]) > 0.5 else 1.8 * math.sin(now * 1.9)
        waving = self._wave_until - now
        nodding = (now - self._awake_at - SLEEPY + YAWN) / YAWN  # from 0 to 1 just before it falls asleep
        yawn = math.sin(math.pi * nodding) if 0 < nodding < 1 and self._moving and self._calm(now) and self.watching is None else 0.0
        return Mood(
            open=max(0.0, s["open"]) * (1 - smooth(yawn * 4)), yawn=yawn, joy=float(now < self._joy_until), asleep=s["asleep"], listening=s["listening"],
            speaking=s["speaking"], working=s["working"], asking=s["asking"], raised=s["raised"],
            watching=s["watching"], vigil=s["vigil"],
            wave=smooth(min(waving / 0.25, (WAVE - waving) / 0.2)) if 0 < waving < WAVE else 0.0,
            gaze_x=s["gaze_x"], gaze_y=s["gaze_y"], tilt=s["tilt"] - 4 * yawn,
            lift=s["base"] + up + (slow if self._moving else 0.0), squash=squash,
            pulse=hop / PULSE if 0 <= hop < PULSE and self._moving else 0.0, turned=self._turned, ran=self._ran,
            born=min(1.0, (now - self._born_at) / self._lights_for) if self._moving else 1.0,
        )

    def paintEvent(self, _event) -> None:
        # Drawn on a canvas first: straight onto a see-through window, Qt draws smooth shapes many times slower.
        now = time.monotonic() if self._moving else 1.0
        light = self._page_shown.value if self.is_core else float(self.bright)
        self._canvas = self._draw_on(self._canvas, now, light > 0.5)
        p = QPainter(self)
        if 0.01 < light < 0.99:  # from the one to the other, as the page behind it has changed
            self._other = self._draw_on(self._other, now, light <= 0.5)
            share = max(light, 1 - light)
            q = QPainter(self._canvas)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            q.fillRect(self.rect(), fade(QColor("black"), share))
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            q.setOpacity(1 - share)
            q.drawImage(0, 0, self._other)
            q.end()
        p.drawImage(0, 0, self._canvas)

    def _draw_on(self, canvas: QImage, now: float, bright: bool) -> QImage:
        ratio = self.devicePixelRatio()
        if canvas.size() != self.size() * ratio:
            canvas = QImage(self.size() * ratio, QImage.Format.Format_ARGB32_Premultiplied)
            canvas.setDevicePixelRatio(ratio)
        canvas.fill(0)
        p = QPainter(canvas)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(self.scale, self.scale)
        draw(p, self.finish, self.mood(now), now, self._loud, self.deaf, bright)
        p.end()
        return canvas

    # --- its place -------------------------------------------------------------------------------

    def solid(self) -> QRect:
        """Where it can be clicked, on the screen. Around that is only its light."""
        return QRect(self.pos() + QPoint(round(24 * self.scale), round(22 * self.scale)),
                     self.pos() + QPoint(round(104 * self.scale), round(122 * self.scale)))

    def _inside(self, corner: QPoint) -> QPoint:
        """The nearest place where all of it can be seen."""
        center = corner + self.rect().center()
        screen = QGuiApplication.screenAt(center) or min(
            QGuiApplication.screens(), key=lambda s: (s.geometry().center() - center).manhattanLength())
        area = screen.availableGeometry().adjusted(-16, -14, 16, 8)  # its margins may leave the screen
        return QPoint(max(area.left() + EDGE, min(corner.x(), area.right() - self.width() - EDGE)),
                      max(area.top() + EDGE, min(corner.y(), area.bottom() - self.height() - EDGE)))

    def place(self) -> list:
        """To remember: which display, and how far across and down it."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        area, center = screen.availableGeometry(), self.geometry().center()
        return [screen_id(screen), round((center.x() - area.left()) / area.width(), 4), round((center.y() - area.top()) / area.height(), 4)]

    def go_to(self, place: list) -> None:
        """Back to a remembered place, or to the lower right corner."""
        try:
            name, across, down = place
            across, down = float(across), float(down)
        except (TypeError, ValueError):
            name, across, down = "", 1.0, 1.0
        area = screen_of(name).availableGeometry()
        center = QPoint(round(area.left() + across * (area.width() - 1)), round(area.top() + down * (area.height() - 1)))
        self.move(self._inside(center - self.rect().center()))

    def appear(self) -> None:
        if self.isVisible():
            return
        win.hide_from_capture(int(self.winId()))  # it isn't part of what the person sees on their screen
        self._lights_for = LIGHTING_UP[self._born_at > 0]
        self._born_at = time.monotonic()
        self._page_bright = None
        self.show()
        win.hide_from_capture(int(self.winId()))
        self.look_behind()
        self._run()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._clock.stop()

    # --- touching it --------------------------------------------------------------------------------

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.wake()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_wanted.emit(event.globalPosition().toPoint())
        elif event.button() == Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint()
            self._grip, self._last_x = self._press - self.pos(), self._press.x()

    def mouseDoubleClickEvent(self, event) -> None:
        """The first of the two clicks has done it already. The second would close what it opened."""

    def mouseMoveEvent(self, event) -> None:
        at = event.globalPosition().toPoint()
        if self._press is None:
            return self._petted(at.x())
        if not self._carried and (at - self._press).manhattanLength() < DRAG:
            return
        self._carried = True
        self._swing += (at.x() - self._last_x) * 0.9
        self._last_x = at.x()
        self.move(at - self._grip)
        self.wake()
        self.moved.emit()

    def _petted(self, x: int) -> None:
        """The mouse strokes it, back and forth, and it likes that."""
        way = (x > self._last_x) - (x < self._last_x)
        if abs(x - self._last_x) < 3:
            return
        self._last_x, now = x, time.monotonic()
        if way != self._stroke:
            self._stroke = way
            self._strokes = [at for at in self._strokes if now - at < 1.6] + [now]
            if len(self._strokes) >= 4:
                self._joy_until, self._awake_at = now + JOY, now
                if self.is_core and now - self._hop_at > PULSE:
                    self._hop_at = now  # it answers with a wave of light
                self._run()

    def mouseReleaseEvent(self, event) -> None:
        if self._press is None or event.button() != Qt.MouseButton.LeftButton:
            return
        carried, self._press, self._carried = self._carried, None, False
        self.settle() if carried else self.clicked.emit()

    def settle(self) -> None:
        """It has been put down here."""
        self.move(self._inside(self.pos()))
        self._hop_at = time.monotonic() - (0 if self.is_core else 0.42)  # it lands
        self._run()
        self.look_behind()
        self.dropped.emit()

    def closeEvent(self, event) -> None:
        event.ignore()
