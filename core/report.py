import os
import time
from datetime import datetime
from typing import Callable, List, Optional
from core.tree_formatter import TreeFormatter
from core.filters import FileFilter
from core.fs_utils import atomic_replace, safe_remove
from core.security import SecretScrubber
from version import __version__, __app_name__

class ReportGenerator:
    def generate(
        self,
        root_path: str,
        selected_paths: set,
        file_filter: FileFilter,
        output_file: str,
        progress_callback: Callable[[int, int, str], None] = None,
        scrub_secrets: bool = True,
        max_kb: Optional[int] = None
    ):
        tree_str = TreeFormatter.get_tree_string(root_path, selected_paths, progress_callback)
        
        files_to_read = []
        for p in selected_paths:
            if file_filter.is_allowed_for_report(p):
                # Evita ler o próprio arquivo de saída se já existir
                if os.path.abspath(p) == os.path.abspath(output_file) or p.endswith('.tmp'):
                    continue
                files_to_read.append(p)
        
        files_to_read.sort()
        total_files = len(files_to_read)
        project_name = os.path.basename(os.path.normpath(root_path))
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        profile_name = getattr(file_filter, 'profile', 'audit').upper()
        
        # Escrita Atômica: grava primeiro em um arquivo temporário (.tmp)
        temp_output = output_file + ".tmp"
        
        read_errors = []
        redacted_secrets = 0
        rendered_blocks: List[str] = []
        
        try:
            with open(temp_output, 'w', encoding='utf-8') as f_out:
                header_text = (
                    "/* " + "="*76 + " */\n"
                    f"/* PROJETO: {project_name}\n"
                    f"/* DATA DE GERAÇÃO: {now_str}\n"
                    f"/* PERFIL DE EXPORTAÇÃO: {profile_name}\n"
                    f"/* TOTAL DE ARQUIVOS CONSOLIDADOS: {total_files}\n"
                    f"/* FERRAMENTA: {__app_name__} v{__version__} (Codebase Context Packer & Auditor)\n"
                    "/* FINALIDADE: Auditoria de código, revisão estática e contexto integral para IAs\n"
                    "/* " + "-"*76 + " */\n"
                    "/* DIRETRIZES DE AUDITORIA PARA MODELOS DE IA (LLMs):\n"
                    "/* 1. Analise exclusivamente as evidências presentes neste contexto consolidado.\n"
                    "/* 2. Diferencie fatos comprovados no código de inferências ou suposições.\n"
                    "/* 3. Se faltar contexto para confirmar uma tese, declare explicitamente a limitação.\n"
                    "/* 4. Cite sempre os caminhos de arquivos e símbolos ao sustentar cada apontamento.\n"
                    "/* " + "="*76 + " */\n\n"
                    "/* " + "-"*76 + " */\n"
                    "/* ESTRUTURA DO PROJETO (ÁRVORE HIERÁRQUICA DE ARQUIVOS)\n"
                    "/* " + "-"*76 + " */\n\n"
                    f"{tree_str}\n\n"
                    "/* " + "="*76 + " */\n"
                    "/* CONTEÚDO DOS ARQUIVOS CONSOLIDADOS DO PROJETO\n"
                    "/* " + "="*76 + " */\n\n"
                )
                f_out.write(header_text)
                
                last_emit = 0.0
                for i, f_path in enumerate(files_to_read, 1):
                    relative_path = os.path.relpath(f_path, root_path).replace("\\", "/")
                    now = time.monotonic()
                    if progress_callback and (i == 1 or i == total_files or (now - last_emit) >= 0.035):
                        last_emit = now
                        progress_callback(i, total_files, f"Lendo: {relative_path}")
                    
                    try:
                        with open(f_path, 'r', encoding='utf-8', errors='ignore') as f_in:
                            content = f_in.read()
                            if scrub_secrets:
                                content, count = SecretScrubber.scrub(content)
                                redacted_secrets += count
                    except Exception as e:
                        read_errors.append((relative_path, str(e)))
                        content = f"// [Erro de leitura no arquivo: {e}]"

                    block = (
                        "/* " + "-"*76 + " */\n"
                        f"// Arquivo: {project_name}/{relative_path}\n"
                        "/* " + "-"*76 + " */\n\n"
                        f"{content}\n\n"
                    )
                    f_out.write(block)
                    if max_kb and max_kb > 0:
                        rendered_blocks.append(block)
            
            # Se a gravação foi bem-sucedida, substitui o arquivo final atomicamente
            atomic_replace(temp_output, output_file)
            
        except Exception:
            safe_remove(temp_output)
            raise

        chunk_files: List[str] = []
        if max_kb and max_kb > 0 and rendered_blocks:
            max_bytes = max_kb * 1024
            base_no_ext, ext = os.path.splitext(output_file)
            part_idx = 1
            current_parts: List[str] = []
            current_size = 0

            def _flush_chunk(idx: int, chunks: List[str]):
                chunk_path = f"{base_no_ext}_part{idx}{ext}"
                chunk_tmp = chunk_path + ".tmp"
                try:
                    with open(chunk_tmp, "w", encoding="utf-8") as f_chunk:
                        f_chunk.write(f"/* PROJETO: {project_name} | PARTE {idx} | PERFIL: {profile_name} */\n\n")
                        if idx == 1:
                            f_chunk.write(f"{tree_str}\n\n")
                        f_chunk.write("".join(chunks))
                    atomic_replace(chunk_tmp, chunk_path)
                    chunk_files.append(chunk_path)
                except Exception:
                    safe_remove(chunk_tmp)
                    raise

            for block in rendered_blocks:
                block_bytes = len(block.encode("utf-8"))
                if current_parts and (current_size + block_bytes > max_bytes):
                    _flush_chunk(part_idx, current_parts)
                    part_idx += 1
                    current_parts = []
                    current_size = 0
                current_parts.append(block)
                current_size += block_bytes

            if current_parts:
                _flush_chunk(part_idx, current_parts)

        return {
            "total_files": total_files,
            "read_errors": read_errors,
            "redacted_secrets": redacted_secrets,
            "chunk_files": chunk_files,
            "profile": profile_name
        }
