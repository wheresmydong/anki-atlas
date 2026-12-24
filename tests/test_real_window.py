"""Everything a user does in Atlas, on the real window with real clicks and keys (offscreen).

  QT_QPA_PLATFORM=offscreen <Anki's Python> -m unittest tests.test_real_window
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT, os.path.join(ROOT, "tests")):
    if path not in sys.path:
        sys.path.insert(0, path)

HAS_ANKI = os.environ.get("QT_QPA_PLATFORM") == "offscreen"
if HAS_ANKI:
    try:
        from real_window import QPointF, Qt, QTest, Rig, spin  # noqa: F401
        from anki.scheduler.v3 import CardAnswer
        from anki_atlas import session as S
    except ImportError:
        HAS_ANKI = False

A = "#AK_Step1_v12::#FirstAid::"
HY = "#AK_Step1_v12::#Low/HighYield::1-HighYield"


def seed(r):
    r.ids = {}
    for s in ("Cardiology", "Neurology", "Renal"):
        for p in ("Anatomy", "Physiology"):
            for t in ("Alpha", "Beta"):
                b = f"{A}{s}::{p}::{s[:3]}_{t}_{p}"
                r.ids[b] = (
                    r.add(b, 4, 20, -3, more=(HY,)) + r.add(b, 3, 60, 30) + r.add(b, 3) + r.add(b, 4, suspended=True)
                )
    r.add(f"{A}Neurology::Clinical::Neurology_of_the_heart", 2, 10, 5)
    r.lymph = r.add(f"{A}Immunology::Lymph::Nodes", 12, suspended=True)
    r.add("#AK_Step2_v12::#Subjects::Surgery::Trauma::Chest", 5, 30, 2)


@unittest.skipUnless(HAS_ANKI, "needs Anki's Python and QT_QPA_PLATFORM=offscreen")
class TestRealWindow(unittest.TestCase):
    def setUp(self):
        self.r = Rig(seed)

    def tearDown(self):
        self.r.close()

    def st(self, code):
        return self.r.js(f"(() => {{ const s = window.__t.state; return {code}; }})()")

    def answer(self, n, rating):
        c = self.r.col
        for _ in range(n):
            q = c.sched.get_queued_cards(fetch_limit=1).cards
            k = c.get_card(q[0].card.id)
            k.start_timer()
            c.sched.answer_card(c.sched.build_answer(card=k, states=q[0].states, rating=rating))

    def comes_back(self):
        """The user returns to the Atlas window."""
        self.r.win._refresh_if_changed()
        spin(700)

    # --- window ---
    def test_no_strip_at_the_top(self):
        self.assertFalse(self.r.win.testAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea))
        self.assertEqual((self.r.win.minimumWidth(), self.r.win.minimumHeight()), (880, 580))

    def test_esc_steps_back_before_it_closes(self):
        r = self.r
        r.topic("Cardiology")
        r.click(".grid-tile")
        self.assertEqual(self.st("s.nodesById.get(s.gridRootId).level"), 2)
        r.click("#deck-caret")
        r.key(Qt.Key.Key_Escape)
        self.assertFalse(r.shown("#deck-menu"))
        self.assertEqual(self.st("s.nodesById.get(s.gridRootId).level"), 2)
        r.key(Qt.Key.Key_Escape)
        self.assertEqual(self.st("s.nodesById.get(s.gridRootId).label"), "Cardiology")
        r.key(Qt.Key.Key_Escape)
        self.assertIsNone(self.st("s.gridRootId"))
        r.click("#search-input")
        r.type("renal")
        r.key(Qt.Key.Key_Escape)
        self.assertTrue(r.alive())
        for _ in range(3):  # nothing left to step back from: closes like other Anki windows
            if r.alive():
                r.key(Qt.Key.Key_Escape)
        self.assertFalse(r.alive())

    def test_every_way_of_closing_cleans_up(self):
        """Esc on the window itself skips closeEvent; a leftover hook then broke the next action in Anki."""
        from anki.collection import OpChanges
        from aqt import gui_hooks

        for how in ("close", "reject", "accept", "esc in the page"):
            r = Rig(seed)
            try:
                cleaned, real = [], r.win.web.cleanup
                r.win.web.cleanup = lambda: (cleaned.append(1), real())
                ours = r.win._on_operation
                self.assertIn(ours, gui_hooks.operation_did_execute._hooks)
                r.win.resize(1111, 777)
                r.win.web.onEsc() if how == "esc in the page" else getattr(r.win, how)()
                spin(300)
                self.assertFalse(r.alive(), how)
                self.assertNotIn(ours, gui_hooks.operation_did_execute._hooks, how)
                self.assertEqual(len(cleaned), 1, how)
                self.assertEqual(r.mw.addonManager.cfg["window_width"], 1111, how)
                gui_hooks.operation_did_execute(OpChanges(card=True), None)  # the user's next action
            finally:
                r.close()

    def test_cmd_keys_are_not_shortcuts(self):
        r = self.r
        r.topic("Cardiology")
        r.key(Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.st("s.viewMode"), "grid")
        r.key(Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(r.js("document.activeElement.id"), "search-input")
        self.assertIsNone(self.st("s.isolatedRootId || s.focusNodeId"))

    def test_digits_in_the_number_box_are_not_shortcuts(self):
        r = self.r
        r.js("document.querySelector('[data-view=\"2d\"]').click()")
        r.topic("Cardiology")
        spin(700)
        r.click("#deck-caret")
        r.click("#deck-limit")
        before = self.st("s.cam.dist")
        r.type("1x0v")
        self.assertEqual(r.js("document.getElementById('deck-limit').value"), "10")
        self.assertEqual((self.st("s.viewMode"), self.st("s.cam.dist")), ("2d", before))

    # --- Study / Practice ---
    def test_menu_numbers_and_choices(self):
        r = self.r
        r.topic("Cardiology")
        self.assertEqual(r.text("#deck-go"), "Practice 40")
        r.click("#deck-caret")
        rows = r.js("Object.fromEntries([...document.querySelectorAll('#deck-menu .deck-opt b')].map((b) => [b.parentElement.dataset.deckScope || b.parentElement.dataset.deckCheck, b.textContent]))")
        self.assertEqual(rows, {"all": "40", "due": "16", "new": "12", "hy": "16", "susp": "16"})
        r.click('[data-deck-check="susp"]')
        self.assertEqual(r.text("#deck-start"), "Practice 56 cards")
        r.click('[data-deck-scope="new"]')
        self.assertEqual(r.text("#deck-start"), "Practice 28 cards")
        r.click('[data-deck-scope="all"]')
        r.click('[data-deck-check="susp"]')
        r.click('[data-deck-check="hy"]')
        self.assertEqual(r.text("#deck-start"), "Practice 16 cards")
        r.click("#deck-limit")
        r.type("5")
        self.assertEqual(r.text("#deck-go"), "Practice 5")
        r.click('[data-deck-mode="study"]')
        self.assertIn("count", r.text("#deck-line"))
        self.assertEqual(r.mw.addonManager.cfg["deck_mode"], "study")
        r.topic("Renal")  # next topic starts blank, only Study / Practice is remembered
        self.assertEqual(r.text("#deck-go"), "Study 40")

    def test_study_route_there_and_back(self):
        r = self.r
        r.topic("Cardiology")
        learned = r.text(".headline-pct")
        r.click("#deck-caret")
        r.click('[data-deck-mode="study"]')
        r.click('[data-deck-check="susp"]')
        r.click("#deck-start")
        spin(900)
        # Never through the deck page: on Anki 26.11 that page is drawn late and covers the card
        self.assertEqual(r.mw.states, ["review"])
        self.assertEqual(S.deck_status(r.col)["left"], 56)
        self.assertIn("56 left", r.text("#deck-bar"))
        r.mw.state = "deckBrowser"
        self.comes_back()
        self.assertEqual(r.text("#ins-title"), "Cardiology")  # still there
        for part in ("12 mature", "16 young", "28 new", "0 suspended"):
            self.assertIn(part, r.text(".compact-counts"))
        r.col.decks.select(S.deck_status(r.col)["did"])
        self.answer(20, CardAnswer.EASY)
        self.comes_back()
        self.assertIn("36 left", r.text("#deck-bar"))
        r.click("#deck-end")
        spin(1100)
        self.assertFalse(r.shown("#deck-bar"))
        self.assertIsNone(S.get_session(r.col))
        self.assertEqual(r.text("#ins-title"), "Cardiology")
        self.assertIn("ended", r.text("#atlas-toast"))
        self.assertTrue(learned)

    def test_building_a_deck_does_not_fake_progress(self):
        r = self.r
        for mode in ("practice", "study"):
            r.topic("Cardiology")
            before = r.text(".compact-counts"), r.text("#act-due")
            S.start_deck(r.col, "X", f'"tag:{A}Cardiology::*"', mode, "all")
            self.comes_back()
            self.assertEqual((r.text(".compact-counts"), r.text("#act-due")), before, mode)

    def test_finished_deck_puts_itself_away(self):
        r = self.r
        S.start_deck(r.col, "Lymph", f'"tag:{A}Immunology::*"', "practice", "all", True, limit=3)
        r.col.decks.select(S.deck_status(r.col)["did"])
        self.answer(3, CardAnswer.EASY)
        self.comes_back()
        self.assertIsNone(S.get_session(r.col))
        self.assertEqual({r.col.get_card(c).queue for c in r.lymph}, {-1})

    def test_fully_suspended_topic_is_not_a_dead_end(self):
        r = self.r
        r.topic("Immunology")
        self.assertEqual(r.text("#deck-go"), "Practice 12")
        self.assertIn("All 12 cards here are currently suspended. Practice borrows them", r.text("#deck-all-susp"))
        r.click("#deck-go")
        spin(800)
        self.assertEqual(S.deck_status(r.col)["left"], 12)

    def test_late_details_keep_the_menu_open(self):
        r = self.r
        r.topic("Cardiology")
        r.click(".grid-tile")
        r.click(".grid-tile")
        r.js("document.getElementById('deck-caret').click(); __t.state.nodeDetailsCache.clear()")
        trace = r.js("document.getElementById('act-trace').getBoundingClientRect().top")
        nid = self.st("s.selectedNodeId")
        r.js(f"atlasReceiveNodeDetails({{id: {nid!r}, subtags: [{{label:'Deep', total:4, mature:0, young:0, new:4, suspended:0, learned_pct:0, query:'x'}}], cards: [], gap_sources: [], total_notes: 4}})")
        self.assertTrue(r.shown("#deck-menu"))
        self.assertIn("Deep", r.text("#ins-details"))
        self.assertEqual(r.js("document.getElementById('act-trace').getBoundingClientRect().top"), trace)

    def test_weak_and_due_filters_steer_the_button(self):
        r = self.r
        r.js("const e = document.getElementById('spotlight-select'); e.value = 'due'; e.dispatchEvent(new Event('change'))")
        r.js("[...document.querySelectorAll('.grid-subj-head')].find((b) => /Cardiology/.test(b.textContent)).click()")
        spin(300)
        self.assertEqual(r.text("#deck-go"), "Practice 16")

    # --- found in review ---
    def test_same_button_again_carries_on(self):
        r = self.r
        r.topic("Cardiology")
        r.click("#deck-go")
        spin(900)
        r.col.decks.select(S.deck_status(r.col)["did"])
        self.answer(5, CardAnswer.EASY)
        r.mw.state = "deckBrowser"
        self.comes_back()
        spin(600)
        r.click("#deck-go")
        spin(900)
        self.assertEqual(S.deck_status(r.col)["left"], 35)

    def test_end_leaves_another_review_alone(self):
        r = self.r
        S.start_deck(r.col, "Lymph", f'"tag:{A}Immunology::*"', "practice", "all", True)
        r.col.decks.select(r.col.decks.id("AnKing"))
        r.mw.state = "review"
        self.comes_back()
        r.click("#deck-end")
        spin(900)
        self.assertIsNone(S.get_session(r.col))
        self.assertEqual((r.mw.state, r.mw.states), ("review", []))

    def test_undoing_end_brings_the_line_back(self):
        r = self.r
        S.start_deck(r.col, "Lymph", f'"tag:{A}Immunology::*"', "practice", "all", True)
        r.win.activateWindow()
        self.comes_back()
        r.click("#deck-end")
        spin(900)
        self.assertFalse(r.shown("#deck-bar"))
        r.col.undo()
        r.win._push_deck()
        spin(100)
        self.assertIn("12 left", r.text("#deck-bar"))

    def test_second_half_of_a_double_click_starts_nothing(self):
        r = self.r
        started = r.js(
            "(() => { const b = [...document.querySelectorAll('.grid-subj-head')].find((x) => /Renal/.test(x.textContent)); b.click();"
            " document.getElementById('deck-go').dispatchEvent(new MouseEvent('click', {detail: 2, bubbles: true, cancelable: true}));"
            " return document.getElementById('ins-title').textContent; })()"
        )
        self.assertEqual(started, "Renal")
        spin(900)
        self.assertIsNone(S.get_session(r.col))

    def double_click(self, selector):
        x, y = self.r.js(f"(() => {{ const e = document.querySelector({selector!r}); e.scrollIntoView({{block: 'nearest'}}); const b = e.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }})()")
        self.r.click_at(x, y, double=True, gap=160)  # a slow hand: Atlas has already reacted to the first click
        spin(900)

    def test_double_clicking_start_or_end_presses_nothing_else(self):
        r = self.r
        for i in range(9):  # enough subtopics to have some behind the menu
            r.add(f"{A}Cardiology::Part_{i}::Leaf", 2)
        r.js("document.querySelector('[data-view=\"2d\"]').click()")
        self.comes_back()
        r.topic("Cardiology")
        r.click("#deck-caret")
        spot = r.js(
            "(() => { const m = document.getElementById('deck-menu'), b = document.getElementById('deck-start').getBoundingClientRect();"
            " m.classList.add('hidden'); const x = b.left + b.width / 2; let y = b.top + 3;"
            " while (y < b.bottom - 3 && !document.elementFromPoint(x, y).closest('#inspector button')) y += 1;"
            " const row = y < b.bottom - 3; m.classList.remove('hidden'); return row ? [x, y] : null; })()"
        )
        self.assertTrue(spot, "nothing behind the Start button, so this would test nothing")
        r.js("window.__stray = 0; document.getElementById('inspector').addEventListener('click', (e) => { if (e.detail > 1 && e.target.closest('button')) window.__stray += 1; })")
        r.click_at(*spot, double=True)
        spin(900)
        self.assertEqual(r.js("window.__stray"), 0, "the second click pressed what was behind the menu")
        self.assertEqual(S.deck_status(r.col)["left"], 58)
        self.assertEqual(r.text("#ins-title"), "Cardiology")
        r.mw.state = "deckBrowser"
        self.comes_back()
        self.double_click("#deck-end")
        self.assertIsNone(S.get_session(r.col))
        self.assertTrue(r.shown("#ins-title"), "the topic panel closed")

    def test_double_clicking_a_subject_opens_only_that_subject(self):
        r = self.r
        self.double_click(".grid-subj-head")
        opened = r.text("#ins-title")
        self.assertIn(opened, ("Cardiology", "Neurology", "Renal", "Immunology"))
        self.assertEqual(self.st("s.nodesById.get(s.gridRootId).label"), opened)
        self.double_click(".segmented [data-view='grid']")  # the same button twice still works
        self.assertEqual(self.st("s.viewMode"), "grid")

    def test_ticks_follow_the_cards(self):
        """Atlas's own Include suspended tick, and a High yield tick whose row is gone, must not stay behind."""
        r = self.r
        r.topic("Immunology")
        self.assertEqual(r.text("#deck-go"), "Practice 12")
        r.col.sched.unsuspend_cards(r.lymph[:7])
        self.comes_back()
        self.assertEqual(r.text("#deck-go"), "Practice 7")
        r.click("#deck-caret")
        r.click('[data-deck-check="susp"]')
        r.col.sched.unsuspend_cards(r.lymph[7:8])
        self.comes_back()
        self.assertEqual(r.text("#deck-go"), "Practice 12", "the user's own tick stays")
        r.topic("Renal")
        r.click("#deck-caret")
        r.click('[data-deck-check="hy"]')
        self.assertEqual(r.text("#deck-go"), "Practice 16")
        nids = r.col.find_notes("tag:*HighYield*")
        r.col.tags.bulk_remove(nids, HY)
        self.comes_back()
        self.assertFalse(r.shown('[data-deck-check="hy"]'))
        self.assertEqual(r.text("#deck-go"), "Practice 40")

    def test_topics_with_parentheses(self):
        """AnKing has First Aid topics like "Cytochrome P-450 interactions (selected)"."""
        r = self.r
        r.add(f"{A}Cardiology::Toxicities_(all)::Cytochrome_P-450_interactions_(selected)", 6)
        self.comes_back()
        r.js("window.atlasLocateNode([...__t.state.nodesById.values()].find((n) => /selected/.test(n.label)).id)")
        spin(500)
        self.assertIn("6 cards", r.text("#ins-body"))
        self.assertEqual(r.text("#deck-go"), "Practice 6")
        r.click("#deck-go")
        spin(900)
        self.assertEqual(S.deck_status(r.col)["left"], 6)

    def test_deleting_the_deck_in_anki_puts_borrowed_cards_back(self):
        """...at once, not at the next visit to the deck list: they would show up in normal reviews until then."""
        import anki_atlas
        from anki.collection import OpChanges

        r, active = self.r, lambda: sum(r.col.get_card(c).queue != -1 for c in r.lymph)
        did = S.start_deck(r.col, "Lymph", f'"tag:{A}Immunology::*"', "practice", "all", True).did
        r.mw.state = "deckBrowser"
        r.col.decks.remove([did])
        self.assertEqual(active(), 12)
        anki_atlas._on_change(OpChanges(deck=True), None)
        spin(500)
        self.assertEqual((active(), S.get_session(r.col)), (0, None))
        r.col.undo()  # must not be undone again at once
        anki_atlas._on_change(OpChanges(deck=True), None)
        spin(500)
        self.assertEqual(active(), 12)

    def test_nothing_is_put_away_while_the_profile_closes(self):
        import anki_atlas

        r = self.r
        did = S.start_deck(r.col, "Lymph", f'"tag:{A}Immunology::*"', "practice", "all", True).did
        r.mw.state = "deckBrowser"
        r.col.decks.remove([did])
        try:
            anki_atlas._closing = True
            anki_atlas._on_sync()
            spin(400)
            self.assertIsNotNone(S.get_session(r.col))
            anki_atlas._closing = False
            anki_atlas._on_sync()
            spin(400)
            self.assertIsNone(S.get_session(r.col))
        finally:
            anki_atlas._closing = False

    def test_left_over_topics_study_what_they_show(self):
        """Your own tags: notes no topic took are grouped by deck or plain tag, whose own search finds far more."""
        def own_tags(r):
            for tag, n in (("Block1::Renal", 9), ("Block2::Heart", 8), ("exam", 2)):
                r.add(tag, n)
            r.add("Block1::Lungs", 5, more=("exam",))
            model = r.col.models.by_name("Basic")
            for i in range(3):
                note = r.col.new_note(model)
                note["Front"] = f"no tag {i}"
                r.col.add_note(note, r.col.decks.id("AnKing"))

        self.r.close()
        self.r = r = Rig(own_tags, {"deck_filter": "AnKing"})
        names = r.js("[...document.querySelectorAll('#dock-list .subj-name')].map((e) => e.textContent)")
        for name in names:
            r.topic(name)
            shown = r.js("__t.state.nodesById.get(__t.state.selectedNodeId).total")
            self.assertEqual(r.text("#deck-go"), f"Practice {shown}", name)
        self.assertGreaterEqual(len(names), 4)

    def test_panel_counts_every_note(self):
        """It used to stop after the first 3,000 notes."""
        from anki_atlas.window import inspect_node_in_col

        c = self.r.col
        model, deck = c.models.by_name("Basic"), c.decks.id("AnKing")
        ids = []
        for i in range(3100):
            note = c.new_note(model)
            note["Front"], note.tags = f"n{i}", ["Big::Topic", "Big::Topic::Deep", "#Pathoma"]
            c.add_note(note, deck)
            ids.append(note.id)
        c.sched.suspend_notes(ids)
        out = inspect_node_in_col(c, "x", "tag:Big::Topic", raw_tag="Big::Topic")
        self.assertEqual([t["total"] for t in out["subtags"]], [3100])
        self.assertEqual(max(g["count"] for g in out["gap_sources"]), 3100)
        self.assertEqual(len(out["cards"]), 15)

    def test_button_never_promises_more_than_a_deck_holds(self):
        r = self.r
        r.topic("Cardiology")
        r.js("atlasReceiveDeckCounts(__t.state.deckTarget.query, {due: [0, 0, 0, 0], new: [10500, 0, 0, 0], later: [0, 0, 0, 0], buried: 0, held: 0})")
        self.assertEqual(r.text("#deck-go"), "Practice 9,999")

    def test_menu_help_never_covers_the_next_choice(self):
        r = self.r
        r.topic("Cardiology")
        r.click("#deck-caret")
        for row in ('[data-deck-mode="study"]', '[data-deck-scope="all"]', '[data-deck-check="susp"]', ".deck-limit"):
            x, y = r.js(f"(() => {{ const b = document.querySelector('#deck-menu {row}').getBoundingClientRect(); return [b.left + 40, b.top + b.height / 2]; }})()")
            r.hover(x, y)
            tip = r.js("(() => { const t = document.getElementById('ui-tip'), b = t.getBoundingClientRect(), m = document.getElementById('deck-menu').getBoundingClientRect(); return [!t.classList.contains('hidden'), b.right <= m.left + 1]; })()")
            self.assertEqual(tip, [True, True], row)

    def test_esc_clears_the_filter_before_it_closes(self):
        r = self.r
        r.js("const e = document.getElementById('spotlight-select'); e.value = 'due'; e.dispatchEvent(new Event('change'))")
        r.key(Qt.Key.Key_Escape)
        self.assertTrue(r.alive())
        self.assertEqual(self.st("s.spotlight"), "all")

    def test_quick_enter_does_not_leave_the_search_list_open(self):
        r = self.r
        r.click("#search-input")
        r.type("neurology")
        r.key(Qt.Key.Key_Return)
        self.assertEqual(r.text("#ins-title"), "Neurology")
        spin(900)
        self.assertFalse(r.shown("#search-results"))

    def test_typing_survives_a_refresh(self):
        r = self.r
        r.topic("Cardiology")
        r.click("#deck-caret")
        r.click("#deck-limit")
        r.type("2")
        r.col.sched.unsuspend_cards(r.lymph)
        self.comes_back()
        r.type("0")
        self.assertEqual(r.js("document.getElementById('deck-limit').value"), "20")
        self.assertTrue(r.shown("#deck-menu"))

    # --- staying in place, fresh numbers ---
    def test_unsuspending_elsewhere_shows_up_in_place(self):
        r = self.r
        r.topic("Immunology")
        self.assertIn("12 suspended", r.text(".compact-counts"))
        r.col.sched.unsuspend_cards(r.lymph)
        self.comes_back()
        self.assertEqual(r.text("#ins-title"), "Immunology")
        self.assertIn("0 suspended", r.text(".compact-counts"))
        self.assertEqual(r.text("#deck-go"), "Practice 12")

    def test_coming_back_unchanged_does_nothing(self):
        r = self.r
        r.topic("Cardiology")
        r.js("window.__same = __t.state.graph")
        r.win.reload_current()
        spin(500)
        self.assertTrue(r.js("window.__same === __t.state.graph"))
        self.assertEqual(r.text("#ins-title"), "Cardiology")

    def test_place_kept_on_the_map(self):
        r = self.r
        r.js("document.querySelector('[data-view=\"2d\"]').click()")
        r.topic("Renal")
        spin(900)
        before = self.st("[s.cam.tx, s.cam.ty, s.cam.dist, s.selectedNodeId]")
        r.col.sched.unsuspend_cards(r.lymph)
        self.comes_back()
        self.assertEqual(self.st("[s.cam.tx, s.cam.ty, s.cam.dist, s.selectedNodeId]"), before)

    def test_quick_exam_switch_does_not_flip_back(self):
        import time

        r, real = self.r, self.r.module.build_atlas_from_col

        def slow(*a, **k):
            time.sleep(0.6)
            return real(*a, **k)

        r.module.build_atlas_from_col = slow
        try:
            r.click('[data-exam="step1"]')
            r.click('[data-exam="all"]')
            spin(1500)
        finally:
            r.module.build_atlas_from_col = real
        self.assertEqual((self.st("s.graph.exam_scope"), r.win._exam_scope), ("all", "all"))
        self.assertFalse(r.shown("#loading-overlay"))

    def test_old_maps_are_dropped(self):
        for _ in range(4):
            self.r.col.sched.unsuspend_cards(self.r.lymph)
            self.r.col.sched.suspend_cards(self.r.lymph)
            self.comes_back()
        self.assertLessEqual(len(self.r.module._GRAPH_CACHE), 4)

    # --- map ---
    def test_the_dot_under_the_pointer_is_the_one_picked(self):
        r = self.r
        for view in ("2d", "3d"):
            r.js(f"document.querySelector('[data-view=\"{view}\"]').click()")
            spin(900)
            wrong = self.st("s.sceneNodes.filter((n) => n.visible && window.__t.hitNodeScreen(n.sx, n.sy) !== n && !s.sceneNodes.some((o) => o !== n && Math.hypot(o.sx - n.sx, o.sy - n.sy) < 1)).length")
            self.assertEqual(wrong, 0, view)

    def test_click_keeps_the_map_still_and_double_click_zooms(self):
        r = self.r
        r.js("document.querySelector('[data-view=\"2d\"]').click()")
        spin(900)
        where = "(() => { const n = s.sceneNodes.find((x) => x.node.level === 3 && x.node.label.startsWith('Ren') && x.node.label.includes('Alpha')); const b = document.getElementById('atlas-canvas').getBoundingClientRect(); return [n.sx + b.left, n.sy + b.top]; })()"
        x, y = self.st(where)
        r.click_at(x, y)
        spin(600)
        picked = self.st("s.nodesById.get(s.selectedNodeId).label")
        self.assertTrue(picked.startswith("Ren") and "Alpha" in picked, picked)
        x2, y2 = self.st(where)
        self.assertAlmostEqual(x2, x, delta=1.5)
        self.assertAlmostEqual(y2, y, delta=1.5)
        r.click("#ins-close")
        spin(200)
        self.assertAlmostEqual(self.st(where)[0], x, delta=1.5)
        far = self.st("s.cam.dist")
        r.click_at(x, y, double=True)
        spin(1200)
        self.assertLess(self.st("s.cam.dist"), far)
        self.assertEqual(r.text("#ins-title"), picked)

    def test_grid_legend_filter_shows_the_matches(self):
        r = self.r
        r.click('[data-state="suspended"]')
        cards = r.js("Object.fromEntries([...document.querySelectorAll('.grid-subj-card')].map((c) => [c.querySelector('.grid-subj-title-row span').textContent, c.classList.contains('dimmed')]))")
        self.assertFalse(cards["Immunology"])
        self.assertTrue(cards["Surgery"])
        self.assertEqual(r.js("document.querySelectorAll('.grid-subj-card.dimmed .grid-mini-tile.dimmed').length"), 0)
        self.assertIn("suspended", r.js("[...document.querySelectorAll('.grid-subj-card')].find((c) => /Immunology/.test(c.textContent)).querySelector('.grid-tile-pill').textContent"))

    # --- search ---
    def test_search_enter_opens_the_exact_subject(self):
        r = self.r
        r.click("#search-input")
        r.type("neurology")
        r.key(Qt.Key.Key_Down)
        self.assertTrue(r.wait("Boolean(__t.state.lastRemoteSearch)"))
        spin(150)
        self.assertIsNotNone(r.js("document.querySelector('.search-item.kb-active')?.dataset.kbRow || null"))
        r.key(Qt.Key.Key_Return)
        self.assertEqual(r.text("#ins-title"), "Neurology")
        r.click("#search-input")
        self.assertTrue(r.shown("#search-results"))

    # --- failure ---
    def test_error_screen_offers_a_way_out(self):
        r = self.r
        r.js("atlasShowError('It broke')")
        self.assertFalse(r.shown(".spinner"))
        r.click("#loading-retry")
        spin(900)
        self.assertFalse(r.shown("#loading-overlay"))


if __name__ == "__main__":
    unittest.main()
