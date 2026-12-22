from pathlib import Path
import runpy
import sys
import threading
import unittest
from types import SimpleNamespace

program = Path(__file__).resolve().parent / "program"
sys.path.insert(0, str(program))
import pc_izleyici as service

# İki sanal monitör: birincil ANA (0,0) ve onun solunda negatif koordinatlı SOL.
SCREENS_JSON = """{"synchronousWindowSystem": true, "windowFrameMargins": false, "screens": [
 {"name": "SOL", "x": -1920, "y": 0, "width": 1920, "height": 1080, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1},
 {"name": "ANA", "x": 0, "y": 0, "width": 2560, "height": 1440, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}"""

# Ayrı süreçte çalışır (QApplication platformu süreç başına bir kez seçilir). Ayarlar geçici ini dosyasındadır.
MONITOR_SCRIPT = r'''
import json, os, runpy, sys, tempfile
prog = sys.argv[1]
sys.argv = [prog, "--snapshot"]
ui = runpy.run_path(prog)
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QCursor
from PySide6.QtTest import QTest
app = ui["QApplication"](sys.argv)
tmp = tempfile.mkdtemp()
out = {}
hud = ui["HudWindow"](daemon_managed=True)
hud.settings = QSettings(os.path.join(tmp, "panel.ini"), QSettings.Format.IniFormat)

def where(w):
    return ui["widget_screen"](w).name()

def settle():
    for _ in range(5):
        app.processEvents()

def state():
    d = hud.full_dash
    settle()
    g = d.geometry()
    return {"screen": where(d), "full": d.isFullScreen(), "geo": [g.x(), g.y(), g.width(), g.height()],
            "hud_visible": hud.isVisible()}

try:
    hud.move(-700, 300); hud.show(); settle()
    out["hud_on"] = where(hud)
    hud.dash_hotkey(); out["hotkey_sol"] = state()
    hud.toggle_full_dash(False); settle(); out["closed_hud_visible"] = hud.isVisible()
    hud.move(1800, 400); settle()
    hud.dash_hotkey(); out["hotkey_ana"] = state()
    QTest.keyClick(hud.full_dash, Qt.Key.Key_F11); out["f11_window"] = state()
    QTest.keyClick(hud.full_dash, Qt.Key.Key_F11); out["f11_full"] = state()
    hud.toggle_full_dash(False); settle()
    hud.move(-1500, 200); settle()
    QTest.mouseDClick(hud, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(195, 420))
    out["dclick_sol"] = state()
    QTest.mouseDClick(hud.full_dash, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(900, 600))
    settle(); out["dclick_close"] = [hud.full_dash.isVisible(), hud.isVisible()]
    hud.move(300, 300); settle()
    hud.toggle_full_dash(True, anchor=QPoint(-50, 900)); out["anchor_sol"] = state()
    hud.toggle_full_dash(False); settle()
    sys.argv.remove("--snapshot")      # pencere boyutu kaydı açık (geçici ini)
    hud.set_dash_windowed(True)
    hud.toggle_full_dash(True, anchor=QPoint(-900, 500)); out["win_sol"] = state()
    hud.full_dash.setGeometry(-1900, 20, 1800, 1000); settle()
    hud.toggle_full_dash(False); settle()
    hud.toggle_full_dash(True, anchor=QPoint(-900, 500)); out["win_sol_again"] = state()
    hud.toggle_full_dash(False); settle()
    hud.toggle_full_dash(True, anchor=QPoint(1200, 700)); out["win_ana"] = state()
    hud.toggle_full_dash(False); settle()
    hud.set_dash_windowed(False)
    sys.argv.append("--snapshot")
    hud.hide(); settle()
    QCursor.setPos(-300, 600)
    hud.toggle_full_dash(True); out["hidden_hud_cursor"] = state()
    hud.toggle_full_dash(False); settle()
    hud.move_to_default_spot(); settle()
    out["default_spot"] = [where(hud), ui["widget_screen"](hud).availableGeometry().contains(hud.frameGeometry())]
    texts = []
    def walk(m):
        for a in m.actions():
            texts.append(a.text())
            if a.menu() is not None:
                walk(a.menu())
    walk(hud._build_context_menu())
    out["menu"] = texts
    out["temp_settings"] = os.path.normcase(os.path.abspath(hud.settings.fileName())).startswith(
        os.path.normcase(os.path.abspath(tmp)))
finally:
    hud.shutdown()
print("RESULT " + json.dumps(out))
'''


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
        app = ui["QApplication"].instance() or ui["QApplication"](sys.argv)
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

    def test_screen_geometry_helpers(self):
        sys.argv = [str(program / "oyun-izleyici"), "--snapshot"]
        ui = runpy.run_path(sys.argv[0])
        pick, fit = ui["pick_screen_rect"], ui["fit_rect"]
        sol, ana, ust = (-1920, 0, 1920, 1080), (0, 0, 2560, 1440), (0, -1080, 1920, 1080)
        rects = [ana, sol, ust]
        self.assertEqual(pick(rects, (-1, 500)), 1)          # negatif x: soldaki monitör
        self.assertEqual(pick(rects, (-1920, 0)), 1)         # sol üst köşe dahil
        self.assertEqual(pick(rects, (0, 0)), 0)             # sınır: sağdaki monitörün ilk pikseli
        self.assertEqual(pick(rects, (100, -5)), 2)          # üstteki (negatif y) monitör
        self.assertEqual(pick(rects, (-300, 1200)), 1)       # boşluk: en yakın monitör
        self.assertEqual(pick(rects, (-100, 1200)), 0)
        self.assertEqual(pick(rects, (3000, 100)), 0)
        self.assertEqual(pick([], (0, 0)), -1)
        # sığdırma: başka monitörde kalmış pencere ortalanır; büyükse küçültülür; içteyse yerinde kalır
        self.assertEqual(fit((100, 100, 1200, 700), sol), (-1920 + 360, 190, 1200, 700))
        self.assertEqual(fit((-5000, -5000, 4000, 3000), sol), (-1920, 0, 1920, 1080))
        self.assertEqual(fit((-1800, 50, 800, 600), sol), (-1800, 50, 800, 600))
        self.assertEqual(fit((-500, 400, 800, 600), sol), (-800, 400, 800, 600))   # taşan kenar içeri
        self.assertEqual(fit((10, 10, 100, 50), ana), (10, 10, 640, 360))          # en küçük boyut
        self.assertEqual(ui["FullscreenDash"].fps_scale(None), (120, None))
        self.assertEqual(ui["FullscreenDash"].fps_scale(60), (120, 50.0))
        self.assertEqual(ui["FullscreenDash"].fps_scale(144), (180, 80.0))
        self.assertEqual(ui["FullscreenDash"].fps_scale(-3)[1], 0.0)

    def test_dash_opens_on_the_monitor_it_was_enlarged_on(self):
        import json, os, subprocess, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "screens.json").write_text(SCREENS_JSON, encoding="utf-8")
            Path(tmp, "monitor_case.py").write_text(MONITOR_SCRIPT, encoding="utf-8")
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen:configfile=screens.json")
            proc = subprocess.run([sys.executable, "monitor_case.py", str(program / "oyun-izleyici")], cwd=tmp,
                                  env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=180)
        lines = [l for l in proc.stdout.splitlines() if l.startswith("RESULT ")]
        self.assertTrue(lines, proc.stdout[-2000:] + proc.stderr[-3000:])
        r = json.loads(lines[-1][7:])
        sol_full = {"screen": "SOL", "full": True, "geo": [-1920, 0, 1920, 1080], "hud_visible": False}
        ana_full = {"screen": "ANA", "full": True, "geo": [0, 0, 2560, 1440], "hud_visible": False}
        self.assertEqual(r["hud_on"], "SOL")
        self.assertEqual(r["hotkey_sol"], sol_full)              # kısayol: HUD'un monitörü (negatif x)
        self.assertTrue(r["closed_hud_visible"])
        self.assertEqual(r["hotkey_ana"], ana_full)              # zorla sola gitmez
        self.assertEqual(r["f11_window"]["screen"], "ANA")       # F11: aynı monitörde pencere
        self.assertFalse(r["f11_window"]["full"])
        self.assertEqual(r["f11_full"], ana_full)
        self.assertEqual(r["dclick_sol"], sol_full)              # çift tık: tıklanan monitör
        self.assertEqual(r["dclick_close"], [False, True])
        self.assertEqual(r["anchor_sol"], sol_full)
        x, y, w, h = r["win_sol"]["geo"]                         # pencere: sol monitörün içinde
        self.assertEqual((r["win_sol"]["screen"], r["win_sol"]["full"]), ("SOL", False))
        self.assertTrue(-1920 <= x and x + w <= 0 and 0 <= y and y + h <= 1080)
        self.assertEqual(r["win_sol_again"]["geo"][2:], [1800, 1000])   # kaydedilen boyut hatırlanır
        self.assertEqual(r["win_ana"]["screen"], "ANA")          # başka monitörde: boyut korunur, ortalanır
        self.assertEqual(r["win_ana"]["geo"], [380, 220, 1800, 1000])
        self.assertEqual(r["hidden_hud_cursor"], sol_full)       # HUD gizliyse farenin monitörü
        self.assertEqual(r["default_spot"], ["SOL", True])
        self.assertIn("Tam ekran pano", r["menu"])
        self.assertFalse([t for t in r["menu"] if "monitöre taşı" in t.lower()])
        self.assertTrue(r["temp_settings"])

    def test_dash_every_theme_and_interface_edge_values(self):
        # Pano her renk teması x her arayüzde uç değerlerle hatasız çizilir (paintEvent hatası süreci çökertir).
        sys.argv = [str(program / "oyun-izleyici"), "--snapshot"]
        ui = runpy.run_path(sys.argv[0])
        app = ui["QApplication"].instance() or ui["QApplication"](sys.argv)
        hud = ui["HudWindow"](daemon_managed=True)
        try:
            dash = ui["FullscreenDash"](hud)
            dash.resize(1280, 720)
            t = hud.telemetry
            for theme in ui["THEMES"]:
                hud.theme = theme
                for layout in ui["INTERFACES"]:
                    hud.ui = layout
                    for cores, val, temp, fps in (([100] * 32, 100, 105, 999), ([0] * 4, 0, 0, 0),
                                                  ([], 150, None, None), ([37, 81], 50, 64, 144)):
                        t.core_loads, t.gpu_load, t.cpu_load, t.vram_pct, t.ram_pct = cores, val, val, val, val
                        t.gpu_temp, t.cpu_temp, t.fps = temp, temp, fps
                        dash.sample(t)
                        img = dash.grab().toImage()
                        self.assertFalse(img.isNull(), (theme, layout))
            # tema gerçekten yansır: Kutup / Kehribar / Edna başlığı HUD gibi başlık renginden karta geçer,
            # Neon ve Mica başlığı düz kalır (1280x720 = 2/3 ölçek; başlığın sol ve sağ boş kenarı)
            hud.ui = "klasik"
            def header_shift(theme):
                hud.theme = theme
                img = dash.grab().toImage()
                a, b = img.pixelColor(24, 77), img.pixelColor(1253, 77)
                return abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue())
            for theme in ("kutup", "kehribar", "edna"):
                self.assertGreater(header_shift(theme), 20, theme)
            for theme in ("klasik", "mica"):
                self.assertLess(header_shift(theme), 12, theme)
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
