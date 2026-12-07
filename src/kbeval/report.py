"""Render a stats file (vault profile or question stats) as one self-contained HTML page.

No JavaScript, no external assets: inline CSS and SVG, light and dark themes.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

CSS = """
.viz-root{color-scheme:light;--surface-1:#ffffff;--surface-2:#f6f6f4;--text-primary:#191919;
--text-secondary:#666666;--grid:#e6e6e3;--series-1:#257de0;--series-2:#f47230;
font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:var(--surface-1);
color:var(--text-primary);max-width:980px;margin:0 auto;padding:32px 24px}
@media (prefers-color-scheme:dark){.viz-root{color-scheme:dark;--surface-1:#191919;--surface-2:#222221;
--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333332;--series-1:#338ced;--series-2:#e76624}}
html,body{margin:0;background:var(--surface-1)}
h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:32px 0 8px}
.sub{color:var(--text-secondary);margin:0 0 24px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px}
.tile{background:var(--surface-2);border-radius:8px;padding:12px 14px}
.tile .v{font-size:26px;font-weight:600}.tile .k{color:var(--text-secondary);font-size:13px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:24px}@media(max-width:720px){.grid2{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
td,th{padding:6px 8px;border-bottom:1px solid var(--grid);text-align:left}
td.n,th.n{text-align:right}th{color:var(--text-secondary);font-weight:500;font-size:13px}
svg text{fill:var(--text-secondary);font-size:11px}svg .val{fill:var(--text-primary)}
.bar{fill:var(--series-1)}.bar2{fill:var(--series-2)}.axis{stroke:var(--grid)}
.cap{color:var(--text-secondary);font-size:13px;margin:4px 0 0}
.key{display:inline-flex;align-items:center;gap:6px;margin-right:14px;font-size:13px;color:var(--text-secondary)}
.sw{width:10px;height:10px;border-radius:2px;display:inline-block}
"""

LABELS = {
    "notes": "Notes", "words_total": "Words", "tokens_est": "Tokens (estimate)", "words_per_note": "Words per note", "stub_share": "Stub share (< stub_max_bytes)",
    "top_level_folders": "Top-level folders", "folder_depth": "Folder depth",
    "index_note_share": "Index / MOC notes", "frontmatter_share": "Notes with frontmatter",
    "properties_per_note": "Properties per note", "description_share": "Notes with description",
    "tags_per_note": "Tags per note", "note_links_total": "Note links", "links_per_note": "Outgoing links per note",
    "orphan_share": "Orphan notes (no links in or out)*", "broken_link_share": "Unresolved links (no such note)",
    "in_degree_gini": "In-link concentration (Gini)", "largest_component_share": "Largest connected component",
    "components": "Connected components", "clustering_coefficient": "Clustering coefficient",
    "link_communities": "Link communities (5+ notes)", "link_community_modularity": "Community modularity",
    "template_homogeneity": "Template homogeneity (same folder)", "near_duplicate_pair_share": "Near-duplicate pairs",
    "embedding_clusters": "Embedding clusters", "share_with_tables": "Notes with tables",
    "share_with_code": "Notes with code", "share_with_tasks": "Notes with tasks", "share_with_images": "Notes with images",
    "image_embeds_per_note": "Image embeds per note", "other_files": "Non-note files", "other_file_types": "Non-note file types",
    "dated_note_share": "Notes with a date property", "years_spanned": "Years spanned",
    "share_in_latest_year": "Dated notes from the latest year",
}
SHARES = {k for k in LABELS if "share" in k}


def fmt(key: str, v) -> str:
    if v is None:
        return "not computed yet"
    if isinstance(v, dict):
        return ", ".join(f"{k} {fmt('', x)}" for k, x in v.items())
    if key in SHARES and isinstance(v, (int, float)):
        if 0 < v < 0.001:
            return "<0.1%"
        return f"{v * 100:.1f}%" if v < 0.01 and v else f"{v * 100:.0f}%"
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, int):
        return f"{v:,}"
    return html.escape(str(v))


def table(section: dict, skip=()) -> str:
    rows = "".join(
        f"<tr><td>{LABELS.get(k, k)}</td><td class='n'>{fmt(k, v)}</td></tr>"
        for k, v in section.items() if k not in skip
    )
    return f"<table><tbody>{rows}</tbody></table>"


def short(n: int) -> str:
    return f"{n // 1000}k" if n >= 1000 and n % 1000 == 0 else str(n)


def hist_svg(bins: list[dict], unit: str, title: str) -> str:
    w, h, pad_l, pad_b, pad_t = 440, 200, 8, 34, 18
    n = len(bins)
    peak = max((b["count"] for b in bins), default=1) or 1
    bw = (w - pad_l * 2) / n
    parts = [f"<svg viewBox='0 0 {w} {h}' role='img' aria-label='{html.escape(title)}'>",
             f"<line class='axis' x1='{pad_l}' x2='{w - pad_l}' y1='{h - pad_b}' y2='{h - pad_b}'/>"]
    for i, b in enumerate(bins):
        bh = (h - pad_b - pad_t) * b["count"] / peak
        x = pad_l + i * bw + 1
        y = h - pad_b - bh
        lab = (f"{short(b['from'])}+" if b["to"] is None
               else f"{short(b['from'])}" if b["to"] - b["from"] == 1 else f"{short(b['from'])}–{short(b['to'])}")
        r = min(4, bw / 2 - 1)
        if bh > 0:
            parts.append(
                f"<path class='bar' d='M{x},{h - pad_b} V{y + r} Q{x},{y} {x + r},{y} H{x + bw - 2 - r} "
                f"Q{x + bw - 2},{y} {x + bw - 2},{y + r} V{h - pad_b} Z'><title>{lab} {unit}: {b['count']:,} notes</title></path>")
        parts.append(f"<text class='val' x='{x + (bw - 2) / 2}' y='{y - 4}' text-anchor='middle'>{b['count']:,}</text>")
        parts.append(f"<text x='{x + (bw - 2) / 2}' y='{h - pad_b + 14}' text-anchor='middle'>{lab}</text>")
    parts.append(f"<text x='{w / 2}' y='{h - 4}' text-anchor='middle'>{html.escape(unit)}</text></svg>")
    return "".join(parts)


def share_bars(shares: dict[str, float], title: str, compare: dict[str, float] | None = None) -> str:
    keys = list(shares) if not compare else sorted(set(shares) | set(compare))
    row_h = 22 if not compare else 34
    w, lab_w = 440, 70
    h = row_h * len(keys) + 6
    parts = [f"<svg viewBox='0 0 {w} {h}' style='max-width:{w}px' role='img' aria-label='{html.escape(title)}'>"]
    for i, k in enumerate(keys):
        y0 = i * row_h + 3
        parts.append(f"<text x='0' y='{y0 + 13}'>{html.escape(k)}</text>")
        series = [("bar", shares.get(k, 0), "vault")] + ([("bar2", compare.get(k, 0), "gold notes")] if compare else [])
        for j, (cls, v, name) in enumerate(series):
            y = y0 + j * 14
            bw = max(1.5, (w - lab_w - 50) * v)
            parts.append(f"<rect class='{cls}' x='{lab_w}' y='{y + 2}' width='{bw}' height='12' rx='3'>"
                         f"<title>{html.escape(k)}, {name}: {v * 100:.0f}%</title></rect>")
            parts.append(f"<text class='val' x='{lab_w + bw + 6}' y='{y + 12}'>{v * 100:.0f}%</text>")
    parts.append("</svg>")
    return "".join(parts)


def page(title: str, body: list[str]) -> str:
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title>"
            f"<style>{CSS}</style></head><body><div class='viz-root'>{''.join(body)}</div></body></html>")


def tiles(items: list[tuple[str, str]]) -> str:
    return "<div class='tiles'>" + "".join(
        f"<div class='tile'><div class='v'>{v}</div><div class='k'>{k}</div></div>" for v, k in items) + "</div>"


def count_table(d: dict, title: str) -> str:
    rows = "".join(f"<tr><td>{html.escape(str(k))}</td><td class='n'>{v}</td></tr>"
                   for k, v in sorted(d.items(), key=lambda kv: -kv[1]))
    return f"<table><thead><tr><th>{title}</th><th class='n'>Questions</th></tr></thead><tbody>{rows}</tbody></table>"


def render_vault(profile: dict) -> str:
    s, lk, md, ct = profile["size"], profile["links"], profile["metadata"], profile["content"]
    body = [
        (f"<h1>Vault profile</h1><p class='sub'>Snapshot <code>{html.escape(profile['freeze_tag'])}</code> · "
         f"{html.escape(profile['privacy'])}</p>"),
        tiles([
            (f"{s['notes']:,}", "notes"), (f"{s['words_total']:,}", "words"),
            (f"{s['words_per_note']['p50']:,}", "median words per note"),
            (fmt("orphan_share", lk["orphan_share"]), "orphan notes*"),
            (fmt("largest_component_share", lk["largest_component_share"]), "in the largest linked cluster"),
            (fmt("description_share", md["description_share"]), "notes with description"),
        ]),
        "<h2>Size</h2><div class='grid2'><div>",
        hist_svg(s["words_hist"], "words per note", "Notes by length"),
        "<p class='cap'>Notes by length (words, log-spaced bins).</p></div><div>",
        table({k: v for k, v in s.items() if k != "words_hist"}),
        "</div></div>",
        "<h2>Language</h2>",
        share_bars(profile["language"]["share"], "Share of notes by language"),
        ("<p class='cap'>Language of each note body, by the share of Cyrillic vs Latin letters in its prose "
         "(code, URLs, links and HTML removed first): ru above 80% Cyrillic, en below 20%, mixed in between, "
         "unknown under 20 letters. It can't tell English from other Latin-script languages.</p>"),
        "<div class='grid2'><div><h2>Structure</h2>", table(profile["structure"]),
        "</div><div><h2>Metadata</h2>", table(md), "</div></div>",
        "<h2>Links</h2><div class='grid2'><div>",
        hist_svg(lk["in_degree_hist"], "incoming links", "Notes by incoming links"),
        "<p class='cap'>Notes by number of incoming links from other notes.</p></div><div>",
        table(lk, skip=("in_degree_hist",)),
        ("<p class='cap'>* Counted from wikilinks and markdown links in note bodies only. An orphan here can "
         "still be reached through a Base, a Dataview query, tags or properties, and in practice many are.</p>"),
        "</div></div>",
        "<div class='grid2'><div><h2>Clusters</h2>", table(profile["clusters"]),
        ("<p class='cap'>Communities: networkx Louvain on the undirected link graph of linked notes "
         "(fixed seed); modularity is networkx's Newman Q for that partition. Clustering is the average "
         "over linked notes.</p>"),
        "</div><div><h2>Content</h2>", table(ct), "</div></div>",
        "<h2>Time</h2>", table(profile["time"]),
    ]
    return page("Vault profile", body)


def render_questions(q: dict) -> str:
    gv = q.get("gold_vs_vault")
    body = [
        (f"<h1>Question set</h1><p class='sub'>sha256 <code>{html.escape(q['sha256_plaintext'][:16])}…</code> · "
         f"{'locked' if q['locked'] else 'not locked'} · counts only, no question text</p>"),
        tiles([(str(q["questions"]), "questions"),
               (str(sum(v for k, v in q["by_type"].items() if k == "negative")), "negatives"),
               (str(gv["gold_notes"]) if gv else "–", "distinct gold notes"),
               (str(q["gold_paths_per_question"]["median"]), "median gold notes per question")]),
        "<div class='grid2'><div><h2>By type</h2>", count_table(q["by_type"], "Type"),
        "</div><div><h2>By domain</h2>", count_table(q["by_domain"], "Domain"), "</div></div>",
        "<div class='grid2'><div><h2>Question language</h2>", count_table(q["by_question_language"], "Language"),
        "</div><div><h2>Flags</h2>", count_table(q["flags"] or {"none": 0}, "Flag"), "</div></div>",
    ]
    types = sorted(q["by_type"])
    head = "".join(f"<th class='n'>{html.escape(t)}</th>" for t in types)
    rows = "".join(
        f"<tr><td>{html.escape(d)}</td>" + "".join(f"<td class='n'>{c.get(t, '') or ''}</td>" for t in types) + "</tr>"
        for d, c in q["type_by_domain"].items())
    body += ["<h2>Type × domain</h2>", f"<table><thead><tr><th>Domain</th>{head}</tr></thead><tbody>{rows}</tbody></table>",
             "<p class='cap'>Cells below 5 questions give directional results only.</p>"]
    if gv:
        rows = [("Median words per note", gv["words_median"]["vault"], gv["words_median"]["gold"]),
                ("Median incoming links", gv["in_degree_median"]["vault"], gv["in_degree_median"]["gold"]),
                ("Orphan share", fmt("orphan_share", gv["orphan_share"]["vault"]), fmt("orphan_share", gv["orphan_share"]["gold"])),
                ("Notes with description", fmt("description_share", gv["description_share"]["vault"]),
                 fmt("description_share", gv["description_share"]["gold"]))]
        body += [
            "<h2>Gold notes vs the vault</h2>",
            ("<p class='cap'>If gold notes are much longer or better linked than the vault, "
             "the set leans toward easy notes.</p>"),
            "<table><thead><tr><th></th><th class='n'>Vault</th><th class='n'>Gold notes</th></tr></thead><tbody>",
            "".join(f"<tr><td>{a}</td><td class='n'>{b}</td><td class='n'>{c}</td></tr>" for a, b, c in rows),
            "</tbody></table>",
            ("<p><span class='key'><span class='sw' style='background:var(--series-1)'></span>vault</span>"
             "<span class='key'><span class='sw' style='background:var(--series-2)'></span>gold notes</span></p>"),
            share_bars(gv["language_share"]["vault"], "Language: vault vs gold notes", gv["language_share"]["gold"]),
        ]
    return page("Question set", body)


def write(which: str, src: Path, out: Path) -> None:
    data = json.loads(src.read_text())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_vault(data) if which == "vault" else render_questions(data), encoding="utf-8")
    print(f"wrote {out}")
