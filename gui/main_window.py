import os
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QTreeView, QFileDialog, QMessageBox, QProgressBar,
    QApplication, QStyle, QTabWidget, QComboBox
)
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtCore import Qt

from core.models import FileNode, ExportResult
from core.scanner import Scanner
from core.report import ReportGenerator
from core.compressor import Compressor
from core.services import ExportProjectService
from gui.workers import ScanWorker, ProcessWorker
from gui.ignore_rules_widget import IgnoreRulesWidget
from version import __version__, __app_name__
from config.settings import is_test_file
from config.profiles import PROFILES, ProfileName
from core.filters import create_file_filter

ROLE_IS_DIR = Qt.UserRole + 2

class MainWindow(QMainWindow):
    def __init__(self, default_profile: str = "audit"):
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} - Context Packer & Auditor")
        self.resize(850, 620)

        self.root_path = ""
        self.default_profile = default_profile
        self.tree_model = QStandardItemModel()
        self.tree_model.setHorizontalHeaderLabels(["Nome do Arquivo/Pasta"])
        self.tree_model.itemChanged.connect(self._on_item_changed)
        
        self.ignore_rows = []

        self._setup_ui()

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        # Tab 1: Compactador e Auditor
        self.tab_packer = QWidget()
        self._setup_tab_packer()
        self.tabs.addTab(self.tab_packer, "Empacotador e Auditoria")

        # Tab 2: Configurações / Exceções
        self.tab_config = QWidget()
        self._setup_tab_config()
        self.tabs.addTab(self.tab_config, "Regras de Exceção")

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

        # Bottom Bar: Ação Principal
        self.btn_process = QPushButton("Gerar Contexto (.txt) e Compactar (.zip)")
        self.btn_process.clicked.connect(self.process_project)
        self.btn_process.setEnabled(False)
        layout.addWidget(self.btn_process)

    def _setup_tab_config(self):
        layout = QVBoxLayout(self.tab_config)
        self.ignore_rules_widget = IgnoreRulesWidget()
        self.ignore_rules_widget.rules_saved.connect(self._on_rules_saved)
        layout.addWidget(self.ignore_rules_widget)

    def get_ignore_patterns(self):
        return self.ignore_rules_widget.get_ignore_patterns()

    def get_current_profile(self) -> str:
        return self.combo_profile.currentData() or "audit"

    def _on_profile_changed(self):
        if self.root_path:
            self._start_scan()

    def _on_rules_saved(self):
        if self.root_path:
            self._start_scan()

    def open_project(self):
        directory = QFileDialog.getExistingDirectory(self, "Selecione a Pasta do Projeto")
        if directory:
            self.root_path = os.path.normpath(directory)
            self.lbl_path.setText(self.root_path)
            self.ignore_rules_widget.set_directory(self.root_path)
            self._start_scan()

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
        profile = self.get_current_profile()

        file_filter = create_file_filter(
            profile=profile,
            custom_ignore_patterns=ignore_patterns,
            root_path=self.root_path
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
                self.tree_view.expandToDepth(0)
            finally:
                self.tree_view.setUpdatesEnabled(True)
                self.tree_model.blockSignals(False)

        total_files = self._last_total_files
        total_dirs = self._last_total_dirs
        
        self.lbl_counts.setText(f"Pastas: {total_dirs}/{total_dirs} | Arquivos: {total_files}/{total_files}")
        self.lbl_status.setText(f"Sincronizado ({total_files} arquivos e {total_dirs} pastas). Pronto para gerar contexto.")
        
        self.btn_open.setEnabled(True)
        self.btn_process.setEnabled(True)

    def _on_item_changed(self, item: QStandardItem):
        """Propaga o check/uncheck para os filhos e atualiza contadores de selecionados."""
        self.tree_model.itemChanged.disconnect(self._on_item_changed)
        
        state = item.checkState()
        
        def set_children_state(parent: QStandardItem, s: Qt.CheckState):
            for row in range(parent.rowCount()):
                child = parent.child(row)
                child.setCheckState(s)
                set_children_state(child, s)
        
        set_children_state(item, state)
        self.tree_model.itemChanged.connect(self._on_item_changed)
        self._update_selected_counts()

    def _update_selected_counts(self):
        """Sincroniza o contador da barra de status com os itens atualmente marcados na árvore."""
        sel_dirs = 0
        sel_files = 0
        
        def count_checked(item: QStandardItem):
            nonlocal sel_dirs, sel_files
            path = item.data(Qt.UserRole)
            is_dir = bool(item.data(ROLE_IS_DIR))
            if item.checkState() == Qt.Checked and path != self.root_path:
                if is_dir:
                    sel_dirs += 1
                else:
                    sel_files += 1
            for row in range(item.rowCount()):
                count_checked(item.child(row))
                
        root_item = self.tree_model.item(0, 0)
        if root_item:
            count_checked(root_item)
        total_files = getattr(self, '_last_total_files', sel_files)
        total_dirs = getattr(self, '_last_total_dirs', sel_dirs)
        self.lbl_counts.setText(f"Pastas: {sel_dirs}/{total_dirs} | Arquivos: {sel_files}/{total_files}")

    def process_project(self):
        selected_paths = []
        
        def collect_checked(item: QStandardItem):
            if item.checkState() == Qt.Checked:
                selected_paths.append(item.data(Qt.UserRole))
            for row in range(item.rowCount()):
                collect_checked(item.child(row))
                
        root_item = self.tree_model.item(0, 0)
        if root_item:
            collect_checked(root_item)

        if not selected_paths:
            QMessageBox.warning(self, "Aviso", "Nenhum arquivo ou pasta selecionado!")
            return

        self.btn_open.setEnabled(False)
        self.btn_process.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        ignore_patterns = self.get_ignore_patterns()
        profile = self.get_current_profile()

        file_filter = create_file_filter(
            profile=profile,
            custom_ignore_patterns=ignore_patterns,
            root_path=self.root_path
        )
        report_generator = ReportGenerator()
        compressor = Compressor()
        export_service = ExportProjectService(report_generator, compressor)

        self.process_worker = ProcessWorker(export_service, self.root_path, set(selected_paths), file_filter)
        self.process_worker.progress_text.connect(self.lbl_status.setText)
        self.process_worker.progress_value.connect(self.progress_bar.setValue)
        self.process_worker.process_completed.connect(self._on_process_finished)
        self.process_worker.start()

    def _on_process_finished(self, result: ExportResult):
        self.progress_bar.setValue(100)
        self.btn_open.setEnabled(True)
        self.btn_process.setEnabled(True)
        self.lbl_status.setText("Pronto." if result.success else "Erro durante o processo.")
        
        if result.success:
            QMessageBox.information(self, "Sucesso", result.message)
        else:
            QMessageBox.critical(self, "Erro", f"Ocorreu um erro:\n{result.message}")
