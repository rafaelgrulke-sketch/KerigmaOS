#!/usr/bin/env python3
# ==============================================================================
# KERIGMA IA - INTERFACE GRÁFICA LOCAL PARA OLLAMA (COM HISTÓRICO E MEMÓRIA)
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
    QComboBox, QLabel, QDialog, QDialogButtonBox, QMessageBox, QFrame
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer

OLLAMA_URL = "http://127.0.0.1:11434"
DATA_DIR = os.path.expanduser("~/.local/share/kerigma-ia")
DB_PATH = os.path.join(DATA_DIR, "history.db")


# ------------------------------------------------------------------------------
# BANCO DE DADOS LOCAL (HISTÓRICO DE CONVERSAS + MEMÓRIA PERSISTENTE)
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

    def list_conversations(self):
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT id, title, model, updated_at FROM conversations ORDER BY updated_at DESC, id DESC"
            )
            return cur.fetchall()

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

    def get_memory(self) -> str:
        with self._connect() as conn:
            cur = conn.execute("SELECT value FROM settings WHERE key='memory'")
            row = cur.fetchone()
            return row[0] if row else ""

    def set_memory(self, text: str):
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES ('memory', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (text,)
            )


# ------------------------------------------------------------------------------
# THREADS DE REDE (CONEXÃO COM OLLAMA E STREAMING SEM TRAVAR A INTERFACE)
# ------------------------------------------------------------------------------
class OllamaConnectWorker(QThread):
    loaded = pyqtSignal(bool, list, str)

    def run(self):
        models = self._fetch_models()
        if models is not None:
            self.loaded.emit(True, models, "Conectado ao Ollama local")
            return

        # Tenta iniciar o serviço local caso esteja parado (sem baixar nenhum modelo)
        ollama_bin = shutil.which("ollama")
        if not ollama_bin:
            self.loaded.emit(False, [], "Ollama não encontrado no sistema")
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
                self.loaded.emit(True, models, "Conectado ao Ollama local")
                return

        self.loaded.emit(False, [], "Motor Ollama offline (porta 11434 não respondeu)")

    def _fetch_models(self):
        try:
            resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=2)
            if resp.status_code == 200:
                data = resp.json()
                return [m["name"] for m in data.get("models", []) if "name" in m]
        except Exception:
            pass
        return None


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
# FORMATAÇÃO HTML LIMPA PARA O CHAT
# ------------------------------------------------------------------------------
def format_markdown_to_html(text: str) -> str:
    parts = re.split(r"```(?:[a-zA-Z0-9_+-]*)\n?(.*?)```", text, flags=re.DOTALL)
    out = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            code_escaped = html.escape(part.strip("\n"))
            out.append(
                f'<pre style="background-color:#0b1120; color:#e2e8f0; '
                f'padding:10px; border-radius:8px; font-family:monospace; '
                f'white-space:pre-wrap; margin:8px 0;">{code_escaped}</pre>'
            )
        else:
            escaped = html.escape(part)
            escaped = re.sub(
                r"`([^`]+)`",
                r'<code style="background-color:#0b1120; color:#5eead4; padding:2px 5px; border-radius:4px;">\1</code>',
                escaped
            )
            escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
            escaped = escaped.replace("\n", "<br>")
            out.append(escaped)
    return "".join(out)


def render_message_bubble(role: str, content: str) -> str:
    body = format_markdown_to_html(content)
    if role == "user":
        return f"""
        <table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:12px;">
            <tr>
                <td width="18%"></td>
                <td width="82%" align="right">
                    <div style="background-color:#0f4c5c; color:#f8fafc; padding:11px 15px;
                                border-radius:14px; text-align:left; font-size:14px; line-height:1.45;">
                        <div style="font-size:11px; color:#99f6e4; font-weight:bold; margin-bottom:4px;">Você</div>
                        {body}
                    </div>
                </td>
            </tr>
        </table>
        """
    return f"""
    <table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:12px;">
        <tr>
            <td width="86%" align="left">
                <div style="background-color:#172033; color:#e2e8f0; padding:12px 15px;
                            border-radius:14px; text-align:left; font-size:14px; line-height:1.5;">
                    <div style="font-size:11px; color:#38bdf8; font-weight:bold; margin-bottom:4px;">Kerigma IA</div>
                    {body}
                </div>
            </td>
            <td width="14%"></td>
        </tr>
    </table>
    """


# ------------------------------------------------------------------------------
# WIDGETS AUXILIARES (CAMPO DE MENSAGEM + DIÁLOGO DE MEMÓRIA)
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
    def __init__(self, current_memory: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Memória Persistente — Kerigma IA")
        self.resize(520, 340)
        self.setStyleSheet("""
            QDialog { background-color: #0f172a; color: #f8fafc; }
            QLabel { color: #cbd5e1; font-size: 13px; }
            QTextEdit {
                background-color: #1e293b; color: #f8fafc; border: 1px solid #334155;
                border-radius: 10px; padding: 10px; font-size: 13px;
            }
            QPushButton {
                background-color: #0d9488; color: #ffffff; border: none;
                border-radius: 8px; padding: 7px 16px; font-weight: bold;
            }
            QPushButton:hover { background-color: #14b8a6; }
        """)

        layout = QVBoxLayout(self)
        info = QLabel(
            "Escreva fatos ou preferências que a Kerigma IA deve lembrar em todas as conversas\n"
            "(ex.: seu nome, idioma preferido, projetos ou estilo de resposta):"
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.editor = QTextEdit()
        self.editor.setPlaceholderText("Ex.: Responda sempre em português do Brasil de forma direta e objetiva.")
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


# ------------------------------------------------------------------------------
# JANELA PRINCIPAL DO KERIGMA IA
# ------------------------------------------------------------------------------
class KerigmaIAWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Kerigma IA")
        self.resize(1060, 680)
        self.setMinimumSize(780, 520)

        self.storage = ChatStorage(DB_PATH)
        self.current_conv_id = None
        self.current_messages = []
        self.stream_worker = None
        self.stream_buffer = ""
        self.stream_dirty = False
        self.base_html = ""

        self.stream_timer = QTimer(self)
        self.stream_timer.setInterval(60)
        self.stream_timer.timeout.connect(self._flush_stream_ui)

        self._build_ui()
        self._apply_styles()
        self._reload_sidebar()
        self._connect_ollama()

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # --- BARRA LATERAL (HISTÓRICO) ---
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(265)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 16, 14, 14)
        side_layout.setSpacing(10)

        brand = QLabel("KERIGMA IA")
        brand.setObjectName("BrandTitle")
        side_layout.addWidget(brand)

        self.btn_new_chat = QPushButton("+  Nova Conversa")
        self.btn_new_chat.setObjectName("PrimaryBtn")
        self.btn_new_chat.setCursor(Qt.PointingHandCursor)
        self.btn_new_chat.clicked.connect(self.start_new_chat)
        side_layout.addWidget(self.btn_new_chat)

        hist_label = QLabel("Conversas Salvas")
        hist_label.setObjectName("SectionLabel")
        side_layout.addWidget(hist_label)

        self.chat_list = QListWidget()
        self.chat_list.setObjectName("ChatList")
        self.chat_list.itemClicked.connect(self._on_select_conversation)
        side_layout.addWidget(self.chat_list, 1)

        side_actions = QHBoxLayout()
        side_actions.setSpacing(8)

        self.btn_memory = QPushButton("Memória")
        self.btn_memory.setObjectName("SecondaryBtn")
        self.btn_memory.setCursor(Qt.PointingHandCursor)
        self.btn_memory.clicked.connect(self._open_memory_dialog)
        side_actions.addWidget(self.btn_memory)

        self.btn_delete = QPushButton("Excluir")
        self.btn_delete.setObjectName("DangerBtn")
        self.btn_delete.setCursor(Qt.PointingHandCursor)
        self.btn_delete.clicked.connect(self._delete_current_chat)
        side_actions.addWidget(self.btn_delete)

        side_layout.addLayout(side_actions)
        main_layout.addWidget(sidebar)

        # --- ÁREA PRINCIPAL DO CHAT ---
        chat_area = QWidget()
        chat_area.setObjectName("ChatArea")
        chat_layout = QVBoxLayout(chat_area)
        chat_layout.setContentsMargins(18, 14, 18, 16)
        chat_layout.setSpacing(12)

        # Cabeçalho com seletor de modelo local já baixado
        header = QHBoxLayout()
        header.setSpacing(10)

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #f59e0b; font-size: 14px;")
        header.addWidget(self.status_dot)

        self.status_label = QLabel("Conectando ao Ollama local...")
        self.status_label.setObjectName("StatusLabel")
        header.addWidget(self.status_label)
        header.addStretch(1)

        model_lbl = QLabel("Modelo local:")
        model_lbl.setObjectName("StatusLabel")
        header.addWidget(model_lbl)

        self.model_combo = QComboBox()
        self.model_combo.setObjectName("ModelCombo")
        self.model_combo.setMinimumWidth(190)
        header.addWidget(self.model_combo)

        self.btn_refresh = QPushButton("↻")
        self.btn_refresh.setObjectName("SecondaryBtn")
        self.btn_refresh.setToolTip("Recarregar modelos locais do Ollama")
        self.btn_refresh.setFixedWidth(36)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.clicked.connect(self._connect_ollama)
        header.addWidget(self.btn_refresh)

        chat_layout.addLayout(header)

        # Área de mensagens
        self.chat_view = QTextBrowser()
        self.chat_view.setObjectName("ChatView")
        self.chat_view.setOpenExternalLinks(True)
        chat_layout.addWidget(self.chat_view, 1)

        # Barra de entrada
        input_frame = QFrame()
        input_frame.setObjectName("InputFrame")
        input_layout = QHBoxLayout(input_frame)
        input_layout.setContentsMargins(10, 8, 10, 8)
        input_layout.setSpacing(10)

        self.input_box = ChatInputBox()
        self.input_box.setObjectName("InputBox")
        self.input_box.setPlaceholderText("Digite sua mensagem... (Enter envia, Shift+Enter quebra linha)")
        self.input_box.setFixedHeight(68)
        self.input_box.submit_pressed.connect(self.send_message)
        input_layout.addWidget(self.input_box, 1)

        self.btn_send = QPushButton("Enviar")
        self.btn_send.setObjectName("PrimaryBtn")
        self.btn_send.setFixedSize(94, 44)
        self.btn_send.setCursor(Qt.PointingHandCursor)
        self.btn_send.clicked.connect(self._on_send_or_stop)
        input_layout.addWidget(self.btn_send)

        chat_layout.addWidget(input_frame)
        main_layout.addWidget(chat_area, 1)

    def _apply_styles(self):
        self.setStyleSheet("""
            QMainWindow, #ChatArea {
                background-color: #0b111d;
                color: #f8fafc;
                font-family: Inter, Roboto, sans-serif;
            }
            #Sidebar {
                background-color: #111827;
                border-right: 1px solid #1f2937;
            }
            #BrandTitle {
                color: #f8fafc;
                font-size: 16px;
                font-weight: 700;
                letter-spacing: 3px;
                padding: 4px 2px 6px 2px;
            }
            #SectionLabel {
                color: #94a3b8;
                font-size: 11px;
                font-weight: 600;
                text-transform: uppercase;
                padding-top: 6px;
            }
            #StatusLabel {
                color: #94a3b8;
                font-size: 12px;
            }
            #ChatList {
                background-color: transparent;
                border: none;
                outline: none;
                color: #cbd5e1;
                font-size: 13px;
            }
            #ChatList::item {
                padding: 10px 10px;
                border-radius: 8px;
                margin-bottom: 3px;
            }
            #ChatList::item:hover {
                background-color: #1e293b;
            }
            #ChatList::item:selected {
                background-color: #0f3d4c;
                color: #ffffff;
                font-weight: 600;
            }
            #ChatView {
                background-color: #0e1626;
                border: 1px solid #1e293b;
                border-radius: 14px;
                padding: 14px;
            }
            #InputFrame {
                background-color: #131c2e;
                border: 1px solid #263349;
                border-radius: 14px;
            }
            #InputBox {
                background-color: transparent;
                border: none;
                color: #f8fafc;
                font-size: 14px;
            }
            #ModelCombo {
                background-color: #162033;
                color: #f8fafc;
                border: 1px solid #2a3952;
                border-radius: 8px;
                padding: 5px 10px;
                font-size: 12px;
            }
            #ModelCombo QAbstractItemView {
                background-color: #162033;
                color: #f8fafc;
                selection-background-color: #0d9488;
            }
            #PrimaryBtn {
                background-color: #0d9488;
                color: #ffffff;
                border: none;
                border-radius: 9px;
                padding: 9px 14px;
                font-size: 13px;
                font-weight: 600;
            }
            #PrimaryBtn:hover { background-color: #14b8a6; }
            #PrimaryBtn:disabled { background-color: #334155; color: #94a3b8; }
            #SecondaryBtn {
                background-color: #1e293b;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 12px;
            }
            #SecondaryBtn:hover { background-color: #293548; }
            #DangerBtn {
                background-color: #2a1822;
                color: #fda4af;
                border: 1px solid #4c1d2e;
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 12px;
            }
            #DangerBtn:hover { background-color: #3f1d2e; }
            QScrollBar:vertical {
                background: transparent;
                width: 8px;
            }
            QScrollBar::handle:vertical {
                background: #334155;
                border-radius: 4px;
            }
        """)

    # --------------------------------------------------------------------------
    # CONEXÃO COM MODELOS LOCAIS JÁ BAIXADOS (SEM BAIXAR NADA DE NOVO)
    # --------------------------------------------------------------------------
    def _connect_ollama(self):
        self.status_dot.setStyleSheet("color: #f59e0b; font-size: 14px;")
        self.status_label.setText("Conectando ao Ollama local...")
        self.conn_worker = OllamaConnectWorker()
        self.conn_worker.loaded.connect(self._on_ollama_loaded)
        self.conn_worker.start()

    def _on_ollama_loaded(self, online: bool, models: list, status_msg: str):
        self.model_combo.clear()
        if online and models:
            self.status_dot.setStyleSheet("color: #22c55e; font-size: 14px;")
            self.status_label.setText(f"{status_msg} ({len(models)} modelo(s) offline)")
            self.model_combo.addItems(models)
            # Seleciona automaticamente o primeiro modelo Gemma já instalado
            for idx, name in enumerate(models):
                if "gemma" in name.lower():
                    self.model_combo.setCurrentIndex(idx)
                    break
        elif online:
            self.status_dot.setStyleSheet("color: #f59e0b; font-size: 14px;")
            self.status_label.setText("Ollama ativo, mas nenhum modelo encontrado.")
        else:
            self.status_dot.setStyleSheet("color: #ef4444; font-size: 14px;")
            self.status_label.setText(status_msg)

        if self.current_conv_id is None and not self.current_messages:
            self._render_welcome_screen()

    # --------------------------------------------------------------------------
    # GERENCIAMENTO DO HISTÓRICO DE CONVERSAS
    # --------------------------------------------------------------------------
    def _reload_sidebar(self, select_conv_id=None):
        self.chat_list.clear()
        convs = self.storage.list_conversations()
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
        self._render_welcome_screen()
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
            self._render_welcome_screen()

    def _open_memory_dialog(self):
        dlg = MemoryDialog(self.storage.get_memory(), self)
        if dlg.exec_() == QDialog.Accepted:
            self.storage.set_memory(dlg.memory_text())

    # --------------------------------------------------------------------------
    # RENDERIZAÇÃO E ENVIO DE MENSAGENS
    # --------------------------------------------------------------------------
    def _render_welcome_screen(self):
        model_name = self.model_combo.currentText() or "nenhum modelo carregado"
        self.base_html = f"""
        <div style="text-align:center; padding-top:110px; color:#94a3b8;">
            <div style="font-size:28px; color:#f8fafc; font-weight:300; letter-spacing:6px;">KERIGMA IA</div>
            <div style="font-size:13px; color:#5eead4; margin-top:8px;">
                Modelo local pronto: <b>{html.escape(model_name)}</b>
            </div>
            <div style="font-size:13px; margin-top:14px;">
                Suas conversas ficam salvas automaticamente na barra lateral esquerda.<br>
                Funciona 100% offline usando a IA já instalada no seu PC.
            </div>
        </div>
        """
        self.chat_view.setHtml(self.base_html)

    def _render_full_conversation(self):
        blocks = [render_message_bubble(m["role"], m["content"]) for m in self.current_messages]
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
            QMessageBox.warning(
                self,
                "Nenhum modelo detectado",
                "O Ollama local não listou nenhum modelo. Clique em '↻' para reconectar."
            )
            return

        self.input_box.clear()

        # Cria nova conversa no banco se ainda não existir
        if self.current_conv_id is None:
            title = text.replace("\n", " ")[:42]
            if len(text) > 42:
                title += "..."
            self.current_conv_id = self.storage.create_conversation(title, model)
            self._reload_sidebar(select_conv_id=self.current_conv_id)
        else:
            self.storage.update_conversation_meta(self.current_conv_id, model=model)

        # Salva mensagem do usuário no banco
        self.storage.add_message(self.current_conv_id, "user", text)
        self.current_messages.append({"role": "user", "content": text})
        self._render_full_conversation()

        # Monta payload com memória persistente + histórico completo da conversa
        api_messages = []
        memory = self.storage.get_memory()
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
        self.chat_view.setHtml(self.base_html + render_message_bubble("assistant", preview))
        self._scroll_to_bottom()

    def _finish_ui_state(self):
        self.stream_timer.stop()
        self.btn_send.setText("Enviar")
        self.btn_send.setEnabled(True)
        self.chat_list.setEnabled(True)
        self.btn_new_chat.setEnabled(True)
        self.model_combo.setEnabled(True)
        self.input_box.setFocus()

    def _on_finished(self, full_reply: str):
        self._finish_ui_state()
        reply_clean = full_reply.strip() or "(Resposta interrompida)"
        if self.current_conv_id is not None:
            self.storage.add_message(self.current_conv_id, "assistant", reply_clean)
        self.current_messages.append({"role": "assistant", "content": reply_clean})
        self._render_full_conversation()
        self._reload_sidebar(select_conv_id=self.current_conv_id)

    def _on_error(self, err_msg: str):
        self._finish_ui_state()
        QMessageBox.critical(self, "Erro na Kerigma IA", err_msg)
        self._render_full_conversation()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Kerigma IA")
    window = KerigmaIAWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
