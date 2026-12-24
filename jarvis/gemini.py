"""Gemini through Google's Interactions API, with the user's own key.

The whole conversation is sent each time and Google is asked not to store it.
Coordinates from Gemini run from 0 to 1000 across and down the screenshot.
Its rules for operating a computer: every result comes with a picture of the screen, and that picture is a PNG.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import queue
import threading
from collections.abc import Iterator

import httpx2 as httpx
from PIL import Image as Picture

from .brain import Brain, BrainError, Call, Image, Outcome, shared_tools
from .config import GEMINI_MODELS, get_api_key
from .desktop import ActionError, Stopped

log = logging.getLogger("jarvis")

URL = "https://generativelanguage.googleapis.com/v1beta"
CLICKS = {"click": "left_click", "double_click": "double_click", "triple_click": "triple_click",
          "middle_click": "middle_click", "right_click": "right_click", "move": "mouse_move"}
ZOOM = {
    "name": "zoom",
    "description": "See part of the screen enlarged, to read small text. "
                   "region is [left, top, right, bottom], from 0 to 1000 across and down the screenshot.",
    "schema": {"type": "object", "required": ["region"],
               "properties": {"region": {"type": "array", "items": {"type": "number"}}}},
}


def _simple(schema):
    """Gemini accepts only part of JSON Schema."""
    if isinstance(schema, dict):
        return {k: _simple(v) for k, v in schema.items() if k != "additionalProperties"}
    return [_simple(v) for v in schema] if isinstance(schema, list) else schema


TOOLS = [
    {"type": "computer_use", "environment": "desktop", "enable_prompt_injection_detection": True,
     "excluded_predefined_functions": ["key_down", "key_up", "mouse_down", "mouse_up"]},
    *({"type": "function", "name": t["name"], "description": t["description"], "parameters": _simple(t["schema"])}
      for t in [ZOOM, *shared_tools("from 0 to 1000 across and down the screenshot")]),
]


class GeminiError(Exception):
    """An error answer from Google."""

    def __init__(self, status: int, message: str, bad_key: bool = False) -> None:
        self.status, self.message = status, message
        self.bad_key = status == 401 or bad_key or "API key not valid" in message
        super().__init__(f"{status}: {message}")

    @classmethod
    def of(cls, response: httpx.Response) -> GeminiError:
        try:
            body = response.json()
            body = body[0] if isinstance(body, list) else body
            message = str(body["error"].get("message") or "")
        except (ValueError, LookupError, TypeError, AttributeError):
            message = response.reason_phrase
        error = cls(response.status_code, message, "API_KEY_INVALID" in response.text)
        error.response = response  # it may say when to try again
        return error

    @classmethod
    def midway(cls, error: dict) -> GeminiError:
        """One that comes in the middle of an answer, with a word instead of a number."""
        code = str(error.get("code") or "").lower()
        if any(word in code for word in ("exhausted", "limit", "quota", "429")):
            status = 429
        elif any(word in code for word in ("invalid", "bad_request", "failed_precondition", "400")):
            status = 400
        else:
            status = 500
        return cls(status, str(error.get("message") or code))

    def explain(self, model: str) -> str:
        name, message = GEMINI_MODELS[model][0].split(" (")[0], self.message[:300]
        if self.bad_key:
            return "Google rejected your Gemini API key. Check it in Settings."
        if self.status == 402:
            return f"Your Google project needs billing or more credit to use {name}. {message}"
        if self.status == 403:
            return f"This key isn't allowed to use {name}. {message}"
        if self.status == 404:
            return f"This key can't use {name}. Pick another model in Settings."
        if self.status == 429 and "limit: 0 " in self.message:
            return f"{name} isn't free to use. Pick another model in Settings, or turn on billing for your key at Google."
        if self.status == 429 and "per day" in self.message:
            return (f"Your Gemini key has no requests left for {name} today. Every step I take uses one. "
                    "Pick another AI in Settings, or turn on billing for your key at Google.")
        if self.status == 429:
            return f"You've reached your Gemini key's limit. Wait a little, then try again. {message}"
        if self.status >= 500:
            return "Gemini is having trouble right now. Try again in a minute."
        return f"Gemini returned an error ({self.status}): {message}"


def _headers(key: str) -> dict[str, str]:
    return {"x-goog-api-key": key, "Api-Revision": "2026-05-20"}


def check_key(key: str, model: str, url: str = URL) -> str:
    """Empty when the key works. Looking up a model is free. Slow: call from a worker thread."""
    try:
        response = httpx.get(f"{url}/models/{model}", headers=_headers(key), timeout=15.0)
    except (UnicodeEncodeError, httpx.InvalidURL, httpx.LocalProtocolError):
        return "That doesn't look like a key. Check that you copied only the key."
    except httpx.HTTPError:
        return "Can't reach Google. Check your internet connection."
    return "" if response.is_success else GeminiError.of(response).explain(model)


class GeminiBrain(Brain):
    max_images, task_images = 16, 6  # all of them are uploaded with every step, so more would only make him slow
    quick_warm_up = True
    name = "Gemini"
    light_model = "gemini-3.5-flash-lite"

    def __init__(self, settings, desktop, ui, url: str = URL, key: str = "") -> None:
        self._url, self._fixed_key = url, key
        self._http = httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0), limits=httpx.Limits(keepalive_expiry=60))
        super().__init__(settings, desktop, ui)

    def _new_conversation(self) -> None:
        super()._new_conversation()
        self._model = self._chosen_model()
        self.steps: list[dict] = []

    def _chosen_model(self) -> str:
        return self.settings.gemini_model

    def _after_stop(self) -> None:
        # Gemini expects an answer to every request. The text transcript carries over instead.
        self._new_conversation()

    def close(self) -> None:
        self._http.close()

    def _warm_up(self) -> None:
        """The connection takes a few tenths of a second to open. Looking up a model is free."""
        if key := self._fixed_key or get_api_key("gemini"):
            self._http.get(f"{self._url}/models/{self._model}", headers=_headers(key), timeout=1.5)

    def _image_count(self) -> int:
        return sum(
            part.get("type") == "image"
            for step in self.steps if step["type"] in ("user_input", "function_result")
            for part in step.get("content") or step.get("result") or []
        )

    def _say(self, text: str, look: bool = True) -> None:
        content = [{"type": "text", "text": text}]
        if look:
            content.append(_picture(self.desktop.first_look()))
        self.steps.append({"type": "user_input", "content": content})
        self._started = True

    # --- one task --------------------------------------------------------------------

    def _work(self, text: str) -> None:
        self._say(self._opening(text))
        while True:
            self._count_step()
            steps = self._ask()
            self.steps.extend(steps)  # sent back exactly as they came, thoughts included
            requests = [step for step in steps if step.get("type") == "function_call"]
            said = "\n".join(
                part["text"].strip()
                for step in steps if step.get("type") == "model_output"
                for part in step.get("content") or [] if part.get("type") == "text" and part.get("text", "").strip()
            )
            if not requests:
                if not said:
                    log.error("Empty answer from Gemini")
                    raise BrainError("Gemini gave no answer. Try asking a different way.")
                follow_up = self._take_queued()
                if not follow_up:
                    self._finished(said)
                    return
                self._transcript.append(f"Jarvis: {said}")
                self._say(follow_up)
                continue

            if said:
                self._actions.append(f"said: {said}")
            self._approved: set[str] = set()  # calls Google asked about and the person allowed
            self._refusal = ""
            outcomes, stopped = self._execute([self._call(step) for step in requests])
            if stopped:
                raise Stopped
            if self._refusal:  # Google requires the task to end here
                self._new_conversation()
                self.ui.reply_start()
                self.ui.reply_text(self._refusal)
                self._finished(self._refusal)
                return
            self.steps.extend(self._results(requests, outcomes))
            follow_up = self._take_queued()
            if follow_up:
                self._say(follow_up, look=False)
            if self._image_count() > self.max_images:
                self._new_conversation()
                self._say(self._progress())

    def _results(self, requests: list[dict], outcomes: list[Outcome]) -> list[dict]:
        """Google refuses the whole conversation if one result has no picture. Those without one get the latest screen."""
        if not all(any(isinstance(part, Image) for part in outcome.parts) for outcome in outcomes):
            last = [part for part in outcomes[-1].parts if isinstance(part, Image)]
            if last and (len(last) > 1 or requests[-1].get("name") != "zoom"):  # a zoom shows only a part
                screen = last[-1]
            else:
                try:
                    screen = Image(self.desktop.first_look())
                except ActionError:  # the result already says what is wrong
                    screen = Image(BLACK)
            for outcome in outcomes:
                if not any(isinstance(part, Image) for part in outcome.parts):
                    outcome.parts.append(screen)
        return [self._result(step, outcome) for step, outcome in zip(requests, outcomes)]

    def _result(self, step: dict, outcome: Outcome) -> dict:
        words = "\n".join(part for part in outcome.parts if isinstance(part, str)) or "OK"
        report: dict = {"error" if outcome.error else "output": words}
        if step["id"] in self._approved:
            report["safety_acknowledgement"] = True
        pictures = [_png(part.data) for part in outcome.parts if isinstance(part, Image)]
        return {"type": "function_result", "name": step["name"], "call_id": step["id"],
                "result": [{"type": "text", "text": json.dumps(report)}, *pictures]}

    # --- from Gemini's actions to Jarvis's ------------------------------------------------

    def _call(self, step: dict) -> Call:
        name, args = str(step.get("name")), step.get("arguments")
        args = dict(args) if isinstance(args, dict) else {}
        note = str(args.pop("intent", "") or "")
        decision = args.pop("safety_decision", None) or step.get("safety_decision")
        try:
            name, args = self._translate(name, args)
        except (KeyError, TypeError, ValueError, AttributeError) as err:
            problem = ActionError(f"{name} has a missing or wrong argument: {err}")

            def explain() -> None:
                raise problem

            return Call(name, {}, note, explain)
        check = (lambda: self._ask_for_google(step["id"], decision)) if decision else None
        return Call(name, args, note, check)

    def _translate(self, name: str, args: dict) -> tuple[str, dict]:
        width, height = self.desktop.shot_size()

        def point(x: str = "x", y: str = "y") -> list[int]:
            across, down = float(args[x]) / 1000, float(args[y]) / 1000
            return [min(width - 1, round(across * width)), min(height - 1, round(down * height))]

        if name in CLICKS:
            return CLICKS[name], {"coordinate": point()}
        if name == "type":
            return "type", {"text": str(args["text"]) + ("\n" if args.get("press_enter") else "")}
        if name == "press_key":
            return "key", {"text": _key(args["key"])}
        if name == "hotkey":
            keys = args["keys"]
            return "key", {"text": "+".join(_key(k) for k in (keys.split("+") if isinstance(keys, str) else keys))}
        if name == "drag_and_drop":
            return "left_click_drag", {"start_coordinate": point("start_x", "start_y"), "coordinate": point("end_x", "end_y")}
        if name == "scroll":
            direction = str(args["direction"]).lower()
            length = height if direction in ("up", "down") else width
            pixels = float(args.get("magnitude_in_pixels") or 300) / 1000 * length
            return "scroll", {"coordinate": point(), "scroll_direction": direction,
                              "scroll_amount": min(50, max(1, round(pixels / 100)))}
        if name == "wait":
            return "wait", {"duration": min(30.0, float(args.get("seconds") or 1))}
        if name == "take_screenshot":
            return "screenshot", {}
        if name == "zoom":
            x0, y0, x1, y1 = (min(1.0, max(0.0, float(v) / 1000)) for v in args["region"])
            return "zoom", {"region": [x0 * width, y0 * height, x1 * width, y1 * height]}
        if name == "watch_screen" and args.get("area"):
            x0, y0, x1, y1 = (float(v) / 1000 for v in args["area"])
            return name, {**args, "area": [x0 * width, y0 * height, x1 * width, y1 * height]}
        if name == "show_on_screen":
            scale = {"x": width / 1000, "x2": width / 1000, "radius": width / 1000, "y": height / 1000, "y2": height / 1000}
            return name, {"marks": [{k: float(v) * scale[k] if k in scale and v is not None else v for k, v in mark.items()}
                                    for mark in args["marks"]]}
        return name, args

    def _ask_for_google(self, call_id: str, decision: dict) -> None:
        """Gemini's own safety check wants the person to decide, or has blocked the step."""
        decision = decision if isinstance(decision, dict) else {}
        reason = str(decision.get("explanation") or "Gemini marked this step as sensitive.")
        if decision.get("decision") == "blocked":
            self._refusal = f"Gemini's safety check blocked this step, so I stopped. {reason}"
            raise ActionError("blocked")
        if not self._confirm("Allow this step?", reason, may_auto_continue=False).approved:
            self._refusal = "Understood. I stopped there and left that step undone."
            raise ActionError("declined")
        self.desktop._return_focus()
        self._approved.add(call_id)

    # --- talking to Gemini -------------------------------------------------------------------

    def _request(self) -> dict:
        return {
            "model": self._model,
            "system_instruction": self._system,
            "input": self.steps,
            "tools": TOOLS,
            "generation_config": {"thinking_level": self._effort},
            "store": False,
            "stream": True,
        }

    def _ask(self) -> list[dict]:
        """One turn. The words appear while they arrive. Returns everything Gemini produced."""
        key = self._fixed_key or get_api_key("gemini")
        if not key:
            raise ActionError("Add your Gemini API key in Settings to get started.")
        self._asked()
        body = json.dumps(self._request()).encode()
        return self._persist(lambda: self._listen(key, body), (httpx.NetworkError, httpx.RemoteProtocolError))

    def _is_answer(self, item) -> bool:
        return item is None or str(item.get("event_type")).startswith(("step.", "interaction.completed", "error"))

    def _listen(self, key: str, body: bytes) -> list[dict]:
        steps: dict[int, dict] = {}  # put together from pieces: the last event doesn't repeat them
        arguments: dict[int, str] = {}
        talking, answer = None, None
        for event in self._events(key, body):
            kind, index = event.get("event_type"), event.get("index", 0)
            if kind == "step.start":
                steps[index] = dict(event["step"])
            elif kind == "step.delta":
                step, delta = steps[index], event["delta"]
                if delta.get("type") == "text":
                    _add_text(step.setdefault("content", []), delta["text"])
                    if talking is None:
                        self.ui.reply_start()
                    elif talking != index:
                        self.ui.reply_text("\n\n")
                    talking = index
                    self.ui.reply_text(delta["text"])
                    self._heard(seen=True)
                elif delta.get("type") == "arguments_delta":
                    piece = delta["arguments"]
                    arguments[index] = arguments.get(index, "") + (piece if isinstance(piece, str) else json.dumps(piece))
                elif delta.get("type") == "thought_signature":
                    step["signature"] = delta["signature"]
                elif delta.get("type") == "thought_summary":
                    step.setdefault("summary", []).append(delta["content"])
            elif kind == "interaction.completed":
                answer = event["interaction"]
                break
            elif kind == "error":
                raise GeminiError.midway(event.get("error") or {})
        if answer is None:
            raise httpx.RemoteProtocolError("the answer broke off")
        self._add_cost(answer.get("usage") or {})
        if answer.get("status") == "failed":
            raise BrainError(f"Gemini couldn't finish this. {answer.get('error') or ''}".strip())
        for index, text in arguments.items():
            try:
                steps[index]["arguments"] = json.loads(text)
            except ValueError:  # Gemini is told what is missing, and tries again
                steps[index]["arguments"] = {}
        return [steps[index] for index in sorted(steps)]

    def _events(self, key: str, body: bytes) -> Iterator[dict]:
        """Read in another thread, so Stop takes effect at once. An abandoned answer is hung up on."""
        inbox: queue.Queue = queue.Queue()
        left = threading.Event()

        def read() -> None:
            ended = False
            try:
                for event in self._read(key, body):
                    if left.is_set() and not ended:  # read to its end, the connection can be used again
                        return
                    inbox.put(event)
                    ended = event.get("event_type") == "interaction.completed"
                inbox.put(None)
            except Exception as err:  # raised again in the task's own thread
                inbox.put(err)

        threading.Thread(target=read, daemon=True).start()
        try:
            while (item := self._next(inbox)) is not None:
                yield item
        finally:
            left.set()

    def _read(self, key: str, body: bytes) -> Iterator[dict]:
        headers = {**_headers(key), "Content-Type": "application/json", "Accept": "text/event-stream"}
        with self._http.stream("POST", f"{self._url}/interactions", content=body, headers=headers) as response:
            if not response.is_success:
                response.read()
                raise GeminiError.of(response)
            for line in response.iter_lines():
                if line.startswith("data:") and line[5:].strip() != "[DONE]":
                    yield json.loads(line[5:])

    def _glimpse(self, model: str, system: str, words: str, pictures: list[str]) -> str:
        key = self._fixed_key or get_api_key("gemini")
        if not key:
            raise ActionError("There is no Gemini API key in Settings.")
        body = {"model": model, "system_instruction": system, "generation_config": {"thinking_level": "low"}, "store": False, "stream": True,
                "input": [{"type": "user_input", "content": [{"type": "text", "text": words}, *map(_picture, pictures)]}]}
        said, answer = "", None
        for event in self._read(key, json.dumps(body).encode()):
            if event.get("event_type") == "error":
                failure = GeminiError.midway(event.get("error") or {})
                failure.status = 500 if failure.status == 400 else failure.status  # the next question may well work
                raise failure
            if event.get("event_type") == "step.delta" and event["delta"].get("type") == "text":
                said += event["delta"]["text"]
            answer = event["interaction"] if event.get("event_type") == "interaction.completed" else answer
        if answer is None:
            raise httpx.RemoteProtocolError("the answer broke off")
        self._add_cost(answer.get("usage") or {}, model)
        return said

    def _add_cost(self, usage: dict, model: str = "") -> None:
        def count(name: str) -> int:
            return usage.get(f"total_{name}_tokens") or 0

        _, price_in, price_out, price_cached = GEMINI_MODELS[model or self._model]
        cached = count("cached")
        self._spent((
            max(0, count("input") - cached) * price_in + cached * price_cached
            + (count("output") + count("thought")) * price_out
        ) / 1_000_000, "Estimated Gemini API cost since Jarvis started. Google doesn't charge for free tier use.")

    def _explain(self, err: Exception) -> str | None:
        if isinstance(err, GeminiError):
            log.error("Gemini error %s", err)
            return err.explain(self._model)
        if isinstance(err, httpx.TimeoutException):
            return "Gemini took too long to answer. Try again."
        if isinstance(err, httpx.HTTPError):
            return "Can't reach Google. Check your internet connection."
        return None


def _picture(data: str) -> dict:
    return {"type": "image", "data": data, "mime_type": "image/jpeg"}


def _png(data: str) -> dict:
    """The same picture as a PNG. With 256 colors it is no bigger than the JPEG was; in full color it would be four times that."""
    with Picture.open(io.BytesIO(base64.b64decode(data))) as image:
        small = image.convert("RGB").quantize(256, method=Picture.Quantize.FASTOCTREE, dither=Picture.Dither.NONE)
    buffer = io.BytesIO()
    small.save(buffer, "PNG")
    return {"type": "image", "data": base64.b64encode(buffer.getvalue()).decode("ascii"), "mime_type": "image/png"}


def _black() -> str:
    buffer = io.BytesIO()
    Picture.new("RGB", (640, 416)).save(buffer, "JPEG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


BLACK = _black()


def _add_text(content: list[dict], text: str) -> None:
    if content and content[-1].get("type") == "text":
        content[-1]["text"] += text
    else:
        content.append({"type": "text", "text": text})


def _key(name) -> str:
    return "space" if str(name) == " " else str(name).strip()
