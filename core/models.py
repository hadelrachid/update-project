import os
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Tuple

class Phase(str, Enum):
    SCANNING = "SCANNING"
    TREE = "TREE"
    REPORT = "REPORT"
    SYNC = "SYNC"
    ZIP = "ZIP"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"

@dataclass(frozen=True, slots=True)
class ScanProgressEvent:
    """Contrato estritamente imutável de estado/progresso durante a varredura."""
    total_dirs: int
    total_files: int
    current_item: str
    phase: Phase = Phase.SCANNING

@dataclass(frozen=True, slots=True)
class ExportProgressEvent:
    """Contrato estritamente imutável de estado/progresso durante a exportação."""
    phase: Phase
    current: int
    total: int
    percent: int
    current_item: str
    message: str

@dataclass(frozen=True, slots=True)
class ExportResult:
    """Estrutura rica de resultado da exportação de projeto."""
    success: bool
    named_report_path: str
    legacy_report_path: str
    zip_path: Optional[str]
    total_files: int
    read_errors: Tuple[Tuple[str, str], ...]
    warnings: Tuple[str, ...]
    message: str

class FileNode:
    """Representa um arquivo ou diretório na árvore escaneada."""
    def __init__(self, name: str, path: str, is_dir: bool, size_bytes: int = 0, is_reportable: bool = False):
        self.name = name
        self.path = path
        self.is_dir = is_dir
        self.size_bytes = size_bytes
        self.is_reportable = is_reportable
        self.children: List['FileNode'] = []
        self.is_ignored = False 

    def add_child(self, child: 'FileNode'):
        self.children.append(child)

    def sort_children(self):
        """Ordena: Pastas primeiro, depois arquivos alfabeticamente."""
        self.children.sort(key=lambda x: (not x.is_dir, x.name.lower()))
        for child in self.children:
            if child.is_dir:
                child.sort_children()
