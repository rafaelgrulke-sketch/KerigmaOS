#!/usr/bin/env python3
# ==============================================================================
# KERIGMA IA v2.1 - SEQUOIA + MENU GLOBAL + HISTÓRICO + SELETOR DE MODELOS LOCAL
# Localização no GitHub: apps/kerigma-ia/kerigma-ia.py
# ==============================================================================
import sys
import os
import re
import html
import json
import time
import shutil
import sqlite3
import datetime
import subprocess
import requests

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QListWidget, QListWidgetItem, QTextBrowser, QTextEdit,
    QComboBox, QLabel, QDialog, QDialogButtonBox, QMessageBox, QFrame,
    QAction, QFileDialog, QLineEdit, QStackedWidget, QProgressBar, QScrollArea
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer, QRectF, QPointF
from PyQt5.QtGui import (
    QIcon, QPixmap, QPainter, QColor, QLinearGradient,
    QPen, QPainterPath, QKeySequence
)

OLLAMA_URL = "http://127.0.0.1:11434"
DATA_DIR = os.path.expanduser("~/.local/share/kerigma-ia")
DB_PATH = os.path.join(DATA_DIR, "history.db")
ICON_PNG_PATH = "/usr/share/icons/kerigma-ia-icon.png"
APP_VERSION = "2.1"

RECOMMENDED_MODELS = [
    {
        "tag": "qwen2.5:1.5b",
        "title": "Qwen 2.5 (1.5B) — Ultra-Leve",
        "badge": "Mais rápido",
        "size": "~1,0 GB • 4 GB+ RAM",
        "desc": "Respostas quase instantâneas. Ideal para notebooks antigos ou com pouca memória RAM."
    },
    {
        "tag": "llama3.2:3b",
        "title": "Llama 3.2 (3B) — Versátil",
        "badge": "Leve",
        "size": "~2,0 GB • 8 GB+ RAM",
        "desc": "Ótimo desempenho geral em conversas, resumos e textos rápidos."
    },
    {
        "tag": "gemma3n:e2b",
        "title": "Gemma 3n (e2b) — Kerigma Padrão",
        "badge": "Recomendado",
        "size": "~5,6 GB • 8–16 GB RAM",
        "desc": "Modelo oficial do Kerigma OS com excelente português e bom equilíbrio em notebooks."
    },
    {
        "tag": "gemma3:4b",
        "title": "Gemma 3 (4B) — Compacto Avançado",
        "badge": "Equilibrado",
        "size": "~3,3 GB • 8–16 GB RAM",
        "desc": "Alta qualidade de raciocínio e escrita ocupando menos espaço no SSD."
    },
    {
        "tag": "gemma3n:e4b",
        "title": "Gemma 3n (e4b) — Alta Capacidade",
        "badge": "Avançado",
        "size": "~7,5 GB • 16 GB+ RAM / GPU",
        "desc": "Máxima inteligência offline para computadores mais potentes ou com placa de vídeo dedicada."
    },
]


# ------------------------------------------------------------------------------
# LOGO VETORIAL DO KERIGMA OS
# ------------------------------------------------------------------------------
def draw_kerigma_pixmap(size: int = 64) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    s = float(size)
    rect = QRectF(1.0, 1.0, s - 2.0, s - 2.0)
    grad = QLinearGradient(0.0, 0.0, s, s)
    grad.setColorAt(0.0, QColor("#115e59"))
    grad.setColorAt(0.5, QColor("#0b2733"))
    grad.setColorAt(1.0, QColor("#061018"))

    path = QPainterPath()
    path.addRoundedRect(rect, s * 0.23, s * 0.23)
    p.fillPath(path, grad)

    p.setPen(QPen(QColor(94, 234, 212, 110), max(1.0, s * 0.025)))
    p.drawPath(path)

    margin = s * 0.19
    p.setPen(QPen(QColor(255, 255, 255, 225), max(1.6, s * 0.052)))
    p.drawEllipse(QRectF(margin, margin, s - 2.0 * margin, s - 2.0 * margin))

    k_pen = QPen(QColor("#ffffff"), max(1.8, s * 0.068), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(k_pen)
    p.drawLine(QPointF(s * 0.39, s * 0.31), QPointF(s * 0.39, s * 0.69))
    p.drawLine(QPointF(s * 0.39, s * 0.51), QPointF(s * 0.63, s * 0.31))
    p.drawLine(QPointF(s * 0.47, s * 0.45), QPointF(s * 0.64, s * 0.69))

    p.end()
    return pm


def load_kerigma_pixmap(size: int = 64) -> QPixmap:
    if os.path.exists(ICON_PNG_PATH):
        pm = QPixmap(ICON_PNG_PATH)
        if not pm.isNull():
            return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return draw_kerigma_pixmap(size)


def format_bytes(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}" if unit in ("GB", "TB") else f"{num_bytes:.0f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} PB"


# ------------------------------------------------------------------------------
# BANCO DE DADOS LOCAL (HISTÓRICO + MEMÓRIA + PREFERÊNCIAS)
# ------------------------------------------------------------------------------
class ChatStorage:
    def __init__(self, db_path: str):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.db_path = db_path
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    model TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conv_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conv_id) REFERENCES conversations(id) ON DELETE CASCADE
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)

    def list_conversations(self, search: str = ""):
        with self._connect() as conn:
            if search.strip():
                like = f"%{search.strip()}%"
                cur = conn.execute(
                    "SELECT id, title, model, updated_at FROM conversations "
                    "WHERE title LIKE ? ORDER BY updated_at DESC, id DESC",
                    (like,)
                )
            else:
                cur = conn.execute(
                    "SELECT id, title, model, updated_at FROM conversations "
                    "ORDER BY updated_at DESC, id DESC"
                )
            return cur.fetchall()

    def get_conversation(self, conv_id: int):
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT id, title, model, updated_at FROM conversations WHERE id=?",
                (conv_id,)
            )
            return cur.fetchone()

    def create_conversation(self, title: str, model: str) -> int:
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO conversations (title, model, updated_at) VALUES (?, ?, ?)",
                (title, model, now)
            )
            return cur.lastrowid

    def update_conversation_meta(self, conv_id: int, title=None, model=None):
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            if title is not None and model is not None:
                conn.execute(
                    "UPDATE conversations SET title=?, model=?, updated_at=? WHERE id=?",
                    (title, model, now, conv_id)
                )
            elif title is not None:
                conn.execute(
                    "UPDATE conversations SET title=?, updated_at=? WHERE id=?",
                    (title, now, conv_id)
                )
            elif model is not None:
                conn.execute(
                    "UPDATE conversations SET model=?, updated_at=? WHERE id=?",
                    (model, now, conv_id)
                )
            else:
                conn.execute(
                    "UPDATE conversations SET updated_at=? WHERE id=?",
                    (now, conv_id)
                )

    def delete_conversation(self, conv_id: int):
        with self._connect() as conn:
            conn.execute("DELETE FROM conversations WHERE id=?", (conv_id,))

    def get_messages(self, conv_id: int):
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT role, content, created_at FROM messages WHERE conv_id=? ORDER BY id ASC",
                (conv_id,)
            )
            return [{"role": r, "content": c, "created_at": t} for r, c, t in cur.fetchall()]

    def add_message(self, conv_id: int, role: str, content: str):
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (conv_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (conv_id, role, content, now)
            )
            conn.execute(
                "UPDATE conversations SET updated_at=? WHERE id=?",
                (now, conv_id)
            )

    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            cur = conn.execute("SELECT value FROM settings WHERE key=?", (key,))
            row = cur.fetchone()
            return row[0] if row else default

    def set_setting(self, key: str, value: str):
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value)
            )


# ------------------------------------------------------------------------------
# WORKERS ASSÍNCRONOS (OLLAMA LOCAL, CHAT STREAMING E DOWNLOAD DE MODELOS)
# ------------------------------------------------------------------------------
class OllamaConnectWorker(QThread):
    loaded = pyqtSignal(bool, list, str)

    def run(self):
        models = self._fetch_models()
        if models is not None:
            self.loaded.emit(True, models, "Ollama local ativo")
            return

        ollama_bin = shutil.which("ollama")
        if not ollama_bin:
            self.loaded.emit(False, [], "Ollama não encontrado")
            return

        try:
            subprocess.Popen(
                [ollama_bin, "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True
            )
        except Exception as exc:
            self.loaded.emit(False, [], f"Falha ao iniciar Ollama: {exc}")
            return

        for _ in range(16):
            time.sleep(0.5)
            models = self._fetch_models()
            if models is not None:
                self.loaded.emit(True, models, "Ollama local ativo")
                return

        self.loaded.emit(False, [], "Ollama offline (porta 11434)")

    def _fetch_models(self):
        try:
            resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=2)
            if resp.status_code == 200:
                data = resp.json()
                return [m["name"] for m in data.get("models", []) if "name" in m]
        except Exception:
            pass
        return None


class ModelPullWorker(QThread):
    progress = pyqtSignal(str, int, int)  # status_text, completed, total
    finished_ok = pyqtSignal(str)
    cancelled = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, model_name: str):
        super().__init__()
        self.model_name = model_name.strip()
        self._stop = False

    def request_stop(self):
        self._stop = True

    def run(self):
        try:
            with requests.post(
                f"{OLLAMA_URL}/api/pull",
                json={"name": self.model_name, "stream": True},
                stream=True,
                timeout=(15, 600)
            ) as resp:
                if resp.status_code != 200:
                    self.failed.emit(f"Erro ao baixar '{self.model_name}' (HTTP {resp.status_code}): {resp.text[:180]}")
                    return

                for line in resp.iter_lines(decode_unicode=True):
                    if self._stop:
                        self.cancelled.emit(self.model_name)
                        return
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if "error" in data:
                        self.failed.emit(str(data["error"]))
                        return
                    status = data.get("status", "Baixando...")
                    completed = int(data.get("completed", 0) or 0)
                    total = int(data.get("total", 0) or 0)
                    self.progress.emit(status, completed, total)
                    if status == "success":
                        self.finished_ok.emit(self.model_name)
                        return

            self.finished_ok.emit(self.model_name)
        except Exception as exc:
            self.failed.emit(f"Falha ao baixar '{self.model_name}': {exc}")


class ChatStreamWorker(QThread):
    token_received = pyqtSignal(str)
    finished_reply = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(self, model: str, messages: list):
        super().__init__()
        self.model = model
        self.messages = messages
        self._stop_requested = False

    def request_stop(self):
        self._stop_requested = True

    def run(self):
        full_text = []
        try:
            payload = {
                "model": self.model,
                "messages": self.messages,
                "stream": True
            }
            with requests.post(
                f"{OLLAMA_URL}/api/chat",
                json=payload,
                stream=True,
                timeout=(10, 300)
            ) as resp:
                if resp.status_code != 200:
                    self.error_occurred.emit(f"Erro da API Ollama ({resp.status_code}): {resp.text[:200]}")
                    return

                for line in resp.iter_lines(decode_unicode=True):
                    if self._stop_requested:
                        break
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    piece = chunk.get("message", {}).get("content", "")
                    if piece:
                        full_text.append(piece)
                        self.token_received.emit(piece)
                    if chunk.get("done"):
                        break

            self.finished_reply.emit("".join(full_text))
        except Exception as exc:
            if full_text:
                self.finished_reply.emit("".join(full_text))
            else:
                self.error_occurred.emit(f"Falha na comunicação com o Ollama: {exc}")


# ------------------------------------------------------------------------------
# PALETAS MACOS SEQUOIA (ESCURO E CLARO)
# ------------------------------------------------------------------------------
THEMES = {
    "dark": {
        "name": "Sequoia Escuro",
        "window_bg": "#0a1118",
        "sidebar_bg": "#0f1822",
        "border": "#1d2b38",
        "surface": "#13202c",
        "surface_hover": "#1b2c3b",
        "input_bg": "#111c26",
        "text": "#f1f5f9",
        "text_muted": "#8da0b5",
        "accent": "#0d9488",
        "accent_hover": "#14b8a6",
        "accent_soft": "#103940",
        "user_bubble_bg": "#0f5156",
        "user_bubble_fg": "#f8fafc",
        "user_label": "#99f6e4",
        "ai_bubble_bg": "#13202c",
        "ai_bubble_fg": "#e2e8f0",
        "ai_label": "#5eead4",
        "code_bg": "#070d13",
        "code_fg": "#e2e8f0",
        "inline_code_fg": "#5eead4",
        "danger_bg": "#2b1620",
        "danger_fg": "#fda4af",
        "danger_border": "#4c1d2e",
        "danger_hover": "#3d1c2b",
    },
    "light": {
        "name": "Sequoia Claro",
        "window_bg": "#f5f7fa",
        "sidebar_bg": "#eaeff5",
        "border": "#d4dee8",
        "surface": "#ffffff",
        "surface_hover": "#e2e8f0",
        "input_bg": "#ffffff",
        "text": "#0f172a",
        "text_muted": "#64748b",
        "accent": "#0d9488",
        "accent_hover": "#0f766e",
        "accent_soft": "#d2f0ed",
        "user_bubble_bg": "#0d9488",
        "user_bubble_fg": "#ffffff",
        "user_label": "#ccfbf1",
        "ai_bubble_bg": "#ffffff",
        "ai_bubble_fg": "#1e293b",
        "ai_label": "#0f766e",
        "code_bg": "#f1f5f9",
        "code_fg": "#0f172a",
        "inline_code_fg": "#0f766e",
        "danger_bg": "#fff1f2",
        "danger_fg": "#be123c",
        "danger_border": "#fecdd3",
        "danger_hover": "#ffe4e6",
    }
}


def format_markdown_to_html(text: str, palette: dict) -> str:
    parts = re.split(r"```(?:[a-zA-Z0-9_+-]*)\n?(.*?)```", text, flags=re.DOTALL)
    out = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            code_escaped = html.escape(part.strip("\n"))
            out.append(
                f'<pre style="background-color:{palette["code_bg"]}; color:{palette["code_fg"]}; '
                f'border:1px solid {palette["border"]}; padding:10px 12px; border-radius:10px; '
                f'font-family:monospace; font-size:13px; white-space:pre-wrap; margin:8px 0;">{code_escaped}</pre>'
            )
        else:
            escaped = html.escape(part)
            escaped = re.sub(
                r"`([^`]+)`",
                f'<code style="background-color:{palette["code_bg"]}; color:{palette["inline_code_fg"]}; '
                f'padding:2px 5px; border-radius:5px; font-family:monospace;">\\1</code>',
                escaped
            )
            escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
            escaped = escaped.replace("\n", "<br>")
            out.append(escaped)
    return "".join(out)


def render_message_bubble(role: str, content: str, palette: dict, timestamp: str = "") -> str:
    body = format_markdown_to_html(content, palette)
    time_html = f' &nbsp;<span style="font-weight:normal; opacity:0.65;">{html.escape(timestamp)}</span>' if timestamp else ""
    if role == "user":
        return f"""
        <table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:14px;">
            <tr>
                <td width="18%"></td>
                <td width="82%" align="right">
                    <div style="background-color:{palette['user_bubble_bg']}; color:{palette['user_bubble_fg']};
                                padding:12px 16px; border-radius:16px; text-align:left;
                                font-size:14px; line-height:1.5;">
                        <div style="font-size:11px; color:{palette['user_label']}; font-weight:bold; margin-bottom:4px;">
                            Você{time_html}
                        </div>
                        {body}
                    </div>
                </td>
            </tr>
        </table>
        """
    return f"""
    <table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:14px;">
        <tr>
            <td width="88%" align="left">
                <div style="background-color:{palette['ai_bubble_bg']}; color:{palette['ai_bubble_fg']};
                            border:1px solid {palette['border']}; padding:13px 16px; border-radius:16px;
                            text-align:left; font-size:14px; line-height:1.55;">
                    <div style="font-size:11px; color:{palette['ai_label']}; font-weight:bold; margin-bottom:5px;">
                        Kerigma IA{time_html}
                    </div>
                    {body}
                </div>
            </td>
            <td width="12%"></td>
        </tr>
    </table>
    """


# ------------------------------------------------------------------------------
# DIÁLOGOS AUXILIARES (MEMÓRIA, SOBRE E GERENCIADOR / SELETOR DE MODELOS)
# ------------------------------------------------------------------------------
class ChatInputBox(QTextEdit):
    submit_pressed = pyqtSignal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
            event.accept()
            self.submit_pressed.emit()
            return
        super().keyPressEvent(event)


class MemoryDialog(QDialog):
    def __init__(self, current_memory: str, palette: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Memória Persistente — Kerigma IA")
        self.resize(520, 340)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {palette['window_bg']}; color: {palette['text']}; }}
            QLabel {{ color: {palette['text_muted']}; font-size: 13px; }}
            QTextEdit {{
                background-color: {palette['input_bg']}; color: {palette['text']};
                border: 1px solid {palette['border']}; border-radius: 10px;
                padding: 10px; font-size: 13px;
            }}
            QPushButton {{
                background-color: {palette['accent']}; color: #ffffff; border: none;
                border-radius: 8px; padding: 7px 16px; font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {palette['accent_hover']}; }}
        """)

        layout = QVBoxLayout(self)
        info = QLabel(
            "Defina preferências ou fatos fixos que a Kerigma IA deve lembrar em todas as conversas\n"
            "(ex.: seu nome, idioma, projetos ou estilo de resposta):"
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.editor = QTextEdit()
        self.editor.setPlaceholderText("Ex.: Responda sempre em português do Brasil de forma clara e direta.")
        self.editor.setPlainText(current_memory)
        layout.addWidget(self.editor)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Salvar Memória")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def memory_text(self) -> str:
        return self.editor.toPlainText().strip()


class AboutDialog(QDialog):
    def __init__(self, palette: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sobre o Kerigma IA")
        self.setFixedSize(360, 270)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {palette['window_bg']}; color: {palette['text']}; }}
            QLabel {{ color: {palette['text']}; }}
            QPushButton {{
                background-color: {palette['accent']}; color: #ffffff; border: none;
                border-radius: 8px; padding: 6px 20px; font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {palette['accent_hover']}; }}
        """)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(8)

        logo = QLabel()
        logo.setPixmap(load_kerigma_pixmap(76))
        logo.setAlignment(Qt.AlignCenter)
        layout.addWidget(logo)

        title = QLabel("Kerigma IA")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 20px; font-weight: 700; letter-spacing: 1px;")
        layout.addWidget(title)

        sub = QLabel(f"Versão {APP_VERSION} • Kerigma OS Sequoia Edition")
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet(f"font-size: 12px; color: {palette['text_muted']};")
        layout.addWidget(sub)

        desc = QLabel("Assistente 100% local e privado via Ollama.\nHistórico salvo localmente em SQLite.")
        desc.setAlignment(Qt.AlignCenter)
        desc.setStyleSheet(f"font-size: 12px; color: {palette['text_muted']}; padding: 6px 0;")
        layout.addWidget(desc)

        btn_ok = QPushButton("OK")
        btn_ok.setCursor(Qt.PointingHandCursor)
        btn_ok.clicked.connect(self.accept)
        layout.addWidget(btn_ok, alignment=Qt.AlignCenter)


class ModelManagerDialog(QDialog):
    models_changed = pyqtSignal(str)  # emite nome do modelo recém-baixado (ou "")

    def __init__(self, installed_models: list, palette: dict, first_run: bool = False, parent=None):
        super().__init__(parent)
        self.installed = set(installed_models)
        self.palette = palette
        self.pull_worker = None
        self.action_buttons = []

        self.setWindowTitle(
            "Configurar IA Local — Kerigma IA" if first_run else "Gerenciar Modelos Locais — Kerigma IA"
        )
        self.resize(680, 560)
        self._build_ui(first_run)
        self._apply_styles()

    def _build_ui(self, first_run: bool):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(load_kerigma_pixmap(42))
        logo.setFixedSize(42, 42)
        hdr_row.addWidget(logo)

        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(2)
        title = QLabel("Escolha sua Inteligência Artificial Local" if first_run else "Gerenciar Modelos Offline")
        title.setObjectName("DlgTitle")
        subtitle = QLabel(
            "Nenhum modelo foi encontrado ainda. Escolha uma opção abaixo para baixar uma única vez e usar 100% offline:"
            if first_run else
            "Baixe novos modelos do Ollama ou remova modelos instalados para liberar espaço no SSD:"
        )
        subtitle.setObjectName("DlgSub")
        subtitle.setWordWrap(True)
        hdr_col.addWidget(title)
        hdr_col.addWidget(subtitle)
        hdr_row.addLayout(hdr_col, 1)
        layout.addLayout(hdr_row)

        # Lista rolável de modelos recomendados
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setObjectName("DlgScroll")

        self.cards_container = QWidget()
        self.cards_container.setObjectName("DlgCards")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 6, 0)
        self.cards_layout.setSpacing(10)
        scroll.setWidget(self.cards_container)
        layout.addWidget(scroll, 1)

        self._rebuild_cards()

        # Campo para baixar qualquer modelo do Ollama pelo nome
        custom_row = QHBoxLayout()
        custom_row.setSpacing(8)
        self.custom_input = QLineEdit()
        self.custom_input.setObjectName("CustomInput")
        self.custom_input.setPlaceholderText("Outro modelo do Ollama (ex.: qwen2.5:7b, mistral, phi4-mini)...")
        custom_row.addWidget(self.custom_input, 1)

        self.btn_custom_pull = QPushButton("Baixar tag")
        self.btn_custom_pull.setObjectName("SecondaryBtn")
        self.btn_custom_pull.setCursor(Qt.PointingHandCursor)
        self.btn_custom_pull.clicked.connect(self._pull_custom_model)
        custom_row.addWidget(self.btn_custom_pull)
        layout.addLayout(custom_row)

        # Barra de progresso do download
        self.prog_frame = QFrame()
        self.prog_frame.setObjectName("ProgFrame")
        self.prog_frame.setVisible(False)
        p_layout = QVBoxLayout(self.prog_frame)
        p_layout.setContentsMargins(14, 10, 14, 10)
        p_layout.setSpacing(6)

        p_top = QHBoxLayout()
        self.prog_label = QLabel("Preparando download...")
        self.prog_label.setObjectName("CardTitle")
        p_top.addWidget(self.prog_label, 1)

        self.btn_cancel_pull = QPushButton("Cancelar")
        self.btn_cancel_pull.setObjectName("DangerBtn")
        self.btn_cancel_pull.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_pull.clicked.connect(self._cancel_pull)
        p_top.addWidget(self.btn_cancel_pull)
        p_layout.addLayout(p_top)

        self.prog_bar = QProgressBar()
        self.prog_bar.setObjectName("PullBar")
        self.prog_bar.setRange(0, 1000)
        self.prog_bar.setTextVisible(False)
        self.prog_bar.setFixedHeight(9)
        p_layout.addWidget(self.prog_bar)

        layout.addWidget(self.prog_frame)

        # Rodapé
        foot = QHBoxLayout()
        foot.addStretch(1)
        self.btn_close = QPushButton("Fechar")
        self.btn_close.setObjectName("SecondaryBtn")
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_close)
        layout.addLayout(foot)

    def _apply_styles(self):
        c = self.palette
        self.setStyleSheet(f"""
            QDialog, #DlgCards {{
                background-color: {c['window_bg']};
                color: {c['text']};
                font-family: Inter, Roboto, sans-serif;
            }}
            #DlgScroll {{ background-color: transparent; }}
            #DlgTitle {{ font-size: 17px; font-weight: 700; color: {c['text']}; }}
            #DlgSub {{ font-size: 12px; color: {c['text_muted']}; }}
            #ModelCard, #ProgFrame {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 12px;
            }}
            #CardTitle {{ font-size: 13px; font-weight: 600; color: {c['text']}; }}
            #CardDesc {{ font-size: 12px; color: {c['text_muted']}; }}
            #CardSize {{ font-size: 11px; color: {c['ai_label']}; font-weight: 600; }}
            #BadgeAccent {{
                background-color: {c['accent_soft']}; color: {c['ai_label']};
                border-radius: 7px; padding: 2px 7px; font-size: 11px; font-weight: 600;
            }}
            #CustomInput {{
                background-color: {c['input_bg']}; color: {c['text']};
                border: 1px solid {c['border']}; border-radius: 9px;
                padding: 7px 10px; font-size: 12px;
            }}
            #PrimaryBtn {{
                background-color: {c['accent']}; color: #ffffff; border: none;
                border-radius: 9px; padding: 7px 14px; font-size: 12px; font-weight: 600;
            }}
            #PrimaryBtn:hover {{ background-color: {c['accent_hover']}; }}
            #PrimaryBtn:disabled {{ background-color: {c['border']}; color: {c['text_muted']}; }}
            #SecondaryBtn {{
                background-color: {c['surface']}; color: {c['text']};
                border: 1px solid {c['border']}; border-radius: 9px;
                padding: 7px 14px; font-size: 12px;
            }}
            #SecondaryBtn:hover {{ background-color: {c['surface_hover']}; }}
            #DangerBtn {{
                background-color: {c['danger_bg']}; color: {c['danger_fg']};
                border: 1px solid {c['danger_border']}; border-radius: 9px;
                padding: 6px 12px; font-size: 12px; font-weight: 600;
            }}
            #DangerBtn:hover {{ background-color: {c['danger_hover']}; }}
            #PullBar {{ background-color: {c['border']}; border: none; border-radius: 4px; }}
            #PullBar::chunk {{ background-color: {c['accent']}; border-radius: 4px; }}
        """)

    def _is_installed(self, tag: str) -> bool:
        return tag in self.installed or f"{tag}:latest" in self.installed

    def _rebuild_cards(self):
        self.action_buttons.clear()
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        downloading = self.pull_worker is not None and self.pull_worker.isRunning()

        for m in RECOMMENDED_MODELS:
            card = QFrame()
            card.setObjectName("ModelCard")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 12, 14, 12)
            row.setSpacing(12)

            col = QVBoxLayout()
            col.setSpacing(4)

            top = QHBoxLayout()
            top.setSpacing(8)
            lbl_t = QLabel(m["title"])
            lbl_t.setObjectName("CardTitle")
            top.addWidget(lbl_t)

            badge = QLabel("Instalado ✓" if self._is_installed(m["tag"]) else m["badge"])
            badge.setObjectName("BadgeAccent")
            top.addWidget(badge)
            top.addStretch(1)
            col.addLayout(top)

            lbl_d = QLabel(m["desc"])
            lbl_d.setObjectName("CardDesc")
            lbl_d.setWordWrap(True)
            col.addWidget(lbl_d)

            lbl_s = QLabel(f"{m['size']}  •  tag: {m['tag']}")
            lbl_s.setObjectName("CardSize")
            col.addWidget(lbl_s)
            row.addLayout(col, 1)

            if self._is_installed(m["tag"]):
                btn = QPushButton("Remover")
                btn.setObjectName("DangerBtn")
                btn.setFixedWidth(96)
                btn.setEnabled(not downloading)
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda checked=False, t=m["tag"]: self._delete_model(t))
            else:
                btn = QPushButton("Baixar")
                btn.setObjectName("PrimaryBtn")
                btn.setFixedWidth(96)
                btn.setEnabled(not downloading)
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda checked=False, t=m["tag"]: self._start_pull(t))

            self.action_buttons.append(btn)
            row.addWidget(btn, alignment=Qt.AlignVCenter)
            self.cards_layout.addWidget(card)

        self.cards_layout.addStretch(1)

    def _set_busy(self, busy: bool):
        for btn in self.action_buttons:
            btn.setEnabled(not busy)
        self.btn_custom_pull.setEnabled(not busy)
        self.custom_input.setEnabled(not busy)
        self.btn_close.setEnabled(not busy)

    def _pull_custom_model(self):
        tag = self.custom_input.text().strip()
        if not tag:
            return
        self._start_pull(tag)

    def _start_pull(self, model_tag: str):
        self.prog_frame.setVisible(True)
        self.prog_label.setText(f"Baixando {model_tag}...")
        self.prog_bar.setRange(0, 0)
        self.btn_cancel_pull.setEnabled(True)
        self._set_busy(True)

        self.pull_worker = ModelPullWorker(model_tag)
        self.pull_worker.progress.connect(self._on_pull_progress)
        self.pull_worker.finished_ok.connect(self._on_pull_finished)
        self.pull_worker.cancelled.connect(self._on_pull_cancelled)
        self.pull_worker.failed.connect(self._on_pull_failed)
        self.pull_worker.start()

    def _cancel_pull(self):
        if self.pull_worker and self.pull_worker.isRunning():
            self.pull_worker.request_stop()
            self.btn_cancel_pull.setEnabled(False)
            self.prog_label.setText("Cancelando download...")

    def _on_pull_progress(self, status: str, completed: int, total: int):
        if total > 0:
            if self.prog_bar.maximum() == 0:
                self.prog_bar.setRange(0, 1000)
            pct = int((completed / total) * 1000)
            self.prog_bar.setValue(min(1000, pct))
            self.prog_label.setText(
                f"{status}: {format_bytes(completed)} / {format_bytes(total)} ({(completed/total)*100:.1f}%)"
            )
        else:
            self.prog_bar.setRange(0, 0)
            self.prog_label.setText(status)

    def _refresh_installed_from_api(self):
        try:
            resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
            if resp.status_code == 200:
                self.installed = {m["name"] for m in resp.json().get("models", []) if "name" in m}
        except Exception:
            pass

    def _on_pull_finished(self, model_tag: str):
        self.prog_frame.setVisible(False)
        self._refresh_installed_from_api()
        self._set_busy(False)
        self._rebuild_cards()
        self.custom_input.clear()
        self.models_changed.emit(model_tag)
        QMessageBox.information(
            self,
            "Modelo Pronto",
            f"O modelo '{model_tag}' foi baixado e já está pronto para uso 100% offline!"
        )

    def _on_pull_cancelled(self, model_tag: str):
        self.prog_frame.setVisible(False)
        self._set_busy(False)
        self._rebuild_cards()

    def _on_pull_failed(self, err: str):
        self.prog_frame.setVisible(False)
        self._set_busy(False)
        self._rebuild_cards()
        QMessageBox.warning(self, "Erro ao Baixar Modelo", err)

    def _delete_model(self, model_tag: str):
        reply = QMessageBox.question(
            self,
            "Remover Modelo",
            f"Deseja apagar o modelo local '{model_tag}' do seu disco?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        try:
            resp = requests.delete(f"{OLLAMA_URL}/api/delete", json={"name": model_tag}, timeout=10)
            if resp.status_code == 200:
                self._refresh_installed_from_api()
                self._rebuild_cards()
                self.models_changed.emit("")
            else:
                QMessageBox.warning(self, "Erro", f"Não foi possível remover: {resp.text[:160]}")
        except Exception as exc:
            QMessageBox.warning(self, "Erro", str(exc))


# ------------------------------------------------------------------------------
# JANELA PRINCIPAL DO KERIGMA IA
# ------------------------------------------------------------------------------
class KerigmaIAWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Kerigma IA")
        self.setWindowIcon(QIcon(load_kerigma_pixmap(128)))
        self.resize(1100, 700)
        self.setMinimumSize(780, 520)

        self.storage = ChatStorage(DB_PATH)
        self.theme_name = self.storage.get_setting("theme", "dark")
        if self.theme_name not in THEMES:
            self.theme_name = "dark"

        self.installed_models = []
        self._first_run_checked = False
        self._preferred_model_after_reload = ""

        self.current_conv_id = None
        self.current_messages = []
        self.stream_worker = None
        self.stream_buffer = ""
        self.stream_dirty = False
        self.base_html = ""

        self.stream_timer = QTimer(self)
        self.stream_timer.setInterval(55)
        self.stream_timer.timeout.connect(self._flush_stream_ui)

        self._build_menubar()
        self._build_ui()
        self._apply_styles()
        self._reload_sidebar()
        self._connect_ollama()

    # --- MENU GLOBAL (BARRA SUPERIOR DO SISTEMA) ---
    def _build_menubar(self):
        menubar = self.menuBar()
        menubar.setNativeMenuBar(True)

        app_menu = menubar.addMenu("Kerigma IA")
        act_about = QAction("Sobre o Kerigma IA", self)
        act_about.triggered.connect(self._open_about_dialog)
        app_menu.addAction(act_about)

        act_memory = QAction("Memória Persistente...", self)
        act_memory.setShortcut(QKeySequence("Ctrl+,"))
        act_memory.triggered.connect(self._open_memory_dialog)
        app_menu.addAction(act_memory)

        app_menu.addSeparator()
        act_quit = QAction("Sair do Kerigma IA", self)
        act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        act_quit.triggered.connect(self.close)
        app_menu.addAction(act_quit)

        file_menu = menubar.addMenu("Arquivo")
        act_new = QAction("Nova Conversa", self)
        act_new.setShortcut(QKeySequence("Ctrl+N"))
        act_new.triggered.connect(self.start_new_chat)
        file_menu.addAction(act_new)

        act_export = QAction("Exportar Conversa (.md / .txt)...", self)
        act_export.setShortcut(QKeySequence("Ctrl+E"))
        act_export.triggered.connect(self._export_conversation)
        file_menu.addAction(act_export)

        file_menu.addSeparator()
        act_del = QAction("Excluir Conversa Atual", self)
        act_del.setShortcut(QKeySequence("Ctrl+Backspace"))
        act_del.triggered.connect(self._delete_current_chat)
        file_menu.addAction(act_del)

        edit_menu = menubar.addMenu("Editar")
        act_copy_last = QAction("Copiar Última Resposta", self)
        act_copy_last.setShortcut(QKeySequence("Ctrl+Shift+C"))
        act_copy_last.triggered.connect(self._copy_last_reply)
        edit_menu.addAction(act_copy_last)

        act_clear_input = QAction("Limpar Campo de Mensagem", self)
        act_clear_input.triggered.connect(lambda: self.input_box.clear())
        edit_menu.addAction(act_clear_input)

        view_menu = menubar.addMenu("Visualização")
        self.act_toggle_theme = QAction("Alternar Tema (Sequoia Escuro / Claro)", self)
        self.act_toggle_theme.setShortcut(QKeySequence("Ctrl+Shift+T"))
        self.act_toggle_theme.triggered.connect(self._toggle_theme)
        view_menu.addAction(self.act_toggle_theme)

        act_toggle_sidebar = QAction("Mostrar / Ocultar Barra Lateral", self)
        act_toggle_sidebar.setShortcut(QKeySequence("Ctrl+B"))
        act_toggle_sidebar.triggered.connect(self._toggle_sidebar)
        view_menu.addAction(act_toggle_sidebar)

        model_menu = menubar.addMenu("Modelo")
        act_manage_models = QAction("Gerenciar / Baixar Modelos...", self)
        act_manage_models.setShortcut(QKeySequence("Ctrl+M"))
        act_manage_models.triggered.connect(lambda: self._open_model_manager(first_run=False))
        model_menu.addAction(act_manage_models)

        act_reload = QAction("Recarregar Modelos Locais", self)
        act_reload.setShortcut(QKeySequence("F5"))
        act_reload.triggered.connect(self._connect_ollama)
        model_menu.addAction(act_reload)

        help_menu = menubar.addMenu("Ajuda")
        act_shortcuts = QAction("Atalhos do Teclado", self)
        act_shortcuts.triggered.connect(self._show_shortcuts)
        help_menu.addAction(act_shortcuts)

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # --- BARRA LATERAL ---
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(275)
        side_layout = QVBoxLayout(self.sidebar)
        side_layout.setContentsMargins(14, 16, 14, 14)
        side_layout.setSpacing(10)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)

        self.side_logo = QLabel()
        self.side_logo.setPixmap(load_kerigma_pixmap(32))
        self.side_logo.setFixedSize(32, 32)
        brand_row.addWidget(self.side_logo)

        brand_text_col = QVBoxLayout()
        brand_text_col.setSpacing(0)
        brand_title = QLabel("KERIGMA IA")
        brand_title.setObjectName("BrandTitle")
        brand_sub = QLabel("Kerigma OS • Offline")
        brand_sub.setObjectName("BrandSub")
        brand_text_col.addWidget(brand_title)
        brand_text_col.addWidget(brand_sub)
        brand_row.addLayout(brand_text_col)
        brand_row.addStretch(1)
        side_layout.addLayout(brand_row)

        self.btn_new_chat = QPushButton("+  Nova Conversa")
        self.btn_new_chat.setObjectName("PrimaryBtn")
        self.btn_new_chat.setCursor(Qt.PointingHandCursor)
        self.btn_new_chat.clicked.connect(self.start_new_chat)
        side_layout.addWidget(self.btn_new_chat)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("SearchBox")
        self.search_input.setPlaceholderText("Buscar conversas...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(lambda: self._reload_sidebar(select_conv_id=self.current_conv_id))
        side_layout.addWidget(self.search_input)

        hist_label = QLabel("Histórico")
        hist_label.setObjectName("SectionLabel")
        side_layout.addWidget(hist_label)

        self.chat_list = QListWidget()
        self.chat_list.setObjectName("ChatList")
        self.chat_list.itemClicked.connect(self._on_select_conversation)
        side_layout.addWidget(self.chat_list, 1)

        side_actions = QHBoxLayout()
        side_actions.setSpacing(6)

        self.btn_memory = QPushButton("Memória")
        self.btn_memory.setObjectName("SecondaryBtn")
        self.btn_memory.setToolTip("Editar memória persistente (Ctrl+,)")
        self.btn_memory.setCursor(Qt.PointingHandCursor)
        self.btn_memory.clicked.connect(self._open_memory_dialog)
        side_actions.addWidget(self.btn_memory)

        self.btn_export = QPushButton("Exportar")
        self.btn_export.setObjectName("SecondaryBtn")
        self.btn_export.setToolTip("Exportar conversa atual (Ctrl+E)")
        self.btn_export.setCursor(Qt.PointingHandCursor)
        self.btn_export.clicked.connect(self._export_conversation)
        side_actions.addWidget(self.btn_export)

        self.btn_delete = QPushButton("Excluir")
        self.btn_delete.setObjectName("DangerBtn")
        self.btn_delete.setToolTip("Apagar conversa atual")
        self.btn_delete.setCursor(Qt.PointingHandCursor)
        self.btn_delete.clicked.connect(self._delete_current_chat)
        side_actions.addWidget(self.btn_delete)

        side_layout.addLayout(side_actions)
        main_layout.addWidget(self.sidebar)

        # --- ÁREA PRINCIPAL ---
        chat_area = QWidget()
        chat_area.setObjectName("ChatArea")
        chat_layout = QVBoxLayout(chat_area)
        chat_layout.setContentsMargins(20, 14, 20, 16)
        chat_layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)

        self.btn_sidebar_toggle = QPushButton("☰")
        self.btn_sidebar_toggle.setObjectName("IconBtn")
        self.btn_sidebar_toggle.setFixedSize(34, 32)
        self.btn_sidebar_toggle.setToolTip("Mostrar / Ocultar barra lateral (Ctrl+B)")
        self.btn_sidebar_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_sidebar_toggle.clicked.connect(self._toggle_sidebar)
        header.addWidget(self.btn_sidebar_toggle)

        status_pill = QFrame()
        status_pill.setObjectName("StatusPill")
        pill_layout = QHBoxLayout(status_pill)
        pill_layout.setContentsMargins(10, 4, 12, 4)
        pill_layout.setSpacing(6)

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #f59e0b; font-size: 12px;")
        pill_layout.addWidget(self.status_dot)

        self.status_label = QLabel("Conectando ao Ollama local...")
        self.status_label.setObjectName("StatusLabel")
        pill_layout.addWidget(self.status_label)
        header.addWidget(status_pill)

        header.addStretch(1)

        self.model_combo = QComboBox()
        self.model_combo.setObjectName("ModelCombo")
        self.model_combo.setMinimumWidth(185)
        self.model_combo.currentTextChanged.connect(self._update_welcome_model_badge)
        header.addWidget(self.model_combo)

        self.btn_models = QPushButton("+")
        self.btn_models.setObjectName("IconBtn")
        self.btn_models.setFixedSize(34, 32)
        self.btn_models.setToolTip("Baixar ou gerenciar modelos locais (Ctrl+M)")
        self.btn_models.setCursor(Qt.PointingHandCursor)
        self.btn_models.clicked.connect(lambda: self._open_model_manager(first_run=False))
        header.addWidget(self.btn_models)

        self.btn_refresh = QPushButton("↻")
        self.btn_refresh.setObjectName("IconBtn")
        self.btn_refresh.setFixedSize(34, 32)
        self.btn_refresh.setToolTip("Recarregar modelos locais (F5)")
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.clicked.connect(self._connect_ollama)
        header.addWidget(self.btn_refresh)

        self.btn_theme = QPushButton("◐")
        self.btn_theme.setObjectName("IconBtn")
        self.btn_theme.setFixedSize(34, 32)
        self.btn_theme.setToolTip("Alternar tema Sequoia Escuro / Claro (Ctrl+Shift+T)")
        self.btn_theme.setCursor(Qt.PointingHandCursor)
        self.btn_theme.clicked.connect(self._toggle_theme)
        header.addWidget(self.btn_theme)

        chat_layout.addLayout(header)

        self.view_stack = QStackedWidget()

        welcome_page = QFrame()
        welcome_page.setObjectName("ChatView")
        w_layout = QVBoxLayout(welcome_page)
        w_layout.setAlignment(Qt.AlignCenter)
        w_layout.setSpacing(12)

        self.welcome_logo = QLabel()
        self.welcome_logo.setPixmap(load_kerigma_pixmap(84))
        self.welcome_logo.setAlignment(Qt.AlignCenter)
        w_layout.addWidget(self.welcome_logo)

        w_title = QLabel("KERIGMA IA")
        w_title.setObjectName("WelcomeTitle")
        w_title.setAlignment(Qt.AlignCenter)
        w_layout.addWidget(w_title)

        self.welcome_badge = QLabel("Procurando modelo local...")
        self.welcome_badge.setObjectName("WelcomeBadge")
        self.welcome_badge.setAlignment(Qt.AlignCenter)
        w_layout.addWidget(self.welcome_badge)

        w_desc = QLabel("Conversas salvas automaticamente no seu PC • 100% offline")
        w_desc.setObjectName("WelcomeDesc")
        w_desc.setAlignment(Qt.AlignCenter)
        w_layout.addWidget(w_desc)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(10)
        chips_row.setAlignment(Qt.AlignCenter)
        suggestions = [
            ("Resumir um texto", "Resuma o texto abaixo nos pontos principais:\n"),
            ("Ajudar com código", "Me ajude a resolver um problema de programação em "),
            ("Criar um roteiro", "Crie um passo a passo organizado sobre ")
        ]
        for label, prompt_prefix in suggestions:
            chip = QPushButton(label)
            chip.setObjectName("SuggestionChip")
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda checked=False, p=prompt_prefix: self._apply_suggestion(p))
            chips_row.addWidget(chip)

        w_layout.addSpacing(8)
        w_layout.addLayout(chips_row)
        self.view_stack.addWidget(welcome_page)

        self.chat_view = QTextBrowser()
        self.chat_view.setObjectName("ChatView")
        self.chat_view.setOpenExternalLinks(True)
        self.view_stack.addWidget(self.chat_view)

        chat_layout.addWidget(self.view_stack, 1)

        input_frame = QFrame()
        input_frame.setObjectName("InputFrame")
        input_layout = QHBoxLayout(input_frame)
        input_layout.setContentsMargins(12, 8, 10, 8)
        input_layout.setSpacing(10)

        self.input_box = ChatInputBox()
        self.input_box.setObjectName("InputBox")
        self.input_box.setPlaceholderText("Mensagem para a Kerigma IA... (Enter envia • Shift+Enter quebra linha)")
        self.input_box.setFixedHeight(64)
        self.input_box.submit_pressed.connect(self.send_message)
        input_layout.addWidget(self.input_box, 1)

        self.btn_send = QPushButton("Enviar")
        self.btn_send.setObjectName("PrimaryBtn")
        self.btn_send.setFixedSize(96, 42)
        self.btn_send.setCursor(Qt.PointingHandCursor)
        self.btn_send.clicked.connect(self._on_send_or_stop)
        input_layout.addWidget(self.btn_send)

        chat_layout.addWidget(input_frame)
        main_layout.addWidget(chat_area, 1)

    def _palette(self) -> dict:
        return THEMES[self.theme_name]

    def _apply_styles(self):
        c = self._palette()
        self.setStyleSheet(f"""
            QMainWindow, #ChatArea {{
                background-color: {c['window_bg']};
                color: {c['text']};
                font-family: Inter, Roboto, sans-serif;
            }}
            #Sidebar {{
                background-color: {c['sidebar_bg']};
                border-right: 1px solid {c['border']};
            }}
            #BrandTitle {{
                color: {c['text']};
                font-size: 14px;
                font-weight: 700;
                letter-spacing: 2.5px;
            }}
            #BrandSub {{ color: {c['text_muted']}; font-size: 11px; }}
            #SectionLabel {{
                color: {c['text_muted']};
                font-size: 11px;
                font-weight: 600;
                text-transform: uppercase;
                padding-top: 4px;
            }}
            #SearchBox {{
                background-color: {c['input_bg']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 9px;
                padding: 6px 10px;
                font-size: 12px;
            }}
            #SearchBox:focus {{ border: 1px solid {c['accent']}; }}
            #StatusPill {{
                background-color: {c['surface']};
                border: 1px solid {c['border']};
                border-radius: 14px;
            }}
            #StatusLabel {{ color: {c['text_muted']}; font-size: 12px; }}
            #ChatList {{
                background-color: transparent;
                border: none;
                outline: none;
                color: {c['text']};
                font-size: 13px;
            }}
            #ChatList::item {{ padding: 9px 10px; border-radius: 9px; margin-bottom: 3px; }}
            #ChatList::item:hover {{ background-color: {c['surface_hover']}; }}
            #ChatList::item:selected {{
                background-color: {c['accent_soft']};
                color: {c['text']};
                font-weight: 600;
            }}
            #ChatView {{
                background-color: {c['window_bg']};
                border: 1px solid {c['border']};
                border-radius: 16px;
                padding: 14px;
            }}
            #WelcomeTitle {{
                color: {c['text']};
                font-size: 26px;
                font-weight: 300;
                letter-spacing: 6px;
            }}
            #WelcomeBadge {{
                color: {c['ai_label']};
                background-color: {c['accent_soft']};
                border-radius: 12px;
                padding: 5px 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            #WelcomeDesc {{ color: {c['text_muted']}; font-size: 13px; }}
            #SuggestionChip {{
                background-color: {c['surface']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 14px;
                padding: 8px 14px;
                font-size: 12px;
            }}
            #SuggestionChip:hover {{
                background-color: {c['surface_hover']};
                border: 1px solid {c['accent']};
            }}
            #InputFrame {{
                background-color: {c['input_bg']};
                border: 1px solid {c['border']};
                border-radius: 16px;
            }}
            #InputBox {{
                background-color: transparent;
                border: none;
                color: {c['text']};
                font-size: 14px;
            }}
            #ModelCombo {{
                background-color: {c['surface']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 9px;
                padding: 5px 10px;
                font-size: 12px;
            }}
            #ModelCombo QAbstractItemView {{
                background-color: {c['surface']};
                color: {c['text']};
                selection-background-color: {c['accent']};
                selection-color: #ffffff;
            }}
            #PrimaryBtn {{
                background-color: {c['accent']};
                color: #ffffff;
                border: none;
                border-radius: 10px;
                padding: 9px 14px;
                font-size: 13px;
                font-weight: 600;
            }}
            #PrimaryBtn:hover {{ background-color: {c['accent_hover']}; }}
            #PrimaryBtn:disabled {{ background-color: {c['border']}; color: {c['text_muted']}; }}
            #SecondaryBtn, #IconBtn {{
                background-color: {c['surface']};
                color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: 9px;
                padding: 6px 8px;
                font-size: 12px;
            }}
            #SecondaryBtn:hover, #IconBtn:hover {{ background-color: {c['surface_hover']}; }}
            #DangerBtn {{
                background-color: {c['danger_bg']};
                color: {c['danger_fg']};
                border: 1px solid {c['danger_border']};
                border-radius: 9px;
                padding: 6px 8px;
                font-size: 12px;
            }}
            #DangerBtn:hover {{ background-color: {c['danger_hover']}; }}
            QScrollBar:vertical {{ background: transparent; width: 8px; }}
            QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px; }}
        """)

    # --------------------------------------------------------------------------
    # AÇÕES DOS MENUS E GERENCIADOR DE MODELOS
    # --------------------------------------------------------------------------
    def _open_model_manager(self, first_run: bool = False):
        if self.stream_worker and self.stream_worker.isRunning():
            return
        dlg = ModelManagerDialog(self.installed_models, self._palette(), first_run=first_run, parent=self)
        dlg.models_changed.connect(self._on_models_changed)
        dlg.exec_()

    def _on_models_changed(self, newly_pulled: str):
        self._preferred_model_after_reload = newly_pulled
        self._connect_ollama()

    def _toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.storage.set_setting("theme", self.theme_name)
        self._apply_styles()
        if self.current_messages:
            self._render_full_conversation()

    def _toggle_sidebar(self):
        self.sidebar.setVisible(not self.sidebar.isVisible())

    def _apply_suggestion(self, prefix: str):
        self.input_box.setPlainText(prefix)
        cursor = self.input_box.textCursor()
        cursor.movePosition(cursor.End)
        self.input_box.setTextCursor(cursor)
        self.input_box.setFocus()

    def _open_memory_dialog(self):
        dlg = MemoryDialog(self.storage.get_setting("memory", ""), self._palette(), self)
        if dlg.exec_() == QDialog.Accepted:
            self.storage.set_setting("memory", dlg.memory_text())
            self._flash_status("Memória persistente salva")

    def _open_about_dialog(self):
        dlg = AboutDialog(self._palette(), self)
        dlg.exec_()

    def _show_shortcuts(self):
        QMessageBox.information(
            self,
            "Atalhos do Teclado — Kerigma IA",
            "Ctrl + N  —  Nova conversa\n"
            "Ctrl + M  —  Gerenciar / Baixar modelos locais\n"
            "Ctrl + E  —  Exportar conversa (.md / .txt)\n"
            "Ctrl + B  —  Mostrar / Ocultar barra lateral\n"
            "Ctrl + ,  —  Memória persistente\n"
            "Ctrl + Shift + T  —  Alternar tema Escuro / Claro\n"
            "Ctrl + Shift + C  —  Copiar última resposta\n"
            "F5  —  Recarregar modelos locais\n"
            "Enter / Shift + Enter  —  Enviar / Quebrar linha"
        )

    def _copy_last_reply(self):
        for msg in reversed(self.current_messages):
            if msg["role"] == "assistant":
                QApplication.clipboard().setText(msg["content"])
                self._flash_status("Última resposta copiada")
                return
        self._flash_status("Nenhuma resposta para copiar")

    def _export_conversation(self):
        if not self.current_messages:
            QMessageBox.information(self, "Exportar Conversa", "Abra ou inicie uma conversa antes de exportar.")
            return

        conv = self.storage.get_conversation(self.current_conv_id) if self.current_conv_id else None
        title = conv[1] if conv else "Conversa Kerigma IA"
        model = conv[2] if conv else self.model_combo.currentText()
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", title).strip("_")[:40] or "conversa-kerigma-ia"

        default_path = os.path.expanduser(f"~/Documentos/{safe_name}.md")
        if not os.path.isdir(os.path.dirname(default_path)):
            default_path = os.path.expanduser(f"~/{safe_name}.md")

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar Conversa",
            default_path,
            "Markdown (*.md);;Texto Simples (*.txt)"
        )
        if not file_path:
            return

        lines = [
            f"# {title}",
            f"- Modelo: {model}",
            f"- Exportado em: {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
            ""
        ]
        for msg in self.current_messages:
            who = "Você" if msg["role"] == "user" else "Kerigma IA"
            stamp = msg.get("created_at", "")[:16]
            lines.append(f"### {who} ({stamp})" if stamp else f"### {who}")
            lines.append(msg["content"])
            lines.append("")

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            self._flash_status(f"Exportado: {os.path.basename(file_path)}")
        except Exception as exc:
            QMessageBox.critical(self, "Erro ao Exportar", str(exc))

    def _flash_status(self, message: str):
        old_text = self.status_label.text()
        self.status_label.setText(f"✓ {message}")
        QTimer.singleShot(2500, lambda: self.status_label.setText(old_text))

    # --------------------------------------------------------------------------
    # CONEXÃO COM OLLAMA (SEM BAIXAR NADA SE JÁ EXISTIR MODELO INSTALADO)
    # --------------------------------------------------------------------------
    def _connect_ollama(self):
        self.status_dot.setStyleSheet("color: #f59e0b; font-size: 12px;")
        self.status_label.setText("Conectando ao Ollama local...")
        self.conn_worker = OllamaConnectWorker()
        self.conn_worker.loaded.connect(self._on_ollama_loaded)
        self.conn_worker.start()

    def _on_ollama_loaded(self, online: bool, models: list, status_msg: str):
        self.installed_models = list(models)
        self.model_combo.clear()

        if online and models:
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 12px;")
            self.status_label.setText(f"{status_msg} • {len(models)} modelo(s)")
            self.model_combo.addItems(models)

            # Prioriza modelo recém-baixado; senão prioriza Gemma já instalado
            selected = False
            if self._preferred_model_after_reload:
                for idx, name in enumerate(models):
                    if name == self._preferred_model_after_reload or name.startswith(self._preferred_model_after_reload + ":"):
                        self.model_combo.setCurrentIndex(idx)
                        selected = True
                        break
                self._preferred_model_after_reload = ""

            if not selected:
                for idx, name in enumerate(models):
                    if "gemma" in name.lower():
                        self.model_combo.setCurrentIndex(idx)
                        break

            self._first_run_checked = True
        elif online:
            self.status_dot.setStyleSheet("color: #f59e0b; font-size: 12px;")
            self.status_label.setText("Nenhum modelo baixado — escolha um para começar")
            if not self._first_run_checked:
                self._first_run_checked = True
                QTimer.singleShot(250, lambda: self._open_model_manager(first_run=True))
        else:
            self.status_dot.setStyleSheet("color: #ef4444; font-size: 12px;")
            self.status_label.setText(status_msg)

        self._update_welcome_model_badge(self.model_combo.currentText())

    def _update_welcome_model_badge(self, model_name: str):
        if model_name:
            self.welcome_badge.setText(f"Modelo local pronto: {model_name}")
        else:
            self.welcome_badge.setText("Clique no botão '+' no topo para escolher uma IA local")

    # --------------------------------------------------------------------------
    # HISTÓRICO DE CONVERSAS
    # --------------------------------------------------------------------------
    def _reload_sidebar(self, select_conv_id=None):
        self.chat_list.clear()
        convs = self.storage.list_conversations(self.search_input.text())
        for conv_id, title, model, updated_at in convs:
            short_date = updated_at[:16]
            item = QListWidgetItem(f"{title}\n{short_date}")
            item.setData(Qt.UserRole, (conv_id, model))
            self.chat_list.addItem(item)
            if select_conv_id == conv_id:
                self.chat_list.setCurrentItem(item)

    def start_new_chat(self):
        if self.stream_worker and self.stream_worker.isRunning():
            return
        self.current_conv_id = None
        self.current_messages = []
        self.chat_list.clearSelection()
        self.view_stack.setCurrentIndex(0)
        self.input_box.setFocus()

    def _on_select_conversation(self, item: QListWidgetItem):
        if self.stream_worker and self.stream_worker.isRunning():
            return
        conv_id, saved_model = item.data(Qt.UserRole)
        self.current_conv_id = conv_id
        self.current_messages = self.storage.get_messages(conv_id)

        if saved_model:
            idx = self.model_combo.findText(saved_model)
            if idx >= 0:
                self.model_combo.setCurrentIndex(idx)

        self._render_full_conversation()

    def _delete_current_chat(self):
        if self.stream_worker and self.stream_worker.isRunning():
            return
        if self.current_conv_id is None:
            return
        reply = QMessageBox.question(
            self,
            "Excluir Conversa",
            "Deseja apagar permanentemente esta conversa do histórico?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.storage.delete_conversation(self.current_conv_id)
            self.current_conv_id = None
            self.current_messages = []
            self._reload_sidebar()
            self.view_stack.setCurrentIndex(0)

    # --------------------------------------------------------------------------
    # RENDERIZAÇÃO E CHAT EM STREAMING
    # --------------------------------------------------------------------------
    def _render_full_conversation(self):
        if not self.current_messages:
            self.view_stack.setCurrentIndex(0)
            return
        self.view_stack.setCurrentIndex(1)
        palette = self._palette()
        blocks = [
            render_message_bubble(m["role"], m["content"], palette, m.get("created_at", "")[11:16])
            for m in self.current_messages
        ]
        self.base_html = "".join(blocks)
        self.chat_view.setHtml(self.base_html)
        self._scroll_to_bottom()

    def _scroll_to_bottom(self):
        vsb = self.chat_view.verticalScrollBar()
        vsb.setValue(vsb.maximum())

    def _on_send_or_stop(self):
        if self.stream_worker and self.stream_worker.isRunning():
            self.stream_worker.request_stop()
            self.btn_send.setText("Parando...")
            self.btn_send.setEnabled(False)
        else:
            self.send_message()

    def send_message(self):
        if self.stream_worker and self.stream_worker.isRunning():
            return

        text = self.input_box.toPlainText().strip()
        if not text:
            return

        model = self.model_combo.currentText().strip()
        if not model:
            self._open_model_manager(first_run=True)
            return

        self.input_box.clear()
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if self.current_conv_id is None:
            title = text.replace("\n", " ")[:40]
            if len(text) > 40:
                title += "..."
            self.current_conv_id = self.storage.create_conversation(title, model)
            self._reload_sidebar(select_conv_id=self.current_conv_id)
        else:
            self.storage.update_conversation_meta(self.current_conv_id, model=model)

        self.storage.add_message(self.current_conv_id, "user", text)
        self.current_messages.append({"role": "user", "content": text, "created_at": now_str})
        self._render_full_conversation()

        api_messages = []
        memory = self.storage.get_setting("memory", "")
        if memory:
            api_messages.append({"role": "system", "content": memory})
        for msg in self.current_messages:
            api_messages.append({"role": msg["role"], "content": msg["content"]})

        self.stream_buffer = ""
        self.stream_dirty = True
        self.btn_send.setText("Parar")
        self.chat_list.setEnabled(False)
        self.btn_new_chat.setEnabled(False)
        self.model_combo.setEnabled(False)
        self.btn_models.setEnabled(False)

        self.stream_timer.start()
        self.stream_worker = ChatStreamWorker(model, api_messages)
        self.stream_worker.token_received.connect(self._on_token)
        self.stream_worker.finished_reply.connect(self._on_finished)
        self.stream_worker.error_occurred.connect(self._on_error)
        self.stream_worker.start()

    def _on_token(self, piece: str):
        self.stream_buffer += piece
        self.stream_dirty = True

    def _flush_stream_ui(self):
        if not self.stream_dirty:
            return
        self.stream_dirty = False
        preview = self.stream_buffer if self.stream_buffer else "Pensando..."
        self.chat_view.setHtml(
            self.base_html + render_message_bubble("assistant", preview, self._palette())
        )
        self._scroll_to_bottom()

    def _finish_ui_state(self):
        self.stream_timer.stop()
        self.btn_send.setText("Enviar")
        self.btn_send.setEnabled(True)
        self.chat_list.setEnabled(True)
        self.btn_new_chat.setEnabled(True)
        self.model_combo.setEnabled(True)
        self.btn_models.setEnabled(True)
        self.input_box.setFocus()

    def _on_finished(self, full_reply: str):
        self._finish_ui_state()
        reply_clean = full_reply.strip() or "(Resposta interrompida)"
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if self.current_conv_id is not None:
            self.storage.add_message(self.current_conv_id, "assistant", reply_clean)
        self.current_messages.append({"role": "assistant", "content": reply_clean, "created_at": now_str})
        self._render_full_conversation()
        self._reload_sidebar(select_conv_id=self.current_conv_id)

    def _on_error(self, err_msg: str):
        self._finish_ui_state()
        QMessageBox.critical(self, "Erro na Kerigma IA", err_msg)
        self._render_full_conversation()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Kerigma IA")
    app.setApplicationDisplayName("Kerigma IA")
    app.setWindowIcon(QIcon(load_kerigma_pixmap(128)))
    window = KerigmaIAWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
