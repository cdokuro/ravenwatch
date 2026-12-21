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
            layouts = next(a.menu() for a in menu.actions() if "Arayüz" in a.text())
            self.assertEqual([a.text() for a in layouts.actions()],
                             [ui["INTERFACE_INFO"][k] for k in ui["INTERFACES"]])
            gpu_left = {"klasik": 846, "dijital": 46, "analog": 46, "radar": 1390, "konsol": 1390}
            for key in ("kutup", "kehribar", "klasik", "edna", "mica"):
                title = ui["THEME_INFO"][key][0]
                next(a for a in themes.actions() if a.text() == title).trigger()
                self.assertEqual(hud.theme, key)
                pal = ui["theme_palette"](key, hud.accent_hex)
                self.assertTrue(ui["QColor"](pal["text"]).isValid())
                hud.accent_hex = "#73eaca"
                # her renk teması her arayüzle çalışır; arayüz seçimi temayı değiştirmez
                for layout in ui["INTERFACES"]:
                    next(a for a in layouts.actions() if a.text() == ui["INTERFACE_INFO"][layout]).trigger()
                    self.assertEqual((hud.ui, hud.theme), (layout, key))
                    for fps in (None, 144):
                        hud.telemetry.fps = fps
                        dash.sample(hud.telemetry)
                        self.assertFalse(hud.grab().isNull())
                        self.assertFalse(dash.grab().isNull())
                    self.assertTrue(dash._gpu_hit(dash.GPU_BOX.center()))
                    self.assertTrue(dash.ART_RECTS[1].contains(dash.GPU_BOX))
                    self.assertEqual(dash.GPU_BOX.left(), gpu_left[layout])
            self.assertFalse(ui["app_icon"]().isNull())
        finally:
            hud.shutdown()

    def test_update_check_does_not_block_startup(self):
        sys.argv = [str(program / "oyun-izleyici"), "--snapshot"]
        g = runpy.run_path(sys.argv[0])["SyncManager"].__init__.__globals__  # run_path kopya döndürür
        release = threading.Event()
        notes = []

        def slow_api(*_a, **_k):          # yavaş ağ: GitHub yanıtı 3 sn gecikiyor
            release.wait(3)
            return 200, {"assets": []}
        saved = g["github_api_request"], g["notify"]
        g["github_api_request"], g["notify"] = slow_api, lambda *a: notes.append(a)
        try:
            import time as _t
            t0 = _t.perf_counter()
            sm = g["SyncManager"](None, {"kimlik": "test", "senkron": "kapali"}, {})
            self.assertLess(_t.perf_counter() - t0, 0.5)      # kurucu ağı beklemez
            self.assertFalse(sm.tick())                        # sonuç henüz yok, arayüz takılmaz
            release.set()
            sm._upd_thread.join(3)
            sm.tick()
            self.assertFalse(sm.update_available)
            self.assertEqual(notes, [])
        finally:
            release.set()
            g["github_api_request"], g["notify"] = saved

    def test_ui_launch_args_use_cached_bytecode_on_windows(self):
        args = service.ui_launch_args("pythonw.exe", r"C:\RW\app\oyun_izleyici.pyw", "--hud", "--auto-hud")
        if service.IS_WIN:
            self.assertEqual(args[1], "-c")
            self.assertIn("oyun_izleyici.pyw", args[2])       # kur.ps1 süreç eşlemesi için yol kalmalı
            self.assertIn("run_module('oyun_izleyici'", args[2])
            self.assertEqual(args[3:], ["--hud", "--auto-hud"])
        # Linux'taki uzantısız betik (~/.local/bin/oyun-izleyici) her zaman doğrudan çalışır
        self.assertEqual(service.ui_launch_args("python3", "/home/u/.local/bin/oyun-izleyici", "--hud"),
                         ["python3", "/home/u/.local/bin/oyun-izleyici", "--hud"])


if __name__ == "__main__":
    unittest.main()
