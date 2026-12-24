"""Study / Practice decks against Anki's real engine (throwaway collections)."""

import os
import sys
import tempfile
import time
import unittest

try:
    from anki.collection import Collection
    from anki.scheduler.v3 import CardAnswer

    HAS_ANKI = True
except ImportError:
    HAS_ANKI = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from anki_atlas import session as S

Q = 'tag:"T::x" OR tag:"T::x::*"'
COLS = "did,odid,type,queue,due,odue,ivl,factor,reps,lapses"


@unittest.skipUnless(HAS_ANKI, "needs Anki's Python")
class TestSession(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.col = Collection(os.path.join(self.tmp.name, "c.anki2"))
        # An older collection: in a brand-new one, "due 3 days ago" is a negative day and Anki orders it oddly
        self.col.db.execute("UPDATE col SET crt = crt - 500 * 86400")
        self.col.close()
        self.col = Collection(os.path.join(self.tmp.name, "c.anki2"))
        self.assertGreaterEqual(self.col.sched.today, 499)
        self.col.set_config("fsrs", True)
        self.home = self.col.decks.id("AnKing::Sub")
        self.ids = self.add(60)
        c = self.col
        self.due, self.later, self.new = self.ids[:10], self.ids[10:20], self.ids[20:40]
        self.review(self.due, 20, -3)
        self.review(self.later, 60, 30)
        self.review(self.ids[50:60], 45, 12)
        self.susp = self.ids[40:60]  # 10 never seen, 10 seen before
        c.sched.suspend_cards(self.susp)

    def tearDown(self):
        self.col.close()
        self.tmp.cleanup()

    def add(self, n, tags=("T::x",)):
        m, out = self.col.models.by_name("Basic"), []
        for i in range(n):
            note = self.col.new_note(m)
            note["Front"], note["Back"], note.tags = f"q{i}", "a", list(tags)
            self.col.add_note(note, self.home if hasattr(self, "home") else 1)
            out.append(note.cards()[0].id)
        return out

    def review(self, cids, ivl, offset):
        cards = []
        for cid in cids:
            k = self.col.get_card(cid)
            k.type = k.queue = 2
            k.ivl, k.due, k.factor, k.reps = ivl, self.col.sched.today + offset, 2500, 5
            cards.append(k)
        self.col.update_cards(cards)

    def rows(self, cids=None):
        return {c: self.col.db.first(f"SELECT {COLS} FROM cards WHERE id=?", c) for c in (cids or self.ids)}

    def answer(self, n, rating):
        got = []
        for _ in range(n):
            q = self.col.sched.get_queued_cards(fetch_limit=1).cards
            if not q:
                break
            k = self.col.get_card(q[0].card.id)
            k.start_timer()
            self.col.sched.answer_card(self.col.sched.build_answer(card=k, states=q[0].states, rating=rating))
            got.append(k.id)
        return got

    def in_deck(self, did):
        return set(self.col.db.list("SELECT id FROM cards WHERE did=?", did))

    def test_counts_match_what_is_built(self):
        c = S.deck_counts(self.col, Q)
        self.assertEqual([c["due"][0], c["new"][0], c["later"][0]], [10, 20, 10])
        self.assertEqual([c["due"][2], c["new"][2], c["later"][2]], [0, 10, 10])
        for scope, susp, want in (("all", 0, 40), ("due", 0, 10), ("new", 0, 20), ("all", 1, 60), ("new", 1, 30)):
            for mode in S.MODES:
                r = S.start_deck(self.col, "X", Q, mode, scope, bool(susp))
                self.assertEqual(r.count, want, (scope, susp, mode))
                self.assertEqual(len(self.in_deck(r.did)), want)
                again = S.deck_counts(self.col, Q)  # numbers stay true while the deck is open
                self.assertEqual({k: again[k] for k in ("due", "new", "later")}, {k: c[k] for k in ("due", "new", "later")})
        S.end_deck(self.col)

    def test_only_one_deck_and_everything_comes_back(self):
        before = self.rows()
        S.start_deck(self.col, "One", Q, "practice", "all", True)
        r = S.start_deck(self.col, "Two", Q, "study", "due")
        self.assertEqual(len(S._atlas_deck_ids(self.col)), 1)
        self.assertEqual(r.count, 10)
        S.end_deck(self.col)
        self.assertEqual(self.rows(), before)
        self.assertIsNone(S.get_session(self.col))
        self.assertEqual(S._atlas_deck_ids(self.col), [])

    def test_study_keeps_answered_and_resuspends_the_rest(self):
        before = self.rows()
        r = S.start_deck(self.col, "X", Q, "study", "new", True)
        self.col.decks.select(r.did)
        done = set(self.answer(24, CardAnswer.EASY)) | set(self.answer(2, CardAnswer.AGAIN))
        lent_done = done & set(self.susp)
        res = S.end_deck(self.col)
        self.assertTrue(lent_done, "the test should reach borrowed cards")
        self.assertEqual(res.resuspended, 10 - len(lent_done))
        for cid in self.susp:
            if cid in done:
                self.assertNotEqual(self.col.get_card(cid).queue, -1)
            else:
                self.assertEqual(self.rows([cid])[cid], before[cid])

    def test_practice_changes_no_schedule(self):
        before = self.rows()
        r = S.start_deck(self.col, "X", Q, "practice", "all", True)
        self.col.decks.select(r.did)
        self.answer(15, CardAnswer.EASY)
        self.answer(5, CardAnswer.GOOD)
        self.answer(3, CardAnswer.AGAIN)
        self.answer(2, CardAnswer.HARD)
        S.end_deck(self.col)
        self.assertEqual(self.rows(), before)

    def test_due_cards_come_first(self):
        for fsrs in (True, False):
            self.col.set_config("fsrs", fsrs)
            for mode in S.MODES:
                r = S.start_deck(self.col, "X", Q, mode, "all")
                order = self.col.db.list("SELECT id FROM cards WHERE did=? ORDER BY due", r.did)
                self.assertEqual(set(order[:10]), set(self.due), (fsrs, mode))
                S.end_deck(self.col)
        r = S.start_deck(self.col, "X", Q, "practice", "all")
        self.col.decks.select(r.did)
        self.assertEqual(set(self.answer(10, CardAnswer.EASY)), set(self.due))

    def test_limit_and_high_yield(self):
        hy = self.add(6, ("T::x", "#AK_Step1_v12::#Low/HighYield::1-HighYield"))
        r = S.start_deck(self.col, "X", Q, "study", "all", limit=12)
        self.assertEqual(r.count, 12)
        self.assertTrue(set(self.due) <= self.in_deck(r.did))
        r = S.start_deck(self.col, "X", Q, "study", "all", high_yield=True)
        self.assertEqual(self.in_deck(r.did), set(hy))

    def test_one_undo_each(self):
        before = self.rows()
        S.start_deck(self.col, "X", Q, "study", "all", True)
        self.assertEqual(self.col.undo_status().undo, "Atlas Study")
        self.col.undo()
        self.assertEqual(self.rows(), before)
        self.assertIsNone(S.get_session(self.col))
        S.start_deck(self.col, "X", Q, "study", "all", True)
        S.end_deck(self.col)
        self.col.undo()
        self.assertEqual(S.deck_status(self.col)["left"], 60)

    def test_deck_deleted_in_anki(self):
        r = S.start_deck(self.col, "X", Q, "study", "new", True)
        self.col.decks.remove([r.did])
        self.assertTrue(S.is_finished(self.col))
        S.end_deck(self.col)
        self.assertEqual(self.col.db.scalar("SELECT COUNT(*) FROM cards WHERE queue=-1"), 20)

    def test_old_practice_decks_are_cleared_but_not_others(self):
        for name in ("Atlas Practice — Old", "My own"):
            did = self.col.decks.new_filtered(name)
            d = self.col.decks.get(did)
            d["terms"] = [["cid:%d" % self.new[0 if name == "My own" else 1], 5, 0]]
            self.col.decks.save(d)
            self.col.sched.rebuild_filtered_deck(did)
        normal = self.col.decks.id("Atlas Study notes")
        c = S.deck_counts(self.col, Q)
        self.assertEqual((c["new"][0], c["held"]), (19, 1))
        S.start_deck(self.col, "X", Q, "practice", "all")
        names = [d.name for d in self.col.decks.all_names_and_ids()]
        self.assertNotIn("Atlas Practice — Old", names)
        self.assertIn("My own", names)
        self.assertIsNotNone(self.col.decks.get(normal, default=False))

    # --- found in review: syncing, renaming, siblings ---
    def test_renamed_or_moved_deck_still_ends(self):
        for name in ("My cram", "Med::Atlas Study — X"):
            before = self.rows()
            made = S.start_deck(self.col, "x", Q, "study", include_suspended=True)
            self.col.decks.rename(self.col.decks.get(made.did), name)
            self.assertEqual(S.pick_cards(self.col, Q).held, 0)
            self.assertEqual(S.end_deck(self.col).returned, 60)
            self.assertIsNone(self.col.decks.get(made.did, default=False))
            self.assertEqual(self.rows(), before)

    def test_sync_that_drops_the_settings_note_loses_nothing(self):
        S.start_deck(self.col, "x", Q, "study", include_suspended=True)
        self.col.set_config(S.SESSION_KEY, None)  # what a newer phone does to the settings
        self.assertEqual(S.deck_status(self.col)["left"], 60)
        S.end_deck(self.col)
        self.assertEqual({self.col.get_card(c).queue for c in self.susp}, {-1})

    def test_ended_deck_coming_back_through_sync_suspends_nothing(self):
        S.start_deck(self.col, "x", Q, "practice", include_suspended=True)
        old = self.col.get_config(S.SESSION_KEY)
        S.end_deck(self.col)
        self.col.sched.unsuspend_cards(self.susp)  # by hand, for a new block
        time.sleep(0.01)
        self.col.set_config(S.SESSION_KEY, old)
        self.assertTrue(S.is_finished(self.col))
        S.end_deck(self.col)
        self.assertNotIn(-1, {self.col.get_card(c).queue for c in self.susp})
        self.assertIsNone(S.get_session(self.col))

    def test_suspended_last_card_does_not_keep_the_deck_open(self):
        for mode in S.MODES:
            made = S.start_deck(self.col, "x", Q, mode, limit=3)
            self.col.decks.select(made.did)
            self.answer(2, CardAnswer.EASY)
            left = self.col.db.scalar("SELECT id FROM cards WHERE did = ?", made.did)
            self.col.sched.suspend_cards([left])
            self.assertTrue(S.is_finished(self.col), mode)
            S.end_deck(self.col)
            self.col.sched.unsuspend_cards([left])

    def test_same_request_again_carries_on(self):
        made = S.start_deck(self.col, "x", Q, "practice", limit=8)
        self.col.decks.select(made.did)
        self.answer(5, CardAnswer.EASY)
        again = S.start_deck(self.col, "x", Q, "practice", limit=8)
        self.assertEqual((again.did, again.count), (made.did, 3))
        self.assertEqual(S.start_deck(self.col, "x", Q, "practice", limit=9).count, 9)

    def test_your_own_deck_with_a_similar_name_survives(self):
        own = self.col.sched.get_or_create_filtered_deck(0)
        own.name = "Atlas Study group"
        own.config.search_terms[0].search = "tag:nothing"
        own.allow_empty = True
        did = self.col.sched.add_or_update_filtered_deck(own).id
        S.start_deck(self.col, "x", Q)
        S.end_deck(self.col)
        self.assertEqual(self.col.decks.name(did), "Atlas Study group")

    def test_hidden_siblings(self):
        """With 'bury siblings' on: every card is shown, and Practice hides nothing from today's reviews."""
        conf = self.col.decks.config_dict_for_deck_id(self.home)
        conf["new"]["bury"] = conf["rev"]["bury"] = conf["buryInterdayLearning"] = True
        self.col.decks.update_config(conf)
        model, ids = self.col.models.by_name("Basic (and reversed card)"), []
        for i in range(6):
            note = self.col.new_note(model)
            note["Front"], note["Back"], note.tags = f"f{i}", f"b{i}", ["S::sib"]
            self.col.add_note(note, self.home)
            ids += [k.id for k in note.cards()]
        for mode in S.MODES:
            self.col.sched.unbury_cards(ids)  # Study leaves answered siblings hidden until tomorrow, as Anki does
            self.review(ids, 20, -2)
            made = S.start_deck(self.col, "sib", "tag:S::sib", mode)
            self.assertEqual(made.count, 12)
            self.col.decks.select(made.did)
            seen = 0
            while self.col.sched.get_queued_cards(fetch_limit=1).cards:
                self.answer(1, CardAnswer.EASY)
                S.show_hidden_siblings(self.col)
                seen += 1
                self.assertLessEqual(seen, 12)
            self.assertEqual(seen, 12, mode)
            self.assertTrue(S.is_finished(self.col))
            S.end_deck(self.col)
            if mode == "practice":
                self.assertEqual(len(self.col.find_cards("tag:S::sib is:due -is:buried")), 12)
        # stopped halfway: the siblings Practice hid are back for today's normal reviews
        self.review(ids, 20, -2)
        made = S.start_deck(self.col, "sib", "tag:S::sib", "practice", limit=4)
        self.col.decks.select(made.did)
        self.answer(2, CardAnswer.EASY)
        S.end_deck(self.col)
        self.assertEqual(len(self.col.find_cards("tag:S::sib is:due -is:buried")), 12)

    def test_empty_says_why_and_keeps_the_open_deck(self):
        S.start_deck(self.col, "Keep", Q, "study", "due")
        with self.assertRaises(S.NothingToStudy):
            S.start_deck(self.col, "X", "tag:nothing", "study")
        self.assertEqual(S.deck_status(self.col)["title"], "Keep")
        self.col.sched.suspend_cards(self.col.find_cards(Q))
        S.end_deck(self.col)
        self.col.sched.suspend_cards(self.col.find_cards(Q))
        with self.assertRaisesRegex(S.NothingToStudy, "suspended"):
            S.start_deck(self.col, "X", Q, "study")

    def test_big_topic(self):
        big = self.add(3000)
        self.review(big[:1000], 20, -1)
        t = time.time()
        r = S.start_deck(self.col, "Big", Q, "study", "all")
        self.assertEqual(r.count, 3040)
        S.end_deck(self.col)
        self.assertLess(time.time() - t, 6)


if __name__ == "__main__":
    unittest.main()
