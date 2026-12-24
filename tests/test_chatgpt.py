"""Signing in with ChatGPT, against a stand-in for OpenAI. No browser, no account and no Keychain are used."""

import base64
import hashlib
import json
import random
import socket
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import chatgpt


def _prime(bits: int) -> int:
    while True:
        n = random.getrandbits(bits) | 1 << bits - 1 | 1 << bits - 2 | 1
        if all(n % p for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)) and all(pow(a, n - 1, n) == 1 for a in (2, 3, 5, 7)):
            return n


P, Q = _prime(1024), _prime(1024)
N, E = P * Q, 65537
D = pow(E, -1, (P - 1) * (Q - 1))


def b64(data) -> str:
    data = json.dumps(data).encode() if isinstance(data, dict) else data
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def signed(claims: dict, alg="RS256", break_it=False) -> str:
    message = f"{b64({'alg': alg, 'kid': 'k1'})}.{b64(claims)}"
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(message.encode()).digest()
    block = b"\x00\x01" + b"\xff" * (256 - len(digest) - 3) + b"\x00" + digest
    signature = pow(int.from_bytes(block), D, N).to_bytes(256)
    return f"{message}.{b64(signature[:-1] + b'!' if break_it else signature)}"


class FakeOpenAI:
    """Plays the person's browser as well: `visit` approves whatever page Jarvis opens."""

    def __init__(self):
        self.asked, self.posts, self.uses = [], [], 0
        self.claims, self.scope, self.refuse, self.back = {}, chatgpt.SCOPES, "", {}
        self.break_it, self.alg = False, "RS256"
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def reply(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/v1/models":
                    return self.reply(200, {"models": [{"slug": "gpt-6.2-sol", "display_name": "GPT-6.2 Sol", "visibility": "list"},
                                                       {"slug": "hidden", "display_name": "x", "visibility": "hide"}]})
                self.reply(200, {"keys": [{"kid": "k1", "kty": "RSA", "n": b64(N.to_bytes(256)), "e": b64(E.to_bytes(3))}]})

            def do_POST(self):
                body = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
                fake.posts.append((self.path, body))
                if self.path == "/revoke":
                    return self.reply(200, {})
                if fake.refuse:
                    return self.reply(400, {"error": fake.refuse})
                if body["grant_type"] == "authorization_code":
                    ask = fake.asked[-1]
                    proof = base64.urlsafe_b64encode(hashlib.sha256(body["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                    assert proof == ask["code_challenge"] and body["redirect_uri"] == ask["redirect_uri"]
                fake.uses += 1
                claims = {"iss": chatgpt.ISSUER, "aud": body["client_id"], "sub": "user-1", "email": "sam@example.com",
                          "exp": time.time() + 600, "nonce": fake.asked[-1]["nonce"], **fake.claims}
                self.reply(200, {"access_token": f"access{fake.uses}", "refresh_token": f"refresh{fake.uses}", "expires_in": 3600,
                                 "scope": fake.scope, "id_token": signed(claims, fake.alg, fake.break_it)})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def visit(self, page: str) -> None:
        ask = {k: v[0] for k, v in parse_qs(urlparse(page).query).items()}
        self.asked.append(ask)
        back = {"code": "c0de", "state": ask["state"], "client_id": "oaiapp_7", **self.back}
        threading.Thread(target=self._come_back, args=(ask["redirect_uri"], back), daemon=True).start()

    def _come_back(self, address, back):
        try:
            urlopen(f"{address}?{urlencode({**back, 'state': 'forged'})}")  # someone else's page must not get through
        except OSError:
            pass
        try:
            urlopen(f"{address}?{urlencode({k: v for k, v in back.items() if v})}")
        except OSError:
            pass


class ChatGPTTest(unittest.TestCase):
    def setUp(self):
        self.openai, self.safe = FakeOpenAI(), {}
        self.addCleanup(self.openai.server.server_close)
        self.addCleanup(self.openai.server.shutdown)
        safe = self.safe
        keyring = mock.Mock(get_password=lambda _, name: safe.get(name),
                            set_password=lambda _, name, value: safe.__setitem__(name, value),
                            delete_password=lambda _, name: safe.pop(name))
        for name, value in (("keyring", keyring), ("TOKEN", f"{self.openai.url}/token"), ("REVOKE", f"{self.openai.url}/revoke"),
                            ("KEYS", f"{self.openai.url}/keys"), ("API", f"{self.openai.url}/v1"), ("WAIT", 5)):
            patch = mock.patch.object(chatgpt, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def sign_in(self):
        with mock.patch("socket.getfqdn", side_effect=AssertionError("for this a Mac asks about devices on local networks")):
            return chatgpt.sign_in(self.openai.visit)

    def test_first_and_second_time(self):
        self.assertFalse(chatgpt.account()[0])
        self.assertEqual(self.sign_in(), (True, "Signed in to ChatGPT as sam@example.com."))
        first = self.openai.asked[0]
        self.assertEqual((first["client_id"], first["agent_name_hint"]), ("dynamic_agent_client", "Jarvis"))
        self.assertTrue(first["redirect_uri"].startswith("http://127.0.0.1:"))
        self.assertIn("chatgpt.tokens.use.direct", first["scope"])
        self.assertEqual(chatgpt.access_token(), "access1")
        self.assertEqual(chatgpt.models(), {"gpt-6.2-sol": "GPT-6.2 Sol"})
        self.assertTrue(all(len(piece) <= chatgpt.PIECE for piece in self.safe.values()))
        self.assertTrue(self.sign_in()[0])
        second = self.openai.asked[1]
        self.assertEqual((second["client_id"], second["ext_agent_host_id"]), ("oaiapp_7", first["ext_agent_host_id"]))
        self.assertNotIn("agent_name_hint", second)
        self.assertNotEqual(second["state"], first["state"])

    def test_renewing(self):
        self.sign_in()
        soon = time.time() + 3590
        with mock.patch.object(chatgpt.time, "time", lambda: soon):
            tokens = []
            threads = [threading.Thread(target=lambda: tokens.append(chatgpt.access_token())) for _ in range(4)]
            [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(tokens, ["access2"] * 4)  # renewed once, not four times
        self.assertEqual(self.openai.posts[-1][1]["refresh_token"], "refresh1")
        self.openai.refuse = "invalid_grant"
        with mock.patch.object(chatgpt.time, "time", lambda: soon + 4000), self.assertRaises(chatgpt.SignInError):
            chatgpt.access_token()
        self.assertEqual(chatgpt.access_token(), "")
        self.openai.refuse = ""
        self.assertTrue(self.sign_in()[0])

    def test_trouble_keeps_the_sign_in(self):
        self.sign_in()
        self.openai.refuse = "server_error"
        later = time.time() + 4000
        with mock.patch.object(chatgpt.time, "time", lambda: later), self.assertRaises(chatgpt.SignInError):
            chatgpt.access_token()
        self.assertIn("refresh1", "".join(self.safe.values()))

    def test_what_is_not_accepted(self):
        for change in ({"claims": {"nonce": "old"}}, {"claims": {"aud": "someone"}}, {"claims": {"iss": "https://evil.test"}},
                       {"claims": {"exp": 1}}, {"break_it": True}, {"alg": "none"}, {"back": {"client_id": ""}},
                       {"back": {"code": "", "error": "access_denied"}}):
            with self.subTest(change):
                self.safe.clear()
                before = {k: getattr(self.openai, k) for k in change}
                for name, value in change.items():
                    setattr(self.openai, name, value)
                ready, words = self.sign_in()
                self.assertFalse(ready, words)
                self.assertNotIn("access", "".join(self.safe.values()))
                for name, value in before.items():
                    setattr(self.openai, name, value)

    def test_plan_use_not_allowed(self):
        self.openai.scope = "openid profile email offline_access"
        ready, words = self.sign_in()
        self.assertFalse(ready)
        self.assertIn("plan use wasn't allowed", words)
        self.assertEqual(chatgpt.access_token(), "")
        self.openai.scope = chatgpt.SCOPES
        self.assertTrue(self.sign_in()[0])
        self.assertEqual(self.openai.asked[-1]["prompt"], "consent")

    def test_another_account(self):
        self.sign_in()
        self.openai.claims = {"sub": "user-2"}
        self.assertIn("another ChatGPT account", self.sign_in()[1])
        self.assertEqual(chatgpt.access_token(), "access1")

    def test_another_account_after_signing_out(self):
        self.sign_in()
        chatgpt.sign_out()
        self.openai.claims = {"sub": "user-2", "email": "kim@example.com"}
        self.assertIn("once more", self.sign_in()[1])
        self.assertEqual(self.openai.posts[-1][0], "/revoke")  # what came for the wrong one isn't left lying around
        self.assertEqual(self.sign_in(), (True, "Signed in to ChatGPT as kim@example.com."))
        self.assertEqual(self.openai.asked[-1]["client_id"], "dynamic_agent_client")
        self.assertEqual(self.openai.asked[-1]["ext_agent_host_id"], self.openai.asked[0]["ext_agent_host_id"])

    def test_a_connection_that_says_nothing(self):
        """Browsers open some ahead of time. The sign-in behind it must still get through."""
        def visit(page):
            port = urlparse(parse_qs(urlparse(page).query)["redirect_uri"][0]).port
            silent.append(socket.create_connection(("127.0.0.1", port)))
            self.openai.visit(page)

        silent = []
        with mock.patch.object(chatgpt._Visit, "timeout", 0.3):
            self.assertTrue(chatgpt.sign_in(visit)[0])
        silent[0].close()

    def test_signing_out(self):
        self.sign_in()
        self.assertEqual(chatgpt.sign_out(), (False, "Signed out."))
        self.assertEqual(self.openai.posts[-1][1]["token"], "refresh1")
        kept = "".join(self.safe.values())
        self.assertNotIn("access1", kept)
        self.assertNotIn("refresh1", kept)
        self.assertIn("urn:uuid:", kept)
        self.assertEqual(chatgpt.access_token(), "")

    def test_nobody_comes(self):
        with mock.patch.object(chatgpt, "WAIT", 0.2):
            self.assertIn("in time", chatgpt.sign_in(lambda page: None)[1])


if __name__ == "__main__":
    unittest.main()
