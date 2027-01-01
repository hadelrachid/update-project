import os
import shutil
import time
from typing import Optional, Tuple

# Códigos de erro transitórios comuns no Windows (Access Denied / Sharing Violation / Lock Violation)
_WINDOWS_LOCK_ERRORS = {5, 32, 33}

# Extensões sabidamente binárias para evitar leitura desnecessária ao detectar texto
_KNOWN_BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".bmp", ".tiff", ".psd",
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".mp3", ".wav", ".ogg", ".flac",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".o", ".obj", ".pyc", ".pyo", ".pyd", ".whl",
    ".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".wpress",
    ".sqlite", ".sqlite3", ".db", ".class", ".jar", ".wasm",
}


def is_text_file(filepath: str, sample_size: int = 8192) -> bool:
    """
    Detecta se um arquivo é textual analisando a extensão binária conhecida e
    a presença de bytes nulos (\\x00) nos primeiros bytes do conteúdo.
    Permite incluir Dockerfile, Makefile, .go, .java, .toml, .MD etc. sem lista fixa.
    """
    if not os.path.isfile(filepath):
        return False
    ext = os.path.splitext(filepath)[1].lower()
    if ext in _KNOWN_BINARY_EXTENSIONS:
        return False
    try:
        with open(filepath, "rb") as f:
            chunk = f.read(sample_size)
        if not chunk:
            return True
        if b"\x00" in chunk:
            return False
        return True
    except OSError:
        return False


def read_text_resilient(filepath: str) -> Tuple[str, Optional[str]]:
    """
    Lê arquivo texto preservando acentuação: tenta UTF-8 primeiro e faz fallback para
    cp1252 / latin-1 quando necessário. Retorna (conteudo, encoding_fallback_ou_None).
    """
    with open(filepath, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8-sig"), None
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace"), "latin-1"


def _is_transient_lock_error(exc: OSError) -> bool:
    if isinstance(exc, PermissionError):
        return True
    return getattr(exc, "winerror", None) in _WINDOWS_LOCK_ERRORS


def safe_remove(path: str, retries: int = 4, delay: float = 0.1) -> None:
    """Remove um arquivo temporário com retentativas curtas para tolerar locks transitórios no Windows."""
    if not path or not os.path.exists(path):
        return

    for attempt in range(retries):
        try:
            os.remove(path)
            return
        except FileNotFoundError:
            return
        except OSError as exc:
            if not _is_transient_lock_error(exc) or attempt == retries - 1:
                return
            time.sleep(delay * (attempt + 1))


def atomic_replace(src: str, dst: str, retries: int = 10, base_delay: float = 0.1) -> None:
    """
    Substitui `dst` por `src` de forma atômica, com retentativas progressivas para
    contornar locks momentâneos do Windows (antivírus, indexador, IDEs ou QFileSystemModel).
    """
    last_exc: OSError | None = None

    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            last_exc = exc
            if not _is_transient_lock_error(exc):
                raise
            if attempt < retries - 1:
                time.sleep(base_delay * (attempt + 1))

    # Fallback: se `os.replace` ainda falhar por WinError 32 (ex: antivírus segurando rename do .tmp
    # ou editor mantendo o destino aberto sem FILE_SHARE_DELETE), tenta copiar o conteúdo diretamente.
    try:
        shutil.copyfile(src, dst)
        safe_remove(src)
        return
    except OSError:
        pass

    raise PermissionError(
        f"Não foi possível finalizar a gravação de '{dst}' porque o arquivo está bloqueado "
        f"por outro processo (antivírus, editor de texto ou Windows Explorer). "
        f"Feche programas que estejam usando a pasta e tente novamente. Detalhe: {last_exc}"
    ) from last_exc
