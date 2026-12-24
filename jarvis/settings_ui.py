"""The Settings window."""

import logging
import threading

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QConicalGradient, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from . import chatgpt, claude_plan, speech, startup
from .config import (
    CONNECTIONS, DATA, SHAPES, DEEPSEEK_MODELS, EFFORTS, GEMINI_MODELS, GPT_MODELS, KEY_PROVIDER, MODELS, SPEEDS, SPOKEN_VOICES, VOICE_MODELS,
    Settings, get_api_key, set_api_key,
)
from .here import MAC, here
from .mouse import SIRI, STYLES
from .pet import FINISHES, HEIGHT, OUTFITS, SIZE_NAMES, WIDTH, picture
from .sheet import Amount, Choice, Form, Switch, Theme

log = logging.getLogger("jarvis")

TALLEST = 780  # the window scrolls rather than fill a big display

ABOUT = {
    "claude_plan": "Uses your plan's normal limits, which your Claude chats share. There is no separate bill. Your "
                   '<a href="https://claude.ai/settings/data-privacy-controls">Claude privacy setting</a> decides '
                   "whether Anthropic can train on what you send, including screenshots.",
    "claude_api": '<a href="https://platform.claude.com/settings/keys">Create a key</a>. '
                  "Each use is billed to your Anthropic account.",
    "gemini": '<a href="https://aistudio.google.com/apikey">Create a key</a>. On the free tier, Google can use what '
              "you send, including screenshots, to improve its products. The paid tier doesn't.",
    "chatgpt_plan": "Requests use your ChatGPT plan and its limits, not an API key. "
                    '<a href="https://chatgpt.com/settings/usage">Manage usage</a>, or disconnect Jarvis there. OpenAI calls '
                    "this a preview, so it can change.",
    "gpt": '<a href="https://platform.openai.com/api-keys">Create a key</a>. '
           "Each use is billed to your OpenAI account, apart from a ChatGPT plan.",
    "deepseek": '<a href="https://platform.deepseek.com/api_keys">Create a key</a>. Very cheap, and billed to your DeepSeek '
                "account. What you send, including screenshots, goes to DeepSeek's servers in China.",
}
KEY_HINT = {"anthropic": "sk-ant-…", "gemini": "Paste your Gemini key", "openai": "sk-…", "deepseek": "sk-…"}
ACCOUNTS = {  # for what runs on a plan: who to ask, and what the button says
    "claude_plan": (claude_plan, "Sign in"),
    "chatgpt_plan": (chatgpt, "Continue with ChatGPT"),
}


def check_key(connection: str, key: str, model: str) -> str:
    """Empty when the key works. Slow: call from a worker thread."""
    if connection == "gemini":
        from .gemini import check_key as check
    elif connection in ("gpt", "deepseek"):
        from .responses_api import check_key as check_one

        return check_one(key, model, connection)
    else:
        from .claude_api import check_key as check
    return check(key, model)


class ColorButton(QPushButton):
    """A swatch and its code. `none` is what it says without a color, if that is allowed."""

    changed = Signal()

    def __init__(self, color: str, none: str = "") -> None:
        super().__init__()
        self.none = none
        self.setFixedSize(116, 32)
        self.set_color(color)
        self.clicked.connect(self._pick)

    def set_color(self, color: str) -> None:
        self.color = color
        self.setText(color.upper() or self.none)
        self.changed.emit()

    def paintEvent(self, _event) -> None:
        p, theme = QPainter(self), Theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(theme.accent, 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.setBrush(theme.line if self.underMouse() else theme.field)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 15, 15)
        p.setPen(QPen(theme.off, 1))
        swatch = QRectF(7.5, 7.5, 17, 17)
        colors = QConicalGradient(swatch.center(), 90)
        for i, color in enumerate([self.color] if self.color else SIRI):
            colors.setColorAt(i / max(1, len(SIRI) - 1), QColor(color))
        p.setBrush(colors)
        p.drawEllipse(swatch)
        p.setFont(self.font())
        p.setPen(theme.text)
        p.drawText(self.rect().adjusted(33, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())

    def _pick(self) -> None:
        picked = QColorDialog.getColor(QColor(self.color), self)
        if picked.isValid():
            self.set_color(picked.name())


class PetPicker(QWidget):
    """Everything he can be, side by side: the core, the animals and the robots. A click or the arrow keys choose one."""

    changed = Signal()
    SCALE = 0.6

    def __init__(self, finish: str, outfit: str = "collar") -> None:
        super().__init__()
        self.finish, self._over = finish, ""
        self.dress(outfit)
        kinds = {key: about.kind if about.kind in ("core", "droid") else "animal" for key, about in FINISHES.items()}
        self._rows = [[key for key in FINISHES if kinds[key] == kind] for kind in ("core", "animal", "droid")]
        self._row = round(HEIGHT * self.SCALE) + 26
        self.setFixedHeight((self._row + 6) * len(self._rows))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName("Who he is")
        self.setAccessibleDescription(FINISHES[finish].name)

    def dress(self, outfit: str) -> None:
        self._pictures = {key: picture(key, scale=self.SCALE, outfit=outfit) for key in FINISHES}
        self.update()

    def choose(self, finish: str) -> None:
        if finish and finish != self.finish:
            self.finish = finish
            self.setAccessibleDescription(FINISHES[finish].name)
            self.update()
            self.changed.emit()

    def _tiles(self) -> dict[str, QRectF]:
        width = self.width() / max(len(row) for row in self._rows)
        return {key: QRectF(i * width + 2, r * (self._row + 6) + 1, width - 4, self._row - 2)
                for r, row in enumerate(self._rows) for i, key in enumerate(row)}

    def _at(self, point) -> str:
        return next((key for key, tile in self._tiles().items() if tile.contains(point)), "")

    def paintEvent(self, _event) -> None:
        p, theme = QPainter(self), Theme()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        for key, tile in self._tiles().items():
            chosen = key == self.finish
            p.setPen(QPen(theme.accent, 2) if chosen else Qt.PenStyle.NoPen)
            p.setBrush(theme.line if key == self._over or chosen else theme.field)
            p.drawRoundedRect(tile.adjusted(1, 1, -1, -1), 14, 14)
            size = QRectF(0, 0, WIDTH * self.SCALE, HEIGHT * self.SCALE)
            size.moveCenter(tile.center())
            size.moveTop(tile.top() + 2)
            p.drawImage(size, self._pictures[key])
            p.setPen(theme.text if chosen else theme.soft)
            p.setFont(self.font())
            p.drawText(tile.adjusted(0, 0, 0, -7), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, FINISHES[key].name)

    def mouseMoveEvent(self, event) -> None:
        self._over = self._at(event.position())
        self.setToolTip(FINISHES[self._over].note if self._over else "")
        self.update()

    def leaveEvent(self, _event) -> None:
        self._over = ""
        self.update()

    def mousePressEvent(self, event) -> None:
        self.choose(self._at(event.position()))

    def keyPressEvent(self, event) -> None:
        along = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        down = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(event.key())
        if along:
            names = [key for row in self._rows for key in row]
            self.choose(names[(names.index(self.finish) + along) % len(names)])
        elif down:
            at = next(i for i, row in enumerate(self._rows) if self.finish in row)
            there = self._rows[max(0, min(at + down, len(self._rows) - 1))]
            self.choose(there[min(self._rows[at].index(self.finish), len(there) - 1)])
        else:
            super().keyPressEvent(event)


class SettingsDialog(QDialog):
    saved = Signal()
    failed = Signal(str)  # what to tell the person
    sample_wanted = Signal(str)  # a voice to try out
    mouse_tried = Signal(str, str)  # a style and color for the mouse, to see them on it
    learn_wanted = Signal()  # he should learn their voice
    pet_tried = Signal(str, str, str)  # a finish, a size and an outfit for the pet
    _checked = Signal(str, str)  # connection, what to say about it
    _listed = Signal(object)  # the models a ChatGPT plan may use: id -> name

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Jarvis settings")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(560)
        self.resize(620, 400)
        theme = Theme()
        self.setStyleSheet(theme.sheet())
        theme.blend_title_bar(self)
        self._checked.connect(self._show_check)
        self._listed.connect(self._show_models)

        self.connection = self._choices(CONNECTIONS, settings.connection)
        self.account = self._note("Checking your sign-in…")
        self.sign_in = QPushButton("Sign in", clicked=self._sign_in)
        self.account_row = self._row(self.account, self.sign_in)
        self.account_row.layout().setStretch(0, 1)
        self.key = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.test = QPushButton("Test key", clicked=self._test)
        self.key_row = self._row(self.key, self.test)
        self.key_result = self._note("")
        self.about = self._note("")
        self._typed: dict[str, str] = {}  # provider -> a key typed here and not saved yet
        self._provider: str | None = None

        self.model = self._choices({k: v[0] for k, v in MODELS.items()}, settings.model)
        self.gemini_model = self._choices({k: v[0] for k, v in GEMINI_MODELS.items()}, settings.gemini_model)
        self.gpt_model = self._choices({k: v[0] for k, v in GPT_MODELS.items()}, settings.gpt_model)
        plan = {k: v[0].split(" (")[0] for k, v in GPT_MODELS.items()}
        self.chatgpt_model = self._choices({settings.chatgpt_model: settings.chatgpt_model} | plan, settings.chatgpt_model)
        self.deepseek_model = self._choices({k: v[0] for k, v in DEEPSEEK_MODELS.items()}, settings.deepseek_model)
        self.models = {"claude_plan": self.model, "claude_api": self.model, "gemini": self.gemini_model, "gpt": self.gpt_model,
                       "chatgpt_plan": self.chatgpt_model, "deepseek": self.deepseek_model}
        self.effort = self._choices(EFFORTS, settings.effort)
        self.speed = self._choices(SPEEDS, settings.action_speed)
        self.voice_model = self._choices(VOICE_MODELS, settings.voice_model)
        self.always_listen = Switch("Always listen for “Jarvis”", checked=settings.always_listen)
        self.listen_note = self._note("Also while it's hidden. The sound stays on this " + here("PC", "Mac")
                                      + ", and only what you say after its name is used.")
        self.in_public = Switch("Others are around", checked=settings.in_public)
        self.public_note = self._note("For school, work or a café: he needs his name every time, doesn't speak, and approvals "
                                      "are by click only.")
        self.only_owner = Switch("Leave out voices that aren't mine", checked=settings.only_owner)
        self.learn = QPushButton("Learn my voice", clicked=self._learn)
        self.owner_row = self._row(self.only_owner, self.learn)
        self.owner_row.layout().setStretch(0, 1)
        self.owner_note = self._note("You read five sentences. The sound isn't kept, and nothing leaves this " + here("PC", "Mac")
                                     + ". Voices that are much like yours, and short words, can still get through.")
        self.speak = Switch("Read replies out loud", checked=settings.speak_replies)
        self.speak_note = self._note("A free AI voice that runs on this " + here("PC", "Mac") + ". Turning it on downloads it once (354 MB).")
        self.speak_voice = self._choices(SPOKEN_VOICES, settings.speak_voice)
        self.sample = QPushButton("Hear it", clicked=lambda: self.sample_wanted.emit(self.speak_voice.currentData()))
        self.speak_row = self._row(self.speak_voice, self.sample)
        self.speak_row.layout().setStretch(0, 1)
        self.speak_row.setEnabled(settings.speak_replies)
        self.speak.toggled.connect(self.speak_row.setEnabled)
        self.shape = self._choices(SHAPES, settings.shape)
        self.shape_note = self._note("")
        self.pet_finish = PetPicker(settings.pet_finish, settings.pet_outfit)
        self.pet_outfit = self._choices(OUTFITS, settings.pet_outfit)
        self.pet_outfit.currentIndexChanged.connect(lambda: self.pet_finish.dress(self.pet_outfit.currentData()))
        self.pet_size = self._choices(SIZE_NAMES, settings.pet_size)
        self.pet_stays = Switch("Stays on the screen while you don't need him", checked=settings.pet_stays)
        for signal in (self.pet_finish.changed, self.pet_size.currentIndexChanged, self.pet_outfit.currentIndexChanged):
            signal.connect(lambda: self.pet_tried.emit(self.pet_finish.finish, self.pet_size.currentData(), self.pet_outfit.currentData()))
        self.pet_finish.changed.connect(self._shape_changed)
        self.mouse_style = self._choices({key: style.name for key, style in STYLES.items()}, settings.mouse_style)
        self.mouse_note = self._note("")
        self.mouse_color = ColorButton(settings.mouse_color, none="Its own")
        self.own_color = QPushButton("Use its own", clicked=lambda: self.mouse_color.set_color(""))
        self.mouse_colors = QWidget()
        colors = QHBoxLayout(self.mouse_colors)
        colors.setContentsMargins(0, 0, 0, 0)
        colors.addWidget(self.own_color)
        colors.addWidget(self.mouse_color)
        self._describe_mouse()
        self.mouse_style.highlighted.connect(lambda index: self._try_mouse(self.mouse_style.itemData(index)))
        self.mouse_style.currentIndexChanged.connect(lambda: self._try_mouse(self.mouse_style.currentData()))
        self.mouse_color.changed.connect(lambda: self._try_mouse(self.mouse_style.currentData()))
        self.auto_continue = Switch("Approvals continue by themselves after 5 seconds", checked=settings.auto_continue)
        self.instructions = QPlainTextEdit(settings.custom_instructions)
        self.instructions.setPlaceholderText("For example: Use " + here("Edge", "Safari") + " for browsing. My music app is Spotify.")
        self.instructions.setFixedHeight(76)
        self.address = QLineEdit(settings.address, maxLength=40)
        self.address.setPlaceholderText("Optional: Sir, Boss, or your name")
        self.address.setFixedWidth(280)
        self.town = QLineEdit(settings.town, maxLength=60)
        self.town.setPlaceholderText("Optional: for the weather")
        self.town.setFixedWidth(280)
        self.town_note = self._note("For “Good morning” and “What's the weather?”. The name of the town, and nothing else, goes to "
                                    "open-meteo.com when you ask.")
        self.hotkey = QKeySequenceEdit(QKeySequence(settings.hotkey))
        self.hotkey.setFixedWidth(150)
        self.startup = Switch(here("Start with Windows", "Start when you log in"), checked=startup.is_on())
        self.startup_note = self._note("It starts hidden and waits for its name.")
        self.pause = Amount(minimum=0, maximum=100, singleStep=0.5, value=settings.pause_every_usd, prefix="$")
        self.pause.setSpecialValueText("Never")
        self.text_color = ColorButton(settings.text_color)
        self.background_color = ColorButton(settings.background_color)

        self.form = form = Form()
        if MAC:
            from .mac_permissions import add_rows

            add_rows(form)
        form.section("What Jarvis looks like")
        form.addRow("Jarvis is", self.shape)
        form.addRow("He is", self.pet_finish, below=True)
        form.addRow("Wears", self.pet_outfit)
        form.addRow("Size", self.pet_size)
        form.addRow("", self.pet_stays)
        form.addRow("", self.shape_note)
        form.section("Intelligence")
        form.addRow("Runs on", self.connection)
        form.addRow("Account", self.account_row)
        form.addRow("API key", self.key_row)
        form.addRow("", self.key_result)
        form.addRow("", self.about)
        for box in dict.fromkeys(self.models.values()):
            form.addRow("Model", box)
        form.addRow("Thinking", self.effort)
        form.section("Voice")
        form.addRow("Voice to text", self.voice_model)
        form.addRow("", self.always_listen)
        form.addRow("", self.listen_note)
        form.addRow("", self.in_public)
        form.addRow("", self.public_note)
        form.addRow("", self.owner_row)
        form.addRow("", self.owner_note)
        form.addRow("", self.speak)
        form.addRow("", self.speak_note)
        form.addRow("Jarvis's voice", self.speak_row)
        form.setRowVisible(self.speak_note, not speech.installed())
        form.section("You")
        form.addRow("Jarvis calls you", self.address)
        form.addRow("Your town", self.town)
        form.addRow("", self.town_note)
        form.addRow("Instructions and memory", self.instructions, below=True)
        form.section("Working on your " + here("PC", "Mac"))
        form.addRow("Mouse speed", self.speed)
        form.addRow("", self.auto_continue)
        form.addRow("Pause and ask every", self.pause)
        form.section("Light around your mouse")
        form.addRow("Style", self.mouse_style)
        form.addRow("", self.mouse_note)
        form.addRow("Color", self.mouse_colors)
        form.section("Opening Jarvis")
        form.addRow("Open or hide", self.hotkey)
        form.addRow("", self.startup)
        form.addRow("", self.startup_note)
        form.section("Colors")
        form.addRow("Text", self.text_color)
        form.addRow("Glass", self.background_color)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        buttons.setContentsMargins(22, 0, 22, 0)
        self.area = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setWidget(form)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 16)
        layout.setSpacing(12)
        layout.addWidget(self.area)
        layout.addWidget(buttons)

        self._shape_changed()
        self.shape.currentIndexChanged.connect(self._shape_changed)
        self._connection_changed()
        self.connection.currentIndexChanged.connect(self._connection_changed)

    def _learn(self) -> None:
        self.reject()  # the sentences are in the conversation, which this window would cover
        self.learn_wanted.emit()

    def show_company(self) -> None:
        """What was changed by voice, or in the menu, while this window is open."""
        known = (DATA / "voice" / "owner.npz").exists()
        self.in_public.setChecked(self.settings.in_public)
        self.only_owner.setChecked(self.settings.only_owner and known)
        self.only_owner.setEnabled(known)
        self.learn.setText("Learn it again" if known else "Learn my voice")

    def _fit(self) -> None:
        """As tall as the visible rows need, but never taller than the screen: then it scrolls."""
        self.form.activate()
        rows = self.form.totalHeightForWidth(self.width())
        rest = self.layout().totalSizeHint().height() - self.area.sizeHint().height()
        self.resize(self.width(), min(rows + rest, TALLEST, self.screen().availableGeometry().height() - 60))

    @staticmethod
    def _choices(options: dict[str, str], current: str) -> Choice:
        box = Choice()
        for value, label in options.items():
            box.addItem(label, value)
        box.setCurrentIndex(box.findData(current))
        return box

    @staticmethod
    def _note(text: str) -> QLabel:
        color = Theme().link.name()
        label = QLabel(text, objectName="note", wordWrap=True, openExternalLinks=True)
        label.setStyleSheet(f"a {{ color: {color}; }}")
        palette = label.palette()
        palette.setColor(palette.ColorRole.Link, color)
        label.setPalette(palette)
        return label

    @staticmethod
    def _row(*widgets) -> QWidget:
        row = QWidget(objectName="cell")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in widgets:
            layout.addWidget(widget)
        return row

    # --- what Jarvis looks like ---------------------------------------------------------

    def _shape_changed(self) -> None:
        pet = self.shape.currentData() == "pet"
        for widget in (self.pet_finish, self.pet_size, self.pet_stays):
            self.form.setRowVisible(widget, pet)
        self.form.setRowVisible(self.pet_outfit, pet and FINISHES[self.pet_finish.finish].kind not in ("droid", "core"))
        self.shape_note.setText(
            "Click him to type and see what he is doing. Drag him anywhere. A right-click opens his menu." if pet else
            "Drag it anywhere. A double-click on the glass puts it back at the top.")
        self._fit()

    def show_appearance(self) -> None:
        """Jarvis has changed it while this window is open."""
        s = self.settings
        self.shape.setCurrentIndex(self.shape.findData(s.shape))
        self.pet_finish.choose(s.pet_finish)
        self.pet_size.setCurrentIndex(self.pet_size.findData(s.pet_size))
        self.pet_outfit.setCurrentIndex(self.pet_outfit.findData(s.pet_outfit))

    # --- the mouse --------------------------------------------------------------------

    def _describe_mouse(self) -> None:
        self.mouse_note.setText(f"{STYLES[self.mouse_style.currentData()].note}. It shows while Jarvis works. "
                                "You can also ask him to change it.")
        self.own_color.setVisible(bool(self.mouse_color.color))

    def _try_mouse(self, style: str) -> None:
        self._describe_mouse()
        self.mouse_tried.emit(style, self.mouse_color.color)

    def show_mouse(self, style: str, color: str) -> None:
        """Jarvis has changed it while this window is open."""
        self.mouse_style.setCurrentIndex(self.mouse_style.findData(style))
        self.mouse_color.set_color(color)

    # --- what Jarvis runs on ----------------------------------------------------------

    def _connection_changed(self) -> None:
        """Show only the rows that matter for the chosen connection."""
        connection = self.connection.currentData()
        if self._provider:
            self._typed[self._provider] = self.key.text()
        self._provider = KEY_PROVIDER.get(connection)
        on_plan = connection in ACCOUNTS
        for widget, visible in (
            (self.account_row, on_plan), (self.key_row, not on_plan), (self.key_result, False), (self.pause, not on_plan),
            *((box, box is self.models[connection]) for box in dict.fromkeys(self.models.values())),
        ):
            self.form.setRowVisible(widget, visible)
        self.about.setText(ABOUT[connection].replace("<a ", f'<a style="color: {Theme().link.name()}" '))
        if self._provider:
            saved = bool(get_api_key(self._provider))
            self.key.setText(self._typed.get(self._provider, ""))
            self.key.setPlaceholderText("Saved. Paste a new key to replace it" if saved else KEY_HINT[self._provider])
            self.test.setEnabled(True)
        else:
            self.sign_in.setText(ACCOUNTS[connection][1])
            self._check_account(ACCOUNTS[connection][0].account, "Checking your sign-in…")
        self._fit()

    def _in_background(self, connection: str, work) -> None:
        def run() -> None:
            try:
                message = work()
            except Exception as err:
                log.warning("Settings could not find something out: %s", type(err).__name__)
                message = "That didn't work. Try again."
            try:
                self._checked.emit(connection, message)
            except RuntimeError:
                pass  # Settings was closed in the meantime

        threading.Thread(target=run, daemon=True).start()

    def _check_account(self, work, waiting: str) -> None:
        connection = self.connection.currentData()
        self.sign_in.setEnabled(False)
        self.account.setText(waiting)
        self._in_background(connection, lambda: work()[1])

    def _sign_in(self) -> None:
        if self.sign_in.text() == "Sign out":
            self._check_account(chatgpt.sign_out, "Signing out…")
        else:
            self._check_account(ACCOUNTS[self.connection.currentData()][0].sign_in, "Approve it in the browser tab that just opened…")

    def _list_models(self) -> None:
        """OpenAI decides which models a plan has, so ask."""
        def run() -> None:
            try:
                self._listed.emit(chatgpt.models())
            except RuntimeError:
                pass  # Settings was closed in the meantime
            except Exception:
                log.warning("Could not list the ChatGPT models", exc_info=True)

        threading.Thread(target=run, daemon=True).start()

    def _show_models(self, models: dict) -> None:
        if not models:
            return
        box = self.chatgpt_model
        chosen = box.currentData()
        box.clear()
        for value, label in models.items():
            box.addItem(label, value)
        box.setCurrentIndex(max(0, box.findData(chosen)))

    def _test(self) -> None:
        connection = self.connection.currentData()
        key = self.key.text().strip() or get_api_key(self._provider)
        self.form.setRowVisible(self.key_result, True)
        if not key:
            self.key_result.setText("Paste a key first.")
            return
        self.test.setEnabled(False)
        self.key_result.setText("Checking…")
        model = self.models[connection].currentData()
        self._in_background(connection, lambda: check_key(connection, key, model) or "This key works.")

    def _show_check(self, connection: str, message: str) -> None:
        if connection != self.connection.currentData():
            return  # they have chosen another one since
        if connection in ACCOUNTS:
            ready = message.startswith("Signed in")
            self.sign_in.setEnabled(True)
            self.sign_in.setText({"claude_plan": "Switch account", "chatgpt_plan": "Sign out"}[connection] if ready
                                 else ACCOUNTS[connection][1])
            self.account.setText(message)
            if ready and connection == "chatgpt_plan":
                self._list_models()
        else:
            self.test.setEnabled(True)
            self.key_result.setText(message)
        self._fit()

    def _save(self) -> None:
        if self._provider:
            self._typed[self._provider] = self.key.text()
        for provider, key in self._typed.items():
            if key.strip():
                set_api_key(key, provider)
        s = self.settings
        s.connection = self.connection.currentData()
        s.model, s.gemini_model = self.model.currentData(), self.gemini_model.currentData()
        s.gpt_model, s.deepseek_model = self.gpt_model.currentData(), self.deepseek_model.currentData()
        s.chatgpt_model = self.chatgpt_model.currentData()
        s.effort = self.effort.currentData()
        s.action_speed, s.voice_model = self.speed.currentData(), self.voice_model.currentData()
        s.always_listen, s.auto_continue = self.always_listen.isChecked(), self.auto_continue.isChecked()
        s.in_public, s.only_owner = self.in_public.isChecked(), self.only_owner.isChecked()
        s.speak_replies, s.speak_voice = self.speak.isChecked(), self.speak_voice.currentData()
        s.custom_instructions = self.instructions.toPlainText()
        s.address, s.town = " ".join(self.address.text().split()), " ".join(self.town.text().split())
        s.hotkey = self.hotkey.keySequence().toString() or s.hotkey
        s.pause_every_usd = self.pause.value()
        s.text_color, s.background_color = self.text_color.color, self.background_color.color
        s.mouse_style, s.mouse_color = self.mouse_style.currentData(), self.mouse_color.color
        s.shape, s.pet_stays = self.shape.currentData(), self.pet_stays.isChecked()
        s.pet_finish, s.pet_size = self.pet_finish.finish, self.pet_size.currentData()
        s.pet_outfit = self.pet_outfit.currentData()
        s.save()
        if self.startup.isChecked() != startup.is_on():
            try:
                startup.set_on(self.startup.isChecked())
            except OSError:
                log.exception("Could not change starting at sign-in")
                self.failed.emit(here("Windows didn't let me change whether I start with it.",
                                      "macOS didn't let me change whether I start when you log in."))
        self.saved.emit()
        self.accept()
