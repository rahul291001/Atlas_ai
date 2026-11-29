"""Resume extraction, structuring and rendering.

The structured form separates *facts* (name, contacts, employers, titles, dates,
education, certifications) from *presentation* (summary wording, bullet order,
skill order). Tailoring may only change presentation; facts are always
re-rendered from the master.
"""

from __future__ import annotations

import io
import logging
import re
from typing import Any

from atlas.modules.career import skills as skill_tax

HEADINGS = {
    "summary": r"(professional )?summary|profile|about me|career objective|objective",
    "skills": r"(technical |key |core )?skills|technical skills|core competencies|competencies",
    "experience": r"(professional |work |relevant )?experience|employment( history)?|work history",
    "projects": r"(key |selected |personal )?projects",
    "education": r"education|qualifications|academic",
    "certifications": r"certifications?|licen[cs]es( (and|&) certifications)?|certificates",
    "other": r"awards|achievements|volunteering|interests|languages|references|publications",
}
_HEAD_RX = {k: re.compile(rf"^(?:{v})\s*:?$", re.I) for k, v in HEADINGS.items()}
_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_DATE_RANGE = re.compile(rf"\s+((?:{_MON}\s+)?\d{{4}}\s*[–—-]\s*(?:(?:{_MON}\s+)?\d{{4}}|Present|Current|Now))\s*$", re.I)
_BULLET = re.compile(r"^[•●▪◦\-*–]\s*")


class ResumeError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        if not data.startswith(b"%PDF"):
            raise ResumeError("File is not a valid PDF.")
        from pypdf import PdfReader

        logging.getLogger("pypdf").setLevel(logging.ERROR)
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ResumeError("PDF is password-protected.")
        text = "\n".join((p.extract_text() or "") for p in reader.pages)
    elif name.endswith(".docx"):
        try:
            import docx  # python-docx
        except ImportError as exc:  # pragma: no cover
            raise ResumeError("DOCX support is not installed.") from exc
        d = docx.Document(io.BytesIO(data))
        text = "\n".join(p.text for p in d.paragraphs)
    elif name.endswith((".txt", ".md")):
        text = data.decode("utf-8", errors="replace")
    else:
        raise ResumeError("Upload a PDF, DOCX or TXT resume.")
    text = text.replace(" ", " ").replace("\t", " ")
    text = re.sub(r"[ ]{2,}", "  ", text)
    if len(text.strip()) < 200:
        raise ResumeError("Couldn't read enough text from that file (is it a scanned image?).")
    return text


def _join_wrapped(lines: list[str]) -> list[str]:
    """PDF extraction wraps long bullets; glue continuation lines back on."""
    out: list[str] = []
    for ln in lines:
        if out and not _BULLET.match(ln) and not _DATE_RANGE.search(ln) and (
            out[-1].endswith((",", " ")) or (ln[:1].islower()) or (_BULLET.match(out[-1]) and not ln.endswith(":") and "·" not in ln
                                                                   and not re.match(r"^[A-Z][\w&/ ().-]{0,60}:\s", ln))
        ):
            out[-1] = out[-1].rstrip() + " " + ln.strip()
        else:
            out.append(ln.strip())
    return out


def structure(text: str) -> dict[str, Any]:
    raw_lines = [ln.rstrip() for ln in text.splitlines()]
    lines = [ln.strip() for ln in raw_lines if ln.strip()]
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for ln in lines:
        key = next((k for k, rx in _HEAD_RX.items() if rx.match(ln) and (ln.isupper() or len(ln) < 30)), None)
        if key:
            current = key if key not in sections else f"{key}_2"
            sections[current] = []
        else:
            sections.setdefault(current, []).append(ln)

    header = sections.get("header", [])
    data: dict[str, Any] = {
        "name": header[0] if header else "",
        "headline": header[1] if len(header) > 1 and "@" not in header[1] else "",
        "contact": [h for h in header[1:] if ("@" in h or "|" in h or "linkedin" in h.lower()) and h != (header[1] if len(header) > 1 and "@" not in header[1] else None)],
        "extra_header": [h for h in header[2:] if "@" not in h and "linkedin" not in h.lower() and "|" not in h],
        "summary": " ".join(sections.get("summary", [])),
        "skills": _parse_skills(sections.get("skills", [])),
        "experience": _parse_entries(sections.get("experience", [])),
        "projects": _parse_projects(sections.get("projects", [])),
        "education": _parse_entries(sections.get("education", []), bullets=False),
        "certifications": [_BULLET.sub("", c) for c in _join_wrapped(sections.get("certifications", []))],
        "other": sections.get("other", []),
    }
    return data


def _parse_skills(lines: list[str]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    prev_line = ""
    for ln in lines:
        m = re.match(r"^([A-Z][\w&/ ().-]{1,60}):\s*(.+)$", ln)
        if m:
            groups.append({"group": m.group(1).strip(), "items": [s.strip() for s in m.group(2).split(",") if s.strip()]})
        else:
            items = [s.strip() for s in ln.split(",") if s.strip()]
            if not groups:
                groups.append({"group": "Skills", "items": []})
            # A line that didn't end in a comma was wrapped mid-item:
            # "Identity & Access" + "Management (IAM)" -> one item.
            if items and groups[-1]["items"] and not prev_line.rstrip().endswith(","):
                groups[-1]["items"][-1] += " " + items.pop(0)
            groups[-1]["items"] += items
        prev_line = ln
    return groups


def _parse_entries(lines: list[str], bullets: bool = True) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for ln in _join_wrapped(lines):
        m = _DATE_RANGE.search(ln)
        if m and not _BULLET.match(ln):
            entries.append({"title": ln[:m.start()].strip(), "dates": m.group(1).strip(), "org": "", "bullets": []})
        elif entries and not entries[-1]["org"] and not _BULLET.match(ln):
            entries[-1]["org"] = ln
        elif entries and bullets and _BULLET.match(ln):
            entries[-1]["bullets"].append(_BULLET.sub("", ln))
        elif entries:
            entries[-1].setdefault("extra", []).append(ln)
    return entries


def _parse_projects(lines: list[str]) -> list[dict[str, Any]]:
    projects: list[dict[str, Any]] = []
    for ln in _join_wrapped(lines):
        if _BULLET.match(ln):
            if projects:
                projects[-1]["bullets"].append(_BULLET.sub("", ln))
        else:
            projects.append({"title": ln, "bullets": []})
    return projects


def all_bullets(s: dict[str, Any]) -> list[str]:
    out = [b for e in s.get("experience", []) for b in e.get("bullets", [])]
    out += [b for p in s.get("projects", []) for b in p.get("bullets", [])]
    return out


def resume_skills(text: str, s: dict[str, Any]) -> list[str]:
    explicit = " ".join(i for g in s.get("skills", []) for i in g["items"])
    return skill_tax.extract(text + " " + explicit)


def render_markdown(s: dict[str, Any]) -> str:
    out = [f"# {s.get('name', '')}"]
    if s.get("headline"):
        out.append(f"**{s['headline']}**")
    for c in s.get("contact", []):
        out.append(c)
    for e in s.get("extra_header", []):
        out.append(f"_{e}_")
    if s.get("summary"):
        out += ["", "## Professional Summary", s["summary"]]
    if s.get("skills"):
        out += ["", "## Technical Skills"]
        out += [f"- **{g['group']}:** {', '.join(g['items'])}" for g in s["skills"]]
    if s.get("experience"):
        out += ["", "## Professional Experience"]
        for e in s["experience"]:
            out += ["", f"### {e['title']} — {e['dates']}", f"_{e['org']}_" if e.get("org") else ""]
            out += [f"- {b}" for b in e.get("bullets", [])]
    if s.get("projects"):
        out += ["", "## Projects"]
        for p in s["projects"]:
            out += ["", f"### {p['title']}"] + [f"- {b}" for b in p.get("bullets", [])]
    if s.get("education"):
        out += ["", "## Education"]
        for e in s["education"]:
            out += [f"- **{e['title']}** — {e['dates']}" + (f", {e['org']}" if e.get("org") else "")]
    if s.get("certifications"):
        out += ["", "## Certifications"] + [f"- {c}" for c in s["certifications"]]
    return "\n".join(x for x in out if x is not None).strip() + "\n"


def render_docx(markdown: str) -> bytes:
    """Minimal, clean DOCX from the markdown produced above (headings, bullets, bold/italic)."""
    import docx
    from docx.shared import Pt

    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if not line:
            continue
        if line.startswith("# "):
            d.add_heading(line[2:], level=0)
        elif line.startswith("## "):
            d.add_heading(line[3:], level=1)
        elif line.startswith("### "):
            d.add_heading(line[4:], level=2)
        elif line.startswith("- "):
            _runs(d.add_paragraph(style="List Bullet"), line[2:])
        else:
            _runs(d.add_paragraph(), line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _runs(p, text: str) -> None:
    for part in re.split(r"(\*\*[^*]+\*\*|_[^_]+_)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            p.add_run(part[2:-2]).bold = True
        elif part.startswith("_") and part.endswith("_") and len(part) > 2:
            p.add_run(part[1:-1]).italic = True
        else:
            p.add_run(part)
