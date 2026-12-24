"""The conversation: type or talk here, watch progress, read replies, approve steps.

It is a glass bar that can be put anywhere, with a sheet for replies below it, or above it in the lower half of the screen.
With the pet (pet.py) it opens next to it instead: the sheet alone while they talk, and the bar as well after a click.
"""

import time

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QFontMetricsF, QGuiApplication, QImage, QKeySequence, QLinearGradient, QPainter, QPalette, QPixmap, QShortcut,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from . import win
from .brain import STILL, Confirmation
from .briefing import Report
from .card import Card
from .config import Settings
from .controls import MIC, MIC_OFF, MORE, SEND, STOP, Caption, GlassMenu, IconButton, Pill, plain_label
from .glass import SHADOW, Backdrop, Pane, Spot, draw_pane, draw_shadow, spot_on
from .here import here
from .light import Light, Orb
from .look import BRIGHT, Look, Spring, animations_on, ease_out, fade, font
from .pet import screen_id, screen_of
from .reply import ReplyView

BAR = 44  # height of the bar
TOP = 10  # from the top of the screen to the bar
ABOVE = here(0, SHADOW - TOP + 4)  # on a Mac, the window reaches behind the menu bar, or its glow would end in a line there
MARGIN = SHADOW + 2  # room for shadow and glow beside the bar
GAP = 8  # between the bar and the sheet that holds replies
MEASURE = 540  # widest line of a reply
INSET = 16  # from the sheet's edge to its text
CORNER = 20  # of the sheet
AUTO_CONTINUE_SECONDS = 5
FADE_MS = 320  # to go by himself. Closed by hand, he is gone at once
SHORTEST = 46  # of a reply or of details, where there is hardly any room
PET_BAR = 370  # width of the bar next to the pet
PET_GAP = 8  # from the pet to the bar
SNAP = 26  # how near its usual place the bar goes back to it
QUIET = {"Thinking", "Working"}  # the pet's face says this already
TRAIL = 4  # finished steps shown while he works
THREAD = 26, 60  # the light on the edge that faces the pet: how long, and how much longer the louder it gets
SEND_TIP, TALK_KEYS = here("Send (Enter)", "Send (Return)"), here("Ctrl+D", "⌘D")  # Qt calls the Command key "Ctrl"


class Panel(QWidget):
    submitted = Signal(str)
    stop_clicked = Signal()
    mic_clicked = Signal()
    settings_clicked = Signal()
    new_chat_clicked = Signal()
    hide_clicked = Signal()
    closed = Signal()  # with Esc
    quit_clicked = Signal()
    question_answered = Signal()
    speak_clicked = Signal()
    listen_clicked = Signal()
    public_clicked = Signal()  # others are around, or no longer
    rest_clicked = Signal()  # don't listen for an hour, or listen again
    shape_clicked = Signal()  # the pet instead of the bar, or the other way round
    state_changed = Signal(str)
    placed = Signal(list)  # the person has put the bar somewhere
    faded = Signal()  # out of sight after `fade_out`
    seen = Signal(bool)  # it is on the screen now, or no longer
    unwatch_clicked = Signal()  # stop watching the screen

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Jarvis")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)  # also while another app is in front

        self.pet = None  # a Pet, when the conversation belongs to one
        self.bar_open = True  # only the pet's conversation can be without the bar
        self.resting = False  # the person wants him not to listen for a while
        self.watching = False  # he keeps an eye on the screen for them
        self.upward = self.mirrored = False  # the sheet is above the bar, and ends at its right end
        self._trail: list[str] = []
        self._usage = ""
        self._sent: list[str] = []  # what was typed, for the arrow keys
        self._recalled, self._draft = 0, ""
        self.busy = self.speaking = False
        self.microphone = "off"
        self.question: Confirmation | None = None
        self._reply = ""
        self._aside = False  # the last answer has been put away. It comes back when they open the conversation themselves
        self.words_began = self.words_ended = 0.0  # when what there is to read began to appear, and when it was complete
        self._notice = False
        self._drag: QPoint | None = None
        self._dragged = False
        self._seconds_left = 0

        self.light = Light()
        self.backdrop = Backdrop()
        self.backdrop.ready.connect(self._new_glass)
        self._panes: dict[str, Pane] = {}
        self._canvas = QImage()
        self._bar_glass = QPixmap()
        self._bar_words: list[QRectF] = []
        self._sheet_glass: tuple[tuple, QPixmap] | None = None
        self._sheet_size = Spring(rate=30, close=0.4), Spring(rate=30, close=0.4)
        self._sheet_seen = Spring(rate=26)
        self._bar_seen = Spring(1.0, rate=26)
        self._wave_left = Spring(rate=16, close=0.4)
        self._thread = Spring(rate=20, close=0.01)  # the light on the edge that faces the pet
        self._ghost: QPixmap | None = None  # the last sheet, on its way out
        self._ghost_at = QPoint()
        self._moved = QRect()  # what the light touched in the last frame
        self._entered = 0.0
        self._moving = animations_on()
        self._frame_at = 0.0
        self._turn = QTimer(self, interval=250, singleShot=True, timeout=self._turn_over)
        self._clock = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer, timeout=self._frame)
        self._breath = QTimer(self, interval=90, timeout=self._breathe)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self, duration=FADE_MS, endValue=0.0)
        self._fade.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._fade.finished.connect(self.faded)

        self._state = "off"
        self.hearing = False
        self._build()
        screen = QGuiApplication.primaryScreen()
        self._size_to(screen, screen.availableGeometry().top() + TOP + BAR // 2)
        self.restyle()
        self._refresh()

    # --- layout -----------------------------------------------------------------

    def _build(self) -> None:
        self.orb = Orb()
        self.input = QLineEdit(styleSheet="background: transparent; border: none; padding: 0;")
        self.input.setFont(font(15))
        self.input.setAccessibleName("Message Jarvis")
        self.input.returnPressed.connect(self._submit)
        self.input.textChanged.connect(self._arrange_bar)
        self.status_label = Caption()
        self.cost_label = QLabel()
        self.cost_label.setTextFormat(Qt.TextFormat.PlainText)
        self.cost_label.setFont(font(12.5))
        self.mic_button = IconButton(MIC, "", self.mic_clicked.emit)
        self.mic_button.setCheckable(True)
        self.send_button = IconButton(SEND, SEND_TIP, self._send_or_stop, filled=True)
        self.more_button = IconButton(MORE, "More", self._show_menu)
        self.more_button.quiet = True
        for widget in (self.orb, self.input, self.status_label, self.cost_label, self.mic_button, self.send_button,
                       self.more_button):
            widget.setParent(self)
        self.input.ensurePolished()  # its style sheet resets the colors once, so let that happen before they are set

        self.input.installEventFilter(self)

        self.heard_label = plain_label(12.5)
        self.trail_label = plain_label(12.5)  # what he has done so far
        self.status_more = plain_label(14)  # a status too long for the bar, in full
        self.reply_label = ReplyView()
        self.reply_label.anchorClicked.connect(lambda url: self._open_link(url.toString()))
        self.reply_label.grown.connect(self._reply_grew)
        self.card = Card()

        self.question_box = QFrame()
        self.question_title = plain_label(17, 600)
        self.question_details = plain_label(15)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)  # or a short text gets room for two lines, and a scroll bar
        self.question_details.setSizePolicy(policy)
        self.details_area = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        self.details_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details_area.setWidget(self.question_details)
        self.question_details.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.approve_button = Pill("Approve", primary=True, clicked=lambda: self.answer(True))
        self.decline_button = Pill("Don't do it", clicked=lambda: self.answer(False))
        self.question_hint = plain_label(12.5)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.approve_button)
        buttons.addWidget(self.decline_button)
        buttons.addStretch(1)
        question = QVBoxLayout(self.question_box)
        question.setContentsMargins(0, 0, 0, 0)
        question.setSpacing(4)
        question.addWidget(self.question_title)
        question.addWidget(self.details_area)
        question.addSpacing(6)
        question.addLayout(buttons)
        question.addWidget(self.question_hint)
        self.countdown = QTimer(self, interval=1000, timeout=self._tick)

        self.sheet = QWidget(self)
        self.sheet_rows = rows = QVBoxLayout(self.sheet)
        rows.setContentsMargins(INSET, 11, 0, 13)
        rows.setSpacing(4)
        for widget in (self.heard_label, self.trail_label, self.card, self.reply_label, self.question_box, self.status_more):
            rows.addWidget(widget)

        QShortcut(QKeySequence("Ctrl+D"), self, activated=self.mic_clicked.emit)

    def restyle(self) -> None:
        self._moving = animations_on()
        self._wear(Look(self.settings.text_color, self.settings.background_color))
        if self.isVisible():
            self._look_now()

    def _suit(self, panes: "list[Pane]") -> bool:
        """As long as the person hasn't picked colours, the glass turns light over bright pages, like Apple's."""
        chosen = self.settings.text_color, self.settings.background_color
        if chosen != (Settings.text_color, Settings.background_color) or not panes:
            return False
        bright = max(pane.brightness for pane in panes) * 0.5 + min(pane.brightness for pane in panes) * 0.5
        if not (bright > 0.56 if self.look.dark else bright < 0.36):  # the gap keeps it from flickering
            return False
        self._wear(Look(*BRIGHT) if self.look.dark else Look(*chosen))
        return True

    def _wear(self, look: Look) -> None:
        self.look = look
        if self.pet:
            self.pet.bright = not look.dark
        for part in (self.orb, self.mic_button, self.send_button, self.more_button, self.approve_button, self.decline_button, self.card):
            part.look = look
        self.orb.moving = self.reply_label.moving = self.card.moving = self._moving
        palette = QPalette()
        for role, color in (
            (QPalette.ColorRole.Text, look.text), (QPalette.ColorRole.WindowText, look.text),
            (QPalette.ColorRole.Base, fade(look.tint, 0)), (QPalette.ColorRole.Window, fade(look.tint, 0)),
            (QPalette.ColorRole.PlaceholderText, look.soft), (QPalette.ColorRole.Highlight, fade(look.listen[1], 0.55)),
            (QPalette.ColorRole.HighlightedText, look.text),
        ):
            palette.setColor(role, color)
        self.setPalette(palette)
        self.question_details.setStyleSheet(f"color: {look.text.name()};")  # the scroll area's style hides the palette
        quiet = QPalette(palette)
        quiet.setColor(QPalette.ColorRole.WindowText, look.soft)
        for label in (self.heard_label, self.trail_label, self.cost_label, self.question_hint, self.status_more):
            label.setPalette(quiet)
        self.details_area.setStyleSheet(f"""
            QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
            QScrollBar:vertical {{ width: 6px; background: transparent; }}
            QScrollBar::handle:vertical {{ background: {look.ink(0.5).name(QColor.NameFormat.HexArgb)}; border-radius: 3px;
                                           min-height: 28px; }}
            QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
        """)
        self.reply_label.restyle(look)
        self._arrange_bar()
        self.update()

    # --- where things are -----------------------------------------------------------

    def _size_to(self, screen, middle: int) -> None:
        """Long and slim: a good third of the display, within reason. `middle`: how far down the screen the bar's middle is."""
        area = screen.availableGeometry()
        self._room = area.height()
        self._space = max(200, middle - area.top() if self.upward else area.bottom() - middle) - BAR // 2 - GAP - 8
        width = min(max(540, min(round(area.width() * 0.38), 880)), area.width() - 2 * MARGIN)
        if self.pet:
            pet = self.pet.solid()
            beside = pet.left() - area.left() if self.mirrored else area.right() - pet.right()
            width = max(320, min(PET_BAR, beside - PET_GAP - 8))
        # Upward, the window is always as tall as it may get, so that nothing jumps while the sheet grows. Clicks go
        # through where it is empty (app.py).
        self._tall = self._space + GAP + BAR + MARGIN + 4 + SHADOW
        self._bar = QRect(MARGIN, self._tall - MARGIN - 4 - BAR if self.upward else TOP + ABOVE, width, BAR)
        if self.width() != self._bar.width() + 2 * MARGIN:
            self.setFixedWidth(self._bar.width() + 2 * MARGIN)
        self.light.prepare(QRectF(self._bar), screen.devicePixelRatio())  # ahead of the first lit frame

    def _arrange_bar(self) -> None:
        bar, middle = self._bar, self._bar.center().y() + 1
        right = bar.right() - 5
        written, shown = bool(self.input.text().strip()), self.bar_open
        stoppable = (self.busy or self.speaking) and not written  # what is written there is to be sent
        self.send_button.setText(STOP if stoppable else SEND)
        self.send_button.tell("Stop (Esc twice)" if stoppable else SEND_TIP)
        self.send_button.setVisible(shown and (stoppable or written))
        for part in (self.input, self.mic_button, self.more_button):
            part.setVisible(shown)
        self.orb.setVisible(shown and not self.pet)  # the pet shows it
        self.cost_label.setVisible(shown and not self.pet and bool(self._usage))
        for button in (self.more_button, self.send_button, self.mic_button):
            if button.isHidden():
                continue
            button.move(right - button.width(), middle - button.height() // 2)
            right -= button.width() + 4
        if not self.cost_label.isHidden():
            size = self.cost_label.sizeHint()
            right -= 6
            self.cost_label.setGeometry(right - size.width(), middle - size.height() // 2, size.width(), size.height())
            right -= size.width() + 8
        self.orb.move(bar.left() + 7, middle - self.orb.height() // 2)
        left = bar.left() + (INSET + 2 if self.pet else 47)
        self.input.setGeometry(left - 2, middle - 15, right - left, 30)
        self.status_label.setGeometry(left, middle - 15, right - left - 4, 30)

        typed = self.input.text()
        show_status = bool(self.status_label.text()) and not typed and self._state != "listening"
        if self.question and self.status_label.text() in QUIET:  # no: he waits for them
            show_status = False
        self._long_status = show_status and self.status_label.width_needed() > self.status_label.width()
        if not shown:
            self._long_status = show_status and self.status_label.text() not in QUIET
        show_status &= shown and not self._long_status  # the sheet has it, in full
        self.status_label.setVisible(show_status)
        palette = QPalette(self.palette())
        hint = self.look.text if self._state == "listening" else self.look.soft
        palette.setColor(QPalette.ColorRole.PlaceholderText, fade(hint, 0 if show_status else 1))
        self.input.setPalette(palette)
        shown = self.status_label.text() if show_status else typed or self.input.placeholderText()
        used = min(QFontMetricsF(self.input.font()).horizontalAdvance(shown), right - left)
        self._wave_right = right - 6
        self._wave_left.target = left + used + 26
        if not self._moving or not self._clock.isActive():
            self._wave_left.jump(self._wave_left.target)
        words = [QRectF(0, 0, left + used - bar.left(), BAR),
                 QRectF(right + 6 - bar.left(), 0, bar.right() + 1 - right, BAR)]
        if words != self._bar_words:
            self._bar_words = words
            self._draw_bar_glass()
        self.update(self._glow_area())

    def _glow_area(self) -> QRect:
        return self._bar.adjusted(-SHADOW, -SHADOW, SHADOW, SHADOW + 4)

    def _measure(self) -> int:
        """The widest line of text the sheet can have."""
        room = self._bar.width() - 2 * INSET
        return room if self.pet or room <= 600 else MEASURE

    def _sheet_area(self) -> QRect:
        """All the room the sheet could take, so its glass is ready before it grows."""
        width, height, away = self._measure() + 2 * INSET, max(self.sheet.height(), 1), BAR + GAP if self.bar_open else 0
        bar = self._bar
        return QRect(bar.right() + 1 - width if self.mirrored else bar.left(),
                     bar.bottom() + 1 - away - height if self.upward else bar.top() + away, width, height)

    def _sheet_rect(self) -> QRectF:
        """What it takes at the moment: it grows away from the bar, or from the pet."""
        area, width, height = self._sheet_area(), round(self._sheet_size[0].value), round(self._sheet_size[1].value)
        return QRectF(area.right() + 1 - width if self.mirrored else area.x(),
                      area.bottom() + 1 - height if self.upward else area.y(), width, height)

    def solid(self, at: QPoint) -> bool:
        """Whether there is something of his at this place on the screen, and not only his glow."""
        at = at - self.pos()  # not in place: the caller goes on using it
        return (self.bar_open and self._bar.contains(at)
                or self._sheet_seen.target > 0 and self._sheet_rect().toRect().contains(at))

    def _refresh(self) -> None:
        """Show only the parts that have something in them, then fit the window to them."""
        self._state = (
            "asking" if self.question else "speaking" if self.speaking else "listening" if self.taking_in
            else "busy" if self.busy else "notice" if self._notice and self._reply and not self._aside else self.microphone
        )
        self.orb.set_state(self._state)
        self.state_changed.emit(self._state)
        self.light.calm = self.question is not None
        for part, on in ((self.light.speaking, self.speaking),
                         (self.light.listening, (self.taking_in or self.question) and not self.speaking),
                         (self.light.working, self.busy and self._state == "busy" and not self.pet)):
            part.target = float(bool(on))
            # Called by name, he is there at once: no fading in while the bar itself is still opening.
            if not self._moving or self._entered < 0.06 and part.target:
                part.jump(part.target)

        self.mic_button.setChecked(self.microphone != "off")
        self.mic_button.setText(MIC_OFF if self.microphone == "off" else MIC)
        self.mic_button.quiet = self.microphone == "off"
        self.mic_button.tell(f"Stop listening ({TALK_KEYS})" if self.listening else f"Talk without saying “Jarvis” ({TALK_KEYS})")
        self.input.setPlaceholderText(self._hint())
        self._arrange_bar()
        self._arrange_sheet()
        self._run()

    def _hint(self) -> str:
        if self.question:
            return "Yes, no, or what to do instead"  # short, as the bar beside the pet is narrow
        if self.speaking:
            return "Talk any time to interrupt" if self.microphone != "off" else "Speaking"
        if self.taking_in:
            return "Listening"
        if self.busy:
            return "Working on it"
        return "Say “Jarvis”" if self.microphone == "waiting" else "Ask Jarvis, or tell it what to do"

    def _arrange_sheet(self) -> None:
        width = self._measure()
        done = self._trail[:-1] if self._trail and self._trail[-1] == self.status_label.text() else self._trail
        self.trail_label.setText("\n".join(f"✓  {step}" for step in done[-TRAIL:]) if self.pet and self.bar_open and self.busy else "")
        self.trail_label.setVisible(bool(self.trail_label.text()))
        reply, heard = self._reply and not self._aside, self.heard_label.text() and not self._aside
        self.heard_label.setVisible(bool(heard))
        self.reply_label.setVisible(bool(reply))
        card = self.card.fit(width) if reply else 0
        self.card.setVisible(bool(card))
        self.question_box.setVisible(self.question is not None)
        too_long = self._long_status
        self.status_more.setText(self.status_label.text() if too_long else "")
        self.status_more.setVisible(too_long)

        natural = float(card)
        for label in (self.heard_label, self.trail_label, self.status_more):
            if not label.isHidden():
                measure = QFontMetricsF(label.font())
                natural = max(natural, min(width, max(measure.horizontalAdvance(line) for line in label.text().split("\n")) + 2))
        shown = bool(heard or reply or self.question or too_long or self.trail_label.text())
        full = self._sheet_area()
        for label in (self.heard_label, self.trail_label, self.status_more):
            label.setFixedWidth(width)
        self.sheet.setVisible(shown)
        height, words = 0, 0.0
        tallest = max(120, round(self._room * (0.2 if self.question else 0.46)))
        details, longest = self.question_details, max(90, round(self._room * 0.26))
        for _attempt in range(3):  # where there is less room than that: a shorter reply first, then shorter details. Both scroll
            if reply:
                words = self.reply_label.fit(width + INSET, tallest, width).width()
            if self.question:
                self.details_area.setVisible(bool(details.text()))
                self.details_area.setFixedHeight(min(details.heightForWidth(width - 10), longest))
                self.question_box.setFixedWidth(width)
                self.question_box.layout().invalidate()
                self.question_box.updateGeometry()  # or the sheet still counts with its old height
            if shown:
                rows = self.sheet_rows
                rows.invalidate()
                rows.activate()
                height = rows.totalHeightForWidth(full.width()) if rows.hasHeightForWidth() else rows.totalSizeHint().height()
            over = height - self._space
            if over <= 0:
                break
            if reply and self.reply_label.height() > SHORTEST:
                tallest = max(SHORTEST, self.reply_label.height() - over)
            elif self.question:
                longest = max(SHORTEST, self.details_area.height() - over)
        natural = max(natural, words)
        if self.question or self.mirrored and self.busy and reply:
            natural = width  # or the text would move with every word
        if self.bar_open and natural > 0.8 * width:
            natural = width  # or it would nearly line up with the bar
        if shown:
            self.sheet.resize(full.width(), height)
            full = self._sheet_area()  # upward, it starts higher the taller it is
            self.sheet.move(full.right() + 1 - round(natural) - 2 * INSET if self.mirrored else full.x(), full.y())
            if self._sheet_seen.target == 0:  # it opens from a drop just under the bar
                self._sheet_size[0].jump(max(120, (natural + 2 * INSET) * 0.86))
                self._sheet_size[1].jump(min(height, 44))
            self._sheet_size[0].target, self._sheet_size[1].target = round(natural) + 2 * INSET, height
        self._sheet_seen.target = float(shown)
        if not self._moving:
            for part in (*self._sheet_size, self._sheet_seen):
                part.jump(part.target)
        self._fit_window()
        if self.isVisible():
            self._watch_glass()
        if not shown or not self._moving:
            self.update()

    def _fit_window(self, settled: bool = False) -> None:
        """Room for the sheet; while it is still moving, for its larger size."""
        if self.upward:
            if self.height() != self._tall:
                self.setFixedHeight(self._tall)
                self.update()
            return
        bottom, height = self._bar.bottom() + 1, self._sheet_size[1]
        if self._sheet_seen.target:
            bottom = self._sheet_area().y() + round(height.target if settled else max(height.target, height.value))
        elif self._ghost:
            bottom = max(bottom, self._sheet_area().y() + round(height.value))
        if self.height() != bottom + MARGIN + 4:
            self.setFixedHeight(bottom + MARGIN + 4)
            self.update()

    # --- glass ----------------------------------------------------------------------------

    def _spots(self) -> list[Spot]:
        screen, corner, spots = self.screen(), self.pos(), []
        if self.bar_open:
            spots.append(spot_on(screen, self._bar.translated(corner), 6, 0.08, "bar"))
        if self._sheet_seen.target:
            spots.append(spot_on(screen, self._sheet_area().translated(corner), 9, 0.1, "sheet"))
        return spots

    def _watch_glass(self) -> None:
        spots = self._spots()
        self.backdrop.watch(spots, self.look) if spots else self.backdrop.rest()

    def _look_now(self) -> None:
        spots = self._spots()
        panes = self.backdrop.look(spots, self.look) if spots else []
        if self._suit(panes):
            panes = self.backdrop.look(self._spots(), self.look)
        self._show_glass(panes)

    def _new_glass(self, panes: list[Pane]) -> None:
        if not self.isVisible() or panes and panes[0].look is not self.look:
            return
        self._show_glass(panes)
        self._turn.start()

    def _turn_over(self) -> None:
        if self.isVisible() and self._suit(list(self._panes.values())):
            self._look_now()
            self._watch_glass()

    def _show_glass(self, panes: list[Pane]) -> None:
        self._panes = {pane.spot.name: pane for pane in panes}
        self._draw_bar_glass()
        self._sheet_glass = None
        self.update()

    def _draw_bar_glass(self) -> None:
        ratio, panes = self.devicePixelRatio(), self._panes
        self._bar_glass = QPixmap(self._bar.size() * ratio)
        self._bar_glass.setDevicePixelRatio(ratio)
        self._bar_glass.fill(Qt.GlobalColor.transparent)
        p = QPainter(self._bar_glass)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        size, pane = self._bar.size(), panes.get("bar")
        draw_pane(p, QRectF(0, 0, size.width(), size.height()), BAR / 2,
                  pane.image(size.width(), size.height(), BAR / 2, self._bar_words) if pane else None, self.look)
        p.end()

    def _sheet_words(self) -> list[QRectF]:
        """Where the sheet has words, for the glass to frost."""
        boxes = [QRectF(label.x(), label.y(), min(label.width(), QFontMetricsF(label.font()).horizontalAdvance(label.text())),
                        label.height()) for label in (self.heard_label, self.trail_label, self.status_more) if not label.isHidden()]
        if not self.reply_label.isHidden():
            boxes += [line.translated(self.reply_label.pos()) for line in self.reply_label.lines()]
        boxes += [QRectF(part.geometry()) for part in (self.question_box, self.card) if not part.isHidden()]
        corner = QPointF(self.sheet.pos()) - self._sheet_rect().topLeft()
        return [box.translated(corner) for box in boxes]

    def _sheet_pane(self, rect: QRectF) -> QPixmap:
        """The sheet at its present size; drawn anew only when the size or the glass has changed."""
        size, words = (rect.width(), rect.height()), self._sheet_words()
        key = size, [box.getRect() for box in words]
        if self._sheet_glass is None or self._sheet_glass[0] != key:
            ratio = self.devicePixelRatio()
            pixmap = QPixmap(rect.size().toSize() * ratio)
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            pane = self._panes.get("sheet")
            image = pane.image(*size, CORNER, words, right=self.mirrored, bottom=self.upward) if pane else None
            p = QPainter(pixmap)
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            draw_pane(p, QRectF(0, 0, *size), CORNER, image, self.look)
            p.end()
            self._sheet_glass = key, pixmap
        return self._sheet_glass[1]

    def paintEvent(self, event) -> None:
        # Drawn on a canvas first: straight onto a see-through window, Qt draws smooth shapes many times slower.
        ratio, dirty = self.devicePixelRatio(), QRectF(event.rect())
        if self._canvas.size() != self.size() * ratio:
            self._canvas = QImage(self.size() * ratio, QImage.Format.Format_ARGB32_Premultiplied)
            self._canvas.setDevicePixelRatio(ratio)
            self._canvas.fill(0)
        canvas = QPainter(self._canvas)
        canvas.setClipRect(dirty)
        canvas.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        canvas.fillRect(dirty, Qt.GlobalColor.transparent)
        canvas.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        self._paint(canvas)
        canvas.end()
        QPainter(self).drawImage(dirty, self._canvas, QRectF(dirty.topLeft() * ratio, dirty.size() * ratio))

    def _paint(self, p: QPainter) -> None:
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self._paint_sheet(p)
        bar, now = QRectF(self._bar), time.monotonic() if self._moving else 1.0
        opening = ease_out(self._entered / 0.18) if self._moving else 1.0
        if opening < 1:
            p.translate(bar.center())
            p.scale(0.9 + 0.1 * opening, 1)
            p.translate(-bar.center())
        if self._bar_seen.value > 0.01:
            p.setOpacity(self._bar_seen.value)
            draw_shadow(p, bar, BAR / 2)
            p.drawPixmap(self._bar.topLeft(), self._bar_glass)
            p.setOpacity(1)
            if self.bar_open:
                self.light.paint(p, bar, self._waves(), self.look, now)

    def _waves(self) -> QRectF:
        """Between the words and what is at the right end."""
        left, room = self._wave_left.value, max(1.0, self._wave_right - self._wave_left.value)
        width = min(room, 460.0)
        return QRectF(round(left + (room - width) / 2), self._bar.y() + 5, round(width), BAR - 10)

    def _paint_sheet(self, p: QPainter) -> None:
        seen = self._sheet_seen.value
        if seen < 0.01:
            return
        rect = self._sheet_rect()
        p.setOpacity(seen)
        draw_shadow(p, rect, CORNER)
        p.drawPixmap(rect.topLeft(), self._sheet_pane(rect))
        if self.pet and rect.height() > 2 * CORNER:
            self._paint_thread(p, rect)
        if self._ghost and not self._sheet_seen.target:
            p.drawPixmap(self._ghost_at, self._ghost)
        p.setOpacity(1)

    def _thread_area(self, rect: QRectF) -> QRectF:
        """On the edge of the sheet that faces the pet, at the height of its middle, as far as the corners allow."""
        length = min(THREAD[0] + THREAD[1] * self._thread.value, rect.height() - 2 * CORNER + 12)
        middle = self.pet.solid().center().y() - self.y()
        middle = max(rect.top() + CORNER - 6 + length / 2, min(middle, rect.bottom() - CORNER + 6 - length / 2))
        return QRectF(rect.right() - 1.25 if self.mirrored else rect.left() - 0.25, middle - length / 2, 1.5, length)

    def _paint_thread(self, p: QPainter, rect: QRectF) -> None:
        """A thread of light ties the words to who says them. It grows with his voice, and with theirs."""
        line, color = self._thread_area(rect), self.pet.accent(bright=not self.look.dark)
        light = QLinearGradient(line.topLeft(), line.bottomLeft())
        for at, alpha in ((0, 0), (0.3, 0.9), (0.7, 0.9), (1, 0)):
            light.setColorAt(at, fade(color, alpha))
        p.fillRect(line, light)

    # --- motion -------------------------------------------------------------------------------

    def _run(self) -> None:
        """Start the clock if anything has to move. It stops by itself."""
        self._breathe_if_calm()
        if self.isVisible() and not self._clock.isActive():
            self._frame_at = time.monotonic()
            self._clock.start(16 if self._moving else 80)

    def _frame(self) -> None:
        now = time.monotonic()
        dt, self._frame_at = min(now - self._frame_at, 0.05), now
        opening = self._entered < 0.18
        self._entered += dt
        sheet = [part.step(dt) for part in (*self._sheet_size, self._sheet_seen)]
        sheet.append(self._bar_seen.step(dt))
        fading, lit = self.light.step(dt, self.orb.level)
        lit |= self._wave_left.step(dt)
        text = self.reply_label.step(dt) if self._moving and self._reply else False
        self._thread.target = min(1.0, self.orb.level * 1.3) if self._moving and self._state in ("speaking", "listening") else 0.0
        if self._thread.step(dt) and self.pet and self._sheet_seen.target:
            lit = True
            self.update(self._thread_strip())
        if any(sheet):
            self.update(self._sheet_area().adjusted(-SHADOW, -SHADOW, SHADOW, SHADOW + 4))
        elif not self._sheet_seen.target and self._ghost:
            self._ghost = None
        if not any(sheet):
            self._fit_window(settled=True)
        settling = opening or fading or any(sheet)
        if settling or self._state == "listening" or self.question:
            self.update(self._glow_area())
        elif lit:  # only part of the bar moves
            here = self.light.runner_area(QRectF(self._bar), now) if self._state == "busy" else self._waves().toAlignedRect()
            self.update(here | self._moved)
            self._moved = here
            self.orb.update()
        # The light needs fewer frames than things that travel.
        self._clock.setInterval(80 if not self._moving else 16 if settling else 20 if text else 24)
        if not (settling or lit or text):
            self._clock.stop()

    def _thread_strip(self) -> QRect:
        rect = self._sheet_rect().toRect()
        return QRect(rect.right() - 3 if self.mirrored else rect.left() - 2, rect.top(), 6, rect.height())

    def _breathe(self) -> None:
        self.orb.update()

    def _breathe_if_calm(self) -> None:
        if self.isVisible() and self._moving and self._state == "waiting":
            if not self._breath.isActive():
                self._breath.start()
        else:
            self._breath.stop()

    # --- showing state ----------------------------------------------------------------

    @property
    def listening(self) -> bool:
        return self.microphone == "listening"

    @property
    def taking_in(self) -> bool:
        """What he shows. While he works he can still be told more, but he only looks like it when someone does."""
        return self.listening and (self.hearing or not self.busy)

    def set_hearing(self, hearing: bool) -> None:
        """Whether someone is telling him something right now."""
        if hearing != self.hearing:
            self.hearing = hearing
            if self.busy:
                self._refresh()

    def set_microphone(self, state: str) -> None:
        """"off", "waiting" (it only reacts to his name) or "listening"."""
        self.microphone = state
        self.hearing = self.hearing and state == "listening"
        if state != "listening" and not self.speaking:
            self.orb.level = 0.0
        self._hint_answers()
        self._refresh()

    def set_speaking(self, speaking: bool) -> None:
        self.speaking = speaking
        self._refresh()

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self._notice = False
        if busy:
            self._stay()
            self._leave()
            self._reply = ""
            self.card.show_report(None)
            self._trail = []
            self.status_label.setText("")
        else:
            self.words_ended = time.monotonic()
            self.reply_label.finish()
            if self.status_label.text() != "Stopped" and self._reply:
                self.status_label.setText("")
            if self.question:
                self._close_question()
        self._refresh()

    def last_reply(self) -> str:
        return self._reply.strip()

    def words(self) -> str:
        """Everything there is to read, apart from what they said themselves."""
        return f"{'' if self._aside else f'{self.last_reply()} {self.card.words}'} {self.status_label.text()}".strip()

    def show_again(self) -> None:
        """The last answer, after it was put away."""
        if self._aside:
            self._aside = False
            self._refresh()
        self.read_again()

    def read_again(self) -> None:
        """They see it only now, so the time to read it begins anew."""
        self.words_began = self.words_ended = time.monotonic()

    def set_heard(self, text: str) -> None:
        if self._aside:
            self._aside, self._reply = False, ""  # something new begins
            self.card.show_report(None)
        self.heard_label.setText(f"You: {text}" if text else "")
        self._refresh()

    def set_status(self, text: str) -> None:
        text = " ".join(text.split())
        self.status_label.setText(text if len(text) <= 220 else text[:219] + "…")
        if text and not self.busy:
            self._stay()
            self.read_again()
        if self.busy and text and text not in QUIET and not text.startswith(STILL) and self._trail[-1:] != [text]:
            self._trail.append(text if len(text) <= 60 else text[:59] + "…")
        self._refresh()

    def set_usage(self, text: str, details: str) -> None:
        """How much of the plan or of the API budget has been used."""
        self._usage = text
        self.cost_label.setText(text)
        self.cost_label.setToolTip(details)
        self._refresh()

    def start_reply(self) -> None:
        self._stay()
        if self._aside:  # nobody asked for this one, so what they said last has nothing to do with it
            self._aside = False
            self.heard_label.setText("")
        self._reply = ""
        self.card.show_report(None)
        self._notice = False

    def show_card(self, report: Report) -> None:
        """Numbers to go with the words that are there."""
        self.card.show_report(report)
        self._refresh()

    def add_reply(self, text: str) -> None:
        self._aside = False  # he was still writing it when it was put away
        self.words_ended = time.monotonic()
        if not self._reply:
            self.words_began = self.words_ended
            self.reply_label.restart()
        self._reply += text
        self.reply_label.add(text, streaming=self.busy)

    def follow(self, sentence: str, read: int) -> None:
        """This sentence is being read out loud: the words they have read light up."""
        self.reply_label.follow(sentence, read)

    def _reply_grew(self) -> None:
        if self._reply and self.reply_label.isHidden():
            self._refresh()
        else:  # many times a second
            self._arrange_sheet()
            self._run()

    def show_notice(self, text: str) -> None:
        self.start_reply()
        self._notice = not self.busy
        self.add_reply(text)

    def clear(self) -> None:
        self._leave()
        self._reply = ""
        self.card.show_report(None)
        self._notice = False
        self.heard_label.setText("")
        self.status_label.setText("")
        self._refresh()

    def clear_notice(self) -> None:
        """What was wrong has been taken care of. An answer stays."""
        if self._notice:
            self.clear()

    def _leave(self) -> None:
        """Keep a picture of what is about to go, so it can fade instead of vanishing."""
        if self.isVisible() and self._moving and not self.sheet.isHidden():
            self._ghost = QPixmap(self.sheet.size() * self.devicePixelRatio())
            self._ghost.setDevicePixelRatio(self.devicePixelRatio())
            self._ghost.fill(Qt.GlobalColor.transparent)
            self._ghost_at = self.sheet.pos()
            self.sheet.render(self._ghost, renderFlags=QWidget.RenderFlag.DrawChildren)

    # --- approving a step -----------------------------------------------------------------

    def ask(self, question: Confirmation) -> None:
        self.question = question
        self.question_title.setText(question.action)
        self.question_details.setText(question.details)
        self._seconds_left = AUTO_CONTINUE_SECONDS if self.settings.auto_continue and question.may_auto_continue else 0
        self.approve_button.setText("Approve")
        self.approve_button.left = 1.0
        self._hint_answers()
        if self._seconds_left:
            self.approve_button.setText(f"Approve ({self._seconds_left})")
            self.countdown.start()
        self.appear(activate=False)
        self._refresh()

    def _hint_answers(self) -> None:
        words = "or say “yes, go ahead and do it”" if self.settings.only_owner else "or say “yes” or “no”"  # long enough to know a voice by
        self.question_hint.setText(words if self.listening and not self.settings.in_public else "")
        self.question_hint.setVisible(bool(self.question_hint.text()))

    def hold_on(self) -> None:
        """Nothing is approved by itself any more: someone has said something about it, or may have."""
        self.countdown.stop()
        self.approve_button.setText("Approve")
        self.approve_button.left = 1.0

    def _tick(self) -> None:
        if self.speaking or self.hearing:
            return  # let him finish reading the question out first, and the person what they say to it
        self._seconds_left -= 1
        self.approve_button.setText(f"Approve ({self._seconds_left})")
        self.approve_button.left = self._seconds_left / AUTO_CONTINUE_SECONDS
        if self._seconds_left <= 0:
            self.answer(True)

    def answer(self, approved: bool, comment: str = "") -> None:
        if self.question:
            self.question.answer(approved, comment)
            self._close_question()
            self._refresh()
            self.question_answered.emit()

    def _close_question(self) -> None:
        self._leave()
        self.countdown.stop()
        self.question = None

    # --- input -------------------------------------------------------------------------------

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self._sent = [*[one for one in self._sent if one != text], text][-50:]
            self._recalled = 0
            self.input.clear()
            self.submitted.emit(text)

    def eventFilter(self, _watched, event) -> bool:
        """In the text field, the arrow keys bring back what was typed before, and Esc closes the conversation."""
        if event.type() != QEvent.Type.KeyPress:
            return False
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self._sent:
            wanted = max(0, min(len(self._sent), self._recalled + (1 if event.key() == Qt.Key.Key_Up else -1)))
            if wanted != self._recalled:
                self._draft = self._draft if self._recalled else self.input.text()  # what they were writing comes back too
                self._recalled = wanted
                self.input.setText(self._sent[-wanted] if wanted else self._draft)
            return True
        if event.key() == Qt.Key.Key_Escape and not (self.busy or self.speaking or self.question):
            self.closed.emit()
            return True
        return False

    def _send_or_stop(self) -> None:
        self._submit() if self.input.text().strip() else self.stop_clicked.emit()

    def _open_link(self, link: str) -> None:
        url = QUrl(link)
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)

    def make_menu(self) -> GlassMenu:
        menu = GlassMenu(self, self.look, self.backdrop)
        if self.pet and self._usage:
            menu.addAction(self._usage).setEnabled(False)
        menu.addAction("New conversation", self.new_chat_clicked.emit)
        if self._reply:
            menu.addAction("Copy the reply", lambda: QGuiApplication.clipboard().setText(self._reply.strip()))
        for name, clicked, on in (("Always listen for “Jarvis”", self.listen_clicked, self.settings.always_listen),
                                  ("Read replies out loud", self.speak_clicked, self.settings.speak_replies)):
            action = menu.addAction(name, clicked.emit)
            action.setCheckable(True)
            action.setChecked(on)
        if self.watching:
            menu.addAction("Stop watching the screen", self.unwatch_clicked.emit)
        action = menu.addAction("Others are around", self.public_clicked.emit)
        action.setCheckable(True)
        action.setChecked(self.settings.in_public)
        if self.settings.always_listen:
            menu.addAction("Listen again" if self.resting else "Don't listen for an hour", self.rest_clicked.emit)
        menu.addAction("Change to the glass bar" if self.pet else "Change to the small one", self.shape_clicked.emit)
        menu.addAction("Settings", self.settings_clicked.emit)
        menu.addSeparator()
        menu.addAction(f"Hide\t{win.hotkey_label(self.settings.hotkey)}", self.hide_clicked.emit)
        menu.addAction("Quit Jarvis", self.quit_clicked.emit)
        return menu

    def _show_menu(self) -> None:
        bar = self._bar.translated(self.pos())
        self.make_menu().show_at(QPoint(bar.right() + 1, bar.bottom() + 1 + GAP), above=bar.top() - GAP)

    def event(self, event) -> bool:
        # Focus rings are for people who use the keyboard to get around.
        if event.type() == QEvent.Type.ShortcutOverride and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.setProperty("keyboard", True)
        return super().event(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        self.setProperty("keyboard", True)
        return super().focusNextPrevChild(forward)

    # --- position ------------------------------------------------------------------------------

    def warm_up(self) -> None:
        """Do what is slow the first time now, so that he is there at once when called."""
        if not self.isVisible():
            self.place()
            self._look_now()
            self.grab()

    def belong_to(self, pet) -> None:
        """The conversation opens next to this pet from now on, or at its own place again with None."""
        self.pet, self.bar_open = pet, pet is None
        if pet:
            pet.bright = not self.look.dark
        self._bar_seen.jump(float(self.bar_open))
        self.place()

    def open_bar(self, wanted: bool) -> None:
        """Next to the pet: with or without the place to type."""
        wanted = wanted or self.pet is None
        if wanted != self.bar_open:
            self.bar_open = wanted
            self._bar_seen.target = float(wanted)
            if not self._moving or not self.isVisible():
                self._bar_seen.jump(self._bar_seen.target)
            self._bar_words = []  # draw its glass anew
            self._refresh()
            if self.isVisible():
                self._look_now()
                self._watch_glass()

    def fade_out(self) -> None:
        """Go without a sudden end. A look back at it, or anything new, brings it back."""
        if self._moving and self.isVisible():
            self._fade.start()
        else:
            self.faded.emit()

    @property
    def fading(self) -> bool:
        return self._fade.state() == QPropertyAnimation.State.Running

    def _stay(self) -> None:
        if self.fading:
            self._fade.stop()
            self.read_again()
        if self.windowOpacity() < 1:
            self.setWindowOpacity(1.0)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._stay()

    def appear(self, activate: bool) -> None:
        self._stay()
        if activate:
            self.show_again()
        if activate or not self.isVisible():
            self.open_bar(activate)
        if not self.isVisible():
            self.place()
            self._entered = 0.0
            # Screenshots must show what is behind the panel, not the panel. The glass depends on it too.
            win.hide_from_capture(int(self.winId()))
            self._look_now()
            self._wave_left.jump(self._wave_left.target)
            self.show()
            win.hide_from_capture(int(self.winId()))
        self.raise_()
        if activate:
            self.activateWindow()
            win.focus(int(self.winId()))
            self.input.setFocus()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._watch_glass()
        self._run()
        self.seen.emit(True)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._fade.stop()
        self.setWindowOpacity(1.0)
        self._aside = bool(self._reply)
        self.backdrop.rest()
        self._clock.stop()
        self._breath.stop()
        self.seen.emit(False)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if self.isVisible():
            self._watch_glass()

    def place(self) -> None:
        """Next to the pet, on the side with more room. The bar alone goes where the person left it, else to the top."""
        if self.pet:
            screen, pet = self.pet.screen() or QGuiApplication.primaryScreen(), self.pet.solid()
            area = screen.availableGeometry()
            middle, half = area.center(), BAR // 2
            head = max(area.top() + 10 + half, min(self.pet.y() + round(49 * self.pet.scale), area.bottom() - 8 - half))
            self._turn_to(screen, head, upward=pet.center().y() > middle.y(), mirrored=pet.center().x() > middle.x())
            x = pet.left() - PET_GAP - self._bar.right() if self.mirrored else pet.right() + PET_GAP - self._bar.left()
            self.move(x, head - self._bar.center().y())
            return
        name, across, down = self.settings.bar_place or ("", 0.5, 0.0)
        screen = screen_of(name)
        area = screen.availableGeometry()
        y = max(area.top() + TOP + BAR // 2, min(round(area.top() + down * area.height()), area.bottom() - 8 - BAR // 2))
        self._turn_to(screen, y, upward=down > 0.5, mirrored=False)
        half = self._bar.width() // 2 + 8
        x = max(area.left() + half, min(round(area.left() + across * area.width()), area.right() - half))
        self.move(QPoint(x, y) - self._bar.center())

    def bar_place(self) -> QRect:
        """Where the bar is on the screen, or will be when he is called."""
        return self._bar.translated(self.pos())

    def _turn_to(self, screen, middle: int, upward: bool, mirrored: bool) -> None:
        self.upward, self.mirrored = upward, mirrored
        self._size_to(screen, middle)
        self._refresh()
        self._fit_window(settled=True)

    def mousePressEvent(self, event) -> None:
        self.setProperty("keyboard", False)
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag, self._dragged = event.globalPosition().toPoint() - self.pos(), False

    def mouseMoveEvent(self, event) -> None:
        if self._drag is None:
            return
        by = event.globalPosition().toPoint() - self._drag - self.pos()
        if not self._dragged and by.manhattanLength() < 5:
            return
        self._dragged = True
        self.move(self.pos() + by)
        if self.pet:
            self.pet.move(self.pet.pos() + by)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag is None:
            return
        self._drag = None
        if not self._dragged:
            return
        if self.pet:
            self.pet.settle()
            return
        center = self._bar.center() + self.pos()
        screen = QGuiApplication.screenAt(center) or self.screen()
        area = screen.availableGeometry()
        place = [screen_id(screen), round((center.x() - area.left()) / area.width(), 4), round((center.y() - area.top()) / area.height(), 4)]
        if (center - QPoint(area.center().x(), area.top() + TOP + BAR // 2)).manhattanLength() < SNAP:
            place[1:] = 0.5, 0.0
        self.settings.bar_place = place
        self.placed.emit(place)
        self.place()

    def mouseDoubleClickEvent(self, event) -> None:
        """Back to its usual place at the top."""
        if not self.pet and event.button() == Qt.MouseButton.LeftButton and self._bar.contains(event.position().toPoint()):
            self._drag = None
            self.settings.bar_place = []
            self.placed.emit([])
            self.place()

    def closeEvent(self, event) -> None:  # Alt+F4 hides; Quit is in the menu
        event.ignore()
        self.hide_clicked.emit()
