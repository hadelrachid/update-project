import re
from typing import List, Tuple


class SecretScrubber:
    """
    Detector e mascarador de segredos/credenciais para evitar vazamentos acidentais
    ao enviar contexto consolidado para modelos de IA, evitando falsos positivos em código legítimo.
    """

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
        # Senhas embutidas em URLs de banco/serviço (postgres://user:pass@host, mysql://, redis://, etc.)
        (
            re.compile(
                r"((?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|amqp|amqps)://[^:\s/@]+:)([^@\s/]+)(@)",
                re.IGNORECASE,
            ),
            r"\1[REDACTED_URL_PASSWORD]\3",
        ),
        # WordPress / PHP define('DB_PASSWORD', '...') e chaves de autenticação WP
        (
            re.compile(
                r"""(define\(\s*['"](?:DB_PASSWORD|AUTH_KEY|SECURE_AUTH_KEY|LOGGED_IN_KEY|NONCE_KEY|AUTH_SALT|SECURE_AUTH_SALT|LOGGED_IN_SALT|NONCE_SALT|[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD))['"]\s*,\s*['"])([^'"]{4,})(['"]\s*\))""",
                re.IGNORECASE,
            ),
            r"\1[REDACTED_SECRET]\3",
        ),
        # JSON: "password": "...", "token": "...", "api_key": "...", "secret": "..."
        (
            re.compile(
                r"""(["'](?:[a-z0-9_-]*(?:password|passwd|secret|token|api[_-]?key|private[_-]?key))["']\s*:\s*["'])([^"'\s]{4,})(["'])""",
                re.IGNORECASE,
            ),
            r"\1[REDACTED_SECRET]\3",
        ),
        # Atribuições com aspas (Python/PHP/JS/YAML): password = "...", PASSWORD="...", SECRET_KEY: "..."
        (
            re.compile(
                r"""(\b(?:[a-z0-9_]*(?:password|passwd|db_pass|api[_-]?key|secret[_-]?key|client[_-]?secret|access[_-]?token|auth[_-]?token|private[_-]?key))\s*[:=]\s*['"])([^'"\s]{4,})(['"])""",
                re.IGNORECASE,
            ),
            r"\1[REDACTED_SECRET]\3",
        ),
        # Atribuições sem aspas (.env / YAML / shell): PASSWORD=..., SMTP_PASSWORD=..., SECRET_KEY: ...
        # Evita falsos positivos em expressões de código (não casa valores com (), $, {}, [], ou chamadas com ponto)
        (
            re.compile(
                r"""(^|\n)([ \t]*(?:export\s+)?[A-Z0-9_]*(?:PASSWORD|PASSWD|DB_PASS|API_KEY|SECRET_KEY|ACCESS_TOKEN|AUTH_TOKEN|CLIENT_SECRET|PRIVATE_KEY)[ \t]*[:=][ \t]*)([^\s#'"()$\{\}\[\]\.,;\r\n]{4,})(?=[ \t]*(?:#.*)?(?:\r?\n|$))""",
                re.IGNORECASE,
            ),
            r"\1\2[REDACTED_SECRET]",
        ),
    ]

    @classmethod
    def scrub_with_details(cls, text: str) -> Tuple[str, int, List[int]]:
        """
        Substitui credenciais detectadas por marcadores seguros e rastreia as linhas afetadas.
        Retorna (texto_sanitizado, total_redactions, linhas_afetadas_1_indexed).
        """
        if not text:
            return text, 0, []

        total_redactions = 0
        affected_lines = set()
        sanitized = text

        for pattern, replacement in cls._PATTERNS:
            matches = list(pattern.finditer(sanitized))
            if not matches:
                continue
            for m in matches:
                start_line = sanitized.count("\n", 0, m.start()) + 1
                if m.group(0).startswith("\n"):
                    start_line += 1
                affected_lines.add(start_line)
            sanitized, count = pattern.subn(replacement, sanitized)
            total_redactions += count

        return sanitized, total_redactions, sorted(affected_lines)

    @classmethod
    def scrub(cls, text: str) -> Tuple[str, int]:
        """Compatibilidade: retorna (texto_sanitizado, total_de_segredos_mascarados)."""
        sanitized, count, _ = cls.scrub_with_details(text)
        return sanitized, count
