import json
import os
import sys
from typing import Dict, Optional

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def _detect_paths() -> Dict[str, str]:
    """Detecta o caminho do executável compilado e/ou do script main.py."""
    if getattr(sys, "frozen", False):
        exe_path = os.path.abspath(sys.executable)
        base_dir = os.path.dirname(exe_path)
        main_py = os.path.abspath(os.path.join(base_dir, "main.py"))
        return {"exe": exe_path, "main_py": main_py, "is_frozen": "1"}

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    main_py = os.path.abspath(os.path.join(project_root, "main.py"))
    exe_name = "UpdateProject.exe" if os.name == "nt" else "UpdateProject"
    exe_path = os.path.abspath(os.path.join(project_root, "dist", "UpdateProject", exe_name))
    return {"exe": exe_path, "main_py": main_py, "is_frozen": "0"}


def build_mcp_config_dict(mode: Optional[str] = None) -> Dict[str, object]:
    """
    Monta o dicionário padrão mcpServers pronto para colar no Antigravity,
    Claude Desktop, Cursor ou VS Code (Kilo Code).
    mode: 'exe' ou 'python' (padrão automático conforme execução atual).
    """
    paths = _detect_paths()
    effective_mode = mode or ("exe" if paths["is_frozen"] == "1" else "python")

    if effective_mode == "exe":
        command = paths["exe"].replace("\\", "/")
        args = ["--mcp"]
    else:
        command = "python"
        args = [paths["main_py"].replace("\\", "/"), "--mcp"]

    return {
        "mcpServers": {
            "update-project": {
                "command": command,
                "args": args,
            }
        }
    }


def build_mcp_config_json(mode: Optional[str] = None) -> str:
    """Retorna o JSON formatado de configuração do servidor MCP."""
    return json.dumps(build_mcp_config_dict(mode=mode), ensure_ascii=False, indent=2)


class McpConfigWidget(QWidget):
    """Aba dedicada à configuração e cópia rápida do servidor MCP integrado."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel("Integração Direta com IAs via MCP (Model Context Protocol)")
        title.setStyleSheet("font-size: 14px; font-weight: bold;")
        layout.addWidget(title)

        intro = QLabel(
            "Conecte o Update-Project diretamente ao Antigravity, Claude Desktop, Cursor ou VS Code (Kilo Code) "
            "sem precisar de API Key e sem gerar arquivos .txt no disco. A IA consulta a árvore, estatísticas "
            "e módulos do seu projeto diretamente em memória."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        # Seletor de modo (Executável vs Python)
        mode_layout = QHBoxLayout()
        lbl_mode = QLabel("Modo de execução:")
        lbl_mode.setStyleSheet("font-weight: bold;")
        self.combo_mode = QComboBox()
        self.combo_mode.addItem("Executável compilado (UpdateProject.exe — não precisa de Python)", "exe")
        self.combo_mode.addItem("Python local (python main.py --mcp)", "python")

        if not getattr(sys, "frozen", False):
            self.combo_mode.setCurrentIndex(1)

        self.combo_mode.currentIndexChanged.connect(self._refresh_json)
        mode_layout.addWidget(lbl_mode)
        mode_layout.addWidget(self.combo_mode, 1)
        layout.addLayout(mode_layout)

        # Área de texto somente leitura com o JSON pronto
        self.txt_json = QPlainTextEdit()
        self.txt_json.setReadOnly(True)
        mono_font = QFont("Consolas", 10)
        mono_font.setStyleHint(QFont.Monospace)
        self.txt_json.setFont(mono_font)
        self.txt_json.setMinimumHeight(170)
        layout.addWidget(self.txt_json)

        # Botão de cópia + feedback
        action_layout = QHBoxLayout()
        self.btn_copy = QPushButton("📋 Copiar JSON MCP")
        self.btn_copy.setFixedWidth(220)
        self.btn_copy.setStyleSheet("background-color: #2e8b57; color: white; font-weight: bold;")
        self.btn_copy.clicked.connect(self.copy_json)

        self.lbl_feedback = QLabel("")
        action_layout.addWidget(self.btn_copy)
        action_layout.addWidget(self.lbl_feedback, 1)
        layout.addLayout(action_layout)

        # Resumo rápido das ferramentas expostas e passos
        guide = QLabel(
            "<b>Como conectar:</b><br>"
            "1. Clique em <b>Copiar JSON MCP</b> acima.<br>"
            "2. Cole no arquivo de configuração MCP da sua IA (<code>mcp_config.json</code> no Antigravity, "
            "<code>claude_desktop_config.json</code> no Claude Desktop ou configuração MCP do Cursor/VS Code).<br>"
            "3. Reinicie/recarregue o MCP e peça à IA para inspecionar seu projeto.<br><br>"
            "<b>Ferramentas disponíveis para a IA:</b><br>"
            "• <code>get_project_tree</code> — Árvore hierárquica filtrada por perfil (audit/dist) e subpastas.<br>"
            "• <code>get_project_stats</code> — Contagem por extensão, tamanho total e maiores arquivos.<br>"
            "• <code>list_project_files</code> — Lista limpa de caminhos relativos do projeto.<br>"
            "• <code>get_module_context</code> — Código-fonte consolidado em memória por módulo (sem gerar .txt)."
        )
        guide.setWordWrap(True)
        layout.addWidget(guide)
        layout.addStretch()

        self._refresh_json()

    def _refresh_json(self):
        mode = self.combo_mode.currentData() or "python"
        self.txt_json.setPlainText(build_mcp_config_json(mode=mode))

    def copy_json(self):
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.txt_json.toPlainText())
        self.lbl_feedback.setText("✅ JSON copiado para a área de transferência!")
        QTimer.singleShot(3000, lambda: self.lbl_feedback.setText(""))
