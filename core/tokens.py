from typing import Tuple


def estimate_tokens_from_bytes(total_bytes: int) -> int:
    """
    Estimativa rápida de tokens para código-fonte (~4 bytes por token em UTF-8).
    """
    if total_bytes <= 0:
        return 0
    return max(1, total_bytes // 4)


def format_token_count(tokens: int) -> str:
    if tokens >= 1_000_000:
        return f"~{tokens / 1_000_000:.2f}M tokens"
    if tokens >= 1_000:
        return f"~{tokens / 1_000:.1f}k tokens"
    return f"~{tokens} tokens"


def format_size_and_tokens(total_bytes: int) -> Tuple[int, str]:
    """
    Retorna (tokens_estimados, rótulo_formatado_com_compatibilidade_de_IAs).
    """
    tokens = estimate_tokens_from_bytes(total_bytes)
    tok_str = format_token_count(tokens)

    if tokens == 0:
        compat = ""
    elif tokens <= 16_000:
        compat = "cabe em todas as IAs"
    elif tokens <= 100_000:
        compat = "ChatGPT / Claude / Gemini"
    elif tokens <= 180_000:
        compat = "Claude / Gemini"
    elif tokens <= 900_000:
        compat = "Gemini (ou use lotes/MCP)"
    else:
        compat = "grande — recomenda-se filtrar/lotes"

    label = f"{tok_str} ({compat})" if compat else tok_str
    return tokens, label
