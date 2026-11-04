from typing import Protocol, Callable, Optional, Set, List, Dict, Any, Tuple
from core.models import ExportProgressEvent, FileNode, ScanProgressEvent

class FilePolicy(Protocol):
    """Contrato que define como o sistema avalia se arquivos ou diretórios devem ser ignorados."""
    def should_ignore_dir(self, dirname: str) -> bool:
        ...

    def should_ignore_file(self, filename: str, is_test: Optional[bool] = None) -> bool:
        ...

    def is_allowed_for_report(self, filepath: str) -> bool:
        ...

class ProgressSink(Protocol):
    """Contrato para receptores unificados de eventos de progresso."""
    def __call__(self, event: ExportProgressEvent) -> None:
        ...

class ScanProgressSink(Protocol):
    """Contrato para receptores de progresso da varredura de diretórios."""
    def __call__(self, event: ScanProgressEvent) -> None:
        ...

class ReportGeneratorProtocol(Protocol):
    """Contrato para geradores de relatório estruturado de contexto."""
    def generate(
        self,
        root_path: str,
        selected_paths: Set[str],
        file_filter: FilePolicy,
        output_file: str,
        progress_callback: Optional[Callable[[int, int, str], None]] = None
    ) -> Dict[str, Any]:
        ...

class CompressorProtocol(Protocol):
    """Contrato para compressores e arquivadores de projetos."""
    def compress(
        self,
        root_path: str,
        selected_paths: Set[str],
        file_filter: FilePolicy,
        output_zip_path: str,
        progress_callback: Optional[Callable[[int, int, str], None]] = None
    ) -> bool:
        ...
