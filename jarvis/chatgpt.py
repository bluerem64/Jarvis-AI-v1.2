"""Signing in with ChatGPT, so that GPT runs on the user's own ChatGPT plan instead of an API key.

This is OpenAI's own way in for programs that run on the user's computer:
https://developers.openai.com/siwc/token-sharing-open-source

The user signs in and approves it on OpenAI's page in their own browser. Jarvis never sees the password. What OpenAI
hands back is kept in the Mac's Keychain (or Windows Credential Manager), never in a file, a log or a web address.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlencode, urlparse

import httpx2 as httpx
import keyring

from .local_server import LocalServer

log = logging.getLogger("jarvis")

ISSUER = "https://auth.openai.com"
AUTHORIZE = f"{ISSUER}/api/accounts/authorize"
TOKEN = f"{ISSUER}/api/accounts/oauth/token"
REVOKE = f"{ISSUER}/api/accounts/oauth/revoke"
KEYS = f"{ISSUER}/.well-known/jwks.json"
API = "https://api.openai.com/v1"
CALLBACK = "/auth/callback"
NEW = "dynamic_agent_client"  # stands in for an id until OpenAI has issued one for this Mac
PLAN = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN}"
WAIT = 300  # seconds for the person to approve it
EARLY = 120  # renew this long before the hour is over
GONE = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired", "refresh_token_invalidated",
        "refresh_token_reused"}  # signing in again is the only way

SIGN_IN = "You're not signed in to ChatGPT. Open Settings and click Continue with ChatGPT."
PIECE = 1000  # Windows keeps at most 1280 characters under one name
DONE_PAGE = ("<!doctype html><meta charset=utf-8><title>Jarvis</title><body style='background:#0b1116;color:#eaf2f5;"
             "font:20px -apple-system,Segoe UI,sans-serif;display:grid;place-items:center;height:100vh;margin:0'>"
             "<p>{}</p>")

_lock = threading.RLock()  # a renewal replaces the token it used, so never two at once


class SignInError(Exception):
    """What went wrong, in words for the person."""


# --- keeping it safe ------------------------------------------------------------------------

def _load() -> dict:
    pieces = []
    while piece := keyring.get_password("Jarvis", f"chatgpt_{len(pieces)}"):
        pieces.append(piece)
    try:
        return json.loads("".join(pieces)) if pieces else {}
    except ValueError:
        return {}


def _save(record: dict) -> None:
    text = json.dumps(record)
    pieces = [text[at:at + PIECE] for at in range(0, len(text), PIECE)]
    for number, piece in enumerate(pieces):
        keyring.set_password("Jarvis", f"chatgpt_{number}", piece)
    number = len(pieces)
    while keyring.get_password("Jarvis", f"chatgpt_{number}"):  # left over from a longer one
        keyring.delete_password("Jarvis", f"chatgpt_{number}")
        number += 1


# --- the app's side ---------------------------------------------------------------------------

def account() -> tuple[bool, str]:
    """(ready, what to tell the person). Slow the first time: call from a worker thread."""
    record = _load()
    if not record.get("refresh_token"):
        return False, "Not signed in yet. Click Continue with ChatGPT and approve it in your browser."
    if PLAN not in record.get("scopes", []):
        return False, "You're signed in, but ChatGPT plan use wasn't allowed. Continue with ChatGPT and allow it."
    try:
        access_token()
    except SignInError as err:
        return False, str(err)
    except httpx.HTTPError:
        return True, f"Signed in to ChatGPT as {record.get('email') or 'you'}. Can't reach OpenAI right now."
    return True, f"Signed in to ChatGPT as {record.get('email') or 'you'}."


def access_token(rejected: str = "") -> str:
    """For a request, renewed when its hour is nearly over. Empty when nobody is signed in. `rejected`: not this one again."""
    with _lock:
        record = _load()
        if not record.get("refresh_token") or PLAN not in record.get("scopes", []):
            return ""
        left = record["expires_at"] - time.time() if record["access_token"] != rejected else 0
        if left > EARLY:
            return record["access_token"]
        try:
            answer = httpx.post(TOKEN, timeout=8.0, data={
                "grant_type": "refresh_token", "client_id": record["client_id"], "refresh_token": record["refresh_token"],
                "resource": API})
        except httpx.HTTPError:
            if left > 30:
                return record["access_token"]  # it still works for a while
            raise
        if answer.is_success:
            _save({**record, **_kept(answer.json(), record)})
            return _load()["access_token"]
        code = _error_code(answer)
        log.warning("Could not renew the ChatGPT sign-in: %s %s", answer.status_code, code)
        if code in GONE:
            _save({k: v for k, v in record.items() if k not in ("access_token", "refresh_token")})
            raise SignInError("Your ChatGPT sign-in has ended. Open Settings and click Continue with ChatGPT.")
        if left > 30:
            return record["access_token"]
        raise SignInError("OpenAI couldn't renew your ChatGPT sign-in just now. Try again in a minute.")


def models() -> dict[str, str]:
    """What this account may use, best first: id -> name."""
    token = access_token()
    if not token:
        return {}
    answer = httpx.get(f"{API}/models", headers={"Authorization": f"Bearer {token}"}, timeout=15.0)
    if not answer.is_success:
        log.warning("Could not list the ChatGPT models: %s", answer.status_code)
        return {}
    return {entry["slug"]: entry.get("display_name") or entry["slug"]
            for entry in answer.json().get("models") or [] if entry.get("visibility") == "list"}


def sign_in(open_page=webbrowser.open) -> tuple[bool, str]:
    """Open OpenAI's page in the browser and wait. Slow: call from a worker thread."""
    try:
        with _lock:
            old = _load()
        old.setdefault("host", f"urn:uuid:{uuid.uuid4()}")  # the same for this computer from now on
        record = _authorize(old, open_page)
        with _lock:
            _save(record)
    except SignInError as err:
        return False, str(err)
    except httpx.HTTPError:
        return False, "Can't reach OpenAI. Check your internet connection."
    except OSError as err:
        return False, f"Couldn't start the sign-in: {err}"
    return account()


def sign_out() -> tuple[bool, str]:
    """End it at OpenAI too, then forget everything but which computer this is."""
    with _lock:
        record = _load()
        ended = _revoke(record.get("refresh_token"), record.get("client_id"))
        _save({k: record[k] for k in ("host", "client_id", "email", "subject") if k in record})
    return False, "Signed out." if ended else (
        "Signed out on this computer. OpenAI didn't confirm it, so also disconnect Jarvis in your ChatGPT settings.")


def _revoke(refresh_token: str | None, client: str | None) -> bool:
    if not refresh_token:
        return True
    try:
        return httpx.post(REVOKE, timeout=15.0, data={
            "token": refresh_token, "token_type_hint": "refresh_token", "client_id": client}).is_success
    except httpx.HTTPError:
        return False


# --- the sign-in itself --------------------------------------------------------------------------

def _authorize(old: dict, open_page) -> dict:
    state, nonce, verifier = (secrets.token_urlsafe(48) for _ in range(3))
    server = _Callback(state)
    known = old.get("client_id")
    ask = {
        "client_id": known or NEW, "ext_agent_host_id": old["host"], "response_type": "code", "scope": SCOPES,
        "redirect_uri": server.address, "resource": API, "state": state, "nonce": nonce, "code_challenge_method": "S256",
        "code_challenge": _short(hashlib.sha256(verifier.encode()).digest()),
    }
    if known:
        ask |= {k: v for k, v in (("id_token_hint", old.get("id_token")), ("login_hint", old.get("email"))) if v}
    else:
        ask["agent_name_hint"] = "Jarvis"
    if known and old.get("refresh_token") and PLAN not in old.get("scopes", []):
        ask["prompt"] = "consent"  # they said no before, and now want it after all
    try:
        open_page(f"{AUTHORIZE}?{urlencode(ask)}")  # not logged: it can hold the hint
        back = server.wait(WAIT)
    finally:
        server.server_close()

    if back.get("error") == "access_denied":
        raise SignInError("You didn't allow it, so nothing has changed.")
    if back.get("error") or not back.get("code"):
        raise SignInError(f"OpenAI didn't finish the sign-in ({back.get('error') or 'no answer'}). Try again.")
    client = back.get("client_id") or known
    if not client or client == NEW or known and client != known:
        raise SignInError("OpenAI's answer didn't fit this sign-in. Try again.")
    answer = httpx.post(TOKEN, timeout=8.0, data={
        "grant_type": "authorization_code", "client_id": client, "code": back["code"], "code_verifier": verifier,
        "redirect_uri": server.address, "resource": API})
    if not answer.is_success:
        log.warning("The ChatGPT sign-in failed: %s %s", answer.status_code, _error_code(answer))
        raise SignInError("OpenAI didn't accept the sign-in. Try again.")
    tokens = answer.json()
    person = _verified(tokens.get("id_token") or "", client, nonce)
    if known and old.get("subject") and person["sub"] != old["subject"]:
        _revoke(tokens.get("refresh_token"), client)
        if old.get("refresh_token"):
            raise SignInError("That was another ChatGPT account. Sign out first, then continue with the new one.")
        with _lock:
            _save({"host": old["host"]})  # the next sign-in is a new one, for whoever it is
        raise SignInError("That is another ChatGPT account than last time. Click Continue with ChatGPT once more to use it.")
    return {"host": old["host"], "client_id": client, "subject": person["sub"], "email": person.get("email") or "",
            **_kept(tokens, old)}


def _kept(tokens: dict, before: dict) -> dict:
    """What to remember of a token answer. A renewal may leave out what hasn't changed."""
    scopes = tokens.get("scope")
    return {
        "access_token": tokens["access_token"], "refresh_token": tokens.get("refresh_token") or before.get("refresh_token", ""),
        "id_token": tokens.get("id_token") or before.get("id_token", ""),
        "scopes": scopes.split() if scopes else before.get("scopes", []),
        "expires_at": time.time() + float(tokens.get("expires_in") or 3600),
    }


class _Callback(LocalServer):
    """Waits on this computer only for the browser to come back from OpenAI."""

    def __init__(self, state: str) -> None:
        self.state, self.answer = state, None
        super().__init__(("127.0.0.1", 0), _Visit)
        self.address = f"http://127.0.0.1:{self.server_port}{CALLBACK}"

    def wait(self, seconds: float) -> dict:
        until = time.monotonic() + seconds
        while self.answer is None:
            self.timeout = until - time.monotonic()
            if self.timeout <= 0:
                raise SignInError("Nobody approved it in time. Click the button to try again.")
            self.handle_request()
        return self.answer


class _Visit(BaseHTTPRequestHandler):
    timeout = 2  # browsers also open connections that they never use, and only one is served at a time

    def log_message(self, *_args) -> None:
        pass  # the address holds the code

    def do_GET(self) -> None:
        where = urlparse(self.path)
        back = {name: values[0] for name, values in parse_qs(where.query).items()}
        mine = where.path == CALLBACK and secrets.compare_digest(back.get("state", "").encode(), self.server.state.encode())
        mine = mine and back.get("iss", ISSUER) == ISSUER
        words = "You can close this tab and go back to Jarvis." if mine else "This isn't the sign-in Jarvis is waiting for."
        page = DONE_PAGE.format(words).encode()
        self.send_response(200 if mine else 400)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)
        if mine:
            self.server.answer = back


# --- checking who it was ---------------------------------------------------------------------------

def _verified(token: str, client: str, nonce: str) -> dict:
    """The claims of an ID token, if OpenAI signed it for this sign-in."""
    try:
        head, claims, signature = token.split(".")
        header, person = json.loads(_long(head)), json.loads(_long(claims))
        keys = httpx.get(KEYS, timeout=15.0).raise_for_status().json()["keys"]
        key = next(k for k in keys if k.get("kid") == header.get("kid") and k.get("kty") == "RSA")
        signed = header.get("alg") == "RS256" and _signed(f"{head}.{claims}".encode(), _long(signature), key)
        audience = person["aud"] if isinstance(person["aud"], list) else [person["aud"]]
        if (signed and person["iss"] == ISSUER and client in audience and person["exp"] > time.time() - 60
                and secrets.compare_digest(str(person.get("nonce")), nonce) and person["sub"]):
            return person
    except (ValueError, LookupError, TypeError, StopIteration):
        pass
    raise SignInError("OpenAI's answer couldn't be checked, so I didn't use it. Try again.")


def _signed(message: bytes, signature: bytes, key: dict) -> bool:
    """RSA with SHA-256, as in RFC 8017, section 8.2.2."""
    n, e = (int.from_bytes(_long(key[part])) for part in ("n", "e"))
    size = (n.bit_length() + 7) // 8
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(message).digest()
    wanted = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    found = pow(int.from_bytes(signature), e, n).to_bytes(size)
    return len(signature) == size and size >= 256 and secrets.compare_digest(found, wanted)


def _error_code(answer: httpx.Response) -> str:
    try:
        error = answer.json().get("error")
    except (ValueError, AttributeError):
        return ""
    return str(error.get("code") or "") if isinstance(error, dict) else str(error or "")


def _short(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _long(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
