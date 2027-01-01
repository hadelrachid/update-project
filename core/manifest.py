from typing import Any, Dict, List, Optional, Tuple

from core.tokens import estimate_tokens_from_bytes, format_token_count


def build_integrity_summary(
    included_count: int,
    omitted_items: List[Tuple[str, str]],
    redacted_files: Dict[str, List[int]],
    encoding_warnings: List[Tuple[str, str]],
    read_errors: List[Tuple[str, str]],
    content_bytes: int,
) -> Dict[str, Any]:
    """
    Constrói um resumo estruturado de integridade e completude do contexto exportado.
    Compartilhado de forma idêntica por GUI, CLI e servidor MCP.
    """
    has_omissions = len(omitted_items) > 0 or len(read_errors) > 0
    completeness = "PARCIAL" if has_omissions else "COMPLETO"
    estimated_tokens = estimate_tokens_from_bytes(content_bytes)
    total_redacted_files = len(redacted_files)

    return {
        "completeness": completeness,
        "included_count": included_count,
        "omitted_count": len(omitted_items),
        "omitted_items": [{"path": p, "reason": r} for p, r in omitted_items],
        "redacted_files": {p: lines for p, lines in redacted_files.items()},
        "redacted_file_count": total_redacted_files,
        "encoding_warnings": [{"path": p, "encoding": enc} for p, enc in encoding_warnings],
        "read_errors": [{"path": p, "error": err} for p, err in read_errors],
        "tokenization": {
            "method": "heuristic_bytes_div_4",
            "exact": False,
            "estimated_tokens": estimated_tokens,
            "label": f"{format_token_count(estimated_tokens)} (estimativa heurística)",
        },
    }


def format_integrity_manifest(summary: Dict[str, Any], max_omitted_preview: int = 30) -> str:
    """Formata o bloco textual de Completude e Integridade para cabeçalhos de IA."""
    lines: List[str] = [
        "/* " + "-" * 76 + " */",
        "/* MANIFESTO DE INTEGRIDADE E COMPLETUDE DO CONTEXTO:",
        f"/* COMPLETUDE: {summary['completeness']}",
        f"/* Incluídos: {summary['included_count']} | Fora do contexto: {summary['omitted_count']}",
        f"/* Tokens: {summary['tokenization']['label']}",
    ]

    omitted = summary["omitted_items"]
    if omitted:
        shown = omitted[:max_omitted_preview]
        formatted_omitted = ", ".join(f"{item['path']} ({item['reason']})" for item in shown)
        if len(omitted) > max_omitted_preview:
            formatted_omitted += f", ... (+{len(omitted) - max_omitted_preview} arquivo(s))"
        lines.append(f"/* Fora: {formatted_omitted}")

    redacted = summary["redacted_files"]
    if redacted:
        redacted_entries = []
        for path, line_nums in sorted(redacted.items()):
            ln_str = ", ".join(str(n) for n in line_nums[:10])
            if len(line_nums) > 10:
                ln_str += ", ..."
            redacted_entries.append(f"{path} (linhas {ln_str})")
        lines.append(f"/* Alterados por mascaramento: {'; '.join(redacted_entries)}")

    enc_warns = summary["encoding_warnings"]
    if enc_warns:
        enc_str = ", ".join(f"{w['path']} (fallback {w['encoding']})" for w in enc_warns)
        lines.append(f"/* Avisos de codificação: {enc_str}")

    read_errs = summary["read_errors"]
    if read_errs:
        err_str = ", ".join(f"{e['path']} ({e['error']})" for e in read_errs)
        lines.append(f"/* Erros de leitura: {err_str}")

    lines.append("/* " + "-" * 76 + " */")
    return "\n".join(lines) + "\n"
