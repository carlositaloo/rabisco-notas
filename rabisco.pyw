"""Rabisco - bloco de notas leve com Markdown (visualizar), imagens e tabela CSV.

Uso: pythonw rabisco.pyw [arquivo ...]
"""
import csv
import difflib
import io
import json
import re
import shutil
import subprocess
import sys
import os
import threading
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote

from markdown_it import MarkdownIt
from PySide6.QtCore import QEvent, QObject, QRect, QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import (QAction, QColor, QFont, QIcon, QImage, QKeySequence,
                           QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QTextCursor, QTextDocument, QTextFormat, QTextListFormat, QShortcut, QTextTableFormat,
                           QTextImageFormat, QSyntaxHighlighter, QTextCharFormat)
from PySide6.QtWidgets import (QApplication, QFileDialog, QHeaderView,
                               QHBoxLayout, QInputDialog, QLabel, QMainWindow,
                               QMenuBar, QMenu, QMessageBox, QPlainTextEdit, QSplitter,
                               QStackedWidget, QTabWidget, QTableWidget,
                               QTableWidgetItem, QTabBar, QTextBrowser, QTextEdit,
                               QToolButton, QVBoxLayout, QWidget, QWidgetAction,
                               QSizeGrip, QSystemTrayIcon, QScrollArea, QGridLayout,
                               QCheckBox, QLineEdit)
from PySide6.QtCore import QRectF
from PySide6.QtGui import QTextOption
from PySide6.QtGui import QActionGroup, QBrush, QPalette, QTextBlockFormat
from PySide6.QtWidgets import QAbstractItemView, QFileSystemModel, QStyleFactory, QTreeView

from pygments import highlight as pyg_highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.styles import get_style_by_name
from pygments.util import ClassNotFound

GH_STYLE = get_style_by_name("github-dark")


def lexer_for(lang):
    lang = (lang or "").strip().split(" ")[0].lower()
    if not lang:
        return TextLexer()
    try:
        return get_lexer_by_name(lang)
    except ClassNotFound:
        return TextLexer()


def md_highlight(code, lang, attrs):
    """Bloco de código do Markdown com as cores do GitHub (usado na visualização)."""
    body = pyg_highlight(code, lexer_for(lang), HtmlFormatter(style=GH_STYLE, noclasses=True, nowrap=True))
    return f'<pre style="background-color:#161b22"><code>{body}</code></pre>\n'


MD = MarkdownIt("commonmark", {"html": True, "highlight": md_highlight}).enable(["table", "strikethrough"])
PREVIEW_CSS = """
body { color:#e6edf3; }
a { color:#58a6ff; }
h1 { font-size:26pt; } h2 { font-size:20pt; } h3 { font-size:16pt; }
code { background-color:#2d333b; font-family:Consolas; color:#e6edf3; }
pre { background-color:#161b22; color:#e6edf3; font-family:Consolas; }
blockquote { color:#9aa0b5; }
th { background-color:#161b22; }
"""


DRAFTS = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Rabisco" / "rascunhos"
REMOTE = {}          # url -> QImage | None (falhou) | "..." (baixando)
ALLOW_REMOTE = True  # menu Exibir > Imagens da internet


class Fetcher(QObject):
    done = Signal()


FETCH = Fetcher()


def fetch_remote(url):
    REMOTE[url] = "..."

    def work():
        img = None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Rabisco"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = r.read(10_000_001)
            img = QImage.fromData(data)
            if img.isNull():
                img = None
        except Exception:
            img = None
        REMOTE[url] = img
        FETCH.done.emit()

    threading.Thread(target=work, daemon=True).start()



def _esc(s):
    for ch in "\\*`~[]<>":
        s = s.replace(ch, "\\" + ch)
    return s


def _inline(block, nobold=False):
    """Texto de um bloco como Markdown (negrito, itálico, tachado, código, link, imagem)."""
    out = []
    it = block.begin()
    while not it.atEnd():
        fr = it.fragment()
        it += 1
        if not fr.isValid():
            continue
        f = fr.charFormat()
        txt = fr.text().replace("\u2028", "  \n")
        if f.isImageFormat():
            nm = f.toImageFormat().name()
            out.append(f"![{Path(unquote(nm)).stem}]({nm})")
            continue
        txt = txt.replace("\ufffc", "")
        if not txt:
            continue
        code = f.fontFixedPitch() or any(
            "mono" in x.lower() or "consol" in x.lower() or "courier" in x.lower()
            for x in (f.fontFamilies() or []))
        core = txt.strip(" ")
        if not core:
            out.append(txt)
            continue
        lead = txt[:len(txt) - len(txt.lstrip(" "))]
        trail = txt[len(txt.rstrip(" ")):]
        body = f"`{core}`" if code else _esc(core)
        if not code:
            if f.fontStrikeOut():
                body = f"~~{body}~~"
            if f.fontItalic():
                body = f"*{body}*"
            if f.fontWeight() > QFont.Weight.Normal.value and not nobold:
                body = f"**{body}**"
        if f.isAnchor() and f.anchorHref():
            body = f"[{body}]({f.anchorHref()})"
        out.append(lead + body + trail)
    return "".join(out)


def _block_has(bf, name):
    prop = getattr(QTextFormat.Property, name, None)
    return prop is not None and bf.hasProperty(prop)


def doc_to_md(doc):
    """Converte o documento visual em Markdown (o toMarkdown do Qt perde negrito e itálico)."""
    parts = []
    seen_tables = set()
    block = doc.begin()
    while block.isValid():
        tbl = QTextCursor(block).currentTable()
        if tbl is not None:
            key = tbl.firstPosition()
            if key not in seen_tables:
                seen_tables.add(key)
                rows = []
                for r in range(tbl.rows()):
                    cells = []
                    for c in range(tbl.columns()):
                        cell = tbl.cellAt(r, c)
                        b = doc.findBlock(cell.firstPosition())
                        txt = []
                        while b.isValid() and b.position() <= cell.lastPosition():
                            txt.append(_inline(b, nobold=(r == 0)))
                            b = b.next()
                        cells.append(" ".join(x for x in txt if x).replace("|", "\\|"))
                    rows.append("| " + " | ".join(cells) + " |")
                rows.insert(1, "|" + "|".join([" --- "] * tbl.columns()) + "|")
                parts.append(["table", "\n".join(rows), ""])
            block = block.next()
            continue
        bf = block.blockFormat()
        text = _inline(block, nobold=bf.headingLevel() > 0)
        if _block_has(bf, "BlockCodeFence") or _block_has(bf, "BlockCodeLanguage"):
            lang = ""
            if _block_has(bf, "BlockCodeLanguage"):
                lang = bf.stringProperty(QTextFormat.Property.BlockCodeLanguage)
            raw = block.text().replace("\u2028", "\n")
            if parts and parts[-1][0] == "code":
                parts[-1][1] += "\n" + raw
            else:
                parts.append(["code", raw, lang])
            block = block.next()
            continue
        if _block_has(bf, "BlockTrailingHorizontalRulerWidth") and not text:
            parts.append(["hr", "---", ""])
        elif text.strip():
            lst = block.textList()
            if lst is not None:
                depth = max(0, lst.format().indent() - 1)
                dec = lst.format().style() == QTextListFormat.ListDecimal
                mark = f"{lst.itemNumber(block) + 1}. " if dec else "- "
                parts.append(["ol" if dec else "ul", "    " * depth + mark + text, ""])
            elif bf.headingLevel():
                parts.append(["p", "#" * min(6, bf.headingLevel()) + " " + text, ""])
            else:
                q = 0
                if _block_has(bf, "BlockQuoteLevel"):
                    q = bf.intProperty(QTextFormat.Property.BlockQuoteLevel)
                parts.append(["p", ("> " * q) + text, ""])
        block = block.next()
    out = []
    for i, (kind, txt, lang) in enumerate(parts):
        if kind == "code":
            txt = f"```{lang}\n{txt}\n```"
        if i:
            out.append("\n" if kind in ("ul", "ol") and parts[i - 1][0] == kind else "\n\n")
        out.append(txt)
    return "".join(out) + "\n"


def wants_image(s):
    """A área de transferência tem uma imagem para colar (print, "copiar imagem" do navegador)?
    Texto/tabelas do Excel ou Word continuam colando como texto."""
    if not s.hasImage():
        return False
    if not s.hasText():
        return True
    html = s.html().lower() if s.hasHtml() else ""
    return "<img" in html and "<table" not in html


def save_image(src, folder):
    """Guarda a imagem (QImage colada ou caminho de arquivo) na pasta e devolve o caminho."""
    folder.mkdir(parents=True, exist_ok=True)
    if isinstance(src, QImage):
        dest = folder / f"imagem-{datetime.now():%Y%m%d-%H%M%S-%f}.png"
        src.save(str(dest), "PNG")
        return dest
    sp = Path(src)
    dest = folder / sp.name
    n = 1
    while dest.exists() and dest.resolve() != sp.resolve():
        dest = folder / f"{sp.stem}-{n}{sp.suffix}"
        n += 1
    if not dest.exists():
        shutil.copy2(sp, dest)
    return dest


def load_image(view, rtype, url):
    """Carrega imagem (local, relativa ao arquivo, ou da internet) reduzida à largura da tela."""
    if rtype != QTextDocument.ResourceType.ImageResource.value:
        return None
    if url.scheme() in ("http", "https"):
        if not ALLOW_REMOTE:
            return None
        key = url.toString()
        img = REMOTE.get(key, "novo")
        if img == "novo":
            fetch_remote(key)
            return None
        if not isinstance(img, QImage):
            return None
    else:
        raw = url.toLocalFile() or url.path()
        if not raw or url.scheme() not in ("", "file"):
            return None
        p = Path(unquote(raw))
        if not p.is_absolute():
            p = view.base / p
        img = QImage(str(p))
        if img.isNull():
            return None
    w = max(200, view.viewport().width() - 60)
    if img.width() > w:
        img = img.scaledToWidth(w, Qt.SmoothTransformation)
    return img

APP = "Rabisco Notas"
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"}
MD_EXT = {".md", ".markdown", ".mdown"}
CSV_EXT = {".csv", ".tsv"}
BASE_PT = 12
ACCENT = "#f78166"   # laranja do GitHub (aba ativa)

QSS = f"""
* {{ font-family: "Segoe UI"; font-size: 10pt; }}
QMainWindow, QWidget {{ background: #0d1117; color: #e6edf3; }}
QMainWindow {{ background: #010409; }}
#titlebar {{ background: #010409; }}
#titlebar QToolButton {{ border-radius: 0; padding: 0; }}
#wb_min, #wb_max, #wb_close {{ font-family: "Segoe MDL2 Assets", "Segoe Fluent Icons"; font-size: 9pt; }}
#wb_close:hover {{ background: #c42b1c; color: white; }}
QTabBar {{ background: transparent; }}
QTabBar::close-button {{ subcontrol-position: right; margin-right: 4px; }}
QMenuBar {{ background: #010409; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: #1f3a5f; }}
QMenu {{ background: #161b22; border: 1px solid #30363d; }}
QMenu::item {{ padding: 6px 28px 6px 34px; }}
QMenu::icon {{ padding-left: 10px; }}
QTabWidget::pane {{ border: 0; }}
QTabBar::tab {{ background: transparent; padding: 7px 12px; margin-right: 2px; min-width: 90px;
  max-width: 200px; height: 20px; border-top-left-radius: 8px; border-top-right-radius: 8px;
  color: #8b949e; }}
QTabBar::tab:hover {{ background: #161b22; }}
QTabBar::tab:selected {{ background: #0d1117; color: #fff; border-top: 2px solid {ACCENT}; }}
QPlainTextEdit, QTextEdit {{ background: #0d1117; border: 0; padding: 8px;
  selection-background-color: #1b4b91; selection-color: #e6edf3; }}
QTextBrowser {{ background: #0d1117; border: 0; border-left: 1px solid #30363d;
  padding: 8px; }}
QTableWidget {{ background: #0d1117; gridline-color: #30363d; border: 0;
  selection-background-color: #1b4b91; alternate-background-color: #161b22; }}
QHeaderView::section {{ background: #161b22; color: #c9d1d9; border: 0;
  border-right: 1px solid #30363d; border-bottom: 1px solid #30363d; padding: 5px; }}
QToolButton {{ background: transparent; border: 1px solid transparent;
  border-radius: 5px; padding: 4px 9px; }}
QToolButton:hover {{ background: #21262d; }}
QToolButton:checked {{ background: #1f6feb; color: #fff; }}
QStatusBar {{ background: #010409; color: #8b949e; }}
QStatusBar QLabel {{ padding: 0 10px; }}
QSplitter::handle {{ background: #30363d; width: 1px; }}
#diffhead {{ background: #161b22; color: #8b949e; padding: 6px 10px; border-bottom: 1px solid #30363d; }}
#folder {{ background: #0d1117; }}
#fhead {{ background: #161b22; border-bottom: 1px solid #30363d; }}
#ftitle {{ background: transparent; font-weight: 600; }}
QTreeView {{ background: #0d1117; border: 0; outline: 0; }}
QTreeView::item {{ padding: 3px 0; }}
QTreeView::item:hover {{ background: #161b22; }}
QTreeView::item:selected {{ background: #1f3a5f; color: #ffffff; }}
QScrollBar:vertical {{ background: #0d1117; width: 12px; }}
QScrollBar::handle:vertical {{ background: #484f58; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: #0d1117; height: 12px; }}
QScrollBar::handle:horizontal {{ background: #484f58; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
"""


SINGLE = "RabiscoSingleInstance"


def draw_app_icon(p, s):
    """Ícone do Rabisco Notas: quadrado azul do GitHub com um rabisco branco."""
    p.setRenderHint(QPainter.Antialiasing)
    m = s * 0.06
    g = QLinearGradient(0, m, 0, s - m)
    g.setColorAt(0, QColor("#388bfd"))
    g.setColorAt(1, QColor("#1f6feb"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(m, m, s - 2 * m, s - 2 * m), s * 0.22, s * 0.22)
    path = QPainterPath(QPointF(s * 0.25, s * 0.60))
    path.cubicTo(s * 0.36, s * 0.24, s * 0.45, s * 0.24, s * 0.50, s * 0.50)
    path.cubicTo(s * 0.55, s * 0.76, s * 0.64, s * 0.76, s * 0.75, s * 0.40)
    p.setPen(QPen(QColor("white"), max(1.6, s * 0.095), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


def make_icon():
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        draw_app_icon(p, s)
        p.end()
        icon.addPixmap(pm)
    return icon


def col_letters(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


class GridPicker(QWidget):
    """Grade para escolher o tamanho da tabela (passa o mouse e clica)."""
    picked = Signal(int, int)
    N, S = 8, 26

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.hr = self.hc = 0
        self.setFixedSize(self.N * self.S + 16, self.N * self.S + 40)

    def _cell(self, pos):
        c = int((pos.x() - 8) // self.S) + 1
        r = int((pos.y() - 30) // self.S) + 1
        ok = 1 <= r <= self.N and 1 <= c <= self.N
        return (r, c) if ok else (0, 0)

    def mouseMoveEvent(self, e):
        self.hr, self.hc = self._cell(e.position())
        self.update()

    def leaveEvent(self, e):
        self.hr = self.hc = 0
        self.update()

    def mouseReleaseEvent(self, e):
        r, c = self._cell(e.position())
        if r and c:
            self.picked.emit(r, c)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor("#e6edf3"))
        p.drawText(8, 8, self.width() - 16, 20, Qt.AlignVCenter,
                   f"{self.hr} x {self.hc}" if self.hr else "Inserir tabela")
        for i in range(self.N):
            for j in range(self.N):
                on = i < self.hr and j < self.hc
                p.setPen(QPen(QColor("#58a6ff" if on else "#484f58"), 1))
                p.setBrush(QColor("#1f6feb") if on else QColor("#161b22"))
                p.drawRoundedRect(8 + j * self.S + 2, 30 + i * self.S + 2, self.S - 4, self.S - 4, 4, 4)


CODE_LEX = {
    ".cfg": "ini", ".ini": "ini", ".conf": "ini", ".json": "json", ".xml": "xml", ".yaml": "yaml",
    ".yml": "yaml", ".toml": "toml", ".py": "python", ".js": "javascript", ".css": "css",
    ".html": "html", ".htm": "html", ".sql": "sql", ".ps1": "powershell", ".bat": "batch",
    ".cmd": "batch", ".sh": "bash",
}
COMMENTS = {
    ".cfg": ("# ", ""), ".conf": ("# ", ""), ".ini": ("; ", ""), ".json": (None, ""),
    ".xml": ("<!-- ", " -->"), ".html": ("<!-- ", " -->"), ".htm": ("<!-- ", " -->"),
    ".css": ("/* ", " */"), ".js": ("// ", ""), ".sql": ("-- ", ""), ".bat": ("REM ", ""),
    ".cmd": ("REM ", ""),
}


def char_spans(o, n):
    """Trechos que mudaram dentro de uma linha: (no texto antigo, no texto novo)."""
    if len(o) + len(n) > 2000:
        return [], []
    sm = difflib.SequenceMatcher(None, o, n, autojunk=False)
    ro, rn = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("replace", "delete"):
            ro.append((i1, i2))
        if tag in ("replace", "insert"):
            rn.append((j1, j2))
    return ro, rn


class MdHighlighter(QSyntaxHighlighter):
    """Cores do GitHub para o Markdown em modo código."""

    def __init__(self, doc):
        super().__init__(doc)
        self.enabled = False
        self.lexer = None
        self.lexer_name = None

        def fmt(color, bold=False, italic=False, under=False, strike=False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Weight.Bold.value)
            f.setFontItalic(italic)
            f.setFontUnderline(under)
            f.setFontStrikeOut(strike)
            return f
        self.f_head = fmt("#79c0ff", bold=True)
        self.f_code = fmt("#a5d6ff")
        self.f_fence = fmt("#8b949e")
        self.f_bold = fmt("#e6edf3", bold=True)
        self.f_it = fmt("#e6edf3", italic=True)
        self.f_strike = fmt("#8b949e", strike=True)
        self.f_link = fmt("#58a6ff", under=True)
        self.f_tag = fmt("#7ee787")
        self.f_list = fmt("#f78166", bold=True)
        self.f_quote = fmt("#8b949e", italic=True)
        self.f_img = fmt("#d2a8ff")
        self.f_attr = fmt("#79c0ff")
        self.f_str = fmt("#a5d6ff")
        self.langs = [""]
        self.tok_cache = {}
        self.attr_rx = re.compile(r"([\w:-]+)=(\"[^\"]*\"|'[^']*')")
        self.rules = [
            (re.compile(r"^\s*(?:[-*+]|\d+\.)\s"), self.f_list),
            (re.compile(r"</?[A-Za-z][^>]*>"), self.f_tag),
            (re.compile(r"\*\*[^*\n]+\*\*"), self.f_bold),
            (re.compile(r"(?<!\*)\*[^*\n]+\*(?!\*)"), self.f_it),
            (re.compile(r"~~[^~\n]+~~"), self.f_strike),
            (re.compile(r"!\[[^\]]*\]\([^)]*\)"), self.f_img),
            (re.compile(r"\[[^\]]*\]\([^)]*\)"), self.f_link),
            (re.compile(r"`[^`\n]+`"), self.f_code),
        ]

    def token_format(self, tt):
        f = self.tok_cache.get(tt)
        if f is None:
            st = GH_STYLE.style_for_token(tt)
            f = QTextCharFormat()
            f.setForeground(QColor("#" + st["color"]) if st["color"] else QColor("#e6edf3"))
            if st["bold"]:
                f.setFontWeight(QFont.Weight.Bold.value)
            f.setFontItalic(bool(st["italic"]))
            self.tok_cache[tt] = f
        return f

    def set_mode(self, md, name):
        """md: cores de Markdown. name: linguagem de código (cfg, json, ...) ou None."""
        if self.enabled == md and self.lexer_name == name:
            return
        self.enabled = md
        self.lexer_name = name
        self.lexer = lexer_for(name) if name else None
        self.rehighlight()

    def highlightBlock(self, text):
        if self.lexer is not None:
            for idx, tt, val in self.lexer.get_tokens_unprocessed(text):
                self.setFormat(idx, len(val), self.token_format(tt))
            return
        if not self.enabled:
            return
        prev = self.previousBlockState()
        inside = prev > 0
        if text.lstrip().startswith("```"):
            self.setFormat(0, len(text), self.f_fence)
            if inside:
                self.setCurrentBlockState(0)
            else:
                lang = text.lstrip()[3:].strip()
                if lang not in self.langs:
                    self.langs.append(lang)
                self.setCurrentBlockState(self.langs.index(lang) + 1)
            return
        if inside:
            self.setCurrentBlockState(prev)
            lx = lexer_for(self.langs[prev - 1])
            for idx, tt, val in lx.get_tokens_unprocessed(text):
                self.setFormat(idx, len(val), self.token_format(tt))
            return
        self.setCurrentBlockState(0)
        if re.match(r"#{1,6}\s", text):
            self.setFormat(0, len(text), self.f_head)
            return
        if text.startswith(">"):
            self.setFormat(0, len(text), self.f_quote)
            return
        for rx, f in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), f)
                if f is self.f_tag:
                    for a in self.attr_rx.finditer(m.group(0)):
                        self.setFormat(m.start() + a.start(1), a.end(1) - a.start(1), self.f_attr)
                        self.setFormat(m.start() + a.start(2), a.end(2) - a.start(2), self.f_str)


class LineNumbers(QWidget):
    def __init__(self, ed):
        super().__init__(ed)
        self.ed = ed

    def paintEvent(self, e):
        self.ed.paint_gutter(e)


class ImageEdit(QPlainTextEdit):
    imageInserted = Signal(object)  # QImage ou caminho (str)
    filesDropped = Signal(list)
    zoomed = Signal(int)

    PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}

    def __init__(self):
        super().__init__()
        self.md = False
        self.comment = ("# ", "")
        self.autoclose = False
        self.show_lines = False
        self.gutter = LineNumbers(self)
        self.gutter.hide()
        self.blockCountChanged.connect(lambda *_: self._gutter_width_changed())
        self.updateRequest.connect(self._gutter_scroll)
        self.cursorPositionChanged.connect(lambda: self.gutter.update())

    # ---- números de linha
    def gutter_width(self):
        if not self.show_lines:
            return 0
        digits = max(3, len(str(self.blockCount())))
        return 16 + self.fontMetrics().horizontalAdvance("9") * digits

    def set_show_lines(self, on):
        self.show_lines = bool(on)
        self._gutter_width_changed()

    def _gutter_width_changed(self):
        w = self.gutter_width()
        self.setViewportMargins(w, 0, 0, 0)
        self.gutter.setVisible(w > 0)
        self._place_gutter()

    def _place_gutter(self):
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def _gutter_scroll(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._gutter_width_changed()

    def setFont(self, f):
        super().setFont(f)
        self._gutter_width_changed()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_gutter()

    def paint_gutter(self, ev):
        p = QPainter(self.gutter)
        p.fillRect(ev.rect(), QColor("#0d1117"))
        p.setPen(QColor("#30363d"))
        w = self.gutter.width()
        p.drawLine(w - 1, ev.rect().top(), w - 1, ev.rect().bottom())
        block = self.firstVisibleBlock()
        n = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        cur = self.textCursor().blockNumber()
        p.setFont(self.font())
        h = self.fontMetrics().height()
        while block.isValid() and top <= ev.rect().bottom():
            if block.isVisible() and bottom >= ev.rect().top():
                p.setPen(QColor("#e6edf3" if n == cur else "#6e7681"))
                p.drawText(0, top, w - 8, h, Qt.AlignRight | Qt.AlignVCenter, str(n + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            n += 1
        p.end()

    # ---- operações de linha (menu Editar > Linha)
    def _block(self, n):
        return self.document().findBlockByNumber(n)

    def _range(self):
        """Primeira e última linha da seleção (ou só a linha do cursor)."""
        c = self.textCursor()
        doc = self.document()
        a, b = c.selectionStart(), c.selectionEnd()
        fb, lb = doc.findBlock(a), doc.findBlock(b)
        if b > a and lb.position() == b and lb.blockNumber() > fb.blockNumber():
            lb = lb.previous()
        return fb.blockNumber(), lb.blockNumber()

    def _texts(self, a, b):
        return [self._block(n).text() for n in range(a, b + 1)]

    def _select(self, p1, p2):
        c = self.textCursor()
        c.setPosition(p1)
        c.setPosition(p2, QTextCursor.KeepAnchor)
        self.setTextCursor(c)

    def _select_lines(self, a, b):
        lb = self._block(b)
        self._select(self._block(a).position(), lb.position() + lb.length() - 1)

    def _replace(self, a, b, lines):
        """Troca as linhas a..b por 'lines' (um passo só no desfazer)."""
        lb = self._block(b)
        c = QTextCursor(self.document())
        c.setPosition(self._block(a).position())
        c.setPosition(lb.position() + lb.length() - 1, QTextCursor.KeepAnchor)
        c.insertText("\n".join(lines))

    def delete_line(self):
        a, b = self._range()
        s = self._block(a).position()
        lb = self._block(b)
        e = lb.position() + lb.length()                  # inclui a quebra de linha
        last = self.document().characterCount() - 1
        if e > last:
            e = last
            if a > 0:
                s -= 1                                   # última linha: leva a quebra anterior
        c = self.textCursor()
        c.setPosition(s)
        c.setPosition(e, QTextCursor.KeepAnchor)
        c.removeSelectedText()
        self.setTextCursor(c)

    def move_lines(self, d):
        a, b = self._range()
        if (d < 0 and a == 0) or (d > 0 and b >= self.blockCount() - 1):
            return
        c0 = self.textCursor()
        had, col = c0.hasSelection(), c0.positionInBlock()
        mine = self._texts(a, b)
        if d < 0:
            other = self._block(a - 1).text()
            self._replace(a - 1, b, mine + [other])
            na, nb = a - 1, b - 1
        else:
            other = self._block(b + 1).text()
            self._replace(a, b + 1, [other] + mine)
            na, nb = a + 1, b + 1
        if had:
            self._select_lines(na, nb)
        else:
            blk = self._block(na)
            c = self.textCursor()
            c.setPosition(blk.position() + min(col, len(blk.text())))
            self.setTextCursor(c)

    def copy_lines(self, d):
        a, b = self._range()
        lines = self._texts(a, b)
        col = self.textCursor().positionInBlock()
        c = QTextCursor(self.document())
        if d > 0:
            lb = self._block(b)
            c.setPosition(lb.position() + lb.length() - 1)
            c.insertText("\n" + "\n".join(lines))
            na = b + 1
        else:
            c.setPosition(self._block(a).position())
            c.insertText("\n".join(lines) + "\n")
            na = a
        blk = self._block(na)
        c = self.textCursor()
        c.setPosition(blk.position() + min(col, len(blk.text())))
        self.setTextCursor(c)

    def insert_line(self, below=True):
        a, b = self._range()
        blk = self._block(b if below else a)
        indent = re.match(r"\s*", blk.text()).group(0)
        c = self.textCursor()
        if below:
            c.setPosition(blk.position() + blk.length() - 1)
            c.insertText("\n" + indent)
        else:
            pos0 = blk.position()
            c.setPosition(pos0)
            c.insertText(indent + "\n")
            c.setPosition(pos0 + len(indent))
        self.setTextCursor(c)

    def select_line(self):
        a, b = self._range()
        lb = self._block(b)
        self._select(self._block(a).position(),
                     min(lb.position() + lb.length(), self.document().characterCount() - 1))

    def toggle_comment(self):
        """Devolve False se este tipo de arquivo não tem comentário (ex.: JSON)."""
        pre, suf = self.comment or (None, "")
        if pre is None:
            return False
        a, b = self._range()
        lines = self._texts(a, b)
        body = [l for l in lines if l.strip()]
        if not body:
            return True
        p, s = pre.rstrip(), suf.strip()

        def is_comment(l):
            x = l.strip()
            return x.startswith(p) and (not s or x.endswith(s))
        if all(is_comment(l) for l in body):
            out = []
            for l in lines:
                if not l.strip():
                    out.append(l)
                    continue
                i = l.index(p)
                rest = l[i + len(p):]
                if rest.startswith(" "):
                    rest = rest[1:]
                if s and rest.rstrip().endswith(s):
                    rest = rest.rstrip()[:-len(s)].rstrip()
                out.append(l[:i] + rest)
        else:
            ind = min(len(l) - len(l.lstrip()) for l in body)
            out = [l if not l.strip() else l[:ind] + pre + l[ind:] + suf for l in lines]
        self._replace(a, b, out)
        self._select_lines(a, b)
        return True

    def indent_lines(self, outdent=False):
        a, b = self._range()
        lines = self._texts(a, b)
        out = []
        for l in lines:
            if outdent:
                m = re.match(r"( {1,4}|\t)", l)
                out.append(l[m.end():] if m else l)
            else:
                out.append("    " + l if (l.strip() or len(lines) == 1) else l)
        self._replace(a, b, out)
        self._select_lines(a, b)

    def trim_trailing(self):
        """Tira espaços e tabs do fim das linhas (da seleção, ou do texto todo). Devolve quantas mudaram."""
        if self.textCursor().hasSelection():
            a, b = self._range()
        else:
            a, b = 0, self.blockCount() - 1
        lines = self._texts(a, b)
        out = [l.rstrip(" \t") for l in lines]
        n = sum(1 for x, y in zip(lines, out) if x != y)
        if n:
            pos = self.textCursor().position()
            self._replace(a, b, out)
            c = self.textCursor()
            c.setPosition(min(pos, self.document().characterCount() - 1))
            self.setTextCursor(c)
        return n

    def jump_bracket(self):
        text = self.toPlainText()
        pos = self.textCursor().position()
        pairs = {"(": ")", "[": "]", "{": "}"}
        rev = {v: k for k, v in pairs.items()}
        i = pos if (pos < len(text) and (text[pos] in pairs or text[pos] in rev)) else pos - 1
        if i < 0 or i >= len(text):
            return
        ch = text[i]
        if ch in pairs:
            step, target = 1, pairs[ch]
        elif ch in rev:
            step, target = -1, rev[ch]
        else:
            return
        depth, j = 0, i
        while 0 <= j < len(text):
            if text[j] == ch:
                depth += 1
            elif text[j] == target:
                depth -= 1
                if depth == 0:
                    c = self.textCursor()
                    c.setPosition(j)
                    self.setTextCursor(c)
                    return
            j += step

    # ---- copiar / recortar a linha inteira quando nada está selecionado
    def _line_to_clipboard(self):
        a, b = self._range()
        QApplication.clipboard().setText("\n".join(self._texts(a, b)) + "\n")

    def copy(self):
        if self.textCursor().hasSelection():
            super().copy()
        else:
            self._line_to_clipboard()

    def cut(self):
        if self.textCursor().hasSelection():
            super().cut()
        else:
            self._line_to_clipboard()
            self.delete_line()

    # ---- teclado: recuar com Tab, fechar pares
    def keyPressEvent(self, e):
        key, mods = e.key(), e.modifiers()
        c = self.textCursor()
        if (mods & Qt.ControlModifier) and not (mods & (Qt.ShiftModifier | Qt.AltModifier)) \
                and key in (Qt.Key_C, Qt.Key_X) and not c.hasSelection() and not self.isReadOnly():
            self.copy() if key == Qt.Key_C else self.cut()
            e.accept()
            return
        if key == Qt.Key_Tab and mods == Qt.NoModifier and c.hasSelection():
            a, b = self._range()
            if a != b:
                self.indent_lines()
                e.accept()
                return
        if key == Qt.Key_Backtab and not self.isReadOnly():
            self.indent_lines(outdent=True)
            e.accept()
            return
        if self.autoclose and not (mods & ~(Qt.ShiftModifier | Qt.KeypadModifier)) \
                and not self.isReadOnly() and self._auto(e, c):
            e.accept()
            return
        super().keyPressEvent(e)

    def _auto(self, e, c):
        doc = self.document()
        pos = c.position()
        nxt = doc.characterAt(pos) if pos < doc.characterCount() else ""
        prv = doc.characterAt(pos - 1) if pos > 0 else ""
        if e.key() == Qt.Key_Backspace:
            if not c.hasSelection() and prv in self.PAIRS and self.PAIRS[prv] == nxt:
                c.setPosition(pos - 1)
                c.setPosition(pos + 1, QTextCursor.KeepAnchor)
                c.removeSelectedText()
                self.setTextCursor(c)
                return True
            return False
        t = e.text()
        if len(t) != 1:
            return False
        closers = set(self.PAIRS.values())
        if c.hasSelection() and t in self.PAIRS:
            sel = c.selectedText().replace("\u2029", "\n")
            s = c.selectionStart()
            c.insertText(t + sel + self.PAIRS[t])
            c.setPosition(s + 1)
            c.setPosition(s + 1 + len(sel), QTextCursor.KeepAnchor)
            self.setTextCursor(c)
            return True
        if t in closers and nxt == t:
            c.setPosition(pos + 1)                      # passa por cima do fecho que já existe
            self.setTextCursor(c)
            return True
        if t in self.PAIRS:
            if t in "\"'" and (prv.isalnum() or prv == "\\"):
                return False                            # apóstrofo em "don't"
            if not (nxt in ("", "\x00", "\u2029", " ", "\t") or nxt in closers):
                return False                            # não fecha antes de uma palavra
            c.insertText(t + self.PAIRS[t])
            c.setPosition(pos + 1)
            self.setTextCursor(c)
            return True
        return False

    def insertFromMimeData(self, s):
        if s.hasUrls():
            files = [u.toLocalFile() for u in s.urls() if u.isLocalFile()]
            if files:
                imgs = [f for f in files if Path(f).suffix.lower() in IMG_EXT]
                if imgs:
                    for f in imgs:
                        self.imageInserted.emit(f)
                    return
                self.filesDropped.emit(files)
                return
        if wants_image(s):
            img = s.imageData()
            if isinstance(img, QImage) and not img.isNull():
                self.imageInserted.emit(img)
                return
        super().insertFromMimeData(s)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoomed.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
        else:
            super().wheelEvent(e)


class Preview(QTextBrowser):
    """Visualizador de Markdown; imagens relativas ao arquivo e reduzidas."""

    def __init__(self):
        super().__init__()
        self.base = Path.cwd()
        self.setOpenExternalLinks(True)
        self.setAcceptDrops(False)
        self.document().setDefaultStyleSheet(PREVIEW_CSS)

    def show_markdown(self, text):
        html = MD.render(text)
        html = html.replace("<table>", '<table border="1" cellspacing="0" cellpadding="6">')
        self.setHtml(html)

    def loadResource(self, rtype, url):
        img = load_image(self, rtype, url)
        return img if img is not None else super().loadResource(rtype, url)


class VisualEdit(QTextEdit):
    """Editor visual: imagens ficam no meio do texto e dá para digitar antes e depois."""
    imageInserted = Signal(object)
    filesDropped = Signal(list)
    zoomed = Signal(int)

    def __init__(self):
        super().__init__()
        self.base = Path.cwd()
        self.setAcceptRichText(False)

    def loadResource(self, rtype, url):
        img = load_image(self, rtype, url)
        return img if img is not None else super().loadResource(rtype, url)

    def canInsertFromMimeData(self, s):
        return True

    def insertFromMimeData(self, s):
        if s.hasUrls():
            files = [u.toLocalFile() for u in s.urls() if u.isLocalFile()]
            if files:
                imgs = [f for f in files if Path(f).suffix.lower() in IMG_EXT]
                if imgs:
                    for f in imgs:
                        self.imageInserted.emit(f)
                else:
                    self.filesDropped.emit(files)
                return
        if wants_image(s):
            img = s.imageData()
            if isinstance(img, QImage) and not img.isNull():
                self.imageInserted.emit(img)
                return
        if s.hasText():
            self.insertPlainText(s.text())

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoomed.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
        else:
            super().wheelEvent(e)


class Doc(QWidget):
    changed = Signal()
    filesDropped = Signal(list)
    zoomed = Signal(int)

    def __init__(self, kind="text"):
        super().__init__()
        self.path = None
        self.kind = kind
        self.enc = "utf-8"
        self.eol = "\r\n"
        self.delim = ","
        self.header = True
        self.dirty = False
        self.preview_on = False
        self.table_mode = False
        self._loading = False
        self.request_save = lambda d: False
        self.note = None          # nota adesiva ligada a esta aba
        self.tmp_dir = None
        self.code = False         # arquivo de código/config (.cfg, .json ...): sem barra de formatação
        self.base_text = ""       # texto do último salvar (para mostrar as mudanças)
        self.diff_on = False
        FETCH.done.connect(self._remote_done)

        self.editor = ImageEdit()
        self.editor.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.editor.setTabStopDistance(32)
        self.editor.imageInserted.connect(self.add_image)
        self.editor.filesDropped.connect(self.filesDropped)
        self.editor.zoomed.connect(self.zoomed)
        self.editor.document().contentsChanged.connect(self._text_changed)
        self.editor.cursorPositionChanged.connect(self.changed)
        self.editor.selectionChanged.connect(self.changed)
        self.hl = MdHighlighter(self.editor.document())

        self.visual = VisualEdit()
        self.visual.imageInserted.connect(self.add_image)
        self.visual.filesDropped.connect(self.filesDropped)
        self.visual.zoomed.connect(self.zoomed)
        self.visual.document().contentsChanged.connect(self._visual_changed)
        self.visual.cursorPositionChanged.connect(self.changed)
        self.visual.selectionChanged.connect(self.changed)
        self.visual_on = False
        self.visual_edited = False
        for key, fn in (("Ctrl+B", lambda: self.wrap("**", "**")), ("Ctrl+I", lambda: self.wrap("*", "*"))):
            for target in (self.visual, self.editor):
                sc = QShortcut(QKeySequence(key), target)
                sc.setContext(Qt.WidgetShortcut)
                sc.activated.connect(fn)

        self.preview = Preview()
        self.preview.hide()
        self.diffbox = QWidget()
        dl = QVBoxLayout(self.diffbox)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(0)
        self.diff_head = QLabel()
        self.diff_head.setObjectName("diffhead")
        self.diff = QTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setLineWrapMode(QTextEdit.NoWrap)
        dl.addWidget(self.diff_head)
        dl.addWidget(self.diff)
        self.diffbox.hide()
        self.split = QSplitter()
        self.split.addWidget(self.editor)
        self.split.addWidget(self.preview)
        self.split.addWidget(self.diffbox)

        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.setAcceptDrops(False)
        self.table.itemChanged.connect(self._cell_changed)
        self.table.currentCellChanged.connect(lambda *a: self.changed.emit())
        self.table.itemSelectionChanged.connect(self.changed)
        self.table.horizontalHeader().sectionDoubleClicked.connect(self._rename_col)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.split)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.visual)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._refresh_side)

        self._build_bar()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.bar)
        lay.addWidget(self.stack)
        self.apply_kind(kind)

    # ---------- barra de ferramentas do documento
    def _btn(self, text, tip, fn, checkable=False):
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setCheckable(checkable)
        b.clicked.connect(fn)
        self.bar_lay.addWidget(b)
        return b

    def _build_bar(self):
        self.bar = QWidget()
        self.bar.setStyleSheet("background:#161b22;")
        self.bar_lay = QHBoxLayout(self.bar)
        self.bar_lay.setContentsMargins(8, 3, 8, 3)
        self.bar_lay.setSpacing(2)
        self.bar_lay.addStretch(1)
        self.md_btns = [
            self._btn("B", "Negrito", lambda: self.wrap("**", "**")),
            self._btn("I", "Itálico", lambda: self.wrap("*", "*")),
            self._btn("S", "Tachado", lambda: self.wrap("~~", "~~")),
            self._btn("H", "Título", lambda: self.line_prefix("# ")),
            self._btn("•", "Lista com marcadores", lambda: self.line_prefix("- ")),
            self._btn("1.", "Lista numerada", lambda: self.line_prefix("1. ")),
            self._btn("</>", "Código", lambda: self.wrap("`", "`")),
            self._btn("Link", "Link", self.insert_link),
            self._btn("Tabela", "Inserir tabela", lambda: None),
            self._btn("Imagem", "Inserir imagem (Ctrl+Shift+I)", self.pick_image),
        ]
        tb = self.md_btns[8]
        tb.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(tb)
        wa = QWidgetAction(menu)
        picker = GridPicker()
        wa.setDefaultWidget(picker)
        menu.addAction(wa)
        tb.setMenu(menu)
        picker.picked.connect(lambda r, c: (menu.close(), self.insert_table(r, c)))
        f = QFont("Segoe UI", 10); f.setBold(True); self.md_btns[0].setFont(f)
        f = QFont("Segoe UI", 10); f.setItalic(True); self.md_btns[1].setFont(f)
        f = QFont("Segoe UI", 10); f.setStrikeOut(True); self.md_btns[2].setFont(f)
        self.csv_btns = [
            self._btn("+ Linha", "Adicionar linha", self.add_row),
            self._btn("+ Coluna", "Adicionar coluna", self.add_col),
            self._btn("− Linha", "Remover linha", self.del_row),
            self._btn("− Coluna", "Remover coluna", self.del_col),
        ]
        self.hdr_btn = self._btn("1ª linha = cabeçalho", "Usar a primeira linha como cabeçalho",
                                 self.toggle_header, True)
        self.hdr_btn.setChecked(True)
        self.csv_btns.append(self.hdr_btn)
        self.bar_lay.addStretch(1)
        self.tbl_btn = self._btn("Tabela", "Alternar tabela / texto", self.toggle_table, True)
        self.vis_btn = self._btn("Visual", "Editar com imagens no meio do texto (Ctrl+Shift+E)",
                                 self.toggle_visual, True)
        self.prev_btn = self._btn("Visualizar", "Mostrar Markdown formatado (Ctrl+Shift+P)",
                                  self.toggle_preview, True)

    def apply_kind(self, kind):
        self.kind = kind
        md, csvk = kind == "md", kind == "csv"
        is_note = self.note is not None
        self.update_lang()
        rich = (md or kind == "text") and not self.code   # arquivo de config/código: sem barra
        can_view = md or is_note          # "Visualizar" existe em .md e nas notas
        self.editor.md = md
        for b in self.md_btns:
            b.setVisible(rich)
        for b in self.csv_btns:
            b.setVisible(csvk and self.table_mode)
        self.tbl_btn.setVisible(csvk)
        self.prev_btn.setVisible(can_view and not self.visual_on)
        self.vis_btn.setVisible(md)
        self.bar.setVisible(rich or csvk or is_note)
        if not can_view and self.preview_on:
            self.set_preview(False)
        self.changed.emit()

    def ensure_md(self):
        """Usar formatação num texto simples o transforma em Markdown."""
        return

    def active(self):
        """Editor de texto em uso (visual ou normal)."""
        return self.visual if self.visual_on else self.editor

    # ---------- modo visual (imagens no meio do texto)
    def _visual_changed(self):
        if self._loading:
            return
        self.visual_edited = True
        self.dirty = True
        self.changed.emit()

    def toggle_visual(self):
        self.set_visual(self.vis_btn.isChecked())

    def set_visual(self, on):
        if on:
            self.ensure_md()
        if on == self.visual_on:
            self.vis_btn.setChecked(on)
            return
        self.visual.base = Path(self.path).parent if self.path else Path.cwd()
        self._loading = True
        if on:
            self.set_preview(False)
            self.set_diff(False)
            self.visual.setMarkdown(self.editor.toPlainText())
            self.visual_edited = False
            self.stack.setCurrentIndex(2)
            cur = self.visual.textCursor()
            mx = max(0, self.visual.document().characterCount() - 1)
            ec = self.editor.textCursor()
            cur.setPosition(min(ec.anchor(), mx))
            cur.setPosition(min(ec.position(), mx), QTextCursor.KeepAnchor)
            self.visual.setTextCursor(cur)
        else:
            if self.visual_edited:
                self.editor.setPlainText(doc_to_md(self.visual.document()).strip("\n") + "\n")
            self.stack.setCurrentIndex(0)
        self._loading = False
        self.visual_on = on
        self.vis_btn.setChecked(on)
        if not on and self.kind == "md":
            self.set_preview(True)
        self.apply_kind(self.kind)
        self.active().setFocus()

    # ---------- estado
    def name(self):
        if self.note is not None:
            first = self.editor.toPlainText().strip().split("\n")[0].lstrip("# ").strip()
            return "📝 " + ((first[:22] + "…") if len(first) > 22 else (first or "Nota"))
        return Path(self.path).name if self.path else "Sem título"

    def set_dirty(self, v):
        if self.dirty != v:
            self.dirty = v
        self.changed.emit()

    def _text_changed(self):
        if self._loading:
            return
        self.dirty = True
        if self.preview_on or self.diff_on:
            self.timer.start()
        self.changed.emit()

    def _cell_changed(self, *_):
        if not self._loading:
            self.set_dirty(True)

    # ---------- Markdown
    def toggle_preview(self):
        self.set_preview(self.prev_btn.isChecked())

    def set_preview(self, on):
        if on:
            self.set_diff(False)
        self.preview_on = on and (self.kind == "md" or self.note is not None)
        self.prev_btn.setChecked(self.preview_on)
        self.preview.setVisible(self.preview_on)
        if self.preview_on:
            self.split.setSizes([1, 1, 1])
            self.render()

    def _refresh_side(self):
        self.render()
        self.render_diff()

    # ---------- mudanças não salvas
    def can_diff(self):
        return self.note is None and not self.visual_on and not (self.kind == "csv" and self.table_mode)

    def set_diff(self, on):
        on = bool(on) and self.can_diff()
        self.diff_on = on
        self.diffbox.setVisible(on)
        if on:
            self.set_preview(False)
            self.split.setSizes([1, 1, 1])
            self.render_diff()

    def render_diff(self):
        if not self.diff_on:
            return
        a = self.base_text.split("\n")
        b = self.editor.toPlainText().split("\n")
        if len(a) + len(b) > 30000:
            self.diff_head.setText("Arquivo grande demais para comparar")
            self.diff.clear()
            return
        rows, add, rem = [], 0, 0
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag == "equal":
                rows += [("=", x, ()) for x in a[i1:i2]]
            elif tag == "delete":
                rows += [("-", x, ()) for x in a[i1:i2]]
                rem += i2 - i1
            elif tag == "insert":
                rows += [("+", x, ()) for x in b[j1:j2]]
                add += j2 - j1
            else:
                old, new = a[i1:i2], b[j1:j2]
                rem += len(old)
                add += len(new)
                if len(old) == len(new):
                    for o, n in zip(old, new):
                        ro, rn = char_spans(o, n)
                        rows.append(("-", o, ro))
                        rows.append(("+", n, rn))
                else:
                    rows += [("-", x, ()) for x in old] + [("+", x, ()) for x in new]
        self.diff_head.setText("Sem mudanças desde o último salvar" if not (add or rem)
                               else f"Mudanças não salvas     +{add}     −{rem}")
        line_bg = {"+": QColor("#12261e"), "-": QColor("#2d1216")}
        strong = {"+": QColor("#1f6f43"), "-": QColor("#8e1519")}
        sign_fg = {"+": "#3fb950", "-": "#f85149", "=": "#484f58"}
        sign = {"+": "+ ", "-": "− ", "=": "  "}
        sb = self.diff.verticalScrollBar()
        v = sb.value()
        self.diff.setUpdatesEnabled(False)
        self.diff.clear()
        cur = self.diff.textCursor()
        first = True
        for kind, text, spans in rows:
            bf = QTextBlockFormat()
            if kind in line_bg:
                bf.setBackground(QBrush(line_bg[kind]))
            if first:
                cur.setBlockFormat(bf)
                first = False
            else:
                cur.insertBlock(bf)
            pf = QTextCharFormat()
            pf.setForeground(QColor(sign_fg[kind]))
            cur.insertText(sign[kind], pf)
            base = QTextCharFormat()
            base.setForeground(QColor("#e6edf3"))
            pos = 0
            for s, e in sorted(spans):
                if s > pos:
                    cur.insertText(text[pos:s], base)
                sf = QTextCharFormat(base)
                sf.setBackground(strong[kind])
                cur.insertText(text[s:e], sf)
                pos = e
            if pos < len(text):
                cur.insertText(text[pos:], base)
        self.diff.setUpdatesEnabled(True)
        sb.setValue(v)

    def update_lang(self):
        """Cores, comentário, números de linha e fechar pares, conforme o tipo do arquivo."""
        ext = Path(self.path).suffix.lower() if self.path else ""
        is_note = self.note is not None
        md = self.kind == "md" or is_note
        name = None if (md or self.kind == "csv") else CODE_LEX.get(ext)
        self.code = bool(name)
        self.hl.set_mode(md, name)
        self.editor.comment = ("<!-- ", " -->") if md else COMMENTS.get(ext, ("# ", ""))
        special = (md or self.code) and self.kind != "csv"
        self.editor.set_show_lines(PREFS["lines"] and special)
        self.editor.autoclose = PREFS["autoclose"] and special

    def render(self):
        if not self.preview_on:
            return
        self.preview.base = (NOTES_FILE.parent if self.note is not None
                             else Path(self.path).parent if self.path else Path.cwd())
        sb = self.preview.verticalScrollBar()
        v = sb.value()
        self.preview.show_markdown(self.editor.toPlainText())
        sb.setValue(v)

    def go_visual(self):
        """Notas: formatar liga o modo visual (negrito aparece em negrito).
        Markdown: continua no texto, com a visualização ao lado."""
        if self.kind == "text" and self.note is None and not self.visual_on:
            self.set_visual(True)

    def _md_cursor(self):
        return self.editor.textCursor()

    def wrap(self, a, b):
        self.go_visual()
        if self.visual_on:
            f = self.visual.currentCharFormat()
            if a == "**":
                f.setFontWeight(QFont.Weight.Normal.value if f.fontWeight() > QFont.Weight.Normal.value else QFont.Weight.Bold.value)
            elif a == "~~":
                f.setFontStrikeOut(not f.fontStrikeOut())
            elif a == "`":
                on = not f.fontFixedPitch()
                f.setFontFixedPitch(on)
                f.setFontFamilies(["Consolas"] if on else ["Segoe UI"])
            else:
                f.setFontItalic(not f.fontItalic())
            self.visual.mergeCurrentCharFormat(f)
            self.visual.setFocus()
            return
        c = self.editor.textCursor()
        sel = c.selectedText().replace("\u2029", "\n")
        if a == "`" and "\n" in sel:
            a, b = "```\n", "\n```"           # várias linhas viram bloco de código
        doc = self.editor.document()
        s, e = c.selectionStart(), c.selectionEnd()
        before = doc.toPlainText()[max(0, s - len(a)):s]
        after = doc.toPlainText()[e:e + len(b)]
        if sel and sel.startswith(a) and sel.endswith(b) and len(sel) >= len(a) + len(b):
            c.insertText(sel[len(a):len(sel) - len(b)])        # já tinha: tira
        elif sel and before == a and after == b:
            c.setPosition(s - len(a))
            c.setPosition(e + len(b), QTextCursor.KeepAnchor)
            c.insertText(sel)
        else:
            c.insertText(a + sel + b)
            if sel:
                c.setPosition(c.position() - len(b) - len(sel))
                c.setPosition(c.position() + len(sel), QTextCursor.KeepAnchor)
            else:
                c.setPosition(c.position() - len(b))
        self.editor.setTextCursor(c)
        self.editor.setFocus()

    def line_prefix(self, p):
        self.go_visual()
        if self.visual_on:
            c = self.visual.textCursor()
            if p.startswith("#"):
                bf = c.blockFormat()
                on = bf.headingLevel() == 0
                bf.setHeadingLevel(1 if on else 0)
                c.mergeBlockFormat(bf)
                cf = c.charFormat()
                cf.setFontWeight(QFont.Weight.Bold.value if on else QFont.Weight.Normal.value)
                cf.setFontPointSize(self.visual.font().pointSizeF() * (1.6 if on else 1))
                c.movePosition(QTextCursor.StartOfBlock)
                c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                c.mergeCharFormat(cf)
            else:
                style = QTextListFormat.ListDecimal if p[0].isdigit() else QTextListFormat.ListDisc
                cur = c.currentList()
                if cur is not None and cur.format().style() == style:
                    cur.remove(c.block())          # clicar de novo tira a lista
                    bf = c.blockFormat()
                    bf.setIndent(0)
                    bf.setLeftMargin(0)
                    c.setBlockFormat(bf)
                else:
                    c.createList(style)
            self.visual.setFocus()
            return
        c = self.editor.textCursor()
        doc = self.editor.document()
        first = doc.findBlock(c.selectionStart())
        last = doc.findBlock(c.selectionEnd())
        blocks = []
        b = first
        while b.isValid():
            blocks.append(b)
            if b == last:
                break
            b = b.next()
        if p.startswith("#"):
            rx = re.compile(r"^#{1,6}\s")
        elif p[0].isdigit():
            rx = re.compile(r"^\s*\d+\.\s")
        else:
            rx = re.compile(r"^\s*[-*+]\s")
        has = all(rx.match(bl.text()) for bl in blocks if bl.text().strip()) and any(bl.text().strip() for bl in blocks)
        c.beginEditBlock()
        n = 1
        for bl in blocks:
            cur = QTextCursor(bl)
            txt = bl.text()
            m = rx.match(txt)
            if has:
                if m:
                    cur.setPosition(bl.position())
                    cur.setPosition(bl.position() + m.end(), QTextCursor.KeepAnchor)
                    cur.removeSelectedText()
                continue
            if len(blocks) > 1 and not txt.strip():
                continue
            # troca outro marcador (ex.: "- " por "1. ")
            other = re.match(r"^(#{1,6}\s|\s*\d+\.\s|\s*[-*+]\s)", txt)
            if other:
                cur.setPosition(bl.position())
                cur.setPosition(bl.position() + other.end(), QTextCursor.KeepAnchor)
                cur.removeSelectedText()
            cur.setPosition(bl.position())
            cur.insertText(f"{n}. " if p[0].isdigit() else p)
            n += 1
        c.endEditBlock()
        self.editor.setFocus()

    def insert_link(self):
        self.go_visual()
        url, ok = QInputDialog.getText(self, "Link", "Endereço (https://...):", text="https://")
        if not ok or not url.strip():
            return
        if not self.visual_on:
            c = self.editor.textCursor()
            sel = c.selectedText() or "texto do link"
            c.insertText(f"[{sel}]({url.strip()})")
            self.editor.setFocus()
            return
        c = self.visual.textCursor()
        f = c.charFormat()
        f.setAnchor(True)
        f.setAnchorHref(url.strip())
        f.setForeground(QColor("#58a6ff"))
        f.setFontUnderline(True)
        c.insertText(c.selectedText() or url.strip(), f)
        self.visual.setTextCursor(c)
        self.visual.setFocus()

    def insert_table(self, rows=3, cols=3):
        self.go_visual()
        if not self.visual_on:
            head = "| " + " | ".join(f"Coluna {i + 1}" for i in range(cols)) + " |"
            line = "|" + "|".join([" --- "] * cols) + "|"
            body = ["| " + " | ".join([" "] * cols) + " |" for _ in range(max(0, rows - 1))]
            c = self.editor.textCursor()
            pre = "" if c.positionInBlock() == 0 else "\n"
            c.insertText(pre + "\n".join([head, line] + body) + "\n")
            self.editor.setFocus()
            return
        fmt = QTextTableFormat()
        fmt.setBorder(1)
        fmt.setCellPadding(5)
        fmt.setCellSpacing(0)
        fmt.setHeaderRowCount(1)
        c = self.visual.textCursor()
        c.insertTable(rows, cols, fmt)
        self.visual.setTextCursor(c)
        self.visual.setFocus()

    # ---------- imagens
    def pick_image(self):
        if self.kind == "csv":
            return
        self.go_visual()
        files, _ = QFileDialog.getOpenFileNames(
            self, "Inserir imagem", "", "Imagens (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.svg)")
        for f in files:
            self.add_image(f)

    def add_image(self, src):
        if self.kind == "csv":
            return
        if self.note is not None:
            try:
                dest = save_image(src, NOTE_IMGS)
            except OSError as e:
                QMessageBox.warning(self, APP, f"Não deu para guardar a imagem:\n{e}")
                return
            c = self.editor.textCursor()
            pre = "" if c.positionInBlock() == 0 else "\n"
            c.insertText(f"{pre}![imagem]({NOTE_IMGS.name}/{quote(dest.name)})\n")
            self.editor.setFocus()
            return
        if self.kind == "text":
            self.go_visual()      # Notas passa a edição com imagens; o tipo do arquivo não muda
        if self.path:
            folder = Path(self.path).parent / (Path(self.path).stem + "_imagens")
        else:
            # sem arquivo ainda: guarda em rascunho; ao salvar, move para a pasta certa
            if not self.tmp_dir:
                self.tmp_dir = DRAFTS / uuid.uuid4().hex[:10]
            folder = self.tmp_dir
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if isinstance(src, QImage):
                name = f"imagem-{datetime.now():%Y%m%d-%H%M%S-%f}.png"
                dest = folder / name
                src.save(str(dest), "PNG")
            else:
                p = Path(src)
                dest = folder / p.name
                n = 1
                while dest.exists() and dest.resolve() != p.resolve():
                    dest = folder / f"{p.stem}-{n}{p.suffix}"
                    n += 1
                if not dest.exists():
                    shutil.copy2(p, dest)
        except OSError as e:
            QMessageBox.warning(self, APP, f"Não deu para guardar a imagem:\n{e}")
            return
        if self.path:
            rel = f"{quote(folder.name)}/{quote(dest.name)}"
        else:
            rel = self.tmp_prefix() + quote(dest.name)
        if self.visual_on:
            self.visual.base = Path(self.path).parent if self.path else Path.cwd()
            fmt = QTextImageFormat()
            fmt.setName(rel)
            c = self.visual.textCursor()
            c.insertImage(fmt)
            c.insertBlock()
            self.visual.setTextCursor(c)
            self.visual.setFocus()
        else:
            self.editor.textCursor().insertText(f"![{dest.stem}]({rel})")
            self.editor.setFocus()

    # ---------- CSV / tabela
    def toggle_table(self):
        self.set_table_mode(self.tbl_btn.isChecked())

    def set_table_mode(self, on):
        was = self.dirty
        if on:
            self.set_diff(False)
        if on:
            self.fill_table(self.parse_csv(self.editor.toPlainText()))
            self.stack.setCurrentIndex(1)
        else:
            self._loading = True
            self.editor.setPlainText(self.rows_to_text(self.get_rows(), "\n"))
            self._loading = False
            self.stack.setCurrentIndex(0)
        self.table_mode = on
        self.tbl_btn.setChecked(on)
        self.dirty = was
        self.apply_kind(self.kind)

    def parse_csv(self, text):
        if not text.strip():
            return []
        try:
            self.delim = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter
        except csv.Error:
            first = text.splitlines()[0]
            self.delim = max(",;\t|", key=first.count) if any(d in first for d in ",;\t|") else ","
        return [r for r in csv.reader(io.StringIO(text), delimiter=self.delim)]

    def rows_to_text(self, rows, eol):
        buf = io.StringIO()
        csv.writer(buf, delimiter=self.delim, lineterminator=eol).writerows(rows)
        return buf.getvalue()

    def fill_table(self, rows):
        self._loading = True
        t = self.table
        t.clear()
        ncol = max((len(r) for r in rows), default=3)
        rows = [r + [""] * (ncol - len(r)) for r in rows]
        if self.header and rows:
            head, body = rows[0], rows[1:]
        else:
            head, body = [col_letters(i) for i in range(ncol)], rows
        t.setColumnCount(ncol)
        t.setRowCount(len(body))
        t.setHorizontalHeaderLabels(head)
        for i, r in enumerate(body):
            for j, v in enumerate(r):
                t.setItem(i, j, QTableWidgetItem(v))
        t.resizeColumnsToContents()
        for j in range(ncol):
            if t.columnWidth(j) > 320:
                t.setColumnWidth(j, 320)
        self._loading = False
        self.changed.emit()

    def get_rows(self):
        t = self.table
        rows = []
        if self.header:
            rows.append([(t.horizontalHeaderItem(j).text() if t.horizontalHeaderItem(j) else "")
                         for j in range(t.columnCount())])
        for i in range(t.rowCount()):
            rows.append([(t.item(i, j).text() if t.item(i, j) else "")
                         for j in range(t.columnCount())])
        return rows

    def toggle_header(self):
        rows = self.get_rows()
        self.header = self.hdr_btn.isChecked()
        self.fill_table(rows)

    def _rename_col(self, j):
        if not self.header:
            return
        h = self.table.horizontalHeaderItem(j)
        txt, ok = QInputDialog.getText(self, "Nome da coluna", "Nome:", text=h.text() if h else "")
        if ok:
            self.table.setHorizontalHeaderItem(j, QTableWidgetItem(txt))
            self.set_dirty(True)

    def add_row(self):
        r = self.table.currentRow()
        self.table.insertRow(r + 1 if r >= 0 else self.table.rowCount())
        self.set_dirty(True)

    def add_col(self):
        c = self.table.currentColumn()
        c = c + 1 if c >= 0 else self.table.columnCount()
        self.table.insertColumn(c)
        self.table.setHorizontalHeaderItem(
            c, QTableWidgetItem(f"Coluna {c + 1}" if self.header else col_letters(c)))
        if not self.header:
            self.table.setHorizontalHeaderLabels([col_letters(i) for i in range(self.table.columnCount())])
        self.set_dirty(True)

    def del_row(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            self.set_dirty(True)

    def del_col(self):
        c = self.table.currentColumn()
        if c >= 0 and self.table.columnCount() > 1:
            self.table.removeColumn(c)
            if not self.header:
                self.table.setHorizontalHeaderLabels([col_letters(i) for i in range(self.table.columnCount())])
            self.set_dirty(True)

    # ---------- arquivo
    def set_font_pt(self, pt):
        f = QFont("Consolas", pt)
        self.editor.setFont(f)
        self.visual.setFont(QFont("Segoe UI", pt))
        tf = QFont("Segoe UI", pt)
        self.table.setFont(tf)
        self.preview.setFont(QFont("Segoe UI", pt))
        self.diff.setFont(QFont("Consolas", pt))
        self.table.verticalHeader().setDefaultSectionSize(int(pt * 2.4))

    def load(self, path):
        data = Path(path).read_bytes()
        for enc in ("utf-8-sig", "utf-8", "cp1252"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        self.enc = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else ("utf-8" if enc != "cp1252" else "cp1252")
        self.eol = "\r\n" if b"\r\n" in data or b"\n" not in data else "\n"
        text = text.replace("\r\n", "\n")
        ext = Path(path).suffix.lower()
        self.path = str(path)
        kind = "md" if ext in MD_EXT else "csv" if ext in CSV_EXT else "text"
        self._loading = True
        self.editor.setPlainText(text)
        self._loading = False
        self.editor.document().clearUndoRedoStacks()
        self.kind = kind
        if kind == "csv":
            if ext == ".tsv":
                self.delim = "\t"
            self.set_table_mode(True)
        self.dirty = False
        self.base_text = text
        self.apply_kind(kind)
        if kind == "md":
            self.set_preview(True)

    def content(self):
        if self.kind == "csv" and self.table_mode:
            return self.rows_to_text(self.get_rows(), self.eol)
        if self.visual_on:
            text = doc_to_md(self.visual.document()).strip("\n") + "\n"
        else:
            text = self.editor.toPlainText()
        return text.replace("\n", self.eol)

    def tmp_prefix(self):
        return "file:///" + quote(self.tmp_dir.as_posix(), safe="/:") + "/"

    def _remote_done(self):
        if self.preview_on:
            self.timer.start()

    def _adopt_drafts(self, path):
        """Move as imagens do rascunho para a pasta ao lado do arquivo e acerta os links."""
        pre = self.tmp_prefix()
        folder = Path(path).parent / (Path(path).stem + "_imagens")
        text = self.content().replace("\r\n", "\n")
        if pre not in text:
            return text
        folder.mkdir(exist_ok=True)
        for f in self.tmp_dir.glob("*"):
            shutil.move(str(f), str(folder / f.name))
        shutil.rmtree(self.tmp_dir, ignore_errors=True)
        self.tmp_dir = None
        return text.replace(pre, quote(folder.name) + "/")

    def save(self, path):
        data = None
        if self.tmp_dir and self.kind in ("md", "text") and (self.visual_on or self.editor.toPlainText()):
            try:
                text = self._adopt_drafts(path)
                self._loading = True
                self.visual.base = Path(path).parent
                if self.visual_on:
                    self.visual.setMarkdown(text)
                else:
                    self.editor.setPlainText(text)
                self._loading = False
                data = text.replace("\n", self.eol)
            except OSError as e:
                QMessageBox.warning(self, APP, f"Não deu para mover as imagens:\n{e}")
                return False
        if data is None:
            data = self.content()
        try:
            try:
                raw = data.encode(self.enc)
            except UnicodeEncodeError:
                self.enc = "utf-8"
                raw = data.encode("utf-8")
            Path(path).write_bytes(raw)
        except OSError as e:
            QMessageBox.warning(self, APP, f"Não deu para salvar:\n{e}")
            return False
        self.path = str(path)
        ext = Path(path).suffix.lower()
        kind = "md" if ext in MD_EXT else "csv" if ext in CSV_EXT else "text"
        self.dirty = False
        if kind != self.kind:
            if self.kind == "csv" and self.table_mode:
                self.set_table_mode(False)
            self.apply_kind(kind)
            if kind == "csv":
                self.set_table_mode(True)
            if kind == "md" and not self.visual_on:
                self.set_preview(True)
        self.apply_kind(self.kind)
        self.base_text = data.replace("\r\n", "\n")
        self.render()
        self.render_diff()
        self.changed.emit()
        return True

    def position(self):
        if self.stack.currentIndex() == 1:
            return self.table.currentRow() + 1, self.table.currentColumn() + 1
        c = self.active().textCursor()
        return c.blockNumber() + 1, c.positionInBlock() + 1


class Tabs(QObject):
    """Abas na barra de título (QTabBar) + área de conteúdo (QStackedWidget)."""
    tabCloseRequested = Signal(int)
    currentChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self.bar = QTabBar()
        self.bar.setTabsClosable(True)
        self.bar.setMovable(True)
        self.bar.setDrawBase(False)
        self.bar.setExpanding(False)
        self.bar.setElideMode(Qt.ElideRight)
        self.stack = QStackedWidget()
        self.items = {}
        self.bar.tabCloseRequested.connect(self.tabCloseRequested)
        self.bar.currentChanged.connect(self._changed)

    def _changed(self, i):
        w = self.widget(i) if i >= 0 else None
        if w is not None:
            self.stack.setCurrentWidget(w)
        self.currentChanged.emit(i)

    def addTab(self, w, text):
        self.stack.addWidget(w)
        i = self.bar.addTab(text)
        self.bar.setTabData(i, id(w))
        self.items[id(w)] = w
        return i

    def count(self):
        return self.bar.count()

    def widget(self, i):
        return self.items.get(self.bar.tabData(i))

    def currentWidget(self):
        return self.widget(self.bar.currentIndex())

    def currentIndex(self):
        return self.bar.currentIndex()

    def setCurrentIndex(self, i):
        self.bar.setCurrentIndex(i)

    def indexOf(self, w):
        for i in range(self.count()):
            if self.widget(i) is w:
                return i
        return -1

    def setCurrentWidget(self, w):
        self.bar.setCurrentIndex(self.indexOf(w))

    def setTabText(self, i, s):
        self.bar.setTabText(i, s)

    def setTabToolTip(self, i, s):
        self.bar.setTabToolTip(i, s)

    def removeTab(self, i):
        w = self.widget(i)
        self.bar.removeTab(i)
        if w is not None:
            self.stack.removeWidget(w)
            self.items.pop(id(w), None)


class TitleBar(QWidget):
    """Barra de título própria: ícone, abas, e botões de janela."""

    def __init__(self, win, tabs):
        super().__init__()
        self.win = win
        self.setObjectName("titlebar")
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 0, 0)
        lay.setSpacing(6)
        ic = QLabel()
        ic.setPixmap(make_icon().pixmap(18, 18))
        lay.addWidget(ic)
        lay.addSpacing(6)
        lay.addWidget(tabs.bar, 0, Qt.AlignBottom)
        plus = QToolButton()
        plus.setText("+")
        plus.setToolTip("Nova aba (Ctrl+N)")
        plus.clicked.connect(lambda: win.new_doc("text"))
        lay.addWidget(plus, 0, Qt.AlignVCenter)
        lay.addStretch(1)
        self.btns = {}
        for key, glyph in (("min", "\uE921"), ("max", "\uE922"), ("close", "\uE8BB")):
            b = QToolButton()
            b.setObjectName("wb_" + key)
            b.setText(glyph)
            b.setFixedSize(46, 34)
            b.setFocusPolicy(Qt.NoFocus)
            self.btns[key] = b
            lay.addWidget(b, 0, Qt.AlignTop)
        self.btns["min"].clicked.connect(win.showMinimized)
        self.btns["max"].clicked.connect(self.toggle_max)
        self.btns["close"].clicked.connect(win.close)

    def toggle_max(self):
        w = self.win
        w.showNormal() if w.isMaximized() else w.showMaximized()

    def sync(self):
        self.btns["max"].setText("\uE923" if self.win.isMaximized() else "\uE922")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.toggle_max()


WIN = sys.platform == "win32"
if WIN:
    import ctypes
    from ctypes import wintypes
    U32 = ctypes.windll.user32
    U32.SetParent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    U32.SetParent.restype = ctypes.c_void_p
    U32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    U32.FindWindowW.restype = ctypes.c_void_p
    U32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    U32.GetWindowLongW.restype = ctypes.c_long
    U32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
    U32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    U32.GetForegroundWindow.restype = ctypes.c_void_p
    U32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]

HWND_TOP, HWND_BOTTOM, HWND_TOPMOST, HWND_NOTOPMOST = 0, 1, -1, -2


def win_place(hwnd, where):
    """Muda só a ordem (frente/trás) da janela, sem mover nem ativar."""
    if WIN:
        U32.SetWindowPos(hwnd, where, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def foreground_class():
    if not WIN:
        return "", 0
    h = U32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(64)
    U32.GetClassNameW(h, buf, 64)
    return buf.value, int(h or 0)

NOTES_FILE = Path(os.environ.get("APPDATA", str(Path.home()))) / "Rabisco" / "notas.json"
NOTE_COLORS = {
    "Amarelo": ("#fff59d", "#f6d84c"), "Verde": ("#c9f3c4", "#82d47a"),
    "Azul": ("#cfe6fb", "#7fb2e5"), "Rosa": ("#fbd0e0", "#ee8fb4"),
    "Roxo": ("#e2d4f7", "#b08fe0"), "Laranja": ("#ffd8a8", "#f0a050"),
}


NOTE_IMGS = NOTES_FILE.parent / "notas_imagens"


class NoteEdit(QPlainTextEdit):
    """Texto da nota: colar ou arrastar imagem guarda a imagem e escreve ![imagem](...)."""

    def canInsertFromMimeData(self, s):
        return s.hasImage() or s.hasUrls() or super().canInsertFromMimeData(s)

    def insertFromMimeData(self, s):
        srcs = []
        if s.hasUrls():
            srcs = [u.toLocalFile() for u in s.urls()
                    if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in IMG_EXT]
        if not srcs and wants_image(s):
            img = s.imageData()
            if isinstance(img, QImage) and not img.isNull():
                srcs = [img]
        if not srcs:
            return super().insertFromMimeData(s)
        c = self.textCursor()
        for src in srcs:
            try:
                dest = save_image(src, NOTE_IMGS)
            except OSError:
                continue
            pre = "" if c.positionInBlock() == 0 else "\n"
            c.insertText(f"{pre}![imagem]({NOTE_IMGS.name}/{quote(dest.name)})\n")
        self.setTextCursor(c)


class NoteView(QTextBrowser):
    """Nota formatada: imagens da pasta das notas, do tamanho da nota."""

    def loadResource(self, rtype, url):
        if rtype == QTextDocument.ResourceType.ImageResource.value:
            if url.scheme() in ("http", "https"):
                img = load_image(self, rtype, url)
            else:
                raw = url.toLocalFile() or url.path()
                pth = Path(unquote(raw))
                if not pth.is_absolute():
                    pth = NOTES_FILE.parent / pth
                img = QImage(str(pth))
                if img.isNull():
                    img = None
            if img is not None:
                w = max(60, self.viewport().width() - 12)
                if img.width() > w:
                    img = img.scaledToWidth(w, Qt.SmoothTransformation)
                return img
        return super().loadResource(rtype, url)

    base = NOTES_FILE.parent


class StickyNote(QWidget):
    """Nota adesiva solta na área de trabalho, como no Windows 7."""
    changed = Signal()
    newRequested = Signal()
    deleted = Signal(object)
    hideRequested = Signal(object)
    layerChanged = Signal()
    editRequested = Signal(object)

    def __init__(self, data):
        super().__init__()
        self.nid = data.get("id") or uuid.uuid4().hex[:10]
        self.color = data.get("color") if data.get("color") in NOTE_COLORS else "Amarelo"
        self.layer = "top" if data.get("layer") == "top" else "desk"
        self.on_desk = bool(data.get("desk", True))  # aparece na área de trabalho
        self.updated = data.get("updated") or datetime.now().isoformat(timespec="seconds")

        self.setObjectName("note")
        self.setMinimumSize(140, 110)
        self.resize(data.get("w", 200), data.get("h", 170))
        if "x" in data:
            self.move(data["x"], data["y"])
        self._flags()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)
        head = QWidget()
        head.setObjectName("nhead")
        head.setFixedHeight(24)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(2, 0, 2, 0)
        hl.setSpacing(0)

        def btn(text, tip, fn):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(fn)
            return b
        hl.addWidget(btn("+", "Nova nota", self.newRequested.emit))
        hl.addStretch(1)
        hl.addWidget(btn("✏️", "Editar numa aba do Rabisco", lambda: self.editRequested.emit(self)))
        self.pin = btn("📌", "Sempre na frente de todas as janelas (sem o 📌 fica na área de trabalho)",
                       lambda: self.set_layer("top" if self.pin.isChecked() else "desk"))
        self.pin.setCheckable(True)
        self.pin.setChecked(self.layer == "top")
        hl.addWidget(self.pin)

        self.cbtn = btn("🎨", "Cor da nota", lambda: None)
        menu = QMenu(self.cbtn)
        for name in NOTE_COLORS:
            a = menu.addAction(name)
            a.triggered.connect(lambda _=False, n=name: self.set_color(n))
        self.cbtn.setMenu(menu)
        self.cbtn.setPopupMode(QToolButton.InstantPopup)
        hl.addWidget(self.cbtn)
        hl.addWidget(btn("–", "Tirar da área de trabalho (fica guardada em Gerenciar notas)",
                         lambda: self.hideRequested.emit(self)))
        hl.addWidget(btn("✕", "Apagar nota", self.delete_me))
        lay.addWidget(head)
        self.head = head
        menu.aboutToHide.connect(lambda: QTimer.singleShot(150, lambda: self._hover(self.underMouse())))

        self.edit = NoteEdit()
        self.edit.setFrameShape(QPlainTextEdit.NoFrame)
        self.edit.setFont(QFont("Segoe Print", 11))
        self.edit.setPlainText(data.get("text", ""))
        self.edit.textChanged.connect(self._typed)
        # sem barra de rolagem: rola com a roda do mouse; "…" no fim enquanto houver mais texto
        self.edit.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.edit.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.more = QLabel("…")
        self.more.setObjectName("more")
        self.more.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
        self.more.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.more.hide()
        self.view = NoteView()
        self.view.setOpenExternalLinks(True)
        self.view.setFrameShape(QTextBrowser.NoFrame)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.viewport().installEventFilter(self)
        self.view.viewport().setCursor(Qt.IBeamCursor)
        self.view.setStyleSheet("QTextBrowser { background: transparent; border: 0; color: #2b2b2b; }")
        self.view.viewport().setStyleSheet("background: transparent;")
        self.view.viewport().setAutoFillBackground(False)
        self.edit.installEventFilter(self)
        for sb in (self.edit.verticalScrollBar(), self.view.verticalScrollBar()):
            sb.rangeChanged.connect(lambda *_: self._more())
            sb.valueChanged.connect(lambda *_: self._more())
        self.body = QStackedWidget()
        self.body.setStyleSheet("QStackedWidget { background: transparent; }")
        self.body.addWidget(self.edit)
        self.body.addWidget(self.view)
        self.body.currentChanged.connect(lambda *_: QTimer.singleShot(0, self._more))
        self.more.setParent(self.body)
        lay.addWidget(self.body, 1)
        QTimer.singleShot(0, self.show_view)
        self._hover(False)
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch(1)
        grip_row.addWidget(QSizeGrip(self))
        lay.addLayout(grip_row)
        self.apply_color()

    def _hover(self, on):
        for b in self.head.findChildren(QToolButton):
            b.setVisible(on or (b is self.pin and self.pin.isChecked()))

    def enterEvent(self, e):
        super().enterEvent(e)
        self._hover(True)

    def leaveEvent(self, e):
        super().leaveEvent(e)
        if QApplication.activePopupWidget() is None:
            self._hover(False)

    def _more(self):
        if not hasattr(self, "body"):
            return
        sb = self.body.currentWidget().verticalScrollBar()
        h = 30
        self.more.setGeometry(0, self.body.height() - h, self.body.width(), h)
        self.more.setVisible(sb.value() < sb.maximum())
        self.more.raise_()

    # ---- Markdown na nota
    def render_view(self):
        bg, edge = NOTE_COLORS[self.color]
        self.view.document().setDefaultStyleSheet(
            "body { color:#2b2b2b; } a { color:#0b57d0; }"
            "h1 { font-size:15pt; } h2 { font-size:13pt; } h3 { font-size:12pt; }"
            f"code {{ background-color:{edge}; font-family:Consolas; }}"
            f"th {{ background-color:{edge}; }}")
        html = MD.render(self.edit.toPlainText())
        html = html.replace("<table>", '<table border="1" cellspacing="0" cellpadding="4">')
        v = self.view.verticalScrollBar().value()
        self.view.setHtml(html)
        self.view.verticalScrollBar().setValue(v)

    def show_view(self):
        if not self.edit.toPlainText().strip() or self.edit.hasFocus():
            return
        self.render_view()
        self.body.setCurrentWidget(self.view)

    def show_edit(self):
        self.body.setCurrentWidget(self.edit)
        self.raise_()
        self.activateWindow()
        self.edit.setFocus()

    def eventFilter(self, obj, ev):
        if obj is self.view.viewport() and ev.type() == QEvent.MouseButtonRelease \
                and ev.button() == Qt.LeftButton:
            if self.view.anchorAt(ev.position().toPoint()):
                return False                   # clicou num link: abre o link
            self.show_edit()
            return True
        if obj is self.edit and ev.type() == QEvent.FocusOut and ev.reason() != Qt.PopupFocusReason:
            QTimer.singleShot(0, self.show_view)
        return False

    def _typed(self):
        if hasattr(self, "body") and self.body.currentWidget() is self.view:
            self.render_view()
        self.updated = datetime.now().isoformat(timespec="seconds")
        self.changed.emit()

    @property
    def top(self):
        """Nota presa na área de trabalho (usada pelo vigia do Win+D)."""
        return self.layer == "desk"

    def _flags(self):
        f = Qt.Tool | Qt.FramelessWindowHint
        if not WIN and self.layer == "desk":
            f |= Qt.WindowStaysOnBottomHint
        if not WIN and self.layer == "top":
            f |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(f)

    def apply_color(self):
        bg, edge = NOTE_COLORS[self.color]
        self.setStyleSheet(
            f"#note {{ background:{bg}; border:1px solid {edge}; }}"
            f"#nhead {{ background:{edge}; }}"

            f"QPlainTextEdit {{ background:transparent; color:#2b2b2b; border:0; selection-background-color:{edge}; }}"
            f"QTextBrowser {{ background:transparent; color:#2b2b2b; border:0; selection-background-color:{edge}; }}"
            "QToolButton { color:#3a3a3a; background:transparent; border:0; padding:0 6px; font-size:9pt;"
            " font-family:'Segoe UI Emoji','Segoe UI'; }"
            "QToolButton:hover { background:rgba(0,0,0,0.15); }"
            "QToolButton:checked { background:rgba(0,0,0,0.22); }"
            "QToolButton::menu-indicator { image:none; }"
            "QSizeGrip { background:transparent; }"
            "QMenu { background:#ffffff; color:#222; border:1px solid #bbb; }"
            "QMenu::item:selected { background:#e5e5e5; }"
            f"#more {{ color:#6b6b6b; font-size:15pt; font-weight:bold; padding-bottom:2px;"
            f" background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            f" stop:0 rgba({QColor(bg).red()},{QColor(bg).green()},{QColor(bg).blue()},0), stop:0.7 {bg}); }}")

    def set_color(self, name):
        self.color = name
        self.apply_color()
        if self.body.currentWidget() is self.view:
            self.render_view()
        self.changed.emit()

    # ---- fixar = ficar atrás das janelas, e aparecer quando a área de trabalho é mostrada (Win+D)
    def screen_rect(self):
        return self.geometry()

    def hwnd(self):
        return int(self.winId())

    def apply_layer(self):
        if not WIN:
            return
        h = self.hwnd()
        if self.layer == "top":
            win_place(h, HWND_TOPMOST)
        else:
            win_place(h, HWND_NOTOPMOST)
            if self.layer == "desk":
                win_place(h, HWND_BOTTOM)

    def set_layer(self, layer):
        self.layer = layer
        self.layerChanged.emit()
        self.pin.setChecked(layer == "top")
        self._hover(self.underMouse())
        if WIN:
            self.apply_layer()
        else:
            pos = self.pos()
            vis = self.isVisible()
            self._flags()
            self.move(pos)
            if vis:
                self.show()
        self.changed.emit()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(60, self.apply_layer)

    def event(self, e):
        if e.type() == QEvent.WindowDeactivate and self.top and not WIN:
            QTimer.singleShot(0, self.lower)
        return super().event(e)

    def delete_me(self, parent=None):
        if self.edit.toPlainText().strip():
            r = QMessageBox.question(parent or self, APP, "Apagar esta nota? Não dá para desfazer.")
            if r != QMessageBox.Yes:
                return
        self.deleted.emit(self)

    def to_dict(self):
        g = self.screen_rect()
        return {"id": self.nid, "text": self.edit.toPlainText(), "color": self.color, "layer": self.layer, "pinned": self.top,
                "desk": self.on_desk, "updated": self.updated,
                "x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()}

    def moveEvent(self, e):
        super().moveEvent(e)
        self.changed.emit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._more)
        self.changed.emit()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.head.geometry().contains(e.position().toPoint()) \
                and self.windowHandle():
            self.windowHandle().startSystemMove()


NOTES_CFG = NOTES_FILE.with_name("notas_config.json")


def cfg_get(key, default=None):
    try:
        return json.loads(NOTES_CFG.read_text(encoding="utf-8")).get(key, default)
    except (OSError, ValueError, AttributeError):
        return default


def cfg_set(**kv):
    try:
        try:
            data = json.loads(NOTES_CFG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.update(kv)
        NOTES_CFG.parent.mkdir(parents=True, exist_ok=True)
        NOTES_CFG.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


PREFS = {"lines": bool(cfg_get("lines", True)), "autoclose": bool(cfg_get("autoclose", True))}
BG_MODES = ("never", "notes", "always")


def bg_mode():
    """never: sem segundo plano | notes: só com notas adesivas | always: sempre."""
    m = cfg_get("background", "notes")
    return m if m in BG_MODES else "notes"


def notes_on_disk():
    try:
        data = json.loads(NOTES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, list) and len(data) > 0


def sync_autostart(mode):
    """Liga ou desliga "abrir com o Windows" conforme o modo. Só vale no programa instalado (.exe)."""
    if not WIN or not getattr(sys, "frozen", False):
        return
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            if mode == "never":
                try:
                    winreg.DeleteValue(k, "RabiscoNotas")
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(k, "RabiscoNotas", 0, winreg.REG_SZ, f'"{sys.executable}" --so-notas')
    except OSError:
        pass


class Notes(QObject):
    """Guarda e restaura as notas adesivas."""
    listChanged = Signal()
    editRequested = Signal(object)

    def __init__(self):
        super().__init__()
        self.items = []
        try:
            self.hidden_all = bool(json.loads(NOTES_CFG.read_text(encoding="utf-8")).get("hidden_all"))
        except (OSError, ValueError, AttributeError):
            self.hidden_all = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self.save)
        self.loading = True
        try:
            data = json.loads(NOTES_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = []
        for d in data if isinstance(data, list) else []:
            if isinstance(d, dict):
                self.add(d)
        self.loading = False
        self.desk_mode = None
        self.watch = QTimer(self)
        self.watch.setInterval(250)
        self.watch.timeout.connect(self._watch_desktop)
        if WIN:
            self.watch.start()

    def _reset_watch(self):
        self.desk_mode = None

    def _watch_desktop(self):
        pinned = [n for n in self.items if n.top and n.isVisible()]
        if not pinned:
            self.desk_mode = None
            return
        cls, fg = foreground_class()
        ours = {n.hwnd() for n in self.items}
        if fg in ours:
            return          # você está escrevendo numa nota
        desk = cls in ("WorkerW", "Progman")
        if desk == self.desk_mode:
            return
        self.desk_mode = desk
        for n in pinned:
            if desk:
                win_place(n.hwnd(), HWND_TOPMOST)       # Win+D: as notas aparecem sobre a área de trabalho
            else:
                win_place(n.hwnd(), HWND_NOTOPMOST)
                win_place(n.hwnd(), HWND_BOTTOM)        # outra janela: as notas ficam atrás

    def add(self, data=None):
        data = dict(data or {})
        if "x" not in data:
            n = len(self.items)
            geo = QApplication.primaryScreen().availableGeometry()
            data["x"] = geo.right() - 280 - (n % 6) * 30
            data["y"] = geo.top() + 60 + (n % 6) * 30
            data.setdefault("color", list(NOTE_COLORS)[n % len(NOTE_COLORS)])
        note = StickyNote(data)
        note.changed.connect(self.queue)
        note.newRequested.connect(lambda: self.add())
        note.deleted.connect(self.remove)
        note.hideRequested.connect(lambda n: self.set_on_desk(n, False))
        note.layerChanged.connect(self._reset_watch)
        note.editRequested.connect(self.editRequested)
        self.items.append(note)
        if not self.loading or (note.on_desk and not self.hidden_all):
            note.show()
        if not self.loading:
            note.edit.setFocus()
            self.queue()
        return note

    def remove(self, note):
        if note in self.items:
            self.items.remove(note)
        note.hide()
        note.deleteLater()
        self.queue()

    def queue(self):
        if not self.loading:
            self.timer.start()
            self.listChanged.emit()

    def save(self):
        try:
            NOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
            NOTES_FILE.write_text(json.dumps([n.to_dict() for n in self.items], ensure_ascii=False, indent=1),
                                  encoding="utf-8")
            cfg_set(hidden_all=self.hidden_all)
        except OSError:
            pass

    def any_visible(self):
        return any(n.isVisible() for n in self.items)

    def set_visible(self, on):
        """Mostrar: as notas marcadas "na área de trabalho". Ocultar: todas."""
        self.hidden_all = not on
        for n in self.items:
            n.setVisible(on and n.on_desk)
        self.queue()

    def toggle_all(self):
        self.set_visible(not self.any_visible())

    def set_on_desk(self, n, on):
        n.on_desk = on
        if on:
            n.show()
            n.raise_()
        else:
            n.hide()
        self.queue()

    def open_note(self, n):
        n.on_desk = True
        n.show()
        n.raise_()
        n.activateWindow()
        n.edit.setFocus()
        self.queue()


class NotePreview(QWidget):
    """Desenho da notinha no painel de notas."""
    clicked = Signal()

    def __init__(self, note):
        super().__init__()
        self.note = note
        self.setFixedSize(196, 168)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Clique duas vezes para abrir a nota")

    def mouseDoubleClickEvent(self, e):
        self.clicked.emit()

    def paintEvent(self, e):
        n = self.note
        bg, edge = NOTE_COLORS[n.color]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not (n.on_desk and n.isVisible()):
            p.setOpacity(0.45)
        r = QRectF(8, 6, self.width() - 18, self.height() - 16)
        # sombra
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(r.translated(4, 5), 4, 4)
        # papel com canto dobrado
        fold = 18
        path = QPainterPath()
        path.moveTo(r.left(), r.top())
        path.lineTo(r.right(), r.top())
        path.lineTo(r.right(), r.bottom() - fold)
        path.lineTo(r.right() - fold, r.bottom())
        path.lineTo(r.left(), r.bottom())
        path.closeSubpath()
        p.setBrush(QColor(bg))
        p.drawPath(path)
        p.setBrush(QColor(edge))
        p.drawRect(QRectF(r.left(), r.top(), r.width(), 14))
        tri = QPainterPath()
        tri.moveTo(r.right(), r.bottom() - fold)
        tri.lineTo(r.right() - fold, r.bottom() - fold)
        tri.lineTo(r.right() - fold, r.bottom())
        tri.closeSubpath()
        p.setBrush(QColor(edge).darker(110))
        p.drawPath(tri)
        # texto
        p.setPen(QColor("#2b2b2b"))
        f = QFont("Segoe Print", 9)
        p.setFont(f)
        txt = re.sub(r"!\[[^\]]*\]\([^)]*\)", "🖼", n.edit.toPlainText()).strip() or "(nota vazia)"
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        p.save()
        area = QRectF(r.left() + 8, r.top() + 18, r.width() - 16, r.height() - 22 - fold / 2)
        p.setClipRect(area)
        p.drawText(area, txt[:400], opt)
        p.restore()
        mark = {"top": "📌"}.get(n.layer)
        if mark:
            p.setOpacity(1)
            p.setFont(QFont("Segoe UI Emoji", 11))
            p.drawText(QRectF(r.right() - 22, r.top() - 6, 24, 24), Qt.AlignCenter, mark)
        p.end()


class NoteCard(QWidget):
    """Uma notinha no painel, com os botões para gerenciar."""

    def __init__(self, notes, note, open_tab):
        super().__init__()
        self.notes, self.note = notes, note
        self.setObjectName("card")
        self.setFixedWidth(212)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.prev = NotePreview(note)
        self.prev.clicked.connect(lambda: notes.open_note(note))
        lay.addWidget(self.prev, 0, Qt.AlignHCenter)

        when = note.updated.replace("T", " ")[:16]
        try:
            when = datetime.fromisoformat(note.updated).strftime("%d/%m/%Y %H:%M")
        except ValueError:
            pass
        info = QLabel(f"{len(note.edit.toPlainText())} caracteres · {when}")
        info.setObjectName("cardinfo")
        lay.addWidget(info)


        row = QHBoxLayout()
        row.setSpacing(2)

        def btn(text, tip, fn=None, check=None):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setFixedSize(26, 26)
            b.setStyleSheet("padding:0px;")
            if check is not None:
                b.setCheckable(True)
                b.setChecked(check)
            if fn:
                b.clicked.connect(fn)
            row.addWidget(b)
            return b
        btn("👁", "Na área de trabalho (desmarcado: a nota fica guardada aqui)",
            lambda on: notes.set_on_desk(note, on), check=note.on_desk and note.isVisible())
        btn("📌", "Sempre na frente de todas as janelas (sem o 📌 fica na área de trabalho)",
            lambda on: note.set_layer("top" if on else "desk"), check=note.layer == "top")
        cb = btn("🎨", "Cor da nota")
        menu = QMenu(cb)
        for name, (bgc, _e) in NOTE_COLORS.items():
            pm = QPixmap(14, 14)
            pm.fill(QColor(bgc))
            a = menu.addAction(QIcon(pm), name)
            a.triggered.connect(lambda _=False, nm=name: note.set_color(nm))
        cb.setMenu(menu)
        cb.setPopupMode(QToolButton.InstantPopup)
        btn("✏️", "Editar a nota numa aba do Rabisco", lambda: open_tab(note))
        row.addStretch(1)
        btn("🗑", "Apagar a nota", lambda: note.delete_me(self.window()))
        lay.addLayout(row)
        # abrir a nota: dois cliques no desenho ou botão direito > Abrir a nota
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction("Abrir a nota").triggered.connect(lambda: self.notes.open_note(self.note))
        m.exec(self.mapToGlobal(pos))


class NotesManager(QWidget):
    """Painel com todas as notas desenhadas, para gerenciar."""

    def __init__(self, notes, open_tab):
        super().__init__()
        self.notes, self.open_tab = notes, open_tab
        self.setWindowTitle("Notas - " + APP)
        self.setWindowIcon(make_icon())
        self.resize(760, 560)
        self.setStyleSheet(
            "#card { background:#161b22; border:1px solid #30363d; border-radius:10px; }"
            "#card:hover { border-color:#58a6ff; }"
            "#cardinfo { color:#8b949e; font-size:8pt; background:transparent; }"
            "QCheckBox { background:transparent; }"
            "#mhead { background:#010409; border-bottom:1px solid #30363d; }"
            "#mtitle { font-size:15pt; font-weight:600; background:transparent; }"
            "#mcount { color:#8b949e; background:transparent; }"
            "QLineEdit { background:#0d1117; border:1px solid #30363d; border-radius:6px; padding:5px 8px; }"
            "QLineEdit:focus { border-color:#1f6feb; }"
            "#primary { background:#238636; color:white; border-radius:6px; padding:5px 12px; }"
            "#primary:hover { background:#2ea043; }"
            "#plain { background:#21262d; border:1px solid #30363d; border-radius:6px; padding:5px 12px; }"
            "#plain:hover { background:#30363d; }"
            "QScrollArea { border:0; background:#0d1117; }"
            "#empty { color:#8b949e; font-size:11pt; background:transparent; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        head = QWidget()
        head.setObjectName("mhead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 12, 16, 12)
        title = QLabel("Minhas notas")
        title.setObjectName("mtitle")
        hl.addWidget(title)
        self.count = QLabel()
        self.count.setObjectName("mcount")
        hl.addWidget(self.count)
        hl.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Procurar nas notas...")
        self.search.setFixedWidth(200)
        self.search.textChanged.connect(self.rebuild)
        hl.addWidget(self.search)
        self.toggle = QToolButton()
        self.toggle.setObjectName("plain")
        self.toggle.clicked.connect(lambda: (self.notes.toggle_all(), self.rebuild()))
        hl.addWidget(self.toggle)
        new = QToolButton()
        new.setObjectName("primary")
        new.setText("+ Nova nota")
        new.clicked.connect(lambda: self.notes.add())
        hl.addWidget(new)
        lay.addWidget(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(16, 16, 16, 16)
        self.grid.setSpacing(14)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll, 1)

        self.later = QTimer(self)
        self.later.setSingleShot(True)
        self.later.setInterval(300)
        self.later.timeout.connect(self.rebuild)
        notes.listChanged.connect(lambda: self.isVisible() and self.later.start())
        self.cols = 0

    def showEvent(self, e):
        super().showEvent(e)
        self.rebuild()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.isVisible() and self._cols() != self.cols:
            self.rebuild()

    def _cols(self):
        return max(1, (self.scroll.viewport().width() - 32 + 14) // (212 + 14))

    def rebuild(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        q = self.search.text().strip().lower()
        items = sorted(self.notes.items, key=lambda n: n.updated, reverse=True)
        shown = [n for n in items if q in n.edit.toPlainText().lower()]
        self.cols = self._cols()
        for i, n in enumerate(shown):
            self.grid.addWidget(NoteCard(self.notes, n, self.open_tab), i // self.cols, i % self.cols)
        if not shown:
            msg = QLabel("Nenhuma nota encontrada." if q else "Você ainda não tem notas. Clique em + Nova nota.")
            msg.setObjectName("empty")
            self.grid.addWidget(msg, 0, 0)
        total = len(self.notes.items)
        on = sum(1 for n in self.notes.items if n.isVisible())
        self.count.setText(f"{total} nota{'s' if total != 1 else ''} · {on} na área de trabalho")
        self.toggle.setText("Ocultar todas" if self.notes.any_visible() else "Mostrar todas")


class FolderPanel(QWidget):
    """Pasta ao lado: árvore de arquivos e pastas."""
    openFile = Signal(str)
    closeRequested = Signal()
    EXT = ["*.md", "*.markdown", "*.txt", "*.csv", "*.tsv", "*.cfg", "*.ini", "*.conf", "*.json",
           "*.xml", "*.yaml", "*.yml", "*.toml", "*.log", "*.py", "*.js", "*.css", "*.html", "*.sql",
           "*.ps1", "*.bat", "*.cmd", "*.sh"]

    def __init__(self):
        super().__init__()
        self.setObjectName("folder")
        self.setMinimumWidth(150)
        self.root = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QWidget()
        head.setObjectName("fhead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(12, 6, 4, 6)
        self.title = QLabel("Pasta")
        self.title.setObjectName("ftitle")
        hl.addWidget(self.title, 1)
        x = QToolButton()
        x.setText("✕")
        x.setToolTip("Fechar a pasta")
        x.clicked.connect(self.closeRequested)
        hl.addWidget(x)
        lay.addWidget(head)
        self.model = QFileSystemModel(self)
        self.model.setNameFilters(self.EXT)
        self.model.setNameFilterDisables(False)       # esconde os arquivos de outros tipos
        self.model.setReadOnly(True)
        self.tree = QTreeView()
        self.tree.setStyle(QStyleFactory.create("Fusion"))
        pal = QPalette()
        for role, color in ((QPalette.Base, "#0d1117"), (QPalette.Window, "#0d1117"),
                            (QPalette.Text, "#e6edf3"), (QPalette.WindowText, "#e6edf3"),
                            (QPalette.Highlight, "#1f3a5f"), (QPalette.HighlightedText, "#ffffff"),
                            (QPalette.Button, "#161b22"), (QPalette.ButtonText, "#e6edf3")):
            pal.setColor(role, QColor(color))
        self.tree.setPalette(pal)
        self.tree.setModel(self.model)
        for col in (1, 2, 3):
            self.tree.hideColumn(col)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tree.activated.connect(self._activated)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)

    def set_root(self, path):
        self.root = str(path)
        self.tree.setRootIndex(self.model.setRootPath(self.root))
        self.title.setText(Path(self.root).name or self.root)
        self.title.setToolTip(self.root)

    def _activated(self, idx):
        if not self.model.isDir(idx):                  # pasta: o clique duplo já abre e fecha sozinho
            self.openFile.emit(self.model.filePath(idx))

    def _menu(self, pos):
        idx = self.tree.indexAt(pos)
        path = self.model.filePath(idx) if idx.isValid() else self.root
        m = QMenu(self)
        if idx.isValid() and not self.model.isDir(idx):
            m.addAction("Abrir").triggered.connect(lambda: self.openFile.emit(path))
        m.addAction("Mostrar no Explorador").triggered.connect(lambda: self.reveal(path))
        m.addSeparator()
        m.addAction("Atualizar").triggered.connect(lambda: self.set_root(self.root))
        m.addAction("Fechar a pasta").triggered.connect(self.closeRequested.emit)
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def reveal(self, path):
        try:
            if Path(path).is_dir():
                os.startfile(path)
            else:
                subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        except OSError:
            pass


class Main(QMainWindow):
    def __init__(self, files):
        super().__init__()
        self.setWindowTitle(APP)
        self.resize(1000, 650)
        self.zoom = 100
        self.wrap_on = True
        self.last_find = ""
        self.setAcceptDrops(True)

        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setMouseTracking(True)
        self.edge = 6
        self.layout().setContentsMargins(self.edge, self.edge, self.edge, self.edge)

        self.tabs = Tabs()
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _: self.refresh())
        self.mbar = QMenuBar()
        self.titlebar = TitleBar(self, self.tabs)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        tl.addWidget(self.titlebar)
        tl.addWidget(self.mbar)
        self.setMenuWidget(top)
        self.folder = FolderPanel()
        self.folder.hide()
        self.folder.openFile.connect(lambda f: self.open_path(f))
        self.folder.closeRequested.connect(lambda: self.show_folder(False))
        self.hsplit = QSplitter()
        self.hsplit.addWidget(self.folder)
        self.hsplit.addWidget(self.tabs.stack)
        self.hsplit.setStretchFactor(1, 1)
        self.hsplit.setCollapsible(1, False)
        self.hsplit.splitterMoved.connect(
            lambda *_: self.folder.isVisible() and cfg_set(folder_w=self.hsplit.sizes()[0]))
        self.setCentralWidget(self.hsplit)

        sb = self.statusBar()
        self.l_pos, self.l_cnt, self.l_kind = QLabel(), QLabel(), QLabel()
        self.l_zoom, self.l_eol, self.l_enc = QLabel("100%"), QLabel(), QLabel()
        sb.addWidget(self.l_pos)
        sb.addWidget(self.l_cnt)
        sb.addWidget(self.l_kind, 1)
        for w in (self.l_zoom, self.l_eol, self.l_enc):
            sb.addPermanentWidget(w)

        self.quitting = False
        self.notes = Notes()
        self.notes.editRequested.connect(self.note_to_tab)
        self.manager = None
        self.notes.listChanged.connect(self._check_idle)
        self._tray()
        self._menus()
        for f in files:
            self.open_path(f)
        if not self.tabs.count():
            self.new_doc("text")
        self.restore_folder()

    # ---------- janela sem moldura: redimensionar pelas bordas
    def edges_at(self, pos):
        e, m = Qt.Edges(), self.edge
        if self.isMaximized():
            return e
        if pos.x() < m:
            e |= Qt.LeftEdge
        if pos.x() > self.width() - m:
            e |= Qt.RightEdge
        if pos.y() < m:
            e |= Qt.TopEdge
        if pos.y() > self.height() - m:
            e |= Qt.BottomEdge
        return e

    def mouseMoveEvent(self, ev):
        e = self.edges_at(ev.position().toPoint())
        L, R, T, B = Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge
        if e in (L | T, R | B):
            self.setCursor(Qt.SizeFDiagCursor)
        elif e in (R | T, L | B):
            self.setCursor(Qt.SizeBDiagCursor)
        elif e in (L, R):
            self.setCursor(Qt.SizeHorCursor)
        elif e in (T, B):
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, ev):
        e = self.edges_at(ev.position().toPoint())
        if e and ev.button() == Qt.LeftButton and self.windowHandle():
            self.windowHandle().startSystemResize(e)

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() == QEvent.WindowStateChange and hasattr(self, "titlebar"):
            m = 0 if self.isMaximized() else self.edge
            self.layout().setContentsMargins(m, m, m, m)
            self.titlebar.sync()

    # ---------- notas adesivas e ícone na bandeja
    def _tray(self):
        # ao ligar o PC a bandeja pode ainda não existir: cria o ícone e tenta mostrar até ela aparecer
        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip(APP)
        menu = QMenu()
        self.act(menu, "Abrir o Rabisco Notas", self.restore)
        self.act(menu, "Nova nota adesiva", lambda: self.notes.add())
        self.tray_toggle = self.act(menu, "Ocultar notas", self.notes.toggle_all)
        self.act(menu, "Gerenciar notas...", self.show_manager)
        menu.aboutToShow.connect(lambda: self.tray_toggle.setText(
            "Ocultar notas" if self.notes.any_visible() else "Mostrar notas"))
        menu.addSeparator()
        self.act(menu, "Sair", self.quit_all)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self.restore() if r == QSystemTrayIcon.Trigger else None)
        self.tray_tries = 0
        self.tray_timer = QTimer(self)
        self.tray_timer.setInterval(2000)
        self.tray_timer.timeout.connect(self._show_tray)
        self._show_tray()

    def _show_tray(self):
        if bg_mode() == "never":                  # modo "nunca": sem ícone perto do relógio
            self.tray.hide()
            self.tray_timer.stop()
            return
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
            if self.tray.isVisible():
                self.tray_timer.stop()
                return
        self.tray_tries += 1
        if self.tray_tries > 150:          # desiste depois de ~5 minutos
            self.tray_timer.stop()
        elif not self.tray_timer.isActive():
            self.tray_timer.start()

    # ---------- segundo plano (ícone perto do relógio)
    def stay_in_background(self):
        m = bg_mode()
        return m == "always" or (m == "notes" and bool(self.notes.items))

    def _check_idle(self):
        """Em segundo plano sem motivo (modo "só com notas" e a última nota sumiu): encerra."""
        if self.quitting or self.isVisible() or self.stay_in_background():
            return
        if self.manager is not None and self.manager.isVisible():
            return
        self.quit_all()

    def set_bg_mode(self, mode):
        cfg_set(background=mode)
        sync_autostart(mode)
        for k, a in self.bg_acts.items():
            a.setChecked(k == mode)
        self.tray_tries = 0
        self._show_tray()
        self.statusBar().showMessage({
            "never": "Sem segundo plano: ao fechar o Rabisco, as notas e o ícone saem",
            "notes": "Segundo plano só enquanto houver notas adesivas",
            "always": "Sempre em segundo plano: só fecha em Sair (botão direito no ícone)"}[mode], 6000)
        self._check_idle()

    # ---------- pasta ao lado
    def restore_folder(self):
        p = cfg_get("folder")
        if p and Path(p).is_dir():
            self.folder.set_root(p)
            if cfg_get("folder_on", False):
                self.show_folder(True)

    def show_folder(self, on):
        self.folder.setVisible(on)
        if on:
            self.hsplit.setSizes([int(cfg_get("folder_w", 240)), max(400, self.width() - 240)])
        cfg_set(folder_on=bool(on))

    def open_folder(self):
        p = QFileDialog.getExistingDirectory(self, "Abrir pasta", self.folder.root or "")
        if p:
            self.folder.set_root(p)
            cfg_set(folder=p)
            self.show_folder(True)

    def toggle_folder(self):
        if self.folder.isVisible():
            self.show_folder(False)
        elif self.folder.root:
            self.show_folder(True)
        else:
            self.open_folder()

    # ---------- linhas, números, mudanças
    def line_op(self, name, *args):
        d = self.cur()
        if d is None or d.stack.currentIndex() != 0 or d.visual_on:
            return
        ed = d.editor
        res = getattr(ed, name)(*args)
        if name == "toggle_comment" and res is False:
            self.statusBar().showMessage("Este tipo de arquivo não tem comentário", 3000)
        ed.setFocus()

    def trim_spaces(self):
        d = self.cur()
        if d is None or d.stack.currentIndex() != 0 or d.visual_on:
            return
        n = d.editor.trim_trailing()
        self.statusBar().showMessage(f"Espaços tirados em {n} linha{'s' if n != 1 else ''}" if n
                                     else "Nenhuma linha com espaço sobrando", 3000)

    def toggle_lines(self):
        PREFS["lines"] = self.lines_act.isChecked()
        cfg_set(lines=PREFS["lines"])
        for i in range(self.tabs.count()):
            self.tabs.widget(i).update_lang()

    def toggle_autoclose(self):
        PREFS["autoclose"] = self.autoclose_act.isChecked()
        cfg_set(autoclose=PREFS["autoclose"])
        for i in range(self.tabs.count()):
            self.tabs.widget(i).update_lang()

    def toggle_diff(self):
        d = self.cur()
        if d is None:
            return
        if not d.can_diff():
            self.statusBar().showMessage("Mudanças não salvas: só em texto (não em nota, modo visual ou tabela)", 4000)
            return
        d.set_diff(not d.diff_on)

    def text_to_note(self):
        d = self.cur()
        if d is None or d.stack.currentIndex() == 1:
            QMessageBox.information(self, APP, "Abra um texto para transformar em nota.")
            return
        ed = d.active()
        c = ed.textCursor()
        text = c.selection().toPlainText() if c.hasSelection() else ed.toPlainText()
        text = text.replace("\u2029", "\n").replace("\ufffc", "").strip("\n")
        if not text.strip():
            QMessageBox.information(self, APP, "Não há texto para transformar em nota.")
            return
        note = self.notes.add({"text": text})
        # nota maior se o texto for longo
        lines = text.count("\n") + 1
        note.resize(220, min(360, max(170, 70 + lines * 20)))
        self.note_to_tab(note)          # já abre a nota numa aba para editar
        self.statusBar().showMessage("Nota criada na área de trabalho", 3000)

    def show_manager(self):
        if self.manager is None:
            self.manager = NotesManager(self.notes, self.note_to_tab)
        self.manager.showNormal()
        self.manager.raise_()
        self.manager.activateWindow()

    def note_to_tab(self, note):
        """Abre a nota numa aba. O que você muda na aba muda a própria nota (e o contrário)."""
        self.restore()
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).note is note:
                self.tabs.setCurrentIndex(i)
                return
        d = Doc("text")
        d.note = note
        d.editor.setPlainText(note.edit.toPlainText())
        d.apply_kind("text")
        busy = [False]

        def tab_to_note():
            if busy[0] or d.note is None:
                return
            if d.note not in self.notes.items:      # a nota foi apagada
                d.note = None
                d.dirty = True
                d.apply_kind("text")
                self.refresh(d)
                return
            busy[0] = True
            if d.note.edit.toPlainText() != d.editor.toPlainText():
                d.note.edit.setPlainText(d.editor.toPlainText())
            busy[0] = False
            d.dirty = False
            self.refresh(d)

        def note_to_tab_text():
            if busy[0] or d.note is not note:
                return
            busy[0] = True
            if d.editor.toPlainText() != note.edit.toPlainText():
                c = d.editor.textCursor().position()
                d.editor.setPlainText(note.edit.toPlainText())
                cur = d.editor.textCursor()
                cur.setPosition(min(c, len(d.editor.toPlainText())))
                d.editor.setTextCursor(cur)
            busy[0] = False
            d.dirty = False
            self.refresh(d)
        d.editor.textChanged.connect(tab_to_note)
        note.edit.textChanged.connect(note_to_tab_text)
        self.add_doc(d)
        d.dirty = False
        self.refresh(d)

    def restore(self):
        if not self.tabs.count():
            self.new_doc("text")
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_all(self):
        self.quitting = True
        if self.manager is not None:
            self.manager.close()
        self.close()

    # ---------- menus
    def act(self, menu, text, fn, key=None):
        a = QAction(text, self)
        if key:
            a.setShortcut(QKeySequence(key))
        a.triggered.connect(lambda *_: fn())
        menu.addAction(a)
        return a

    def _menus(self):
        mb = self.mbar
        m = mb.addMenu("Arquivo")
        self.act(m, "Novo", lambda: self.new_doc("text"), "Ctrl+N")
        self.act(m, "Novo Markdown", lambda: self.new_doc("md"), "Ctrl+Shift+N")
        self.act(m, "Nova tabela CSV", lambda: self.new_doc("csv"), "Ctrl+Alt+N")
        self.act(m, "Abrir...", self.open_dialog, "Ctrl+O")
        self.act(m, "Abrir pasta...", self.open_folder, "Ctrl+Shift+O")
        m.addSeparator()
        self.act(m, "Salvar", lambda: self.save_doc(self.cur()), "Ctrl+S")
        self.act(m, "Salvar como...", lambda: self.save_as(self.cur()), "Ctrl+Shift+S")
        m.addSeparator()
        self.act(m, "Fechar aba", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W")
        m.addSeparator()
        sub = m.addMenu("Segundo plano e Windows")
        grp = QActionGroup(self)
        grp.setExclusive(True)
        self.bg_acts = {}
        for key, label in (("never", "Nunca (não abre com o Windows nem fica perto do relógio)"),
                           ("notes", "Só quando houver notas adesivas"),
                           ("always", "Sempre em segundo plano (só fecha em Sair)")):
            a = QAction(label, self)
            a.setCheckable(True)
            a.setChecked(bg_mode() == key)
            grp.addAction(a)
            sub.addAction(a)
            a.triggered.connect(lambda _=False, k=key: self.set_bg_mode(k))
            self.bg_acts[key] = a
        m.addSeparator()
        self.act(m, "Sair", self.quit_all)

        m = mb.addMenu("Notas adesivas")
        self.act(m, "Nova nota adesiva", lambda: self.notes.add(), "Ctrl+Alt+S")
        self.act(m, "Transformar este texto em nota", self.text_to_note, "Ctrl+Alt+T")
        m.addSeparator()
        self.act(m, "Gerenciar notas...", self.show_manager, "Ctrl+Alt+G")
        self.menu_toggle = self.act(m, "Ocultar todas", self.notes.toggle_all, "Ctrl+Alt+H")
        m.aboutToShow.connect(lambda: self.menu_toggle.setText(
            "Ocultar todas" if self.notes.any_visible() else "Mostrar todas"))

        m = mb.addMenu("Editar")
        for t, k, s in (("Desfazer", "undo", "Ctrl+Z"), ("Refazer", "redo", "Ctrl+Y"),
                        ("Recortar", "cut", "Ctrl+X"), ("Copiar", "copy", "Ctrl+C"),
                        ("Colar", "paste", "Ctrl+V"), ("Selecionar tudo", "selectAll", "Ctrl+A")):
            self.act(m, t, lambda k=k: self.edit_cmd(k), s)
        m.addSeparator()
        self.act(m, "Localizar...", self.find, "Ctrl+F")
        self.act(m, "Localizar próximo", lambda: self.find_next(), "F3")
        self.act(m, "Inserir data e hora", self.insert_date, "F5")
        self.act(m, "Transformar em nota adesiva", self.text_to_note, "Ctrl+Alt+T")
        self.act(m, "Inserir imagem...", lambda: self.cur().pick_image(), "Ctrl+Shift+I")
        m.addSeparator()
        sub = m.addMenu("Linha")
        for label, name, args, key in (
                ("Apagar linha", "delete_line", (), "Ctrl+Shift+K"),
                ("Mover linha para cima", "move_lines", (-1,), "Alt+Up"),
                ("Mover linha para baixo", "move_lines", (1,), "Alt+Down"),
                ("Duplicar linha para cima", "copy_lines", (-1,), "Shift+Alt+Up"),
                ("Duplicar linha para baixo", "copy_lines", (1,), "Shift+Alt+Down"),
                ("Inserir linha abaixo", "insert_line", (True,), "Ctrl+Return"),
                ("Inserir linha acima", "insert_line", (False,), "Ctrl+Shift+Return"),
                ("Selecionar linha", "select_line", (), "Ctrl+L"),
                ("Comentar ou descomentar", "toggle_comment", (), "Ctrl+/"),
                ("Aumentar recuo", "indent_lines", (False,), "Ctrl+]"),
                ("Diminuir recuo", "indent_lines", (True,), "Ctrl+["),
                ("Ir para o parêntese par", "jump_bracket", (), "Ctrl+Shift+\\")):
            self.act(sub, label, lambda n=name, a=args: self.line_op(n, *a), key)
        self.act(m, "Tirar espaços sobrando no fim das linhas", self.trim_spaces)
        self.autoclose_act = self.act(m, "Fechar parênteses e aspas sozinho", self.toggle_autoclose)
        self.autoclose_act.setCheckable(True)
        self.autoclose_act.setChecked(PREFS["autoclose"])

        m = mb.addMenu("Exibir")
        self.act(m, "Visualizar Markdown", self.toggle_preview, "Ctrl+Shift+P")
        self.act(m, "Modo visual (imagens no texto)", self.toggle_visual, "Ctrl+Shift+E")
        self.act(m, "Alternar tabela / texto (CSV)", self.toggle_table, "Ctrl+Shift+T")
        self.wrap_act = self.act(m, "Quebra de linha", self.toggle_wrap)
        self.wrap_act.setCheckable(True)
        self.wrap_act.setChecked(True)
        self.remote_act = self.act(m, "Imagens da internet", self.toggle_remote)
        self.remote_act.setCheckable(True)
        self.remote_act.setChecked(True)
        self.lines_act = self.act(m, "Números de linha", self.toggle_lines)
        self.lines_act.setCheckable(True)
        self.lines_act.setChecked(PREFS["lines"])
        self.act(m, "Mudanças não salvas", self.toggle_diff, "Ctrl+Alt+D")
        self.act(m, "Pasta ao lado", self.toggle_folder, "Ctrl+Alt+B")
        m.addSeparator()
        self.act(m, "Aumentar zoom", lambda: self.zoom_by(1), "Ctrl++")
        self.act(m, "Aumentar zoom ", lambda: self.zoom_by(1), "Ctrl+=")
        self.act(m, "Diminuir zoom", lambda: self.zoom_by(-1), "Ctrl+-")
        self.act(m, "Zoom padrão", lambda: self.zoom_by(0), "Ctrl+0")

    # ---------- abas
    def cur(self):
        return self.tabs.currentWidget()

    def add_doc(self, d):
        d.changed.connect(lambda d=d: self.refresh(d))
        d.request_save = self.save_as
        d.filesDropped.connect(lambda fs: [self.open_path(f) for f in fs])
        d.zoomed.connect(self.zoom_by)
        d.set_font_pt(self.pt())
        d.editor.setLineWrapMode(QPlainTextEdit.WidgetWidth if self.wrap_on else QPlainTextEdit.NoWrap)
        i = self.tabs.addTab(d, d.name())
        self.tabs.setCurrentIndex(i)
        self.refresh(d)

    def new_doc(self, kind):
        d = Doc(kind)
        if kind == "csv":
            d.fill_table([["Coluna 1", "Coluna 2", "Coluna 3"]] + [["", "", ""]] * 5)
            d.stack.setCurrentIndex(1)
            d.table_mode = True
            d.tbl_btn.setChecked(True)
            d.apply_kind("csv")
        if kind == "md":
            d.set_preview(True)
        self.add_doc(d)
        d.dirty = False
        self.refresh(d)

    def open_dialog(self):
        fs, _ = QFileDialog.getOpenFileNames(
            self, "Abrir", "",
            "Suportados (*.txt *.md *.markdown *.csv *.tsv *.cfg *.ini *.conf *.json *.xml *.yaml *.yml *.toml *.log "
            "*.py *.js *.css *.html *.sql *.ps1 *.bat *.sh);;Todos (*.*)")
        for f in fs:
            self.open_path(f)

    def open_path(self, f):
        f = str(Path(f))
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).path == f:
                self.tabs.setCurrentIndex(i)
                return
        d = Doc()
        try:
            d.load(f)
        except OSError as e:
            QMessageBox.warning(self, APP, f"Não deu para abrir:\n{e}")
            return
        # troca a aba vazia e sem uso
        if self.tabs.count() == 1:
            first = self.tabs.widget(0)
            if not first.path and not first.dirty and not first.active().toPlainText():
                self.tabs.removeTab(0)
        self.add_doc(d)

    def maybe_save(self, d):
        if d.note is not None or not d.dirty:
            return True
        self.tabs.setCurrentWidget(d)
        r = QMessageBox.question(self, APP, f"Salvar alterações em {d.name()}?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_doc(d)
        return r == QMessageBox.Discard

    def close_tab(self, i):
        d = self.tabs.widget(i)
        if not self.maybe_save(d):
            return
        self.tabs.removeTab(i)
        d.deleteLater()
        if not self.tabs.count():
            self.new_doc("text")

    def closeEvent(self, e):
        for i in range(self.tabs.count()):
            if not self.maybe_save(self.tabs.widget(i)):
                self.quitting = False
                e.ignore()
                return
        self.notes.save()
        if self.quitting or not self.stay_in_background():
            e.accept()
            QApplication.quit()
            return
        if not self.tray.isVisible():          # o ícone ainda não apareceu: continua tentando
            self.tray_tries = 0
            self._show_tray()
        # modo de segundo plano pede para ficar: o Rabisco fica perto do relógio
        while self.tabs.count():
            w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            w.deleteLater()
        e.ignore()
        self.hide()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.open_path(u.toLocalFile())

    # ---------- salvar
    def save_doc(self, d):
        if d.note is not None:
            self.statusBar().showMessage("A nota se salva sozinha", 2500)
            return True
        return d.save(d.path) if d.path else self.save_as(d)

    def save_as(self, d):
        flt = "Texto (*.txt);;Markdown (*.md);;CSV (*.csv);;Configuração (*.cfg *.ini);;Todos (*.*)"
        sel = {"md": "Markdown (*.md)", "csv": "CSV (*.csv)"}.get(d.kind, "Texto (*.txt)")
        if d.kind == "text" and d.visual_on:
            sel = "Markdown (*.md)"     # texto com formatação só se guarda em .md
        start = d.path or d.name()
        f, used = QFileDialog.getSaveFileName(self, "Salvar como", start, flt, sel)
        if not f:
            return False
        if not Path(f).suffix:
            m = re.search(r"\*(\.\w+)", used)
            if m and "Todos" not in used:
                f += m.group(1)
        return d.save(f)

    # ---------- comandos
    def edit_cmd(self, name):
        d = self.cur()
        w = QApplication.focusWidget()
        if d.stack.currentIndex() == 1 and name == "selectAll":
            d.table.selectAll()
            return
        tgt = w if hasattr(w, name) else d.active()
        getattr(tgt, name)()

    def find(self):
        t, ok = QInputDialog.getText(self, "Localizar", "Procurar por:", text=self.last_find)
        if ok and t:
            self.last_find = t
            self.find_next()

    def find_next(self):
        d = self.cur()
        if not self.last_find or d.stack.currentIndex() == 1:
            return
        ed = d.active()
        if not ed.find(self.last_find):
            c = ed.textCursor()
            c.movePosition(QTextCursor.Start)
            ed.setTextCursor(c)
            if not ed.find(self.last_find):
                self.statusBar().showMessage("Não encontrado", 2500)

    def insert_date(self):
        self.cur().active().textCursor().insertText(datetime.now().strftime("%H:%M %d/%m/%Y"))

    def toggle_preview(self):
        d = self.cur()
        if d.kind == "md" or d.note is not None:
            d.set_preview(not d.preview_on)
        else:
            self.statusBar().showMessage(
                "Visualizar existe em arquivos .md e nas notas adesivas (📄 no painel de notas)", 4000)

    def toggle_visual(self):
        d = self.cur()
        if d.kind == "md":
            d.set_visual(not d.visual_on)

    def toggle_table(self):
        d = self.cur()
        if d.kind == "csv":
            d.set_table_mode(not d.table_mode)

    def toggle_remote(self):
        global ALLOW_REMOTE
        ALLOW_REMOTE = self.remote_act.isChecked()
        d = self.cur()
        if d:
            d.render()

    def toggle_wrap(self):
        self.wrap_on = self.wrap_act.isChecked()
        for i in range(self.tabs.count()):
            d = self.tabs.widget(i)
            d.editor.setLineWrapMode(QPlainTextEdit.WidgetWidth if self.wrap_on else QPlainTextEdit.NoWrap)
            d.visual.setLineWrapMode(QTextEdit.WidgetWidth if self.wrap_on else QTextEdit.NoWrap)

    def pt(self):
        return max(6, round(BASE_PT * self.zoom / 100))

    def zoom_by(self, step):
        self.zoom = 100 if step == 0 else min(500, max(40, self.zoom + 10 * step))
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_font_pt(self.pt())
        self.l_zoom.setText(f"{self.zoom}%")

    # ---------- status
    def refresh(self, d=None):
        d = d or self.cur()
        if d is None:
            return
        i = self.tabs.indexOf(d)
        if i >= 0:
            self.tabs.setTabText(i, d.name() + (" ●" if d.dirty else ""))
            self.tabs.setTabToolTip(i, d.path or "")
        if d is not self.cur():
            return
        self.setWindowTitle(f"{'● ' if d.dirty else ''}{d.name()} - {APP}")
        ln, col = d.position()
        self.l_pos.setText(f"Ln {ln}, Col {col}")
        if d.stack.currentIndex() == 1:
            ns = len(d.table.selectedIndexes())
            extra = f" · {ns} células selecionadas" if ns > 1 else ""
            self.l_cnt.setText(f"{d.table.rowCount()} linhas × {d.table.columnCount()} colunas{extra}")
        else:
            ed = d.active()
            n = ed.document().characterCount() - 1
            cu = ed.textCursor()
            s = cu.selectionEnd() - cu.selectionStart()
            tot = f"{n} caractere{'s' if n != 1 else ''}"
            self.l_cnt.setText(f"{s} de {tot} selecionados" if s else tot)
        self.l_kind.setText({"md": "Markdown", "csv": "CSV"}.get(
            d.kind, "Nota adesiva" if d.note is not None else
            "Formatado" if d.visual_on else "Texto sem formatação"))
        self.l_eol.setText("Windows (CRLF)" if d.eol == "\r\n" else "Unix (LF)")
        self.l_enc.setText({"utf-8-sig": "UTF-8 com BOM", "cp1252": "ANSI"}.get(d.enc, "UTF-8"))
        self.l_zoom.setText(f"{self.zoom}%")


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("carlos.rabisco")
        except Exception:
            pass
    only_notes = "--so-notas" in sys.argv
    sys.argv = [a for a in sys.argv if a != "--so-notas"]
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    sock = QLocalSocket()
    for _ in range(3):                       # o Rabisco aberto pode estar ocupado: tenta de novo
        sock.connectToServer(SINGLE)
        if sock.waitForConnected(1200):
            break
        sock.abort()
    if sock.state() == QLocalSocket.ConnectedState:
        sock.write(json.dumps({"files": sys.argv[1:], "only_notes": only_notes}).encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(800)
        sock.disconnectFromServer()
        return
    app.setApplicationName(APP)
    app.setStyleSheet(QSS)
    app.setWindowIcon(make_icon())
    mode = bg_mode()
    if only_notes and (mode == "never" or (mode == "notes" and not notes_on_disk())):
        return              # nada para mostrar ao ligar o PC: nem abre
    w = Main(sys.argv[1:])
    QLocalServer.removeServer(SINGLE)
    server = QLocalServer()
    server.listen(SINGLE)

    def incoming():
        c = server.nextPendingConnection()
        if c is None:
            return
        c.waitForReadyRead(800)
        try:
            msg = json.loads(bytes(c.readAll()).decode("utf-8"))
        except ValueError:
            msg = {}
        c.disconnectFromServer()
        if not msg.get("only_notes"):
            for f in msg.get("files", []):
                w.open_path(f)
            w.restore()
    server.newConnection.connect(incoming)
    w._server = server
    if only_notes:
        w.hide()          # ao ligar o PC: só as notas e o ícone perto do relógio
    else:
        w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
