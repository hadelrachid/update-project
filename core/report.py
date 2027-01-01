import os
import re
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional, Set, Tuple

from config.settings import is_test_file
from core.filters import FileFilter
from core.fs_utils import atomic_replace, read_text_resilient, safe_remove
from core.manifest import build_integrity_summary, format_integrity_manifest
from core.models import FileNode
from core.scanner import Scanner
from core.security import SecretScrubber
from core.tree_formatter import TreeFormatter
from version import __app_name__, __version__


def _split_giant_line(line: str, max_bytes: int) -> List[str]:
    """Divide uma única linha maior que max_bytes respeitando fronteiras de caracteres UTF-8."""
    if len(line.encode("utf-8")) <= max_bytes:
        return [line]
    parts: List[str] = []
    buf: List[str] = []
    buf_bytes = 0
    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if buf and buf_bytes + ch_bytes > max_bytes:
            parts.append("".join(buf))
            buf = []
            buf_bytes = 0
        buf.append(ch)
        buf_bytes += ch_bytes
    if buf:
        parts.append("".join(buf))
    return parts


def _split_oversized_block(
    block: str, max_payload_bytes: int, file_label: Optional[str] = None
) -> List[str]:
    """Divide um bloco de arquivo individual que excede o limite de bytes da parte, preservando identificação."""
    if len(block.encode("utf-8")) <= max_payload_bytes:
        return [block]

    cont_header = f"// Arquivo: {file_label} (continuação)\n" if file_label else ""
    cont_header_bytes = len(cont_header.encode("utf-8"))
    effective_budget = max(64, max_payload_bytes - cont_header_bytes)

    slices: List[str] = []
    current_lines: List[str] = []
    current_size = 0
    for raw_line in block.splitlines(keepends=True):
        for line in _split_giant_line(raw_line, effective_budget):
            line_bytes = len(line.encode("utf-8"))
            if current_lines and (current_size + line_bytes > effective_budget):
                prefix = cont_header if slices else ""
                slices.append(prefix + "".join(current_lines))
                current_lines = []
                current_size = 0
            current_lines.append(line)
            current_size += line_bytes
    if current_lines:
        prefix = cont_header if slices else ""
        slices.append(prefix + "".join(current_lines))
    return slices


class ReportGenerator:
    def generate(
        self,
        root_path: str,
        selected_paths: set,
        file_filter: FileFilter,
        output_file: str,
        progress_callback: Callable[[int, int, str], None] = None,
        scrub_secrets: bool = True,
        max_kb: Optional[int] = None,
    ):
        tree_str = TreeFormatter.get_tree_string(root_path, selected_paths, progress_callback)

        files_to_read: List[str] = []
        omitted_items: List[Tuple[str, str]] = []
        omitted_seen: Set[str] = set()
        abs_output = os.path.normcase(os.path.abspath(output_file))
        selected_norm = {os.path.normcase(os.path.abspath(p)) for p in selected_paths}

        def _add_omitted(rel_path: str, reason: str):
            if rel_path not in omitted_seen:
                omitted_seen.add(rel_path)
                omitted_items.append((rel_path, reason))

        # Inventário completo do diretório raiz: captura pastas/arquivos ignorados e itens não selecionados
        if os.path.isdir(root_path):
            inv_scanner = Scanner(root_path, file_filter, is_test_file)
            inv_root = inv_scanner.scan()
            for ign_rel, ign_reason in inv_scanner.ignored_items:
                _add_omitted(ign_rel, ign_reason)

            def _check_unselected(node: FileNode):
                for child in node.children:
                    if child.is_dir:
                        _check_unselected(child)
                    else:
                        child_norm = os.path.normcase(os.path.abspath(child.path))
                        if child_norm == abs_output:
                            continue
                        if child_norm not in selected_norm:
                            rel_child = os.path.relpath(child.path, root_path).replace("\\", "/")
                            _add_omitted(rel_child, "não selecionado")

            _check_unselected(inv_root)

        for p in sorted(selected_paths):
            if os.path.isdir(p):
                continue
            if os.path.normcase(os.path.abspath(p)) == abs_output or p.lower().endswith(".tmp"):
                continue
            rel = os.path.relpath(p, root_path).replace("\\", "/")
            if hasattr(file_filter, "evaluate_for_report"):
                allowed, reason = file_filter.evaluate_for_report(p, rel_path=rel)
            else:
                allowed = file_filter.is_allowed_for_report(p)
                reason = None if allowed else "filtrado"
            if allowed:
                files_to_read.append(p)
            else:
                _add_omitted(rel, reason or "filtrado")

        total_files = len(files_to_read)
        project_name = os.path.basename(os.path.normpath(root_path))
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        export_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        profile_name = getattr(file_filter, "profile", "audit").upper()

        read_errors: List[Tuple[str, str]] = []
        encoding_warnings: List[Tuple[str, str]] = []
        redacted_files: Dict[str, List[int]] = {}
        redacted_secrets = 0
        rendered_blocks: List[Tuple[str, str]] = []

        last_emit = 0.0
        for i, f_path in enumerate(files_to_read, 1):
            relative_path = os.path.relpath(f_path, root_path).replace("\\", "/")
            now = time.monotonic()
            if progress_callback and (i == 1 or i == total_files or (now - last_emit) >= 0.035):
                last_emit = now
                progress_callback(i, total_files, f"Lendo: {relative_path}")

            try:
                content, enc_fallback = read_text_resilient(f_path)
                if enc_fallback:
                    encoding_warnings.append((relative_path, enc_fallback))
                if scrub_secrets:
                    content, count, lines = SecretScrubber.scrub_with_details(content)
                    if count > 0:
                        redacted_secrets += count
                        redacted_files[relative_path] = lines
            except Exception as e:
                read_errors.append((relative_path, str(e)))
                content = f"// [Erro de leitura no arquivo: {e}]"

            file_label = f"{project_name}/{relative_path}"
            block = (
                "/* " + "-" * 76 + " */\n"
                f"// Arquivo: {file_label}\n"
                "/* " + "-" * 76 + " */\n\n"
                f"{content}\n\n"
            )
            rendered_blocks.append((file_label, block))

        body_text = "".join(b for _, b in rendered_blocks)
        static_header_overhead = 1200 + len(tree_str.encode("utf-8"))
        body_bytes = len(body_text.encode("utf-8")) + static_header_overhead

        integrity_summary = build_integrity_summary(
            included_count=total_files,
            omitted_items=omitted_items,
            redacted_files=redacted_files,
            encoding_warnings=encoding_warnings,
            read_errors=read_errors,
            content_bytes=body_bytes,
        )
        integrity_block = format_integrity_manifest(integrity_summary)

        header_text = (
            "/* " + "=" * 76 + " */\n"
            f"/* PROJETO: {project_name}\n"
            f"/* EXPORT_ID: {export_id}\n"
            f"/* DATA DE GERAÇÃO: {now_str}\n"
            f"/* PERFIL DE EXPORTAÇÃO: {profile_name}\n"
            f"/* TOTAL DE ARQUIVOS CONSOLIDADOS: {total_files}\n"
            f"/* FERRAMENTA: {__app_name__} v{__version__} (Codebase Context Packer & Auditor)\n"
            "/* FINALIDADE: Auditoria de código, revisão estática e contexto integral para IAs\n"
            "/* " + "-" * 76 + " */\n"
            "/* DIRETRIZES DE AUDITORIA PARA MODELOS DE IA (LLMs):\n"
            "/* 1. Analise exclusivamente as evidências presentes neste contexto consolidado.\n"
            "/* 2. Diferencie fatos comprovados no código de inferências ou suposições.\n"
            "/* 3. Se faltar contexto para confirmar uma tese, declare explicitamente a limitação.\n"
            "/* 4. Cite sempre os caminhos de arquivos e símbolos ao sustentar cada apontamento.\n"
            "/* " + "=" * 76 + " */\n\n"
            f"{integrity_block}\n"
            "/* " + "-" * 76 + " */\n"
            "/* ESTRUTURA DO PROJETO (ÁRVORE HIERÁRQUICA DE ARQUIVOS)\n"
            "/* " + "-" * 76 + " */\n\n"
            f"{tree_str}\n\n"
            "/* " + "=" * 76 + " */\n"
            "/* CONTEÚDO DOS ARQUIVOS CONSOLIDADOS DO PROJETO\n"
            "/* " + "=" * 76 + " */\n\n"
        )

        temp_output = output_file + ".tmp"
        try:
            with open(temp_output, "w", encoding="utf-8") as f_out:
                f_out.write(header_text)
                f_out.write(body_text)
            atomic_replace(temp_output, output_file)
        except Exception:
            safe_remove(temp_output)
            raise

        # Remove apenas partes numeradas antigas (_part1.txt, _part2.txt...) sem tocar em arquivos do usuário
        out_dir = os.path.dirname(os.path.abspath(output_file))
        base_name, ext = os.path.splitext(os.path.basename(output_file))
        part_pattern = re.compile(rf"^{re.escape(base_name)}_part\d+{re.escape(ext)}$", re.IGNORECASE)
        if os.path.isdir(out_dir):
            for fname in os.listdir(out_dir):
                if part_pattern.match(fname):
                    safe_remove(os.path.join(out_dir, fname))

        chunk_files: List[str] = []
        if max_kb and max_kb > 0 and rendered_blocks:
            max_bytes = max(512, max_kb * 1024)
            # Calcula o tamanho exato em UTF-8 do maior cabeçalho de parte possível
            worst_case_header = (
                f"/* PROJETO: {project_name} | EXPORT_ID: {export_id} | PERFIL: {profile_name} */\n"
                f"/* PARTE: 9999/9999 | ANTERIOR: 9998 | PRÓXIMA: 9999 */\n"
                f"/* COMPLETUDE_GLOBAL: {integrity_summary['completeness']} | "
                f"ARQUIVOS_TOTAIS: {total_files} */\n\n"
            )
            header_reserve = len(worst_case_header.encode("utf-8"))
            payload_budget = max(128, max_bytes - header_reserve)

            # Quebra blocos individuais maiores que o orçamento mantendo cabeçalho // Arquivo: (continuação)
            sized_slices: List[str] = []
            for file_label, block in rendered_blocks:
                sized_slices.extend(_split_oversized_block(block, payload_budget, file_label=file_label))

            grouped_parts: List[List[str]] = []
            current_parts: List[str] = []
            current_size = 0
            for piece in sized_slices:
                piece_bytes = len(piece.encode("utf-8"))
                if current_parts and (current_size + piece_bytes > payload_budget):
                    grouped_parts.append(current_parts)
                    current_parts = []
                    current_size = 0
                current_parts.append(piece)
                current_size += piece_bytes
            if current_parts:
                grouped_parts.append(current_parts)

            total_parts = len(grouped_parts)
            base_no_ext, ext = os.path.splitext(output_file)
            for idx, chunks in enumerate(grouped_parts, 1):
                chunk_path = f"{base_no_ext}_part{idx}{ext}"
                chunk_tmp = chunk_path + ".tmp"
                prev_label = f"{idx - 1:02d}" if idx > 1 else "NONE"
                next_label = f"{idx + 1:02d}" if idx < total_parts else "NONE"
                part_header = (
                    f"/* PROJETO: {project_name} | EXPORT_ID: {export_id} | PERFIL: {profile_name} */\n"
                    f"/* PARTE: {idx:02d}/{total_parts:02d} | ANTERIOR: {prev_label} | PRÓXIMA: {next_label} */\n"
                    f"/* COMPLETUDE_GLOBAL: {integrity_summary['completeness']} | "
                    f"ARQUIVOS_TOTAIS: {total_files} */\n\n"
                )
                try:
                    with open(chunk_tmp, "w", encoding="utf-8") as f_chunk:
                        f_chunk.write(part_header)
                        f_chunk.write("".join(chunks))
                    atomic_replace(chunk_tmp, chunk_path)
                    chunk_files.append(chunk_path)
                except Exception:
                    safe_remove(chunk_tmp)
                    raise

        return {
            "total_files": total_files,
            "read_errors": read_errors,
            "redacted_secrets": redacted_secrets,
            "redacted_files": redacted_files,
            "encoding_warnings": encoding_warnings,
            "omitted_items": omitted_items,
            "chunk_files": chunk_files,
            "integrity": integrity_summary,
            "profile": profile_name,
        }
