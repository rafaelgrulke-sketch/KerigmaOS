#!/usr/bin/env python3
# ==============================================================================
# KERIGMA WIKIPÉDIA - GERENCIADOR E DOWNLOADER OFFLINE (KIWIX)
# Localização no GitHub: apps/kerigma-wikipedia/kerigma-wikipedia.py
# ==============================================================================
import sys
import os
import re
import time
import shutil
import subprocess
import requests

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFrame, QProgressBar, QMessageBox, QFileDialog,
    QAction, QScrollArea
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QRectF, QPointF
from PyQt5.QtGui import (
    QIcon, QPixmap, QPainter, QColor, QLinearGradient,
    QPen, QPainterPath, QKeySequence
)

KIWIX_INDEX_URL = "https://download.kiwix.org/zim/wikipedia/"
WIKI_DIRS = [
    os.path.expanduser("~/Wikipedia"),
    "/opt/kerigma/wikipedia",
]
SAVE_DIR = os.path.expanduser("~/Wikipedia")
ICON_PNG_PATH = "/usr/share/icons/kerigma-wikipedia-icon.png"

EDITIONS = [
    {
        "key": "mini",
        "title": "Wikipédia PT-BR — Mini",
        "badge": "Mais leve",
        "fallback_size": "~1,6 GB",
        "desc": "Contém a introdução e o resumo principal de todos os artigos em português. Ideal para SSDs com pouco espaço."
    },
    {
        "key": "nopic",
        "title": "Wikipédia PT-BR — Completa (Sem Imagens)",
        "badge": "Recomendado",
        "fallback_size": "~6,6 GB",
        "desc": "Todos os artigos completos em texto, sem fotos. Melhor equilíbrio entre conteúdo enciclopédico e espaço no disco."
    },
    {
        "key": "maxi",
        "title": "Wikipédia PT-BR — Completa (Com Imagens)",
        "badge": "Completa",
        "fallback_size": "~19 GB",
        "desc": "A enciclopédia inteira em português incluindo textos e imagens. Requer mais espaço livre e tempo de download."
    },
]


# ------------------------------------------------------------------------------
# UTILITÁRIOS (DESCOBERTA DE .ZIM, LAUNCHER KIWIX E ÍCONE)
# ------------------------------------------------------------------------------
def find_installed_zims():
    found = []
    seen = set()
    for folder in WIKI_DIRS:
        if not os.path.isdir(folder):
            continue
        for entry in sorted(os.listdir(folder)):
            if entry.endswith(".zim"):
                full = os.path.join(folder, entry)
                if os.path.isfile(full) and full not in seen:
                    seen.add(full)
                    found.append(full)
    return found


def format_bytes(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}" if unit in ("GB", "TB") else f"{num_bytes:.0f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} PB"


def launch_kiwix_with_zim(zim_path: str) -> bool:
    kiwix_desktop = shutil.which("kiwix-desktop")
    if kiwix_desktop:
        subprocess.Popen(
            [kiwix_desktop, zim_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )
        return True

    kiwix_serve = shutil.which("kiwix-serve")
    if kiwix_serve:
        subprocess.run(["pkill", "-x", "kiwix-serve"], stderr=subprocess.DEVNULL)
        subprocess.Popen(
            [kiwix_serve, "--port=8090", zim_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )
        time.sleep(1.0)
        subprocess.Popen(
            ["xdg-open", "http://127.0.0.1:8090"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )
        return True
    return False


def draw_wiki_pixmap(size: int = 64) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    s = float(size)
    rect = QRectF(1.0, 1.0, s - 2.0, s - 2.0)
    grad = QLinearGradient(0.0, 0.0, s, s)
    grad.setColorAt(0.0, QColor("#1d4ed8"))
    grad.setColorAt(0.55, QColor("#0f2b46"))
    grad.setColorAt(1.0, QColor("#07131f"))

    path = QPainterPath()
    path.addRoundedRect(rect, s * 0.23, s * 0.23)
    p.fillPath(path, grad)

    p.setPen(QPen(QColor(147, 197, 253, 120), max(1.0, s * 0.025)))
    p.drawPath(path)

    # Símbolo estilizado de livro / W
    pen = QPen(QColor("#ffffff"), max(2.0, s * 0.062), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.drawLine(QPointF(s * 0.22, s * 0.31), QPointF(s * 0.34, s * 0.69))
    p.drawLine(QPointF(s * 0.34, s * 0.69), QPointF(s * 0.50, s * 0.42))
    p.drawLine(QPointF(s * 0.50, s * 0.42), QPointF(s * 0.66, s * 0.69))
    p.drawLine(QPointF(s * 0.66, s * 0.69), QPointF(s * 0.78, s * 0.31))

    p.end()
    return pm


def load_wiki_pixmap(size: int = 64) -> QPixmap:
    if os.path.exists(ICON_PNG_PATH):
        pm = QPixmap(ICON_PNG_PATH)
        if not pm.isNull():
            return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return draw_wiki_pixmap(size)


# ------------------------------------------------------------------------------
# WORKERS: BUSCA DINÂMICA NO CATÁLOGO OFICIAL E DOWNLOAD COM RETOMADA (.part)
# ------------------------------------------------------------------------------
class CatalogFetchWorker(QThread):
    loaded = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def run(self):
        try:
            resp = requests.get(KIWIX_INDEX_URL, timeout=15)
            if resp.status_code != 200:
                self.failed.emit(f"Servidor Kiwix retornou HTTP {resp.status_code}.")
                return

            result = {}
            for ed in EDITIONS:
                key = ed["key"]
                pattern = rf'href="(wikipedia_pt_all_{key}_\d{{4}}-\d{{2}}\.zim)"'
                matches = sorted(set(re.findall(pattern, resp.text)))
                if matches:
                    filename = matches[-1]
                    url = KIWIX_INDEX_URL + filename
                    size_bytes = 0
                    try:
                        head = requests.head(url, allow_redirects=True, timeout=8)
                        size_bytes = int(head.headers.get("Content-Length", "0"))
                    except Exception:
                        pass
                    result[key] = {
                        "filename": filename,
                        "url": url,
                        "size_bytes": size_bytes,
                    }

            if not result:
                self.failed.emit("Nenhum pacote em português encontrado no índice oficial do Kiwix.")
                return
            self.loaded.emit(result)
        except Exception as exc:
            self.failed.emit(f"Sem conexão com o catálogo oficial do Kiwix: {exc}")


class ZimDownloadWorker(QThread):
    progress = pyqtSignal(int, int, float)  # downloaded, total, bytes_per_sec
    finished_ok = pyqtSignal(str)
    paused = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, url: str, filename: str, dest_dir: str):
        super().__init__()
        self.url = url
        self.filename = filename
        self.dest_dir = dest_dir
        self._stop = False

    def request_stop(self):
        self._stop = True

    def run(self):
        os.makedirs(self.dest_dir, exist_ok=True)
        final_path = os.path.join(self.dest_dir, self.filename)
        part_path = final_path + ".part"

        existing_size = os.path.getsize(part_path) if os.path.exists(part_path) else 0
        headers = {}
        if existing_size > 0:
            headers["Range"] = f"bytes={existing_size}-"

        try:
            with requests.get(self.url, headers=headers, stream=True, allow_redirects=True, timeout=(15, 60)) as r:
                if r.status_code == 416:
                    # Arquivo já baixado completamente
                    if os.path.exists(part_path):
                        os.replace(part_path, final_path)
                    self.finished_ok.emit(final_path)
                    return

                if r.status_code not in (200, 206):
                    self.failed.emit(f"Erro ao baixar arquivo (HTTP {r.status_code}).")
                    return

                if r.status_code == 206:
                    mode = "ab"
                    downloaded = existing_size
                    total = existing_size + int(r.headers.get("Content-Length", "0"))
                else:
                    mode = "wb"
                    downloaded = 0
                    total = int(r.headers.get("Content-Length", "0"))

                start_time = time.monotonic()
                session_bytes = 0
                last_emit = 0.0

                with open(part_path, mode) as f:
                    for chunk in r.iter_content(chunk_size=1024 * 256):
                        if self._stop:
                            self.paused.emit(part_path)
                            return
                        if not chunk:
                            continue
                        f.write(chunk)
                        chunk_len = len(chunk)
                        downloaded += chunk_len
                        session_bytes += chunk_len

                        now = time.monotonic()
                        if now - last_emit >= 0.25:
                            elapsed = max(0.05, now - start_time)
                            self.progress.emit(downloaded, total, session_bytes / elapsed)
                            last_emit = now

                elapsed = max(0.05, time.monotonic() - start_time)
                self.progress.emit(downloaded, total, session_bytes / elapsed)

            os.replace(part_path, final_path)
            self.finished_ok.emit(final_path)
        except Exception as exc:
            self.failed.emit(f"Download interrompido: {exc}")


# ------------------------------------------------------------------------------
# JANELA PRINCIPAL DO GERENCIADOR KERIGMA WIKIPÉDIA
# ------------------------------------------------------------------------------
class KerigmaWikipediaWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Wikipédia Offline — Kerigma OS")
        self.setWindowIcon(QIcon(load_wiki_pixmap(128)))
        self.resize(860, 640)
        self.setMinimumSize(720, 520)

        self.catalog = {}
        self.download_worker = None
        self.edition_widgets = {}

        self._build_menubar()
        self._build_ui()
        self._apply_styles()
        self._refresh_installed_section()
        self._fetch_catalog()

    def _build_menubar(self):
        menubar = self.menuBar()
        menubar.setNativeMenuBar(True)

        app_menu = menubar.addMenu("Wikipédia")
        act_quit = QAction("Sair", self)
        act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        act_quit.triggered.connect(self.close)
        app_menu.addAction(act_quit)

        file_menu = menubar.addMenu("Arquivo")
        act_import = QAction("Importar arquivo .zim do computador...", self)
        act_import.setShortcut(QKeySequence("Ctrl+O"))
        act_import.triggered.connect(self._import_manual_zim)
        file_menu.addAction(act_import)

        act_folder = QAction("Abrir pasta ~/Wikipedia", self)
        act_folder.triggered.connect(self._open_wiki_folder)
        file_menu.addAction(act_folder)

        cat_menu = menubar.addMenu("Catálogo")
        act_refresh = QAction("Atualizar catálogo oficial Kiwix", self)
        act_refresh.setShortcut(QKeySequence("F5"))
        act_refresh.triggered.connect(self._fetch_catalog)
        cat_menu.addAction(act_refresh)

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(24, 20, 24, 20)
        main_layout.setSpacing(16)

        # Cabeçalho com Logo + Espaço Livre
        header = QHBoxLayout()
        header.setSpacing(14)

        logo = QLabel()
        logo.setPixmap(load_wiki_pixmap(48))
        logo.setFixedSize(48, 48)
        header.addWidget(logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        lbl_title = QLabel("Wikipédia Offline")
        lbl_title.setObjectName("MainTitle")
        lbl_sub = QLabel("Escolha qual edição da Wikipédia em português deseja baixar para usar 100% sem internet")
        lbl_sub.setObjectName("SubTitle")
        title_col.addWidget(lbl_title)
        title_col.addWidget(lbl_sub)
        header.addLayout(title_col, 1)

        self.disk_pill = QLabel()
        self.disk_pill.setObjectName("DiskPill")
        self._update_disk_label()
        header.addWidget(self.disk_pill)

        main_layout.addLayout(header)

        # Área rolável com Instalados + Opções de Download
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setObjectName("ScrollArea")

        content = QWidget()
        content.setObjectName("ScrollContent")
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 6, 0)
        self.content_layout.setSpacing(14)

        # Bloco de Arquivos já Instalados
        self.installed_frame = QFrame()
        self.installed_frame.setObjectName("InstalledFrame")
        self.installed_layout = QVBoxLayout(self.installed_frame)
        self.installed_layout.setContentsMargins(16, 14, 16, 14)
        self.installed_layout.setSpacing(8)
        self.content_layout.addWidget(self.installed_frame)

        # Cabeçalho do Catálogo
        cat_row = QHBoxLayout()
        cat_title = QLabel("Edições Disponíveis para Download (Kiwix Oficial)")
        cat_title.setObjectName("SectionLabel")
        cat_row.addWidget(cat_title)
        cat_row.addStretch(1)

        self.catalog_status = QLabel("Consultando servidor oficial...")
        self.catalog_status.setObjectName("SubTitle")
        cat_row.addWidget(self.catalog_status)

        btn_reload = QPushButton("↻")
        btn_reload.setObjectName("SecondaryBtn")
        btn_reload.setFixedSize(32, 28)
        btn_reload.setToolTip("Atualizar lista oficial do Kiwix")
        btn_reload.setCursor(Qt.PointingHandCursor)
        btn_reload.clicked.connect(self._fetch_catalog)
        cat_row.addWidget(btn_reload)

        self.content_layout.addLayout(cat_row)

        # Cards de escolha das 3 edições
        for ed in EDITIONS:
            card = QFrame()
            card.setObjectName("EditionCard")
            c_layout = QHBoxLayout(card)
            c_layout.setContentsMargins(18, 16, 18, 16)
            c_layout.setSpacing(16)

            info_col = QVBoxLayout()
            info_col.setSpacing(6)

            top_row = QHBoxLayout()
            top_row.setSpacing(8)
            t_lbl = QLabel(ed["title"])
            t_lbl.setObjectName("CardTitle")
            top_row.addWidget(t_lbl)

            badge = QLabel(ed["badge"])
            badge.setObjectName("BadgeRecommended" if ed["key"] == "nopic" else "BadgeNormal")
            top_row.addWidget(badge)
            top_row.addStretch(1)
            info_col.addLayout(top_row)

            d_lbl = QLabel(ed["desc"])
            d_lbl.setObjectName("CardDesc")
            d_lbl.setWordWrap(True)
            info_col.addWidget(d_lbl)

            meta_lbl = QLabel(f"Tamanho estimado: {ed['fallback_size']}")
            meta_lbl.setObjectName("CardMeta")
            info_col.addWidget(meta_lbl)

            c_layout.addLayout(info_col, 1)

            btn_dl = QPushButton("Baixar")
            btn_dl.setObjectName("PrimaryBtn")
            btn_dl.setFixedSize(128, 40)
            btn_dl.setEnabled(False)
            btn_dl.setCursor(Qt.PointingHandCursor)
            btn_dl.clicked.connect(lambda checked=False, k=ed["key"]: self._start_download(k))
            c_layout.addWidget(btn_dl, alignment=Qt.AlignVCenter)

            self.edition_widgets[ed["key"]] = {
                "meta": meta_lbl,
                "button": btn_dl,
            }
            self.content_layout.addWidget(card)

        self.content_layout.addStretch(1)
        scroll.setWidget(content)
        main_layout.addWidget(scroll, 1)

        # Barra de Progresso do Download (aparece quando está baixando)
        self.progress_frame = QFrame()
        self.progress_frame.setObjectName("ProgressFrame")
        self.progress_frame.setVisible(False)
        p_layout = QVBoxLayout(self.progress_frame)
        p_layout.setContentsMargins(16, 12, 16, 12)
        p_layout.setSpacing(8)

        p_top = QHBoxLayout()
        self.progress_title = QLabel("Baixando...")
        self.progress_title.setObjectName("CardTitle")
        p_top.addWidget(self.progress_title, 1)

        self.progress_stats = QLabel("")
        self.progress_stats.setObjectName("CardMeta")
        p_top.addWidget(self.progress_stats)

        self.btn_pause = QPushButton("Pausar")
        self.btn_pause.setObjectName("DangerBtn")
        self.btn_pause.setFixedWidth(92)
        self.btn_pause.setCursor(Qt.PointingHandCursor)
        self.btn_pause.clicked.connect(self._pause_download)
        p_top.addWidget(self.btn_pause)
        p_layout.addLayout(p_top)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("DownloadBar")
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(10)
        p_layout.addWidget(self.progress_bar)

        main_layout.addWidget(self.progress_frame)

        # Rodapé com ações manuais
        footer = QHBoxLayout()
        btn_import = QPushButton("Importar .zim manual")
        btn_import.setObjectName("SecondaryBtn")
        btn_import.setCursor(Qt.PointingHandCursor)
        btn_import.clicked.connect(self._import_manual_zim)
        footer.addWidget(btn_import)

        btn_folder = QPushButton("Abrir pasta ~/Wikipedia")
        btn_folder.setObjectName("SecondaryBtn")
        btn_folder.setCursor(Qt.PointingHandCursor)
        btn_folder.clicked.connect(self._open_wiki_folder)
        footer.addWidget(btn_folder)

        footer.addStretch(1)
        main_layout.addLayout(footer)

    def _apply_styles(self):
        self.setStyleSheet("""
            QMainWindow, #ScrollContent {
                background-color: #0a1118;
                color: #f1f5f9;
                font-family: Inter, Roboto, sans-serif;
            }
            #ScrollArea { background-color: transparent; }
            #MainTitle { font-size: 20px; font-weight: 700; color: #f8fafc; }
            #SubTitle { font-size: 12px; color: #8da0b5; }
            #SectionLabel {
                font-size: 12px; font-weight: 700; color: #94a3b8;
                text-transform: uppercase; letter-spacing: 0.8px;
            }
            #DiskPill {
                background-color: #13202c; color: #99f6e4;
                border: 1px solid #1d3545; border-radius: 14px;
                padding: 6px 12px; font-size: 12px; font-weight: 600;
            }
            #InstalledFrame {
                background-color: #0f252b;
                border: 1px solid #184e54;
                border-radius: 14px;
            }
            #EditionCard, #ProgressFrame {
                background-color: #111c26;
                border: 1px solid #1d2b38;
                border-radius: 14px;
            }
            #CardTitle { font-size: 14px; font-weight: 600; color: #f8fafc; }
            #CardDesc { font-size: 12px; color: #a7b8c9; line-height: 1.4; }
            #CardMeta { font-size: 12px; color: #5eead4; font-weight: 500; }
            #BadgeRecommended {
                background-color: #0f4c5c; color: #99f6e4;
                border-radius: 8px; padding: 2px 8px; font-size: 11px; font-weight: 600;
            }
            #BadgeNormal {
                background-color: #1e293b; color: #cbd5e1;
                border-radius: 8px; padding: 2px 8px; font-size: 11px; font-weight: 600;
            }
            #PrimaryBtn {
                background-color: #0d9488; color: #ffffff; border: none;
                border-radius: 10px; padding: 8px 14px; font-size: 13px; font-weight: 600;
            }
            #PrimaryBtn:hover { background-color: #14b8a6; }
            #PrimaryBtn:disabled { background-color: #1e293b; color: #64748b; }
            #SecondaryBtn {
                background-color: #13202c; color: #e2e8f0;
                border: 1px solid #243444; border-radius: 9px;
                padding: 7px 12px; font-size: 12px;
            }
            #SecondaryBtn:hover { background-color: #1b2c3b; }
            #DangerBtn {
                background-color: #2b1620; color: #fda4af;
                border: 1px solid #4c1d2e; border-radius: 9px;
                padding: 6px 12px; font-size: 12px; font-weight: 600;
            }
            #DangerBtn:hover { background-color: #3d1c2b; }
            #DownloadBar {
                background-color: #1e293b; border: none; border-radius: 5px;
            }
            #DownloadBar::chunk {
                background-color: #14b8a6; border-radius: 5px;
            }
        """)

    def _update_disk_label(self):
        os.makedirs(SAVE_DIR, exist_ok=True)
        usage = shutil.disk_usage(SAVE_DIR)
        self.disk_pill.setText(f"Disco livre: {format_bytes(usage.free)}")

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _refresh_installed_section(self):
        self._clear_layout(self.installed_layout)
        zims = find_installed_zims()
        self.installed_frame.setVisible(len(zims) > 0)
        if not zims:
            return

        hdr = QLabel("Wikipédias Prontas no Seu PC (100% Offline)")
        hdr.setObjectName("CardMeta")
        self.installed_layout.addWidget(hdr)

        for path in zims:
            row = QHBoxLayout()
            row.setSpacing(10)
            size_str = format_bytes(os.path.getsize(path))
            name_lbl = QLabel(f"{os.path.basename(path)}  ({size_str})")
            name_lbl.setObjectName("CardTitle")
            row.addWidget(name_lbl, 1)

            btn_open = QPushButton("Abrir no Kiwix")
            btn_open.setObjectName("PrimaryBtn")
            btn_open.setCursor(Qt.PointingHandCursor)
            btn_open.clicked.connect(lambda checked=False, p=path: self._open_zim(p))
            row.addWidget(btn_open)

            if path.startswith(SAVE_DIR):
                btn_del = QPushButton("Excluir")
                btn_del.setObjectName("DangerBtn")
                btn_del.setCursor(Qt.PointingHandCursor)
                btn_del.clicked.connect(lambda checked=False, p=path: self._delete_zim(p))
                row.addWidget(btn_del)

            self.installed_layout.addLayout(row)

    def _fetch_catalog(self):
        self.catalog_status.setText("Consultando servidor oficial do Kiwix...")
        for key in self.edition_widgets:
            self.edition_widgets[key]["button"].setEnabled(False)
        self.cat_worker = CatalogFetchWorker()
        self.cat_worker.loaded.connect(self._on_catalog_loaded)
        self.cat_worker.failed.connect(self._on_catalog_failed)
        self.cat_worker.start()

    def _on_catalog_loaded(self, catalog: dict):
        self.catalog = catalog
        self.catalog_status.setText("Catálogo oficial atualizado")
        self._sync_edition_buttons()

    def _on_catalog_failed(self, err: str):
        self.catalog_status.setText(err)

    def _sync_edition_buttons(self):
        downloading = self.download_worker is not None and self.download_worker.isRunning()
        for ed in EDITIONS:
            key = ed["key"]
            widgets = self.edition_widgets[key]
            info = self.catalog.get(key)
            if not info:
                widgets["button"].setEnabled(False)
                continue

            fname = info["filename"]
            size_str = format_bytes(info["size_bytes"]) if info["size_bytes"] > 0 else ed["fallback_size"]
            final_path = os.path.join(SAVE_DIR, fname)
            part_path = final_path + ".part"

            if os.path.exists(final_path):
                widgets["meta"].setText(f"Já baixada ({size_str}) • {fname}")
                widgets["button"].setText("Abrir")
                widgets["button"].setEnabled(not downloading)
            elif os.path.exists(part_path):
                done_str = format_bytes(os.path.getsize(part_path))
                widgets["meta"].setText(f"Pausado em {done_str} de {size_str} • {fname}")
                widgets["button"].setText("Retomar")
                widgets["button"].setEnabled(not downloading)
            else:
                widgets["meta"].setText(f"Tamanho real: {size_str} • {fname}")
                widgets["button"].setText("Baixar")
                widgets["button"].setEnabled(not downloading)

    def _start_download(self, key: str):
        info = self.catalog.get(key)
        if not info:
            return
        final_path = os.path.join(SAVE_DIR, info["filename"])
        if os.path.exists(final_path):
            self._open_zim(final_path)
            return

        # Checa espaço livre antes de baixar
        os.makedirs(SAVE_DIR, exist_ok=True)
        part_path = final_path + ".part"
        already = os.path.getsize(part_path) if os.path.exists(part_path) else 0
        needed = max(0, info["size_bytes"] - already) + (300 * 1024 * 1024)
        free = shutil.disk_usage(SAVE_DIR).free
        if info["size_bytes"] > 0 and free < needed:
            QMessageBox.warning(
                self,
                "Espaço Insuficiente",
                f"Espaço livre atual: {format_bytes(free)}.\n"
                f"Necessário para esta edição: {format_bytes(needed)}.\n\n"
                "Escolha a edição Mini ou libere espaço no SSD."
            )
            return

        self.progress_frame.setVisible(True)
        self.progress_title.setText(f"Baixando {info['filename']}...")
        self.progress_stats.setText("Conectando...")
        self.progress_bar.setValue(0)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("Pausar")

        self.download_worker = ZimDownloadWorker(info["url"], info["filename"], SAVE_DIR)
        self.download_worker.progress.connect(self._on_download_progress)
        self.download_worker.finished_ok.connect(self._on_download_finished)
        self.download_worker.paused.connect(self._on_download_paused)
        self.download_worker.failed.connect(self._on_download_failed)
        self.download_worker.start()
        self._sync_edition_buttons()

    def _pause_download(self):
        if self.download_worker and self.download_worker.isRunning():
            self.download_worker.request_stop()
            self.btn_pause.setEnabled(False)
            self.btn_pause.setText("Pausando...")

    def _on_download_progress(self, downloaded: int, total: int, speed: float):
        if total > 0:
            pct = int((downloaded / total) * 1000)
            self.progress_bar.setValue(min(1000, pct))
            pct_label = (downloaded / total) * 100.0
            self.progress_stats.setText(
                f"{format_bytes(downloaded)} / {format_bytes(total)} ({pct_label:.1f}%) • {format_bytes(int(speed))}/s"
            )
        else:
            self.progress_stats.setText(f"{format_bytes(downloaded)} • {format_bytes(int(speed))}/s")

    def _on_download_finished(self, final_path: str):
        self.progress_frame.setVisible(False)
        self._update_disk_label()
        self._refresh_installed_section()
        self._sync_edition_buttons()

        reply = QMessageBox.question(
            self,
            "Download Concluído",
            f"A Wikipédia foi salva em:\n{final_path}\n\nDeseja abrir agora no Kiwix?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self._open_zim(final_path)

    def _on_download_paused(self, part_path: str):
        self.progress_frame.setVisible(False)
        self._update_disk_label()
        self._sync_edition_buttons()

    def _on_download_failed(self, err_msg: str):
        self.progress_frame.setVisible(False)
        self._update_disk_label()
        self._sync_edition_buttons()
        QMessageBox.warning(self, "Falha no Download", f"{err_msg}\n\nVocê pode clicar em 'Retomar' para continuar de onde parou.")

    def _open_zim(self, zim_path: str):
        if not launch_kiwix_with_zim(zim_path):
            QMessageBox.warning(
                self,
                "Leitor Kiwix não encontrado",
                "Instale o leitor executando 'kerigma-update' ou 'sudo apt install kiwix'."
            )

    def _delete_zim(self, zim_path: str):
        reply = QMessageBox.question(
            self,
            "Excluir Wikipédia",
            f"Deseja remover permanentemente o arquivo:\n{os.path.basename(zim_path)}?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            try:
                os.remove(zim_path)
            except Exception as exc:
                QMessageBox.critical(self, "Erro ao Excluir", str(exc))
            self._update_disk_label()
            self._refresh_installed_section()
            self._sync_edition_buttons()

    def _import_manual_zim(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar arquivo Wikipédia (.zim)",
            os.path.expanduser("~"),
            "Arquivos Kiwix (*.zim)"
        )
        if not file_path:
            return
        os.makedirs(SAVE_DIR, exist_ok=True)
        dest = os.path.join(SAVE_DIR, os.path.basename(file_path))
        if os.path.abspath(file_path) != os.path.abspath(dest):
            try:
                shutil.copy2(file_path, dest)
            except Exception as exc:
                QMessageBox.critical(self, "Erro ao Importar", str(exc))
                return
        self._update_disk_label()
        self._refresh_installed_section()
        self._sync_edition_buttons()
        self._open_zim(dest)

    def _open_wiki_folder(self):
        os.makedirs(SAVE_DIR, exist_ok=True)
        subprocess.Popen(["xdg-open", SAVE_DIR], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    # Modo --auto (usado pelo ícone do Dock): se já tiver .zim baixado, abre direto no Kiwix
    if "--auto" in sys.argv:
        installed = find_installed_zims()
        if installed:
            if launch_kiwix_with_zim(installed[0]):
                sys.exit(0)

    app = QApplication(sys.argv)
    app.setApplicationName("Kerigma Wikipédia")
    app.setApplicationDisplayName("Kerigma Wikipédia")
    app.setWindowIcon(QIcon(load_wiki_pixmap(128)))
    win = KerigmaWikipediaWindow()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
