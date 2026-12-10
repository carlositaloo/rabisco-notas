"""Gera o Rabisco Notas para Windows.

1. Cria os ícones na pasta icons/ (programa + .md, .txt, .cfg, .csv) com gerar_icones.py.
2. Gera o programa com PyInstaller em formato de pasta: dist/RabiscoNotas/RabiscoNotas.exe
3. Se o Inno Setup estiver instalado, gera o instalador: instalador/RabiscoNotas-Setup.exe

Uso:  python gerar_exe.py
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
os.chdir(AQUI)


def gerar_icone():
    # roda em outro processo: os ícones precisam das fontes do Windows (sem modo offscreen)
    env = dict(os.environ)
    env.pop("QT_QPA_PLATFORM", None)
    subprocess.run([sys.executable, "gerar_icones.py"], check=True, env=env)


def gerar_exe():
    for d in ("build", "dist"):
        shutil.rmtree(AQUI / d, ignore_errors=True)
    # tira partes grandes do Qt que o app não usa
    fora = ["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
            "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtQuick", "PySide6.QtQml",
            "PySide6.QtQuick3D", "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization",
            "PySide6.QtPdf", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql",
            "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtOpenGL", "tkinter", "numpy", "PIL"]
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
           "--name", "RabiscoNotas", "--icon", "icons/rabisco.ico",
           "--collect-submodules", "pygments.lexers", "--collect-submodules", "pygments.styles",
           "--collect-submodules", "pygments.formatters"]
    for m in fora:
        cmd += ["--exclude-module", m]
    cmd.append("rabisco.pyw")
    subprocess.run(cmd, check=True)
    exe = AQUI / "dist" / "RabiscoNotas" / "RabiscoNotas.exe"
    print("exe:", exe, f"{exe.stat().st_size / 1e6:.1f} MB" if exe.exists() else "NÃO GEROU")


def gerar_instalador():
    iscc = None
    for c in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
              Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
              Path(r"C:\Program Files\Inno Setup 6\ISCC.exe")):
        if c.exists():
            iscc = c
            break
    if iscc is None:
        print("Inno Setup não encontrado: instalador não gerado (o exe em dist/ funciona sozinho).")
        return
    subprocess.run([str(iscc), "instalador.iss"], check=True)
    print("instalador:", AQUI / "instalador" / "RabiscoNotas-Setup.exe")


if __name__ == "__main__":
    gerar_icone()
    gerar_exe()
    gerar_instalador()
