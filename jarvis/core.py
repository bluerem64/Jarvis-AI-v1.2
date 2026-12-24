"""The core: Jarvis as in the films, a ball of clear glass with rings of light around a warm heart.

Drawn on the pet's canvas and living in its window (pet.py), so it sleeps, is dragged and talks like the animals do. There are no
ticks, numbers or dots: a few rings, each with a purpose, on planes of their own that shift a little as it looks at the mouse.
"""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient, QTransform

from .look import INK, ease_out, fade, mix, smooth

WIDTH, HEIGHT = 128, 136  # the pet's canvas
CENTER, BALL = QPointF(64, 68), 45.0
RIM, BANDS, ARCS, WAVE, HEART = 41.2, 35.0, 28.6, 20.5, 12.0  # the rings, from the outside in
GREY = QColor("#9AA3AD")
LOBES = ((5, 2.1, 0.8), (9, -2.9, 0.75), (14, 3.7, 0.45))  # of the voice: how many around, how fast, how strong


def draw(p: QPainter, finish, mood, now: float, level: float, deaf: bool, bright: bool) -> None:
    light, warm, deep, ink = QColor(finish.light), QColor(finish.middle), QColor(finish.dark), QColor(finish.trim)
    glow = warm  # what shines, on any page. Lines are drawn with light on dark pages, and on bright ones with ink
    if bright:
        light, warm, deep = mix(ink, deep, 0.35), mix(deep, ink, 0.22), mix(deep, warm, 0.45)
    if deaf:  # it can't hear, and shows that by having no color
        light, warm, deep, glow = (mix(c, mix(GREY, INK, 0.45) if bright else GREY, 0.85) for c in (light, warm, deep, glow))
    if mood.asking > 0.01 and not bright:
        warm = mix(warm, QColor("#FFD36B"), 0.7 * mood.asking)
    awake = 1 - mood.asleep
    born = max(0.0, min(1.0, mood.born))
    power = (0.42 + 0.58 * awake) * smooth(born * 1.6)
    voice = max(level * max(mood.speaking, mood.listening), 0.45 * mood.joy)
    breath = 0.5 + 0.5 * math.sin(now * (0.9 if max(mood.asleep, mood.vigil) > 0.5 else 1.7))
    calm = max(mood.asking, 0.0)  # everything comes to rest while he waits for a yes

    p.save()
    p.setOpacity((0.3 if bright else 0.5) * smooth(born * 2.2))
    p.drawImage(QRectF(0, 0, WIDTH, HEIGHT), _shadow())
    p.setOpacity(1)
    _put(p, "aura", glow, 63, power * (0.5 + 0.12 * breath + 0.7 * voice + 0.25 * mood.asking) * (0.8 if bright else 0.62))
    _ball(p, deep if bright else glow, ink, bright, smooth(born * 2.2), power * (0.7 + 0.3 * voice))

    def plane(depth: float, sway: float = 0.0, at: float = 0.0) -> None:
        """Farther in front, it shifts more, and each ring sways in space by itself. That is what makes it look like a hologram."""
        p.translate(CENTER.x() + mood.gaze_x * depth, CENTER.y() + mood.gaze_y * depth)
        if sway:
            axis = math.degrees(at) + mood.turned * 0.8
            p.rotate(axis)
            p.scale(1, 1 - sway * (0.6 + 0.4 * math.sin(mood.turned * 0.067 + at)) * (1 - calm))
            p.rotate(-axis)

    turn = mood.turned - 2 * mood.tilt  # slowly, in degrees, and along when it is swung around
    grown = [ease_out(born * 2.4 - 0.28 * i) for i in range(4)]

    p.save()  # the rim: a fine line all around, and a light that travels on it
    plane(-1.6)
    p.scale(0.86 + 0.14 * grown[0], 0.86 + 0.14 * grown[0])
    _line(p, RIM, 0.7, fade(warm, 0.42 * power))
    if deaf:
        pass
    elif calm < 0.99:
        length = 90 + 70 * mood.working + 40 * mood.listening
        _comet(p, RIM, 1.7, light, warm, -turn * 1.6 - 170 * mood.ran, length * grown[0], power * (0.7 + 0.3 * mood.working) * (1 - calm))
    if calm > 0.01:
        _line(p, RIM, 1.9, fade(mix(warm, light, 0.35 + 0.35 * breath), calm * (0.75 + 0.25 * breath)))
    p.restore()

    p.save()  # the bands: three broad pieces of frosted light, which turn the other way
    plane(0.8, 0.07, 0.4)
    gap = 26 - 20 * calm + 10 * mood.listening + 16 * mood.raised
    radius = BANDS + 1.2 * max(mood.listening, mood.raised) + 1.4 * voice
    for i in range(3):
        start = turn * 0.7 + 46 * mood.ran + i * 120 + gap / 2
        length = (120 - gap) * grown[1]
        _band(p, radius, 3.3, start, length, warm, deep, power * (0.52 + 0.14 * math.sin(now * 0.8 + i * 2.1) * awake + 0.3 * voice + 0.2 * calm))
    p.restore()

    p.save()  # two thin arcs, one long and one short, that chase each other
    plane(2.2, 0.16, 2.2)
    p.setBrush(Qt.BrushStyle.NoBrush)
    box = QRectF(-ARCS, -ARCS, 2 * ARCS, 2 * ARCS)
    for start, length, width, part in ((-turn * 1.3 - 80 * mood.ran, 205, 0.75, 0.6), (-turn * 1.3 - 80 * mood.ran + 236, 74, 1.3, 0.95)):
        p.setPen(QPen(fade(mix(warm, light, 0.4), power * part), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(box, round(start * 16), round((length + (360 - length) * calm) * grown[2] * 16))
    p.restore()

    p.save()  # his voice, or the person's
    plane(3.4, 0.05, 4.0)
    _voice(p, now, level, mood, light, warm, deep, power * grown[3], awake)
    p.restore()

    p.save()
    plane(4.4)
    _heart(p, QColor(finish.light), glow, QColor(finish.dark), warm, power * smooth(born * 1.4), breath, voice, mood, deaf)
    p.restore()

    if 0 < mood.pulse < 1 and not deaf:  # hello, done, or put down: one wave of light runs outward
        out = ease_out(mood.pulse)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(fade(light, 0.75 * (1 - out)), 2.4 * (1 - out) + 0.4))
        p.drawEllipse(CENTER, HEART + (BALL - HEART) * out, HEART + (BALL - HEART) * out)
    _glass(p, smooth(born * 2.2 - 0.4))
    p.restore()


@lru_cache(maxsize=64)
def _soft(kind: str, size: int) -> QImage:
    """Round, soft things that stay as they are, drawn once. In white, and colored where they are used."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    around = QRadialGradient(QPointF(size / 2, size / 2), size / 2)
    if kind == "smoke":  # the glass itself: thin in the middle and dense at its wall
        stops = ((0, 0.42), (0.55, 0.30), (0.82, 0.42), (0.965, 0.70), (1, 0.0))
    elif kind == "clear":  # on a bright page there is next to nothing of it
        stops = ((0, 0.10), (0.5, 0.07), (0.78, 0.15), (0.93, 0.34), (0.975, 0.62), (1, 0.0))
    elif kind == "lit":  # its heart lights it from within
        stops = tuple((r, 0.34 * (1 - smooth(r)) ** 1.6 + 0.10 * smooth((r - 0.7) / 0.27) * (r < 0.975)) for r in (i / 40 for i in range(41)))
    elif kind == "aura":  # nothing within the ball, and gone before the edge of the window
        stops = tuple((r, 0.0 if r < 0.66 else max(0.0, (1 - r) / 0.30) ** 2.6 if r > 0.70 else (r - 0.66) / 0.04) for r in (i / 50 for i in range(51)))
    else:  # a shadow
        stops = tuple((r, 1.0 if r < 0.72 else max(0.0, (1 - r) / 0.28) ** 1.7) for r in (i / 50 for i in range(51)))
    for at, alpha in stops:
        around.setColorAt(at, QColor.fromRgbF(1, 1, 1, alpha))
    p.setBrush(around)
    p.drawEllipse(QRectF(0, 0, size, size))
    p.end()
    return image


@lru_cache(maxsize=256)
def _tinted(kind: str, color: int) -> QImage:
    image = _soft(kind, 256).copy()
    p = QPainter(image)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(image.rect(), QColor.fromRgba(color))
    p.end()
    return image


def _put(p: QPainter, kind: str, color: QColor, radius: float, alpha: float) -> None:
    before = p.opacity()
    p.setOpacity(before * max(0.0, min(1.0, alpha)))
    # A few steps of each color are enough, so that a change of mood doesn't fill the memory with pictures
    rough = QColor(color.red() & 0xF8, color.green() & 0xF8, color.blue() & 0xF8)
    p.drawImage(QRectF(CENTER.x() - radius, CENTER.y() - radius, 2 * radius, 2 * radius), _tinted(kind, rough.rgba()))
    p.setOpacity(before)


@lru_cache(maxsize=1)
def _shadow() -> QImage:
    """It floats above the page. None of its shadow is seen through the ball, or clear glass would look dirty."""
    image = QImage(2 * WIDTH, 2 * HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(2, 2)
    at = CENTER + QPointF(0, 5)
    p.drawImage(QRectF(at.x() - 58, at.y() - 58, 116, 116), _tinted("shadow", QColor(0, 0, 0).rgba()))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("black"))
    p.drawEllipse(CENTER, BALL + 0.3, BALL + 0.3)
    p.end()
    return image


def _ball(p: QPainter, color: QColor, ink: QColor, bright: bool, alpha: float, lit: float) -> None:
    """Clear glass. On a dark or colorful page it is a little smoky, or the light in it would drown."""
    if bright:
        _put(p, "clear", mix(color, ink, 0.4), BALL * 1.03, alpha)
    else:
        _put(p, "smoke", mix(QColor("#0A0A0C"), ink, 0.35), BALL * 1.03, alpha)
    _put(p, "lit", color, BALL * 1.02, alpha * lit)


def _line(p: QPainter, radius: float, width: float, color: QColor) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(color, width))
    p.drawEllipse(QPointF(0, 0), radius, radius)


def _comet(p: QPainter, radius: float, width: float, light: QColor, warm: QColor, head: float, length: float, alpha: float) -> None:
    """A light with a long tail. `head` in degrees, counter-clockwise as Qt counts, and it moves clockwise."""
    if length < 2 or alpha < 0.01:
        return
    tail = QConicalGradient(QPointF(0, 0), head)
    part = length / 360
    for at, bit in ((0, 1.0), (0.12, 0.72), (0.4, 0.3), (0.75, 0.07), (1, 0.0)):
        tail.setColorAt(at * part, fade(mix(warm, light, bit), alpha * bit))
    if part < 0.99:
        tail.setColorAt(part + 0.002, fade(warm, 0))
        tail.setColorAt(0.999, fade(warm, 0))
    outer, inner, steps = [], [], max(8, round(length / 5))
    for i in range(steps + 1):  # it tapers
        a, half = math.radians(head + length * i / steps), width / 2 * (1 - 0.8 * i / steps)
        outer.append(QPointF(math.cos(a), -math.sin(a)) * (radius + half))
        inner.append(QPointF(math.cos(a), -math.sin(a)) * (radius - half))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(tail))
    p.drawPolygon(QPolygonF(outer + inner[::-1]))
    at = QPointF(math.cos(math.radians(head)), -math.sin(math.radians(head))) * radius
    spark = QRadialGradient(at, 5.5)
    spark.setColorAt(0, fade(light, 0.85 * alpha))
    spark.setColorAt(0.25, fade(warm, 0.4 * alpha))
    spark.setColorAt(1, fade(warm, 0))
    p.setBrush(spark)
    p.drawEllipse(at, 5.5, 5.5)


def _band(p: QPainter, radius: float, width: float, start: float, length: float, warm: QColor, deep: QColor, alpha: float) -> None:
    """A broad piece of a ring, brighter along its outer edge, and round at its ends."""
    if length < 1:
        return
    path = QPainterPath()
    box = QRectF(-radius, -radius, 2 * radius, 2 * radius)
    path.arcMoveTo(box, start)
    path.arcTo(box, start, length)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(fade(deep, 0.62 * alpha), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(path)
    edge = QPainterPath()
    rim = box.adjusted(-width / 2 + 0.45, -width / 2 + 0.45, width / 2 - 0.45, width / 2 - 0.45)
    edge.arcMoveTo(rim, start)
    edge.arcTo(rim, start, length)
    p.setPen(QPen(fade(warm, min(1.0, 1.5 * alpha)), 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(edge)


def _voice(p: QPainter, now: float, level: float, mood, light: QColor, warm: QColor, deep: QColor, alpha: float, awake: float) -> None:
    """A ring that takes the shape of what is said: his voice swells out of it, the person's goes in. In silence it is just a ring."""
    loud = 7.5 * level * max(mood.speaking, mood.listening) + (1.6 + 0.5 * math.sin(now * 2.2)) * mood.working
    loud *= 1 - 0.95 * mood.asking
    way = 1 if mood.speaking + mood.working >= mood.listening else -0.8
    dim = alpha * (0.45 + 0.55 * awake)
    if loud > 0.05:
        ring = QPainterPath()
        ring.addEllipse(QPointF(0, 0), WAVE, WAVE)
        for phase, color, part in ((2.4, deep, 0.42), (1.1, warm, 0.40), (0.0, mix(warm, light, 0.5), 0.34)):  # three veils on top of each other
            path, steps = QPainterPath(), 120
            for i in range(steps + 1):
                a = math.tau * i / steps
                swing = sum(strength * math.sin(n * a + speed * now * 1.5 + phase * n) for n, speed, strength in LOBES)
                r = WAVE + way * loud * max(0.0, 0.42 + 0.34 * swing)
                at = QPointF(math.cos(a) * r, math.sin(a) * r)
                path.lineTo(at) if i else path.moveTo(at)
            path.closeSubpath()
            path.addPath(ring)  # only what is between the two
            p.setBrush(fade(color, dim * part))
            p.setPen(QPen(fade(color, dim * min(1.0, 0.5 * loud) * 0.7), 0.6))
            p.drawPath(path)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(fade(mix(warm, light, 0.6), dim), 1.1))
    p.drawEllipse(QPointF(0, 0), WAVE, WAVE)


def _heart(p: QPainter, light: QColor, warm: QColor, deep: QColor, line: QColor, power: float, breath: float, voice: float, mood, deaf: bool) -> None:
    if deaf:  # an empty ring: nobody is listening
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(fade(line, 0.8 * power), 1.5))
        p.drawEllipse(QPointF(0, 0), HEART * 0.55, HEART * 0.55)
        return
    size = HEART * (1.0 + 0.05 * breath + 0.42 * voice - 0.16 * mood.working - 0.12 * mood.asleep)
    haze = QRadialGradient(QPointF(0, 0), size * 1.75)
    for at, color, alpha in ((0, warm, 0.62), (0.42, warm, 0.36), (0.7, deep, 0.14), (1, deep, 0.0)):
        haze.setColorAt(at, fade(color, alpha * power))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(haze)
    p.drawEllipse(QPointF(0, 0), size * 1.75, size * 1.75)
    core = QRadialGradient(QPointF(0, 0), size)
    white = mix(light, QColor("white"), 0.65)
    for at, color, alpha in ((0, white, 1.0), (0.26, white, 0.96), (0.46, light, 0.8), (0.72, warm, 0.34), (1, warm, 0.0)):
        core.setColorAt(at, fade(color, alpha * power * (0.72 if mood.asleep > 0.5 else 1.0)))
    p.setBrush(core)
    p.drawEllipse(QPointF(0, 0), size, size)


@lru_cache(maxsize=1)
def _reflections() -> QImage:
    """What makes it glass: a lamp from the upper left, its thin edge, and a little light that comes out below."""
    scale = 4
    image = QImage(WIDTH * scale, HEIGHT * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(scale, scale)
    p.setBrush(Qt.BrushStyle.NoBrush)
    edge = QLinearGradient(CENTER - QPointF(BALL, BALL) * 0.75, CENTER + QPointF(BALL, BALL) * 0.75)
    for at, alpha in ((0, 0.9), (0.28, 0.34), (0.55, 0.08), (0.8, 0.12), (1, 0.42)):
        edge.setColorAt(at, QColor.fromRgbF(1, 1, 1, alpha))
    p.setPen(QPen(QBrush(edge), 0.9))
    p.drawEllipse(CENTER, BALL, BALL)
    ball = QPainterPath()
    ball.addEllipse(CENTER, BALL - 1.6, BALL - 1.6)
    crescent = ball.subtracted(ball.translated(1.5, 3.7))  # the lamp
    along = QConicalGradient(CENTER, 122)
    for at, alpha in ((0, 0.8), (0.06, 0.5), (0.13, 0.0), (0.87, 0.0), (0.94, 0.45), (1, 0.8)):
        along.setColorAt(at, QColor.fromRgbF(1, 1, 1, alpha))
    p.fillPath(crescent, QBrush(along))
    below = ball.subtracted(ball.translated(-1.4, -3.4))
    along = QConicalGradient(CENTER, 300)
    for at, alpha in ((0, 0.24), (0.1, 0.1), (0.18, 0.0), (0.82, 0.0), (0.9, 0.1), (1, 0.24)):
        along.setColorAt(at, QColor.fromRgbF(1, 1, 1, alpha))
    p.fillPath(below, QBrush(along))
    p.end()
    return image


def _glass(p: QPainter, alpha: float) -> None:
    before = p.opacity()
    p.setOpacity(before * max(0.0, min(1.0, alpha)))
    p.drawImage(QRectF(0, 0, WIDTH, HEIGHT), _reflections())
    p.setOpacity(before)
