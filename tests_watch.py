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
            self.assertIn("Görünüm…", [a.text() for a in menu.actions()])
            dash = ui["FullscreenDash"](hud)
            dash.resize(1280,720)
            dialog = hud._appearance()
            before = hud.ui, hud.theme, hud.accent_hex
            dialog.layouts.button(1).click()
            dialog.themes.setCurrentIndex((dialog.themes.currentIndex()+1) % dialog.themes.count())
            self.assertEqual(before, (hud.ui, hud.theme, hud.accent_hex))
            dialog.reject()
            self.assertEqual(dialog.result(), 0)
            dialog.deleteLater()
            tray = ui["StayOpenMenu"](owner=hud)
            for _ in range(2):
                hud._fill_tray_menu(tray)
                self.assertEqual(sum(a.text() == "Görünüm…" for a in tray.actions()), 1)
            from PySide6.QtWidgets import QPushButton
            gpu_left = {"klasik": 846, "dijital": 46, "analog": 46, "radar": 1390, "konsol": 1390,
                        "studyo": 46, "serit": 590}
            for key in ("kutup", "kehribar", "klasik", "edna", "mica"):
                dialog = hud._appearance()
                dialog.themes.setCurrentIndex(dialog.themes.findData(key))
                dialog.layouts.button(len(ui["INTERFACES"])-1).click()
                dialog.findChild(QPushButton, "apply").click()
                self.assertEqual(hud.ui, ui["INTERFACES"][-1])
                dialog.deleteLater()
                self.assertEqual(hud.theme, key)
                pal = ui["theme_palette"](key, hud.accent_hex)
                self.assertTrue(ui["QColor"](pal["text"]).isValid())
                hud.accent_hex = "#73eaca"
                # her renk teması her arayüzle çalışır; arayüz seçimi temayı değiştirmez
                for layout in ui["INTERFACES"]:
                    hud.set_ui(layout)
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

    def test_studyo_serit_edge_values(self):
        # Stüdyo ve Şerit: kayıtlı, adlı ve uç değerlerde çizim hatası yok
        # (paintEvent içindeki hata PySide6'da süreci çökertir).
        sys.argv = [str(program / "oyun-izleyici"), "--snapshot"]
        ui = runpy.run_path(sys.argv[0])
        app = ui["QApplication"].instance() or ui["QApplication"](sys.argv)
        hud = ui["HudWindow"](daemon_managed=True)
        try:
            dash = ui["FullscreenDash"](hud)
            dash.resize(1280,720)
            t = hud.telemetry
            for layout in ("studyo", "serit"):
                self.assertIn(layout, ui["INTERFACES"])
                self.assertTrue(ui["INTERFACE_INFO"][layout])
                hud.set_ui(layout)
                self.assertEqual(hud.ui, layout)
                # sıcaklık None: uykudaki kart / okunamayan CPU sensörü; FPS None: oyun yok
                for cores, val, temp, fps in (([100], 100, 105, 999), ([0] * 64, 0, 0, 1),
                                              ([], 150, None, 0), ([50] * 8, 50, None, None)):
                    t.core_loads, t.gpu_load, t.cpu_load, t.vram_pct, t.ram_pct = cores, val, val, val, val
                    t.gpu_temp, t.cpu_temp, t.fps = temp, temp, fps
                    dash.sample(t)
                    self.assertFalse(hud.grab().isNull())
                    self.assertFalse(dash.grab().isNull())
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

    def test_one_standby_per_panel_and_fallback(self):
        from unittest.mock import Mock, patch
        d = service.PCActivityDaemon.__new__(service.PCActivityDaemon)
        d.stop_requested = False
        d._standby = d._hud_proc = d._closing_hud = None
        d._retry_standby = 0
        d.app_script = "oyun_izleyici.pyw"
        child = Mock()
        child.poll.return_value = None
        from io import BytesIO
        child.stdin = BytesIO()
        with patch.object(service, "IS_WIN", True), patch.object(service.subprocess, "Popen", return_value=child) as spawn:
            d._prepare_hud()
            d._prepare_hud()
            self.assertFalse(d.is_hud_running())
            self.assertIn("--standby", spawn.call_args.args[0])
            self.assertIs(d._wake_hud(), child)
            self.assertTrue(child.stdin.closed)
            self.assertIsNone(d._wake_hud())
            spawn.assert_called_once()
            d._prepare_hud()
            child.stdin = BytesIO()
            child.poll.return_value = 1
            self.assertIsNone(d._wake_hud())
            self.assertTrue(child.stdin.closed)

    def test_reopen_preserves_pending_stop(self):
        from unittest.mock import Mock
        d = service.PCActivityDaemon.__new__(service.PCActivityDaemon)
        d._hud_proc = None
        d._closing_hud = Mock()
        d._closing_hud.poll.return_value = None
        d.ensure_hud_running(auto=False)
        self.assertIs(d._reopen, False)
        d.stop_hud()
        self.assertIsNone(d._reopen)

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
