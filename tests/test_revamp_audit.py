"""Regression tests reproducing audited bugs & verifying revamp behavior.

Run pure-Python subset:
  python3 -m unittest tests/test_revamp_audit.py -v

Run full Anki + Chromium suite:
  QT_QPA_PLATFORM=offscreen ~/Library/Application\\ Support/AnkiProgramFiles/.venv/bin/python -m unittest tests/test_revamp_audit.py -v
"""

import json
import os
import sys
import tempfile
import unittest

if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

try:
    from anki.collection import Collection
    HAS_ANKI = True
except ImportError:
    Collection = None  # type: ignore[assignment,misc]
    HAS_ANKI = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from anki_atlas.graph import build_browser_query, build_graph, extract_clean_tokens
from anki_atlas.session import start_deck
from anki_atlas.taxonomy import extract_step_paths
from anki_atlas.window import (
    _col_cache_key,
    _extract_raw_prefixes_from_query,
    _load_config,
    build_atlas_from_col,
    inspect_node_in_col,
    search_collection_for_atlas,
)


class TestAuditedBackendBugs(unittest.TestCase):
    def test_css_style_and_script_blocks_stripped_from_tokens(self):
        html_field = (
            "<style>.card { font-family: Helvetica; background-color: #123456; padding: 12px; }</style>"
            "<script>var bogusToken = 42;</script>"
            "Nephrotic syndrome causes hypoalbuminemia and {{c1::podocyte}} effacement.\x1f"
            "Minimal change disease responds to steroids."
        )
        toks = extract_clean_tokens(html_field)
        self.assertNotIn("helvetica", toks)
        self.assertNotIn("background-color", toks)
        self.assertNotIn("padding", toks)
        self.assertNotIn("bogustoken", toks)
        self.assertIn("podocyte", toks)
        self.assertIn("nephrotic", toks)

    def test_weak_browser_query_matches_learning_relearning_and_leech_cards(self):
        q = build_browser_query("#AK_Step1_v12::#FirstAid::14_Renal", "tag", "weak")
        # Must NOT restrict strictly to is:review (misses queue 1/3 relearning cards with lapses>=2)
        self.assertNotIn("is:review", q)
        self.assertIn("-is:suspended", q)
        self.assertIn("-is:new", q)
        self.assertIn("prop:lapses>=2", q)
        self.assertIn("tag:leech", q)

    def test_step2_immunology_and_pathology_not_silently_dropped(self):
        # Step 2 Pathology-focused subtopic under Immunology_&_Pathology must route to Pathology
        p_path = extract_step_paths(
            ["#AK_Step2_v12::#Subjects::Immunology_&_Pathology::Neoplasia::Paraneoplastic"],
            exam_scope="step2",
        )
        self.assertTrue(p_path)
        self.assertEqual(p_path[0][0][0], "Pathology")

        # Immunology-focused subtopic still routes to Immunology
        p_imm = extract_step_paths(
            ["#AK_Step2_v12::#Subjects::Immunology_&_Pathology::Hypersensitivity::Type_I"],
            exam_scope="step2",
        )
        self.assertTrue(p_imm)
        self.assertEqual(p_imm[0][0][0], "Immunology")

    def test_unmapped_cards_reported_transparently_in_summary(self):
        notes = [
            (1, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR", "GFR formula"),
            (2, "custom_untagged_note", "Random card with no FirstAid or Step2 tag"),
            (3, "", "Completely untagged card"),
        ]
        cards = [
            (10, 1, 1, 2, 30, 0, 2500),
            (11, 2, 1, 0, 0, 0, 0),
            (12, 3, 1, -1, 0, 0, 0),
        ]
        g = build_graph(notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck")
        s = g["summary"]
        self.assertEqual(s["total_cards"], 1)
        self.assertEqual(s["unmapped_cards"], 2)
        self.assertTrue(s.get("unmapped_query"))

    def test_overlay_union_buckets_prevent_double_counting(self):
        # Single note with BOTH Pathoma and UWorld tags (1 card total)
        notes = [
            (
                1,
                "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR "
                "#AK_Step1_v12::#Pathoma::Renal #AK_Step1_v12::#UWorld::Step1::123",
                "GFR clearance inulin",
            ),
            (
                2,
                "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR",
                "Another renal card without overlays",
            ),
        ]
        cards = [
            (10, 1, 1, 2, 30, 0, 2500),
            (11, 2, 1, 2, 30, 0, 2500),
        ]
        g = build_graph(notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck")
        renal = next(n for n in g["nodes"] if n["id"] == "L1:Renal")
        # Must expose ov_buckets so selecting Pathoma + UWorld yields union=1 (NOT 1+1=2)
        self.assertIn("ov_buckets", renal)
        ov_indices = {ov["id"]: i for i, ov in enumerate(g["overlays"])}
        mask = (1 << ov_indices["res:#AK_Step1_v12::#Pathoma"]) | (1 << ov_indices["res:#AK_Step1_v12::#UWorld"])
        buckets = renal["ov_buckets"]
        union_cnt = sum(buckets[i + 1] for i in range(0, len(buckets), 2) if (buckets[i] & mask) != 0)
        self.assertEqual(union_cnt, 1)

    def test_concept_edges_carry_clickable_browser_query_and_medical_synonyms(self):
        notes = [
            (
                1,
                "#AK_Step1_v12::#FirstAid::14_Renal::02_Pathology::01_Glomerular",
                "Nephrotic syndrome causes proteinuria, edema, and hyperlipidemia.\x1fKidney glomerulus podocyte damage.",
            ),
            (
                2,
                "#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_Hypertension",
                "Renal artery stenosis activates RAAS causing severe hypertension and kidney damage.\x1fEdema and proteinuria.",
            ),
            (
                3,
                "#AK_Step1_v12::#FirstAid::05_Pharm::01_Cardio::01_ACE_Inhibitors",
                "ACE inhibitors reduce efferent arteriole constriction, proteinuria, and hypertension in kidney disease.\x1fLisinopril.",
            ),
        ]
        cards = [
            (10, 1, 1, 2, 30, 0, 2500),
            (11, 2, 1, 2, 30, 0, 2500),
            (12, 3, 1, 2, 30, 0, 2500),
        ]
        g = build_graph(notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck")
        concept_edges = [e for e in g["edges"] if e["kind"] == "concept"]
        self.assertTrue(len(concept_edges) >= 1)
        for ce in concept_edges:
            self.assertTrue(ce["query"], msg=f"Concept edge missing clickable Browser query: {ce}")

    def test_node_mastery_score_is_smooth_without_cliff(self):
        notes = [
            (1, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_TopicA", "Topic A"),
            (2, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::02_TopicB", "Topic B"),
        ]
        # Topic A: 69% mature (69 mature, 31 new) vs Topic B: 70% mature (70 mature, 30 new)
        cards = [(i, 1, 1, 2 if i < 69 else 0, 30 if i < 69 else 0, 0, 2500) for i in range(100)]
        cards += [(100 + i, 2, 1, 2 if i < 70 else 0, 30 if i < 70 else 0, 0, 2500) for i in range(100)]
        g = build_graph(notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck")
        by_lbl = {n["label"]: n for n in g["nodes"]}
        self.assertIn("mastery_score", by_lbl["TopicA"])
        self.assertAlmostEqual(by_lbl["TopicA"]["mastery_score"], 0.69, places=2)
        self.assertAlmostEqual(by_lbl["TopicB"]["mastery_score"], 0.70, places=2)

    def test_extract_raw_prefixes_unescapes_double_backslash_quote_safely(self):
        q = r'tag:"Foo\\Bar" tag:Simple\_Tag'
        prefs = _extract_raw_prefixes_from_query(q)
        self.assertIn(r"Foo\Bar", prefs)
        self.assertIn("Simple_Tag", prefs)

    def test_due_cards_exact_counts_exclude_suspended_and_build_due_query(self):
        notes = [
            (1, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR", "GFR clearance"),
            (2, "#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_HF", "Heart failure"),
        ]
        cards = [
            (10, 1, 1, 2, 30, 0, 2500),   # active mature, due
            (11, 1, 1, -1, 0, 0, 0),      # suspended (must NOT count as due even if cid in due_cids)
            (12, 2, 1, 2, 25, 0, 2500),   # active mature, NOT due
        ]
        g = build_graph(notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck", due_cids={10, 11})
        self.assertEqual(g["summary"]["due_cards"], 1)
        by_id = {n["id"]: n for n in g["nodes"]}
        self.assertEqual(by_id["L1:Renal"]["due_cards"], 1)
        self.assertEqual(by_id["L1:Cardiology"]["due_cards"], 0)
        self.assertIn("is:due", by_id["L1:Renal"]["queries"]["due"])

    def test_precomputed_resource_gaps_sorted_deduplicated_and_capped(self):
        notes = [
            # Suspended notes spread across 6 distinct resource overlays
            (1, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR #AK_Step1_v12::#Pathoma::Renal #AK_Step1_v12::#B&B::Renal", "N1"),
            (2, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR #AK_Step1_v12::#Pathoma::Renal", "N2"),
            (3, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR #AK_Step1_v12::#SketchyPath::Renal", "N3"),
            (4, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR #AK_Step1_v12::#UWorld::Step1::10", "N4"),
            (5, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR #AK_Step1_v12::#AMBOSS::Renal", "N5"),
            (6, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR #AK_Step1_v12::#Pixorize::Renal", "N6"),
            # Active (non-suspended) card in SketchyPharm must NOT appear in resource_gaps
            (7, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR #AK_Step1_v12::#SketchyPharm::Renal", "N7"),
        ]
        cards = [
            (101, 1, 1, -1, 0, 0, 0),
            (102, 2, 1, -1, 0, 0, 0),
            (103, 2, 1, -1, 0, 0, 0),  # 2nd suspended card on Pathoma note -> Pathoma total = 3
            (104, 3, 1, -1, 0, 0, 0),
            (105, 4, 1, -1, 0, 0, 0),
            (106, 5, 1, -1, 0, 0, 0),
            (107, 6, 1, -1, 0, 0, 0),
            (108, 7, 1, 2, 30, 0, 2500),  # active mature
        ]
        g = build_graph(notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck")
        renal = next(n for n in g["nodes"] if n["id"] == "L1:Renal")
        rg = renal.get("resource_gaps", [])
        self.assertEqual(len(rg), 5)  # capped at top 5
        self.assertEqual(rg[0]["label"], "Pathoma")
        self.assertEqual(rg[0]["count"], 3)
        self.assertTrue(all("is:suspended" in item["query"] for item in rg))
        self.assertFalse(any(item["label"] == "SketchyPharm" for item in rg))

    def test_config_migration_and_theme_palette_validation(self):
        class _StubMgr:
            def __init__(self, data):
                self._data = data

            def getConfig(self, _pkg):
                return self._data

        class _StubMw:
            def __init__(self, data):
                self.addonManager = _StubMgr(data)

        # Real-world legacy meta.json (no palette/theme, colorblind_mode=False)
        c1 = _load_config(_StubMw({"deck_filter": "AnKing Step Deck", "exam_scope": "step1", "colorblind_mode": False}))
        self.assertEqual(c1["palette"], "anki")
        self.assertEqual(c1["theme"], "auto")
        self.assertEqual(c1["deck_filter"], "AnKing Step Deck")

        # Legacy colorblind_mode=True migrates to colorblind palette
        c2 = _load_config(_StubMw({"colorblind_mode": True}))
        self.assertEqual(c2["palette"], "colorblind")

        # Phase 1 "default" palette migrates cleanly to "anki"
        c3 = _load_config(_StubMw({"palette": "default", "theme": "light"}))
        self.assertEqual(c3["palette"], "anki")
        self.assertEqual(c3["theme"], "light")

        # Invalid values safely fall back to defaults
        c4 = _load_config(_StubMw({"palette": "neon_cyber", "theme": "solarized"}))
        self.assertEqual(c4["palette"], "anki")
        self.assertEqual(c4["theme"], "auto")

    def test_generic_tags_untagged_deck_fallback_uses_deck_query_kind(self):
        notes = [
            (1, "MCAT::Bio::Cells", "Mitochondria"),
            (2, "MCAT::Chem::Acids", "pKa Henderson"),
            (3, "", "Untagged loose note in MCAT Prep deck"),
        ]
        cards = [
            (10, 1, 1, 2, 30, 0, 2500),
            (11, 2, 1, 2, 30, 0, 2500),
            (12, 3, 1, 0, 0, 0, 0),
        ]
        g = build_graph(notes, cards, {1: "MCAT Prep"}, deck_filter="MCAT Prep")
        self.assertEqual(g["summary"]["taxonomy_mode"], "generic_tags")
        fallback_node = next(n for n in g["nodes"] if n["label"] == "MCAT Prep")
        self.assertEqual(fallback_node["query_kind"], "deck")
        self.assertTrue(fallback_node["queries"]["all"].startswith('"deck:MCAT Prep"'))

    def test_overlay_total_cards_excludes_unmapped_notes(self):
        notes = [
            (1, "#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_GFR #AK_Step1_v12::#Pathoma::Renal", "Mapped"),
            (2, "#AK_Step1_v12::#Pathoma::Renal", "Unmapped note with Pathoma tag only"),
        ]
        cards = [
            (10, 1, 1, 2, 30, 0, 2500),
            (11, 2, 1, 0, 0, 0, 0),
        ]
        g = build_graph(notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck")
        pathoma = next(ov for ov in g["overlays"] if ov["id"] == "res:#AK_Step1_v12::#Pathoma")
        # Must equal mapped count (1), NOT include the unmapped note (2)
        self.assertEqual(pathoma["total_cards"], 1)


class TestAuditedAnkiCollectionBugs(unittest.TestCase):
    @unittest.skipUnless(HAS_ANKI, "Requires Anki backend")
    def test_deck_title_with_double_colon_makes_no_subdeck(self):
        with tempfile.TemporaryDirectory() as td:
            col = Collection(os.path.join(td, "collection.anki2"))
            try:
                model = col.models.by_name("Basic")
                n1 = col.new_note(model)
                n1["Front"] = "Card A"
                n1["Back"] = "Ans A"
                n1.tags = ["topic_a"]
                col.add_note(n1, col.decks.get_current_id())

                # Title with :: must NOT create nested subdeck
                for mode in ("practice", "study"):
                    made = start_deck(col, "Cardio::Heart Failure", "tag:topic_a", mode, limit=25)
                    deck = col.decks.get(made.did)
                    self.assertNotIn("::", deck["name"])
                    self.assertEqual(made.count, 1)
                    self.assertIs(deck["resched"], mode == "study")
            finally:
                col.close()

    @unittest.skipUnless(HAS_ANKI, "Requires Anki backend")
    def test_search_ranks_beyond_first_200_notes_and_matches_medical_synonyms(self):
        with tempfile.TemporaryDirectory() as td:
            col = Collection(os.path.join(td, "collection.anki2"))
            try:
                model = col.models.by_name("Basic")
                did = col.decks.id("AnKing Step Deck")
                # Insert 215 weak noise notes mentioning "disease"
                for i in range(215):
                    n = col.new_note(model)
                    n["Front"] = f"Filler note {i} discussing renal physiology"
                    n["Back"] = "Back text"
                    n.tags = ["#AK_Step1_v12::#FirstAid::14_Renal::01_Phys::01_Noise"]
                    col.add_note(n, did)
                # Insert 225th note that is an EXACT Renal / Kidney match in a distinct topic
                target = col.new_note(model)
                target["Front"] = "Polycystic kidney disease causes bilateral flank masses and renal cysts"
                target["Back"] = "PKD1 mutation"
                target.tags = ["#AK_Step1_v12::#FirstAid::14_Renal::02_Pathology::09_Polycystic_Kidney"]
                col.add_note(target, did)

                pkd_id = "L3:Renal::S1::02_Pathology::09_Polycystic_Kidney"
                noise_id = "L3:Renal::S1::01_Phys::01_Noise"
                res = search_collection_for_atlas(
                    col,
                    "renal",
                    deck_filter="AnKing Step Deck",
                    exam_scope="all",
                    taxonomy_mode="step_subjects",
                    loaded_node_ids={pkd_id, noise_id},
                    token=1,
                )
                # Must see note #216 beyond first 200 arbitrary notes!
                found_ids = {t["id"] for t in res["topics"]}
                self.assertIn(pkd_id, found_ids)

                # Medical synonym search: searching "kidney" must also surface Renal topic
                syn_res = search_collection_for_atlas(
                    col,
                    "nephro",
                    deck_filter="AnKing Step Deck",
                    exam_scope="all",
                    taxonomy_mode="step_subjects",
                    loaded_node_ids={pkd_id, noise_id},
                    token=2,
                )
                self.assertGreaterEqual(syn_res["total_notes"], 1)
            finally:
                col.close()

    @unittest.skipUnless(HAS_ANKI, "Requires Anki backend")
    def test_inspect_gap_sources_prefix_boundary_does_not_drop_sibling_tag(self):
        with tempfile.TemporaryDirectory() as td:
            col = Collection(os.path.join(td, "collection.anki2"))
            try:
                model = col.models.by_name("Basic")
                did = col.decks.id("Custom Deck")
                n = col.new_note(model)
                n["Front"] = "Renal question"
                n["Back"] = "Answer"
                # Tag "renal_exam_high" starts with "renal" string-wise, NOT "renal::"!
                n.tags = ["renal", "renal_exam_high"]
                col.add_note(n, did)
                c = n.cards()[0]
                c.queue = -1
                col.update_card(c)

                ins = inspect_node_in_col(
                    col,
                    node_id="L1:renal",
                    query="tag:renal",
                    raw_tag="renal",
                    query_kind="tag",
                    taxonomy_mode="generic_tags",
                    deck_filter="Custom Deck",
                )
                labels = [g["label"].lower() for g in ins["gap_sources"]]
                self.assertTrue(
                    any("renal exam high" in lbl for lbl in labels),
                    msg=f"Sibling tag starting with same letters was wrongly filtered out: {labels}",
                )
            finally:
                col.close()

    @unittest.skipUnless(HAS_ANKI, "Requires Anki backend")
    def test_build_atlas_from_col_reads_exact_due_cards_and_cache_key_has_today(self):
        with tempfile.TemporaryDirectory() as td:
            col = Collection(os.path.join(td, "collection.anki2"))
            try:
                model = col.models.by_name("Basic")
                did = col.decks.id("AnKing Step Deck")
                today = int(col.sched.today)

                # 1. Active review card due today
                n1 = col.new_note(model)
                n1["Front"] = "Due today cardio"
                n1["Back"] = "Answer 1"
                n1.tags = ["#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_HF"]
                col.add_note(n1, did)
                c1 = n1.cards()[0]
                c1.type = 2
                c1.queue = 2
                c1.ivl = 10
                c1.due = today
                col.update_card(c1)

                # 2. Active review card due 15 days in the future (NOT due)
                n2 = col.new_note(model)
                n2["Front"] = "Future cardio"
                n2["Back"] = "Answer 2"
                n2.tags = ["#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_HF"]
                col.add_note(n2, did)
                c2 = n2.cards()[0]
                c2.type = 2
                c2.queue = 2
                c2.ivl = 30
                c2.due = today + 15
                col.update_card(c2)

                # 3. Suspended card (NOT due)
                n3 = col.new_note(model)
                n3["Front"] = "Suspended cardio"
                n3["Back"] = "Answer 3"
                n3.tags = ["#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_HF"]
                col.add_note(n3, did)
                c3 = n3.cards()[0]
                c3.queue = -1
                c3.due = today
                col.update_card(c3)

                payload = build_atlas_from_col(col, deck_filter="AnKing Step Deck", exam_scope="all")
                self.assertEqual(payload["summary"]["due_cards"], 1)
                cardio = next(n for n in payload["nodes"] if n["id"] == "L1:Cardiology")
                self.assertEqual(cardio["due_cards"], 1)

                key = _col_cache_key(None, col, "AnKing Step Deck", "all")
                self.assertEqual(len(key), 7)
                self.assertEqual(key[4], today)
            finally:
                col.close()

    @unittest.skipUnless(HAS_ANKI, "Requires Anki backend")
    def test_filtered_deck_cards_remain_mapped_to_home_deck_and_hy_query_matches_all_variants(self):
        with tempfile.TemporaryDirectory() as td:
            col = Collection(os.path.join(td, "collection.anki2"))
            try:
                model = col.models.by_name("Basic")
                did = col.decks.id("AnKing Step Deck")

                # Active card that will be pulled into a Filtered Practice Deck
                n1 = col.new_note(model)
                n1["Front"] = "Heart failure GDMT"
                n1["Back"] = "ARNI beta blocker"
                n1.tags = ["#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_Heart_Failure"]
                col.add_note(n1, did)

                # Suspended Step 1 ^HighYield card
                n2 = col.new_note(model)
                n2["Front"] = "Step 1 caret HY"
                n2["Back"] = "Ans"
                n2.tags = [
                    "#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_Heart_Failure",
                    "#AK_Step1_v12::^HighYield::1-HighYield",
                ]
                col.add_note(n2, did)
                c2 = n2.cards()[0]
                c2.queue = -1
                col.update_card(c2)

                # Suspended Step 2 #Low/HighYield card
                n3 = col.new_note(model)
                n3["Front"] = "Step 2 HY"
                n3["Back"] = "Ans"
                n3.tags = [
                    "#AK_Step2_v12::#Subjects::Cardiology::01_Heart_Failure",
                    "#AK_Step2_v12::#Low/HighYield::2-RelativelyHighYield",
                ]
                col.add_note(n3, did)
                c3 = n3.cards()[0]
                c3.queue = -1
                col.update_card(c3)

                # Pull n1 into a live Filtered Practice Deck (sets card.did = filtered, card.odid = AnKing Step Deck)
                made = start_deck(col, "Cardiology", '"deck:AnKing Step Deck"')
                self.assertEqual(made.count, 1)
                self.assertGreater(made.did, 0)

                # Rebuild Atlas WHILE card n1 sits inside the Filtered Deck -> n1 MUST NOT vanish from AnKing Step Deck!
                payload = build_atlas_from_col(col, deck_filter="AnKing Step Deck", exam_scope="all")
                cardio = next(n for n in payload["nodes"] if n["id"] == "L1:Cardiology")
                self.assertEqual(cardio["total"], 3)
                self.assertEqual(cardio["hy_suspended"], 2)

                # Verify hy_suspended Browser query ACTUALLY matches BOTH Step 1 ^HighYield AND Step 2 #Low/HighYield!
                hy_matches = col.find_cards(cardio["queries"]["hy_suspended"])
                self.assertEqual(len(hy_matches), 2, msg=f"Query failed: {cardio['queries']['hy_suspended']}")
            finally:
                col.close()


try:
    import PyQt6.QtWebEngineWidgets  # noqa: F401
    from PyQt6.QtCore import QEventLoop, QTimer
    from PyQt6.QtWebEngineCore import QWebEnginePage
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QApplication

    _QT_APP = QApplication.instance() or QApplication(sys.argv)
    HAS_PYQT = True
except ImportError:
    _QT_APP = None
    QWebEnginePage = object  # type: ignore[assignment,misc]
    HAS_PYQT = False


class _ConsoleAuditPage(QWebEnginePage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.console_issues: list[tuple[str, int, str]] = []

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceId):  # type: ignore[override]
        lvl_name = getattr(level, "name", str(level))
        if "Error" in lvl_name or "Warning" in lvl_name:
            self.console_issues.append((lvl_name, int(lineNumber), str(message)))


class TestAuditedUiBehavior(unittest.TestCase):
    @unittest.skipUnless(HAS_PYQT, "Requires PyQt6/WebEngine")
    def test_overlay_union_recent7d_adaptive_practice_unmapped_and_related_topics(self):
        from anki_atlas.window import build_page_parts

        now_ms = 1_750_000_000_000
        day = 86_400_000
        notes = [
            # 120 active cards in Cardiology (triggers split Practice 50 button) + both Pathoma & UWorld on note 1
            (
                1,
                "#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_Heart_Failure "
                "#AK_Step1_v12::#Pathoma::Cardio #AK_Step1_v12::#UWorld::Step1::1",
                "Heart failure triggers RAAS aldosterone remodeling loop diuretics proteinuria edema.\x1fFurosemide.",
            ),
            # 12 active cards in Renal (<=100 -> direct 1-click Practice 12 button), reviewed 14d ago (NOT 7d!)
            (
                2,
                "#AK_Step1_v12::#FirstAid::14_Renal::02_Pathology::01_Glomerular "
                "#AK_Step1_v12::#Pathoma::Renal",
                "Nephrotic syndrome causes proteinuria edema remodeling aldosterone.\x1fLoop diuretics.",
            ),
            # Unmapped note (no FirstAid/Step2 tag)
            (3, "loose_tag", "Unmapped lecture card"),
        ]
        cards = []
        # 120 active cards on note 1 (reviewed 2 days ago -> in 7d)
        revlog = {}
        for i in range(120):
            cid = 1000 + i
            cards.append((cid, 1, 1, 2, 30, 0, 2500))
            if i == 0:
                revlog[cid] = now_ms - 2 * day
        # 12 active cards on note 2 (reviewed 14 days ago -> 30d ONLY, NOT 7d!)
        for i in range(12):
            cid = 2000 + i
            cards.append((cid, 2, 1, 2, 30, 0, 2500))
            if i == 0:
                revlog[cid] = now_ms - 14 * day
        # 2 unmapped cards
        cards.append((3001, 3, 1, 0, 0, 0, 0))
        cards.append((3002, 3, 1, 0, 0, 0, 0))

        payload = build_graph(
            notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck", revlog_recent=revlog, now_ms=now_ms
        )
        head_html, body_html = build_page_parts()
        html = (
            '<!doctype html><html class="night-mode"><head>'
            f"{head_html}"
            '<script>window.__pycmds=[]; window.pycmd=function(c){window.__pycmds.push(c);};</script>'
            f'</head><body class="nightMode">{body_html}</body></html>'
        )

        view = QWebEngineView()
        page = QWebEnginePage(view)
        view.setPage(page)
        view.resize(1340, 860)
        view.show()

        loop = QEventLoop()
        page.loadFinished.connect(lambda _ok: loop.quit())
        page.setHtml(html)
        loop.exec()
        page.loadFinished.disconnect()

        def eval_js(code: str):
            out = []
            ev = QEventLoop()
            page.runJavaScript(code, lambda v: (out.append(v), ev.quit()))
            ev.exec()
            return out[0] if out else None

        res = eval_js(f"""(() => {{
            window.atlasInitPrefs({{night_mode: true, view_mode: "grid", palette: "default"}});
            window.atlasReceiveGraph({json.dumps(payload)});

            // 1. Unmapped cards footer link appears and fires Browser command
            const unmappedBtn = document.getElementById("hud-unmapped-btn");
            const unmappedText = unmappedBtn ? unmappedBtn.textContent : "";
            if (unmappedBtn) unmappedBtn.click();

            // 2. Selecting Pathoma + UWorld must show exact union=120 on Cardiology (NOT 240!)
            document.getElementById("btn-overlay-menu").click();
            const cbs = Array.from(document.querySelectorAll(".ov-checkbox"));
            for (const cb of cbs) cb.click();
            document.getElementById("tab-subjects").click();
            const cardioDockMetric = document.querySelector('#dock-list [data-jump="L1:Cardiology"] .subj-pct')?.textContent?.trim();
            document.getElementById("btn-overlay-clear")?.click();
            document.body.click();

            // 3. Study / Practice button: always the whole topic, the arrow is always there, a typed number limits it
            window.atlasLocateNode("L1:Cardiology");
            const hasSplitOnLarge = Boolean(document.getElementById("deck-caret"));
            const largeBtnText = document.getElementById("deck-go")?.textContent?.trim() || "";
            document.getElementById("deck-caret")?.click();
            const howMany = document.getElementById("deck-limit");
            howMany.value = "100";
            howMany.dispatchEvent(new Event("input"));
            document.getElementById("deck-start")?.click();

            window.atlasLocateNode("L1:Renal");
            const hasSplitOnSmall = Boolean(document.getElementById("deck-caret"));
            const smallBtnText = document.getElementById("deck-go")?.textContent?.trim() || "";

            // 4. Related Topics in Inspector has clickable Cards button (zero concept edges on canvas)
            document.getElementById("ins-tab-conn")?.click();
            const connText = document.getElementById("ins-body").textContent;
            const relatedHasBrowse = Boolean(document.querySelector('#ins-body .neighbor-row [data-browser]'));

            // 5. recent_7d spotlight must dim Renal (14d ago, rev_7d=0) while keeping Cardiology (2d ago, rev_7d=1) active
            document.getElementById("ins-close").click();
            document.querySelector('#grid-view [data-grid-drill=""]')?.click();
            const sp = document.getElementById("spotlight-select");
            sp.value = "recent_7d";
            sp.dispatchEvent(new Event("change"));
            const cardsByTitle = {{}};
            for (const card of document.querySelectorAll(".grid-subj-card")) {{
                const title = card.querySelector(".grid-subj-title-row span")?.textContent?.trim();
                cardsByTitle[title] = card.classList.contains("dimmed");
            }}

            return {{
                unmappedText,
                cardioDockMetric,
                hasSplitOnLarge,
                largeBtnText,
                hasSplitOnSmall,
                smallBtnText,
                connText,
                relatedHasBrowse,
                cardsByTitle,
                pycmds: window.__pycmds,
            }};
        }})()""")

        self.assertIsNotNone(res)
        self.assertIn("2 untagged cards", res["unmappedText"])
        self.assertEqual(res["cardioDockMetric"], "120")
        self.assertTrue(res["hasSplitOnLarge"])
        self.assertEqual(res["largeBtnText"], "Practice 120")
        self.assertTrue(res["hasSplitOnSmall"])
        self.assertEqual(res["smallBtnText"], "Practice 12")
        self.assertIn("Related Topics", res["connText"])
        self.assertTrue(res["relatedHasBrowse"])
        self.assertFalse(res["cardsByTitle"].get("Cardiology", True))
        self.assertTrue(res["cardsByTitle"].get("Renal", False))
        self.assertTrue(any('"limit":100' in c for c in res["pycmds"] if c.startswith("atlas:deck_start:")))
        self._view = view
        _QT_APP.processEvents()

    @unittest.skipUnless(HAS_PYQT, "Requires PyQt6/WebEngine")
    def test_phase2_theme_palettes_due_sort_instant_gaps_esc_and_search_kb(self):
        from anki_atlas.window import build_page_parts

        notes = [
            # Cardiology: 130 cards, 110 due today (triggers split Practice Due 50!), 20 suspended in Pathoma
            (
                1,
                "#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_Heart_Failure "
                "#AK_Step1_v12::#Pathoma::Cardio #AK_Step1_v12::#UWorld::Step1::10",
                "Heart failure RAAS edema",
            ),
            # Renal-only: 40 cards, 35 suspended in BnB, 5 active weak (lapses=4), 0 due
            (
                2,
                "#AK_Step1_v12::#FirstAid::14_Renal::02_Pathology::01_Glomerular "
                "#AK_Step1_v12::#B&B::Renal",
                "Nephrotic edema proteinuria",
            ),
            # Shared bridge note between Cardiology and Renal (2 active cards)
            (
                4,
                "#AK_Step1_v12::#FirstAid::14_Renal::02_Pathology::01_Glomerular "
                "#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_Heart_Failure",
                "Cardiorenal syndrome bridge",
            ),
            # Neuro: 15 cards, 100% new (unstudied -> Anki Blue!)
            (
                3,
                "#AK_Step1_v12::#FirstAid::12_Neurology::01_Anatomy::01_Cranial_Nerves",
                "Cranial nerve III oculomotor",
            ),
        ]
        cards = []
        due_cids = set()
        for i in range(110):
            cid = 1000 + i
            cards.append((cid, 1, 1, 2, 25, 0, 2500))
            due_cids.add(cid)
        for i in range(20):
            cards.append((1200 + i, 1, 1, -1, 0, 0, 0))
        for i in range(35):
            cards.append((2000 + i, 2, 1, -1, 0, 0, 0))
        for i in range(5):
            cards.append((2100 + i, 2, 1, 2, 10, 4, 1800))  # weak
        for i in range(2):
            cards.append((2500 + i, 4, 1, 2, 30, 0, 2500))  # shared bridge cards
        for i in range(15):
            cards.append((3000 + i, 3, 1, 0, 0, 0, 0))  # new

        payload = build_graph(
            notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck", due_cids=due_cids
        )
        head_html, body_html = build_page_parts()
        # Exact Anki dark-mode HTML shell (note underscore night_mode!)
        html = (
            '<!doctype html><html class="night_mode"><head>'
            f"{head_html}"
            '<script>window.__pycmds=[]; window.pycmd=function(c){window.__pycmds.push(c);};</script>'
            f'</head><body class="nightMode">{body_html}</body></html>'
        )

        view = QWebEngineView()
        page = _ConsoleAuditPage(view)
        view.setPage(page)
        view.resize(1280, 820)
        view.show()

        loop = QEventLoop()
        page.loadFinished.connect(lambda _ok: loop.quit())
        page.setHtml(html)
        loop.exec()
        page.loadFinished.disconnect()

        def eval_js(code: str):
            out = []
            ev = QEventLoop()
            page.runJavaScript(code, lambda v: (out.append(v), ev.quit()))
            ev.exec()
            return out[0] if out else None

        res = eval_js(f"""(() => {{
            window.__atlasNoIdleDrift = true;
            window.atlasInitPrefs({{night_mode: true, theme: "auto", view_mode: "grid", palette: "anki"}});
            window.atlasReceiveGraph({json.dumps(payload)});

            // 1. Theme toggle must override Anki's underscore night_mode class!
            const darkAutoBg = getComputedStyle(document.body).backgroundColor;
            document.getElementById("btn-menu-trigger").click();
            document.querySelector('.theme-opt[data-theme="light"]').click();
            const lightOverrideBg = getComputedStyle(document.body).backgroundColor;
            const lightHtmlHasNightUnderscore = document.documentElement.classList.contains("night_mode");
            document.querySelector('.theme-opt[data-theme="dark"]').click();
            const darkOverrideBg = getComputedStyle(document.body).backgroundColor;
            document.querySelector('.theme-opt[data-theme="auto"]').click();

            // 2. All 4 palettes switch tokens cleanly (Anki has yellow suspended + blue new + violet overlay)
            const ankiSusp = getComputedStyle(document.body).getPropertyValue("--c-suspended").trim();
            const ankiNew = getComputedStyle(document.body).getPropertyValue("--c-new").trim();
            const ankiOv = getComputedStyle(document.body).getPropertyValue("--c-overlay").trim();
            document.querySelector('.pal-opt[data-palette="minimal"]').click();
            const minNew = getComputedStyle(document.body).getPropertyValue("--c-new").trim();
            document.querySelector('.pal-opt[data-palette="pastel"]').click();
            const pastelBg = getComputedStyle(document.body).backgroundColor;
            document.querySelector('.pal-opt[data-palette="colorblind"]').click();
            const cbNew = getComputedStyle(document.body).getPropertyValue("--c-new").trim();
            document.querySelector('.pal-opt[data-palette="anki"]').click();
            document.body.click();

            // 3. Grid Sort control reorders subject cards accurately
            const getCardOrder = () => Array.from(document.querySelectorAll(".grid-subj-card .grid-subj-title-row > span:first-child")).map((el) => el.textContent.trim());
            const sortEl = document.getElementById("grid-sort");
            sortEl.value = "suspended";
            sortEl.dispatchEvent(new Event("change"));
            const orderSusp = getCardOrder();
            const sortEl2 = document.getElementById("grid-sort");
            sortEl2.value = "weak";
            sortEl2.dispatchEvent(new Event("change"));
            const orderWeak = getCardOrder();
            const sortEl3 = document.getElementById("grid-sort");
            sortEl3.value = "due";
            sortEl3.dispatchEvent(new Event("change"));
            const orderDue = getCardOrder();
            const sortEl4 = document.getElementById("grid-sort");
            sortEl4.value = "mastery_asc";
            sortEl4.dispatchEvent(new Event("change"));
            const orderMasteryAsc = getCardOrder();
            const sortEl5 = document.getElementById("grid-sort");
            sortEl5.value = "smart";
            sortEl5.dispatchEvent(new Event("change"));

            // 4. Instant Resource Gaps strip renders immediately BEFORE async atlasReceiveNodeDetails arrives
            window.atlasLocateNode("L1:Renal");
            const instantResText = document.getElementById("ins-body").textContent;
            const instantPill = document.querySelector("#ins-body .res-gaps-box .stat-pill");
            const beforeBrowser = window.__pycmds.length;
            if (instantPill) instantPill.click();
            const resGapBrowserCmd = window.__pycmds.slice(beforeBrowser).find((c) => c.startsWith("atlas:browser:")) || "";

            // 5. Due Today filter + Tag Highlight overlay combo -> the button takes only due cards with that tag
            const sp = document.getElementById("spotlight-select");
            sp.value = "due";
            sp.dispatchEvent(new Event("change"));
            const dueTabLabel = document.getElementById("tab-priority").textContent.trim();
            document.getElementById("btn-overlay-menu").click();
            const pathomaCb = Array.from(document.querySelectorAll(".ov-checkbox")).find((c) => c.closest(".ov-check-row").textContent.includes("Pathoma"));
            if (pathomaCb) pathomaCb.click();
            document.body.click();
            window.atlasLocateNode("L1:Cardiology");
            // atlasLocateNode clears spotlight/overlays -> re-enable both to test live combo on selected node
            sp.value = "due";
            sp.dispatchEvent(new Event("change"));
            document.getElementById("btn-overlay-menu").click();
            const pathomaCb2 = Array.from(document.querySelectorAll(".ov-checkbox")).find((c) => c.closest(".ov-check-row").textContent.includes("Pathoma"));
            if (pathomaCb2) pathomaCb2.click();
            document.body.click();
            const duePrimaryText = document.getElementById("act-due")?.textContent?.trim() || "";
            const duePracticeText = document.getElementById("deck-go")?.textContent?.trim() || "";
            const beforeCram = window.__pycmds.length;
            document.getElementById("deck-go")?.click();
            const dueCramCmd = window.__pycmds.slice(beforeCram).find((c) => c.startsWith("atlas:deck_start:")) || "";
            document.getElementById("btn-overlay-menu").click();
            document.getElementById("btn-overlay-clear")?.click();
            document.body.click();
            sp.value = "all";
            sp.dispatchEvent(new Event("change"));

            // 6. Smarter Esc steps back L2 -> L1 -> All Subjects in Grid (and keeps Inspector closed if closed)
            document.querySelector('#grid-view [data-grid-drill=""]')?.click();
            document.querySelector('#grid-view [data-grid-drill="L1:Cardiology"]')?.click();
            const l2Btn = document.querySelector('#grid-view .grid-tile[data-grid-jump]');
            if (l2Btn) l2Btn.click();
            const crumbAtL2 = document.querySelector(".grid-crumbs")?.textContent || "";
            window.dispatchEvent(new KeyboardEvent("keydown", {{ key: "Escape" }}));
            const crumbAfterEsc1 = document.querySelector(".grid-crumbs")?.textContent || "";
            document.getElementById("ins-close").click(); // close Inspector while at L1
            window.dispatchEvent(new KeyboardEvent("keydown", {{ key: "Escape" }}));
            const crumbAfterEsc2 = document.querySelector(".grid-crumbs")?.textContent || "";
            const insStillClosed = document.getElementById("inspector").classList.contains("hidden");

            // 7. Search ArrowDown / ArrowUp / Enter keyboard navigation
            const sInput = document.getElementById("search-input");
            sInput.focus();
            sInput.value = "a";
            sInput.dispatchEvent(new Event("input"));
            window.dispatchEvent(new KeyboardEvent("keydown", {{ key: "ArrowDown" }}));
            const firstKbTitle = document.querySelector("#search-results .search-item.kb-active .search-item-title")?.textContent?.trim() || "";
            window.dispatchEvent(new KeyboardEvent("keydown", {{ key: "ArrowDown" }}));
            const secondKbTitle = document.querySelector("#search-results .search-item.kb-active .search-item-title")?.textContent?.trim() || "";
            window.dispatchEvent(new KeyboardEvent("keydown", {{ key: "Enter" }}));
            const jumpedTitle = document.getElementById("ins-title")?.textContent?.trim() || "";
            const searchClosedAfterEnter = document.getElementById("search-results").classList.contains("hidden");

            // 8. Exercise 2D and 3D canvas draw paths with cluster rings + active bridge pills
            document.querySelector('[data-view="2d"]').click();
            document.querySelector('[data-view="3d"]').click();

            return {{
                darkAutoBg,
                lightOverrideBg,
                lightHtmlHasNightUnderscore,
                darkOverrideBg,
                ankiSusp,
                ankiNew,
                ankiOv,
                minNew,
                pastelBg,
                cbNew,
                orderSusp,
                orderWeak,
                orderDue,
                orderMasteryAsc,
                instantResText,
                resGapBrowserCmd,
                dueTabLabel,
                duePrimaryText,
                duePracticeText,
                dueCramCmd,
                crumbAtL2,
                crumbAfterEsc1,
                crumbAfterEsc2,
                insStillClosed,
                firstKbTitle,
                secondKbTitle,
                jumpedTitle,
                searchClosedAfterEnter,
            }};
        }})()""")

        # Tick one animation frame so canvas drawFrame executes in Chromium
        wait_loop = QEventLoop()
        QTimer.singleShot(80, wait_loop.quit)
        wait_loop.exec()

        self.assertEqual(page.console_issues, [], msg=f"JS console issues: {page.console_issues}")
        self.assertIsNotNone(res)
        self.assertEqual(res["darkAutoBg"], "rgb(9, 9, 11)")
        self.assertEqual(res["lightOverrideBg"], "rgb(250, 250, 250)")
        self.assertFalse(res["lightHtmlHasNightUnderscore"])
        self.assertEqual(res["darkOverrideBg"], "rgb(9, 9, 11)")
        self.assertEqual(res["ankiSusp"], "#facc15")
        self.assertEqual(res["ankiNew"], "#60a5fa")
        self.assertEqual(res["ankiOv"], "#a78bfa")
        self.assertNotEqual(res["ankiNew"], res["minNew"])
        self.assertNotEqual(res["ankiNew"], res["cbNew"])
        self.assertEqual(res["pastelBg"], "rgb(30, 30, 46)")
        self.assertEqual(res["orderSusp"][0], "Renal")
        self.assertEqual(res["orderWeak"][0], "Renal")
        self.assertEqual(res["orderDue"][0], "Cardiology")
        self.assertEqual(res["orderMasteryAsc"][0], "Neurology")
        self.assertIn("Suspended Cards by Resource", res["instantResText"])
        self.assertIn("Boards & Beyond", res["instantResText"])
        self.assertIn("is:suspended", res["resGapBrowserCmd"])
        self.assertEqual(res["dueTabLabel"], "Due")
        self.assertIn("Due (110)", res["duePrimaryText"])
        self.assertEqual(res["duePracticeText"], "Practice 110")
        self.assertIn('"scope":"due"', res["dueCramCmd"])
        self.assertIn("Pathoma", res["dueCramCmd"])
        self.assertIn("Pathology", res["crumbAtL2"])
        self.assertNotIn("Pathology", res["crumbAfterEsc1"])
        self.assertIn("Cardiology", res["crumbAfterEsc1"])
        self.assertIn("All Subjects", res["crumbAfterEsc2"])
        self.assertTrue(res["insStillClosed"])
        self.assertTrue(res["firstKbTitle"])
        self.assertNotEqual(res["firstKbTitle"], res["secondKbTitle"])
        self.assertEqual(res["jumpedTitle"], res["secondKbTitle"])
        self.assertTrue(res["searchClosedAfterEnter"])
        self._p2_view = view
        _QT_APP.processEvents()

    @unittest.skipUnless(HAS_PYQT, "Requires PyQt6/WebEngine")
    def test_edge_cases_empty_deck_and_single_node_zero_bridges(self):
        from anki_atlas.window import build_page_parts

        # 1. Truly empty deck (0 notes, 0 cards -> 0 nodes)
        empty_payload = build_graph(
            [],
            [],
            {1: "Empty Deck"},
            deck_filter="Empty Deck",
        )
        # 2. Single-node deck (1 L1 node, 0 children, 0 bridges)
        single_payload = build_graph(
            [(1, "SoloTopic", "Single card")],
            [(10, 1, 1, 2, 30, 0, 2500)],
            {1: "Solo Deck"},
            deck_filter="Solo Deck",
        )

        head_html, body_html = build_page_parts()
        html = (
            '<!doctype html><html class="night_mode"><head>'
            f"{head_html}"
            '<script>window.__pycmds=[]; window.pycmd=function(c){window.__pycmds.push(c);};</script>'
            f'</head><body class="nightMode">{body_html}</body></html>'
        )
        view = QWebEngineView()
        page = _ConsoleAuditPage(view)
        view.setPage(page)
        view.resize(900, 640)
        view.show()

        loop = QEventLoop()
        page.loadFinished.connect(lambda _ok: loop.quit())
        page.setHtml(html)
        loop.exec()
        page.loadFinished.disconnect()

        def eval_js(code: str):
            out = []
            ev = QEventLoop()
            page.runJavaScript(code, lambda v: (out.append(v), ev.quit()))
            ev.exec()
            return out[0] if out else None

        res = eval_js(f"""(() => {{
            window.__atlasNoIdleDrift = true;
            window.atlasInitPrefs({{night_mode: true, theme: "auto", view_mode: "grid", palette: "anki"}});
            window.atlasReceiveGraph({json.dumps(empty_payload)});
            const emptyGridText = document.querySelector(".grid-empty")?.textContent || "";
            document.querySelector('[data-view="2d"]').click();
            document.querySelector('[data-view="3d"]').click();
            document.querySelector('[data-view="grid"]').click();

            window.atlasReceiveGraph({json.dumps(single_payload)});
            const singleCards = document.querySelectorAll(".grid-subj-card").length;
            const singleSortHidden = !document.getElementById("grid-sort");
            document.querySelector(".grid-subj-head")?.click();
            const singleInsText = document.getElementById("ins-body")?.textContent || "";
            document.querySelector('[data-view="2d"]').click();
            document.querySelector('[data-view="3d"]').click();
            return {{ emptyGridText, singleCards, singleSortHidden, singleInsText }};
        }})()""")

        wait_loop = QEventLoop()
        QTimer.singleShot(80, wait_loop.quit)
        wait_loop.exec()

        self.assertEqual(page.console_issues, [], msg=f"JS console issues: {page.console_issues}")
        self.assertIn("No mapped topics", res["emptyGridText"])
        self.assertEqual(res["singleCards"], 1)
        self.assertTrue(res["singleSortHidden"])
        self.assertIn("No cross-topic bridges", res["singleInsText"])
        self._edge_view = view
        _QT_APP.processEvents()

    @unittest.skipUnless(HAS_PYQT, "Requires PyQt6/WebEngine")
    def test_deep_audit_ui_edge_cases(self):
        from anki_atlas.window import build_page_parts

        notes = [
            # 1. Mixed 52% new / 48% mature -> MUST be In Progress (NOT New!)
            (1, "#AK_Step1_v12::#FirstAid::07_Cardiovascular::04_Pathology::01_Heart_Failure #AK_Step1_v12::#Pathoma::Cardio", "HF"),
            # 2. 100% new -> MUST be New (step 0)
            (2, "#AK_Step1_v12::#FirstAid::12_Neurology::01_Anatomy::01_Cranial", "CN"),
            # 3. 75% mature -> MUST be Mastered (step 4)
            (3, "#AK_Step1_v12::#FirstAid::01_Biochem::05_Nutrition::01_Vitamins", "VitD"),
            # 4. 100% suspended + Pathoma -> MUST be Suspended even with Pathoma active!
            (4, "#AK_Step1_v12::#FirstAid::11_MSK::02_Pathology::01_Osteo #AK_Step1_v12::#Pathoma::MSK", "Osteo"),
        ]
        cards = []
        due_cids = set()
        # Note 1: 52 new, 43 mature, 5 young that are weak & due (mature cards never count as weak)
        for i in range(52):
            cards.append((1000 + i, 1, 1, 0, 0, 0, 0))
        for i in range(48):
            cid = 1100 + i
            cards.append((cid, 1, 1, 2, 10 if i < 5 else 30, 3 if i < 5 else 0, 2500))
            if i < 5:
                due_cids.add(cid)
        # Note 2: 20 new
        for i in range(20):
            cards.append((2000 + i, 2, 1, 0, 0, 0, 0))
        # Note 3: 15 mature, 5 new (75% mature -> Mastered!)
        for i in range(15):
            cards.append((3000 + i, 3, 1, 2, 35, 0, 2500))
        for i in range(5):
            cards.append((3100 + i, 3, 1, 0, 0, 0, 0))
        # Note 4: 26 suspended
        for i in range(26):
            cards.append((4000 + i, 4, 1, -1, 0, 0, 0))

        payload = build_graph(notes, cards, {1: "AnKing Step Deck"}, deck_filter="AnKing Step Deck", due_cids=due_cids)
        head_html, body_html = build_page_parts()
        html = (
            '<!doctype html><html class="night_mode"><head>'
            f"{head_html}"
            '<script>window.__pycmds=[]; window.pycmd=function(c){window.__pycmds.push(c);};</script>'
            f'</head><body class="nightMode">{body_html}</body></html>'
        )

        view = QWebEngineView()
        page = _ConsoleAuditPage(view)
        view.setPage(page)
        view.resize(1280, 820)
        view.show()

        loop = QEventLoop()
        page.loadFinished.connect(lambda _ok: loop.quit())
        page.setHtml(html)
        loop.exec()
        page.loadFinished.disconnect()

        def eval_js(code: str):
            out = []
            ev = QEventLoop()
            page.runJavaScript(code, lambda v: (out.append(v), ev.quit()))
            ev.exec()
            return out[0] if out else None

        res = eval_js(f"""(() => {{
            window.__atlasNoIdleDrift = true;
            window.atlasInitPrefs({{night_mode: true, theme: "auto", view_mode: "grid", palette: "anki"}});
            window.atlasReceiveGraph({json.dumps(payload)});

            const cardDimMap = () => {{
                const m = {{}};
                for (const c of document.querySelectorAll(".grid-subj-card")) {{
                    const t = c.querySelector(".grid-subj-title-row > span:first-child")?.textContent?.trim();
                    m[t] = c.classList.contains("dimmed");
                }}
                return m;
            }};

            // 1. Exact 1-to-1 Legend chip partition
            document.querySelector('.state-chip[data-state="new"]').click();
            const newFilter = cardDimMap();
            document.querySelector('.state-chip[data-state="progress"]').click();
            const progFilter = cardDimMap();
            document.querySelector('.state-chip[data-state="mature"]').click();
            const matFilter = cardDimMap();
            document.querySelector('.state-chip[data-state="suspended"]').click();
            const suspFilter = cardDimMap();
            document.getElementById("grid-clear-filters")?.click();

            // 2. Focus Banner in Grid adds .has-focus-banner and clicking All breadcrumb cleanly exits focus!
            document.querySelector('#dock-list [data-isolate="L1:Cardiology"]')?.click();
            const hasFocusPad = document.getElementById("grid-view").classList.contains("has-focus-banner");
            document.querySelector('#grid-view [data-grid-drill=""]')?.click();
            const focusExitedOnAll = document.getElementById("focus-banner").classList.contains("hidden");
            const backAtAllSubjects = (document.querySelector(".grid-crumbs")?.textContent || "").includes("All Subjects");

            // 3. Combined Due Today + Pathoma Tag Highlight:
            //    - Tagged dock excludes 0-due Osteo
            //    - HUD mentions both Pathoma + Due Today
            //    - Osteo (100% suspended) offers its suspended cards instead of a dead end
            const sp = document.getElementById("spotlight-select");
            sp.value = "due";
            sp.dispatchEvent(new Event("change"));
            document.getElementById("btn-overlay-menu").click();
            document.querySelector(".ov-checkbox")?.click();
            document.body.click();
            const dockTextsCombo = Array.from(document.querySelectorAll("#dock-list .subj-name")).map((e) => e.textContent.trim());
            const hudCombo = document.getElementById("hud-stats").textContent;
            document.querySelector('#grid-view [data-grid-drill="L1:MSK"]')?.click();
            const askedOsteo = window.__pycmds.filter((c) => c.startsWith("atlas:deck_counts:")).pop();
            window.atlasReceiveDeckCounts(JSON.parse(askedOsteo.slice("atlas:deck_counts:".length)).key, {{ due: [0, 0, 0, 0], new: [0, 0, 7, 0], later: [0, 0, 0, 0], buried: 0, held: 0 }});
            const osteoPracticeWithOv = document.getElementById("deck-go")?.textContent?.trim() || "";
            const noDupHudClearInGrid = !document.getElementById("hud-clear-filters");
            document.getElementById("grid-clear-filters")?.click();
            const clearedSp = document.getElementById("spotlight-select").value;
            const clearedOvLabel = document.getElementById("btn-overlay-menu").textContent.trim();

            // 4. Inspector Subtopics honors Weak filter + Clear Filters appears in HUD when in 2D
            sp.value = "weak";
            sp.dispatchEvent(new Event("change"));
            document.querySelector('#grid-view [data-grid-drill=""]')?.click();
            document.querySelector('#dock-list [data-jump]')?.click();
            document.getElementById("tab-subjects").click();
            document.querySelector('#dock-list [data-jump="L1:Cardiology"]')?.click();
            const subtopicBadgeWeak = document.querySelector("#ins-body .drill-badge")?.textContent?.trim() || "";
            const subtopicQueryWeak = document.querySelector("#ins-body .drill-row [data-browser]")?.getAttribute("data-browser") || "";
            document.querySelector('[data-view="2d"]').click();
            document.getElementById("hud-clear-filters")?.click();
            document.querySelector('[data-view="grid"]').click();

            // 5. Scroll & blur dismiss hover cards
            const insBody = document.getElementById("ins-body");
            insBody.scrollTop = 120;
            document.querySelector('#dock-list [data-jump="L1:Biochemistry"]')?.click();
            const insScrollAfterSwitch = insBody.scrollTop;

            return {{
                newFilter,
                progFilter,
                matFilter,
                suspFilter,
                hasFocusPad,
                focusExitedOnAll,
                backAtAllSubjects,
                dockTextsCombo,
                hudCombo,
                osteoPracticeWithOv,
                noDupHudClearInGrid,
                clearedSp,
                clearedOvLabel,
                subtopicBadgeWeak,
                subtopicQueryWeak,
                insScrollAfterSwitch,
            }};
        }})()""")

        self.assertEqual(page.console_issues, [], msg=f"JS console issues: {page.console_issues}")
        # New chip: ONLY Neurology (100% new) un-dimmed; Cardiology (52% new / 48% mature) IS dimmed!
        self.assertFalse(res["newFilter"]["Neurology"])
        self.assertTrue(res["newFilter"]["Cardiology"])
        # Progress chip: ONLY Cardiology un-dimmed
        self.assertFalse(res["progFilter"]["Cardiology"])
        self.assertTrue(res["progFilter"]["Neurology"])
        self.assertTrue(res["progFilter"]["Biochemistry"])
        # Mastered chip: ONLY Biochemistry (75% mature) un-dimmed
        self.assertFalse(res["matFilter"]["Biochemistry"])
        self.assertTrue(res["matFilter"]["Cardiology"])
        # Suspended chip: ONLY MSK un-dimmed
        self.assertFalse(res["suspFilter"]["MSK"])
        self.assertTrue(res["suspFilter"]["Neurology"])
        # Focus banner padding & All breadcrumb exits focus
        self.assertTrue(res["hasFocusPad"])
        self.assertTrue(res["focusExitedOnAll"])
        self.assertTrue(res["backAtAllSubjects"])
        # Combined filter + overlay consistency + fully suspended topic + Clear Filters
        self.assertNotIn("Osteo", res["dockTextsCombo"])
        self.assertIn("Pathoma + Due Today", res["hudCombo"])
        self.assertEqual(res["osteoPracticeWithOv"], "Practice 7")  # suspended cards are offered, no dead end
        self.assertTrue(res["noDupHudClearInGrid"])
        self.assertEqual(res["clearedSp"], "all")
        self.assertEqual(res["clearedOvLabel"], "Tags")
        # Inspector Subtopics honors Weak filter
        self.assertEqual(res["subtopicBadgeWeak"], "5 weak")
        self.assertIn("prop:lapses>=2", res["subtopicQueryWeak"])
        # Inspector scroll resets on topic switch
        self.assertEqual(res["insScrollAfterSwitch"], 0)
        self._audit2_view = view
        _QT_APP.processEvents()


if __name__ == "__main__":
    unittest.main(verbosity=2)
