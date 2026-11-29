"""Gmail fetch, MIME parsing and message building."""

from __future__ import annotations

import base64
import html
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage as MimeMessage
from email.utils import getaddresses, parseaddr
from typing import Any

from atlas.config import Settings
from atlas.modules.career.sources import strip_html
from atlas.modules.google import client
from atlas.modules.google.client import GMAIL


@dataclass
class ParsedMail:
    gmail_id: str
    thread_id: str
    from_name: str
    from_addr: str
    to: str
    cc: str
    subject: str
    date: datetime
    snippet: str
    body: str
    labels: list[str]
    message_id: str
    references: str
    attachments: list[dict[str, Any]] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)


def _b64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _walk(part: dict[str, Any], texts: list[str], htmls: list[str], atts: list[dict[str, Any]]) -> None:
    mime = part.get("mimeType", "")
    body = part.get("body", {}) or {}
    filename = part.get("filename") or ""
    if filename:
        atts.append({"filename": filename, "mime": mime, "size": body.get("size", 0),
                     "attachment_id": body.get("attachmentId", "")})
    elif mime == "text/plain" and body.get("data"):
        texts.append(_b64(body["data"]).decode("utf-8", errors="replace"))
    elif mime == "text/html" and body.get("data"):
        htmls.append(_b64(body["data"]).decode("utf-8", errors="replace"))
    elif mime == "text/calendar" and body.get("data"):
        atts.append({"filename": "invite.ics", "mime": mime, "size": body.get("size", 0), "attachment_id": "",
                     "ics": _b64(body["data"]).decode("utf-8", errors="replace")[:5000]})
    for p in part.get("parts", []) or []:
        _walk(p, texts, htmls, atts)


def _clean_body(text: str) -> str:
    # Drop quoted history so analysis focuses on the newest message.
    lines = []
    for ln in text.splitlines():
        if re.match(r"^\s*>", ln):
            continue
        if re.match(r"^\s*On .{5,120}wrote:\s*$", ln) or re.match(r"^-{2,}\s*Original Message\s*-{2,}", ln, re.I) \
                or re.match(r"^\s*From: .+", ln) and lines and not lines[-1].strip():
            break
        lines.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def parse_message(m: dict[str, Any]) -> ParsedMail:
    payload = m.get("payload", {}) or {}
    headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
    texts: list[str] = []
    htmls: list[str] = []
    atts: list[dict[str, Any]] = []
    _walk(payload, texts, htmls, atts)
    body = "\n".join(texts) if texts else strip_html("\n".join(htmls))
    name, addr = parseaddr(headers.get("from", ""))
    ts = int(m.get("internalDate", "0")) / 1000
    return ParsedMail(
        gmail_id=m["id"], thread_id=m.get("threadId", m["id"]), from_name=name or addr, from_addr=addr.lower(),
        to=", ".join(a for _n, a in getaddresses([headers.get("to", "")]) if a),
        cc=", ".join(a for _n, a in getaddresses([headers.get("cc", "")]) if a),
        subject=headers.get("subject", "(no subject)")[:500], date=datetime.fromtimestamp(ts, UTC).replace(tzinfo=None),
        snippet=html.unescape(m.get("snippet", "")), body=_clean_body(body)[:50000], labels=m.get("labelIds", []),
        message_id=headers.get("message-id", ""), references=headers.get("references", ""), attachments=atts,
        headers={k: headers[k] for k in ("list-unsubscribe", "precedence", "auto-submitted", "reply-to") if k in headers},
    )


def list_ids(settings: Settings, query: str, max_results: int = 200) -> list[str]:
    ids: list[str] = []
    page = None
    while len(ids) < max_results:
        params = {"q": query, "maxResults": min(100, max_results - len(ids))}
        if page:
            params["pageToken"] = page
        r = client.request(settings, "GET", f"{GMAIL}/messages", params=params)
        ids += [x["id"] for x in r.get("messages", [])]
        page = r.get("nextPageToken")
        if not page:
            break
    return ids


def get_message(settings: Settings, gmail_id: str) -> ParsedMail:
    return parse_message(client.request(settings, "GET", f"{GMAIL}/messages/{gmail_id}", params={"format": "full"}))


def get_thread(settings: Settings, thread_id: str) -> list[ParsedMail]:
    t = client.request(settings, "GET", f"{GMAIL}/threads/{thread_id}", params={"format": "full"})
    return [parse_message(m) for m in t.get("messages", [])]


def profile_email(settings: Settings) -> str:
    return client.request(settings, "GET", f"{GMAIL}/profile").get("emailAddress", "")


def build_raw(sender: str, to: str, subject: str, body: str, cc: str = "", in_reply_to: str = "",
              references: str = "") -> str:
    msg = MimeMessage()
    msg["From"] = sender
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = subject
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = (references + " " + in_reply_to).strip()
    msg.set_content(body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode()


def create_draft(settings: Settings, raw: str, thread_id: str = "") -> dict[str, Any]:
    message: dict[str, Any] = {"raw": raw}
    if thread_id:
        message["threadId"] = thread_id
    return client.request(settings, "POST", f"{GMAIL}/drafts", json={"message": message})


def send_draft(settings: Settings, draft_id: str) -> dict[str, Any]:
    return client.request(settings, "POST", f"{GMAIL}/drafts/send", json={"id": draft_id})


def send_raw(settings: Settings, raw: str, thread_id: str = "") -> dict[str, Any]:
    body: dict[str, Any] = {"raw": raw}
    if thread_id:
        body["threadId"] = thread_id
    return client.request(settings, "POST", f"{GMAIL}/messages/send", json=body)
