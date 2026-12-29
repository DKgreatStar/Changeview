"""A single web page showing exactly what the AI would be sent, and what it costs."""

from __future__ import annotations

import base64
from html import escape
from pathlib import Path

from .backup import clock
from .pipeline import Session, describe

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><style>
:root{{color-scheme:light dark;--line:#8884;--soft:#8882;--accent:#0b7285}}
@media(prefers-color-scheme:dark){{:root{{--accent:#4fc3d9}}}}
body{{font:16px/1.5 system-ui,sans-serif;max-width:980px;margin:0 auto;padding:24px 16px}}
h1{{font-size:24px;margin:0 0 4px}}h2{{font-size:18px;margin:32px 0 8px}}p{{margin:4px 0}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}}
td.n,th.n{{text-align:right;font-variant-numeric:tabular-nums}}
.bar{{height:8px;background:var(--accent);min-width:2px}}
.event{{display:grid;grid-template-columns:72px 1fr;gap:12px;padding:14px 0;border-top:1px solid var(--line)}}
.time{{font-variant-numeric:tabular-nums;opacity:.75}}.event img{{max-width:100%;display:block;margin-top:8px;border:1px solid var(--line)}}
.meta{{opacity:.75;font-size:14px}}.warn{{background:var(--soft);padding:8px 12px}}
</style></head><body><h1>{title}</h1><p>{intro}</p>{warnings}
<h2>Estimated input tokens</h2><table><tr><th>Method</th><th class="n">Tokens</th><th style="width:40%"></th></tr>{rows}</table>
<p class="meta">Uses Claude's published image rule. Each picture is counted once. Asking a question sends
context again, and the AI's own replies and zooms are extra.</p>
<h2>What gets sent, in order</h2>{events}</body></html>"""


def write_report(folder: str | Path) -> Path:
    session = Session.load(folder)
    costs = session.token_comparison()
    top = max(costs.values()) or 1
    rows = "".join(f'<tr><td>{escape(k)}</td><td class="n">{v:,}</td><td>'
                   f'<div class="bar" style="width:{100 * v / top:.1f}%"></div></td></tr>'
                   for k, v in costs.items())
    parts = []
    for event in session.events:
        picture = ""
        if event.image:
            data = base64.b64encode((session.folder / "images" / event.image).read_bytes()).decode()
            width = min(event.size[0], 860)
            picture = f'<img width="{width}" alt="Picture {event.mark}" src="data:image/png;base64,{data}">'
        parts.append(f'<div class="event"><div class="time">{clock(event.t)}</div><div>'
                     f'<p>{escape(describe(event, session))}</p>'
                     f'<p class="meta">{event.tokens:,} image tokens</p>{picture}</div></div>')
    pictures = sum(1 for e in session.events if e.kind == "full")
    intro = (f"{clock(session.duration)} long, {session.frames_examined:,} frames examined. "
             f"The AI gets {pictures} whole pictures and {len(session.events) - pictures} smaller updates.")
    warnings = "".join(f'<p class="warn">{escape(w)}</p>' for w in session.warnings)
    out = session.folder / "report.html"
    out.write_text(PAGE.format(title=escape(session.source or "Session"), intro=intro, rows=rows,
                               warnings=warnings, events="".join(parts)), encoding="utf-8")
    return out
