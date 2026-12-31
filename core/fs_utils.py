import os
import shutil
import time

# Códigos de erro transitórios comuns no Windows (Access Denied / Sharing Violation / Lock Violation)
_WINDOWS_LOCK_ERRORS = {5, 32, 33}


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
