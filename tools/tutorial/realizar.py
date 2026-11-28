"""Realizador automático do tutorial: conduz a app real e grava as janelas (render do Qt, não o ecrã).

Uso: python tools\\tutorial\\realizar.py <pasta_trabalho>
     (precisa de <pasta>\\voz\\*.wav gerados por tts.ps1 — a duração de cada fala marca o ritmo da cena)
Saída: <pasta>\\captura.mp4 (1600×900, 20 fps) e <pasta>\\linha_tempo.json (início de cada cena + erros).
Não move o foco do teclado nem escreve na configuração do utilizador (modo de teste).
"""
from __future__ import annotations

import json
import os
import queue
import threading
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit, QPushButton  # noqa: E402

from ptz_studio import config as cfgmod  # noqa: E402
from ptz_studio.media import Recorder, find_ffmpeg  # noqa: E402

WORK = Path(sys.argv[1]).resolve()
OUT_W, OUT_H, FPS = 1920, 1080, 20   # 1536×864 lógicos a 125 % = Full HD nativo
ACCENT = QColor(255, 138, 61)
ROTEIRO = json.loads((Path(__file__).with_name("roteiro.json")).read_text(encoding="utf-8"))
FFPROBE = str(Path(find_ffmpeg()).with_name("ffprobe.exe"))


def wav_dur(p: Path) -> float:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


DUR = {c["id"]: wav_dur(WORK / "voz" / f"{c['id']}.wav") for c in ROTEIRO["cenas"]}

# definições de demonstração (só em memória: modo de teste nunca grava a configuração)
_orig_load = cfgmod.Settings.load.__func__


def _demo_load(cls):
    s = _orig_load(cls)
    s["remote"]["token"] = "tutorial"
    s["output_dir"] = str(WORK / "capturas")
    s.update(project="Tutorial", scene="Demo", take=1)
    s["meta"].update(author="Alflor Digital", copyright="© 2026 Alflor Digital", keywords="tutorial, estúdio")
    s["overlays"].update(grid=True, hist=True, zebra=False, peaking=False, safe=False)
    s["compose"].update(guide="off", ghost=False)
    s["photo"].update(format="png", lightroom_dir="")
    s["record"].update(codec="auto", log=False, auto_stop=0, container="mp4")
    s["pipeline"].update(look="Natural", night=False, bg_blur=False)
    s["pipeline"]["grade"]["mode"] = "off"
    s["pipeline"]["chroma"]["enabled"] = False
    s["ui_profile"] = "completo"
    return s


cfgmod.Settings.load = classmethod(_demo_load)
from ptz_studio.app import MainWindow  # noqa: E402  (depois do patch)


class Director:
    def __init__(self, app: QApplication) -> None:
        self.app = app
        self.win = MainWindow(test_mode=True)
        w = self.win
        self.dpr = app.primaryScreen().devicePixelRatio()
        self.logical = (round(OUT_W / self.dpr), round(OUT_H / self.dpr))   # 125 % → 1536×864 lógicos = 1920×1080 reais
        self.offscreen(w)
        self.target = w
        self.cursor = QPointF(self.logical[0] * 0.55, self.logical[1] * 0.55)
        self.cursor_visible = False
        self.anim = None                  # (p0, p1, t0, dur)
        self.ripple_t = -10.0
        self.ripple_at = QPointF()
        self.badge = ""                   # texto junto ao cursor (ex.: «Ctrl + clique»)
        self.timeline: list[dict] = []
        self.errors: list[str] = []
        self.rec: Recorder | None = None
        self.t0 = 0.0
        self.frames = 0
        self._timer = QTimer(interval=int(1000 / FPS), timeout=self._capture)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._q: queue.Queue = queue.Queue(maxsize=4)     # conversão/escrita fora da thread da interface
        self.dropped = 0
        threading.Thread(target=self._writer, daemon=True).start()

    def offscreen(self, win) -> None:
        """Janela sem moldura, do tamanho exato, FORA do ecrã visível: o render (grab) funciona na mesma
        e a gravação não tapa o ecrã nem rouba o foco a quem está a usar o PC."""
        win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        win.setWindowFlags(win.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus
                           | Qt.WindowType.Tool)
        win.setMinimumSize(0, 0)
        win.move(-self.logical[0] - 200, 0)
        win.resize(*self.logical)
        win.show()
        win.move(-self.logical[0] - 200, 0)
        win.resize(*self.logical)

    # --- captura --------------------------------------------------------------------------
    def start_recording(self) -> None:
        self.rec = Recorder(find_ffmpeg(), WORK / "captura.mp4", (OUT_W, OUT_H), FPS, "h264_qsv", 16)
        self.t0 = time.monotonic()
        self._timer.start()

    def stop_recording(self) -> None:
        self._timer.stop()
        if self.rec:
            err = self.rec.stop()
            if err:
                self.errors.append(f"gravador: {err[-300:]}")

    def now(self) -> float:
        return time.monotonic() - self.t0

    def _cursor_pos(self) -> QPointF:
        if self.anim:
            p0, p1, t0, dur = self.anim
            k = min(1.0, (time.monotonic() - t0) / max(0.01, dur))
            k = k * k * (3 - 2 * k)       # suave (ease in-out)
            self.cursor = QPointF(p0.x() + (p1.x() - p0.x()) * k, p0.y() + (p1.y() - p0.y()) * k)
            if k >= 1.0:
                self.anim = None
        return self.cursor

    def _capture(self) -> None:
        try:
            img = self.target.grab().toImage()
            if self.cursor_visible:
                p = QPainter(img)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                self._draw_cursor(p, self._cursor_pos())
                p.end()
            try:
                self._q.put_nowait(img)
            except queue.Full:
                self.dropped += 1
        except Exception:
            self.errors.append("captura: " + traceback.format_exc(limit=2))

    def _writer(self) -> None:
        while True:
            img = self._q.get()
            try:
                img = img.convertToFormat(QImage.Format.Format_RGB32)
                h, w = img.height(), img.width()
                arr = np.frombuffer(img.constBits(), np.uint8, count=img.bytesPerLine() * h).reshape(h, img.bytesPerLine() // 4, 4)[:, :w]
                bgr = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
                if (w, h) != (OUT_W, OUT_H):        # outras janelas: encaixar em 1600×900 sem deformar
                    s = min(OUT_W / w, OUT_H / h)
                    nw, nh = int(w * s), int(h * s)
                    small = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
                    bgr = np.full((OUT_H, OUT_W, 3), (19, 14, 11), np.uint8)
                    y, x = (OUT_H - nh) // 2, (OUT_W - nw) // 2
                    bgr[y:y + nh, x:x + nw] = small
                if self.rec:
                    self.rec.write(bgr)
                    self.frames += 1
            except Exception:
                self.errors.append("escrita: " + traceback.format_exc(limit=2))

    def _draw_cursor(self, p: QPainter, c: QPointF) -> None:
        age = time.monotonic() - self.ripple_t
        if 0 <= age < 0.55:   # onda do clique
            r = 10 + 46 * age / 0.55
            col = QColor(ACCENT)
            col.setAlphaF(max(0.0, 0.85 * (1 - age / 0.55)))
            p.setPen(QPen(col, 4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(self.ripple_at, r, r)
        s = 1.6
        pts = [(0, 0), (0, 17), (4.5, 13), (7.5, 20), (10, 19), (7, 12), (13, 12)]
        poly = QPolygonF([QPointF(c.x() + x * s, c.y() + y * s) for x, y in pts])
        p.setPen(QPen(QColor(0, 0, 0, 230), 1.6))
        p.setBrush(QColor(255, 255, 255))
        p.drawPolygon(poly)
        if self.badge:
            p.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
            fm = p.fontMetrics()
            w = fm.horizontalAdvance(self.badge) + 20
            r = QRectF(c.x() + 22, c.y() + 18, w, 30)
            path = QPainterPath()
            path.addRoundedRect(r, 8, 8)
            p.fillPath(path, QColor(20, 24, 32, 235))
            p.setPen(QPen(ACCENT, 1.5))
            p.drawPath(path)
            p.setPen(QColor(255, 255, 255))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.badge)

    # --- posições -------------------------------------------------------------------------
    def at(self, widget, rx: float = 0.5, ry: float = 0.5) -> QPointF:
        pt = QPoint(int(widget.width() * rx), int(widget.height() * ry))
        return QPointF(widget.mapTo(self.target, pt)) if widget is not self.target else QPointF(pt)

    def at_preview(self, u: float, v: float) -> QPointF:
        pv = self.win.preview
        r = pv.image_rect()
        return QPointF(pv.mapTo(self.win, QPoint(int(r.x() + u * r.width()), int(r.y() + v * r.height()))))

    def at_tab(self, i: int) -> QPointF:
        bar = self.win.tabs.tabBar()
        return QPointF(bar.mapTo(self.win, bar.tabRect(i).center()))

    # --- ações (geradores: cada yield = segundos de espera) --------------------------------
    def move(self, pt: QPointF, dur: float = 0.6):
        self.cursor_visible = True
        self.anim = (QPointF(self._cursor_pos()), QPointF(pt), time.monotonic(), dur)
        yield dur

    def click(self, pt: QPointF, action=None, dur: float = 0.55):
        yield from self.move(pt, dur)
        self.ripple_t, self.ripple_at = time.monotonic(), QPointF(pt)
        if action:
            self.do(action)
        yield 0.25

    def do(self, fn) -> None:
        try:
            fn()
        except Exception:
            self.errors.append(f"{self.timeline[-1]['id'] if self.timeline else '?'}: " + traceback.format_exc(limit=3))

    def tab(self, title: str):
        i = next(i for i in range(self.win.tabs.count()) if self.win.tabs.tabText(i) == title)
        yield from self.click(self.at_tab(i), lambda: self.win.tabs.setCurrentIndex(i))

    def show_in_tab(self, widget) -> None:
        sa = self.win.tabs.currentWidget()
        if hasattr(sa, "ensureWidgetVisible"):
            sa.ensureWidgetVisible(widget, 40, 120)

    def find(self, root, cls, pred):
        return next((w for w in root.findChildren(cls) if pred(w)), None)

    def combo_with(self, root, item_text: str) -> QComboBox | None:
        return self.find(root, QComboBox, lambda c: any(item_text in c.itemText(i) for i in range(c.count())))

    def button(self, root, text: str, cls=QPushButton):
        return self.find(root, cls, lambda b: text in b.text())


# ================================================================== cenas
def cena_00(d: Director):
    d.cursor_visible = False
    yield 1.0
    yield from d.move(d.at_preview(0.5, 0.55), 1.5)
    yield 2.0


def cena_01(d: Director):
    w = d.win
    yield from d.move(d.at(w.cmb_device), 0.8)
    yield 2.2
    for b in (w.btn_photo, w.btn_rec, w.btn_track, w.btn_gest, w.btn_chroma):
        yield from d.move(d.at(b), 0.55)
        yield 0.45
    home = d.button(w, "Início")
    yield from d.move(d.at(home), 0.5)
    yield 0.4
    yield from d.move(d.at(d.button(w, "Mesa")), 0.5)
    yield 1.0
    yield from d.move(d.at_preview(0.45, 0.5), 0.8)
    yield 1.6
    yield from d.move(d.at(w.tabs.tabBar(), 0.5, 0.5), 0.8)
    yield 1.8
    for key in ("fotografo", "video", "completo"):
        yield from d.click(d.at(w.cmb_profile), lambda k=key: w.cmb_profile.setCurrentIndex(w.cmb_profile.findData(k)), 0.5)
        yield 1.5


def cena_02(d: Director):
    w = d.win
    yield from d.tab("PTZ")
    yield 0.6
    from ptz_studio.widgets import JoystickWidget
    joy = d.find(w.tabs.currentWidget(), JoystickWidget, lambda x: True)
    if joy is not None:
        yield from d.move(d.at(joy), 0.6)
        yield 1.6
    yield from d.click(d.at_preview(0.70, 0.55), lambda: w.click_to_center(0.70, 0.55))
    yield 3.0
    zmax = w.cam_ranges.get("zoom", {}).get("max", 0)
    zoomp = d.button(w.tabs.currentWidget(), "Zoom +")
    if zoomp is not None:
        yield from d.move(d.at(zoomp), 0.5)
    if zmax:
        d.do(lambda: w.ptz.move_to(zoom=int(zmax * 0.45), duration=2.0))
        yield 3.0
        d.do(lambda: w.ptz.move_to(zoom=0, duration=1.5))
        yield 1.4
    b = w.preset_buttons[1]
    d.do(lambda: d.show_in_tab(b))
    yield from d.move(d.at(b), 0.6)
    yield 0.6
    yield from d.move(d.at(w.preset_buttons[2]), 0.5)
    d.do(d.go_home_framing)          # travelling suave (curva «Cinema») de volta ao plano geral
    yield 3.5


def cena_03(d: Director):
    w = d.win
    yield from d.tab("Imagem")
    d.do(lambda: d.show_in_tab(w.cmb_look))
    yield 0.4
    for look in ("Vivo", "Cinema", "Preto e branco", "Natural"):
        yield from d.click(d.at(w.cmb_look), lambda lk=look: w.cmb_look.setCurrentText(lk), 0.45)
        yield 2.3
    d.do(lambda: d.show_in_tab(w.cmb_grade))
    yield from d.click(d.at(w.cmb_grade), lambda: w.cmb_grade.setCurrentIndex(w.cmb_grade.findData("auto")), 0.6)
    yield 3.5


def cena_04(d: Director):
    w = d.win
    zeb, peak = w.overlay_checks["zebra"], w.overlay_checks["peaking"]
    d.do(lambda: d.show_in_tab(zeb))
    yield 0.6
    yield from d.click(d.at(zeb), lambda: zeb.setChecked(True))
    yield 2.4
    yield from d.click(d.at(peak), lambda: peak.setChecked(True))
    yield 2.4
    yield from d.click(d.at(zeb), lambda: zeb.setChecked(False), 0.4)
    yield from d.click(d.at(peak), lambda: peak.setChecked(False), 0.4)
    yield 0.8
    yield from d.move(d.at_preview(0.90, 0.88), 0.8)
    yield 2.5
    d.do(lambda: w.cmb_grade.setCurrentIndex(w.cmb_grade.findData("off")))


def cena_05(d: Director):
    w = d.win
    yield from d.tab("Chroma")
    yield 0.4
    yield from d.click(d.at(w.btn_chroma), lambda: w.btn_chroma.setChecked(True))
    yield 1.6
    tab = w.tabs.currentWidget()
    cal = d.button(tab, "Calibrar automaticamente")
    if cal is not None:
        d.do(lambda: d.show_in_tab(cal))
        yield from d.click(d.at(cal), cal.click)
    yield 2.6
    cmb_bg = d.combo_with(tab, "Cor sólida")
    if cmb_bg is not None:
        d.do(lambda: d.show_in_tab(cmb_bg))
        ck = w.settings["pipeline"]["chroma"]
        yield from d.click(d.at(cmb_bg), lambda: cmb_bg.setCurrentIndex(cmb_bg.findData("color")))
        yield 2.6
        ck["bg_path"] = str(WORK / "assets" / "fundo_estudio.png")
        yield from d.click(d.at(cmb_bg), lambda: cmb_bg.setCurrentIndex(cmb_bg.findData("image")))
        yield 3.4
        yield from d.click(d.at(cmb_bg), lambda: cmb_bg.setCurrentIndex(cmb_bg.findData("transparent")))
        yield 3.0
        yield from d.click(d.at(cmb_bg), lambda: cmb_bg.setCurrentIndex(cmb_bg.findData("image")))
    yield 1.5


def cena_06(d: Director):
    w = d.win
    d.do(lambda: w.btn_chroma.setChecked(False))
    yield from d.tab("Tracking")
    yield 0.6
    u, v = d.cushion_uv()
    d.badge = "Ctrl + clique"
    yield from d.move(d.at_preview(u, v), 0.8)
    yield 0.5
    yield from d.click(d.at_preview(u, v), lambda: w.track_at(u, v), 0.2)
    yield 1.2
    d.badge = ""
    yield 5.5
    yield from d.move(d.at(w.btn_track), 0.6)
    yield 2.2
    yield from d.move(d.at(w.btn_gest), 0.6)
    yield 2.5


def cena_07(d: Director):
    w = d.win
    d.do(lambda: w.set_tracking(False))
    d.do(d.go_home_framing)
    yield from d.tab("Captura")
    tab = w.tabs.currentWidget()
    proj = d.find(tab, QLineEdit, lambda e: e.text() == "Tutorial")
    if proj is not None:
        yield from d.move(d.at(proj, 0.3), 0.6)
    yield 2.6
    fmt = d.combo_with(tab, "DNG RAW")
    if fmt is not None:
        d.do(lambda: d.show_in_tab(fmt))
        yield from d.click(d.at(fmt), lambda: fmt.setCurrentIndex(fmt.findData("dng")))
        yield 2.4
        yield from d.click(d.at(fmt), lambda: fmt.setCurrentIndex(fmt.findData("png")))
    yield 1.0
    bt = d.button(tab, "Temporizador 3 s")
    if bt is not None:
        d.do(lambda: d.show_in_tab(bt))
        yield from d.click(d.at(bt), bt.click)
    yield 5.5


def cena_08(d: Director):
    w = d.win
    tab = w.tabs.currentWidget()
    g = d.combo_with(tab, "4:5 Instagram")
    if g is not None:
        d.do(lambda: d.show_in_tab(g))
        for key in ("4:5", "9:16", "passport"):
            yield from d.click(d.at(g), lambda k=key: g.setCurrentIndex(g.findData(k)), 0.45)
            yield 2.3
        d.do(lambda: g.setCurrentIndex(g.findData("off")))
    gh = d.find(tab, QCheckBox, lambda c: "Fantasma" in c.text())
    if gh is not None:
        yield from d.click(d.at(gh, 0.1), lambda: gh.setChecked(True))
        yield 2.8
        d.do(lambda: gh.setChecked(False))


def cena_09(d: Director):
    w = d.win
    tab = w.tabs.currentWidget()
    b = d.button(tab, "Revisão")
    if b is not None:
        d.do(lambda: d.show_in_tab(b))
        yield from d.click(d.at(b), lambda: None)
    yield 0.3
    def open_rv():
        import datetime as _dt
        from ptz_studio.review import ReviewWindow
        folder = Path(w.settings["output_dir"]) / _dt.date.today().strftime("%Y-%m-%d") / "Fotos"
        w._review_win = ReviewWindow(folder, w)
        d.offscreen(w._review_win)
    d.do(open_rv)
    yield 0.8
    rv = getattr(w, "_review_win", None)
    if rv is None:
        return
    d.target = rv
    d.cursor = QPointF(d.logical[0] * 0.5, d.logical[1] * 0.8)
    yield 1.2
    for key in (Qt.Key.Key_5, Qt.Key.Key_P, Qt.Key.Key_Left, Qt.Key.Key_3, Qt.Key.Key_C):
        d.badge = {Qt.Key.Key_5: "tecla 5 = ★★★★★", Qt.Key.Key_P: "P = escolher", Qt.Key.Key_Left: "← anterior",
                   Qt.Key.Key_3: "tecla 3 = ★★★", Qt.Key.Key_C: "C = comparar"}[key]
        d.do(lambda k=key: QTest.keyClick(rv, k))
        yield 1.7
    d.badge = ""
    yield 1.2


def cena_10(d: Director):
    w = d.win
    rv = getattr(w, "_review_win", None)
    if rv is not None:
        d.do(rv.close)
    d.target = w
    d.cursor = QPointF(d.logical[0] * 0.8, d.logical[1] * 0.5)
    tab = w.tabs.currentWidget()
    codec = d.combo_with(tab, "Intel QSV")
    if codec is not None:
        d.do(lambda: d.show_in_tab(codec))
        yield 0.3
        yield from d.move(d.at(codec), 0.6)
    yield 2.0
    log = d.find(tab, QCheckBox, lambda c: "Gravar em LOG" in c.text())
    if log is not None:
        yield from d.click(d.at(log, 0.05), lambda: log.setChecked(True))
        yield 2.2
        yield from d.click(d.at(log, 0.05), lambda: log.setChecked(False), 0.3)
    yield 0.5
    bt = d.button(tab, "Gravar com temporizador")
    if bt is not None:
        yield from d.click(d.at(bt), bt.click)
    yield 8.0
    d.do(lambda: w.toggle_record(False))
    yield 0.8


def cena_11(d: Director):
    w = d.win
    mesa = d.button(w, "Mesa")
    def open_sw():
        from ptz_studio.switcher_ui import SwitcherWindow
        w.switcher = SwitcherWindow(w)
        d.offscreen(w.switcher)
    yield from d.click(d.at(mesa), open_sw)
    yield 0.6
    sw = getattr(w, "switcher", None)
    if sw is None:
        return

    def add_sources():
        sw.engine.set_source(1, sw._make_source({"kind": "camera", "device": "Integrated Webcam", "slot": 1}))
        from ptz_studio.switcher import ImageSource
        sw.engine.set_source(2, ImageSource("Alflor", str(WORK / "assets" / "fundo_estudio.png")))
        sw._refresh_labels()
    d.do(add_sources)
    d.target = sw
    d.cursor = QPointF(d.logical[0] * 0.5, d.logical[1] * 0.6)
    yield 2.5
    pvw = getattr(sw, "pvw_buttons", None) or []
    cut = d.button(sw, "CUT")
    if len(pvw) > 2 and cut is not None:
        yield from d.click(d.at(pvw[1]), pvw[1].click)
        yield 1.0
        yield from d.click(d.at(cut), cut.click)
        yield 2.0
        yield from d.click(d.at(pvw[2]), pvw[2].click)
        yield 0.6
        yield from d.click(d.at(sw.btn_auto), sw.btn_auto.click)
        yield 2.6

        def lower():
            sw.ed_title.setText("Alflor Studio")
            sw.ed_sub.setText("Tutorial passo a passo")
            sw.chk_lower.setChecked(True)
        yield from d.click(d.at(sw.chk_lower, 0.1), lower)
        yield 2.4
        yield from d.click(d.at(pvw[0]), pvw[0].click)
        yield 0.5
        yield from d.click(d.at(cut), cut.click)
    yield 1.5


def cena_12(d: Director):
    w = d.win
    sw = getattr(w, "switcher", None)
    if sw is not None:
        d.do(lambda: sw.chk_lower.setChecked(False))
        d.do(sw.close)
    d.target = w
    d.cursor = QPointF(d.logical[0] * 0.7, d.logical[1] * 0.3)
    yield from d.tab("Ligações")
    yield 1.2
    qr = getattr(w, "lbl_qr", None)
    if qr is not None:
        d.do(lambda: d.show_in_tab(qr))
        yield from d.move(d.at(qr), 0.8)
    yield 2.5


def cena_13(d: Director):
    w = d.win
    yield from d.tab("PTZ")
    yield 0.8
    yield from d.move(d.at_preview(0.5, 0.6), 1.0)
    d.cursor_visible = False
    yield 2.0


CENAS = {"00_intro": cena_00, "01_interface": cena_01, "02_ptz": cena_02, "03_imagem": cena_03,
         "04_monitor": cena_04, "05_chroma": cena_05, "06_tracking": cena_06, "07_foto": cena_07,
         "08_guias": cena_08, "09_revisao": cena_09, "10_video": cena_10, "11_mesa": cena_11,
         "12_ligacoes": cena_12, "13_fim": cena_13}


def cushion_uv(self) -> tuple[float, float]:
    """Procura um objeto vermelho (almofada) para demonstrar o tracking; senão, o centro."""
    img = self.win.capture.latest(True)
    if img is None:
        return 0.5, 0.6
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    red = cv2.inRange(hsv, (0, 110, 60), (10, 255, 255)) | cv2.inRange(hsv, (165, 110, 60), (180, 255, 255))
    cnts, _ = cv2.findContours(red, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return 0.5, 0.6
    x, y, ww, hh = cv2.boundingRect(max(cnts, key=cv2.contourArea))
    H, W = img.shape[:2]
    return (x + ww / 2) / W, (y + hh / 2) / H


Director.cushion_uv = cushion_uv


def frame_scene(self, app) -> None:
    """Enquadra o plano geral: as cadeiras azuis ao centro (a PTZ não informa a posição)."""
    w = self.win
    fw = float((w.framer.calibration or {}).get("pan_fw", 620))
    for _ in range(5):
        img = w.capture.latest(False)
        if img is None:
            break
        hsv = cv2.cvtColor(cv2.resize(img, (640, 360)), cv2.COLOR_BGR2HSV)
        blue = cv2.inRange(hsv, (100, 80, 25), (130, 255, 170))
        blue[: 360 // 3] = 0                      # só a metade de baixo (as cadeiras)
        m = cv2.moments(blue)
        if m["m00"] < 255 * 800:
            print("enquadramento: cadeiras não encontradas", flush=True)
            break
        cx = m["m10"] / m["m00"] / 640
        print(f"enquadramento: cadeiras em x={cx:.2f}", flush=True)
        if abs(cx - 0.5) < 0.05:
            break
        w.ptz.nudge(dpan=(cx - 0.5) * fw)
        end = time.monotonic() + 3.0
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.02)
    st = w.ptz.state()
    self.home = (st.get("pan", 0), st.get("tilt", 0))


def go_home_framing(self) -> None:
    pan, tilt = getattr(self, "home", (0, 0))
    self.win.ptz.move_to(pan=pan, tilt=tilt, zoom=0, duration=2.5, easing="Cinema")


Director.frame_scene = frame_scene
Director.go_home_framing = go_home_framing


def make_assets() -> None:
    """Fundo de estúdio virtual na paleta Alflor (azul-noite + dourado) para o chroma e a mesa."""
    a = WORK / "assets"
    a.mkdir(parents=True, exist_ok=True)
    W, H = 1920, 1080
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W * 0.62) / W) ** 2 + ((yy - H * 0.35) / H) ** 2)
    top, bot = np.array([79, 52, 21], np.float32), np.array([30, 16, 8], np.float32)    # BGR #15344F → escuro
    k = np.clip(r * 1.5, 0, 1)[..., None]
    img = top * (1 - k) + bot * k
    for i in range(7):   # feixes de luz dourada suaves
        cx = W * (0.15 + 0.12 * i)
        band = np.exp(-((xx - cx - (yy - H) * 0.35) / (W * 0.018)) ** 2) * np.clip(1 - yy / H, 0, 1) * 0.10
        img += band[..., None] * np.array([31, 147, 200], np.float32)
    floor = np.clip((yy - H * 0.78) / (H * 0.22), 0, 1)[..., None]
    img = img * (1 - 0.45 * floor) + np.array([12, 10, 8], np.float32) * 0.45 * floor
    cv2.putText(img, "ALFLOR STUDIO", (int(W * 0.56), int(H * 0.2)), cv2.FONT_HERSHEY_DUPLEX, 2.2, (106, 196, 242), 3, cv2.LINE_AA)
    cv2.imwrite(str(a / "fundo_estudio.png"), np.clip(img, 0, 255).astype(np.uint8))


def main() -> int:
    make_assets()
    app = QApplication(sys.argv)
    d = Director(app)
    w = d.win
    t_wait = time.monotonic()
    while time.monotonic() - t_wait < 30 and (w.capture is None or w.capture.latest() is None):
        app.processEvents()
        time.sleep(0.05)
    if w.capture is None or w.capture.latest() is None:
        print("ERRO: câmara sem imagem")
        return 2
    end = time.monotonic() + 3
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    d.frame_scene(app)

    def pump(secs):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.02)
    # fotos reais (com looks diferentes) para a cena da revisão
    for look in ("Natural", "Vivo", "Cinema", "Quente", "Preto e branco"):
        w.cmb_look.setCurrentText(look)
        pump(1.2)
        w.take_photo("single")
        pump(1.0)
    w.cmb_look.setCurrentText("Natural")
    pump(1.0)

    order = [c["id"] for c in ROTEIRO["cenas"]]
    only = [s for s in os.environ.get("TUT_CENAS", "").split(",") if s]   # ensaio: só algumas cenas
    if only:
        order = [o for o in order if o in only]
    state = {"i": -1, "gen": None, "scene_end": 0.0}
    PAD = 0.9

    def next_scene():
        state["i"] += 1
        if state["i"] >= len(order):
            finish()
            return
        sid = order[state["i"]]
        d.timeline.append({"id": sid, "start": round(d.now(), 3), "voz": round(DUR[sid], 3)})
        state["gen"] = CENAS[sid](d)
        state["scene_end"] = d.now() + DUR[sid] + PAD
        print(f"[{d.now():6.1f}s] cena {sid} ({DUR[sid]:.1f}s de voz)", flush=True)
        step()

    def step():
        try:
            wait = next(state["gen"])
        except StopIteration:
            rest = state["scene_end"] - d.now()
            QTimer.singleShot(int(max(0.0, rest) * 1000), next_scene)
            return
        except Exception:
            d.errors.append(f"{order[state['i']]}: " + traceback.format_exc(limit=3))
            QTimer.singleShot(int(max(0.0, state["scene_end"] - d.now()) * 1000), next_scene)
            return
        QTimer.singleShot(int(max(0.0, float(wait)) * 1000), step)

    def finish():
        d.timeline.append({"id": "_fim", "start": round(d.now(), 3)})
        d.stop_recording()
        (WORK / "linha_tempo.json").write_text(json.dumps({"cenas": d.timeline, "frames": d.frames,
                                                           "erros": d.errors}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"fim: {d.now():.1f}s · {d.frames} frames ({d.frames / max(1, d.now()):.1f} fps) · {d.dropped} descartados · {len(d.errors)} erros", flush=True)
        for e in d.errors:
            print("ERRO:", e)
        w.close()
        app.quit()

    d.start_recording()
    QTimer.singleShot(300, next_scene)
    app.exec()
    return 0


if __name__ == "__main__":
    sys.exit(main())
