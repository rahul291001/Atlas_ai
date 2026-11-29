"""One-page website generator for a venture (static, self-contained HTML)."""

from __future__ import annotations

from html import escape as e

from atlas.models import Venture


def build(v: Venture, owner: str, about: str, contact_email: str) -> str:
    packages = "".join(
        f"""<div class="card"><div class="tier">{e(p['name'])}</div><div class="price">${p['price']:,}</div>
        <p>{e(p['includes'])}</p><a class="btn ghost" href="mailto:{e(contact_email)}?subject={e(v.name)}%20-%20{e(p['name'])}">Enquire</a></div>"""
        for p in v.offer) or "<p>Packages coming soon.</p>"
    canvas = v.canvas or {}
    problem = canvas.get("problem") or v.description
    value = canvas.get("unique_value") or v.tagline
    steps = ["Free 15-minute call to understand your situation", "Fixed-price proposal - no surprises",
             "The work, done carefully and documented", "A clear report and next steps you can act on"]
    step_html = "".join(f'<div class="step"><span>{i + 1}</span><p>{e(s)}</p></div>' for i, s in enumerate(steps))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(v.name)}</title><meta name="description" content="{e((v.tagline or problem)[:155])}">
<style>
:root{{--bg:#05070f;--panel:#0c1226;--line:rgba(148,163,255,.16);--ink:#e8edff;--mute:#97a1c9;--a:#22d3ee;--b:#8b5cf6}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:Inter,Segoe UI,system-ui,sans-serif;line-height:1.6}}
.glow{{position:fixed;inset:-30% -10% auto;height:80vh;background:radial-gradient(closest-side,rgba(139,92,246,.25),transparent),radial-gradient(closest-side at 70% 40%,rgba(34,211,238,.18),transparent);filter:blur(40px);z-index:-1}}
.wrap{{max-width:1080px;margin:0 auto;padding:0 24px}}nav{{display:flex;justify-content:space-between;align-items:center;padding:24px 0}}
.logo{{font-weight:800;letter-spacing:.08em;background:linear-gradient(90deg,var(--a),var(--b));-webkit-background-clip:text;color:transparent;font-size:20px}}
.hero{{padding:90px 0 70px}}h1{{font-size:clamp(36px,6vw,64px);line-height:1.05;margin:0 0 18px;letter-spacing:-.02em}}
.grad{{background:linear-gradient(100deg,#e0f7ff,var(--a) 40%,var(--b));-webkit-background-clip:text;color:transparent}}
.lead{{font-size:20px;color:var(--mute);max-width:680px}}.btn{{display:inline-block;padding:14px 22px;border-radius:12px;font-weight:600;text-decoration:none;color:#05070f;background:linear-gradient(90deg,var(--a),var(--b));box-shadow:0 10px 40px -10px rgba(34,211,238,.6)}}
.btn.ghost{{background:transparent;color:var(--ink);border:1px solid var(--line);box-shadow:none}}section{{padding:56px 0;border-top:1px solid var(--line)}}
h2{{font-size:30px;margin:0 0 20px}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:18px}}
.card{{background:linear-gradient(180deg,rgba(255,255,255,.04),transparent),var(--panel);border:1px solid var(--line);border-radius:18px;padding:24px}}
.tier{{color:var(--a);font-size:13px;letter-spacing:.2em;text-transform:uppercase}}.price{{font-size:38px;font-weight:700;margin:6px 0}}
.card p{{color:var(--mute)}}.steps{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}}
.step{{display:flex;gap:14px;align-items:flex-start}}.step span{{flex:none;width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(135deg,var(--a),var(--b));color:#05070f;font-weight:700}}
footer{{padding:40px 0;color:var(--mute);font-size:14px;border-top:1px solid var(--line)}}
</style></head><body><div class="glow"></div><div class="wrap">
<nav><div class="logo">{e(v.name.upper())}</div><a class="btn ghost" href="mailto:{e(contact_email)}">Get in touch</a></nav>
<div class="hero"><h1><span class="grad">{e(v.tagline or v.name)}</span></h1><p class="lead">{e(value or '')}</p>
<p><a class="btn" href="mailto:{e(contact_email)}?subject=Free%2015-minute%20call">Book a free 15-minute call</a></p></div>
<section><h2>The problem</h2><p class="lead">{e(problem or '')}</p></section>
<section><h2>Packages</h2><div class="cards">{packages}</div></section>
<section><h2>How it works</h2><div class="steps">{step_html}</div></section>
<section><h2>About</h2><p class="lead">{e(about)}</p><p><strong>{e(owner)}</strong> &middot; {e(v.target_customers or '')}</p></section>
<footer>&copy; {e(v.name)} &middot; <a href="mailto:{e(contact_email)}" style="color:var(--a)">{e(contact_email)}</a></footer>
</div></body></html>"""
