"""Vault profile card: numbers-only statistics about a vault snapshot.

`kbeval profile` reads cache/snapshot/<tag>/ (built by `kbeval snapshot`) and writes
results/vault_profile.json, plus per-note features to cache/note_features.json (git-ignored,
used by `kbeval questions`). No note text, titles, folder names or exact dates leave
this module: only counts, rates, percentiles and histograms, rounded.
Graph measures use networkx (Louvain communities, Newman modularity).
"""

from __future__ import annotations

import fnmatch
import math
import random
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

import networkx as nx
import yaml

from kbeval.config import VaultConfig

CYR = re.compile(r"[Ѐ-ӿ]")
LAT = re.compile(r"[A-Za-z]")
WORD = re.compile(r"\w+", re.UNICODE)
FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
WIKILINK = re.compile(r"(!?)\[\[([^\]|#^]+)")
MDLINK = re.compile(r"(!?)\[[^\]]*\]\(([^)\s]+)\)")
TABLE = re.compile(r"^\s*\|.*\|\s*$\n^\s*\|[\s:|-]+\|\s*$", re.MULTILINE)
CODE = re.compile(r"^```", re.MULTILINE)
TASK = re.compile(r"^\s*[-*] \[[ xX]\]", re.MULTILINE)
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".heic", ".bmp"}
YEAR = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")
DATE_KEYS = ("created", "date", "updated", "modified", "date_published")
INDEX_NAMES = {"index", "readme", "_index", "home", "moc"}


# ---------- small helpers ----------

def sig(x: float, digits: int = 2) -> float | int:
    """Round to `digits` significant figures (counts become less identifying)."""
    if x == 0 or not math.isfinite(x):
        return 0
    r = round(x, -math.floor(math.log10(abs(x))) + digits - 1)
    return int(r) if float(r).is_integer() else r


def share(n: int, d: int) -> float:
    return round(n / d, 3) if d else 0.0


def pct(values: list[float], qs=(10, 50, 90)) -> dict[str, float]:
    if not values:
        return {f"p{q}": 0 for q in qs}
    s = sorted(values)
    out = {}
    for q in qs:
        k = (len(s) - 1) * q / 100
        lo, hi = math.floor(k), math.ceil(k)
        out[f"p{q}"] = sig(s[lo] + (s[hi] - s[lo]) * (k - lo))
    return out


def gini(values: list[int]) -> float:
    s = sorted(values)
    n, total = len(s), sum(s)
    if not n or not total:
        return 0.0
    cum = sum((i + 1) * v for i, v in enumerate(s))
    return round((2 * cum) / (n * total) - (n + 1) / n, 3)


def log_hist(values: list[int], edges: list[int]) -> list[dict]:
    """Counts per [edge_i, edge_i+1) bin, last bin open-ended."""
    bins = []
    for i, lo in enumerate(edges):
        hi = edges[i + 1] if i + 1 < len(edges) else None
        n = sum(1 for v in values if v >= lo and (hi is None or v < hi))
        bins.append({"from": lo, "to": hi, "count": sig(n) if n >= 10 else n})
    return bins


NON_PROSE = re.compile(r"```.*?```|`[^`\n]*`|https?://\S+|!?\[\[[^\]]*\]\]|\]\([^)]*\)|<[^>]+>", re.DOTALL)


def language(text: str) -> str:
    """ru / en / mixed by script share of letters in prose (code, URLs, links and tags removed)."""
    prose = NON_PROSE.sub(" ", text)
    c, latin = len(CYR.findall(prose)), len(LAT.findall(prose))
    tot = c + latin
    if tot < 20:
        return "unknown"
    r = c / tot
    return "ru" if r > 0.8 else "en" if r < 0.2 else "mixed"


def split_front(text: str) -> tuple[dict, str]:
    m = FRONT.match(text)
    if not m:
        return {}, text
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        fm = {}
    return (fm if isinstance(fm, dict) else {}), text[m.end():]


# ---------- graph (networkx) ----------

def graph_stats(note_ids: list[str], adj: dict[str, set[str]], seed: int = 0) -> dict:
    """Components, clustering and Louvain communities on the undirected link graph."""
    g = nx.Graph()
    g.add_nodes_from(note_ids)
    g.add_edges_from((u, v) for u, vs in adj.items() for v in vs if u < v)
    comps = sorted((len(c) for c in nx.connected_components(g)), reverse=True)
    linked = g.subgraph([n for n in g if g.degree(n) > 0])
    communities = nx.community.louvain_communities(linked, seed=seed) if linked.number_of_edges() else []
    return {
        "components": comps,
        "clustering": round(nx.average_clustering(linked), 3) if linked.number_of_nodes() else 0.0,
        "communities": [len(c) for c in communities],
        "modularity": round(nx.community.modularity(linked, communities), 3) if communities else 0.0,
    }


# ---------- similarity (template homogeneity) ----------

def shingles(words: list[str], k: int = 3) -> set[int]:
    return {hash(tuple(words[i:i + k])) for i in range(max(0, len(words) - k + 1))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# ---------- main ----------

def build(snapshot: Path, cfg: VaultConfig) -> tuple[dict, dict]:
    """Return (profile, per-note features). Features name notes: keep them in cache/, never publish."""
    files = sorted(p for p in snapshot.rglob("*") if p.is_file())
    rel = {p: p.relative_to(snapshot).as_posix() for p in files}
    notes = [p for p in files if any(fnmatch.fnmatchcase(rel[p], g) for g in cfg.note_globs)]
    note_ids = [rel[p] for p in notes]
    by_stem: dict[str, list[str]] = defaultdict(list)
    for nid in note_ids:
        by_stem[PurePosixPath(nid).stem.lower()].append(nid)
    all_names = {PurePosixPath(rel[p]).name.lower() for p in files}

    words_per, lang, fm_props, has_fm, has_desc, tags_per = {}, {}, {}, set(), set(), {}
    depth, years, has = [], [], Counter()
    out_links: dict[str, set[str]] = defaultdict(set)
    link_total = broken = 0
    image_embeds = 0
    shingle_sets: dict[str, set[int]] = {}

    for p in notes:
        nid = rel[p]
        text = p.read_text(encoding="utf-8", errors="ignore")
        fm, body = split_front(text)
        w = WORD.findall(body)
        words_per[nid] = len(w)
        lang[nid] = language(body)
        depth.append(len(PurePosixPath(nid).parts) - 1)
        if fm:
            has_fm.add(nid)
            fm_props[nid] = len(fm)
            if str(fm.get("description") or "").strip():
                has_desc.add(nid)
            tags = fm.get("tags") or []
            tags_per[nid] = len(tags) if isinstance(tags, list) else 1
            for k in DATE_KEYS:
                m = YEAR.search(str(fm.get(k, "")))
                if m:
                    years.append(int(m.group(1)))
                    break
        has["tables"] += bool(TABLE.search(body))
        has["code"] += bool(CODE.search(body))
        has["tasks"] += bool(TASK.search(body))
        links = [(e, t) for e, t in WIKILINK.findall(body)]
        links += [(e, t) for e, t in MDLINK.findall(body) if not re.match(r"[a-z]+://", t)]
        note_has_image = False
        for embed, target in links:
            target = target.strip()
            name = PurePosixPath(target.split("#")[0]).name
            ext = PurePosixPath(name).suffix.lower()
            if ext in IMG_EXT:
                image_embeds += 1
                note_has_image = True
                continue
            if ext and ext != ".md":
                continue  # other attachments
            link_total += 1
            hits = by_stem.get(PurePosixPath(name).stem.lower()) or []
            if hits:
                out_links[nid].add(hits[0])
            elif name.lower() not in all_names:
                broken += 1
        has["images"] += note_has_image
        shingle_sets[nid] = shingles([x.lower() for x in w[:300]])

    n = len(notes)
    # undirected graph for components / clustering / communities
    adj: dict[str, set[str]] = {nid: set() for nid in note_ids}
    indeg = Counter()
    for u, vs in out_links.items():
        for v in vs:
            if u != v:
                adj[u].add(v)
                adj[v].add(u)
                indeg[v] += 1
    gs = graph_stats(note_ids, adj)
    comp = gs["components"]
    orphans = sum(1 for x in note_ids if not adj[x])

    # template homogeneity: mean similarity of note pairs within the same folder (sampled)
    rng = random.Random(0)
    folders = defaultdict(list)
    for nid in note_ids:
        folders[str(PurePosixPath(nid).parent)].append(nid)
    sims = []
    for members in folders.values():
        if len(members) < 2:
            continue
        for _ in range(min(20, len(members))):
            a, b = rng.sample(members, 2)
            sims.append(jaccard(shingle_sets[a], shingle_sets[b]))
    sample_ids = rng.sample(note_ids, min(600, n)) if n else []
    pairs = [(a, b) for i, a in enumerate(sample_ids) for b in sample_ids[i + 1:]]
    near_dupes = sum(1 for a, b in pairs if jaccard(shingle_sets[a], shingle_sets[b]) > 0.9)

    top_level = {PurePosixPath(x).parts[1] for x in note_ids if len(PurePosixPath(x).parts) > 2}
    lang_counts = Counter(lang.values())
    other = [p for p in files if rel[p] not in set(note_ids)]

    profile = {
        "card": "vault profile",
        "version": 1,
        "freeze_tag": cfg.freeze_tag,
        "privacy": "counts, rates and percentiles only; counts >= 10 rounded to 2 significant figures",
        "size": {
            "notes": sig(n),
            "words_total": sig(sum(words_per.values())),
            "tokens_est": sig(sum(words_per.values()) * 1.6),
            "words_per_note": pct(list(words_per.values())),
            "stub_share": share(sum(1 for p in notes if p.stat().st_size < cfg.stub_max_bytes), n),
            "words_hist": log_hist(list(words_per.values()), [0, 10, 30, 100, 300, 1000, 3000, 10000]),
        },
        "language": {
            "share": {k: share(v, n) for k, v in sorted(lang_counts.items())},
        },
        "structure": {
            "top_level_folders": len(top_level),
            "folder_depth": {"median": statistics.median(depth) if depth else 0, "max": max(depth, default=0)},
            "index_note_share": share(sum(1 for x in note_ids if PurePosixPath(x).stem.lower() in INDEX_NAMES), n),
        },
        "metadata": {
            "frontmatter_share": share(len(has_fm), n),
            "properties_per_note": round(statistics.mean(fm_props.values()), 1) if fm_props else 0,
            "description_share": share(len(has_desc), n),
            "tags_per_note": round(statistics.mean(tags_per.values()), 1) if tags_per else 0,
        },
        "links": {
            "note_links_total": sig(link_total),
            "links_per_note": pct([len(out_links[x]) for x in note_ids], (50, 90)),
            "orphan_share": share(orphans, n),
            "broken_link_share": share(broken, link_total),
            "in_degree_gini": gini([indeg[x] for x in note_ids]),
            "in_degree_hist": log_hist([indeg[x] for x in note_ids], [0, 1, 2, 5, 10, 20, 50, 100]),
            "largest_component_share": share(comp[0], n) if comp else 0,
            "components": sig(len(comp)),
            "clustering_coefficient": gs["clustering"],
        },
        "clusters": {
            "link_communities": sig(sum(1 for c in gs["communities"] if c >= 5)),
            "link_community_modularity": gs["modularity"],
            "template_homogeneity": round(statistics.mean(sims), 3) if sims else 0,
            "near_duplicate_pair_share": round(near_dupes / len(pairs), 5) if pairs else 0,
            "embedding_clusters": None,  # filled once the D index exists
        },
        "content": {
            "share_with_tables": share(has["tables"], n),
            "share_with_code": share(has["code"], n),
            "share_with_tasks": share(has["tasks"], n),
            "share_with_images": share(has["images"], n),
            "image_embeds_per_note": round(image_embeds / n, 2) if n else 0,
            "other_files": sig(len(other)),
            "other_file_types": {k: sig(v) for k, v in Counter(p.suffix.lower() or "none" for p in other).most_common(8)},
        },
        "time": {
            "dated_note_share": share(len(years), n),
            "years_spanned": (max(years) - min(years) + 1) if years else 0,
            "share_in_latest_year": share(sum(1 for y in years if y == max(years)), len(years)) if years else 0,
        },
    }

    features = {
        nid: {"words": words_per[nid], "in_degree": indeg[nid], "orphan": not adj[nid],
              "language": lang[nid], "description": nid in has_desc}
        for nid in note_ids
    }
    return profile, features
