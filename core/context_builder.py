import os
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from config.settings import is_test_file
from core.contracts import FilePolicy
from core.fs_utils import read_text_resilient
from core.manifest import build_integrity_summary, format_integrity_manifest
from core.models import FileNode
from core.scanner import Scanner
from core.security import SecretScrubber
from core.tree_formatter import TreeFormatter
from version import __app_name__, __version__


class ContextBuilder:
    """
    Construtor em memória de árvore, estatísticas e contexto consolidado de projetos.
    Reutilizado por integrações (Clipboard e servidor MCP) sem necessidade de gravar .txt no disco.
    """

    def _validate_root(self, root_path: str) -> str:
        if not root_path or not root_path.strip():
            raise ValueError("O caminho do projeto (path) não pode ser vazio.")
        real_root = os.path.realpath(os.path.abspath(root_path))
        if not os.path.isdir(real_root):
            raise FileNotFoundError(f"Diretório não encontrado: {root_path}")
        return real_root

    def _resolve_subpaths(self, real_root: str, subpaths: Optional[List[str]]) -> Optional[List[str]]:
        if not subpaths:
            return None
        resolved: List[str] = []
        root_prefix = real_root if real_root.endswith(os.sep) else real_root + os.sep
        for sp in subpaths:
            if not sp or not str(sp).strip():
                continue
            candidate = os.path.realpath(os.path.join(real_root, sp))
            if candidate != real_root and not candidate.startswith(root_prefix):
                raise ValueError(f"Subcaminho fora da raiz do projeto não permitido: {sp}")
            if not os.path.exists(candidate):
                raise FileNotFoundError(f"Subcaminho não encontrado no projeto: {sp}")
            resolved.append(candidate)
        return resolved or None

    def _matches_subpaths(self, file_path: str, resolved_subpaths: Optional[List[str]]) -> bool:
        if not resolved_subpaths:
            return True
        real_file = os.path.realpath(file_path)
        for sp in resolved_subpaths:
            if real_file == sp:
                return True
            sp_prefix = sp if sp.endswith(os.sep) else sp + os.sep
            if real_file.startswith(sp_prefix):
                return True
        return False

    def collect_paths(
        self,
        root_path: str,
        file_filter: FilePolicy,
        subpaths: Optional[List[str]] = None,
    ) -> Tuple[str, Set[str], int, int]:
        """Escaneia o projeto respeitando FilePolicy e retorna (real_root, selected_paths, total_dirs, total_files)."""
        real_root = self._validate_root(root_path)
        resolved_subpaths = self._resolve_subpaths(real_root, subpaths)

        scanner = Scanner(real_root, file_filter, is_test_file)
        root_node = scanner.scan()

        selected_paths: Set[str] = set()
        matched_dirs = 0
        matched_files = 0

        def walk_node(node: FileNode):
            nonlocal matched_dirs, matched_files
            for child in node.children:
                if child.is_dir:
                    if self._matches_subpaths(child.path, resolved_subpaths):
                        matched_dirs += 1
                    walk_node(child)
                else:
                    if self._matches_subpaths(child.path, resolved_subpaths):
                        selected_paths.add(child.path)
                        matched_files += 1

        walk_node(root_node)
        return real_root, selected_paths, matched_dirs, matched_files

    def build_tree(
        self,
        root_path: str,
        file_filter: FilePolicy,
        subpaths: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        real_root, selected_paths, total_dirs, total_files = self.collect_paths(
            root_path, file_filter, subpaths=subpaths
        )
        tree_str = TreeFormatter.get_tree_string(real_root, selected_paths)
        return {
            "project": os.path.basename(os.path.normpath(real_root)),
            "root_path": real_root,
            "profile": getattr(file_filter, "profile", "audit").upper(),
            "total_dirs": total_dirs,
            "total_files": total_files,
            "tree": tree_str,
        }

    def list_files(
        self,
        root_path: str,
        file_filter: FilePolicy,
        subpaths: Optional[List[str]] = None,
        extensions: Optional[List[str]] = None,
        only_reportable: bool = False,
    ) -> Dict[str, Any]:
        real_root, selected_paths, _, _ = self.collect_paths(
            root_path, file_filter, subpaths=subpaths
        )
        norm_exts = None
        if extensions:
            norm_exts = tuple(e.lower() if e.startswith(".") else f".{e.lower()}" for e in extensions)

        rel_files: List[str] = []
        for path in sorted(selected_paths):
            rel = os.path.relpath(path, real_root).replace("\\", "/")
            if only_reportable:
                try:
                    allowed = file_filter.is_allowed_for_report(path, rel_path=rel)
                except TypeError:
                    allowed = file_filter.is_allowed_for_report(path)
                if not allowed:
                    continue
            if norm_exts and not path.lower().endswith(norm_exts):
                continue
            rel_files.append(rel)

        return {
            "project": os.path.basename(os.path.normpath(real_root)),
            "profile": getattr(file_filter, "profile", "audit").upper(),
            "total": len(rel_files),
            "files": rel_files,
        }

    def build_stats(
        self,
        root_path: str,
        file_filter: FilePolicy,
        subpaths: Optional[List[str]] = None,
        top_n: int = 10,
    ) -> Dict[str, Any]:
        real_root, selected_paths, total_dirs, total_files = self.collect_paths(
            root_path, file_filter, subpaths=subpaths
        )
        ext_counts: Counter = Counter()
        total_bytes = 0
        sized_files: List[Tuple[int, str]] = []

        for path in selected_paths:
            ext = os.path.splitext(path)[1].lower() or "(sem extensão)"
            ext_counts[ext] += 1
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            total_bytes += size
            rel = os.path.relpath(path, real_root).replace("\\", "/")
            sized_files.append((size, rel))

        sized_files.sort(key=lambda item: item[0], reverse=True)
        largest = [
            {"path": rel, "bytes": size, "kb": round(size / 1024, 2)}
            for size, rel in sized_files[: max(1, top_n)]
        ]

        return {
            "project": os.path.basename(os.path.normpath(real_root)),
            "root_path": real_root,
            "profile": getattr(file_filter, "profile", "audit").upper(),
            "total_dirs": total_dirs,
            "total_files": total_files,
            "total_bytes": total_bytes,
            "total_mb": round(total_bytes / (1024 * 1024), 2),
            "by_extension": dict(ext_counts.most_common()),
            "largest_files": largest,
        }

    def build_context(
        self,
        root_path: str,
        file_filter: FilePolicy,
        subpaths: Optional[List[str]] = None,
        max_chars: int = 200_000,
        include_tree: bool = True,
        scrub_secrets: bool = True,
        selected_paths_override: Optional[Set[str]] = None,
        start_line: Optional[int] = None,
        end_line: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Monta o contexto estruturado de auditoria em memória, com manifesto de integridade completo."""
        real_root = self._validate_root(root_path)
        inv_scanner = Scanner(real_root, file_filter, is_test_file)
        inv_root = inv_scanner.scan()

        omitted_items: List[Tuple[str, str]] = []
        omitted_seen: Set[str] = set()

        def _add_omitted(rel_path: str, reason: str):
            if rel_path not in omitted_seen:
                omitted_seen.add(rel_path)
                omitted_items.append((rel_path, reason))

        for ign_rel, ign_reason in inv_scanner.ignored_items:
            _add_omitted(ign_rel, ign_reason)

        if selected_paths_override is not None:
            selected_paths = set(selected_paths_override)
            unselected_reason = "não selecionado"
        else:
            resolved_subpaths = self._resolve_subpaths(real_root, subpaths)
            selected_paths = set()
            unselected_reason = "fora do escopo"

            def _collect_scoped(node: FileNode):
                for child in node.children:
                    if child.is_dir:
                        _collect_scoped(child)
                    else:
                        if self._matches_subpaths(child.path, resolved_subpaths):
                            selected_paths.add(child.path)

            _collect_scoped(inv_root)

        selected_norm = {os.path.normcase(os.path.abspath(p)) for p in selected_paths}

        def _record_unselected(node: FileNode):
            for child in node.children:
                if child.is_dir:
                    _record_unselected(child)
                else:
                    if os.path.normcase(os.path.abspath(child.path)) not in selected_norm:
                        rel_child = os.path.relpath(child.path, real_root).replace("\\", "/")
                        _add_omitted(rel_child, unselected_reason)

        _record_unselected(inv_root)

        files_to_read: List[str] = []
        for p in sorted(selected_paths):
            if os.path.isdir(p):
                continue
            rel = os.path.relpath(p, real_root).replace("\\", "/")
            if hasattr(file_filter, "evaluate_for_report"):
                allowed, reason = file_filter.evaluate_for_report(p, rel_path=rel)
            else:
                allowed = file_filter.is_allowed_for_report(p)
                reason = None if allowed else "filtrado"
            if allowed:
                files_to_read.append(p)
            else:
                _add_omitted(rel, reason or "filtrado")

        if start_line is not None or end_line is not None:
            if start_line is not None and int(start_line) < 1:
                raise ValueError("start_line deve ser maior ou igual a 1.")
            if end_line is not None and int(end_line) < 1:
                raise ValueError("end_line deve ser maior ou igual a 1.")
            if start_line is not None and end_line is not None and int(end_line) < int(start_line):
                raise ValueError("end_line deve ser maior ou igual a start_line.")
            if len(files_to_read) != 1:
                raise ValueError(
                    "A paginação por linhas (start_line/end_line) exige exatamente 1 arquivo elegível em 'subpaths'."
                )

        project_name = os.path.basename(os.path.normpath(real_root))
        profile_name = getattr(file_filter, "profile", "audit").upper()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        tree_section = ""
        if include_tree:
            # Árvore mostra todos os caminhos selecionados (inclusive binários) para visão fiel do escopo
            tree_str = TreeFormatter.get_tree_string(real_root, selected_paths)
            tree_section = (
                "/* " + "-" * 76 + " */\n"
                "/* ESTRUTURA DO ESCOPO\n"
                "/* " + "-" * 76 + " */\n\n"
                f"{tree_str}\n\n"
            )

        read_errors: List[Tuple[str, str]] = []
        encoding_warnings: List[Tuple[str, str]] = []
        redacted_files: Dict[str, List[int]] = {}
        redacted_secrets = 0
        candidate_blocks: List[Tuple[str, str]] = []

        for f_path in files_to_read:
            rel_path = os.path.relpath(f_path, real_root).replace("\\", "/")
            try:
                content, enc_fallback = read_text_resilient(f_path)
                if enc_fallback:
                    encoding_warnings.append((rel_path, enc_fallback))
                if scrub_secrets:
                    content, count, lines = SecretScrubber.scrub_with_details(content)
                    if count > 0:
                        redacted_secrets += count
                        redacted_files[rel_path] = lines
                if start_line is not None or end_line is not None:
                    all_lines = content.splitlines(keepends=True)
                    total_lines = len(all_lines)
                    s_line = max(1, int(start_line or 1))
                    e_line = int(end_line) if end_line is not None else total_lines
                    clamped_end = min(e_line, total_lines)
                    if s_line > total_lines:
                        content = ""
                        rel_display = f"{rel_path} (linhas {s_line}-{e_line} fora do intervalo; arquivo possui {total_lines} linhas)"
                        _add_omitted(rel_path, f"paginado (fora do intervalo; total {total_lines} linhas)")
                    else:
                        s_idx = s_line - 1
                        content = "".join(all_lines[s_idx:clamped_end])
                        rel_display = f"{rel_path} (linhas {s_line}-{clamped_end} de {total_lines})"
                        if s_idx > 0 or clamped_end < total_lines:
                            _add_omitted(rel_path, f"paginado (linhas {s_line}-{clamped_end} de {total_lines})")
                else:
                    rel_display = rel_path
            except Exception as exc:
                read_errors.append((rel_path, str(exc)))
                content = f"// [Erro de leitura no arquivo: {exc}]"
                rel_display = rel_path

            block = (
                "/* " + "-" * 76 + " */\n"
                f"// Arquivo: {project_name}/{rel_display}\n"
                "/* " + "-" * 76 + " */\n\n"
                f"{content}\n\n"
            )
            candidate_blocks.append((rel_path, block))

        # Montagem com controle real e garantido de max_chars sobre o contexto final renderizado
        def _assemble(
            pairs: List[Tuple[str, str]],
            lim_omitted: List[str],
            active_tree_section: str = tree_section,
            max_manifest_omitted: int = 120,
        ):
            cur_omitted = list(omitted_items) + [(p, "limite") for p in lim_omitted]
            inc_names = [p for p, _ in pairs]
            body = "".join(b for _, b in pairs)
            trunc_footer = ""
            if lim_omitted:
                preview = "\n".join(f"  - {p}" for p in lim_omitted[:25])
                if len(lim_omitted) > 25:
                    preview += f"\n  - ... (+{len(lim_omitted) - 25} arquivo(s))"
                trunc_footer = (
                    "\n/* " + "!" * 76 + " */\n"
                    f"/* LIMITE DE CARACTERES ATINGIDO ({max_chars} chars).\n"
                    f"/* Incluídos: {len(inc_names)} | Omitidos por limite: {len(lim_omitted)}\n"
                    "/* Para ler os arquivos omitidos, chame get_module_context especificando subpaths:\n"
                    f"{preview}\n"
                    "/* " + "!" * 76 + " */\n"
                )
            header = (
                "/* " + "=" * 76 + " */\n"
                f"/* PROJETO: {project_name}\n"
                f"/* DATA DE GERAÇÃO: {now_str}\n"
                f"/* PERFIL DE EXPORTAÇÃO: {profile_name}\n"
                f"/* ESCOPO: {', '.join(subpaths) if subpaths else 'PROJETO COMPLETO'}\n"
                f"/* TOTAL DE ARQUIVOS INCLUÍDOS: {len(inc_names)}\n"
                f"/* FERRAMENTA: {__app_name__} v{__version__} (In-Memory Context)\n"
                "/* " + "=" * 76 + " */\n\n"
            )
            est_bytes = len((header + active_tree_section + body + trunc_footer).encode("utf-8")) + 400
            summary = build_integrity_summary(
                included_count=len(inc_names),
                omitted_items=cur_omitted,
                redacted_files=redacted_files,
                encoding_warnings=encoding_warnings,
                read_errors=read_errors,
                content_bytes=est_bytes,
            )
            manifest = format_integrity_manifest(summary, max_omitted_preview=max_manifest_omitted) + "\n"
            full_text = header + manifest + active_tree_section + body + trunc_footer
            return full_text, summary, cur_omitted, inc_names

        if max_chars and max_chars > 0:
            # Seleção gulosa: pula arquivos grandes que não cabem e continua incluindo os menores
            included_pairs: List[Tuple[str, str]] = []
            omitted_by_limit: List[str] = []
            base_text, _, _, _ = _assemble([], [p for p, _ in candidate_blocks])
            running_overhead = len(base_text)
            running_body = 0

            for rel_path, block in candidate_blocks:
                block_len = len(block)
                if running_overhead + running_body + block_len <= max_chars:
                    included_pairs.append((rel_path, block))
                    running_body += block_len
                else:
                    omitted_by_limit.append(rel_path)

            active_tree = tree_section
            manifest_limit = 120
            final_context, integrity_summary, final_omitted, included_files = _assemble(
                included_pairs, omitted_by_limit, active_tree, manifest_limit
            )

            # Ajuste fino caso o manifesto/rodapé tenha crescido ligeiramente acima do limite
            while len(final_context) > max_chars and included_pairs:
                dropped_rel, _ = included_pairs.pop()
                omitted_by_limit.append(dropped_rel)
                final_context, integrity_summary, final_omitted, included_files = _assemble(
                    included_pairs, omitted_by_limit, active_tree, manifest_limit
                )

            # Degradação progressiva se árvore + manifesto sozinhos ultrapassarem max_chars
            if len(final_context) > max_chars and active_tree:
                active_tree = (
                    "/* " + "-" * 76 + " */\n"
                    "/* ESTRUTURA DO ESCOPO (truncada para respeitar max_chars)\n"
                    "/* " + "-" * 76 + " */\n\n"
                )
                final_context, integrity_summary, final_omitted, included_files = _assemble(
                    included_pairs, omitted_by_limit, active_tree, manifest_limit
                )

            if len(final_context) > max_chars:
                for smaller_limit in (20, 5, 0):
                    manifest_limit = smaller_limit
                    final_context, integrity_summary, final_omitted, included_files = _assemble(
                        included_pairs, omitted_by_limit, active_tree, manifest_limit
                    )
                    if len(final_context) <= max_chars:
                        break

            # Garantia matemática final: nunca exceder max_chars
            if len(final_context) > max_chars:
                suffix = "\n/* LIMITE DE CARACTERES ATINGIDO (truncado) */\n"
                if max_chars > len(suffix):
                    final_context = final_context[: max_chars - len(suffix)] + suffix
                else:
                    final_context = final_context[:max_chars]
        else:
            included_pairs = list(candidate_blocks)
            omitted_by_limit = []
            final_context, integrity_summary, final_omitted, included_files = _assemble(
                included_pairs, omitted_by_limit
            )

        truncated = len(omitted_by_limit) > 0

        return {
            "project": project_name,
            "profile": profile_name,
            "included_count": len(included_files),
            "omitted_count": len(final_omitted),
            "omitted_files": [p for p, _ in final_omitted],
            "omitted_by_limit": omitted_by_limit,
            "truncated": truncated,
            "read_errors": read_errors,
            "encoding_warnings": encoding_warnings,
            "redacted_secrets": redacted_secrets,
            "redacted_files": redacted_files,
            "integrity": integrity_summary,
            "context": final_context,
        }
