import os
import shutil
from typing import Callable, Optional, Set, Tuple
from core.models import ExportProgressEvent, ExportResult, Phase
from core.contracts import FilePolicy, ReportGeneratorProtocol, CompressorProtocol, ProgressSink
from core.fs_utils import atomic_replace, safe_remove

class ExportProjectService:
    """Caso de uso de aplicação para empacotamento e geração de documentação estruturada."""
    def __init__(self, report_generator: ReportGeneratorProtocol, compressor: CompressorProtocol):
        # Inversão de dependência real (DIP): depende dos contratos, não das implementações concretas
        self.report_generator: ReportGeneratorProtocol = report_generator
        self.compressor: CompressorProtocol = compressor

    def execute(
        self,
        root_path: str,
        selected_paths: Set[str],
        file_filter: FilePolicy,
        progress_text_cb: Optional[Callable[[str], None]] = None,
        progress_val_cb: Optional[Callable[[int], None]] = None,
        state_cb: Optional[ProgressSink] = None,
        scrub_secrets: bool = True,
        max_kb: Optional[int] = None
    ) -> ExportResult:
        project_name = os.path.basename(os.path.normpath(root_path))
        
        named_report_path = os.path.join(root_path, f"{project_name}.txt")
        legacy_report_path = os.path.join(root_path, 'project.txt')
        zip_path = os.path.join(root_path, f"{project_name}.zip")

        def emit_state(phase: Phase, current: int, total: int, percent: int, item: str, message: str):
            event = ExportProgressEvent(
                phase=phase,
                current=current,
                total=total,
                percent=percent,
                current_item=item,
                message=message
            )
            if state_cb:
                state_cb(event)
            if progress_val_cb:
                progress_val_cb(percent)
            if progress_text_cb:
                progress_text_cb(message)

        # 1. Gerar Relatório de Contexto (0 a 50%)
        def report_progress(count: int, total: int, msg: str):
            percent = int((count / total) * 50) if total > 0 else 25
            emit_state(Phase.REPORT, count, total, percent, msg, f"[{percent:02d}% | Relatório {count}/{total}] {msg}")

        emit_state(Phase.REPORT, 0, 0, 0, "", "[00% | Preparando] Iniciando geração do relatório de contexto estruturado...")
        gen_kwargs = {}
        if max_kb is not None:
            gen_kwargs["max_kb"] = max_kb
        if scrub_secrets is not True:
            gen_kwargs["scrub_secrets"] = scrub_secrets
        report_meta = self.report_generator.generate(
            root_path,
            selected_paths,
            file_filter,
            named_report_path,
            report_progress,
            **gen_kwargs
        )
        
        # Mantém project.txt sincronizado de forma segura e atômica
        warnings = []
        temp_legacy = legacy_report_path + ".tmp"
        try:
            shutil.copy2(named_report_path, temp_legacy)
            atomic_replace(temp_legacy, legacy_report_path)
        except Exception as e:
            safe_remove(temp_legacy)
            sync_warn = f"Aviso: Não foi possível sincronizar 'project.txt' ({e})"
            warnings.append(sync_warn)
            emit_state(Phase.SYNC, 1, 1, 50, "project.txt", sync_warn)

        # 2. Gerar ZIP do Projeto (50 a 100%)
        def zip_progress(count: int, total: int, msg: str):
            if total > 0:
                percent = 50 + int((count / total) * 50)
                emit_state(Phase.ZIP, count, total, percent, msg, f"[{percent:02d}% | ZIP {count}/{total}] Compactando: {msg}")
            else:
                emit_state(Phase.ZIP, 0, 0, 50, msg, f"[50% | Triagem ZIP] {msg}")

        emit_state(Phase.ZIP, 0, 0, 50, "", "[50% | ZIP] Iniciando compactação em arquivo ZIP...")
        zip_created = self.compressor.compress(root_path, selected_paths, file_filter, zip_path, zip_progress)
        
        actual_zip_path = zip_path if zip_created else None
        if not zip_created:
            warnings.append("Nenhum arquivo elegível selecionado para compactação ZIP.")

        emit_state(Phase.COMPLETED, 1, 1, 100, "", "[100% | Concluído] Sincronização e empacotamento finalizados com sucesso!")
        
        total_consolidated = report_meta.get("total_files", len(selected_paths)) if report_meta else len(selected_paths)
        read_errors = tuple(report_meta.get("read_errors", [])) if report_meta else ()
        redacted_secrets = report_meta.get("redacted_secrets", 0) if report_meta else 0
        chunk_files = report_meta.get("chunk_files", []) if report_meta else []
        profile_label = getattr(file_filter, 'profile', 'audit').upper()
        
        if zip_created:
            msg = f"Relatórios ({project_name}.txt e project.txt) e ZIP ({project_name}.zip) criados com sucesso! [Perfil: {profile_label} | {total_consolidated} arquivos consolidados]"
        else:
            msg = f"Relatórios ({project_name}.txt e project.txt) criados com sucesso! (ZIP não gerado: nenhum arquivo elegível) [Perfil: {profile_label} | {total_consolidated} arquivos]"

        if redacted_secrets > 0:
            msg += f" | 🛡️ {redacted_secrets} segredo(s) mascarado(s)"
        if chunk_files:
            msg += f" | 📄 Dividido em {len(chunk_files)} parte(s)"
            
        if warnings:
            msg += f" | {' | '.join(warnings)}"

        return ExportResult(
            success=True,
            named_report_path=named_report_path,
            legacy_report_path=legacy_report_path,
            zip_path=actual_zip_path,
            total_files=total_consolidated,
            read_errors=read_errors,
            warnings=tuple(warnings),
            message=msg
        )
