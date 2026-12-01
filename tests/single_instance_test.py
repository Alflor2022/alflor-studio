"""Teste da instância única (sem câmara, não toca na cópia do utilizador: usa um canal próprio).

Uso: .venv\\Scripts\\python.exe tests\\single_instance_test.py
Corre main() verdadeiro com MainWindow substituída por uma janela vazia:
  1.ª cópia abre; 2.ª cópia sai logo e a 1.ª recebe o pedido de vir à frente;
  3.ª cópia com --restart espera que a 1.ª feche e depois abre.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = f"AlflorStudio-teste-{os.getpid()}"


def child(role: str, life_s: float) -> int:
    sys.path.insert(0, str(ROOT))
    from PySide6.QtCore import QTimer, Signal
    from PySide6.QtWidgets import QMainWindow
    import ptz_studio.single_instance as si
    import ptz_studio.app as appmod

    si.server_name = lambda: os.environ["ALFLOR_TEST_PIPE"]

    class FakeWin(QMainWindow):
        notify = Signal(str)

        def __init__(self, test_mode=False):
            super().__init__()
            print(f"{role}: abriu janela", flush=True)
            QTimer.singleShot(int(life_s * 1000), self.close)

        def bring_to_front(self):
            print(f"{role}: pedido para vir à frente", flush=True)

    appmod.MainWindow = FakeWin
    sys.argv = [sys.argv[0]] + [a for a in sys.argv[1:] if a.startswith("--") and a != "--child"]
    rc = appmod.main()
    print(f"{role}: saiu rc={rc}", flush=True)
    return rc


def spawn(role: str, life_s: float, *extra: str) -> subprocess.Popen:
    env = dict(os.environ, ALFLOR_TEST_PIPE=NAME, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
    return subprocess.Popen([sys.executable, __file__, "--child", role, str(life_s), *extra],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", env=env, cwd=str(ROOT))


def main() -> int:
    fails = []
    a = spawn("A", 8.0)
    first = a.stdout.readline()  # o import da app demora ~10 s: esperar que A esteja aberta e à escuta
    if "A: abriu janela" not in first:
        print("A não abriu:", first)
        return 1
    t0 = time.monotonic()
    b = spawn("B", 6.0)
    out_b, _ = b.communicate(timeout=20)
    dt_b = time.monotonic() - t0
    c = spawn("C", 1.0, "--restart")  # simula a reabertura após atualização
    out_a, _ = a.communicate(timeout=30)
    out_a = first + out_a
    out_c, _ = c.communicate(timeout=40)
    for n, o in (("A", out_a), ("B", out_b), ("C", out_c)):
        print(f"--- {n}\n{o.strip()}")
    if "B: abriu janela" in out_b or "rc=0" not in out_b:
        fails.append("a 2.ª cópia abriu janela ou não saiu com 0")
    if dt_b > 10:
        fails.append(f"a 2.ª cópia demorou {dt_b:.1f}s a sair")
    if "A: pedido para vir à frente" not in out_a:
        fails.append("a 1.ª cópia não recebeu o pedido de vir à frente")
    if "C: abriu janela" not in out_c:
        fails.append("com --restart a nova cópia não abriu depois de a antiga fechar")
    if out_a.count("pedido para vir à frente") > 1:
        fails.append("o --restart também trouxe a janela antiga à frente")
    for f in fails:
        print("FALHOU:", f)
    print("OK" if not fails else f"{len(fails)} falha(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    if "--child" in sys.argv:
        i = sys.argv.index("--child")
        sys.exit(child(sys.argv[i + 1], float(sys.argv[i + 2])))
    sys.exit(main())
