"""Take the store pictures from the real window and a made-up deck (offscreen). Usage: make_listing_pictures.py <folder>"""

import os
import random
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_SCALE_FACTOR"] = "2"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
from real_window import Rig, spin  # noqa: E402

OUT = sys.argv[1]
FA = "#AK_Step1_v12::#FirstAid::"
RES = {
    "P": "#AK_Step1_v12::#Pathoma::07_Cardiac",
    "U": "#AK_Step1_v12::#UWorld::Step::1041",
    "B": "#AK_Step1_v12::#B&B::Cardiology",
    "S": "#AK_Step1_v12::#SketchyPharm::Cardio",
}
HY = "#AK_Step1_v12::#Low/HighYield::1-HighYield"
# subject::group::topic, mature, young, new, suspended, due among the learned, weak among the young
TOPICS = """
Cardiology::Pathology::Heart_Failure 78 24 6 12 23 6
Cardiology::Pathology::Arrhythmias 60 24 10 10 12 4
Cardiology::Pathology::Valvular_Disease 22 14 12 10 6 2
Cardiology::Pharm::Antihypertensives 34 14 0 2 5 2
Cardiology::Embryology::Heart_Development 0 0 26 2 0 0
Renal::Pathology::Glomerular_Disease 60 22 9 22 15 5
Renal::Physiology::Tubular_Transport 14 10 8 10 4 1
Renal::Pharm::Diuretics 26 6 0 8 3 0
Endocrine::Pathology::Thyroid_Disease 24 10 6 6 4 2
Endocrine::Physiology::Parathyroid_Hormone 26 8 2 2 3 0
Neurology::Pathology::Stroke 8 10 20 6 5 3
Neurology::Anatomy::Brainstem 4 4 22 4 1 1
Biochemistry::Nutrition::Vitamin_D 52 14 0 2 4 0
Pulmonology::Pathology::Obstructive_Disease 4 10 22 12 3 2
Microbiology::Bacteria::Gram_Positive 30 10 2 4 5 1
Pharmacology::Autonomics::Sympathomimetics 22 10 4 4 3 0
MSK_&_Derm::Pathology::Osteomalacia_&_Rickets 0 0 0 26 0 0
"""
BRIDGES = [("Cardiology::Pharm::Antihypertensives", "Renal::Pharm::Diuretics", 34),
           ("Cardiology::Pathology::Heart_Failure", "Renal::Physiology::Tubular_Transport", 12),
           ("Endocrine::Physiology::Parathyroid_Hormone", "Biochemistry::Nutrition::Vitamin_D", 18)]
FACTS = {
    "Vitamin D": ["Calcitriol (1,25-OH2 Vitamin D) increases intestinal calcium and phosphate absorption.",
                  "Vitamin D is hydroxylated to its active form in the proximal tubule of the kidney.",
                  "Vitamin D deficiency causes rickets in children and osteomalacia in adults.",
                  "25-hydroxyvitamin D is the best lab measure of vitamin D stores.",
                  "Fat malabsorption can cause vitamin D deficiency."],
    "Parathyroid Hormone": ["Parathyroid hormone activates 1-alpha-hydroxylase, which makes active Vitamin D."],
    "Heart Failure": ["An S3 gallop is an early sign of heart failure with reduced ejection fraction.",
                      "BNP is released from the ventricles when they are stretched."],
}


def seed(r):
    random.seed(7)
    model, col, home = r.col.models.by_name("Basic"), r.col, r.col.decks.id("AnKing Step Deck")
    partner = {}
    for a, b, n in BRIDGES:
        partner.setdefault(a, []).append((b, n))
    cards, suspended = [], []
    for line in TOPICS.strip().splitlines():
        path, *nums = line.rsplit(" ", 6)
        mature, young, new, susp, due, weak = map(int, nums)
        name = path.split("::")[-1].replace("_", " ")
        for i in range(mature + young + new + susp):
            note = col.new_note(model)
            facts = FACTS.get(name, [])
            note["Front"] = facts[i] if i < len(facts) else f"{name}: made-up fact {i + 1}"
            note["Back"] = "Example"
            note.tags = [FA + path] + [FA + b for b, n in partner.get(path, []) if i < n]
            if i % 3 == 0:
                note.tags.append(RES["P"] if "Pathology" in path else RES["B"])
            if i % 4 == 1 or i >= mature + young + new and i % 2:
                note.tags.append(RES["U"])
            if "Pharm" in path and i % 2:
                note.tags.append(RES["S"])
            if i % 5 < 2:
                note.tags.append(HY)
            col.add_note(note, home)
            k = note.cards()[0]
            if i < mature + young:
                k.type = k.queue = 2
                k.ivl = random.randint(30, 120) if i < mature else random.randint(4, 18)
                is_due = i >= mature + young - due
                k.due = col.sched.today + (-random.randint(0, 4) if is_due else random.randint(1, k.ivl))
                k.factor, k.reps, k.lapses = 2500, 6, 3 if mature <= i < mature + weak else 0
                cards.append(k)
            elif i >= mature + young + new:
                suspended.append(k.id)
    col.update_cards(cards)
    col.sched.suspend_cards(suspended)


CS = """
Algorithms::Graphs 40 6 2 0
Algorithms::Trees 14 12 8 6
Algorithms::Dynamic_Programming 0 4 14 6
Systems::Memory 26 6 2 0
Systems::Concurrency 8 12 10 4
Systems::Networking 0 0 0 26
Databases::Indexing 22 8 2 0
Databases::Transactions 24 4 0 0
Machine_Learning::Neural_Nets 6 12 12 6
Spanish::Verbs 30 14 6 0
Spanish::Vocabulary 20 20 18 0
"""

PAGE = """<!doctype html><meta charset=utf-8><style>*{box-sizing:border-box;margin:0}body{width:800px;height:%(h)dpx;overflow:hidden;
font-family:-apple-system,"SF Pro Display","Helvetica Neue",sans-serif;color:#f4f7f5;padding:30px 40px;
background:radial-gradient(700px 380px at 85%% -10%%,#1f7a47aa,transparent),radial-gradient(520px 360px at 0%% 110%%,#2563eb55,transparent),#0a0d0c}
h1{font-size:33px;letter-spacing:-.7px;line-height:1.12;font-weight:750}p{font-size:16px;color:#b6c2bb;margin-top:7px;line-height:1.45}
.w{display:block;border-radius:11px;border:1px solid #ffffff2b;box-shadow:0 18px 50px #000a;margin:20px auto 0}
.c{border-radius:14px;border:1px solid #ffffff2b;box-shadow:0 18px 50px #000a;background-repeat:no-repeat}
li{list-style:none;font-size:16.5px;margin-top:15px;padding-left:28px;position:relative;line-height:1.4;color:#dbe5df}li b{color:#fff}
li:before{content:"";position:absolute;left:0;top:6px;width:12px;height:12px;border-radius:50%%;background:#4ade80}</style>%(body)s"""


def window(name, width=690):
    return f'<img class="w" src="{name}.png" width="{width}">'


def main():
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    raw = os.path.join(OUT, "raw")
    os.makedirs(os.path.join(raw, "gif"), exist_ok=True)

    def shot(r, name):
        r.js("document.getElementById('atlas-toast')?.classList.add('hidden')")
        r.shot(os.path.join(raw, name + ".png"))

    r = Rig(seed, {"theme": "dark", "view_mode": "grid"})
    r.topic("Cardiology")
    r.js("document.querySelector('.grid-crumbs [data-grid-drill]')?.click()")
    spin(300)
    shot(r, "grid")
    r.click("#ins-close")
    r.click("#search-input")
    r.type("vitamin d")
    r.wait("Boolean(__t.state.lastRemoteSearch)")
    spin(400)
    shot(r, "search")
    r.js("const q = document.getElementById('search-input'); q.value = ''; q.dispatchEvent(new Event('input')); q.blur()")
    r.js("document.querySelector('[data-view=\"3d\"]').click()")
    spin(2000)
    shot(r, "map")
    hf = r.js("[...__t.state.nodesById.values()].find((n) => n.label === 'Heart Failure').id")
    r.js(f"window.atlasLocateNode({hf!r}); document.getElementById('ins-tab-conn')?.click(); document.getElementById('act-trace').click()")
    spin(500)
    r.js("(() => { const b = document.getElementById('path-dest-input'); b.value = 'Glomerular'; b.dispatchEvent(new Event('input')); document.querySelector('#path-hits [data-path-to]').click(); })()")
    spin(2200)
    shot(r, "path")
    r.close()

    r = Rig(seed, {"theme": "light", "view_mode": "grid"})
    r.js("const c = document.createElement('div'); c.id = 'cur'; c.style.cssText = 'position:fixed;z-index:999;width:26px;height:26px;margin:-13px;border-radius:50%;background:#2563eb55;border:2px solid #2563eb;pointer-events:none;display:none'; document.body.append(c)")
    frames = []

    def frame(seconds):
        name = os.path.join(raw, "gif", f"{len(frames):02d}.png")
        r.js("document.getElementById('atlas-toast')?.classList.add('hidden'); document.getElementById('ui-tip').style.display = 'none'")
        r.shot(name)
        frames.append((name, seconds))

    def press(sel):
        r.js(f"(() => {{ const e = document.querySelector({sel!r}).getBoundingClientRect(), c = document.getElementById('cur'); c.style.display = 'block'; c.style.left = e.left + e.width / 2 + 'px'; c.style.top = e.top + e.height / 2 + 'px'; }})()")
        frame(0.7)
        r.click(sel)
        spin(350)
        frame(0.9)

    frame(1.4)
    press("#dock-list [data-jump]")
    press("#deck-caret")
    press('[data-deck-mode="study"]')
    press('[data-deck-check="hy"]')
    press("#deck-limit")
    for ch in "20":
        r.type(ch)
        frame(0.45)
    r.js("document.getElementById('cur').style.display = 'none'")
    shot(r, "menu")
    press("#deck-start")
    spin(700)
    r.js("document.getElementById('cur').style.display = 'none'")
    frame(2.2)
    with open(os.path.join(raw, "gif", "list.txt"), "w") as f:
        f.write("".join(f"file '{n}'\nduration {d}\n" for n, d in [*frames, frames[-1]]))
    r.js("document.querySelector('#deck-end').click()")
    spin(900)
    r.js("[...document.querySelectorAll('.grid-crumbs [data-grid-drill]')][0]?.click()")
    r.js("document.getElementById('ins-close').click()")
    for theme, pal in (("light", "anki"), ("dark", "minimal"), ("light", "pastel"), ("light", "colorblind")):
        r.js(f"document.querySelector('.theme-opt[data-theme={theme}]').click(); document.querySelector('.pal-opt[data-palette={pal}]').click(); document.body.click()")
        spin(250)
        shot(r, "pal-" + pal)
    r.close()

    def seed_cs(r):
        for line in CS.strip().splitlines():
            tag, *n = line.split()
            mature, young, new, susp = map(int, n)
            r.add(tag, mature, 60, 20)
            r.add(tag, young, 9, 3)
            r.add(tag, new)
            r.add(tag, susp, suspended=True)

    r = Rig(seed_cs, {"theme": "light", "view_mode": "grid", "deck_filter": "ALL"})
    shot(r, "any")
    r.close()

    pal = "".join(f'<img class="w" style="margin:0" src="pal-{n}.png" width="350">' for n in ("anki", "minimal", "pastel", "colorblind"))
    crop = "width:374px;height:600px;background-image:url(menu.png);background-size:1340px auto;background-position:-967px -48px"
    pages = {
        "hero": (600, "<h1>See your whole deck as a map.<br>Study any part of it.</h1>" + window("map", 640)),
        "study": (662, f'<div style="display:flex;gap:34px;align-items:center;height:100%"><div style="flex:1"><h1>Study or practice any topic</h1><ul style="padding:0;margin-top:8px"><li><b>Study:</b> real reviews that count</li><li><b>Practice:</b> extra reps that never touch your due dates</li><li>All, due, new or high yield</li><li>Short on time? Type a number</li><li>Borrow suspended cards, no Browser needed</li></ul></div><div class="c" style="{crop}"></div></div>'),
        "gaps": (560, "<h1>Spot your gaps at a glance</h1><p>Mastered, in progress, new and suspended, for every topic.</p>" + window("grid", 650)),
        "path": (560, "<h1>See how topics connect</h1><p>Trace a path between any two topics, then study it.</p>" + window("path", 650)),
        "search": (560, "<h1>Search everything at once</h1><p>Topics, deep tags, card text and medical synonyms.</p>" + window("search", 650)),
        "anydeck": (560, "<h1>Works with any deck</h1><p>Nested tags, flat tags or subdecks. AnKing Step 1 and 2 built in.</p>" + window("any", 650)),
        "themes": (612, f'<h1>Light, dark and four palettes</h1><p>Including a colorblind-friendly one.</p><div style="display:grid;grid-template-columns:350px 350px;gap:18px;margin-top:18px">{pal}</div>'),
    }
    for name, (h, body) in pages.items():
        src = os.path.join(raw, name + ".html")
        with open(src, "w") as f:
            f.write(PAGE % {"h": h, "body": body})
        v = QWebEngineView()
        v.resize(800, h)
        v.show()
        v.load(QUrl.fromLocalFile(src))
        spin(900)
        v.grab().save(os.path.join(OUT, f"atlas-{name}.png"))
        v.close()


main()
