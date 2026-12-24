"""The real Atlas window on Anki's own web view, without showing anything on screen.

Needs Anki's Python and QT_QPA_PLATFORM=offscreen. Anki's main window is replaced by a small stand-in.
"""

import http.server
import os
import sys
import tempfile
import threading
import time

os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

import PyQt6.QtWebEngineWidgets  # noqa: F401  (must load before QApplication)
from PyQt6.QtCore import QEvent, QEventLoop, QPoint, QPointF, Qt, QTimer
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMainWindow

APP = QApplication.instance() or QApplication(sys.argv[:1])

import aqt  # noqa: E402
from anki.collection import Collection  # noqa: E402
from aqt.taskman import TaskManager  # noqa: E402

PAGES = {}


class _Pages(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path.split("id=")[-1], "").encode() if "legacyPageData" in self.path else b""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_a):
        pass


_SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Pages)
threading.Thread(target=_SERVER.serve_forever, daemon=True).start()


class _Quiet:
    def __getattr__(self, _name):
        return lambda *_a, **_k: None


class _Media:
    def set_page_html(self, ident, html, _ctx=None):
        PAGES[str(ident)] = html

    def clear_page_html(self, _ident):
        pass

    def getPort(self):
        return _SERVER.server_port


class _Profile(_Quiet):
    name = "Test"

    def _no(self, *_a):
        return False

    minimalist_mode = reduce_motion = middle_click_paste_enabled = night_mode = _no


class _Addons:
    def __init__(self):
        self.cfg = {}

    def getConfig(self, _pkg):
        return dict(self.cfg)

    def writeConfig(self, _pkg, cfg):
        self.cfg = dict(cfg)


class _Progress(_Quiet):
    def single_shot(self, ms, func, *_a):
        QTimer.singleShot(ms, func)


class MainWindow(QMainWindow):
    def __init__(self, col):
        super().__init__()
        self.col, self.app, self.pm = col, APP, _Profile()
        self.addonManager, self.mediaServer = _Addons(), _Media()
        self.taskman, self.progress = TaskManager(self), _Progress()
        self.state, self.states = "deckBrowser", []

    def weakref(self):
        import weakref

        return weakref.proxy(self)

    def serverURL(self):
        return f"http://127.0.0.1:{_SERVER.server_port}/"

    def baseHTML(self):
        return ""

    def moveToState(self, state, *_a):
        self.state = state
        self.states.append(state)

    def _increase_background_ops(self):
        pass

    _decrease_background_ops = update_undo_actions = _increase_background_ops

    def reset(self, *_a):
        pass


def spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Rig:
    """A throwaway collection plus one open Atlas window."""

    def __init__(self, seed, cfg=None):
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "c.anki2")
        col = Collection(path)
        col.db.execute("UPDATE col SET crt = crt - 500 * 86400")
        col.close()
        self.col = Collection(path)
        self.col.set_config("fsrs", True)
        seed(self)
        from anki_atlas import window

        self.module = window
        window.clear_cache()
        real_parts = getattr(window, "_real_parts", window.build_page_parts)
        window._real_parts = real_parts

        def with_peek(web_dir=None):  # lets tests read the page's own state
            head, body = real_parts(web_dir)
            cut = body.rindex("})();")
            return head, body[:cut] + "window.__t = { state, hitNodeScreen, getScreenCenter };" + body[cut:]

        window.build_page_parts = with_peek
        self.mw = aqt.mw = MainWindow(self.col)
        self.mw.addonManager.cfg = {"window_width": 1340, "window_height": 860, **(cfg or {})}
        self.win = window.create_atlas_window(self.mw)
        self.win.show()
        self.win.resize(self.mw.addonManager.cfg["window_width"], self.mw.addonManager.cfg["window_height"])
        self.ready()

    def close(self):
        try:
            self.win.close()
        except RuntimeError:
            pass
        spin(80)
        self.col.close()
        self.tmp.cleanup()

    # --- cards ---
    def add(self, tag, n, ivl=None, due=0, suspended=False, lapses=0, more=()):
        model, ids = self.col.models.by_name("Basic"), []
        for i in range(n):
            note = self.col.new_note(model)
            note["Front"], note["Back"], note.tags = f"{tag} {i}", "a", [tag, *more]
            self.col.add_note(note, self.col.decks.id("AnKing"))
            ids.append(note.cards()[0].id)
        if ivl is not None:
            cards = []
            for cid in ids:
                k = self.col.get_card(cid)
                k.type = k.queue = 2
                k.ivl, k.due, k.factor, k.reps, k.lapses = ivl, self.col.sched.today + due, 2500, 5, lapses
                cards.append(k)
            self.col.update_cards(cards)
        if suspended:
            self.col.sched.suspend_cards(ids)
        return ids

    # --- page ---
    def js(self, code, ms=4000):
        out, loop = [], QEventLoop()
        self.win.web.page().runJavaScript(code, lambda r: (out.append(r), loop.quit()))
        QTimer.singleShot(ms, loop.quit)
        loop.exec()
        return out[0] if out else None

    def wait(self, code, ms=9000):
        end = time.time() + ms / 1000
        while time.time() < end:
            if self.js(code):
                return True
            spin(40)
        return False

    def ready(self):
        assert self.wait("Boolean(window.__t && __t.state.graph)"), "map never loaded"
        spin(60)

    def text(self, selector):
        return self.js(f"(document.querySelector({selector!r})?.innerText || '').replace(/\\s+/g, ' ').trim()")

    def shown(self, selector):
        return bool(self.js(f"(() => {{ const e = document.querySelector({selector!r}); return Boolean(e && e.offsetParent !== null); }})()"))

    def click(self, selector):
        """A real mouse click in the middle of the element, so covered or hidden buttons fail."""
        spot = self.js(
            f"(() => {{ const e = document.querySelector({selector!r}); if (!e) return null; e.scrollIntoView({{block:'nearest'}});"
            " const r = e.getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;"
            " const top = document.elementFromPoint(x, y); return [x, y, Boolean(top && (e.contains(top) || top.contains(e)))]; })()"
        )
        assert spot, f"no such button: {selector}"
        assert spot[2], f"button is covered: {selector}"
        self.click_at(spot[0], spot[1])

    def _target(self):
        return self.win.web.focusProxy() or self.win.web

    def click_at(self, x, y, double=False, gap=40):
        t, p = self._target(), QPoint(round(x), round(y))
        QTest.mouseMove(t, p)
        if double:
            # QTest.mouseDClick reaches the page as two unrelated clicks; this is what a real mouse sends
            left, none, at = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, QPointF(p)
            for kind, held in (
                (QEvent.Type.MouseButtonPress, left),
                (QEvent.Type.MouseButtonRelease, none),
                (QEvent.Type.MouseButtonDblClick, left),
                (QEvent.Type.MouseButtonRelease, none),
            ):
                APP.sendEvent(t, QMouseEvent(kind, at, t.mapToGlobal(at), left, held, Qt.KeyboardModifier.NoModifier))
                spin(gap)
        else:
            QTest.mouseClick(t, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        spin(90)

    def hover(self, x, y):
        """Rest the pointer somewhere long enough for the help bubble."""
        t = self._target()
        QTest.mouseMove(t, QPoint(round(x) + 3, round(y)))
        spin(30)
        QTest.mouseMove(t, QPoint(round(x), round(y)))
        spin(700)

    def key(self, key, mod=Qt.KeyboardModifier.NoModifier):
        t = self._target()
        t.setFocus()
        QTest.keyClick(t, key, mod)
        spin(90)

    def type(self, text):
        QTest.keyClicks(self._target(), text)
        spin(60)

    def alive(self):
        try:
            return self.win.isVisible()
        except RuntimeError:
            return False

    def shot(self, path):
        spin(120)
        self.win.grab().save(path)

    def topic(self, name):
        """Open a subject from the left list."""
        self.js(
            "(() => { const b = [...document.querySelectorAll('#dock-list [data-jump]')].find((e) => "
            f"e.querySelector('.subj-name').textContent === {name!r}); if (b) b.click(); return Boolean(b); }})()"
        ) or self._missing(name)
        assert self.wait("__t.state.deckCounts.has(__t.state.deckTarget.query)"), "no numbers from Anki"
        spin(60)

    def _missing(self, name):
        raise AssertionError(f"no such topic: {name}")
