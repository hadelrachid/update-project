from dataclasses import dataclass
from enum import Enum
from typing import Dict, FrozenSet
from config.settings import COMMON_IGNORE_DIRS, COMMON_IGNORE_FILES, DIST_EXTRA_IGNORE_DIRS

class ProfileName(str, Enum):
    AUDIT = "audit"
    DIST = "dist"

@dataclass(frozen=True, slots=True)
class ExportProfile:
    """Modelo imutável de perfil de exportação (OCP)."""
    name: ProfileName
    label: str
    ignore_dirs: FrozenSet[str]
    ignore_files: FrozenSet[str]
    exclude_tests: bool
    description: str

PROFILES: Dict[str, ExportProfile] = {
    ProfileName.AUDIT.value: ExportProfile(
        name=ProfileName.AUDIT,
        label="Auditoria de Código (Completo com Testes e Docs para IAs)",
        ignore_dirs=frozenset(COMMON_IGNORE_DIRS),
        ignore_files=frozenset(COMMON_IGNORE_FILES),
        exclude_tests=False,
        description="Preserva contratos, testes e documentação para contexto integral de IAs."
    ),
    ProfileName.DIST.value: ExportProfile(
        name=ProfileName.DIST,
        label="Distribuição Enxuta (Sem Testes e Docs)",
        ignore_dirs=frozenset(COMMON_IGNORE_DIRS + DIST_EXTRA_IGNORE_DIRS),
        ignore_files=frozenset(COMMON_IGNORE_FILES),
        exclude_tests=True,
        description="Remove artefatos de teste e documentação interna para entrega limpa."
    )
}

def get_profile(name_or_profile) -> ExportProfile:
    """Recupera um ExportProfile de forma flexível ou retorna o padrão AUDIT."""
    if isinstance(name_or_profile, ExportProfile):
        return name_or_profile
    key = str(name_or_profile).lower() if name_or_profile else "audit"
    return PROFILES.get(key, PROFILES[ProfileName.AUDIT.value])
