"""Study / Practice decks: one Atlas filtered deck at a time, built from a topic.

- Study: answers count, due dates change (rescheduling filtered deck).
- Practice: answers never change a due date (non-rescheduling filtered deck).

Suspended cards can be borrowed for a deck. When the deck ends, the ones the user really studied stay
active and the rest are suspended again. The borrowed list lives in the collection, so it survives a
restart and syncs. Every action here is a single undo step.

No aqt imports: everything works on a plain Anki collection.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Iterable

from .taxonomy import is_high_yield_note

SESSION_KEY = "ankiAtlasDeck"
MODES = ("study", "practice")
SCOPES = ("all", "due", "new")
MAX_CARDS = 9999
# Decks put back on this computer: deck id -> when. Kept in the Anki profile (see __init__), which never syncs.
ended_here: dict[int, int] = {}
# Suspended cards lent to a Practice deck that ended here: deck id -> {"cards", "started", "ended"}. Kept the same way.
lent_here: dict[int, dict[str, Any]] = {}
_LENT_DAYS = 14
_DECK_PREFIXES = ("Atlas Study — ", "Atlas Practice — ")
START_LABELS = {"study": "Atlas Study", "practice": "Atlas Practice"}  # as shown after Undo in Anki's Edit menu
END_LABEL = "End Atlas Deck"

# Filtered deck orders (anki.decks FilteredDeckConfig order)
_ORDER_DUE = 6
_ORDER_WEAKEST = 8  # ascending retrievability; meaningful only with FSRS

# A card's queue as it would be in its home deck. Cards inside a filtered deck, and buried cards, carry a
# temporary queue that would make unseen cards look studied.
HOME_QUEUE_SQL = (
    "CASE WHEN queue = -1 THEN -1 "
    "WHEN odid != 0 OR queue < -1 THEN (CASE type WHEN 0 THEN 0 WHEN 2 THEN 2 ELSE 1 END) "
    "ELSE queue END"
)


@dataclass
class Pick:
    """Cards of a topic, sorted into what a deck could use."""

    cards: list[tuple[int, str, bool, bool, float]] = field(default_factory=list)  # cid, kind, suspended, hy, order
    buried: int = 0
    held: int = 0  # inside a filtered deck that is not ours


@dataclass
class DeckResult:
    """Outcome of an operation. ``changes`` is what Anki's CollectionOp needs to refresh its windows."""

    changes: Any
    did: int = 0
    count: int = 0
    borrowed: int = 0
    returned: int = 0
    resuspended: int = 0
    title: str = ""
    mode: str = "practice"


class NothingToStudy(Exception):
    """No card fits the request. The message says why, in plain words."""


def _chunks(items: list[int], size: int = 800) -> Iterable[list[int]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _atlas_decks(col: Any) -> dict[int, dict[str, Any]]:
    """Every open Atlas deck -> the note Atlas left on it, so a renamed or moved deck is still found."""
    return {
        int(d["id"]): d.get(SESSION_KEY) or {}
        for d in col.decks.all()
        if d.get("dyn") and (d.get(SESSION_KEY) or d["name"].startswith(_DECK_PREFIXES))
    }


def _atlas_deck_ids(col: Any) -> list[int]:
    return list(_atlas_decks(col))


def _sessions(col: Any) -> list[dict[str, Any]]:
    """What is lent out, oldest first. A sync keeps only one computer's settings but merges decks one by one,
    so the note on the deck is the truth. The copy in the settings is for a deck deleted in Anki itself."""
    out = [n for n in _atlas_decks(col).values() if n.get("did")]
    raw = col.get_config(SESSION_KEY, None)
    if isinstance(raw, dict) and raw.get("did") and all(int(raw["did"]) != int(n["did"]) for n in out):
        out.append(raw)
    return sorted(out, key=lambda n: int(n.get("started") or 0))


def due_card_ids(col: Any, query: str = "") -> set[int]:
    """Cards due today, counting cards inside filtered decks by their real due date."""
    base = f"({query}) " if query else ""
    due = {int(c) for c in col.find_cards(f"{base}is:due -deck:filtered")}
    inside = [int(c) for c in col.find_cards(f"{base}deck:filtered -is:suspended -is:new")]
    today = int(col.sched.today)
    soon = int(time.time()) + int(col.get_config("collapseTime", 1200))  # learning steps are clock times
    for part in _chunks(inside):
        marks = ",".join("?" * len(part))
        due.update(
            int(c)
            for c in col.db.list(
                f"SELECT id FROM cards WHERE id IN ({marks}) AND (odue <= ? "
                "OR (type IN (1, 3) AND odue BETWEEN 1000000000 AND ?))",
                *part,
                today,
                soon,
            )
        )
    return due


def _really_answered(col: Any, session: dict[str, Any], cids: list[int]) -> set[int]:
    """Borrowed cards with an answer that counted since the deck was made (Practice answers never do)."""
    since = int(session.get("started") or 0)
    done: set[int] = set()
    for part in _chunks(cids):
        marks = ",".join("?" * len(part))
        done.update(
            int(c)
            for c in col.db.list(
                f"SELECT DISTINCT cid FROM revlog WHERE cid IN ({marks}) AND id >= ? "
                "AND ease BETWEEN 1 AND 4 AND (type IN (0, 1, 2) OR (type = 3 AND factor != 0))",
                *part,
                since,
            )
        )
    return done


def get_session(col: Any) -> dict[str, Any] | None:
    sessions = _sessions(col)
    return sessions[-1] if sessions else None


def _unfinished_borrowed(col: Any) -> list[int]:
    out: set[int] = set()
    still_open = _atlas_deck_ids(col)
    for session in _sessions(col):
        borrowed = [int(c) for c in session.get("borrowed") or []]
        ended = ended_here.get(int(session["did"]))
        if ended and int(session["did"]) not in still_open:
            # Already put back here; a sync returned the old note. Only cards answered elsewhere since are still out.
            later = {int(c) for c in col.db.list("SELECT DISTINCT cid FROM revlog WHERE id >= ?", ended)}
            borrowed = [c for c in borrowed if c in later]
        out |= set(borrowed) - _really_answered(col, session, borrowed)
    return sorted(out)


def _hidden_by_practice(col: Any) -> list[int]:
    """Cards Anki buried until tomorrow because another card of the same note was answered in Practice."""
    starts = [int(s.get("started") or 0) for s in _sessions(col) if s.get("mode") == "practice"]
    if not starts:
        return []
    since = min(starts)
    return [
        int(c)
        for c in col.db.list(
            "SELECT id FROM cards WHERE queue = -2 AND mod >= ? AND nid IN (SELECT c.nid FROM revlog r "
            "JOIN cards c ON c.id = r.cid WHERE r.id >= ? AND r.type = 3 AND r.factor = 0)",
            since // 1000,
            since,
        )
    ]


def pick_cards(col: Any, query: str) -> Pick:
    """Sort a topic's cards as if the open Atlas deck had already been put back."""
    pick = Pick()
    q = (query or "").strip()
    if not q:
        return pick
    cids = [int(c) for c in col.find_cards(f"({q})")]
    ours = set(_atlas_deck_ids(col))
    lent = set(_unfinished_borrowed(col))
    hidden = set(_hidden_by_practice(col))
    today = int(col.sched.today)
    due_now = due_card_ids(col, q)
    for part in _chunks(cids):
        marks = ",".join("?" * len(part))
        for cid, ctype, queue, due, odue, odid, did, ivl, tags in col.db.all(
            "SELECT c.id, c.type, c.queue, c.due, c.odue, c.odid, c.did, c.ivl, n.tags "
            f"FROM cards c JOIN notes n ON n.id = c.nid WHERE c.id IN ({marks})",
            *part,
        ):
            suspended = queue == -1 or cid in lent
            if odid and did not in ours:
                pick.held += 1
                continue
            if queue in (-2, -3) and not suspended and cid not in hidden:
                pick.buried += 1
                continue
            home_due = odue if odid else due
            if ctype == 0:
                kind, order = "new", float(home_due)
            elif cid in due_now or (suspended and ctype == 2 and home_due <= today):
                kind = "due"
                order = -1e9 if ctype != 2 else -(today - home_due) / max(1, ivl)
            else:
                # Not due yet: the further through its interval, the closer to being forgotten
                kind, order = "later", (home_due - today) / max(1, ivl) if ctype == 2 else 0.0
            pick.cards.append((int(cid), kind, suspended, is_high_yield_note((tags or "").split()), order))
    return pick


def deck_counts(col: Any, query: str) -> dict[str, Any]:
    """Numbers for the Study / Practice menu: ``kind`` -> [active, active hy, suspended, suspended hy]."""
    pick = pick_cards(col, query)
    out: dict[str, Any] = {k: [0, 0, 0, 0] for k in ("due", "new", "later")}
    for _cid, kind, suspended, hy, _order in pick.cards:
        slot = 2 if suspended else 0
        out[kind][slot] += 1
        if hy:
            out[kind][slot + 1] += 1
    out["buried"] = pick.buried
    out["held"] = pick.held
    return out


def _why_empty(pick: Pick, scope: str, include_suspended: bool, high_yield: bool) -> str:
    if not include_suspended and any(c[2] for c in pick.cards) and not any(not c[2] for c in pick.cards):
        return "Every card here is suspended. Tick “Include suspended” to use them."
    if pick.cards:
        what = {"due": "due ", "new": "new "}.get(scope, "")
        extra = "high-yield " if high_yield else ""
        return f"No {extra}{what}cards in this topic right now."
    if pick.held:
        return "These cards are in another filtered deck. Empty that deck in Anki first."
    if pick.buried:
        return "These cards are buried until tomorrow."
    return "No cards found for this topic."


def choose_cards(
    pick: Pick,
    scope: str = "all",
    include_suspended: bool = False,
    high_yield: bool = False,
    limit: int | None = None,
) -> tuple[list[int], list[int], list[int]]:
    """Return (due card ids, other card ids, suspended ids among them): due first, then new, then the rest."""
    kinds = {"due": ("due",), "new": ("new",)}.get(scope, ("due", "new", "later"))
    rank = {k: i for i, k in enumerate(kinds)}
    chosen = [
        c for c in pick.cards if c[1] in rank and (include_suspended or not c[2]) and (not high_yield or c[3])
    ]
    chosen.sort(key=lambda c: (rank[c[1]], c[2], c[4], c[0]))
    cap = MAX_CARDS if not limit else max(1, min(MAX_CARDS, int(limit)))
    chosen = chosen[:cap]
    return (
        [c[0] for c in chosen if c[1] == "due"],
        [c[0] for c in chosen if c[1] != "due"],
        [c[0] for c in chosen if c[2]],
    )


def clean_title(title: str) -> str:
    text = re.sub(r"\s+", " ", re.sub(r":{2,}", " - ", title or "")).strip()
    return text[:80].rstrip() or "Topic"


def _put_back(col: Any, session: dict[str, Any] | None) -> tuple[int, int]:
    """Send every Atlas deck's cards home, suspend unfinished borrowed cards again. (returned, resuspended)"""
    were_open = _sessions(col)
    unfinished = _unfinished_borrowed(col)
    hidden = _hidden_by_practice(col)
    if hidden:
        col.sched.unbury_cards(hidden)
    dids = _atlas_deck_ids(col)
    returned = 0
    if dids:
        marks = ",".join("?" * len(dids))
        returned = int(col.db.scalar(f"SELECT COUNT(*) FROM cards WHERE did IN ({marks})", *dids) or 0)
        col.decks.remove(dids)
    alive: list[int] = []
    for part in _chunks(unfinished):
        marks = ",".join("?" * len(part))
        alive += [int(c) for c in col.db.list(f"SELECT id FROM cards WHERE queue != -1 AND id IN ({marks})", *part)]
    if alive:
        col.sched.suspend_cards(alive)
    now = int(time.time() * 1000)
    for old in [did for did, lent in lent_here.items() if lent["ended"] < now - _LENT_DAYS * 86_400_000]:
        del lent_here[old]
    for s in were_open:
        if s.get("mode") == "practice" and s.get("borrowed"):
            lent_here.setdefault(
                int(s["did"]), {"cards": list(s["borrowed"]), "started": int(s.get("started") or 0), "ended": now}
            )
    if session is not None:
        ended_here.setdefault(int(session["did"]), now)  # the first End counts: a sync may bring the deck back
        col.set_config(SESSION_KEY, None, undoable=True)
    return returned, len(alive)


def _one_step(col: Any, label: str, work: Any) -> Any:
    """Run ``work`` as one undo step; if it fails, take back whatever it had already done."""
    target = col.add_custom_undo_entry(label)
    try:
        value = work()
    except Exception:
        col.merge_undo_entries(target)
        col.undo()
        raise
    return col.merge_undo_entries(target), value


def start_deck(
    col: Any,
    title: str,
    query: str,
    mode: str = "practice",
    scope: str = "all",
    include_suspended: bool = False,
    high_yield: bool = False,
    limit: int | None = None,
    node_id: str = "",
) -> DeckResult:
    """Build the Atlas deck for a topic, ending the previous one. Raises NothingToStudy when no card fits."""
    mode = mode if mode in MODES else "practice"
    scope = scope if scope in SCOPES else "all"
    ask = [query, mode, scope, bool(include_suspended), bool(high_yield), limit or 0]
    now = deck_status(col)
    if now and now["left"] and (get_session(col) or {}).get("ask") == ask:  # same request again: carry on
        from anki.collection import OpChanges

        return DeckResult(OpChanges(), did=now["did"], count=now["left"], title=now["title"], mode=mode)
    pick = pick_cards(col, query)
    due, rest, borrowed = choose_cards(pick, scope, include_suspended, high_yield, limit)
    if not due and not rest:
        raise NothingToStudy(_why_empty(pick, scope, include_suspended, high_yield))
    label = "Study" if mode == "study" else "Practice"
    name = clean_title(title)
    order = _ORDER_WEAKEST if col.get_config("fsrs", False) else _ORDER_DUE

    def work() -> int:
        _put_back(col, get_session(col))
        if borrowed:
            col.sched.unsuspend_cards(borrowed)
        deck = col.sched.get_or_create_filtered_deck(0)
        deck.name = f"Atlas {label} — {name}"
        deck.config.reschedule = mode == "study"
        del deck.config.search_terms[:]
        for cids in (due, rest):  # Anki reads two searches at most
            if cids:
                deck.config.search_terms.add(
                    search="cid:" + ",".join(map(str, cids)), limit=len(cids), order=order
                )
        did = int(col.sched.add_or_update_filtered_deck(deck).id)
        note = {
            "did": did,
            "title": name,
            "mode": mode,
            "node_id": node_id,
            "ask": ask,
            "borrowed": borrowed,
            "started": int(time.time() * 1000),
            "total": len(due) + len(rest),
        }
        made = col.decks.get(did)
        made[SESSION_KEY] = note
        col.decks.update_dict(made)
        col.set_config(SESSION_KEY, note, undoable=True)
        return did

    changes, did = _one_step(col, START_LABELS[mode], work)
    count = int(col.db.scalar("SELECT COUNT(*) FROM cards WHERE did = ?", did) or 0)
    return DeckResult(changes, did=did, count=count, borrowed=len(borrowed), title=name, mode=mode)


def end_deck(col: Any) -> DeckResult:
    """Put every card back and forget the deck."""
    session = get_session(col)
    if session is None and not _atlas_deck_ids(col):  # already ended by someone else a moment ago
        from anki.collection import OpChanges

        return DeckResult(OpChanges())
    changes, (returned, resuspended) = _one_step(col, END_LABEL, lambda: _put_back(col, session))
    info = session or {}
    return DeckResult(
        changes,
        returned=returned,
        resuspended=resuspended,
        title=str(info.get("title") or ""),
        mode=str(info.get("mode") or "practice"),
    )


def after_undo(col: Any, operation: str) -> None:
    """Undoing End (or the start that ended the deck before it) opens that deck again, so it is no longer "put back
    here". Only our own steps count: a sync clears the undo list, so they never bring back a note from a sync."""
    if operation in (END_LABEL, *START_LABELS.values()):
        for session in _sessions(col):
            ended_here.pop(int(session["did"]), None)
            lent_here.pop(int(session["did"]), None)


def before_sync(col: Any) -> None:
    """A lent card that is active before a sync was made active here, by the user: it is theirs now."""
    for lent in lent_here.values():
        kept: list[int] = []
        for part in _chunks([int(c) for c in lent["cards"]]):
            marks = ",".join("?" * len(part))
            kept += [int(c) for c in col.db.list(f"SELECT id FROM cards WHERE queue = -1 AND id IN ({marks})", *part)]
        lent["cards"] = kept


def _practised_late(col: Any) -> list[int]:
    """Lent cards that another device, not yet knowing the deck had ended, practised afterwards: a sync brings them
    back active. A card that got a real answer since is left alone."""
    out: set[int] = set()
    open_now = {int(s["did"]) for s in _sessions(col)}
    for did, lent in lent_here.items():
        if int(did) in open_now:
            continue
        cards = [int(c) for c in lent["cards"]]
        for part in _chunks(cards):
            marks = ",".join("?" * len(part))
            out.update(
                int(c)
                for c in col.db.list(
                    f"SELECT DISTINCT r.cid FROM revlog r JOIN cards c ON c.id = r.cid WHERE r.cid IN ({marks}) "
                    "AND r.id >= ? AND r.type = 3 AND r.factor = 0 AND c.queue != -1 AND c.odid = 0",
                    *part,
                    int(lent["ended"]),
                )
            )
        out -= _really_answered(col, lent, sorted(out))
    return sorted(out)


def suspend_practised_late(col: Any) -> DeckResult:
    """After a sync: suspend them again, as Practice promised."""
    cards = _practised_late(col)
    if not cards:
        from anki.collection import OpChanges

        return DeckResult(OpChanges())
    return DeckResult(col.sched.suspend_cards(cards).changes, resuspended=len(cards))


def deck_status(col: Any) -> dict[str, Any] | None:
    """The open Atlas deck for the page, or None. ``left`` is 0 once it is finished or was deleted."""
    session = get_session(col)
    if session is None:
        return None
    did = int(session["did"])
    left = int(col.db.scalar("SELECT COUNT(*) FROM cards WHERE did = ? AND queue NOT IN (-1, -3)", did) or 0)
    return {
        "did": did,
        "title": session.get("title") or "",
        "mode": session.get("mode") or "practice",
        "node_id": session.get("node_id") or "",
        "left": left,
        "total": int(session.get("total") or left),
        "borrowed": len(session.get("borrowed") or []),
    }


def show_hidden_siblings(col: Any) -> bool:
    """Anki hides the other cards of a note once one is answered. An Atlas deck means the whole topic, so when
    nothing else is left to show, bring them back. Part of the answer's own undo step."""
    status = deck_status(col)
    if status is None or int(col.decks.selected()) != status["did"]:
        return False
    if col.sched.get_queued_cards(fetch_limit=1).cards:
        return False
    hidden = [int(c) for c in col.db.list("SELECT id FROM cards WHERE did = ? AND queue = -2", status["did"])]
    if not hidden:
        return False
    step = col.undo_status().last_step
    col.sched.unbury_cards(hidden)
    if step:
        col.merge_undo_entries(step)
    return True


def is_finished(col: Any) -> bool:
    status = deck_status(col)
    return status is not None and status["left"] == 0
