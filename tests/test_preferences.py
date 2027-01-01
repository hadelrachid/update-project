import json
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from config.preferences import (
    get_disabled_default_patterns,
    get_last_project_dir,
    load_global_rules,
    load_project_prefs,
    save_global_rules,
    save_project_prefs,
)
from config.settings import COMMON_IGNORE_DIRS, COMMON_IGNORE_FILES
from core.filters import create_file_filter
from core.models import FileNode

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from gui.ignore_rules_widget import IgnoreRulesWidget
    from gui.main_window import MainWindow

    _HAS_QT = True
except ImportError:
    _HAS_QT = False


class TestPreferencesStorage(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.prefs_path = os.path.join(self.temp_dir.name, "appdata", "preferences.json")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_initial_load_returns_default_seed_without_writing(self):
        rules = load_global_rules(preferences_path=self.prefs_path, legacy_paths=[])
        patterns = [r["pattern"] for r in rules]
        self.assertEqual(patterns, COMMON_IGNORE_DIRS + COMMON_IGNORE_FILES)
        self.assertTrue(all(r["active"] for r in rules))
        self.assertFalse(os.path.exists(self.prefs_path))

    def test_save_and_load_global_rules_preserves_dist_extra_and_removals(self):
        custom_rules = [
            {"pattern": "node_modules", "active": True},
            {"pattern": "vendor", "active": False},
            {"pattern": "auditoria", "active": True},
            {"pattern": "docs", "active": True},
            {"pattern": "wiki", "active": True},
            {"pattern": "*.custom.log", "active": True},
            {"pattern": "auditoria", "active": False},  # duplicata deve ser ignorada
        ]
        saved = save_global_rules(custom_rules, preferences_path=self.prefs_path)
        reloaded = load_global_rules(preferences_path=self.prefs_path, legacy_paths=[])

        self.assertEqual(saved, reloaded)
        by_pattern = {r["pattern"]: r["active"] for r in reloaded}
        self.assertTrue(by_pattern["auditoria"])
        self.assertTrue(by_pattern["docs"])
        self.assertTrue(by_pattern["wiki"])
        self.assertTrue(by_pattern["*.custom.log"])
        self.assertFalse(by_pattern["vendor"])
        # Regras padrão removidas pelo usuário (ex: .git) não devem ser reinjetadas
        self.assertNotIn(".git", by_pattern)

    def test_empty_saved_rules_remains_empty_on_reload(self):
        save_global_rules([], preferences_path=self.prefs_path)
        reloaded = load_global_rules(preferences_path=self.prefs_path, legacy_paths=[])
        self.assertEqual(reloaded, [])

    def test_disabled_defaults_can_unignore_default_dirs_and_files(self):
        rules = [
            {"pattern": "node_modules", "active": True},
            {"pattern": ".git", "active": False},
            # installed.lock omitido intencionalmente (removido pelo usuário)
        ]
        disabled = get_disabled_default_patterns(rules)
        self.assertIn(".git", disabled)
        self.assertIn("installed.lock", disabled)
        self.assertNotIn("node_modules", disabled)

        file_filter = create_file_filter(
            profile="audit",
            custom_ignore_patterns=[r["pattern"] for r in rules if r["active"]],
            disabled_default_patterns=disabled,
        )
        self.assertFalse(file_filter.should_ignore_dir(".git"))
        self.assertFalse(file_filter.should_ignore_file("installed.lock", is_test=False))
        self.assertTrue(file_filter.should_ignore_dir("node_modules"))

        # Sem disabled_default_patterns, comportamento padrão/CLI permanece intacto
        default_filter = create_file_filter(profile="audit")
        self.assertTrue(default_filter.should_ignore_dir(".git"))
        self.assertTrue(default_filter.should_ignore_file("installed.lock", is_test=False))

    def test_project_prefs_saved_and_isolated_per_folder(self):
        proj_a = os.path.join(self.temp_dir.name, "proj_a")
        proj_b = os.path.join(self.temp_dir.name, "proj_b")
        os.makedirs(proj_a, exist_ok=True)
        os.makedirs(proj_b, exist_ok=True)

        save_project_prefs(
            proj_a,
            profile="dist",
            excluded_paths=[r"docs\notes.md", "./vendor_custom/", "tmp"],
            preferences_path=self.prefs_path,
        )
        save_project_prefs(
            proj_b,
            profile="audit",
            excluded_paths=["assets/raw"],
            preferences_path=self.prefs_path,
        )

        loaded_a = load_project_prefs(os.path.join(proj_a, "."), preferences_path=self.prefs_path)
        loaded_b = load_project_prefs(proj_b, preferences_path=self.prefs_path)

        self.assertEqual(loaded_a["profile"], "dist")
        self.assertEqual(loaded_a["excluded_paths"], ["docs/notes.md", "tmp", "vendor_custom"])
        self.assertEqual(loaded_b["profile"], "audit")
        self.assertEqual(loaded_b["excluded_paths"], ["assets/raw"])
        self.assertEqual(
            os.path.normpath(get_last_project_dir(preferences_path=self.prefs_path)),
            os.path.normpath(proj_b),
        )

    def test_migrates_legacy_ignore_rules_json_without_stripping_rules(self):
        legacy_path = os.path.join(self.temp_dir.name, "legacy_ignore_rules.json")
        with open(legacy_path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "rules": [
                        {"pattern": "wiki", "active": True},
                        {"pattern": "auditoria", "active": True},
                        {"pattern": "docs", "active": False},
                    ]
                },
                handle,
            )

        migrated = load_global_rules(
            preferences_path=self.prefs_path,
            legacy_paths=[legacy_path],
        )
        self.assertEqual(
            migrated,
            [
                {"pattern": "wiki", "active": True},
                {"pattern": "auditoria", "active": True},
                {"pattern": "docs", "active": False},
            ],
        )
        self.assertTrue(os.path.isfile(self.prefs_path))


@unittest.skipUnless(_HAS_QT, "Qt GUI indisponível no ambiente atual")
class TestGuiPreferencesIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.prefs_path = os.path.join(self.temp_dir.name, "prefs", "preferences.json")
        self.proj_dir = os.path.join(self.temp_dir.name, "sample_project")
        os.makedirs(os.path.join(self.proj_dir, "src"), exist_ok=True)
        os.makedirs(os.path.join(self.proj_dir, "docs"), exist_ok=True)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _build_sample_tree(self) -> FileNode:
        root = FileNode(name="sample_project", path=self.proj_dir, is_dir=True)
        src_dir = FileNode(name="src", path=os.path.join(self.proj_dir, "src"), is_dir=True)
        src_dir.children.append(
            FileNode(name="app.py", path=os.path.join(self.proj_dir, "src", "app.py"), is_dir=False)
        )
        docs_dir = FileNode(name="docs", path=os.path.join(self.proj_dir, "docs"), is_dir=True)
        docs_dir.children.append(
            FileNode(name="guide.md", path=os.path.join(self.proj_dir, "docs", "guide.md"), is_dir=False)
        )
        readme = FileNode(name="README.md", path=os.path.join(self.proj_dir, "README.md"), is_dir=False)
        root.children = [src_dir, docs_dir, readme]
        return root

    def test_widget_persists_added_rules_and_window_restores_excluded_folders(self):
        widget = IgnoreRulesWidget(preferences_path=self.prefs_path)
        widget.add_exception_row("auditoria", True)
        widget._persist_rules(emit_signal=False)

        widget_reloaded = IgnoreRulesWidget(preferences_path=self.prefs_path)
        self.assertIn("auditoria", widget_reloaded.get_ignore_patterns())

        win1 = MainWindow(preferences_path=self.prefs_path, auto_restore_last=False)
        win1.root_path = self.proj_dir
        win1._last_total_dirs = 2
        win1._last_total_files = 3
        win1._on_scan_finished(self._build_sample_tree())

        docs_item = win1.path_to_item[os.path.join(self.proj_dir, "docs")]
        docs_item.setCheckState(Qt.Unchecked)

        saved_prefs = load_project_prefs(self.proj_dir, preferences_path=self.prefs_path)
        self.assertEqual(saved_prefs["excluded_paths"], ["docs"])

        win2 = MainWindow(preferences_path=self.prefs_path, auto_restore_last=False)
        win2.root_path = self.proj_dir
        win2._last_total_dirs = 2
        win2._last_total_files = 3
        win2._on_scan_finished(self._build_sample_tree())

        restored_docs = win2.path_to_item[os.path.join(self.proj_dir, "docs")]
        restored_guide = win2.path_to_item[os.path.join(self.proj_dir, "docs", "guide.md")]
        restored_src = win2.path_to_item[os.path.join(self.proj_dir, "src")]

        self.assertEqual(restored_docs.checkState(), Qt.Unchecked)
        self.assertEqual(restored_guide.checkState(), Qt.Unchecked)
        self.assertEqual(restored_src.checkState(), Qt.Checked)
        self.assertIn("Pastas: 1/2 | Arquivos: 2/3", win2.lbl_counts.text())

        win1.close()
        win2.close()
        widget.close()
        widget_reloaded.close()

    def test_main_window_lazy_loads_secondary_tabs_without_losing_rules(self):
        save_global_rules(
            [
                {"pattern": "node_modules", "active": True},
                {"pattern": ".git", "active": False},
                {"pattern": "auditoria", "active": True},
            ],
            preferences_path=self.prefs_path,
        )
        win = MainWindow(preferences_path=self.prefs_path, auto_restore_last=False)
        # Abas secundárias não devem ser instanciadas durante o boot inicial
        self.assertIsNone(win._ignore_rules_widget)
        self.assertIsNone(win._mcp_config_widget)

        # Mesmo antes de abrir a aba 2, regras e padrões desativados devem funcionar
        self.assertIn("auditoria", win.get_ignore_patterns())
        self.assertIn(".git", win.get_disabled_default_patterns())
        self.assertIsNone(win._ignore_rules_widget)

        # Ao trocar para a aba 2 e aba 3, os widgets são criados sob demanda
        win.tabs.setCurrentIndex(1)
        self.assertIsNotNone(win._ignore_rules_widget)
        win.tabs.setCurrentIndex(2)
        self.assertIsNotNone(win._mcp_config_widget)
        win.close()


if __name__ == "__main__":
    unittest.main()
