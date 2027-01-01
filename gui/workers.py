from PySide6.QtCore import QThread, Signal
from typing import Optional, Set, List
from core.models import FileNode, ScanProgressEvent, ExportProgressEvent, ExportResult
from core.contracts import FilePolicy

class ScanWorker(QThread):
    """Worker assíncrono para varredura sem bloquear a thread visual."""
    progress = Signal(str)
    scan_state = Signal(ScanProgressEvent)
    scan_completed = Signal(object)  # Evita sobrepor QThread.finished

    def __init__(self, scanner):
        super().__init__()
        self.scanner = scanner

    def run(self):
        try:
            self.progress.emit("Iniciando varredura...")
            
            def prog_cb(event):
                if isinstance(event, ScanProgressEvent):
                    self.scan_state.emit(event)
                else:
                    self.progress.emit(str(event))
                
            root_node = self.scanner.scan(prog_cb, None)
            self.scan_completed.emit(root_node)
        except Exception as e:
            self.progress.emit(f"Erro na varredura: {str(e)}")
            self.scan_completed.emit(None)


class ProcessWorker(QThread):
    """Worker assíncrono para geração de relatório e compactação ZIP."""
    progress_text = Signal(str)
    progress_value = Signal(int)
    export_state = Signal(ExportProgressEvent)
    process_completed = Signal(ExportResult)  # Evita sobrepor QThread.finished

    def __init__(
        self,
        export_service,
        root_path: str,
        selected_paths: Set[str],
        file_filter: FilePolicy,
        scrub_secrets: bool = True,
        max_kb: Optional[int] = None,
    ):
        super().__init__()
        self.export_service = export_service
        self.root_path = root_path
        self.selected_paths = set(selected_paths)
        self.file_filter = file_filter
        self.scrub_secrets = scrub_secrets
        self.max_kb = max_kb

    def run(self):
        try:
            self.progress_value.emit(0)
            
            def text_cb(msg: str):
                self.progress_text.emit(msg)
                
            def val_cb(val: int):
                self.progress_value.emit(val)
                
            def state_cb(event: ExportProgressEvent):
                self.export_state.emit(event)
                self.progress_value.emit(event.percent)
                self.progress_text.emit(event.message)

            result = self.export_service.execute(
                self.root_path, 
                self.selected_paths, 
                self.file_filter, 
                progress_text_cb=text_cb, 
                progress_val_cb=val_cb,
                state_cb=state_cb,
                scrub_secrets=self.scrub_secrets,
                max_kb=self.max_kb,
            )
            self.process_completed.emit(result)
        except Exception as e:
            err_result = ExportResult(
                success=False,
                named_report_path="",
                legacy_report_path="",
                zip_path=None,
                total_files=0,
                read_errors=(),
                warnings=(str(e),),
                message=f"Erro crítico no processamento: {str(e)}"
            )
            self.process_completed.emit(err_result)
