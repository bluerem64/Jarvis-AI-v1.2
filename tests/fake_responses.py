"""A local stand-in for the Responses API of OpenAI and DeepSeek: scripted answers, and a check of each request."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "test-key"
PLAN_REFUSES = {"background", "conversation", "max_output_tokens", "max_tool_calls", "metadata", "moderation", "multi_agent",
                "prompt", "prompt_cache_retention", "safety_identifier", "temperature", "top_logprobs", "top_p", "truncation",
                "user", "previous_response_id"}


def say(value: str) -> dict:
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": value}]}


def do(name: str, /, **args) -> dict:
    return {"type": "function_call", "name": name, "arguments": json.dumps(args)}


def use(*actions, note="Working") -> dict:
    return do("computer", note=note, actions=[{"action": name, **args} for name, args in actions])


def check_request(body: dict) -> None:
    """The rules from both companies' documentation for conversations that are not stored."""
    assert body["store"] is False and body["stream"] is True and not PLAN_REFUSES & body.keys()
    assert body["instructions"] and body["reasoning"]["effort"] in ("low", "medium", "high")
    if "tools" in body:  # else it is a single question about the screen
        tools = body["tools"][0]["tools"] if body["tools"][0]["type"] == "namespace" else body["tools"]
        assert all(t["type"] == "function" and t["parameters"]["type"] == "object" and t["strict"] is False for t in tools)
        assert "computer" in {t["name"] for t in tools}
    waiting = []
    assert body["input"][0]["role"] == "user"
    for item in body["input"]:
        if item["type"] == "function_call":
            waiting.append(item["call_id"])
        elif item["type"] == "function_call_output":
            assert item["call_id"] in waiting, "an answer to nothing"
            waiting.remove(item["call_id"])
            assert item["output"] and item["output"][0]["type"] == "input_text"
        else:
            assert not waiting, "calls without answers"
            if item["type"] == "reasoning":
                assert item["encrypted_content"], "thoughts must come back unchanged"
            else:
                assert item["type"] == "message" and item["role"] in ("user", "assistant")
    assert not waiting, "calls without answers"


class FakeResponses:
    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []
        self.problems: list[str] = []
        self.visits: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args):
                pass

            def do_GET(self):  # listing the models, as "Test key" does
                fake.visits.append(self.path)
                if self._key_ok():
                    self._send(200, {"data": [{"id": "gpt-6.2-sol"}, {"id": "deepseek-flash"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if not self._key_ok():
                    return
                fake.requests.append(body)
                try:
                    check_request(body)
                except (AssertionError, KeyError, ValueError) as err:
                    fake.problems.append(repr(err))
                reply = fake.replies.pop(0) if fake.replies else [say("(no more replies)")]
                if isinstance(reply, tuple):  # (status, code)
                    return self._send(reply[0], {"error": {"message": "scripted error", "code": reply[1]}})
                self._stream(reply)

            def _key_ok(self) -> bool:
                if self.headers["Authorization"] == f"Bearer {KEY}":
                    return True
                self._send(401, {"error": {"message": "Incorrect API key provided", "code": "invalid_api_key"}})
                return False

            def _send(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _event(self, kind, **rest):
                self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **rest})}\n\n".encode())
                self.wfile.flush()

            def _stream(self, reply):
                """`reply` is a list of items; a float is a delay, and a string ends the answer in that way."""
                number = len(fake.requests)
                items = [{"type": "reasoning", "id": f"rs_{number}", "summary": [], "encrypted_content": f"secret{number}"}]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                try:
                    self._event("response.created", response={"id": f"resp_{number}"})
                    for index, item in enumerate(reply):
                        if isinstance(item, float):
                            time.sleep(item)
                            continue
                        if isinstance(item, str):
                            if item != "cut":
                                self._event(f"response.{item.split(':')[0]}", response={
                                    "error": {"code": item.partition(":")[2], "message": "scripted"},
                                    "incomplete_details": {"reason": item.partition(":")[2]}})
                            return
                        item = {**item, "id": f"it_{number}_{index}"}
                        if item["type"] == "function_call":
                            item["call_id"] = f"call_{number}_{index}"
                        else:
                            text = item["content"][0]["text"]
                            for at in range(0, len(text), 9):
                                self._event("response.output_text.delta", item_id=item["id"], delta=text[at:at + 9])
                        items.append(item)
                        self._event("response.output_item.done", item=item)
                    self._event("response.completed", response={"id": f"resp_{number}", "output": items, "usage": {
                        "input_tokens": 1000, "input_tokens_details": {"cached_tokens": 400, "cache_write_tokens": 200},
                        "output_tokens": 100}})
                except OSError:
                    pass  # the client hung up, as it does on Stop

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.handle_error = lambda *_: None  # connections dropped on Stop
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
