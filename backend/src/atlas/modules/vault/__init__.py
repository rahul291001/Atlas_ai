"""Knowledge Vault: your notes and documents, searchable and answerable by the local AI.

Embeddings come from a local Ollama embedding model (nomic-embed-text). Without
it, search falls back to keyword ranking. Answers cite the passages they used.
"""

from __future__ import annotations

import math
import re
from typing import Any

import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas import llm
from atlas.api.deps import SessionDep, user_audit
from atlas.config import get_settings
from atlas.core import untrusted
from atlas.core.permissions import Level
from atlas.models import VaultChunk, VaultDoc
from atlas.orchestrator.rules import PlannedCall, RuleEnv, rule
from atlas.tools.base import Tool, ToolContext, ToolResult, register

EMBED_MODEL = "nomic-embed-text"
CHUNK = 900
OVERLAP = 150


class VaultError(ValueError):
    pass


def chunks(text: str) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    if len(text) <= CHUNK:
        return [text] if text else []
    out, i = [], 0
    while i < len(text):
        end = min(len(text), i + CHUNK)
        cut = text.rfind("\n", i + CHUNK // 2, end)
        cut = cut if cut > i and end < len(text) else end
        out.append(text[i:cut].strip())
        i = max(cut - OVERLAP, i + 1) if cut < len(text) else len(text)
    return [c for c in out if c]


# Tests replace this with a deterministic function.
def embed(texts: list[str]) -> list[list[float]] | None:
    s = get_settings()
    try:
        r = httpx.post(f"{s.ollama_url}/api/embed", json={"model": EMBED_MODEL, "input": texts}, timeout=120)
        if r.status_code != 200:
            return None
        return r.json().get("embeddings")
    except httpx.HTTPError:
        return None


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def add_doc(session: Session, title: str, text: str, kind: str = "note", filename: str = "", tags: list[str] | None = None) -> VaultDoc:
    text = text.strip()
    if len(text) < 3:
        raise VaultError("Nothing to save.")
    if len(text) > 2_000_000:
        raise VaultError("Document is too large (2 MB of text max).")
    doc = VaultDoc(title=title[:300] or "Untitled", text=text, kind=kind, filename=filename, tags=tags or [])
    session.add(doc)
    session.flush()
    parts = chunks(text)
    vecs = embed([f"search_document: {p}" for p in parts]) if parts else None
    for i, p in enumerate(parts):
        session.add(VaultChunk(doc_id=doc.id, idx=i, text=p, embedding=vecs[i] if vecs and i < len(vecs) else None))
    doc.embedded = bool(vecs)
    session.commit()
    return doc


def reembed(session: Session) -> int:
    n = 0
    for doc in session.scalars(select(VaultDoc).where(VaultDoc.embedded.is_(False))):
        cs = list(session.scalars(select(VaultChunk).where(VaultChunk.doc_id == doc.id).order_by(VaultChunk.idx)))
        vecs = embed([f"search_document: {c.text}" for c in cs]) if cs else None
        if vecs:
            for c, v in zip(cs, vecs):
                c.embedding = v
            doc.embedded = True
            n += 1
    session.commit()
    return n


def _keyword_score(q: str, text: str) -> float:
    words = {w for w in re.findall(r"[a-z0-9]{3,}", q.lower())}
    if not words:
        return 0.0
    t = text.lower()
    return sum(t.count(w) for w in words) / (len(words) + 0.5 * math.log(len(t) + 10))


def search(session: Session, query: str, k: int = 6) -> list[dict[str, Any]]:
    cs = list(session.scalars(select(VaultChunk)))
    if not cs:
        return []
    qv = embed([f"search_query: {query}"])
    docs = {d.id: d for d in session.scalars(select(VaultDoc))}
    scored = []
    for c in cs:
        if qv and c.embedding:
            s = _cos(qv[0], c.embedding) + 0.05 * _keyword_score(query, c.text)
        else:
            s = _keyword_score(query, c.text)
        scored.append((s, c))
    scored.sort(key=lambda x: -x[0])
    return [{"doc_id": c.doc_id, "title": docs[c.doc_id].title if c.doc_id in docs else "", "chunk": c.idx,
             "text": c.text, "score": round(s, 4)} for s, c in scored[:k] if s > 0]


def ask(session: Session, question: str) -> dict[str, Any]:
    hits = search(session, question, k=6)
    if not hits:
        return {"answer": "I couldn't find anything relevant in your vault.", "sources": [], "method": "none"}
    if not llm.llm_ready():
        return {"answer": "The local AI is offline, so here are the most relevant passages.", "sources": hits, "method": "search"}
    context = "\n\n".join(f"[{i + 1}] ({h['title']})\n{h['text']}" for i, h in enumerate(hits))
    answer = llm.complete_text(
        "Answer the question using ONLY the numbered passages from the user's own documents. Cite passages like [1]. "
        "If the passages don't contain the answer, say so plainly. " + untrusted.UNTRUSTED_RULES,
        f"QUESTION: {question}\n\nPASSAGES:\n" + untrusted.wrap("vault passages", context, limit=12000), max_tokens=700)
    return {"answer": answer.strip(), "sources": hits, "method": "rag"}


def doc_dict(d: VaultDoc, full: bool = False) -> dict[str, Any]:
    out = {"id": d.id, "title": d.title, "kind": d.kind, "filename": d.filename, "tags": d.tags, "embedded": d.embedded,
           "chars": len(d.text), "preview": d.text[:240], "created_at": d.created_at.isoformat() + "Z",
           "updated_at": d.updated_at.isoformat() + "Z"}
    if full:
        out["text"] = d.text
    return out


# ------------------------------------------------------------------ tools & rules

class AskArgs(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


def _ask(ctx: ToolContext, a: AskArgs) -> ToolResult:
    r = ask(ctx.session, a.question)
    srcs = sorted({s["title"] for s in r["sources"]})
    return ToolResult(True, r["answer"] + (f"\n\nSources: {', '.join(srcs[:5])}" if srcs else ""), data=r, kind="vault_answer",
                      external=True, data_accessed=["knowledge vault"])


register(Tool("ask_vault", "vault", "Answer a question from the user's own notes and documents, with citations.",
              Level.GREEN, AskArgs, _ask))


class NoteArgs(BaseModel):
    text: str = Field(min_length=3, max_length=20000)
    title: str = Field(default="", max_length=300)


def _note(ctx: ToolContext, a: NoteArgs) -> ToolResult:
    title = a.title or a.text.split("\n")[0][:80]
    d = add_doc(ctx.session, title, a.text)
    return ToolResult(True, f"Saved note \"{d.title}\" to your vault.", data=doc_dict(d), data_accessed=["knowledge vault"])


register(Tool("save_note", "vault", "Save a note to the knowledge vault.", Level.AMBER, NoteArgs, _note))


@rule(13, "save_note")
def _r_note(text: str, env: RuleEnv):
    m = re.match(r"^(?:save|take|make|add)\s+(?:a\s+)?note[:\s]+(.{3,})$", text, re.I | re.S)
    return [PlannedCall("save_note", {"text": m.group(1).strip()}, "save note")] if m else None


@rule(37, "ask_vault")
def _r_ask(text: str, env: RuleEnv):
    m = re.match(r"^(?:search|check|look in|ask)\s+(?:my\s+)?(?:vault|notes|documents|docs)\s+(?:for|about)?\s*(.{3,})$", text, re.I) \
        or re.match(r"^(?:what|where|when|how|who)\b.+\b(?:in my|from my)\s+(?:notes|documents|docs|vault)\b.*$", text, re.I)
    if m:
        q = m.group(1) if m.groups() else text
        return [PlannedCall("ask_vault", {"question": q.strip()}, "search knowledge vault")]
    return None


# ------------------------------------------------------------------ api

router = APIRouter(prefix="/api/vault", tags=["vault"])


@router.get("/docs")
def docs(q: str | None = None, session: Session = SessionDep):
    stmt = select(VaultDoc).order_by(VaultDoc.updated_at.desc())
    if q:
        stmt = stmt.where(VaultDoc.title.ilike(f"%{q}%") | VaultDoc.text.ilike(f"%{q}%"))
    return [doc_dict(d) for d in session.scalars(stmt.limit(300))]


@router.get("/docs/{did}")
def doc(did: int, session: Session = SessionDep):
    d = session.get(VaultDoc, did)
    if not d:
        raise HTTPException(404, "document not found")
    return doc_dict(d, full=True)


class NoteBody(BaseModel):
    title: str = Field(default="", max_length=300)
    text: str = Field(min_length=3, max_length=200000)
    tags: list[str] = Field(default_factory=list, max_length=20)


@router.post("/notes", status_code=201)
def add_note(body: NoteBody, session: Session = SessionDep):
    try:
        d = add_doc(session, body.title or body.text.split("\n")[0][:80], body.text, tags=body.tags)
    except VaultError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "save_note", "amber", f"Saved note {d.title}", data_accessed=["knowledge vault"])
    return doc_dict(d)


@router.post("/upload", status_code=201)
async def upload(file: UploadFile = File(...), session: Session = SessionDep):
    from atlas.modules.career.resume import ResumeError, extract_text

    name = file.filename or "document"
    data = await file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "File is larger than 20 MB.")
    try:
        if name.lower().endswith((".pdf", ".docx", ".txt", ".md")):
            text = extract_text(name, data) if not name.lower().endswith((".txt", ".md")) else data.decode("utf-8", "replace")
        else:
            raise HTTPException(400, "Upload a PDF, DOCX, TXT or Markdown file.")
        d = add_doc(session, name.rsplit(".", 1)[0], text, kind="file", filename=name)
    except (ResumeError, VaultError) as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "vault_upload", "amber", f"Added {name} to vault", data_accessed=["knowledge vault"])
    return doc_dict(d)


@router.delete("/docs/{did}", status_code=204)
def delete(did: int, session: Session = SessionDep):
    d = session.get(VaultDoc, did)
    if not d:
        raise HTTPException(404, "document not found")
    session.delete(d)
    session.commit()


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


@router.post("/ask")
def ask_endpoint(body: AskBody, session: Session = SessionDep):
    return ask(session, body.question)


@router.post("/reindex")
def reindex(session: Session = SessionDep):
    return {"embedded": reembed(session)}
