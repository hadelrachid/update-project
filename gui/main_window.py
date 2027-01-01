import os
from typing import List, Optional, Tuple
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QTreeView, QFileDialog, QMessageBox, QProgressBar,
    QApplication, QStyle, QTabWidget, QComboBox, QCheckBox
)
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtCore import Qt, QTimer

from core.models import FileNode, ExportResult
from core.context_builder import ContextBuilder
from core.scanner import Scanner
from core.report import ReportGenerator
from core.compressor import Compressor
from core.services import ExportProjectService
from core.tokens import format_size_and_tokens
from gui.workers import ScanWorker, ProcessWorker
from version import __version__, __app_name__
from config.settings import is_test_file
from config.profiles import PROFILES, ProfileName
from config.preferences import (
    get_disabled_default_patterns as _compute_disabled_defaults,
    get_last_project_dir,
    load_global_rules,
    load_project_prefs,
    normalize_rel_path,
    save_project_prefs,
    set_last_project_dir,
)
from core.filters import create_file_filter

ROLE_IS_DIR = Qt.UserRole + 2
ROLE_SIZE_BYTES = Qt.UserRole + 3
ROLE_IS_REPORTABLE = Qt.UserRole + 4

class MainWindow(QMainWindow):
    def __init__(
        self,
        default_profile: str = "audit",
        preferences_path: Optional[str] = None,
        auto_restore_last: bool = True,
    ):
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} - Context Packer & Auditor")
        self.resize(850, 620)

        self.root_path = ""
        self.default_profile = default_profile
        self.preferences_path = preferences_path
        self.path_to_item = {}
        style = QApplication.style()
        self.dir_icon = style.standardIcon(QStyle.SP_DirIcon)
        self.file_icon = style.standardIcon(QStyle.SP_FileIcon)
        self.tree_model = QStandardItemModel()
        self.tree_model.setHorizontalHeaderLabels(["Nome do Arquivo/Pasta"])
        self.tree_model.itemChanged.connect(self._on_item_changed)
        
        self.ignore_rows = []
        self._ignore_rules_widget = None
        self._mcp_config_widget = None
        self._pending_ignore_dir = ""

        self._setup_ui()

        if auto_restore_last:
            QTimer.singleShot(0, self._restore_last_project)

    def _restore_last_project(self):
        last_dir = get_last_project_dir(preferences_path=self.preferences_path)
        if last_dir and os.path.isdir(last_dir):
            self._load_project_directory(last_dir)

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        # Tab 1: Compactador e Auditor (carregada imediatamente)
        self.tab_packer = QWidget()
        self._setup_tab_packer()
        self.tabs.addTab(self.tab_packer, "Empacotador e Auditoria")

        # Tab 2: Configurações / Exceções (lazy-loaded ao abrir a aba)
        self.tab_config = QWidget()
        self._tab_config_layout = QVBoxLayout(self.tab_config)
        self.tabs.addTab(self.tab_config, "Regras de Exceção")

        # Tab 3: Integração IA (MCP) (lazy-loaded ao abrir a aba)
        self.tab_mcp = QWidget()
        self._tab_mcp_layout = QVBoxLayout(self.tab_mcp)
        self.tabs.addTab(self.tab_mcp, "Integração IA (MCP)")

        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _on_tab_changed(self, index: int):
        widget = self.tabs.widget(index)
        if widget is self.tab_config:
            self._ensure_tab_config_loaded()
        elif widget is self.tab_mcp:
            self._ensure_tab_mcp_loaded()

    def _ensure_tab_config_loaded(self):
        if self._ignore_rules_widget is None:
            from gui.ignore_rules_widget import IgnoreRulesWidget

            self._ignore_rules_widget = IgnoreRulesWidget(preferences_path=self.preferences_path)
            self._ignore_rules_widget.rules_saved.connect(self._on_rules_saved)
            self._tab_config_layout.addWidget(self._ignore_rules_widget)
            if self._pending_ignore_dir:
                self._ignore_rules_widget.set_directory(self._pending_ignore_dir)
                self._pending_ignore_dir = ""
        return self._ignore_rules_widget

    def _ensure_tab_mcp_loaded(self):
        if self._mcp_config_widget is None:
            from gui.mcp_config_widget import McpConfigWidget

            self._mcp_config_widget = McpConfigWidget()
            self._tab_mcp_layout.addWidget(self._mcp_config_widget)
        return self._mcp_config_widget

    @property
    def ignore_rules_widget(self):
        return self._ensure_tab_config_loaded()

    @property
    def mcp_config_widget(self):
        return self._ensure_tab_mcp_loaded()

    def _setup_tab_packer(self):
        layout = QVBoxLayout(self.tab_packer)

        # Top Bar: Seleção de Pasta
        top_layout = QHBoxLayout()
        self.btn_open = QPushButton("Abrir Pasta do Projeto...")
        self.btn_open.clicked.connect(self.open_project)
        self.lbl_path = QLabel("Nenhuma pasta selecionada.")
        top_layout.addWidget(self.btn_open)
        top_layout.addWidget(self.lbl_path, 1)
        layout.addLayout(top_layout)

        # Profile Bar: Seletor de Perfil (Auditoria vs Distribuição via OCP)
        profile_layout = QHBoxLayout()
        profile_label = QLabel("Perfil:")
        profile_label.setStyleSheet("font-weight: bold;")
        self.combo_profile = QComboBox()
        for p_key, p_obj in PROFILES.items():
            self.combo_profile.addItem(p_obj.label, p_key)
        
        if self.default_profile == ProfileName.DIST.value:
            self.combo_profile.setCurrentIndex(1)
            
        self.combo_profile.currentIndexChanged.connect(self._on_profile_changed)
        profile_layout.addWidget(profile_label)
        profile_layout.addWidget(self.combo_profile, 1)
        layout.addLayout(profile_layout)

        # Options Bar: .gitignore + Secret Scrubber
        options_layout = QHBoxLayout()
        self.chk_gitignore = QCheckBox("Respeitar .gitignore do projeto")
        self.chk_gitignore.setChecked(True)
        self.chk_gitignore.stateChanged.connect(self._on_profile_changed)
        self.chk_scrub_secrets = QCheckBox("Mascarar segredos no .txt/Clipboard (ZIP mantém originais)")
        self.chk_scrub_secrets.setChecked(True)
        options_layout.addWidget(self.chk_gitignore)
        options_layout.addWidget(self.chk_scrub_secrets)
        options_layout.addStretch()
        layout.addLayout(options_layout)

        # Tree View
        self.tree_view = QTreeView()
        self.tree_view.setModel(self.tree_model)
        self.tree_view.setColumnWidth(0, 420)
        layout.addWidget(self.tree_view)

        # Status & Counts
        status_layout = QHBoxLayout()
        self.lbl_counts = QLabel("Pastas: 0 | Arquivos: 0")
        self.lbl_status = QLabel("Aguardando ação...")
        status_layout.addWidget(self.lbl_counts)
        status_layout.addStretch()
        status_layout.addWidget(self.lbl_status)
        layout.addLayout(status_layout)

        # Progress Bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(10)
        layout.addWidget(self.progress_bar)

        # Bottom Bar: Ações Principais
        bottom_layout = QHBoxLayout()
        self.btn_process = QPushButton("Gerar Contexto (.txt) e Compactar (.zip)")
        self.btn_process.clicked.connect(self.process_project)
        self.btn_process.setEnabled(False)

        self.btn_copy_context = QPushButton("📋 Copiar Contexto")
        self.btn_copy_context.setFixedWidth(180)
        self.btn_copy_context.clicked.connect(self.copy_context_to_clipboard)
        self.btn_copy_context.setEnabled(False)

        bottom_layout.addWidget(self.btn_process, 1)
        bottom_layout.addWidget(self.btn_copy_context)
        layout.addLayout(bottom_layout)

    def get_ignore_patterns(self):
        if self._ignore_rules_widget is not None:
            return self._ignore_rules_widget.get_ignore_patterns()
        rules = load_global_rules(preferences_path=self.preferences_path)
        return [r["pattern"] for r in rules if r.get("active") and r.get("pattern")]

    def get_disabled_default_patterns(self):
        if self._ignore_rules_widget is not None:
            return self._ignore_rules_widget.get_disabled_default_patterns()
        rules = load_global_rules(preferences_path=self.preferences_path)
        return _compute_disabled_defaults(rules)

    def get_current_profile(self) -> str:
        return self.combo_profile.currentData() or "audit"

    def _on_profile_changed(self):
        if self.root_path:
            self._save_current_project_prefs(include_excluded=False)
            self._start_scan()

    def _on_rules_saved(self):
        if self.root_path:
            self._start_scan()

    def _load_project_directory(self, directory: str):
        self.root_path = os.path.normpath(directory)
        self.lbl_path.setText(self.root_path)
        if self._ignore_rules_widget is not None:
            self._ignore_rules_widget.set_directory(self.root_path)
        else:
            self._pending_ignore_dir = self.root_path

        prefs = load_project_prefs(self.root_path, preferences_path=self.preferences_path)
        saved_profile = prefs.get("profile")
        if saved_profile in PROFILES:
            idx = self.combo_profile.findData(saved_profile)
            if idx >= 0:
                self.combo_profile.blockSignals(True)
                self.combo_profile.setCurrentIndex(idx)
                self.combo_profile.blockSignals(False)

        set_last_project_dir(self.root_path, preferences_path=self.preferences_path)
        self._start_scan()

    def open_project(self):
        initial_dir = self.root_path or get_last_project_dir(preferences_path=self.preferences_path)
        if initial_dir and not os.path.isdir(initial_dir):
            initial_dir = ""
        directory = QFileDialog.getExistingDirectory(self, "Selecione a Pasta do Projeto", initial_dir)
        if directory:
            self._load_project_directory(directory)

    def _start_scan(self):
        if hasattr(self, 'scan_worker') and self.scan_worker.isRunning():
            self.scan_worker.blockSignals(True)
            self.scan_worker.wait()

        self.btn_open.setEnabled(False)
        self.btn_process.setEnabled(False)
        self.tree_model.clear()
        self.tree_model.setHorizontalHeaderLabels(["Nome do Arquivo/Pasta"])
        self.tree_model.setSortRole(Qt.UserRole + 1)
        self.progress_bar.setRange(0, 0)
        
        self.path_to_item = {}
        style = QApplication.style()
        self.dir_icon = style.standardIcon(QStyle.SP_DirIcon)
        self.file_icon = style.standardIcon(QStyle.SP_FileIcon)
        
        ignore_patterns = self.get_ignore_patterns()
        disabled_defaults = self.get_disabled_default_patterns()
        profile = self.get_current_profile()

        file_filter = create_file_filter(
            profile=profile,
            custom_ignore_patterns=ignore_patterns,
            root_path=self.root_path,
            disabled_default_patterns=disabled_defaults,
            respect_gitignore=self.chk_gitignore.isChecked(),
        )
        scanner = Scanner(self.root_path, file_filter, is_test_file)

        self._last_total_files = 0
        self._last_total_dirs = 0
        self.scan_worker = ScanWorker(scanner)
        self.scan_worker.progress.connect(self.lbl_status.setText)
        self.scan_worker.scan_state.connect(self._on_scan_state_updated)
        self.scan_worker.scan_completed.connect(self._on_scan_finished)
        self.scan_worker.start()

    def _on_scan_state_updated(self, event):
        """Recebe o contrato ScanProgressEvent e sincroniza contadores e status em tempo real."""
        self._last_total_files = event.total_files
        self._last_total_dirs = event.total_dirs
        self.lbl_counts.setText(f"Pastas: {event.total_dirs} | Arquivos: {event.total_files}")
        if event.phase.value == "SCANNING":
            self.lbl_status.setText(f"Escaneando ({event.total_files} arq / {event.total_dirs} pastas) -> {event.current_item}")

    def _populate_tree_node(self, node: FileNode, parent_item: QStandardItem = None):
        item = QStandardItem(node.name)
        item.setCheckable(True)
        item.setCheckState(Qt.Checked)
        item.setEditable(False)
        
        sort_key = f"0_{node.name.lower()}" if node.is_dir else f"1_{node.name.lower()}"
        item.setData(sort_key, Qt.UserRole + 1)
        item.setData(node.path, Qt.UserRole)
        # Substitui verificação baseada em string por dado direto de tipo
        item.setData(node.is_dir, ROLE_IS_DIR)
        item.setData(node.size_bytes, ROLE_SIZE_BYTES)
        item.setData(node.is_reportable, ROLE_IS_REPORTABLE)
        item.setIcon(self.dir_icon if node.is_dir else self.file_icon)
        
        if parent_item is None:
            self.tree_model.invisibleRootItem().appendRow(item)
        else:
            parent_item.appendRow(item)
            
        self.path_to_item[node.path] = item
        
        for child in node.children:
            self._populate_tree_node(child, item)

    def _on_scan_finished(self, root_node: FileNode):
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(1)
        
        if root_node:
            self.tree_model.blockSignals(True)
            self.tree_view.setUpdatesEnabled(False)
            try:
                self._populate_tree_node(root_node)
                self._apply_saved_exclusions()
                self.tree_view.expandToDepth(0)
            finally:
                self.tree_view.setUpdatesEnabled(True)
                self.tree_model.blockSignals(False)

        total_files = self._last_total_files
        total_dirs = self._last_total_dirs

        self._update_selected_counts()
        self.lbl_status.setText(f"Sincronizado ({total_files} arquivos e {total_dirs} pastas). Pronto para gerar contexto.")
        
        self.btn_open.setEnabled(True)
        self.btn_process.setEnabled(True)
        self.btn_copy_context.setEnabled(True)

    def _set_subtree_check_state(self, parent: QStandardItem, state: Qt.CheckState):
        for row in range(parent.rowCount()):
            child = parent.child(row)
            child.setCheckState(state)
            self._set_subtree_check_state(child, state)

    def _apply_saved_exclusions(self):
        """Restaura pastas e arquivos desmarcados anteriormente para a pasta atual."""
        if not self.root_path:
            return
        prefs = load_project_prefs(self.root_path, preferences_path=self.preferences_path)
        excluded_list = prefs.get("excluded_paths", [])
        if not excluded_list:
            return

        if os.name == "nt":
            excluded_lookup = {normalize_rel_path(p).lower() for p in excluded_list}
        else:
            excluded_lookup = {normalize_rel_path(p) for p in excluded_list}

        root_item = self.tree_model.item(0, 0)
        if not root_item:
            return

        def apply_recursive(item: QStandardItem):
            path = item.data(Qt.UserRole)
            if path and path != self.root_path:
                rel = normalize_rel_path(os.path.relpath(path, self.root_path))
                key = rel.lower() if os.name == "nt" else rel
                if key in excluded_lookup:
                    item.setCheckState(Qt.Unchecked)
                    self._set_subtree_check_state(item, Qt.Unchecked)
                    return
            for row in range(item.rowCount()):
                apply_recursive(item.child(row))

        apply_recursive(root_item)

    def _collect_excluded_rel_paths(self) -> List[str]:
        """Coleta caminhos relativos desmarcados minimizando subárvores inteiras desmarcadas."""
        if not self.root_path:
            return []
        root_item = self.tree_model.item(0, 0)
        if not root_item:
            return []

        def collect(item: QStandardItem) -> Tuple[bool, List[str]]:
            is_unchecked = item.checkState() != Qt.Checked
            child_results = [collect(item.child(row)) for row in range(item.rowCount())]
            all_children_unchecked = all(flag for flag, _ in child_results)

            path = item.data(Qt.UserRole)
            is_root = path == self.root_path

            if not is_root and item.rowCount() > 0 and is_unchecked and all_children_unchecked:
                rel = normalize_rel_path(os.path.relpath(path, self.root_path))
                return True, ([rel] if rel else [])

            if not is_root and item.rowCount() == 0:
                if is_unchecked:
                    rel = normalize_rel_path(os.path.relpath(path, self.root_path))
                    return True, ([rel] if rel else [])
                return False, []

            collected: List[str] = []
            for _, sub_paths in child_results:
                collected.extend(sub_paths)
            return (is_unchecked and all_children_unchecked), collected

        _, excluded = collect(root_item)
        return sorted(set(excluded))

    def _save_current_project_prefs(self, include_excluded: bool = True):
        if not self.root_path:
            return
        excluded = self._collect_excluded_rel_paths() if include_excluded else None
        save_project_prefs(
            self.root_path,
            profile=self.get_current_profile(),
            excluded_paths=excluded,
            set_last_project=True,
            preferences_path=self.preferences_path,
        )

    def _on_item_changed(self, item: QStandardItem):
        """Propaga o check/uncheck para os filhos e atualiza contadores de selecionados."""
        self.tree_model.itemChanged.disconnect(self._on_item_changed)

        state = item.checkState()
        self._set_subtree_check_state(item, state)
        self.tree_model.itemChanged.connect(self._on_item_changed)
        self._update_selected_counts()
        self._save_current_project_prefs(include_excluded=True)

    def _update_selected_counts(self):
        """Sincroniza o contador da barra de status (pastas, arquivos e estimativa de tokens)."""
        sel_dirs = 0
        sel_files = 0
        sel_bytes = 0
        
        def count_checked(item: QStandardItem):
            nonlocal sel_dirs, sel_files, sel_bytes
            path = item.data(Qt.UserRole)
            is_dir = bool(item.data(ROLE_IS_DIR))
            if item.checkState() == Qt.Checked and path != self.root_path:
                if is_dir:
                    sel_dirs += 1
                else:
                    sel_files += 1
                    # Soma bytes apenas de arquivos de texto elegíveis (binários/imagens não viram tokens)
                    if bool(item.data(ROLE_IS_REPORTABLE)):
                        sel_bytes += int(item.data(ROLE_SIZE_BYTES) or 0)
            for row in range(item.rowCount()):
                count_checked(item.child(row))
                
        root_item = self.tree_model.item(0, 0)
        if root_item:
            count_checked(root_item)
        total_files = getattr(self, '_last_total_files', sel_files)
        total_dirs = getattr(self, '_last_total_dirs', sel_dirs)
        _, token_label = format_size_and_tokens(sel_bytes)
        self.lbl_counts.setText(
            f"Pastas: {sel_dirs}/{total_dirs} | Arquivos: {sel_files}/{total_files} | {token_label}"
        )

    def _collect_selected_paths(self) -> List[str]:
        selected_paths: List[str] = []

        def collect_checked(item: QStandardItem):
            if item.checkState() == Qt.Checked:
                selected_paths.append(item.data(Qt.UserRole))
            for row in range(item.rowCount()):
                collect_checked(item.child(row))

        root_item = self.tree_model.item(0, 0)
        if root_item:
            collect_checked(root_item)
        return selected_paths

    def copy_context_to_clipboard(self):
        """Gera o contexto em memória (sem criar .txt) e copia direto para a área de transferência."""
        selected_paths = self._collect_selected_paths()
        if not selected_paths:
            QMessageBox.warning(self, "Aviso", "Nenhum arquivo ou pasta selecionado!")
            return

        file_filter = create_file_filter(
            profile=self.get_current_profile(),
            custom_ignore_patterns=self.get_ignore_patterns(),
            root_path=self.root_path,
            disabled_default_patterns=self.get_disabled_default_patterns(),
            respect_gitignore=self.chk_gitignore.isChecked(),
        )
        builder = ContextBuilder()
        result = builder.build_context(
            self.root_path,
            file_filter,
            max_chars=0,
            include_tree=True,
            scrub_secrets=self.chk_scrub_secrets.isChecked(),
            selected_paths_override=set(selected_paths),
        )
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(result["context"])

        _, token_label = format_size_and_tokens(len(result["context"].encode("utf-8")))
        secret_note = (
            f" | 🛡️ {result['redacted_secrets']} segredo(s) mascarado(s)"
            if result["redacted_secrets"] > 0
            else ""
        )
        self.lbl_status.setText(
            f"✅ Contexto copiado ({result['included_count']} arquivos | {token_label}{secret_note})"
        )

    def process_project(self):
        selected_paths = self._collect_selected_paths()

        if not selected_paths:
            QMessageBox.warning(self, "Aviso", "Nenhum arquivo ou pasta selecionado!")
            return

        self.btn_open.setEnabled(False)
        self.btn_process.setEnabled(False)
        self.btn_copy_context.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        ignore_patterns = self.get_ignore_patterns()
        disabled_defaults = self.get_disabled_default_patterns()
        profile = self.get_current_profile()

        file_filter = create_file_filter(
            profile=profile,
            custom_ignore_patterns=ignore_patterns,
            root_path=self.root_path,
            disabled_default_patterns=disabled_defaults,
            respect_gitignore=self.chk_gitignore.isChecked(),
        )
        report_generator = ReportGenerator()
        compressor = Compressor()
        export_service = ExportProjectService(report_generator, compressor)

        self.process_worker = ProcessWorker(
            export_service,
            self.root_path,
            set(selected_paths),
            file_filter,
            scrub_secrets=self.chk_scrub_secrets.isChecked(),
        )
        self.process_worker.progress_text.connect(self.lbl_status.setText)
        self.process_worker.progress_value.connect(self.progress_bar.setValue)
        self.process_worker.process_completed.connect(self._on_process_finished)
        self.process_worker.start()

    def _on_process_finished(self, result: ExportResult):
        self.progress_bar.setValue(100)
        self.btn_open.setEnabled(True)
        self.btn_process.setEnabled(True)
        self.btn_copy_context.setEnabled(True)
        self.lbl_status.setText("Pronto." if result.success else "Erro durante o processo.")
        
        if result.success:
            QMessageBox.information(self, "Sucesso", result.message)
        else:
            QMessageBox.critical(self, "Erro", f"Ocorreu um erro:\n{result.message}")
