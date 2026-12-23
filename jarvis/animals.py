"""The animals Jarvis can be: a kitten, a fox, a bunny and a panda, drawn like small velvet figures in studio light.

They share one body. What makes each its own is the head's outline, the ears, the tail and the markings. Around the neck is a
gem that glows, which is the reactor of the Iron Man films, on a collar, a scarf or a bow. The moods are those of `pet.Mood`, and the units those of its canvas.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from .look import fade, mix

if TYPE_CHECKING:
    from .pet import Finish, Mood

HEAD, FEET = QPointF(64, 60), QPointF(64, 121)
WHITE, BLACK = QColor("white"), QColor("black")
NONE, ROUND = Qt.PenStyle.NoPen, Qt.PenCapStyle.RoundCap


def glow(p: QPainter, at: QPointF, radius: float, color: QColor, alpha: float, flat: float = 1.0) -> None:
    p.save()
    p.translate(at)
    p.scale(1, flat)
    soft = QRadialGradient(QPointF(0, 0), radius)
    for stop, part in ((0, 1.0), (0.35, 0.5), (0.7, 0.13), (1, 0.0)):
        soft.setColorAt(stop, fade(color, alpha * part))
    p.setPen(NONE)
    p.setBrush(soft)
    p.drawEllipse(QPointF(0, 0), radius, radius)
    p.restore()


def _curve(*points: tuple[float, float], mirrored: bool = False) -> QPainterPath:
    """A start, and then three points for each curve. Mirrored: only the right half is given, from top to bottom."""
    path = QPainterPath(QPointF(*points[0]))
    for i in range(1, len(points), 3):
        path.cubicTo(*(QPointF(*point) for point in points[i:i + 3]))
    if mirrored:
        back = [(-x, y) for x, y in points[::-1]]
        for i in range(1, len(back), 3):
            path.cubicTo(*(QPointF(*point) for point in back[i:i + 3]))
    path.closeSubpath()
    return path


# Around the middle of the head. Widest below the middle, as a baby's is.
HEADS = {
    "cat": _curve((0, -25), (21, -26), (35.5, -14), (35.5, 4), (35.5, 20), (19, 26.5), (0, 26.5), mirrored=True),
    "fox": _curve((0, -24), (20, -25), (33, -14), (37, 5), (32, 15), (15, 28), (0, 28), mirrored=True),
    "bunny": _curve((0, -25), (19, -26), (32, -14), (33, 4), (34, 20), (18, 27), (0, 27), mirrored=True),
    "panda": _curve((0, -26), (23, -27), (37, -14), (37, 3), (37, 20), (20, 27), (0, 27), mirrored=True),
}
# Around the point where they grow out of the head, upright.
EARS = {
    "cat": (_curve((-11.5, 5), (-10.5, -9), (-5, -20), (-1.5, -21.5), (2.5, -22), (10, -9), (12, 5), (6, 9), (-6, 9), (-11.5, 5)), 23, -17, 18),
    "fox": (_curve((-11, 5), (-10.5, -11), (-4, -25), (-0.5, -27), (3.5, -26), (10.5, -11), (12, 5), (6, 9), (-6, 9), (-11, 5)), 22, -15, 20),
    "bunny": (_curve((-6, 6), (-10.5, -10), (-8.5, -30), (0, -31), (8.5, -30), (10.5, -10), (6, 6), (3, 9), (-3, 9), (-6, 6)), 13, -19, 9),
    "panda": (_curve((-10.5, 0), (-10.5, -14), (10.5, -14), (10.5, 0), (10.5, 12), (-10.5, 12), (-10.5, 0)), 27, -19, 20),
}
BODY = _curve((64, 78), (77, 78), (88, 101), (87, 111), (86, 121), (76, 122), (64, 122), (52, 122), (42, 121), (41, 111), (40, 101), (51, 78), (64, 78))
BELLY = _curve((64, 88), (73, 88), (78, 102), (77, 110), (76, 119), (70, 121), (64, 121), (58, 121), (52, 119), (51, 110), (50, 102), (55, 88), (64, 88))
CHEEKS = _curve((0, 5), (5, 5), (8, -3), (19, -2), (30, -1), (36, 2), (39, 5), (32, 15), (15, 29), (0, 29), mirrored=True)
LEG = _curve((-5.4, 0), (-5.4, -6), (5.4, -6), (5.4, 0), (6, 9), (6.8, 14), (6.6, 18.5), (6.4, 23.6), (-6.4, 23.6), (-6.6, 18.5), (-6.8, 14), (-6, 9), (-5.4, 0))
TUFT = _curve((-2.6, 2), (-3.4, -3), (-1, -6.5), (3.2, -7.5), (1.6, -4), (2.4, -1), (2.6, 2), (1, 3), (-1, 3), (-2.6, 2))
BRUSH = _curve((0, 0), (12, 2), (27, -6), (29, -22), (30, -34), (22, -45), (14, -47), (17, -38), (7, -30), (3, -20), (-1, -11), (-4, -4), (0, 0))

LEATHER = QColor("#23262E")
STONE = {"scarf": 31.5, "bow": 32.4}  # how far below the middle of the head the gem sits
SCARF = _curve((0, 14), (12, 14), (23, 14), (23.5, 21), (24, 29), (12, 38), (0, 38), mirrored=True)
SCARF_END = _curve((-4.4, -2), (-2, -3.5), (2, -3.5), (4.4, -2), (5, 5), (5.4, 12), (5.6, 20), (2, 21), (-2, 21), (-5.6, 20), (-5.4, 12), (-5, 5), (-4.4, -2))
LOOP = _curve((1, 0), (4, -6), (11, -10), (16, -8), (19, -6.5), (19, 6), (16, 7.5), (11, 9.5), (4, 5.5), (1, 0))
INSIDE = _curve((13, -4.6), (16.4, -6), (17.6, -3.4), (17.4, 0), (17.2, 3.6), (15.8, 5.4), (13, 4.2), (14.6, 2), (14.6, -2.4), (13, -4.6))
RIBBON = _curve((0.5, 1), (4, 4), (6, 9), (7, 16.5), (8.5, 14.6), (9.6, 14.6), (12, 15.6), (11.5, 9), (8, 3), (2.5, -0.5), (1.5, -0.5), (1, 0), (0.5, 1))


def _velvet(p: QPainter, shape: QPainterPath, light: QColor, middle: QColor, dark: QColor, glint: float = 1.0) -> None:
    """Soft, short fur: lit from the upper left, dark where it turns away, and with a fine bright rim."""
    box = shape.boundingRect()
    size = max(box.width(), box.height())
    base = QRadialGradient(QPointF(box.left() + box.width() * 0.34, box.top() + box.height() * 0.2), size * 0.95)
    for at, color in ((0, light), (0.4, middle), (0.78, mix(middle, dark, 0.55)), (1, dark)):
        base.setColorAt(at, color)
    tone = middle.lightnessF()  # fur has no hard edge, but white has to show on a white page, and black on a black one
    edge = fade(mix(middle, dark, 0.8), 0.5) if tone > 0.8 else fade(mix(middle, WHITE, 0.4), 0.42) if tone < 0.25 else fade(middle, 0.35)
    p.setPen(QPen(edge, 1.0))
    p.setBrush(base)
    p.drawPath(shape)
    p.save()
    p.setClipPath(shape)
    rim = QLinearGradient(box.topLeft(), box.bottomRight())
    for at, alpha in ((0, 0.8), (0.28, 0.35), (0.5, 0.0), (0.8, 0.0), (1, 0.3)):
        rim.setColorAt(at, fade(WHITE, alpha * glint))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for width, part in ((5.0, 0.22), (2.0, 0.5)):
        p.setOpacity(p.opacity() * part)
        p.strokePath(shape, QPen(QBrush(rim), width))
        p.setOpacity(p.opacity() / part)
    p.restore()


def draw(p: QPainter, finish: Finish, mood: Mood, now: float, level: float, deaf: bool, gem: QColor, light: float) -> None:
    """`p` has already been moved, tilted and squeezed as the mood wants. The halo and the orbit are drawn by the pet."""
    light_, middle, dark = QColor(finish.light), QColor(finish.middle), QColor(finish.dark)
    kind, legs = finish.kind, QColor(finish.tip) if finish.kind == "panda" else middle
    breath = 1 + 0.012 * math.sin(now * (1.15 if mood.asleep > 0.5 else 1.9))
    _tail(p, finish, mood, now)
    p.save()
    p.translate(FEET)
    p.scale(breath, 2 - breath)
    p.translate(-FEET)
    _velvet(p, BODY, light_, middle, dark, 0.7)
    soft = QRadialGradient(QPointF(62, 100), 22)
    soft.setColorAt(0, QColor(finish.soft))
    soft.setColorAt(0.7, fade(QColor(finish.soft), 0.75))
    soft.setColorAt(1, fade(QColor(finish.soft), 0))
    p.fillPath(BELLY, soft)
    if kind == "panda":
        _band(p, QColor(finish.tip))
    under = QLinearGradient(0, 80, 0, 97)  # the head's shadow
    under.setColorAt(0, fade(mix(dark, BLACK, 0.55), 0.6))
    under.setColorAt(1, fade(dark, 0))
    p.fillPath(BODY, under)
    p.restore()
    wave = mood.wave * (138 + 16 * math.sin(now * 13))
    for side in (-1, 1):
        up = max(62 * mood.raised, wave if side == 1 else 0)
        if up < 40:
            _leg(p, finish, legs, side, up)
    down = 7.5 * mood.asleep - 1.5 * mood.listening
    p.save()
    p.translate(HEAD.x() + mood.gaze_x * 1.6, HEAD.y() + mood.gaze_y * 1.2 + down)
    p.rotate(mood.gaze_x * 2.5 + 3 * mood.asleep)
    neck = {"scarf": _scarf, "bow": _bow}.get(finish.wears, _collar)
    neck(p, finish, mood, now, down)
    _stone(p, finish, mood, now, level, gem, light, QPointF(0, STONE.get(finish.wears, 32.6) - down * 0.4))
    _ears(p, finish, mood, now, deaf)
    if finish.wears == "headphones":
        _headband(p, finish)
    _head(p, finish, mood, now, level, gem)
    if finish.wears == "headphones":
        _cups(p, finish, mood, level, gem, deaf)
    p.restore()
    for side in (-1, 1):
        up = max(62 * mood.raised, wave if side == 1 else 0)
        if up >= 40:
            _leg(p, finish, legs, side, up)


def _band(p: QPainter, dark: QColor) -> None:
    """The dark shoulders of a panda."""
    p.save()
    p.setClipPath(BODY)
    shade = QLinearGradient(0, 78, 0, 104)
    shade.setColorAt(0, mix(dark, WHITE, 0.16))
    shade.setColorAt(1, dark)
    band = QPainterPath(QPointF(36, 76))
    band.lineTo(92, 76)
    band.lineTo(92, 101)
    band.quadTo(QPointF(64, 95), QPointF(36, 101))
    p.fillPath(band, shade)
    p.restore()


def _leg(p: QPainter, finish: Finish, color: QColor, side: int, up: float) -> None:
    """A front paw. It stands, or waves beside the head."""
    p.save()
    high = min(1.0, up / 90)
    p.translate(64 + side * (9.4 + 7 * high), 98.5 - 2.5 * high)
    p.rotate(-side * up)
    dark = mix(color, BLACK, 0.3) if finish.kind == "panda" else mix(QColor(finish.middle), QColor(finish.dark), 0.75)
    if up < 40:  # it grows out of the body: nothing to see above, and rounder and rounder toward the paw
        panda = finish.kind == "panda"  # whose legs are black all the way up
        for shade, inset in ((mix(color, dark, 0.8), 0.0), (mix(color, QColor(finish.light), 0.12 if panda else 0.25), 1.3)):
            fur = QLinearGradient(0, 0, 0, 13)
            fur.setColorAt(0, fade(shade, 0.9 if panda else 0))
            fur.setColorAt(1, fade(shade, 0.9 if inset else 0.65))
            p.save()
            p.translate(-side * 0.5 * inset - 0.3 * inset, -0.4 * inset)
            p.scale(1 - 0.12 * inset, 1 - 0.02 * inset)
            p.fillPath(LEG, fur)
            p.restore()
    else:
        _velvet(p, LEG, mix(color, WHITE, 0.3 if finish.kind != "panda" else 0.2), color, dark, 0.5)
    if finish.sock:
        p.save()
        p.setClipPath(LEG)
        sock = QLinearGradient(0, 9, 0, 14)
        sock.setColorAt(0, fade(QColor(finish.sock), 0))
        sock.setColorAt(1, QColor(finish.sock))
        p.fillRect(QRectF(-9, 8, 18, 17), sock)
        p.restore()
    if up > 90:  # the pads
        p.setPen(NONE)
        p.setBrush(QColor(finish.inner))
        p.drawEllipse(QPointF(0, 16.4), 2.7, 2.3)
        for x, y in ((-3.3, 19.4), (0, 20.8), (3.3, 19.4)):
            p.drawEllipse(QPointF(x, y), 1.15, 1.2)
    else:
        p.setPen(QPen(fade(QColor(finish.dark), 0.5), 0.8, Qt.PenStyle.SolidLine, ROUND))
        for x in (-2.1, 2.1):
            p.drawLine(QPointF(x, 19.6), QPointF(x, 22))
    p.restore()


def _tail(p: QPainter, finish: Finish, mood: Mood, now: float) -> None:
    """It says a lot: slow while nothing happens, quick with joy, and around the body in sleep."""
    fast = 9 if mood.joy > 0.5 or mood.wave > 0.3 else 1.6 + 1.4 * mood.listening
    sway = math.sin(now * fast) * (1 - 0.8 * mood.asleep) * (0.5 if mood.working > 0.5 else 1)
    light, middle, dark = QColor(finish.light), QColor(finish.middle), QColor(finish.dark)
    p.save()
    if finish.kind == "cat":
        p.translate(82, 115)
        p.rotate(4 * sway)
        rest = mood.asleep
        def at(awake: tuple[float, float], lying: tuple[float, float]) -> QPointF:
            return QPointF(awake[0] + (lying[0] - awake[0]) * rest, awake[1] + (lying[1] - awake[1]) * rest)
        path = QPainterPath(QPointF(-4, 1))
        path.cubicTo(QPointF(10, 4), at((24, 0), (19, 4)), at((21, -14), (27, 0)))
        path.cubicTo(at((19 + sway, -22), (31, -2.5)), at((15 + 3 * sway, -27), (32, -7)), at((22 + 5 * sway, -33), (28, -9.5)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        rim = mix(middle, WHITE, 0.3) if middle.lightnessF() < 0.25 else mix(middle, dark, 0.5)
        for width, color, off in ((8.4, rim, 0.0), (7.0, mix(middle, dark, 0.14), 0.35), (5.0, middle, 0.8),
                                  (2.2, fade(light, 0.6), 1.7)):
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, ROUND, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path.translated(-off, -off * 0.6))
        if finish.tip:
            end = path.pointAtPercent(1)
            _dip(p, path, end, QColor(finish.tip))
    elif finish.kind == "fox":
        p.translate(80, 118 - 5 * mood.asleep)
        p.rotate(5 * sway + 30 * mood.asleep)
        _velvet(p, BRUSH, light, middle, dark, 0.7)
        p.setClipPath(BRUSH)
        tip = QRadialGradient(QPointF(19, -46), 21)
        tip.setColorAt(0, QColor(finish.soft))
        tip.setColorAt(0.72, QColor(finish.soft))
        tip.setColorAt(1, fade(QColor(finish.soft), 0))
        p.fillPath(BRUSH, tip)
    elif finish.kind == "bunny":
        puff = QPainterPath()
        puff.addEllipse(QPointF(88 + sway, 113), 7.5, 7)
        _velvet(p, puff, WHITE, QColor(finish.soft), middle, 0.6)
    p.restore()


def _dip(p: QPainter, path: QPainterPath, end: QPointF, color: QColor) -> None:
    """The last bit of a cat's tail, as if dipped in its markings' color."""
    ink = QRadialGradient(end, 13)
    ink.setColorAt(0, fade(color, 0.85))
    ink.setColorAt(0.5, fade(color, 0.6))
    ink.setColorAt(1, fade(color, 0))
    p.setPen(QPen(QBrush(ink), 7.2, Qt.PenStyle.SolidLine, ROUND, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(path)


def _ears(p: QPainter, finish: Finish, mood: Mood, now: float, deaf: bool) -> None:
    shape, across, high, turn = EARS[finish.kind]
    light, middle, dark = QColor(finish.light), QColor(finish.middle), QColor(finish.dark)
    if finish.kind == "panda":
        middle = QColor(finish.tip)
        light, dark = mix(middle, WHITE, 0.28), mix(middle, BLACK, 0.4)
    long = finish.kind == "bunny"
    droop = max(0.55 * mood.asleep, 0.8 * deaf) * (66 if long else 46)
    for side in (-1, 1):
        beat = (now * 0.31 + 0.37 * (side == 1)) % 1  # one of them twitches now and then
        twitch = math.sin(beat / 0.05 * math.pi) * 9 * (1 - mood.asleep) if beat < 0.05 else 0.0
        rest = turn + droop + twitch - 7 * mood.listening * (1 - mood.asleep) + (10 if long and side == 1 else 0) + 5 * mood.joy
        p.save()
        p.translate(side * across, high)
        p.rotate(side * rest)
        p.scale(side, 1 + 0.05 * mood.listening)
        _velvet(p, shape, light, middle, dark, 0.8)
        if finish.kind != "panda":
            p.save()
            p.translate(0.6, 1.5 if long else 2.5)
            p.scale(0.56 if long else 0.62, 0.8 if long else 0.7)
            box = shape.boundingRect()
            inner = QLinearGradient(0, box.top(), 0, box.bottom())
            inner.setColorAt(0, mix(QColor(finish.inner), WHITE, 0.25))
            inner.setColorAt(1, mix(QColor(finish.inner), dark, 0.35))
            p.fillPath(shape, inner)
            p.restore()
        if finish.tip and finish.kind != "panda":
            p.setClipPath(shape)
            box = shape.boundingRect()
            tip = QLinearGradient(0, box.top(), 0, box.top() + 15)
            tip.setColorAt(0.45, QColor(finish.tip))
            tip.setColorAt(1, fade(QColor(finish.tip), 0))
            p.fillPath(shape, tip)
        p.restore()


def _across(metal: QColor, half: float) -> QBrush:
    """Polished metal, from one side to the other."""
    shine = QLinearGradient(-half, 0, half, 0)
    for at, color in ((0, mix(metal, BLACK, 0.45)), (0.3, mix(metal, WHITE, 0.6)), (0.55, metal), (1, mix(metal, BLACK, 0.5))):
        shine.setColorAt(at, color)
    return QBrush(shine)


def _neck(down: float) -> QPainterPath:
    band = QPainterPath(QPointF(-17, 21 - down * 0.4))
    band.quadTo(QPointF(0, 35 - down * 0.4), QPointF(17, 21 - down * 0.4))
    return band


def _collar(p: QPainter, finish: Finish, mood: Mood, now: float, down: float) -> None:
    """A fine metal band."""
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.strokePath(_neck(down), QPen(fade(BLACK, 0.22), 4.6))
    p.strokePath(_neck(down), QPen(_across(QColor(finish.trim), 17), 3.1))


def _stone(p: QPainter, finish: Finish, mood: Mood, now: float, level: float, gem: QColor, light: float, at: QPointF) -> None:
    """The gem, which shines brighter while he speaks and turns while he works."""
    pulse = light * (0.8 + 0.5 * level * max(mood.speaking, mood.listening))
    glow(p, at, 13 + 6 * level * mood.speaking, gem, 0.75 * pulse)
    p.setPen(QPen(_across(QColor(finish.trim), 17), 1.4))
    stone = QRadialGradient(at + QPointF(-1.2, -1.4), 5.6)
    for stop, color in ((0, WHITE), (0.35, mix(gem, WHITE, 0.45)), (1, mix(gem, BLACK, 0.4))):
        stone.setColorAt(stop, color)
    p.setBrush(stone)
    p.drawEllipse(at, 4.4, 4.4)
    if mood.working > 0.01:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(fade(WHITE, 0.9 * mood.working), 1, Qt.PenStyle.SolidLine, ROUND))
        for i in range(3):
            p.drawArc(QRectF(at.x() - 2.7, at.y() - 2.7, 5.4, 5.4), round((-now * 260 + i * 120) * 16), 62 * 16)


def _cloth(p: QPainter, shape: QPainterPath, color: QColor, ribs: float) -> None:
    """Cashmere: soft like the fur, with fine ribs. `ribs`: how they lean."""
    _velvet(p, shape, mix(color, WHITE, 0.34), color, mix(color, BLACK, 0.5), 0.45)
    p.save()
    p.setClipPath(shape)
    box = shape.boundingRect()
    x = box.left() - abs(ribs) * 14
    while x < box.right() + abs(ribs) * 14:
        for off, shade in ((0.0, fade(BLACK, 0.13)), (0.8, fade(WHITE, 0.13))):
            p.setPen(QPen(shade, 0.7))
            p.drawLine(QPointF(x + off, box.top()), QPointF(x + off + ribs * box.height(), box.bottom()))
        x += 2.3
    p.restore()


def _scarf(p: QPainter, finish: Finish, mood: Mood, now: float, down: float) -> None:
    """Wound around the neck, with one end that swings a little. The gem is a brooch on it."""
    color = QColor(finish.wool)
    p.save()
    p.translate(0, -down * 0.4)
    p.save()
    p.translate(-8.5, 29)
    p.rotate(9 + 2.5 * math.sin(now * 1.7) + 5 * mood.joy * math.sin(now * 9))
    p.setPen(QPen(mix(color, BLACK, 0.12), 1.1, Qt.PenStyle.SolidLine, ROUND))
    for i in range(6):  # the fringe
        p.drawLine(QPointF(-4.3 + i * 1.72, 19.5), QPointF(-4.8 + i * 1.92, 23.8))
    _cloth(p, SCARF_END, color, 0)
    p.restore()
    p.save()
    p.translate(0, 1.4)
    p.fillPath(SCARF, fade(BLACK, 0.2))
    p.restore()
    _cloth(p, SCARF, color, -0.35)
    fold = QPainterPath(QPointF(-20, 23.5))
    fold.quadTo(QPointF(-2, 36), QPointF(19.5, 24.5))
    p.strokePath(fold, QPen(fade(mix(color, BLACK, 0.7), 0.4), 1.2, Qt.PenStyle.SolidLine, ROUND))
    p.strokePath(fold.translated(0, 1.1), QPen(fade(WHITE, 0.2), 0.8, Qt.PenStyle.SolidLine, ROUND))
    p.restore()


def _bow(p: QPainter, finish: Finish, mood: Mood, now: float, down: float) -> None:
    """A silk ribbon, tied in front. The gem holds it together."""
    color = QColor(finish.silk)
    light, deep = mix(color, WHITE, 0.5), mix(color, BLACK, 0.45)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.strokePath(_neck(down), QPen(fade(BLACK, 0.22), 5.4))
    p.strokePath(_neck(down), QPen(_across(color, 17), 4.0))
    p.save()
    p.translate(0, 32.4 - down * 0.4)
    flutter = 1.6 * math.sin(now * 1.7) + 6 * mood.joy * math.sin(now * 9)
    for shape, turn in ((RIBBON, 0.5), (LOOP, 1.0)):
        for side in (-1, 1):
            p.save()
            p.scale(side, 1)
            p.rotate(flutter * turn * 0.6 * side)
            p.save()
            p.translate(0, 1.2)
            p.fillPath(shape, fade(BLACK, 0.18))
            p.restore()
            silk = QLinearGradient(0, -7, 9, 12) if shape is LOOP else QLinearGradient(0, 0, 8, 15)
            for at, shade in ((0, deep), (0.24, color), (0.42, light), (0.56, color), (0.85, deep), (1, color)):
                silk.setColorAt(at, shade)
            p.setPen(QPen(fade(mix(color, WHITE, 0.35), 0.7), 0.7))
            p.setBrush(silk)
            p.drawPath(shape)
            if shape is LOOP:  # the inside of the loop, and the folds toward the knot
                p.fillPath(INSIDE, fade(deep, 0.85))
                p.setPen(QPen(fade(deep, 0.6), 0.8, Qt.PenStyle.SolidLine, ROUND))
                for y in (-1.6, 1.4):
                    p.drawLine(QPointF(4.6, y * 0.6), QPointF(9.5, y * 1.6))
            p.restore()
    p.restore()


def _headband(p: QPainter, finish: Finish) -> None:
    half = HEADS[finish.kind].boundingRect().width() / 2
    band = QPainterPath(QPointF(-half, 0))
    band.cubicTo(QPointF(-half + 4, -37), QPointF(half - 4, -37), QPointF(half, 0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.strokePath(band, QPen(fade(BLACK, 0.25), 6.4))
    p.strokePath(band, QPen(LEATHER, 5.2))
    p.strokePath(band.translated(0, -1.0), QPen(_across(QColor(finish.trim), half), 2.4))


def _cups(p: QPainter, finish: Finish, mood: Mood, level: float, gem: QColor, deaf: bool) -> None:
    """The rings on them are lit while he listens, and dark while the microphone is off."""
    half, metal = HEADS[finish.kind].boundingRect().width() / 2, QColor(finish.trim)
    lit = 0.0 if deaf else 0.35 + 0.65 * mood.listening + 0.3 * level * mood.speaking
    for side in (-1, 1):
        p.save()
        p.translate(side * (half + 0.6), 4)
        p.scale(side, 1)
        p.setPen(NONE)
        cushion = QLinearGradient(-5, 0, 3, 0)
        cushion.setColorAt(0, mix(LEATHER, WHITE, 0.22))
        cushion.setColorAt(1, mix(LEATHER, BLACK, 0.4))
        p.setBrush(cushion)
        p.drawRoundedRect(QRectF(-5.2, -11.5, 8.6, 23), 4.3, 6)
        shell = QLinearGradient(0, -10, 0, 10)
        for at, color in ((0, mix(metal, WHITE, 0.7)), (0.35, metal), (1, mix(metal, BLACK, 0.45))):
            shell.setColorAt(at, color)
        p.setBrush(shell)
        p.drawRoundedRect(QRectF(0.4, -9.6, 6.6, 19.2), 3.3, 6)
        if lit > 0.05:
            glow(p, QPointF(5, 0), 9 + 5 * mood.listening, gem, 0.55 * lit, 1.5)
        p.setPen(QPen(mix(QColor("#26303A"), mix(gem, WHITE, 0.3), min(1.0, lit)), 1.5, Qt.PenStyle.SolidLine, ROUND))
        p.drawLine(QPointF(4.4, -5), QPointF(4.4, 5))
        p.restore()


def _head(p: QPainter, finish: Finish, mood: Mood, now: float, level: float, gem: QColor) -> None:
    shape = HEADS[finish.kind]
    if finish.kind != "panda":  # a tuft of hair between the ears
        for turn, across, size in ((-24, -3.4, 0.75), (30, 3.2, 0.8), (2, 0, 1.0)):
            p.save()
            p.translate(across, -23.6)
            p.rotate(turn)
            p.scale(size, size)
            _velvet(p, TUFT, QColor(finish.light), QColor(finish.middle), mix(QColor(finish.middle), QColor(finish.dark), 0.5), 0.5)
            p.restore()
    light, middle, dark, inner = QColor(finish.light), QColor(finish.middle), QColor(finish.dark), QColor(finish.inner)
    _velvet(p, shape, light, middle, dark)
    p.save()
    p.setClipPath(shape)
    if finish.kind == "fox":
        p.setPen(NONE)
        fade_in = QLinearGradient(0, -3, 0, 5)
        fade_in.setColorAt(0, fade(QColor(finish.soft), 0.3))
        fade_in.setColorAt(1, QColor(finish.soft))
        p.fillPath(CHEEKS, fade_in)
    elif finish.kind == "panda":
        for side in (-1, 1):
            p.save()
            p.translate(side * 16, 5.5)
            p.rotate(side * -24)
            patch = QRadialGradient(QPointF(0, 0), 13)
            patch.setColorAt(0.0, QColor(finish.tip))
            patch.setColorAt(0.8, QColor(finish.tip))
            patch.setColorAt(1, fade(QColor(finish.tip), 0))
            p.scale(0.84, 1)
            p.setPen(NONE)
            p.setBrush(patch)
            p.drawEllipse(QPointF(0, 0), 13, 13)
            p.restore()
    else:  # a paler muzzle, and for some cats stripes on the forehead
        glow(p, QPointF(0, 17), 21, QColor(finish.soft), 0.85, 0.66)
        if finish.tip:
            p.setPen(QPen(fade(QColor(finish.tip), 0.55), 2.7, Qt.PenStyle.SolidLine, ROUND))
            for x, top, bottom in ((-7, -21, -14), (0, -23, -12.5), (7, -21, -14)):
                p.drawLine(QPointF(x * 1.1, top), QPointF(x * 0.8, bottom))
    shade = QLinearGradient(0, 17, 0, 28)  # it turns away at the chin
    shade.setColorAt(0, fade(dark, 0))
    shade.setColorAt(1, fade(dark, 0.4))
    p.fillPath(shape, shade)
    glow(p, QPointF(-10, -20), 25, WHITE, 0.32, 0.42)  # the studio lamp
    p.restore()

    blush = 0.42 + 0.3 * mood.joy + 0.12 * mood.speaking
    for side in (-1, 1):
        glow(p, QPointF(side * 23.5, 14.5), 8.5, QColor("#FF7E8B"), blush, 0.72)
    if finish.kind == "cat":
        p.setPen(QPen(fade(mix(light, WHITE, 0.6) if QColor(finish.middle).lightnessF() < 0.5 else dark, 0.5), 0.7, Qt.PenStyle.SolidLine, ROUND))
        for side in (-1, 1):
            for y, end in ((13.5, 11), (16.5, 17.5)):
                hair = QPainterPath(QPointF(side * 28, y))
                hair.quadTo(QPointF(side * 36, end - 1), QPointF(side * 43, end))
                p.drawPath(hair)
    _eyes(p, finish, mood, now)
    _mouth(p, finish, mood, now, level, inner)


def _eyes(p: QPainter, finish: Finish, mood: Mood, now: float) -> None:
    color = QColor(finish.eyes)
    scan = math.sin(now * 2.6) * 2.2 * mood.working
    lid = mix(QColor(finish.dark), BLACK, 0.55)
    on_dark = finish.kind == "panda" or QColor(finish.middle).lightnessF() < 0.35
    for side in (-1, 1):
        at = QPointF(side * 15.2 + mood.gaze_x * 1.8, 5 + mood.gaze_y * 1.6)
        if mood.joy > 0.5 or mood.open < 0.18:
            up = mood.joy > 0.5
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(mix(WHITE, QColor(finish.soft), 0.35) if on_dark else lid, 2.3, Qt.PenStyle.SolidLine, ROUND))
            curve = QPainterPath(at + QPointF(-5.4, 1.8 if up else 1))
            curve.quadTo(at + QPointF(0, -6.4 if up else 6), at + QPointF(5.4, 1.8 if up else 1))
            p.drawPath(curve)
            continue
        wide, high = 6.5 + 0.5 * (mood.open - 1), 7.7 * min(1.1, mood.open)
        eye = QPainterPath()
        eye.addEllipse(at, wide, high)
        p.fillPath(eye, QColor("#0B0D12"))
        if on_dark:
            p.strokePath(eye, QPen(fade(WHITE, 0.2), 0.8))
        p.save()
        p.setClipPath(eye)
        look = at + QPointF(mood.gaze_x * 1.6 + scan, mood.gaze_y * 1.4)
        iris = QRadialGradient(look + QPointF(0, 5.2), 9.5)  # light collects at the bottom, as in a marble
        for stop, shade in ((0, mix(color, WHITE, 0.35)), (0.42, color), (0.8, mix(color, BLACK, 0.7)), (1, QColor("#0B0D12"))):
            iris.setColorAt(stop, shade)
        p.setPen(NONE)
        p.setBrush(iris)
        p.drawEllipse(look, 6.2, 7.2)
        p.setBrush(QColor("#07080B"))
        p.drawEllipse(look + QPointF(0, 0.2), 3.0, 3.9)
        p.restore()
        if mood.open > 0.6:
            p.setPen(NONE)
            p.setBrush(fade(WHITE, 0.97))
            p.drawEllipse(at + QPointF(-2.1 + mood.gaze_x * 0.5, -3.3), 2.25, 2.5)
            p.setBrush(fade(WHITE, 0.72))
            p.drawEllipse(at + QPointF(2.3 + mood.gaze_x * 0.5, 3.1), 1.1, 1.15)
        if mood.asking > 0.3:  # the brows of a question
            p.setPen(QPen(fade(WHITE if on_dark else lid, 0.7 * mood.asking), 1.7, Qt.PenStyle.SolidLine, ROUND))
            p.drawLine(at + QPointF(side * 4, -12.2), at + QPointF(-side * 3.6, -13.6))


def _mouth(p: QPainter, finish: Finish, mood: Mood, now: float, level: float, inner: QColor) -> None:
    dark_face = QColor(finish.soft).lightnessF() < 0.45
    line = mix(QColor(finish.soft), WHITE, 0.5) if dark_face else mix(QColor(finish.dark), BLACK, 0.55)
    nose = _curve((0, 14.6), (-1.4, 14.6), (-3.2, 12.6), (-3, 11.5), (-2.6, 10.4), (2.6, 10.4), (3, 11.5), (3.2, 12.6), (1.4, 14.6), (0, 14.6))
    talk = mood.speaking * (0.25 + 0.75 * min(1.0, level * 1.3)) * (0.7 + 0.3 * math.sin(now * 15))
    talk = max(talk, 1.4 * mood.yawn)
    if talk > 0.08 or mood.joy > 0.5:
        tall = max(6.4 * talk, 4.6 if mood.joy > 0.5 else 0)
        wide = 4.6 if mood.joy > 0.5 else 3.4 + 0.8 * talk
        gap = _curve((-wide, 16.8), (-wide * 0.4, 17.9), (wide * 0.4, 17.9), (wide, 16.8), (wide, 17 + tall * 1.25), (-wide, 17 + tall * 1.25), (-wide, 16.8))
        p.fillPath(gap, QColor("#5A1A22"))
        p.save()
        p.setClipPath(gap)
        p.setPen(NONE)
        p.setBrush(QColor("#FF8E95"))
        p.drawEllipse(QPointF(0, 17.8 + tall), wide * 0.75, tall * 0.42)
        p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(fade(line, 0.85), 1.15, Qt.PenStyle.SolidLine, ROUND))
    for side in (-1, 1):
        smile = QPainterPath(QPointF(0, 15.6))
        smile.cubicTo(QPointF(side * 0.6, 18.6), QPointF(side * 4, 18.9), QPointF(side * 5.2, 16.5))
        p.drawPath(smile)
    p.setPen(NONE)
    p.setBrush(mix(inner, QColor("#D9566A"), 0.35) if finish.kind != "fox" and finish.kind != "panda" else QColor("#1B1416"))
    p.drawPath(nose)
    p.setBrush(fade(WHITE, 0.55))
    p.drawEllipse(QPointF(-0.9, 11.4), 0.95, 0.5)
