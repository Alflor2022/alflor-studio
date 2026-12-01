"""Widgets: pré-visualização com ferramentas de enquadramento e joystick virtual."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

ACCENT = QColor("#ff8a3d")


GUIDES = {"off": ("Sem guia", None), "1:1": ("1:1 quadrado", 1.0), "4:5": ("4:5 Instagram", 0.8),
          "9:16": ("9:16 Reels/TikTok/Stories", 9 / 16), "3:2": ("3:2 fotografia", 1.5),
          "2.39:1": ("2.39:1 cinema", 2.39), "passport": ("Foto tipo passe 35×45", 35 / 45)}


def _dbl_interval_ms() -> int:
    return QApplication.styleHints().mouseDoubleClickInterval() if QApplication.instance() else 500


class ClickCounter:
    """Conta cliques seguidos por botão (gestos de 3 cliques). Ao 3.º recomeça do zero."""

    def __init__(self, gap_s: float = 0.5) -> None:
        self.gap = gap_s
        self._d: dict = {}

    def hit(self, key=None) -> int:
        now = time.monotonic()
        t, n = self._d.get(key, (0.0, 0))
        n = n + 1 if now - t < self.gap else 1
        self._d[key] = (now, 0 if n >= 3 else n)
        return n


class PreviewWidget(QWidget):
    """Monitor: clique = centrar, arrastar = mover, roda = zoom, botão direito = escolher sujeito."""

    ghost: QImage | None = None       # última foto (fantasma para alinhar a seguinte)

    clicked = Signal(float, float)          # coordenadas normalizadas da imagem mostrada
    drag_velocity = Signal(float, float)
    drag_end = Signal()
    wheel_zoom = Signal(int)
    subject_selected = Signal(float, float, float, float)
    click_track = Signal(float, float)
    color_pick = Signal(float, float)       # Alt + clique = conta-gotas do chroma
    double_clicked = Signal()   # 2 cliques: ecrã inteiro (espera um instante para ver se vem o 3.º)
    triple_clicked = Signal()   # 3 cliques: ir ao início

    def __init__(self, settings, parent=None) -> None:
        super().__init__(parent)
        self._dbl_timer = QTimer(self, singleShot=True)  # adia o «ecrã inteiro» para distinguir 2 de 3 cliques
        self._dbl_timer.timeout.connect(self.double_clicked.emit)
        self.settings = settings
        self.image: QImage | None = None
        self.meta: dict = {}
        self.message = "Sem imagem"
        self.info = ""
        self.countdown = 0
        self.countdown_label = ""        # ex.: "● REC em" (temporizador de gravação)
        self.hud_state: dict = {}         # partilhado com o HudBurner (estado, claquete, relógio…)
        self._logo_pix = None
        self.recording = False
        self.rec_time = ""
        self.composition = (0.5, 0.5)
        self.setMinimumSize(480, 270)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._press: QPointF | None = None
        self._dragging = False
        self._select_start: QPointF | None = None
        self._select_rect: QRectF | None = None

    def set_frame(self, img: QImage, meta: dict) -> None:
        self.image = img
        self.meta = meta
        self.update()

    # --- geometria -------------------------------------------------------------------
    def image_rect(self) -> QRectF:
        if not self.image or self.image.isNull():
            return QRectF(self.rect())
        iw, ih = self.image.width(), self.image.height()
        s = min(self.width() / iw, self.height() / ih)
        w, h = iw * s, ih * s
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _draw_histogram(self, p: QPainter, r: QRectF, hist) -> None:
        """Histograma RGB (como no Lightroom) com aviso de altas luzes/sombras cortadas."""
        hw, hh = 200, 76
        hx, hy = r.right() - hw - 12, r.bottom() - hh - 12
        p.fillRect(QRectF(hx, hy, hw, hh), QColor(0, 0, 0, 150))
        chans = hist["rgb"] if isinstance(hist, dict) else [hist]
        cols = (QColor(60, 120, 255, 170), QColor(60, 220, 100, 170), QColor(255, 70, 70, 170)) if len(chans) == 3 \
            else (QColor(255, 255, 255, 120),)
        old = p.compositionMode()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)   # sobreposição R+G+B = branco
        for ch, col in zip(chans, cols):
            path = QPainterPath(QPointF(hx, hy + hh))
            n = len(ch)
            for i, v in enumerate(ch):
                path.lineTo(QPointF(hx + hw * i / (n - 1), hy + hh - float(v) * (hh - 4)))
            path.lineTo(QPointF(hx + hw, hy + hh))
            p.fillPath(path, col)
        p.setCompositionMode(old)
        if not isinstance(hist, dict):
            return
        warn = []
        if hist["clip_hi"] > 0.005:
            warn.append(f"altas {hist['clip_hi'] * 100:.1f}%")
            p.fillRect(QRectF(hx + hw - 4, hy, 4, hh), QColor(255, 60, 60))
        if hist["clip_lo"] > 0.02:
            warn.append(f"sombras {hist['clip_lo'] * 100:.1f}%")
            p.fillRect(QRectF(hx, hy, 4, hh), QColor(80, 140, 255))
        if warn:
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            p.setPen(QColor("#ff6b6b"))
            p.drawText(QRectF(hx, hy - 18, hw, 16), Qt.AlignmentFlag.AlignRight, "⚠ cortado: " + " · ".join(warn))

    def _draw_guide(self, p: QPainter, r: QRectF, key: str) -> None:
        """Guia de corte para o formato final (Instagram, Reels, passe…): escurece o que fica de fora."""
        label, aspect = GUIDES.get(key, ("", None))
        if not aspect:
            return
        if aspect < r.width() / r.height():
            gh = r.height() * (0.92 if key == "passport" else 1.0)
            gw = gh * aspect
        else:
            gw = r.width()
            gh = gw / aspect
        g = QRectF(r.center().x() - gw / 2, r.center().y() - gh / 2, gw, gh)
        shade = QPainterPath()
        shade.addRect(r)
        inner = QPainterPath()
        inner.addRect(g)
        p.fillPath(shade.subtracted(inner), QColor(0, 0, 0, 120))
        p.setPen(QPen(QColor(255, 200, 0, 200), 1.5, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(g)
        if key == "passport":   # cabeça 70–80% da altura, olhos a ~45% do topo (normas de passe)
            p.setPen(QPen(QColor(255, 255, 255, 170), 1.5))
            p.drawEllipse(QRectF(g.center().x() - g.width() * 0.29, g.y() + g.height() * 0.10, g.width() * 0.58, g.height() * 0.72))
            p.setPen(QPen(QColor(255, 255, 255, 110), 1, Qt.PenStyle.DotLine))
            for fy in (0.40, 0.50):
                p.drawLine(QPointF(g.left(), g.y() + g.height() * fy), QPointF(g.right(), g.y() + g.height() * fy))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        p.setPen(QColor(255, 200, 0, 220))
        p.drawText(QPointF(g.x() + 6, g.y() + 16), label)

    def _norm(self, p: QPointF) -> tuple[float, float]:
        r = self.image_rect()
        return (min(1, max(0, (p.x() - r.x()) / r.width())), min(1, max(0, (p.y() - r.y()) / r.height())))

    # --- desenho --------------------------------------------------------------------------
    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#07090c"))
        r = self.image_rect()
        if not self.image:
            p.setPen(QColor("#8b95a5"))
            p.setFont(QFont("Segoe UI", 13))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        p.drawImage(r, self.image)
        comp = self.settings.get("compose", {})
        if self.ghost is not None and comp.get("ghost"):
            p.setOpacity(float(comp.get("ghost_opacity", 0.35)))
            p.drawImage(r, self.ghost)
            p.setOpacity(1.0)
        self._draw_guide(p, r, comp.get("guide", "off"))
        ov = self.settings["overlays"]
        from . import hud
        scr = lambda key: hud.on(self.settings, key, "screen")
        thin = QPen(QColor(255, 255, 255, 90), 1)
        if ov["grid"]:
            p.setPen(thin)
            for i in (1, 2):
                x = r.x() + r.width() * i / 3
                y = r.y() + r.height() * i / 3
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        if ov["safe"]:
            for frac, col in ((0.9, QColor(255, 255, 255, 110)), (0.8, QColor(255, 200, 0, 110))):
                p.setPen(QPen(col, 1, Qt.PenStyle.DashLine))
                p.drawRect(QRectF(r.x() + r.width() * (1 - frac) / 2, r.y() + r.height() * (1 - frac) / 2, r.width() * frac, r.height() * frac))
        # centro
        if scr("center"):
            p.setPen(QPen(QColor(255, 255, 255, 140), 1))
            c = r.center()
            p.drawLine(QPointF(c.x() - 10, c.y()), QPointF(c.x() + 10, c.y()))
            p.drawLine(QPointF(c.x(), c.y() - 10), QPointF(c.x(), c.y() + 10))
        # sujeito em tracking
        box = self.meta.get("box")
        if box and scr("track"):
            bx = QRectF(r.x() + box[0] * r.width(), r.y() + box[1] * r.height(), box[2] * r.width(), box[3] * r.height())
            p.setPen(QPen(ACCENT, 2))
            L = min(bx.width(), bx.height()) * 0.25
            for (x, y, dx, dy) in ((bx.left(), bx.top(), 1, 1), (bx.right(), bx.top(), -1, 1), (bx.left(), bx.bottom(), 1, -1), (bx.right(), bx.bottom(), -1, -1)):
                p.drawLine(QPointF(x, y), QPointF(x + dx * L, y))
                p.drawLine(QPointF(x, y), QPointF(x, y + dy * L))
            tx, ty = self.composition
            p.setPen(QPen(QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 150), 1, Qt.PenStyle.DotLine))
            p.drawEllipse(QPointF(r.x() + tx * r.width(), r.y() + ty * r.height()), 6, 6)
        if self._select_rect:
            p.setPen(QPen(QColor("#3ddc84"), 2, Qt.PenStyle.DashLine))
            p.drawRect(self._select_rect)
        # mãos detetadas pela IA e gesto reconhecido
        hands = self.meta.get("hands") or []
        if hands and scr("hands"):
            from .gestures import GESTURES
            p.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
            for (hx, hy, hw, hh), gesture in hands:
                hr = QRectF(r.x() + hx * r.width(), r.y() + hy * r.height(), hw * r.width(), hh * r.height())
                p.setPen(QPen(QColor(61, 220, 132) if gesture else QColor(255, 255, 255, 120), 2 if gesture else 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(hr, 6, 6)
                if gesture:
                    p.drawText(QPointF(hr.x(), hr.y() - 6), GESTURES.get(gesture, gesture))
        state = self.meta.get("state")
        if state and state != "parado" and scr("status"):
            p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
            p.setPen(ACCENT if state == "a seguir" else QColor("#ffcf5c"))
            p.drawText(QPointF(r.right() - 160, r.y() + 24), f"◎ {state}")
        # histograma
        hist = self.meta.get("hist")
        if ov["hist"] and hist is not None:
            self._draw_histogram(p, r, hist)
        # textos
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        p.setPen(QColor(255, 255, 255, 220))
        if scr("info"):
            p.drawText(QRectF(r.x() + 12, r.bottom() - 28, r.width() - 220, 20), Qt.AlignmentFlag.AlignLeft, self.info)
        hs = self.hud_state
        y_top = r.y() + (44 if self.recording and scr("rec") else 14)
        if scr("status") and hs.get("status"):
            p.setPen(QColor("#ffb27a"))
            p.drawText(QPointF(r.x() + 14, y_top + 12), hs["status"])
        if scr("clock"):
            import datetime as _dt
            p.setPen(QColor("white"))
            p.drawText(QRectF(r.x(), r.y() + 8, r.width() - 14, 20), Qt.AlignmentFlag.AlignRight, _dt.datetime.now().strftime("%d/%m/%Y  %H:%M:%S"))
        if scr("slate") and hs.get("slate"):
            p.setPen(QColor("white"))
            p.drawText(QRectF(r.x(), r.y() + 30, r.width() - 14, 20), Qt.AlignmentFlag.AlignRight, hs["slate"])
        if scr("timecode") and self.recording and hs.get("rec_start"):
            import time as _t
            el = max(0.0, _t.time() - hs["rec_start"])
            fps = max(1, int(round(hs.get("fps", 30))))
            p.setFont(QFont("Consolas", 14, QFont.Weight.Bold))
            p.setPen(QColor("white"))
            p.drawText(QRectF(r.x(), r.bottom() - 60, r.width(), 24), Qt.AlignmentFlag.AlignCenter,
                       f"{int(el // 3600):02d}:{int(el % 3600 // 60):02d}:{int(el % 60):02d}:{int((el % 1) * fps):02d}")
            p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        if scr("logo"):
            path = self.settings.get("hud", {}).get("_logo_path", "")
            if path and (self._logo_pix is None or self._logo_pix[0] != path):
                from PySide6.QtGui import QPixmap
                self._logo_pix = (path, QPixmap(path))
            if path and self._logo_pix and not self._logo_pix[1].isNull():
                lp = self._logo_pix[1].scaledToWidth(int(r.width() * 0.12), Qt.TransformationMode.SmoothTransformation)
                corner = self.settings["hud"].get("_logo_corner", "br")
                lx = r.right() - lp.width() - 14 if corner in ("tr", "br") else r.x() + 14
                ly = r.y() + 14 if corner in ("tr", "tl") else r.bottom() - lp.height() - 14
                p.drawPixmap(int(lx), int(ly), lp)
        if self.recording and scr("rec"):
            p.setBrush(QBrush(QColor("#ff3b4a")))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(r.x() + 22, r.y() + 22), 7, 7)
            p.setPen(QColor("white"))
            p.drawText(QPointF(r.x() + 36, r.y() + 27), f"REC  {self.rec_time}")
        if self.countdown and scr("countdown"):
            if self.countdown_label:  # gravação com temporizador: legenda vermelha por cima do número
                p.setFont(QFont("Segoe UI", 26, QFont.Weight.Bold))
                p.setPen(QColor("#ff3b4a"))
                p.drawText(QRectF(r.x(), r.center().y() - 150, r.width(), 50), Qt.AlignmentFlag.AlignCenter, self.countdown_label)
            p.setFont(QFont("Segoe UI", 96, QFont.Weight.Bold))
            p.setPen(QColor(255, 255, 255, 230))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(self.countdown))

    # --- rato -----------------------------------------------------------------------------
    def mousePressEvent(self, ev) -> None:
        self.setFocus()
        if ev.button() == Qt.MouseButton.LeftButton and self._dbl_timer.isActive():
            self._dbl_timer.stop()          # 3.º clique logo a seguir ao duplo: ir ao início
            self.triple_clicked.emit()
            return
        shift = bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if ev.button() == Qt.MouseButton.LeftButton and ev.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.color_pick.emit(*self._norm(ev.position()))   # Alt + clique = conta-gotas do chroma
            return
        if ev.button() == Qt.MouseButton.LeftButton and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.click_track.emit(*self._norm(ev.position()))  # Ctrl + clique = seguir este objeto
            return
        # escolher sujeito: botão direito arrastado OU Shift + botão esquerdo (touchpads)
        if ev.button() == Qt.MouseButton.RightButton or (ev.button() == Qt.MouseButton.LeftButton and shift):
            self._select_button = ev.button()
            self._select_start = ev.position()
            self._select_rect = QRectF(ev.position(), ev.position())
        elif ev.button() == Qt.MouseButton.LeftButton:
            self._press = ev.position()
            self._dragging = False

    def mouseMoveEvent(self, ev) -> None:
        if self._press is not None:
            d = ev.position() - self._press
            if self._dragging or math.hypot(d.x(), d.y()) > 8:
                self._dragging = True
                r = self.image_rect()
                vx = max(-1.0, min(1.0, d.x() / (r.width() * 0.3)))
                vy = max(-1.0, min(1.0, -d.y() / (r.height() * 0.3)))
                self.drag_velocity.emit(vx, vy)
        if self._select_start is not None:
            self._select_rect = QRectF(self._select_start, ev.position()).normalized()
            self.update()

    def mouseReleaseEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton and self._press is not None:
            if self._dragging:
                self.drag_end.emit()
            else:
                self.clicked.emit(*self._norm(ev.position()))
            self._press = None
            self._dragging = False
        elif ev.button() == getattr(self, "_select_button", None) and self._select_rect is not None:
            rect = self._select_rect
            self._select_start = None
            self._select_rect = None
            if rect.width() > 10 and rect.height() > 10:
                x0, y0 = self._norm(rect.topLeft())
                x1, y1 = self._norm(rect.bottomRight())
                self.subject_selected.emit(x0, y0, x1 - x0, y1 - y0)
            self.update()

    def mouseDoubleClickEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton:
            self._dbl_timer.start(_dbl_interval_ms())

    def wheelEvent(self, ev) -> None:
        notches = ev.angleDelta().y() / 120  # cada "clique" da roda conta (antes só contava 1 por evento)
        if notches:
            self.wheel_zoom.emit(int(round(notches)) or (1 if notches > 0 else -1))


class JoystickWidget(QWidget):
    """Joystick virtual: arrastar o botão central; volta ao centro ao largar."""

    moved = Signal(float, float)
    released = Signal()
    tripled = Signal()      # 3 cliques: ir já para o ponto inicial (home)
    marked = Signal()       # botão direito: marcar a posição actual como novo ponto inicial

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(170, 170)
        self.setToolTip("Arrastar = mover · 3 cliques = ir ao início · botão direito = definir início aqui")
        self._pos = QPointF(0, 0)
        self._active = False
        self._dbl_at = 0.0

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        R = self.width() / 2 - 4
        p.setPen(QPen(QColor("#2a313c"), 1))
        p.setBrush(QColor("#151a21"))
        p.drawEllipse(c, R, R)
        p.setPen(QPen(QColor("#2a313c"), 1, Qt.PenStyle.DotLine))
        p.drawEllipse(c, R * 0.5, R * 0.5)
        k = c + self._pos * (R - 26)
        p.setPen(QPen(ACCENT, 2))
        p.setBrush(QColor("#2d3541"))
        p.drawEllipse(k, 24, 24)

    def _update(self, pos: QPointF) -> None:
        c = QPointF(self.width() / 2, self.height() / 2)
        R = self.width() / 2 - 30
        d = (pos - c) / R
        m = math.hypot(d.x(), d.y())
        if m > 1:
            d /= m
        self._pos = d
        self.moved.emit(d.x(), -d.y())
        self.update()

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.RightButton:
            self.marked.emit()
            return
        if time.monotonic() - self._dbl_at < _dbl_interval_ms() / 1000:
            self._dbl_at = 0.0             # 3.º clique: ir ao início (não arrasta)
            self._active = False
            self._pos = QPointF(0, 0)
            self.update()
            self.tripled.emit()
            return
        self._active = True
        self._update(ev.position())

    def mouseMoveEvent(self, ev) -> None:
        if self._active:
            self._update(ev.position())

    def mouseReleaseEvent(self, _ev) -> None:
        self._active = False
        self._pos = QPointF(0, 0)
        self.released.emit()
        self.update()

    def mouseDoubleClickEvent(self, ev) -> None:
        self._active = False
        self._pos = QPointF(0, 0)
        self.update()
        self.released.emit()
        if ev.button() == Qt.MouseButton.LeftButton:
            self._dbl_at = time.monotonic()
