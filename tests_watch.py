from pathlib import Path
import runpy
import sys
import threading
import unittest
from types import SimpleNamespace

program = Path(__file__).resolve().parent / "program"
sys.path.insert(0, str(program))
import pc_izleyici as service


class WatchTests(unittest.TestCase):
    def test_hotkey_loop_does_not_wait_for_scan(self):
        release = threading.Event()
        saved = []

        def scan(days_back):
            if not release.wait(3):
                raise TimeoutError
            return {"sample": days_back}

        obj = service.PCActivityDaemon.__new__(service.PCActivityDaemon)
        obj.browser = SimpleNamespace(refresh=scan)
        obj.store = SimpleNamespace(record_web_visits=saved.append)
        obj._scan_worker = obj._visits = None
        obj._next_browser = 0
        obj._poll_browser_async(1)
        try:
            obj._poll_browser_async(2)
            self.assertTrue(obj._scan_worker.is_alive())
            self.assertFalse(saved)
        finally:
            release.set()
        obj._scan_worker.join(3)
        obj._poll_browser_async(3)
        obj._poll_browser_async(4)
        self.assertEqual(saved, [{"sample": 7}])

    def test_panel_menu_and_palette(self):
        sys.argv = [str(program / "oyun-izleyici"), "--snapshot"]
        ui = runpy.run_path(sys.argv[0])
        app = ui["QApplication"](sys.argv)
        hud = ui["HudWindow"](daemon_managed=True)
        try:
            menu = hud._build_context_menu()
            themes = next(a.menu() for a in menu.actions() if "Tema" in a.text())
            dash = ui["FullscreenDash"](hud)
            dash.resize(1280,720)
            for key in ("kutup", "kehribar", "klasik", "edna", "mica"):
                title = ui["THEME_INFO"][key][0]
                next(a for a in themes.actions() if a.text() == title).trigger()
                self.assertEqual(hud.theme, key)
                pal = ui["theme_palette"](key, hud.accent_hex)
                self.assertTrue(ui["QColor"](pal["text"]).isValid())
                hud.accent_hex = "#73eaca"
                for fps in (None, 144):
                    hud.telemetry.fps = fps
                    dash.sample(hud.telemetry)
                    self.assertFalse(hud.grab().isNull())
                    self.assertFalse(dash.grab().isNull())
                self.assertTrue(dash._gpu_hit(dash.GPU_BOX.center()))
                self.assertTrue(dash.ART_RECTS[1].contains(dash.GPU_BOX))
                self.assertEqual(dash.GPU_BOX.left(), 46 if key in ui["STUDIO"] else 846)
            self.assertFalse(ui["app_icon"]().isNull())
        finally:
            hud.shutdown()


if __name__ == "__main__":
    unittest.main()
