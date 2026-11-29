"""Google OAuth 2.0 for an installed (desktop) app: loopback redirect + PKCE.

Flow: the UI asks for an auth URL -> the user signs in with Google in their own
browser -> Google redirects to a one-shot listener on http://localhost:<port>/
-> ATLAS exchanges the code and stores the refresh token encrypted (DPAPI).
ATLAS never sees the user's Google password.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from atlas.config import Settings
from atlas.core import secure_store

AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
REVOKE_URI = "https://oauth2.googleapis.com/revoke"
USERINFO_URI = "https://openidconnect.googleapis.com/v1/userinfo"

SCOPES = [
    "openid",
    "email",
    "https://www.googleapis.com/auth/gmail.readonly",  # read and analyse
    "https://www.googleapis.com/auth/gmail.compose",  # create drafts; send only after approval
    "https://www.googleapis.com/auth/calendar.events",  # read events; create only after approval
]


class GoogleAuthError(RuntimeError):
    pass


@dataclass
class ClientInfo:
    client_id: str
    client_secret: str


def client_info(settings: Settings) -> ClientInfo:
    path = settings.google_client_file()
    if path is None:
        raise GoogleAuthError("Google OAuth client file not found. Put client_secret*.json in data/secrets or creds/.")
    data = json.loads(Path(path).read_text())
    block = data.get("installed") or data.get("web")
    if not block or "client_id" not in block:
        raise GoogleAuthError("The Google client file is not a Desktop OAuth client.")
    return ClientInfo(block["client_id"], block.get("client_secret", ""))


def token_path(settings: Settings) -> Path:
    return settings.secrets_dir / "google_token.bin"


def load_token(settings: Settings) -> dict[str, Any] | None:
    try:
        return secure_store.load(token_path(settings))
    except Exception:
        return None


# ------------------------------------------------------------------ the login flow

_pending: dict[str, Any] = {}
_lock = threading.Lock()


def start_login(settings: Settings) -> str:
    """Start a one-shot loopback listener and return the Google sign-in URL."""
    info = client_info(settings)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    with _lock:
        _stop_listener()
        # Desktop OAuth clients accept any loopback port: use the first free one.
        server = None
        last_err: OSError | None = None
        for port in range(settings.google_redirect_port, settings.google_redirect_port + 20):
            redirect = f"http://localhost:{port}/"
            try:
                server = HTTPServer(("127.0.0.1", port), _make_handler(settings, info, redirect))
                break
            except OSError as exc:
                last_err = exc
        if server is None:
            raise OSError(f"no free local port for the sign-in callback ({last_err})")
        server.timeout = 1
        _pending.update({"state": state, "verifier": verifier, "server": server, "status": "waiting",
                         "error": None, "started": time.time()})
        t = threading.Thread(target=_serve, args=(server,), daemon=True)
        t.start()
    params = {
        "client_id": info.client_id, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true",
    }
    return f"{AUTH_URI}?{urlencode(params)}"


def login_status() -> dict[str, Any]:
    return {"status": _pending.get("status", "idle"), "error": _pending.get("error")}


def _serve(server: HTTPServer) -> None:
    deadline = time.time() + 600  # 10 minutes to finish signing in
    while time.time() < deadline and _pending.get("server") is server and _pending.get("status") == "waiting":
        server.handle_request()
    if _pending.get("status") == "waiting" and _pending.get("server") is server:
        _pending.update({"status": "expired", "error": "Sign-in timed out."})
    server.server_close()


def _stop_listener() -> None:
    srv = _pending.get("server")
    if srv is not None:
        _pending["server"] = None
        try:
            srv.server_close()
        except OSError:
            pass


_DONE_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>ATLAS</title><style>
body{{background:#03040b;color:#e6ebff;font-family:system-ui;display:grid;place-items:center;height:100vh;margin:0}}
.c{{text-align:center}}h1{{background:linear-gradient(90deg,#22d3ee,#8b5cf6);-webkit-background-clip:text;color:transparent}}
</style></head><body><div class="c"><h1>{title}</h1><p>{body}</p></div></body></html>"""


def _make_handler(settings: Settings, info: ClientInfo, redirect: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console quiet
            pass

        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            if "code" not in q and "error" not in q:
                self.send_response(404)
                self.end_headers()
                return
            title, body = "Connected", "Google is connected to ATLAS. You can close this tab."
            try:
                if q.get("state", [""])[0] != _pending.get("state"):
                    raise GoogleAuthError("State mismatch - please try connecting again.")
                if "error" in q:
                    raise GoogleAuthError(f"Google returned: {q['error'][0]}")
                exchange_code(settings, info, q["code"][0], redirect, _pending["verifier"])
                _pending.update({"status": "connected", "error": None})
            except Exception as exc:
                _pending.update({"status": "error", "error": str(exc)})
                title, body = "Not connected", str(exc)
            page = _DONE_PAGE.format(title=title, body=body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

    return Handler


def exchange_code(settings: Settings, info: ClientInfo, code: str, redirect: str, verifier: str) -> dict[str, Any]:
    r = httpx.post(TOKEN_URI, data={
        "code": code, "client_id": info.client_id, "client_secret": info.client_secret, "redirect_uri": redirect,
        "grant_type": "authorization_code", "code_verifier": verifier,
    }, timeout=20)
    if r.status_code >= 400:
        raise GoogleAuthError(f"Token exchange failed: {r.json().get('error_description', r.text[:200])}")
    tok = r.json()
    if "refresh_token" not in tok:
        raise GoogleAuthError("Google did not return a refresh token. Remove ATLAS from your Google account's "
                              "third-party access and connect again.")
    email = ""
    try:
        u = httpx.get(USERINFO_URI, headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=15)
        email = u.json().get("email", "")
    except httpx.HTTPError:
        pass
    data = {"refresh_token": tok["refresh_token"], "access_token": tok["access_token"],
            "expires_at": time.time() + int(tok.get("expires_in", 3600)) - 60, "scope": tok.get("scope", ""),
            "email": email, "connected_at": time.time()}
    secure_store.save(token_path(settings), data)
    return data


def access_token(settings: Settings) -> str:
    tok = load_token(settings)
    if not tok:
        raise GoogleAuthError("Google is not connected.")
    if tok.get("expires_at", 0) > time.time():
        return tok["access_token"]
    info = client_info(settings)
    r = httpx.post(TOKEN_URI, data={"client_id": info.client_id, "client_secret": info.client_secret,
                                    "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"}, timeout=20)
    if r.status_code >= 400:
        err = r.json().get("error", "")
        if err == "invalid_grant":
            raise GoogleAuthError("Google access was revoked or expired. Reconnect Google in Settings.")
        raise GoogleAuthError(f"Couldn't refresh Google access ({err or r.status_code}).")
    new = r.json()
    tok.update({"access_token": new["access_token"], "expires_at": time.time() + int(new.get("expires_in", 3600)) - 60})
    secure_store.save(token_path(settings), tok)
    return tok["access_token"]


def disconnect(settings: Settings) -> None:
    tok = load_token(settings)
    if tok:
        try:
            httpx.post(REVOKE_URI, params={"token": tok["refresh_token"]}, timeout=10)
        except httpx.HTTPError:
            pass
    secure_store.delete(token_path(settings))


def status(settings: Settings) -> dict[str, Any]:
    try:
        client_info(settings)
        has_client = True
    except GoogleAuthError as exc:
        return {"connected": False, "client_configured": False, "detail": str(exc)}
    tok = load_token(settings)
    if not tok:
        return {"connected": False, "client_configured": has_client, "detail": "Not connected. Click Connect Google."}
    scopes = tok.get("scope", "")
    return {"connected": True, "client_configured": True, "account": tok.get("email", ""),
            "gmail": "gmail.readonly" in scopes, "gmail_compose": "gmail.compose" in scopes,
            "calendar": "calendar.events" in scopes, "detail": f"Connected as {tok.get('email') or 'your account'}"}
