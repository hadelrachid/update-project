import json
import os
import sys
import tempfile
from typing import Any, Dict, Iterable, List, Optional, Set

from config.settings import COMMON_IGNORE_DIRS, COMMON_IGNORE_FILES

SCHEMA_VERSION = 1
APP_CONFIG_DIR_NAME = "UpdateProject"
PREFERENCES_FILENAME = "preferences.json"


def get_preferences_path(preferences_path: Optional[str] = None) -> str:
    """Resolve o caminho centralizado do arquivo preferences.json."""
    if preferences_path:
        return os.path.abspath(preferences_path)

    env_override = os.environ.get("UPDATE_PROJECT_PREFS_PATH", "").strip()
    if env_override:
        return os.path.abspath(env_override)

    if os.name == "nt":
        base_dir = os.environ.get("APPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Roaming"
        )
    else:
        base_dir = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config"
        )

    return os.path.join(base_dir, APP_CONFIG_DIR_NAME, PREFERENCES_FILENAME)


def normalize_project_key(root_path: str) -> str:
    """Normaliza o caminho da pasta raiz para servir de chave estável no JSON."""
    if not root_path or not root_path.strip():
        return ""
    normalized = os.path.normcase(os.path.abspath(os.path.normpath(root_path)))
    return normalized.replace("\\", "/")


def normalize_rel_path(rel_path: str) -> str:
    """Normaliza caminhos relativos com barra '/' para portabilidade."""
    if not rel_path:
        return ""
    cleaned = rel_path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.strip("/")
    return "" if cleaned == "." else cleaned


def get_default_global_rules() -> List[Dict[str, Any]]:
    """Retorna as regras globais iniciais preservando paridade com COMMON_IGNORE_*."""
    return [
        {"pattern": pattern, "active": True}
        for pattern in (COMMON_IGNORE_DIRS + COMMON_IGNORE_FILES)
    ]


def sanitize_rules(rules: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Valida, limpa espaços e remove duplicatas case-insensitive mantendo a ordem."""
    cleaned: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for entry in rules or []:
        if not isinstance(entry, dict):
            continue
        pattern = str(entry.get("pattern", "")).strip()
        if not pattern:
            continue
        key = pattern.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({"pattern": pattern, "active": bool(entry.get("active", True))})
    return cleaned


def _default_legacy_candidates() -> List[str]:
    """Lista locais legados de ignore_rules.json para migração única."""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates: List[str] = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), "ignore_rules.json"))
    candidates.append(os.path.join(project_root, "dist", "UpdateProject", "ignore_rules.json"))
    candidates.append(os.path.join(project_root, "ignore_rules.json"))

    unique: List[str] = []
    seen: Set[str] = set()
    for path in candidates:
        norm = normalize_project_key(path)
        if norm and norm not in seen:
            seen.add(norm)
            unique.append(path)
    return unique


def _read_legacy_rules(legacy_paths: Optional[Iterable[str]] = None) -> Optional[List[Dict[str, Any]]]:
    """Lê o ignore_rules.json legado mais recente encontrado, se válido."""
    if legacy_paths is None:
        existing = [p for p in _default_legacy_candidates() if os.path.isfile(p)]
        existing.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    else:
        existing = [p for p in legacy_paths if p and os.path.isfile(p)]

    for path in existing:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            raw_rules = payload.get("rules") if isinstance(payload, dict) else None
            if isinstance(raw_rules, list):
                return sanitize_rules(raw_rules)
        except Exception:
            continue
    return None


def _empty_preferences() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "last_project_dir": "",
        "projects": {},
    }


def load_preferences(
    preferences_path: Optional[str] = None,
    legacy_paths: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Carrega o preferences.json centralizado (com migração automática de legado)."""
    target = get_preferences_path(preferences_path)
    if os.path.isfile(target):
        try:
            with open(target, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                data = _empty_preferences()
                data.update(loaded)
                if not isinstance(data.get("projects"), dict):
                    data["projects"] = {}
                return data
        except Exception:
            return _empty_preferences()

    # Migra apenas na ausência de preferences.json; quando preferences_path for explicitado
    # em testes sem legacy_paths, não lê diretórios globais reais do usuário/repositório.
    data = _empty_preferences()
    should_check_legacy = legacy_paths is not None or preferences_path is None
    if should_check_legacy:
        migrated_rules = _read_legacy_rules(legacy_paths=legacy_paths)
        if migrated_rules is not None:
            data["global_rules"] = migrated_rules
            try:
                save_preferences(data, preferences_path=target)
            except OSError:
                pass
    return data


def save_preferences(data: Dict[str, Any], preferences_path: Optional[str] = None) -> str:
    """Grava preferences.json de forma atômica (.tmp + os.replace)."""
    target = get_preferences_path(preferences_path)
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)

    payload = dict(data)
    payload.setdefault("schema_version", SCHEMA_VERSION)
    if not isinstance(payload.get("projects"), dict):
        payload["projects"] = {}

    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent or ".",
            prefix=".preferences_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(payload, tmp_file, indent=2, ensure_ascii=False)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise
    return target


def load_global_rules(
    preferences_path: Optional[str] = None,
    legacy_paths: Optional[Iterable[str]] = None,
) -> List[Dict[str, Any]]:
    """Carrega regras globais salvas pelo usuário sem remover nem reinjetar padrões."""
    data = load_preferences(preferences_path=preferences_path, legacy_paths=legacy_paths)
    if "global_rules" in data and isinstance(data["global_rules"], list):
        return sanitize_rules(data["global_rules"])
    return get_default_global_rules()


def save_global_rules(
    rules: Iterable[Dict[str, Any]],
    preferences_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Persiste as regras globais de exceção no JSON centralizado."""
    cleaned = sanitize_rules(rules)
    data = load_preferences(preferences_path=preferences_path, legacy_paths=[])
    data["global_rules"] = cleaned
    save_preferences(data, preferences_path=preferences_path)
    return cleaned


def get_disabled_default_patterns(rules: Iterable[Dict[str, Any]]) -> Set[str]:
    """Identifica padrões default (COMMON_IGNORE_*) desativados ou removidos pelo usuário."""
    active_lower: Set[str] = set()
    for entry in rules or []:
        if isinstance(entry, dict) and entry.get("active", True):
            pat = str(entry.get("pattern", "")).strip().lower()
            if pat:
                active_lower.add(pat)

    disabled: Set[str] = set()
    for default_pat in COMMON_IGNORE_DIRS + COMMON_IGNORE_FILES:
        if default_pat.lower() not in active_lower:
            disabled.add(default_pat)
    return disabled


def load_project_prefs(
    root_path: str,
    preferences_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Retorna preferências salvas de uma pasta específica (perfil e caminhos excluídos)."""
    key = normalize_project_key(root_path)
    if not key:
        return {}
    data = load_preferences(preferences_path=preferences_path, legacy_paths=[])
    raw = data.get("projects", {}).get(key)
    if not isinstance(raw, dict):
        return {}

    result: Dict[str, Any] = {}
    if isinstance(raw.get("profile"), str) and raw["profile"].strip():
        result["profile"] = raw["profile"].strip()

    raw_excluded = raw.get("excluded_paths")
    if isinstance(raw_excluded, list):
        normalized = sorted(
            {normalize_rel_path(str(p)) for p in raw_excluded if normalize_rel_path(str(p))}
        )
        result["excluded_paths"] = normalized
    else:
        result["excluded_paths"] = []
    return result


def save_project_prefs(
    root_path: str,
    profile: Optional[str] = None,
    excluded_paths: Optional[Iterable[str]] = None,
    set_last_project: bool = True,
    preferences_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Salva perfil e/ou caminhos excluídos para uma pasta específica."""
    key = normalize_project_key(root_path)
    if not key:
        return {}

    data = load_preferences(preferences_path=preferences_path, legacy_paths=[])
    projects = data.setdefault("projects", {})
    existing = projects.get(key)
    entry: Dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}

    if profile is not None:
        entry["profile"] = str(profile).strip()
    if excluded_paths is not None:
        cleaned = sorted(
            {
                normalize_rel_path(str(item))
                for item in excluded_paths
                if normalize_rel_path(str(item))
            }
        )
        entry["excluded_paths"] = cleaned

    projects[key] = entry
    if set_last_project:
        data["last_project_dir"] = os.path.normpath(root_path)

    save_preferences(data, preferences_path=preferences_path)
    return entry


def get_last_project_dir(preferences_path: Optional[str] = None) -> str:
    """Retorna o último diretório de projeto aberto pelo usuário."""
    data = load_preferences(preferences_path=preferences_path, legacy_paths=[])
    last_dir = data.get("last_project_dir", "")
    return last_dir.strip() if isinstance(last_dir, str) else ""


def set_last_project_dir(root_path: str, preferences_path: Optional[str] = None) -> None:
    """Atualiza apenas o último diretório de projeto aberto."""
    if not root_path or not root_path.strip():
        return
    data = load_preferences(preferences_path=preferences_path, legacy_paths=[])
    data["last_project_dir"] = os.path.normpath(root_path)
    save_preferences(data, preferences_path=preferences_path)
