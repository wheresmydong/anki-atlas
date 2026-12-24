"""Anki Qt window, background QueryOp loaders, cache, and pycmd bridge for Anki Atlas."""

from __future__ import annotations

import collections
import html
import json
import math
import os
import re
import threading
import time
from typing import Any

from . import session as deck_session
from .graph import build_graph
from .taxonomy import (
    OVERLAY_RESOURCES,
    clean_label,
    escape_anki_deck,
    escape_anki_tag,
    escape_anki_wildcard,
    expand_query_terms,
    is_leech_note,
    is_utility_tag,
    locate_primary_node_id,
)

_ADDON_PKG = __package__ or "anki_atlas"
OTHER_ADDONS = [
    ("Backdrop Video", "https://ankiweb.net/shared/info/112379335", "Soft video or live stream behind your cards"),
    ("Loadout", "https://ankiweb.net/shared/info/566866599", "Sync add-ons and settings across computers"),
    ("Read Aloud", "https://ankiweb.net/shared/info/1227298382", "Highlight card text and press V to hear it"),
]
DONATE_URL = "https://ko-fi.com/wheresmydong"
_WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
_BODY_RE = re.compile(r"<body[^>]*>(.*)</body>", re.DOTALL | re.IGNORECASE)
_SCRIPT_SRC_RE = re.compile(r'<script[^>]+src=["\'][^"\']+["\'][^>]*>\s*</script>', re.IGNORECASE)
_STYLE_BLOCK_RE = re.compile(r"<style[^>]*>.*?</style>", re.DOTALL | re.IGNORECASE)
_SCRIPT_BLOCK_RE = re.compile(r"<script[^>]*>.*?</script>", re.DOTALL | re.IGNORECASE)
_SNIP_SOUND_RE = re.compile(r"\[sound:[^\]]*\]", re.IGNORECASE)
_SNIP_CLOZE_RE = re.compile(r"\{\{c\d+::(.*?)(?:::[^{}]*)?\}\}", re.DOTALL)
_SNIP_HTML_RE = re.compile(r"<[^>]+>")
_UNESCAPE_RE = re.compile(r"\\(.)")

_VALID_PALETTES = frozenset({"anki", "minimal", "pastel", "colorblind"})
_VALID_THEMES = frozenset({"auto", "light", "dark"})

# Cache keyed by (profile_name, col_mod, suspended_count, max_rev_id, sched_today, deck_filter, exam_scope)
_GRAPH_CACHE: dict[tuple[str, int, int, int, int, str, str], dict[str, Any]] = {}
_DRAWING = threading.Lock()  # one map at a time
_CACHE_MAX = 4  # a build is stored under up to two keys


def _cache_store(key: tuple[str, int, int, int, int, str, str], payload: dict[str, Any]) -> None:
    """Keep only the newest maps; each one is several megabytes."""
    _GRAPH_CACHE.pop(key, None)
    _GRAPH_CACHE[key] = payload
    while len(_GRAPH_CACHE) > _CACHE_MAX:
        _GRAPH_CACHE.pop(next(iter(_GRAPH_CACHE)))


def clear_cache() -> None:
    """Drop all cached graph payloads."""
    _GRAPH_CACHE.clear()


def build_page_parts(web_dir: str | None = None) -> tuple[str, str]:
    """Read atlas.html, atlas.css, and atlas.js and return (head_html, body_html)."""
    base = web_dir or _WEB_DIR
    with open(os.path.join(base, "atlas.html"), "r", encoding="utf-8") as fh:
        raw_html = fh.read()
    with open(os.path.join(base, "atlas.css"), "r", encoding="utf-8") as fh:
        raw_css = fh.read()
    with open(os.path.join(base, "atlas.js"), "r", encoding="utf-8") as fh:
        raw_js = fh.read()

    match = _BODY_RE.search(raw_html)
    body = match.group(1) if match else raw_html
    body = _SCRIPT_SRC_RE.sub("", body).strip()

    head_html = f"<style>\n{raw_css}\n</style>"
    safe_js = raw_js.replace("</script>", "<\\/script>")
    body_html = f"{body}\n<script>\n{safe_js}\n</script>"
    return head_html, body_html


def build_atlas_from_col(col: Any, deck_filter: str = "auto", exam_scope: str = "all") -> dict[str, Any]:
    """Read an open Anki collection and turn it into the map."""
    return build_graph(**read_col(col), deck_filter=deck_filter, exam_scope=exam_scope)


def read_col(col: Any) -> dict[str, Any]:
    """Read notes, cards, decks, and 30d revlog read-only: the only part of a build that needs the collection."""
    notes_rows = col.db.all("SELECT id, tags, flds FROM notes")
    # Preserve home deck (odid) for cards currently pulled into temporary Filtered/Practice Decks
    cards_rows = col.db.all(
        f"SELECT id, nid, CASE WHEN odid != 0 THEN odid ELSE did END, {deck_session.HOME_QUEUE_SQL}, ivl, lapses, factor FROM cards"
    )
    decks_map = {d.id: d.name for d in col.decks.all_names_and_ids()}
    now_ms = int(time.time() * 1000)
    cutoff_ms = now_ms - 30 * 86400 * 1000
    try:
        rev_rows = col.db.all("SELECT cid, MAX(id) FROM revlog WHERE id >= ? GROUP BY cid", cutoff_ms)
        revlog_recent = {int(cid): int(ts) for cid, ts in rev_rows}
    except Exception:
        revlog_recent = {}
    try:
        due_cids = deck_session.due_card_ids(col)
    except Exception:
        due_cids = set()
    return {
        "notes_rows": notes_rows,
        "cards_rows": cards_rows,
        "decks_map": decks_map,
        "revlog_recent": revlog_recent,
        "now_ms": now_ms,
        "due_cids": due_cids,
    }


def _clean_card_snippet(flds: str, max_len: int = 120) -> str:
    """Turn Anki note fields into a clean single-line text preview."""
    if not flds:
        return ""
    parts = flds.split("\x1f")
    for raw in (parts[0], parts[1] if len(parts) > 1 else ""):
        txt = _STYLE_BLOCK_RE.sub(" ", raw or "")
        txt = _SCRIPT_BLOCK_RE.sub(" ", txt)
        txt = _SNIP_SOUND_RE.sub(" ", txt)
        txt = _SNIP_CLOZE_RE.sub(r"\1", txt)
        txt = _SNIP_HTML_RE.sub(" ", txt)
        txt = html.unescape(txt)
        txt = re.sub(r"\s+", " ", txt).strip()
        if txt:
            return (txt[: max_len - 1] + "…") if len(txt) > max_len else txt
    return ""


def _card_state_label(queue: int, ivl: int) -> str:
    if queue == -1:
        return "suspended"
    if queue >= 1:
        return "mature" if ivl >= 21 else "young"
    if queue in (-2, -3) and ivl > 0:
        return "mature" if ivl >= 21 else "young"
    return "new"


def _extract_raw_prefixes_from_query(query: str, raw_tag: str = "") -> list[str]:
    prefixes: list[str] = []
    if raw_tag:
        prefixes.append(raw_tag)
    for m in re.finditer(r'tag:"((?:\\.|[^"])+)"|tag:([^\s)]+)', query or ""):
        raw = m.group(1) if m.group(1) is not None else m.group(2)
        unesc = _UNESCAPE_RE.sub(r"\1", raw)
        if unesc and unesc not in prefixes:
            prefixes.append(unesc)
    return prefixes


def inspect_node_in_col(
    col: Any,
    node_id: str,
    query: str,
    raw_tag: str = "",
    query_kind: str = "tag",
    taxonomy_mode: str = "step_subjects",
    deck_filter: str = "ALL",
) -> dict[str, Any]:
    """Read-only deep inspection of a topic: Level 4+ subtags, gap subdecks/tags, and sample cards."""
    empty = {
        "id": node_id,
        "subtags": [],
        "gap_mode": "suspended",
        "gap_sources": [],
        "cards": [],
        "total_notes": 0,
    }
    if not query or col is None:
        return empty

    try:
        nids = list(col.find_notes(query))
    except Exception:
        return empty
    if not nids:
        return empty

    total_notes = len(nids)
    previews = set(nids[:3000])  # the text of a few cards is enough; the counts need every note
    notes_map: dict[int, tuple[str, str]] = {}
    cards_rows: list[tuple[int, int, int, int, int, int]] = []
    for i in range(0, len(nids), 400):
        chunk = nids[i : i + 400]
        ph = ",".join("?" for _ in chunk)
        text = "flds" if chunk[0] in previews else "''"
        for nid, tags_str, flds in col.db.all(f"SELECT id, tags, {text} FROM notes WHERE id IN ({ph})", *chunk):
            notes_map[int(nid)] = (tags_str or "", flds or "")
        for cid, nid, did, queue, ivl, lapses in col.db.all(
            f"SELECT id, nid, CASE WHEN odid != 0 THEN odid ELSE did END, {deck_session.HOME_QUEUE_SQL}, ivl, lapses FROM cards WHERE nid IN ({ph})",
            *chunk,
        ):
            cards_rows.append((int(cid), int(nid), int(did), int(queue), int(ivl), int(lapses)))

    decks_map = {d.id: d.name.replace("\x1f", "::").strip() for d in col.decks.all_names_and_ids()}
    deck_clause = (
        f" {escape_anki_deck(deck_filter)}"
        if (query_kind == "tag" and deck_filter and deck_filter not in ("ALL", "auto"))
        else ""
    )

    leech_nids = {nid for nid, (t_str, _f) in notes_map.items() if t_str and is_leech_note(t_str.split())}

    note_counts: dict[int, list[int]] = {}  # nid -> [tot, mat, yng, nw, susp, max_lapses]
    card_samples: list[tuple[int, int, str, str, int]] = []
    susp_cards: list[tuple[int, int, int]] = []
    weak_cards: list[tuple[int, int, int]] = []

    for cid, nid, did, queue, ivl, lapses in cards_rows:
        st = note_counts.get(nid)
        if st is None:
            st = [0, 0, 0, 0, 0, 0]
            note_counts[nid] = st
        st[0] += 1
        st_name = _card_state_label(queue, ivl)
        if st_name == "suspended":
            st[4] += 1
            susp_cards.append((cid, nid, did))
        elif st_name == "mature":
            st[1] += 1
        elif st_name == "young":
            st[2] += 1
        else:
            st[3] += 1
        if lapses > st[5]:
            st[5] = lapses
        is_active = st_name in ("mature", "young")
        if is_active and ivl < 21 and (lapses >= 2 or nid in leech_nids):
            weak_cards.append((cid, nid, did))

    # Top 15 representative card previews (1 per note, prioritizing suspended then weak)
    seen_preview_nids: set[int] = set()
    for cid, nid, _did, queue, ivl, lapses in cards_rows:
        if nid in seen_preview_nids or nid not in previews or nid not in notes_map:
            continue
        seen_preview_nids.add(nid)
        st_name = _card_state_label(queue, ivl)
        snip = _clean_card_snippet(notes_map[nid][1])
        if not snip:
            continue
        is_weak = st_name == "young" and ivl < 21 and (lapses >= 2 or nid in leech_nids)
        prio = 0 if st_name == "suspended" else (1 if is_weak else (2 if st_name != "mature" else 3))
        card_samples.append((prio, cid, snip, st_name, lapses))
    card_samples.sort(key=lambda x: (x[0], -x[4], x[1]))
    cards_out = [
        {"cid": cid, "text": snip, "state": st_name, "lapses": lapses, "query": f"cid:{cid}"}
        for _prio, cid, snip, st_name, lapses in card_samples[:15]
    ]

    # 1. Deeper child subtags (1 level below node's raw tag prefixes, e.g. Level 4-5)
    raw_prefixes = _extract_raw_prefixes_from_query(query, raw_tag)
    subtag_stats: dict[str, list[int]] = {}
    subtag_labels: dict[str, str] = {}
    if raw_prefixes and query_kind == "tag":
        pref_colons = [(p, p + "::") for p in raw_prefixes]
        for nid, (tags_str, _flds) in notes_map.items():
            nc = note_counts.get(nid)
            if not nc:
                continue
            seen_for_note: set[str] = set()
            for t in tags_str.split():
                for _p, p_col in pref_colons:
                    if not t.startswith(p_col):
                        continue
                    rem = t[len(p_col) :]
                    child_seg = rem.split("::", 1)[0].strip()
                    if not child_seg or is_utility_tag(child_seg):
                        continue
                    child_full = f"{p_col}{child_seg}"
                    if child_full in seen_for_note:
                        continue
                    seen_for_note.add(child_full)
                    st = subtag_stats.get(child_full)
                    if st is None:
                        st = [0, 0, 0, 0, 0]
                        subtag_stats[child_full] = st
                        subtag_labels[child_full] = clean_label(child_seg)
                    st[0] += nc[0]
                    st[1] += nc[1]
                    st[2] += nc[2]
                    st[3] += nc[3]
                    st[4] += nc[4]

    subtags_out = []
    for full_tag, st in sorted(subtag_stats.items(), key=lambda kv: (-kv[1][4], -kv[1][0], subtag_labels[kv[0]])):
        tot, mat, yng, nw, susp = st
        act = mat + yng
        subtags_out.append({
            "label": subtag_labels[full_tag],
            "tag": full_tag,
            "total": tot,
            "mature": mat,
            "young": yng,
            "new": nw,
            "suspended": susp,
            "learned_pct": round(act / tot, 4) if tot else 0.0,
            "query": f"{escape_anki_tag(full_tag)}{deck_clause}",
        })
        if len(subtags_out) >= 24:
            break

    # 2. Where missing / weak cards live (subdecks + resource/user tags on gap cards)
    gap_mode = "suspended" if susp_cards else ("weak" if weak_cards else "none")
    target_cards = susp_cards if gap_mode == "suspended" else weak_cards
    gap_sources: list[dict[str, Any]] = []
    if target_cards:
        gap_suffix = "is:suspended" if gap_mode == "suspended" else "-is:suspended -is:new prop:ivl<21 (prop:lapses>=2 OR tag:leech)"
        gap_base = f"({query}) {gap_suffix}"

        subdeck_counts: collections.Counter[str] = collections.Counter()
        for _cid, _nid, did in target_cards:
            dname = decks_map.get(did, "")
            if not dname or "Filtered Deck" in dname or dname.startswith(("Atlas Study —", "Atlas Practice —")):
                continue
            if deck_filter and deck_filter not in ("ALL", "auto"):
                if dname == deck_filter or not dname.startswith(deck_filter + "::"):
                    continue
            elif "::" not in dname:
                continue
            short = dname.rsplit("::", 1)[-1]
            if short.lower() == "past":
                continue
            subdeck_counts[dname] += 1

        for dname, cnt in subdeck_counts.most_common(4):
            short = dname.rsplit("::", 1)[-1]
            gap_sources.append({
                "label": clean_label(short),
                "kind": "subdeck",
                "count": cnt,
                "query": f"{gap_base} {escape_anki_deck(dname)} -{escape_anki_deck(dname + '::*')}",
            })

        gap_card_tags_count: collections.Counter[str] = collections.Counter()
        gap_tag_labels: dict[str, str] = {}
        res_checks = [(pref, pref + "::", lbl) for pref, lbl in OVERLAY_RESOURCES]
        found_known_res = False
        for _cid, nid, _did in target_cards:
            tags_str = notes_map.get(nid, ("", ""))[0]
            if not tags_str:
                continue
            matched_res_for_card: set[str] = set()
            for t in tags_str.split():
                for pref, pref_col, lbl in res_checks:
                    if t == pref or t.startswith(pref_col):
                        matched_res_for_card.add(pref)
                        gap_tag_labels[pref] = lbl
            for pref in matched_res_for_card:
                found_known_res = True
                gap_card_tags_count[pref] += 1

        if not found_known_res:
            raw_low = tuple(p.lower() for p in raw_prefixes)
            for _cid, nid, _did in target_cards:
                tags_str = notes_map.get(nid, ("", ""))[0]
                if not tags_str:
                    continue
                seen_card_tags: set[str] = set()
                for t in tags_str.split():
                    if is_utility_tag(t):
                        continue
                    tl = t.lower()
                    # Boundary-safe prefix check (never drop sibling "renal_exam" for prefix "renal")
                    if any(tl == rp or tl.startswith(rp + "::") or rp.startswith(tl + "::") for rp in raw_low):
                        continue
                    root = t if "::" not in t else t.split("::", 1)[0]
                    if root and root not in seen_card_tags:
                        seen_card_tags.add(root)
                        gap_tag_labels[root] = f"#{clean_label(root)}"
                        gap_card_tags_count[root] += 1

        for tag_key, cnt in gap_card_tags_count.most_common(6):
            gap_sources.append({
                "label": gap_tag_labels.get(tag_key, tag_key),
                "kind": "tag",
                "count": cnt,
                "query": f"{gap_base} {escape_anki_tag(tag_key)}",
            })

    return {
        "id": node_id,
        "subtags": subtags_out,
        "gap_mode": gap_mode,
        "gap_sources": gap_sources[:8],
        "cards": cards_out,
        "total_notes": total_notes,
    }


def search_collection_for_atlas(
    col: Any,
    query_text: str,
    deck_filter: str = "ALL",
    exam_scope: str = "all",
    taxonomy_mode: str = "step_subjects",
    tag_strip_root: str = "",
    loaded_node_ids: set[str] | None = None,
    token: int = 0,
) -> dict[str, Any]:
    """Search Anki card text AND deep tags (Level 4+) with medical synonyms and full-match ranking."""
    q = re.sub(r'["()\\]+', " ", (query_text or "").strip())
    q = re.sub(r"\s+", " ", q).strip()
    if len(q) < 2 or col is None:
        return {
            "token": token,
            "query": (query_text or "").strip(),
            "total_notes": 0,
            "browser_query": "",
            "topics": [],
            "subtags": [],
            "cards": [],
        }

    words = [w for w in q.split(" ") if w]
    expanded = expand_query_terms(words)
    deck_clause = (
        f" {escape_anki_deck(deck_filter)}"
        if (deck_filter and deck_filter not in ("ALL", "auto"))
        else ""
    )

    # Build clean per-word OR clauses combining exact word, tag wildcard stem, and top medical synonyms
    per_word_clauses: list[str] = []
    for exact, stem, syns in expanded:
        alts: list[str] = [exact]
        esc_stem = escape_anki_wildcard(stem)
        if esc_stem:
            alts.append(f"tag:*{esc_stem}*")
        # Include up to 6 priority-ordered medical synonyms (canonical roots first)
        extra_syns = [s for s in syns if s != exact and s != stem and len(s) >= 3][:6]
        for s in extra_syns:
            alts.append(s)
            esc_s = escape_anki_wildcard(s)
            if esc_s:
                alts.append(f"tag:*{esc_s}*")
        per_word_clauses.append(f"({' OR '.join(dict.fromkeys(alts))})")

    browser_query = f"{' '.join(per_word_clauses)}{deck_clause}"

    try:
        nids = list(col.find_notes(browser_query))
    except Exception:
        # Fallback to plain query if Anki rejects any token
        fallback_q = f"{q}{deck_clause}"
        try:
            nids = list(col.find_notes(fallback_q))
            browser_query = fallback_q
        except Exception:
            nids = []

    if not nids:
        return {
            "token": token,
            "query": query_text.strip(),
            "total_notes": 0,
            "browser_query": browser_query,
            "topics": [],
            "subtags": [],
            "cards": [],
        }

    total_notes = len(nids)
    # Scan all matching notes up to 5000 (chunked SQLite IN queries take <30ms) so results aren't arbitrarily cut at 200
    scan_nids = nids[:5000]
    notes_rows: list[tuple[int, str, str]] = []
    cards_by_nid: dict[int, list[tuple[int, int, int, int, int]]] = collections.defaultdict(list)
    for i in range(0, len(scan_nids), 500):
        chunk = scan_nids[i : i + 500]
        ph = ",".join("?" for _ in chunk)
        for nid, tags_str, flds in col.db.all(f"SELECT id, tags, flds FROM notes WHERE id IN ({ph})", *chunk):
            notes_rows.append((int(nid), tags_str or "", flds or ""))
        for cid, nid, did, queue, ivl, lapses in col.db.all(
            f"SELECT id, nid, CASE WHEN odid != 0 THEN odid ELSE did END, {deck_session.HOME_QUEUE_SQL}, ivl, lapses FROM cards WHERE nid IN ({ph})",
            *chunk,
        ):
            cards_by_nid[int(nid)].append((int(cid), int(did), int(queue), int(ivl), int(lapses)))

    decks_map = {d.id: d.name.replace("\x1f", "::").strip() for d in col.decks.all_names_and_ids()}

    node_hits: collections.Counter[str] = collections.Counter()
    node_score: dict[str, float] = collections.defaultdict(float)
    node_susp: collections.Counter[str] = collections.Counter()
    subtag_hits: dict[str, list[float]] = {}  # full_tag -> [hits, susp, relevance_score]
    subtag_meta: dict[str, tuple[str, str, str | None]] = {}
    ranked_cards: list[tuple[float, int, str, str, str | None]] = []
    q_low = q.lower()
    loaded = loaded_node_ids

    for nid, tags_str, flds in notes_rows:
        tags = [t for t in tags_str.split() if t]
        ncards = cards_by_nid.get(nid, [])
        if not ncards:
            continue
        first_cid, first_did, first_q, first_ivl, _lapses = ncards[0]
        dname = decks_map.get(first_did, "")
        has_susp = any(c[2] == -1 for c in ncards)
        any_susp_cnt = sum(1 for c in ncards if c[2] == -1)

        node_id = locate_primary_node_id(
            tags,
            dname,
            exam_scope=exam_scope,
            use_step_subjects=(taxonomy_mode == "step_subjects"),
            base_deck=deck_filter if deck_filter != "auto" else "ALL",
            taxonomy_mode=taxonomy_mode,
            tag_strip_root=tag_strip_root,
        )

        # Evaluate relevance of tags & front snippet for ranking
        best_tag_rel = 0.0
        seen_subtags: set[str] = set()
        for t in tags:
            if is_utility_tag(t):
                continue
            tl = t.lower()
            matched_all = True
            tag_rel = 0.0
            for exact, stem, syns in expanded:
                if exact in tl:
                    tag_rel += 3.0
                elif stem in tl:
                    tag_rel += 2.2
                elif any(s in tl for s in syns):
                    tag_rel += 1.4
                else:
                    matched_all = False
                    break
            if not matched_all:
                continue
            if tag_rel > best_tag_rel:
                best_tag_rel = tag_rel
            parts = [p for p in t.split("::") if p]
            if not parts:
                continue
            leaf = clean_label(parts[-1])
            if leaf.lower() in ("extra", "notes", "misc") and len(parts) >= 2:
                leaf = f"{clean_label(parts[-2])} ({leaf})"
                trail = " › ".join(clean_label(p) for p in parts[max(0, len(parts) - 4) : -2])
            else:
                trail = " › ".join(clean_label(p) for p in parts[max(0, len(parts) - 3) : -1])
            # Boost when the leaf name itself matches
            leaf_low = leaf.lower()
            if q_low in leaf_low:
                tag_rel += 4.0
            if t not in seen_subtags:
                seen_subtags.add(t)
                st = subtag_hits.get(t)
                if st is None:
                    st = [0.0, 0.0, 0.0]
                    subtag_hits[t] = st
                    subtag_meta[t] = (leaf, trail, node_id if (loaded is None or node_id in loaded) else None)
                st[0] += 1.0
                st[1] += float(any_susp_cnt)
                st[2] = max(st[2], tag_rel)

        snip = _clean_card_snippet(flds)
        snip_low = snip.lower()
        card_rel = best_tag_rel
        if q_low in snip_low:
            card_rel += 6.0
        else:
            for exact, stem, syns in expanded:
                if exact in snip_low:
                    card_rel += 2.5
                elif stem in snip_low:
                    card_rel += 1.8
                elif any(s in snip_low for s in syns):
                    card_rel += 1.0

        if node_id and (loaded is None or node_id in loaded):
            node_hits[node_id] += 1
            node_score[node_id] += max(1.0, card_rel)
            node_susp[node_id] += any_susp_cnt

        if snip:
            state_name = "suspended" if has_susp and all(c[2] == -1 for c in ncards) else _card_state_label(first_q, first_ivl)
            ranked_cards.append((
                card_rel,
                first_cid,
                snip,
                state_name,
                node_id if (loaded is None or node_id in loaded) else None,
            ))

    # Rank topics by weighted relevance + log hit volume so specific exact topics surface alongside large ones
    ranked_topics = sorted(
        node_hits.keys(),
        key=lambda nid_key: (
            -(node_score[nid_key] / max(1.0, math.sqrt(node_hits[nid_key])) * (1.0 + 0.35 * math.log1p(node_hits[nid_key]))),
            -node_hits[nid_key],
            nid_key,
        ),
    )
    topics_out = [
        {"id": nid_key, "hits": node_hits[nid_key], "suspended": node_susp[nid_key]}
        for nid_key in ranked_topics[:16]
    ]

    subtags_out = []
    for full_t, (hits_f, susp_f, rel) in sorted(
        subtag_hits.items(),
        key=lambda kv: (-(kv[1][2] * (1.0 + 0.3 * math.log1p(kv[1][0]))), -kv[1][0], kv[0]),
    ):
        leaf, trail, parent_node_id = subtag_meta[full_t]
        subtags_out.append({
            "label": leaf,
            "trail": trail,
            "hits": int(hits_f),
            "suspended": int(susp_f),
            "node_id": parent_node_id,
            "query": f"{escape_anki_tag(full_t)}{deck_clause}",
        })
        if len(subtags_out) >= 12:
            break

    ranked_cards.sort(key=lambda x: (-x[0], x[1]))
    cards_out = [
        {
            "cid": cid,
            "text": snip,
            "state": state_name,
            "node_id": parent_nid,
            "query": f"cid:{cid}",
        }
        for _rel, cid, snip, state_name, parent_nid in ranked_cards[:12]
    ]

    return {
        "token": token,
        "query": query_text.strip(),
        "total_notes": total_notes,
        "browser_query": browser_query,
        "topics": topics_out,
        "subtags": subtags_out,
        "cards": cards_out,
    }


def _col_cache_key(mw: Any, col: Any, deck_filter: str, exam_scope: str) -> tuple[str, int, int, int, int, str, str]:
    profile = ""
    try:
        profile = mw.pm.name or ""
    except Exception:
        profile = ""
    try:
        mod = int(col.mod or 0)
    except Exception:
        mod = 0
    try:
        susp = int(col.db.scalar("SELECT COUNT(*) FROM cards WHERE queue = -1") or 0)
    except Exception:
        susp = 0
    try:
        max_rev = int(col.db.scalar("SELECT MAX(id) FROM revlog") or 0)
    except Exception:
        max_rev = 0
    try:
        today = int(getattr(col.sched, "today", 0) or 0)
    except Exception:
        today = 0
    return (profile, mod, susp, max_rev, today, deck_filter, exam_scope)


def _deck_matches_filter(dname: str, deck_filter: str) -> bool:
    if not deck_filter or deck_filter in ("ALL", "auto"):
        return True
    norm = (dname or "").replace("\x1f", "::").strip()
    return norm == deck_filter or norm.startswith(deck_filter + "::")


def _load_config(mw: Any) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "deck_filter": "auto",
        "exam_scope": "all",
        "view_mode": "grid",
        "theme": "auto",
        "palette": "anki",
        "deck_mode": "practice",
        "map_hint_seen": False,
        "window_width": 1340,
        "window_height": 860,
    }
    try:
        cfg = mw.addonManager.getConfig(_ADDON_PKG) or {}
    except Exception:
        cfg = {}
    merged = dict(defaults)
    for k in defaults:
        if k in cfg:
            merged[k] = cfg[k]
    # Migrate legacy configs cleanly
    if "palette" not in cfg and cfg.get("colorblind_mode"):
        merged["palette"] = "colorblind"
    elif merged["palette"] == "default":
        merged["palette"] = "anki"
    for k in ("window_width", "window_height"):
        try:
            merged[k] = int(merged[k])
        except (TypeError, ValueError):
            merged[k] = defaults[k]
    if str(merged["palette"]) not in _VALID_PALETTES:
        merged["palette"] = "anki"
    if str(merged["theme"]) not in _VALID_THEMES:
        merged["theme"] = "auto"
    if str(merged["deck_mode"]) not in deck_session.MODES:
        merged["deck_mode"] = "practice"
    return merged


def _save_config(mw: Any, updates: dict[str, Any]) -> None:
    try:
        cfg = _load_config(mw)
        cfg.update(updates)
        mw.addonManager.writeConfig(_ADDON_PKG, cfg)
    except Exception:
        pass


def create_atlas_window(mw: Any) -> Any:
    """Create and return an AtlasWindow bound to Anki's main window."""
    import aqt
    from aqt import gui_hooks
    from aqt.operations import CollectionOp, QueryOp
    from aqt.qt import QDialog, QEvent, Qt, QVBoxLayout
    from aqt.theme import theme_manager
    from aqt.utils import tooltip
    from aqt.webview import AnkiWebView

    class AtlasWindow(QDialog):
        """Standalone, non-modal knowledge map window."""

        def __init__(self, main_win: Any) -> None:
            super().__init__(main_win, Qt.WindowType.Window)
            self._mw = main_win
            self._cfg = _load_config(main_win)
            self._deck_filter = str(self._cfg.get("deck_filter") or "auto")
            self._exam_scope = str(self._cfg.get("exam_scope") or "all")
            self._loading_token = 0
            self._inspect_token = 0
            self._search_token = 0
            self._web_ready = False
            self._pending_payload: dict[str, Any] | None = None
            self._pending_error = ""
            self._pending_locate_id: str | None = None
            self._loaded_node_ids: set[str] = set()
            self._use_step_subjects: bool = True
            self._taxonomy_mode: str = "step_subjects"
            self._tag_strip_root: str = ""
            self._shown_key: Any = None  # cache key of the map on screen
            self._building_key: Any = None
            self._closed = False

            self.setWindowTitle("Anki Atlas")
            # On a MacBook with a camera notch, Qt reserves the notch's height when the window opens tall, then
            # keeps that empty strip at the top until the next resize. This window never sits under the notch.
            self.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
            self.setMinimumSize(880, 580)
            self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            w = max(880, int(self._cfg.get("window_width", 1340)))
            h = max(580, int(self._cfg.get("window_height", 860)))
            room = main_win.screen().availableGeometry()  # wider than the screen, it comes back from full screen cut off
            self.resize(min(w, room.width()), min(h, room.height()))

            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)

            self.web = AnkiWebView(parent=self, title="Anki Atlas")
            self.web.set_bridge_command(self._on_bridge_cmd, self)
            layout.addWidget(self.web)

            head_html, body_html = build_page_parts()
            self.web.stdHtml(
                body=body_html,
                js=[],
                head=head_html,
                context=self,
                default_css=False,
            )
            # Start background graph build immediately; delivery waits cleanly for atlas:ready
            self._load_graph(self._deck_filter, self._exam_scope)
            gui_hooks.operation_did_execute.append(self._on_operation)

        def _on_operation(self, _changes: Any, _handler: Any) -> None:
            """Undo works from this window too (End, then Cmd+Z), so the deck line has to follow."""
            if self.isActiveWindow():
                self._push_deck()

        def reload_current(self) -> None:
            """Refresh the theme and, only if the collection changed, the map. Never loses the user's place."""
            if not self._web_ready:
                return
            self._push_prefs()
            self._refresh_if_changed()

        def event(self, event: Any) -> bool:
            if event.type() == QEvent.Type.WindowActivate and self._web_ready:
                self._refresh_if_changed()
            return bool(super().event(event))

        def _refresh_if_changed(self) -> None:
            """Studied or unsuspended cards elsewhere? Rebuild quietly in the background."""
            col = getattr(self._mw, "col", None)
            if col is None:
                return
            if self._finish_deck_if_done():
                return  # comes back here once the deck is put away
            self._push_deck()
            key = _col_cache_key(self._mw, col, self._deck_filter, self._exam_scope)
            if key not in (self._shown_key, self._building_key):
                self._load_graph(self._deck_filter, self._exam_scope, quiet=True)

        # --- Study / Practice deck ---
        def _push_deck(self) -> None:
            col = getattr(self._mw, "col", None)
            if col is None or not self._web_ready:
                return
            try:
                status = deck_session.deck_status(col)
            except Exception:
                status = None
            self._js(f"window.atlasSetDeck({json.dumps(status)});")

        def _js(self, code: str) -> None:
            """Run code in the page, unless the window was closed in the meantime."""
            if not self._web_ready:
                return
            try:
                self.web.eval(code)
            except RuntimeError:
                pass

        def _finish_deck_if_done(self) -> bool:
            col = getattr(self._mw, "col", None)
            if col is None or self._mw.state == "review":
                return False
            try:
                if not deck_session.is_finished(col):
                    return False
            except Exception:  # the collection is closed for a moment during a full sync
                return False
            self._end_deck()
            return True

        def _go_study(self, did: int) -> None:
            col = getattr(self._mw, "col", None)
            if col is None:
                return
            col.decks.select(did)
            deck_session.show_hidden_siblings(col)
            # Straight to the card, like Anki's own Study Now. Going through the deck page first would let that page,
            # which Anki draws a moment later, land on top of the card.
            col.startTimebox()
            self._mw.moveToState("review")
            if self._mw.isMinimized():
                self._mw.showNormal()
            self._mw.raise_()
            self._mw.activateWindow()

        def _start_deck(self, data: dict[str, Any]) -> None:
            query = str(data.get("query") or "").strip()
            mode = str(data.get("mode") or "practice")
            if getattr(self._mw, "col", None) is None or not query:
                return
            try:
                limit = int(data.get("limit") or 0) or None
            except (TypeError, ValueError):
                limit = None

            def op(col: Any) -> Any:
                return deck_session.start_deck(
                    col,
                    title=str(data.get("title") or ""),
                    query=query,
                    mode=mode,
                    scope=str(data.get("scope") or "all"),
                    include_suspended=bool(data.get("suspended")),
                    high_yield=bool(data.get("high_yield")),
                    limit=limit,
                    node_id=str(data.get("node_id") or ""),
                )

            def done(res: Any) -> None:
                self._push_deck()
                # Once Anki has announced the change; a review opened before that shows its first card twice
                self._mw.progress.single_shot(0, lambda: opened(res))

            def opened(res: Any) -> None:
                self._go_study(res.did)
                counts = "Your answers count." if res.mode == "study" else "Your due dates won't change."
                label = "Study" if res.mode == "study" else "Practice"
                tooltip(f"{label}: {res.count:,} {'card' if res.count == 1 else 'cards'}. {counts}", parent=self._mw)

            def failed(err: Exception) -> None:
                msg = str(err) if isinstance(err, deck_session.NothingToStudy) else f"Could not make the deck: {err}"
                self._js(f"window.atlasToast({json.dumps(msg)});")

            CollectionOp(self._mw, op).success(done).failure(failed).run_in_background()

        def _end_deck(self) -> None:
            col = getattr(self._mw, "col", None)
            if col is None:
                return
            # Only leave Anki's screen if it is showing this deck; a review of another deck goes on.
            status = deck_session.deck_status(col)
            inside = status is not None and int(col.decks.selected()) == status["did"]

            def done(res: Any) -> None:
                self._push_deck()
                if inside and self._mw.state in ("overview", "review"):
                    self._mw.moveToState("deckBrowser")
                parts = []
                if res.returned:
                    parts.append(f"{res.returned:,} back in their own deck")
                if res.resuspended:
                    parts.append(f"{res.resuspended:,} suspended again")
                msg = f"{res.title or 'Atlas deck'} {'ended' if res.returned else 'finished'}" + (f": {', '.join(parts)}." if parts else ".")
                self._js(f"window.atlasToast({json.dumps(msg)});")
                self._refresh_if_changed()

            def failed(err: Exception) -> None:
                self._js(f"window.atlasToast({json.dumps(f'Could not end the deck: {err}')});")

            CollectionOp(self._mw, deck_session.end_deck).success(done).failure(failed).run_in_background()

        def _push_prefs(self) -> None:
            pal = str(self._cfg.get("palette") or "anki")
            thm = str(self._cfg.get("theme") or "auto")
            prefs = {
                "night_mode": bool(theme_manager.night_mode),
                "theme": thm if thm in _VALID_THEMES else "auto",
                "view_mode": str(self._cfg.get("view_mode") or "grid"),
                "palette": pal if pal in _VALID_PALETTES else "anki",
                "colorblind_mode": pal == "colorblind",
                "deck_filter": self._deck_filter,
                "exam_scope": self._exam_scope,
                "deck_mode": str(self._cfg.get("deck_mode") or "practice"),
                "map_hint_seen": bool(self._cfg.get("map_hint_seen")),
            }
            self.web.eval(f"window.atlasInitPrefs({json.dumps(prefs)});")

        def locate_card(self, card: Any) -> None:
            """Locate a card's topic in Atlas, widening deck/exam filters if needed."""
            col = getattr(self._mw, "col", None)
            if col is None or card is None:
                return
            try:
                note = card.note()
                tags = list(note.tags)
                home_did = getattr(card, "odid", 0) or card.did
                dname = col.decks.name(home_did)
            except Exception:
                return

            in_current_deck = _deck_matches_filter(dname, self._deck_filter)
            node_id = locate_primary_node_id(
                tags,
                dname,
                exam_scope=self._exam_scope,
                use_step_subjects=self._use_step_subjects,
                base_deck=self._deck_filter,
                taxonomy_mode=self._taxonomy_mode,
                tag_strip_root=self._tag_strip_root,
            )
            if in_current_deck and node_id and node_id in self._loaded_node_ids:
                self._pending_locate_id = None
                if self._web_ready:
                    self.web.eval(f"window.atlasLocateNode({json.dumps(node_id)});")
                else:
                    self._pending_locate_id = node_id
                return

            is_step_card = any(
                "::" in t
                and (
                    (t.split("::", 2)[0] in ("#AK_Step1_v12", "#AK_Step1_v11") and t.split("::", 2)[1] == "#FirstAid")
                    or (t.split("::", 2)[0] in ("#AK_Step2_v12", "#AK_Step2_v11", "#AK_Step3_v12") and t.split("::", 2)[1] == "#Subjects")
                )
                for t in tags
            )
            fallback_mode = (
                "step_subjects"
                if is_step_card
                else (self._taxonomy_mode if self._taxonomy_mode == "generic_tags" else "decks")
            )
            fallback_id = locate_primary_node_id(
                tags,
                dname,
                exam_scope="all",
                use_step_subjects=is_step_card,
                base_deck="ALL",
                taxonomy_mode=fallback_mode,
                tag_strip_root=self._tag_strip_root,
            )
            if not fallback_id:
                if self._web_ready:
                    self.web.eval('window.atlasToast("This card has no matching topic in Atlas.");')
                return
            self._pending_locate_id = fallback_id
            if in_current_deck and self._loaded_node_ids and fallback_id in self._loaded_node_ids and self._web_ready:
                self.web.eval(f"window.atlasLocateNode({json.dumps(fallback_id)});")
                self._pending_locate_id = None
            else:
                target_deck = self._deck_filter if in_current_deck else "ALL"
                self._load_graph(target_deck, "all")

        def _deliver_payload(self, payload: dict[str, Any]) -> None:
            summary = payload.get("summary") or {}
            self._loaded_node_ids = {n["id"] for n in payload.get("nodes", ())}
            self._use_step_subjects = bool(summary.get("use_step_subjects", True))
            self._taxonomy_mode = str(summary.get("taxonomy_mode") or ("step_subjects" if self._use_step_subjects else "decks"))
            self._tag_strip_root = str(summary.get("tag_strip_root") or "")
            if not self._web_ready:
                self._pending_payload = payload
                return
            self._pending_payload = None
            encoded = json.dumps(payload, separators=(",", ":"))
            self.web.eval(f"window.atlasReceiveGraph({encoded});")
            if self._pending_locate_id:
                loc = self._pending_locate_id
                self._pending_locate_id = None
                self.web.eval(f"window.atlasLocateNode({json.dumps(loc)});")

        def _load_graph(self, deck_filter: str, exam_scope: str, force: bool = False, quiet: bool = False) -> None:
            col = getattr(self._mw, "col", None)
            if col is None:
                if self._web_ready:
                    self.web.eval('window.atlasShowError("Open an Anki profile to load Anki Atlas.");')
                return

            self._deck_filter = deck_filter or "auto"
            self._exam_scope = exam_scope if exam_scope in ("all", "step1", "step2") else "all"
            key = _col_cache_key(self._mw, col, self._deck_filter, self._exam_scope)
            if key == self._building_key and not force:  # that very map is already on its way
                if self._web_ready and not quiet:
                    self.web.eval("window.atlasSetLoading(true);")
                return
            # A newer request always cancels a build still running, even when its map is already saved
            self._loading_token += 1
            token = self._loading_token
            if not force and key in _GRAPH_CACHE:
                self._shown_key, self._building_key = key, None
                self._deliver_payload(_GRAPH_CACHE[key])
                return

            self._building_key = key
            if self._web_ready and not quiet:
                self.web.eval("window.atlasSetLoading(true);")

            req_deck = self._deck_filter
            req_exam = self._exam_scope

            def _on_success(payload: dict[str, Any]) -> None:
                if token != self._loading_token:
                    return
                self._deck_filter = payload.get("deck_filter", self._deck_filter)
                self._exam_scope = payload.get("exam_scope", self._exam_scope)
                # Saved under the collection state it was read from, so later changes are still noticed
                shown = key[:5] + (self._deck_filter, self._exam_scope)
                _cache_store(key, payload)
                _cache_store(shown, payload)
                self._shown_key, self._building_key = shown, None
                self._deliver_payload(payload)

            def _on_failure(err: Exception) -> None:
                if token != self._loading_token:
                    return
                self._building_key = None
                if not self._web_ready:
                    self._pending_error = str(err)
                elif not quiet:
                    self.web.eval(f"window.atlasShowError({json.dumps(str(err))});")

            def _on_read(rows: dict[str, Any]) -> None:
                if token != self._loading_token:
                    return

                def _draw(_c: Any) -> dict[str, Any]:
                    with _DRAWING:
                        if token != self._loading_token:  # a newer request came in while this one waited
                            return {}
                        return build_graph(**rows, deck_filter=req_deck, exam_scope=req_exam)

                # The slow part doesn't need the collection, so answers and decks don't have to wait for it
                QueryOp(parent=self._mw, op=_draw, success=_on_success).failure(
                    _on_failure
                ).without_collection().run_in_background()

            QueryOp(parent=self._mw, op=read_col, success=_on_read).failure(_on_failure).run_in_background()

        def _on_bridge_cmd(self, cmd: str) -> Any:
            if cmd == "atlas:ready":
                self._web_ready = True
                self._push_prefs()
                self._push_deck()
                if self._pending_payload is not None:
                    self._deliver_payload(self._pending_payload)
                elif self._pending_error:
                    self._js(f"window.atlasShowError({json.dumps(self._pending_error)});")
            elif cmd.startswith("atlas:filter:"):
                raw = cmd.split(":", 2)[2]
                try:
                    data = json.loads(raw)
                except Exception:
                    return
                df = str(data.get("deck_filter") or self._deck_filter)
                ex = str(data.get("exam_scope") or self._exam_scope)
                self._cfg["deck_filter"] = df
                self._cfg["exam_scope"] = ex
                _save_config(self._mw, {"deck_filter": df, "exam_scope": ex})
                self._load_graph(df, ex)
            elif cmd == "atlas:refresh":
                clear_cache()
                self._load_graph(self._deck_filter, self._exam_scope, force=True)
            elif cmd == "atlas:more":
                self._open_more_menu()
            elif cmd.startswith("atlas:browser:"):
                query = cmd.split(":", 2)[2].strip()
                if query:
                    aqt.dialogs.open("Browser", self._mw, search=(query,))
            elif cmd.startswith("atlas:deck_start:"):
                try:
                    data = json.loads(cmd.split(":", 2)[2])
                except Exception:
                    return
                if isinstance(data, dict):
                    self._start_deck(data)
            elif cmd == "atlas:deck_end":
                self._end_deck()
            elif cmd == "atlas:deck_continue":
                col = getattr(self._mw, "col", None)
                status = deck_session.deck_status(col) if col is not None else None
                if status and status["left"]:
                    self._go_study(status["did"])
                else:
                    self._refresh_if_changed()
            elif cmd.startswith("atlas:deck_counts:"):
                try:
                    data = json.loads(cmd.split(":", 2)[2])
                except Exception:
                    return
                if getattr(self._mw, "col", None) is None:
                    return
                key, query = str(data.get("key") or ""), str(data.get("query") or "")

                def _counts_done(counts: dict[str, Any]) -> None:
                    self._js(f"window.atlasReceiveDeckCounts({json.dumps(key)}, {json.dumps(counts)});")

                QueryOp(
                    parent=self, op=lambda c: deck_session.deck_counts(c, query), success=_counts_done
                ).failure(lambda _err: None).run_in_background()
            elif cmd.startswith("atlas:inspect_node:"):
                raw = cmd.split(":", 2)[2]
                try:
                    data = json.loads(raw)
                except Exception:
                    return
                if getattr(self._mw, "col", None) is None:
                    return
                self._inspect_token += 1
                tok = self._inspect_token
                nid_req = str(data.get("id") or "")
                q_req = str(data.get("query") or "")
                raw_req = str(data.get("raw") or "")
                qk_req = str(data.get("query_kind") or "tag")
                tax_mode = self._taxonomy_mode
                dk_filt = self._deck_filter

                def _inspect_op(c: Any) -> dict[str, Any]:
                    return inspect_node_in_col(
                        c,
                        node_id=nid_req,
                        query=q_req,
                        raw_tag=raw_req,
                        query_kind=qk_req,
                        taxonomy_mode=tax_mode,
                        deck_filter=dk_filt,
                    )

                def _inspect_done(details: dict[str, Any]) -> None:
                    if tok != self._inspect_token or not self._web_ready:
                        return
                    self.web.eval(f"window.atlasReceiveNodeDetails({json.dumps(details)});")

                def _inspect_fail(_err: Exception) -> None:
                    if tok != self._inspect_token or not self._web_ready:
                        return
                    fallback = {
                        "id": nid_req,
                        "subtags": [],
                        "gap_mode": "none",
                        "gap_sources": [],
                        "cards": [],
                        "total_notes": 0,
                    }
                    self.web.eval(f"window.atlasReceiveNodeDetails({json.dumps(fallback)});")

                QueryOp(parent=self, op=_inspect_op, success=_inspect_done).failure(_inspect_fail).run_in_background()
            elif cmd.startswith("atlas:search:"):
                raw = cmd.split(":", 2)[2]
                try:
                    data = json.loads(raw)
                except Exception:
                    return
                if getattr(self._mw, "col", None) is None:
                    return
                self._search_token += 1
                s_tok = self._search_token
                req_tok = int(data.get("token") or 0)
                q_text = str(data.get("query") or "")
                dk_filt = self._deck_filter
                ex_scope = self._exam_scope
                tax_mode = self._taxonomy_mode
                strip_root = self._tag_strip_root
                loaded_ids = set(self._loaded_node_ids)

                def _search_op(c: Any) -> dict[str, Any]:
                    return search_collection_for_atlas(
                        c,
                        query_text=q_text,
                        deck_filter=dk_filt,
                        exam_scope=ex_scope,
                        taxonomy_mode=tax_mode,
                        tag_strip_root=strip_root,
                        loaded_node_ids=loaded_ids,
                        token=req_tok,
                    )

                def _search_done(res: dict[str, Any]) -> None:
                    if s_tok != self._search_token or not self._web_ready:
                        return
                    self.web.eval(f"window.atlasReceiveSearchResults({json.dumps(res)});")

                def _search_fail(_err: Exception) -> None:
                    if s_tok != self._search_token or not self._web_ready:
                        return
                    fallback = {
                        "token": req_tok,
                        "query": q_text.strip(),
                        "total_notes": 0,
                        "browser_query": "",
                        "topics": [],
                        "subtags": [],
                        "cards": [],
                    }
                    self.web.eval(f"window.atlasReceiveSearchResults({json.dumps(fallback)});")

                QueryOp(parent=self, op=_search_op, success=_search_done).failure(_search_fail).run_in_background()
            elif cmd.startswith("atlas:prefs:"):
                raw = cmd.split(":", 2)[2]
                try:
                    data = json.loads(raw)
                except Exception:
                    return
                allowed: dict[str, Any] = {}
                if "palette" in data and data["palette"] in _VALID_PALETTES:
                    allowed["palette"] = data["palette"]
                elif "colorblind_mode" in data:
                    allowed["palette"] = "colorblind" if bool(data["colorblind_mode"]) else "anki"
                if "theme" in data and data["theme"] in _VALID_THEMES:
                    allowed["theme"] = data["theme"]
                if "deck_mode" in data and data["deck_mode"] in deck_session.MODES:
                    allowed["deck_mode"] = data["deck_mode"]
                if "map_hint_seen" in data:
                    allowed["map_hint_seen"] = bool(data["map_hint_seen"])
                if "view_mode" in data and data["view_mode"] in ("grid", "2d", "3d"):
                    allowed["view_mode"] = data["view_mode"]
                if "deck_filter" in data and isinstance(data["deck_filter"], str):
                    allowed["deck_filter"] = data["deck_filter"]
                if "exam_scope" in data and data["exam_scope"] in ("all", "step1", "step2"):
                    allowed["exam_scope"] = data["exam_scope"]
                if allowed:
                    self._cfg.update(allowed)
                    _save_config(self._mw, allowed)

        def _open_more_menu(self) -> None:
            from aqt.qt import QCursor, QMenu
            from aqt.utils import openLink

            menu = QMenu(self)
            for name, url, desc in OTHER_ADDONS:
                menu.addAction(f"{name} — {desc}").triggered.connect(lambda _=False, u=url: openLink(u))
            menu.addSeparator()
            menu.addAction("Support / Donate (Ko-fi)…").triggered.connect(lambda _=False: openLink(DONATE_URL))
            menu.exec(QCursor.pos())

        def _put_away(self) -> None:
            """Runs once, however the window closes. Esc goes through done() and never reaches closeEvent()."""
            if self._closed:
                return
            self._closed = True
            _save_config(
                self._mw,
                {
                    "window_width": int(self.width()),
                    "window_height": int(self.height()),
                },
            )
            self._web_ready = False
            gui_hooks.operation_did_execute.remove(self._on_operation)
            self.web.cleanup()

        def closeEvent(self, event: Any) -> None:
            self._put_away()
            super().closeEvent(event)

        def done(self, result: int) -> None:
            self._put_away()
            super().done(result)

    return AtlasWindow(mw)
