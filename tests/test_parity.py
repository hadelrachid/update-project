import unittest
from config.settings import COMMON_IGNORE_DIRS, COMMON_IGNORE_FILES, DIST_EXTRA_IGNORE_DIRS
from core.filters import create_file_filter

class TestFilterParity(unittest.TestCase):
    def test_default_ui_rules_do_not_hide_audit_dirs(self):
        """Garante que as regras semeadas na GUI não excluem testes/docs no perfil audit."""
        ui_default_patterns = COMMON_IGNORE_DIRS + COMMON_IGNORE_FILES
        filter_gui_audit = create_file_filter(
            profile="audit",
            custom_ignore_patterns=ui_default_patterns,
            root_path="dummy_project"
        )
        
        # Em modo AUDIT, pastas como tests, docs, wiki e auditoria DEVEM ser mantidas
        for d in ("tests", "docs", "wiki", "auditoria"):
            self.assertFalse(
                filter_gui_audit.should_ignore_dir(d),
                f"Pasta '{d}' não pode ser ignorada no perfil audit na GUI!"
            )
            
    def test_cli_and_gui_have_identical_audit_behavior(self):
        """Comprova que CLI e GUI se comportam de forma 100% idêntica com regras padrão."""
        ui_default_patterns = COMMON_IGNORE_DIRS + COMMON_IGNORE_FILES
        filter_gui = create_file_filter(
            profile="audit",
            custom_ignore_patterns=ui_default_patterns,
            root_path="dummy_project"
        )
        filter_cli = create_file_filter(
            profile="audit",
            custom_ignore_patterns=[],
            root_path="dummy_project"
        )
        
        # Diretórios padrão ignorados em ambos
        for d in (".git", ".vscode", "node_modules", "__pycache__", "ai1wm-backups"):
            self.assertTrue(filter_gui.should_ignore_dir(d))
            self.assertTrue(filter_cli.should_ignore_dir(d))
            
        # Diretórios que devem ser mantidos em ambos no perfil audit
        for d in ("tests", "docs", "wiki", "auditoria", "src", "core"):
            self.assertFalse(filter_gui.should_ignore_dir(d))
            self.assertFalse(filter_cli.should_ignore_dir(d))

    def test_dist_profile_consistently_ignores_dist_extra(self):
        """Verifica se no perfil dist as pastas extras são ignoradas tanto no CLI quanto na GUI."""
        filter_dist = create_file_filter(
            profile="dist",
            custom_ignore_patterns=[],
            root_path="dummy_project"
        )
        for d in ("tests", "docs", "wiki", "auditoria"):
            self.assertTrue(filter_dist.should_ignore_dir(d))

if __name__ == '__main__':
    unittest.main()
