"""GPT and DeepSeek, which both speak OpenAI's Responses API. With the user's own key, or for GPT on their ChatGPT plan.

The whole conversation is sent each time and the company is asked not to store it. Both get the same tools as Claude
on the plan: one for mouse and keyboard, with coordinates in screenshot pixels, and the ones every brain offers.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx2 as httpx

from . import chatgpt
from .brain import Brain, BrainError, Call, Image, Outcome
from .claude_plan import TOOLS, ClaudePlanBrain
from .config import DEEPSEEK_MODELS, GPT_MODELS, get_api_key
from .desktop import ActionError, Stopped

log = logging.getLogger("jarvis")

ANSWER = ("response.output", "response.content", "response.reasoning", "response.function", "response.refusal", "response.custom",
          "response.completed", "response.incomplete", "response.failed", "error")  # not "keepalive" or "response.in_progress"
FUNCTIONS = [{"type": "function", "name": t["name"], "description": t["description"], "parameters": t["schema"],
              "strict": False} for t in TOOLS]
USAGE_PAGE = "chatgpt.com/settings/usage"


@dataclass(frozen=True)
class Provider:
    name: str  # what the person calls it
    company: str
    url: str
    key: str  # whose key it needs; empty on a plan
    models: dict
    setting: str  # where the person's choice of model is kept
    sharp: bool = False  # it can be asked to look at pictures in full detail
    grouped: bool = False  # it only takes tools in a named group
    light: str = ""  # the small model for a first look at what has changed on the screen


PROVIDERS = {
    "gpt": Provider("GPT", "OpenAI", "https://api.openai.com/v1", "openai", GPT_MODELS, "gpt_model", sharp=True, light="gpt-6-luna"),
    "chatgpt_plan": Provider("GPT", "OpenAI", "https://api.openai.com/v1", "", GPT_MODELS, "chatgpt_model", sharp=True,
                             grouped=True, light="gpt-6-luna"),
    "deepseek": Provider("DeepSeek", "DeepSeek", "https://api.deepseek.com", "deepseek", DEEPSEEK_MODELS, "deepseek_model"),
}


class ApiError(Exception):
    """An error answer from the company."""

    def __init__(self, status: int, body: object, reason: str = "") -> None:
        error = body.get("error") if isinstance(body, dict) else None
        error = error if isinstance(error, dict) else body if isinstance(body, dict) else {}
        self.status, self.code = status, str(error.get("code") or "")
        self.message = str(error.get("message") or error.get("detail") or reason)
        super().__init__(f"{status} {self.code}: {self.message}")

    @classmethod
    def of(cls, response: httpx.Response) -> ApiError:
        try:
            body = response.json()
        except ValueError:
            body = {}
        error = cls(response.status_code, body, response.reason_phrase)
        error.response = response  # it may say when to try again
        return error

    def explain(self, provider: Provider, model: str) -> str:
        name, message = model_name(provider, model), self.message[:300]
        if not provider.key:
            if self.code == "subscription_sharing_usage_limit_exceeded":
                return f"You've reached a limit of your ChatGPT plan. See {USAGE_PAGE}, or switch to another connection in Settings."
            if self.code == "subscription_sharing_user_not_eligible" or self.status == 403:
                return f"OpenAI doesn't let this ChatGPT account use its plan here. An API key still works. {message}"
            if self.status == 401:
                return chatgpt.SIGN_IN
        if self.status == 401:
            return f"{provider.company} rejected your API key. Check it in Settings."
        if self.status == 402 or self.code == "insufficient_quota":
            return f"Your {provider.company} account needs credit. Add some on their site, then try again."
        if self.status == 403:
            return f"This key isn't allowed to use {name}. {message}"
        if self.status == 404:
            return f"{name} isn't available to you. Pick another model in Settings."
        if self.status == 429:
            return f"{provider.company} says that was too much at once. Wait a little, then try again. {message}"
        if self.status >= 500:
            return f"{provider.name} is having trouble right now. Try again in a minute."
        return f"{provider.name} returned an error ({self.status}): {message}"


def model_name(provider: Provider, model: str) -> str:
    return provider.models[model][0].split(" (")[0] if model in provider.models else model


def check_key(key: str, model: str, connection: str, url: str = "") -> str:
    """Empty when the key works. Listing the models is free. Slow: call from a worker thread."""
    provider = PROVIDERS[connection]
    try:
        response = httpx.get(f"{url or provider.url}/models", headers={"Authorization": f"Bearer {key}"}, timeout=15.0)
    except (UnicodeEncodeError, httpx.InvalidURL, httpx.LocalProtocolError):
        return "That doesn't look like a key. Check that you copied only the key."
    except httpx.HTTPError:
        return f"Can't reach {provider.company}. Check your internet connection."
    if not response.is_success:
        return ApiError.of(response).explain(provider, model)
    try:
        offered = {entry["id"] for entry in response.json()["data"]}
    except (ValueError, LookupError, TypeError):
        return ""
    return "" if model in offered else f"This key works, but not for {model_name(provider, model)}. Pick another model."


def price(provider: Provider, model: str, when: datetime | None = None) -> tuple[float, float, float]:
    """US dollars per million tokens: in, out, and in from the cache."""
    _, *prices = provider.models[model]
    when = when or datetime.now(timezone.utc)
    busy = provider.name == "DeepSeek" and when.weekday() < 5 and (1 <= when.hour < 4 or 6 <= when.hour < 10)
    return tuple(p * (2 if busy else 1) for p in prices)


class ResponsesBrain(Brain):
    max_images, task_images = 16, 6  # all of them are uploaded with every step, so more would only make him slow
    quick_warm_up = True

    def __init__(self, settings, desktop, ui, url: str = "", key: str = "") -> None:
        self.provider = PROVIDERS[settings.connection]
        self.name, self.light_model = self.provider.name, self.provider.light
        self._url, self._fixed_key = url or self.provider.url, key
        self._http = httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0), limits=httpx.Limits(keepalive_expiry=60))
        self._used_key = self._rejected_key = ""
        super().__init__(settings, desktop, ui)

    def _new_conversation(self) -> None:
        super()._new_conversation()
        self._model = self._chosen_model()
        self.items: list[dict] = []

    def _chosen_model(self) -> str:
        return getattr(self.settings, self.provider.setting)

    def close(self) -> None:
        self._http.close()

    def _image_count(self) -> int:
        return sum(part.get("type") == "input_image" for item in self.items
                   for part in item.get("content") or item.get("output") or [] if isinstance(part, dict))

    def _warm_up(self) -> None:
        """The connection takes a few tenths of a second to open. Listing the models is free."""
        if key := self._key():
            self._http.get(f"{self._url}/models", headers={"Authorization": f"Bearer {key}"}, timeout=1.5)

    def _key(self) -> str:
        """Slow at times: a sign-in is renewed every hour."""
        if self._fixed_key or self.provider.key:
            return self._fixed_key or get_api_key(self.provider.key)
        return chatgpt.access_token(self._rejected_key) if self._rejected_key else chatgpt.access_token()

    def _is_answer(self, item) -> bool:
        return item is None or str(item.get("type")).startswith(ANSWER)

    # --- one task --------------------------------------------------------------------

    def _say(self, text: str, look: bool = True) -> None:
        content = [{"type": "input_text", "text": text}]
        if look:
            content.append(self._picture(self.desktop.first_look()))
        self.items.append({"type": "message", "role": "user", "content": content})
        self._started = True

    def _work(self, text: str) -> None:
        self._say(self._opening(text))
        while True:
            self._count_step()
            output = self._ask()
            self.items.extend(output)  # sent back exactly as they came, thoughts included
            requests = [item for item in output if item.get("type") == "function_call"]
            said = "\n".join(
                (part.get("text") or part.get("refusal") or "").strip()
                for item in output if item.get("type") == "message" for part in item.get("content") or []
            ).strip()

            if not requests:
                if not said:
                    raise BrainError(f"{self.provider.name} gave no answer. Try asking a different way.")
                follow_up = self._take_queued()
                if not follow_up:
                    self._finished(said)
                    return
                self._transcript.append(f"Jarvis: {said}")
                self._say(follow_up)
                continue

            if said:
                self._actions.append(f"said: {said}")
            groups = [self._calls(request) for request in requests]
            outcomes, stopped = self._execute([call for calls, _ in groups for call in calls])
            left = iter(outcomes)
            for request, (calls, args) in zip(requests, groups):  # every call must get an answer, or the next request fails
                mine = [next(left) for _ in calls]
                self.items.append(self._answer(request, ClaudePlanBrain._combine(request["name"], args, mine)))
            if stopped:
                raise Stopped
            follow_up = self._take_queued()
            if follow_up:
                self._say(follow_up, look=False)
            if self._image_count() > self.max_images:
                self._new_conversation()
                self._say(self._progress())

    @staticmethod
    def _calls(request: dict) -> tuple[list[Call], dict]:
        """What to do for one request. One that makes no sense becomes a call that explains the problem."""
        name = str(request.get("name"))
        try:
            args = json.loads(request.get("arguments") or "{}")
            if not isinstance(args, dict):
                raise ActionError("the arguments must be an object")
            return ClaudePlanBrain._calls(name, args), args
        except (ValueError, ActionError) as err:
            problem = ActionError(f"{name} was not understood: {err}")

            def explain() -> None:
                raise problem

            return [Call(name, {}, check=explain)], {}

    def _answer(self, request: dict, outcome: Outcome) -> dict:
        words = "\n".join(part for part in outcome.parts if isinstance(part, str)) or "OK"
        output = [{"type": "input_text", "text": f"Failed: {words}" if outcome.error else words}]
        output += [self._picture(part.data) for part in outcome.parts if isinstance(part, Image)]
        return {"type": "function_call_output", "call_id": request["call_id"], "output": output}

    def _picture(self, data: str) -> dict:
        picture = {"type": "input_image", "image_url": f"data:image/jpeg;base64,{data}"}
        return {**picture, "detail": "original"} if self.provider.sharp else picture

    # --- talking to them -------------------------------------------------------------------

    def _request(self) -> dict:
        tools = FUNCTIONS
        if self.provider.grouped:
            tools = [{"type": "namespace", "name": "jarvis", "description": "See and operate the user's computer, and Jarvis itself.",
                      "tools": FUNCTIONS}]
        return {"model": self._model, "instructions": self._system, "input": self.items, "tools": tools,
                "reasoning": {"effort": self._effort}, "store": False, "stream": True}

    def _ask(self) -> list[dict]:
        """One turn. The words appear while they arrive. Returns everything the model produced."""
        self._asked()
        body, lost = json.dumps(self._request()).encode(), (httpx.NetworkError, httpx.RemoteProtocolError)
        try:
            return self._persist(lambda: self._listen(body), lost)
        except ApiError as err:
            if err.status != 401 or self.provider.key or self._fixed_key or self._rejected_key:
                raise
        self._rejected_key = self._used_key  # OpenAI may end a sign-in's hour early. A new one is fetched then
        try:
            return self._persist(lambda: self._listen(body), lost)
        finally:
            self._rejected_key = ""

    def _listen(self, body: bytes) -> list[dict]:
        talking, done, answer = "", [], None
        for event in self._events(body):
            kind = event.get("type")
            if kind in ("response.output_text.delta", "response.refusal.delta"):
                if not talking:
                    self.ui.reply_start()
                elif talking != event.get("item_id"):
                    self.ui.reply_text("\n\n")
                talking = event.get("item_id") or "one"
                self.ui.reply_text(event.get("delta") or "")
                self._heard(seen=True)
            elif kind == "response.output_item.done":
                done.append(event["item"])
            elif kind == "response.completed":
                answer = event["response"]
                break
            elif kind == "response.incomplete":
                reason = (event["response"].get("incomplete_details") or {}).get("reason")
                raise BrainError(f"{self.provider.name} stopped before it was finished ({reason or 'no reason given'}). Try again.")
            elif kind in ("response.failed", "error"):
                raise self._failure(event)
        if answer is None:
            raise httpx.RemoteProtocolError("the answer broke off")
        self._count(answer.get("usage") or {})
        return answer.get("output") or done

    def _events(self, body: bytes) -> Iterator[dict]:
        """Read in another thread, so Stop takes effect at once. An abandoned answer is hung up on."""
        inbox: queue.Queue = queue.Queue()
        left = threading.Event()

        def read() -> None:
            ended = False
            try:
                key = self._used_key = self._key()  # here, so that Stop also works while a sign-in is renewed
                for event in self._read(key, body):
                    if left.is_set() and not ended:  # read to its end, the connection can be used again
                        return
                    inbox.put(event)
                    ended = event.get("type") == "response.completed"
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
        if not key:
            raise ActionError(f"Add your {self.provider.company} API key in Settings to get started." if self.provider.key else chatgpt.SIGN_IN)
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "text/event-stream"}
        with self._http.stream("POST", f"{self._url}/responses", content=body, headers=headers) as response:
            if not response.is_success:
                response.read()
                raise ApiError.of(response)
            for line in response.iter_lines():
                if line.startswith("data:") and line[5:].strip() != "[DONE]":
                    yield json.loads(line[5:])

    @staticmethod
    def _failure(event: dict) -> ApiError:
        """What went wrong in the middle of an answer."""
        error = (event.get("response") or {}).get("error") or event
        code = str(error.get("code") or error.get("type"))
        return ApiError(429 if "limit" in code else 500 if "server" in code or "overloaded" in code else 400, {"error": error})

    def _glimpse(self, model: str, system: str, words: str, pictures: list[str]) -> str:
        content = [{"type": "input_text", "text": words}, *map(self._picture, pictures)]
        body = json.dumps({"model": model, "instructions": system, "input": [{"type": "message", "role": "user", "content": content}],
                           "reasoning": {"effort": "low"}, "store": False, "stream": True}).encode()
        key = self._key()
        try:
            return self._answer_to(key, body, model)
        except ApiError as err:
            if err.status != 401 or self.provider.key or self._fixed_key:
                raise
        return self._answer_to(chatgpt.access_token(key), body, model)  # OpenAI may end a sign-in's hour early

    def _answer_to(self, key: str, body: bytes, model: str) -> str:
        said = ""
        for event in self._read(key, body):
            kind = event.get("type")
            if kind == "response.output_text.delta":
                said += event.get("delta") or ""
            elif kind == "response.completed":
                self._count(event["response"].get("usage") or {}, model)
                return said
            elif kind in ("response.failed", "response.incomplete", "error"):
                failure = self._failure(event)
                failure.status = 500 if failure.status == 400 else failure.status  # the next question may well work
                raise failure
        raise httpx.RemoteProtocolError("the answer broke off")

    def _count(self, usage: dict, model: str = "") -> None:
        if not self.provider.key:
            self.ui.usage("ChatGPT plan", f"Uses your ChatGPT plan. See how much at {USAGE_PAGE}.")
            return
        price_in, price_out, price_cached = price(self.provider, model or self._model)
        details = usage.get("input_tokens_details") or {}
        cached, written = details.get("cached_tokens") or 0, details.get("cache_write_tokens") or 0
        fresh = max(0, (usage.get("input_tokens") or 0) - cached - written)
        self._spent((fresh * price_in + written * price_in * 1.25 + cached * price_cached
                     + (usage.get("output_tokens") or 0) * price_out) / 1_000_000,
                    f"Estimated {self.provider.company} API cost since Jarvis started.")

    def _explain(self, err: Exception) -> str | None:
        if isinstance(err, ApiError):
            log.error("%s error %s", self.provider.company, err)
            return err.explain(self.provider, self._model)
        if isinstance(err, chatgpt.SignInError):
            return str(err)
        if isinstance(err, httpx.TimeoutException):
            return f"{self.provider.name} took too long to answer. Try again."
        if isinstance(err, httpx.HTTPError):
            return f"Can't reach {self.provider.company}. Check your internet connection."
        return None
