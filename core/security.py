import re
from typing import List, Tuple


class SecretScrubber:
    """
    Detector e mascarador de segredos/credenciais para evitar vazamentos acidentais
    ao enviar contexto consolidado para modelos de IA.
    """

    # Padrões de alta confiança (chaves com prefixo conhecido ou blocos PEM)
    _PATTERNS: List[Tuple[re.Pattern, str]] = [
        # Blocos de chaves privadas PEM (RSA, EC, OPENSSH, etc.)
        (
            re.compile(
                r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
            ),
            "[REDACTED_PRIVATE_KEY]",
        ),
        # OpenAI / Anthropic / NVIDIA / GitHub / Google / AWS / Stripe / Slack
        (re.compile(r"\bsk-(?:proj-|ant-api\d*-)?[A-Za-z0-9_\-]{20,}\b"), "[REDACTED_API_KEY]"),
        (re.compile(r"\bnvapi-[A-Za-z0-9_\-]{20,}\b"), "[REDACTED_NVIDIA_KEY]"),
        (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b"), "[REDACTED_GITHUB_TOKEN]"),
        (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b"), "[REDACTED_GITHUB_TOKEN]"),
        (re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"), "[REDACTED_GOOGLE_API_KEY]"),
        (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_ACCESS_KEY]"),
        (re.compile(r"\b(?:sk|rk)_live_[0-9a-zA-Z]{20,}\b"), "[REDACTED_STRIPE_KEY]"),
        (re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b"), "[REDACTED_SLACK_TOKEN]"),
        # Tokens Bearer JWT longos
        (
            re.compile(r"(Bearer\s+)(eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})"),
            r"\1[REDACTED_JWT]",
        ),
        # Atribuições explícitas em arquivos de config/código (ex: API_KEY = "valor_longo")
        (
            re.compile(
                r"""((?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|db[_-]?pass(?:word)?|client[_-]?secret)\s*[:=]\s*['"])([^'"\s]{12,})(['"])""",
                re.IGNORECASE,
            ),
            r"\1[REDACTED_SECRET]\3",
        ),
    ]

    @classmethod
    def scrub(cls, text: str) -> Tuple[str, int]:
        """
        Substitui credenciais detectadas por marcadores seguros.
        Retorna (texto_sanitizado, total_de_segredos_mascarados).
        """
        if not text:
            return text, 0

        total_redactions = 0
        sanitized = text
        for pattern, replacement in cls._PATTERNS:
            sanitized, count = pattern.subn(replacement, sanitized)
            total_redactions += count

        return sanitized, total_redactions
