"""Gera os ícones do Rabisco Notas na pasta icons/.

- rabisco.ico : ícone do programa
- md.ico, txt.ico, cfg.ico, csv.ico : ícones dos arquivos abertos com o Rabisco Notas
- previa.png  : todos os ícones lado a lado, para conferir o desenho

Cada .ico leva vários tamanhos desenhados um a um (16 a 256 px), para ficar nítido
no Explorer, na barra de tarefas e no menu Iniciar.

Uso:  python gerar_icones.py
"""
import importlib.machinery
import importlib.util
import os
import struct
from pathlib import Path

# não usar QT_QPA_PLATFORM=offscreen aqui: no Windows ele não acha as fontes e as letras viram quadrados

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen

AQUI = Path(__file__).resolve().parent
PASTA = AQUI / "icons"
TAMANHOS = (16, 20, 24, 32, 40, 48, 64, 128, 256)

TIPOS = {
    #  nome  : (rótulo, cor)
    "md":  ("MD", "#1f6feb"),
    "txt": ("TXT", "#6e7781"),
    "cfg": ("CFG", "#bf8700"),
    "csv": ("CSV", "#1a7f37"),
}


def carregar_app():
    src = AQUI / "rabisco.pyw"
    loader = importlib.machinery.SourceFileLoader("rabisco_app", str(src))
    spec = importlib.util.spec_from_file_location("rabisco_app", src, loader=loader)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pena(cor, largura):
    return QPen(QColor(cor), largura, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def desenhar_glifo(p, tipo, s, cor, x0, y0, x1, y1):
    """Desenho do meio da folha, dentro da caixa (x0,y0)-(x1,y1) em pixels."""
    w, h = x1 - x0, y1 - y0
    lw = max(1.3, s * 0.05)
    p.setBrush(Qt.NoBrush)
    if tipo == "txt":
        p.setPen(pena(cor, lw))
        for i, fim in enumerate((1.0, 1.0, 1.0, 0.62)):
            y = y0 + h * (0.12 + i * 0.25)
            p.drawLine(QPointF(x0, y), QPointF(x0 + w * fim, y))
    elif tipo == "md":
        # marca do Markdown: M e uma seta para baixo
        p.setPen(pena(cor, lw))
        m = QPainterPath(QPointF(x0, y1))
        m.lineTo(x0, y0)
        m.lineTo(x0 + w * 0.25, y0 + h * 0.45)
        m.lineTo(x0 + w * 0.50, y0)
        m.lineTo(x0 + w * 0.50, y1)
        p.drawPath(m)
        ax = x0 + w * 0.82
        p.drawLine(QPointF(ax, y0), QPointF(ax, y1))
        seta = QPainterPath(QPointF(ax - w * 0.17, y1 - h * 0.34))
        seta.lineTo(ax, y1)
        seta.lineTo(ax + w * 0.17, y1 - h * 0.34)
        p.drawPath(seta)
    elif tipo == "cfg":
        # engrenagem
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        r = min(w, h) / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(cor))
        dente_w, dente_h = r * 0.42, r * 0.36
        for i in range(8):
            p.save()
            p.translate(cx, cy)
            p.rotate(i * 45)
            p.drawRoundedRect(QRectF(-dente_w / 2, -r, dente_w, dente_h + r * 0.2), r * 0.08, r * 0.08)
            p.restore()
        p.drawEllipse(QPointF(cx, cy), r * 0.74, r * 0.74)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(cx, cy), r * 0.30, r * 0.30)
    elif tipo == "csv":
        # tabela 3 x 3 com cabeçalho
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(cor).lighter(175))
        p.drawRect(QRectF(x0, y0, w, h / 3))
        p.setBrush(Qt.NoBrush)
        p.setPen(pena(cor, max(1.0, s * 0.035)))
        p.drawRect(QRectF(x0, y0, w, h))
        for i in (1, 2):
            p.drawLine(QPointF(x0 + w * i / 3, y0), QPointF(x0 + w * i / 3, y1))
            p.drawLine(QPointF(x0, y0 + h * i / 3), QPointF(x1, y0 + h * i / 3))


def desenhar_arquivo(p, tipo, s):
    """Folha branca com a ponta dobrada, o desenho do tipo e a etiqueta colorida."""
    rotulo, cor = TIPOS[tipo]
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    pequeno = s <= 24
    L, T, R, B = s * 0.17, s * 0.05, s * 0.83, s * 0.95
    dobra = s * 0.22
    folha = QPainterPath(QPointF(L, T))
    folha.lineTo(R - dobra, T)
    folha.lineTo(R, T + dobra)
    folha.lineTo(R, B)
    folha.lineTo(L, B)
    folha.closeSubpath()
    p.setPen(QPen(QColor("#afb8c1"), max(1.0, s * 0.02)))
    p.setBrush(QColor("#ffffff"))
    p.drawPath(folha)
    canto = QPainterPath(QPointF(R - dobra, T))
    canto.lineTo(R - dobra, T + dobra)
    canto.lineTo(R, T + dobra)
    canto.closeSubpath()
    p.setBrush(QColor("#d0d7de"))
    p.drawPath(canto)

    if pequeno:
        # 16-24 px: sem letras; uma faixa colorida embaixo e o desenho maior
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(cor))
        p.drawRect(QRectF(L, B - s * 0.22, R - L, s * 0.22))
        desenhar_glifo(p, tipo, s, cor, s * 0.30, s * 0.32, s * 0.70, s * 0.62)
        return

    desenhar_glifo(p, tipo, s, cor, s * 0.30, s * 0.24, s * 0.70, s * 0.52)
    # etiqueta com o tipo, saindo um pouco para a esquerda da folha
    bw = s * (0.56 if len(rotulo) == 2 else 0.66)
    bx, by, bh = s * 0.09, s * 0.62, s * 0.22
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(cor))
    p.drawRoundedRect(QRectF(bx, by, bw, bh), s * 0.05, s * 0.05)
    f = QFont("Segoe UI")
    f.setBold(True)
    f.setPixelSize(max(6, int(s * 0.15)))
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    p.drawText(QRectF(bx, by, bw, bh), Qt.AlignCenter, rotulo)


def imagem(desenho, s):
    img = QImage(s, s, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    desenho(p, s)
    p.end()
    return img


def png_bytes(img):
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def salvar_ico(caminho, desenho):
    """Arquivo .ico com uma imagem PNG para cada tamanho."""
    partes = [(s, png_bytes(imagem(desenho, s))) for s in TAMANHOS]
    cab = struct.pack("<HHH", 0, 1, len(partes))
    pos = 6 + 16 * len(partes)
    entradas, dados = b"", b""
    for s, png in partes:
        lado = 0 if s >= 256 else s
        entradas += struct.pack("<BBBBHHII", lado, lado, 0, 0, 1, 32, len(png), pos)
        dados += png
        pos += len(png)
    caminho.write_bytes(cab + entradas + dados)


def salvar_previa(app_mod):
    """previa.png: os ícones em 256, 48, 32 e 16 px, sobre fundo escuro e claro."""
    desenhos = [("app", app_mod.draw_app_icon)] + [
        (t, (lambda tt: lambda p, s: desenhar_arquivo(p, tt, s))(t)) for t in TIPOS]
    col, lin = 150, 330
    img = QImage(col * len(desenhos), lin * 2, QImage.Format_ARGB32)
    p = QPainter(img)
    for fundo_i, fundo in enumerate(("#0d1117", "#f6f8fa")):
        p.fillRect(0, fundo_i * lin, img.width(), lin, QColor(fundo))
        for i, (_n, d) in enumerate(desenhos):
            x, y = i * col, fundo_i * lin
            p.drawImage(x + 11, y + 10, imagem(d, 128))
            ox = x + 11
            for s in (48, 32, 16):
                p.drawImage(ox, y + 160 + (48 - s), imagem(d, s))
                ox += s + 10
    p.end()
    img.save(str(PASTA / "previa.png"))


def main():
    app = QGuiApplication.instance() or QGuiApplication([])
    app_mod = carregar_app()
    PASTA.mkdir(exist_ok=True)
    salvar_ico(PASTA / "rabisco.ico", app_mod.draw_app_icon)
    for t in TIPOS:
        salvar_ico(PASTA / f"{t}.ico", lambda p, s, tt=t: desenhar_arquivo(p, tt, s))
    salvar_previa(app_mod)
    print("ícones em", PASTA)
    del app


if __name__ == "__main__":
    main()
