"""Claude through the user's own Claude plan.

Jarvis runs Anthropic's unmodified Claude Code program, signed in by the user,
with all of its own tools turned off. Claude Code talks to Claude; Jarvis only
supplies the screen, mouse and keyboard tools. Jarvis never sees the sign-in.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import subprocess
import threading
import time
import uuid
import zlib
from collections import deque
from datetime import datetime
from pathlib import Path

from . import config
from .brain import STILL, Brain, BrainError, Call, Image, Outcome, shared_tools
from .desktop import ActionError, Stopped
from .here import MAC, here
from .tool_server import ToolServer

log = logging.getLogger("jarvis")

SIGN_IN = "You're not signed in to Claude. Open Settings and click Sign in."
NOT_INSTALLED = "Claude Code isn't installed. Get it from claude.com/code, or switch to an API key in Settings."
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # only Windows would open a console
HOUR_MS = "3600000"  # approvals can wait a long time for the person
GLIMPSE_SECONDS = 90  # for one question about the screen, while he watches it

_point = {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
COMPUTER_TOOL = {
    "name": "computer",
    "description": (
        "Use the mouse and keyboard, and look at the screen. The actions run in order and stop at the first one that "
        "fails. A fresh screenshot comes back at the end. Coordinates are [x, y] pixels in the latest screenshot."
    ),
    "schema": {
        "type": "object",
        "properties": {
            "note": {"type": "string", "description": "What you're doing, in a few words the user sees while it runs, "
                                                      "such as 'Opening the File menu'"},
            "actions": {"type": "array", "minItems": 1, "items": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": [
                        "left_click", "right_click", "middle_click", "double_click", "triple_click", "left_click_drag",
                        "mouse_move", "scroll", "type", "key", "hold_key", "wait", "zoom", "screenshot"]},
                    "coordinate": {**_point, "description": "Where to click, scroll or move to, or where a drag ends"},
                    "start_coordinate": {**_point, "description": "Where a drag starts"},
                    "text": {"type": "string", "description": (
                        "type: the text. key and hold_key: a key or combination such as Return, "
                        + here("ctrl+s or alt+Tab. ", "cmd+s or cmd+Tab. ")
                        + "Clicks and scroll: a modifier to hold, such as " + here("ctrl", "cmd"))},
                    "scroll_direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
                    "scroll_amount": {"type": "integer", "description": "Wheel notches, 1 to 50"},
                    "repeat": {"type": "integer", "description": "key: how many times to press it"},
                    "duration": {"type": "number", "description": "wait and hold_key: seconds"},
                    "region": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4,
                               "description": "zoom: [x0, y0, x1, y1] to see enlarged"},
                },
                "required": ["action"],
            }},
        },
        "required": ["note", "actions"],
    },
}
TOOLS = [COMPUTER_TOOL, *shared_tools("screenshot pixels")]
SIGNED_OUT = ("authentication_failed", "oauth_org_not_allowed")
ALONE = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


# --- the Claude Code program ---------------------------------------------------------

def find_claude() -> str:
    """Path of the installed Claude Code, or an empty string."""
    name = here("claude.exe", "claude")
    places = [Path.home() / ".local" / "bin"]
    if MAC:  # an app doesn't get the search path that the Terminal has
        places += [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    return next((str(place / name) for place in places if (place / name).exists()), None) or shutil.which(name) or ""


def _environment(**extra: str) -> dict[str, str]:
    """The user's environment without anything that would redirect or re-bill Claude Code.

    An API key found here would be used, and charged, instead of the plan.
    """
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ANTHROPIC", "CLAUDE"))}
    if "CLAUDE_CONFIG_DIR" in os.environ:  # where the user keeps their sign-in
        env["CLAUDE_CONFIG_DIR"] = os.environ["CLAUDE_CONFIG_DIR"]
    env["NO_PROXY"] = ",".join(filter(None, [env.get("NO_PROXY"), "127.0.0.1"]))
    env.update(extra)
    return env


def account() -> tuple[bool, str]:
    """(ready, what to tell the person). Slow: call from a worker thread."""
    claude = find_claude()
    if not claude:
        return False, NOT_INSTALLED
    try:
        output = subprocess.run([claude, "auth", "status"], env=_environment(), capture_output=True, timeout=30,
                                stdin=subprocess.DEVNULL, creationflags=NO_WINDOW).stdout
        status = json.loads(output)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("Could not check the Claude sign-in: %s", err)
        return False, "Couldn't check your Claude sign-in. Try again in a moment."
    if not status.get("loggedIn") or status.get("authMethod") != "claude.ai":
        return False, "Not signed in yet. Click Sign in and approve it in your browser."
    plan = str(status.get("subscriptionType") or "").title()
    return True, f"Signed in to your Claude {plan} plan." if plan else "Signed in to Claude."


def sign_in() -> tuple[bool, str]:
    """Open Anthropic's sign-in page in the browser and wait. Slow: call from a worker thread."""
    claude = find_claude()
    if not claude:
        return False, NOT_INSTALLED
    try:  # stdin stays open: at end of input the program would stop waiting for the browser
        with subprocess.Popen([claude, "auth", "login", "--claudeai"], env=_environment(), stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=NO_WINDOW) as process:
            try:
                process.wait(300)
            except subprocess.TimeoutExpired:
                process.kill()
    except OSError as err:
        return False, f"Couldn't open the sign-in page: {err}"
    return account()


class ClaudeCode:
    """One running Claude Code conversation."""

    def __init__(self, command: list[str], env: dict[str, str]) -> None:
        folder = config.DATA / "claude"  # an empty folder, so no project files are picked up
        folder.mkdir(parents=True, exist_ok=True)
        self.events: queue.Queue[dict | None] = queue.Queue()  # None: the program has ended
        self.errors: deque[str] = deque(maxlen=20)
        self._outbox: queue.Queue[str | None] = queue.Queue()  # None: nothing more comes
        self.process = subprocess.Popen(
            command, env=env, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
        )
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._read_errors, daemon=True).start()
        threading.Thread(target=self._write, daemon=True).start()

    def _read(self) -> None:
        with self.process.stdout as lines:
            for line in lines:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    self.events.put(event)
        self.events.put(None)

    def _read_errors(self) -> None:
        with self.process.stderr as lines:
            self.errors.extend(lines)

    def _write(self) -> None:
        """In a thread of its own: a program that hangs doesn't read, and writing to it would wait for ever."""
        try:
            while (line := self._outbox.get()) is not None:
                self.process.stdin.write(line)
                self.process.stdin.flush()
        except (OSError, ValueError):
            pass  # it has ended, which `_read` notices
        try:
            self.process.stdin.close()
        except OSError:
            pass  # unsent input for a program that has gone

    def send(self, message: dict) -> None:
        if self.process.poll() is not None:
            raise RuntimeError(f"Claude Code stopped. {self.last_error()}".strip())
        self._outbox.put(json.dumps(message) + "\n")

    def last_error(self) -> str:
        return " ".join(line.strip() for line in list(self.errors)[-3:])[:300]

    def close(self) -> None:
        self.process.kill()
        self.process.wait()
        self._outbox.put(None)


class ClaudePlanBrain(Brain):
    light_model = "claude-haiku-5-5"

    def __init__(self, settings, desktop, ui, command: list[str] | None = None) -> None:
        self._command = command  # tests run a stand-in for Claude Code
        self._claude: ClaudeCode | None = None
        self._server: ToolServer | None = None
        self._images = 0
        self._in_turn = False  # Claude is working on a request
        self._sent: dict[str, str] = {}  # message id -> how far Claude Code has got with it
        self._one_at_a_time = threading.Lock()
        self._limits: dict = {}
        self._extra_usage_approved = False
        self._glimpses: set[ClaudeCode] = set()
        self._closed = False
        super().__init__(settings, desktop, ui)

    def _new_conversation(self) -> None:
        super()._new_conversation()
        self._end()

    def _warm_up(self) -> None:
        """Claude Code takes most of a second to start. Nothing is sent to Claude yet."""
        if self._claude and self._claude.process.poll() is not None:
            self._end()  # it has quit in the meantime
        if self._claude is None:
            self._claude = self._start()
        if self._closed:
            self._end()

    def close(self) -> None:
        self._closed = True
        self._end()
        for claude in list(self._glimpses):
            claude.close()
        server, self._server = self._server, None
        if server:
            server.close()

    def _end(self) -> None:
        """Close this conversation's Claude Code, if it is running."""
        claude, self._claude = self._claude, None
        self._in_turn = False
        self._images = 0
        self._sent.clear()
        if claude:
            claude.close()

    def _image_count(self) -> int:
        return self._images

    # --- running Claude Code --------------------------------------------------------------

    def _start(self) -> ClaudeCode:
        if self._server is None:
            self._server = ToolServer(TOOLS, self._call_tool)
        command = self._command or [find_claude()]
        if not command[0]:
            raise ActionError(NOT_INSTALLED)
        server = {"type": "http", "url": self._server.url, "alwaysLoad": True, "timeout": int(HOUR_MS),
                  "headers": {"Authorization": "Bearer ${JARVIS_TOOL_TOKEN}"}}
        options = self._options(self._model, self._effort, self._system, "system-prompt.txt", {"jarvis": server})
        return ClaudeCode([*command, *options, "--include-partial-messages", "--allowedTools", "mcp__jarvis"], _environment(
            JARVIS_TOOL_TOKEN=self._server.token, CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT=HOUR_MS, **ALONE))

    @staticmethod
    def _options(model: str, effort: str, system: str, file: str, servers: dict) -> list[str]:
        prompt = config.DATA / file  # a file, since a Windows command line has a length limit
        prompt.parent.mkdir(parents=True, exist_ok=True)
        if not prompt.exists() or prompt.read_text("utf-8") != system:
            prompt.write_text(system, "utf-8")
        return [
            "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--model", model, "--effort", effort, "--system-prompt-file", str(prompt),
            # Only the tools in `servers`: none of Claude Code's own, and none of the user's Claude Code setup.
            "--tools", "", "--mcp-config", json.dumps({"mcpServers": servers}), "--strict-mcp-config",
            "--permission-mode", "dontAsk", "--restricted", "--disable-slash-commands",
            # Conversations with screenshots stay small and are not saved to disk.
            "--autocompact", "100000", "--no-session-persistence",
        ]

    def _glimpse(self, model: str, system: str, words: str, pictures: list[str]) -> str:
        """In a Claude Code of its own, which gets no tools at all and ends after its answer."""
        if self._limits.get("isUsingOverage") and not self._extra_usage_approved:
            raise BrainError("You're past your Claude plan's limits, and Anthropic bills extra usage separately.")
        command = self._command or [find_claude()]
        if not command[0]:
            raise ActionError(NOT_INSTALLED)
        file = f"watch-prompt-{zlib.crc32(system.encode()):08x}.txt"  # there are only a few, and two watches may ask at the same time
        claude = ClaudeCode([*command, *self._options(model, "low", system, file, {})], _environment(**ALONE))
        self._glimpses.add(claude)
        try:
            claude.send(_message(words, pictures))
            error, end = "", time.monotonic() + GLIMPSE_SECONDS
            while (left := end - time.monotonic()) > 0:
                try:
                    event = claude.events.get(timeout=left)
                except queue.Empty:
                    break
                if event is None:
                    raise RuntimeError(f"Claude Code stopped unexpectedly. {claude.last_error()}".strip())
                kind = event.get("type")
                if kind == "rate_limit_event":
                    self._show_limits(event.get("rate_limit_info") or {})
                elif kind == "assistant":
                    error = event.get("error") or error
                elif kind == "result" and event.get("is_error"):
                    message = self._explain_result(error, str(event.get("result") or ""))
                    lasting = error in SIGNED_OUT or error == "rate_limit" and self._limits.get("status") == "rejected"
                    raise BrainError(message) if lasting else RuntimeError(message)
                elif kind == "result":
                    return str(event.get("result") or "")
            raise TimeoutError
        finally:
            self._glimpses.discard(claude)
            claude.close()

    def _say(self, text: str, picture: str = "") -> None:
        message = _message(text, [picture] if picture else [])
        self._images += bool(picture)
        self._sent[message["uuid"]] = "sent"
        self._claude.send(message)

    def _let_go(self, stop: threading.Event) -> None:
        """An action or a question may still be going on in the server's thread, for example when Claude Code has quit."""
        if self._one_at_a_time.locked():
            by_him = not self.desktop.cancel.is_set()
            self.desktop.cancel.set()  # which ends both
            if self._one_at_a_time.acquire(timeout=30):
                self._one_at_a_time.release()
            else:
                log.error("An action doesn't end")
            if by_him and not stop.is_set():
                self.desktop.cancel.clear()

    def _work(self, text: str) -> None:
        if self._claude and self._claude.process.poll() is not None:
            self._new_conversation()  # it has quit since the last request
        opening, picture = self._opening(text), self.desktop.first_look()
        if self._claude is None:
            self._claude = self._start()
        claude = self._claude  # closing Jarvis clears the attribute
        self._sent.clear()
        self._in_turn = self._started = True
        self._asked()
        self._say(opening, picture)
        error, talking = "", False
        while True:
            if self.desktop.cancel.is_set():
                raise Stopped
            follow_up = self._take_queued()
            if follow_up:  # Claude reads it as soon as the current action is done
                self._say(follow_up)
            try:
                event = claude.events.get(timeout=0.05)
            except queue.Empty:
                if self._one_at_a_time.locked():  # he is doing something himself, or waits for the person
                    self._wait_from_now()
                else:
                    self._be_patient()
                continue
            if event is None:
                if self.desktop.cancel.is_set():
                    raise Stopped
                raise RuntimeError(f"Claude Code stopped unexpectedly. {claude.last_error()}".strip())

            kind = event.get("type")
            if kind == "system" and event.get("subtype") == "api_retry":
                self.ui.status(f"{STILL}. Claude is busy, so I'm trying again")  # not a sign of life: this can go on for minutes
                continue
            part = event.get("event") or {}
            thinking = kind == "system" and event.get("subtype") == "thinking_tokens"  # it counts them while nothing else comes
            if thinking or kind in ("stream_event", "assistant", "user", "result") and part.get("type") != "ping":
                self._heard()
            else:
                self._alive()
            if kind == "stream_event":
                if part.get("type") == "message_start":
                    talking = False
                elif part.get("type") == "content_block_delta" and part["delta"].get("type") == "text_delta":
                    if not talking:
                        self.ui.reply_start()
                        talking = True
                    self.ui.reply_text(part["delta"]["text"])
                    self._heard(seen=True)
            elif kind == "command_lifecycle" and event.get("command_uuid") in self._sent:
                self._sent[event["command_uuid"]] = event.get("state", "")
            elif kind == "rate_limit_event":
                self._show_limits(event.get("rate_limit_info") or {})
            elif kind == "assistant":
                error = event.get("error") or error
                said = [b["text"] for b in event["message"].get("content", []) if b.get("type") == "text"]
                self._actions.extend(f"said: {words}" for words in said if words.strip())
            elif kind == "result":
                if event.get("is_error"):
                    raise BrainError(self._explain_result(error, str(event.get("result") or "")))
                if event.get("stop_reason") == "refusal":
                    raise BrainError("Claude declined this request. Try asking a different way.")
                if any(state in ("sent", "queued") for state in self._sent.values()):
                    self._sent = {k: v for k, v in self._sent.items() if v in ("sent", "queued")}
                    continue  # a message arrived too late for this turn, so another turn follows
                self._in_turn = False
                self._finished(str(event.get("result") or "").strip())
                return

    def _after_stop(self) -> None:
        """Interrupt Claude but keep the conversation. If that doesn't work, start over."""
        if not self._in_turn or not self._claude:
            return
        if any(state in ("sent", "queued") for state in self._sent.values()):
            return self._new_conversation()  # an unread message would start another turn
        self._in_turn = False
        try:
            self._claude.send({"type": "control_request", "request_id": str(uuid.uuid4()),
                               "request": {"subtype": "interrupt"}})
            deadline, missing = time.monotonic() + 2, {"control_response", "result"}
            while True:
                event = self._claude.events.get(timeout=max(0.01, deadline - time.monotonic()))
                if event is None:
                    break
                missing.discard(event.get("type"))
                if not missing:  # with the result alone, the interruption could still hit the next request
                    return
        except (queue.Empty, RuntimeError):
            pass
        self._new_conversation()

    # --- limits and errors ----------------------------------------------------------------------

    def _show_limits(self, info: dict) -> None:
        self._limits = info
        windows = info.get("unifiedWindows") or {}
        lines = []
        for key, name in (("five_hour", "5-hour limit"), ("seven_day", "Weekly limit")):
            window = windows.get(key) or {}
            if window.get("utilization") is not None:
                lines.append((window["utilization"], f"{name}: {window['utilization']:.0%} used, "
                                                     f"resets {_clock(window.get('resetsAt'))}"))
        if info.get("isUsingOverage"):
            self.ui.usage("Extra usage", "You're past your plan's limits. Anthropic bills extra usage separately.")
        elif lines:
            most = max(lines)[0]
            self.ui.usage(f"{most:.0%} of plan limit", "\n".join(line for _, line in lines))

    def _explain_result(self, error: str, text: str) -> str:
        if error in SIGNED_OUT:
            return SIGN_IN
        if error == "rate_limit" and self._limits.get("status") == "rejected":
            return (f"You've reached your Claude plan's limit. It resets {_clock(self._limits.get('resetsAt'))}. "
                    "Until then, you can switch to an API key in Settings.")
        log.error("Claude Code error %s: %s", error, text)
        return text or "Claude couldn't finish this. Try again."

    # --- tools: called from the server's threads ----------------------------------------------------

    def _call_tool(self, name: str, args: dict) -> Outcome:
        stop = self._stop  # of the task this belongs to
        with self._one_at_a_time:
            if not self._in_turn or stop.is_set() or stop is not self._stop or self.desktop.cancel.is_set():
                return Outcome(["Not executed: the user pressed Stop."], error=True)
            try:
                self._count_step()
                if self._limits.get("isUsingOverage") and not self._extra_usage_approved:
                    question = "You're past your Claude plan's limits. Anthropic bills extra usage separately."
                    self._go_on_only_if("Keep going on extra usage?", question)
                    self._extra_usage_approved = True
                outcomes, stopped = self._execute(self._calls(name, args))
                if stopped:
                    raise Stopped
            except Stopped:
                stop.set()  # and not `self._stop`, which may be the next task's already
                self.desktop.cancel.set()
                return Outcome(["The user pressed Stop."], error=True)
            except ActionError as err:
                return Outcome([str(err)], error=True)
            except Exception as err:
                log.exception("Tool %s failed", name)
                return Outcome([f"{name} failed: {err}"], error=True)
            self.ui.status("Thinking")
            combined = self._combine(name, args, outcomes)
            self._images += sum(isinstance(part, Image) for part in combined.parts)
            return combined

    @staticmethod
    def _calls(name: str, args: dict) -> list[Call]:
        if name != "computer":
            return [Call(name, args)]
        actions = args.get("actions")
        if not isinstance(actions, list) or not actions or not all(isinstance(a, dict) for a in actions):
            raise ActionError("actions must be a list with at least one action")
        note = str(args.get("note") or "")
        return [Call(str(a.get("action")), {k: v for k, v in a.items() if k != "action"}, note) for a in actions]

    @staticmethod
    def _combine(name: str, args: dict, outcomes: list[Outcome]) -> Outcome:
        """One answer for the whole group, saying what happened to each action."""
        if len(outcomes) == 1:
            return outcomes[0]
        parts: list[str | Image] = []
        for number, (action, outcome) in enumerate(zip(args["actions"], outcomes), 1):
            words = " ".join(part for part in outcome.parts if isinstance(part, str))
            parts.append(f"{number}. {action.get('action')}: {words or 'OK'}")
            parts.extend(part for part in outcome.parts if isinstance(part, Image))
        return Outcome(parts, any(outcome.error for outcome in outcomes))


def _message(text: str, pictures: list[str]) -> dict:
    """One message of the user's, as Claude Code reads it."""
    content: list[dict] = [{"type": "text", "text": text}]
    content += [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": picture}} for picture in pictures]
    return {"type": "user", "uuid": str(uuid.uuid4()), "message": {"role": "user", "content": content}, "parent_tool_use_id": None}


def _clock(timestamp) -> str:
    """'at 6:50 PM', or 'on Tuesday at 6:50 PM' when that isn't today."""
    if not timestamp:
        return "later"
    when = datetime.fromtimestamp(timestamp)
    time_of_day = when.strftime("%I:%M %p").lstrip("0")
    return f"at {time_of_day}" if when.date() == datetime.now().date() else f"on {when:%A} at {time_of_day}"
