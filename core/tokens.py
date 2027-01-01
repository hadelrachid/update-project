from typing import Tuple


def estimate_tokens_from_bytes(total_bytes: int) -> int:
    """
    Estimativa heurística rápida de tokens para código-fonte (~4 bytes por token em UTF-8).
    Não substitui um tokenizador exato de cada modelo; serve apenas como referência visual.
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
    Retorna (tokens_estimados, rótulo_heurístico_transparente).
    Evita promessas frágeis de compatibilidade fixa entre modelos.
    """
    tokens = estimate_tokens_from_bytes(total_bytes)
    tok_str = format_token_count(tokens)
    label = f"{tok_str} (est. texto)" if tokens > 0 else "0 tokens"
    return tokens, label
