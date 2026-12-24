"""One color per study state, filters that show few to many, and the calmer Grid (offscreen, real window).

  QT_QPA_PLATFORM=offscreen <Anki's Python> -m unittest tests.test_look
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
        from real_window import Rig, spin
    except ImportError:
        HAS_ANKI = False

A = "#AK_Step1_v12::#FirstAid::"


def seed(r):
    # One topic per study state, and one crowded topic with few to many weak cards
    r.add(f"{A}Cardiology::Anatomy::Fresh", 10)
    r.add(f"{A}Cardiology::Anatomy::Begun", 2, 60, 30)
    r.add(f"{A}Cardiology::Anatomy::Begun", 8)
    r.add(f"{A}Cardiology::Anatomy::Midway", 5, 60, 30)
    r.add(f"{A}Cardiology::Anatomy::Midway", 5)
    r.add(f"{A}Cardiology::Anatomy::Solid", 10, 60, 30)
    r.add(f"{A}Cardiology::Anatomy::Paused", 10, suspended=True)
    for i in range(12):
        ids = r.add(f"{A}Renal::Physiology::Kidney_{i:02d}", 14, 5, 2)
        r.col.db.execute(f"update cards set lapses = 4 where id in ({','.join(map(str, ids[: i + 1]))})")


@unittest.skipUnless(HAS_ANKI, "needs Anki's Python and QT_QPA_PLATFORM=offscreen")
class TestLook(unittest.TestCase):
    def setUp(self):
        self.r = Rig(seed)

    def tearDown(self):
        self.r.close()

    def pick(self, filter_name):
        self.r.js(
            f"(() => {{ const s = document.getElementById('spotlight-select'); s.value = '{filter_name}'; s.dispatchEvent(new Event('change')); }})()"
        )

    def test_a_state_has_one_color_everywhere(self):
        r = self.r
        r.topic("Cardiology")
        r.click(".grid-tile")
        look = "Object.fromEntries([...document.querySelectorAll('%s')].map((e) => [e.textContent.match(/[A-Z][a-z]+/)[0], getComputedStyle(e.querySelector('.lg-dot')).backgroundColor]))"
        legend = r.js(look % ".state-chip")
        panel = r.js(look % "#ins-body .drill-row")
        self.assertEqual(len(set(legend.values())), 5)
        pairs = {"Fresh": "New", "Begun": "Started", "Midway": "Halfway", "Solid": "Mastered", "Paused": "Suspended"}
        self.assertEqual(panel, {topic: legend[state] for topic, state in pairs.items()})

    def test_legend_finds_each_state(self):
        r = self.r
        r.topic("Cardiology")
        for state in ("new", "started", "halfway", "mature", "suspended"):
            r.click(f'[data-state="{state}"]')
            self.assertEqual(r.js(f"document.querySelector('[data-state={state}]').getAttribute('aria-pressed')"), "true")
            lit = r.js("[...document.querySelectorAll('.grid-mini-tile:not(.dimmed)')].length")
            self.assertEqual(lit, 1, state)

    def test_weak_filter_goes_from_few_to_many_and_so_does_the_legend(self):
        r = self.r
        self.assertFalse(r.shown("#legend-scale"))
        r.topic("Renal")
        self.pick("weak")
        self.assertIn("Few", r.text("#legend-scale"))
        self.assertFalse(r.shown(".state-chip"))
        rows = "[...document.querySelectorAll('#ins-body .drill-row .lg-dot')].map((e) => e.style.backgroundColor || e.style.background)"
        r.click(".grid-tile")
        shades = r.js(rows)
        steps = r.js("[...document.querySelectorAll('#legend-scale .lg-dot')].map((e) => e.style.backgroundColor || e.style.background)")
        self.assertEqual(shades[0], steps[3])  # most weak cards first
        self.assertEqual(shades[-1], steps[0])
        self.assertLessEqual(set(shades), set(steps))
        self.pick("all")
        self.assertTrue(r.shown(".state-chip"))

    def test_grid_says_how_many_topics_it_left_out(self):
        r = self.r
        self.assertTrue(r.wait("Boolean(document.querySelector('.grid-subj-card'))"))
        r.topic("Renal")
        self.assertEqual(r.js("document.querySelectorAll('.grid-mini-tile').length"), 7)
        self.assertEqual(r.text(".grid-more"), "5 more topics")
        r.click(".grid-more")
        self.assertEqual(r.js("document.querySelectorAll('.grid-tile').length"), 12)

    def test_map_hint_shows_once(self):
        r = self.r
        r.click('[data-view="2d"]')
        self.assertIn("scroll to zoom", r.text("#atlas-toast"))
        spin(100)
        self.assertTrue(r.mw.addonManager.cfg["map_hint_seen"])
        r.js("window.atlasToast('Something else')")
        r.click('[data-view="grid"]')
        r.click('[data-view="3d"]')
        self.assertEqual(r.text("#atlas-toast"), "Something else")

    def test_reduced_motion_is_honored(self):
        r = self.r
        r.js("window.__moved = []; for (const e of ['transitionrun', 'animationstart']) document.addEventListener(e, () => window.__moved.push(e), true)")
        go = "document.querySelector('.grid-subj-head').click()"
        r.js("document.body.classList.add('reduce-motion')")
        r.js(go)
        spin(200)
        self.assertEqual(r.js("window.__moved.length"), 0)
        r.js("document.body.classList.remove('reduce-motion'); document.getElementById('ins-close').click()")
        spin(300)
        self.assertGreater(r.js("window.__moved.length"), 0)


if __name__ == "__main__":
    unittest.main()
