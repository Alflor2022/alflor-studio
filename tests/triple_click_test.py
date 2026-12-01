"""3 cliques = início; 2 cliques na imagem = ecrã inteiro (sem câmara).

Uso: .venv\\Scripts\\python.exe tests\\triple_click_test.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ptz_studio.config import Settings  # noqa: E402
from ptz_studio.widgets import ClickCounter, JoystickWidget, PreviewWidget  # noqa: E402

app = QApplication([])
L = Qt.MouseButton.LeftButton
fails: list[str] = []


def wait(ms: int) -> None:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def check(name: str, cond: bool) -> None:
    print(("  OK  " if cond else "  FALHOU  ") + name)
    if not cond:
        fails.append(name)


# ClickCounter
cc = ClickCounter(0.5)
check("contador 1,2,3 e recomeça", [cc.hit("a"), cc.hit("a"), cc.hit("a"), cc.hit("a")] == [1, 2, 3, 1])
cc2 = ClickCounter(0.05)
cc2.hit(); time.sleep(0.08)
check("contador: pausa longa recomeça em 1", cc2.hit() == 1)

# Imagem
settings = Settings()
settings.readonly = True
pv = PreviewWidget(settings)
pv.resize(640, 360)
pv.show()
ev = {"dbl": 0, "tri": 0, "click": 0}
pv.double_clicked.connect(lambda: ev.__setitem__("dbl", ev["dbl"] + 1))
pv.triple_clicked.connect(lambda: ev.__setitem__("tri", ev["tri"] + 1))
pv.clicked.connect(lambda *_: ev.__setitem__("click", ev["click"] + 1))
c = QPoint(320, 180)
QTest.mouseClick(pv, L, pos=c); QTest.mouseDClick(pv, L, pos=c)
wait(QApplication.styleHints().mouseDoubleClickInterval() + 200)
check("imagem: 2 cliques = ecrã inteiro (1 vez), sem início", ev["dbl"] == 1 and ev["tri"] == 0)
ev.update(dbl=0, tri=0)
wait(700)
QTest.mouseClick(pv, L, pos=c); QTest.mouseDClick(pv, L, pos=c); QTest.mouseClick(pv, L, pos=c)
wait(QApplication.styleHints().mouseDoubleClickInterval() + 200)
check("imagem: 3 cliques = início, sem ecrã inteiro", ev["tri"] == 1 and ev["dbl"] == 0)

# Joystick
joy = JoystickWidget()
joy.show()
je = {"tri": 0}
joy.tripled.connect(lambda: je.__setitem__("tri", je["tri"] + 1))
jc = QPoint(85, 85)
QTest.mouseClick(joy, L, pos=jc); QTest.mouseDClick(joy, L, pos=jc)
wait(50)
check("joystick: 2 cliques não vão ao início", je["tri"] == 0)
wait(700)
QTest.mouseClick(joy, L, pos=jc); QTest.mouseDClick(joy, L, pos=jc); QTest.mouseClick(joy, L, pos=jc)
wait(50)
check("joystick: 3 cliques = início", je["tri"] == 1)
check("joystick: volta ao centro", joy._pos.x() == 0 and joy._pos.y() == 0 and not joy._active)

print("RESULTADO:", "TUDO OK" if not fails else f"{len(fails)} falha(s)")
sys.exit(1 if fails else 0)
