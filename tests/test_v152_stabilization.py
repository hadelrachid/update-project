import os
import tempfile
import unittest
from unittest.mock import patch

from core.context_builder import ContextBuilder
from core.filters import create_file_filter
from core.report import ReportGenerator
from core.scanner import Scanner
from core.security import SecretScrubber


class TestV152Stabilization(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.temp_dir.name, "project")
        os.makedirs(self.root, exist_ok=True)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_pem_redaction_preserves_python_syntax_and_line_count(self):
        code = (
            "header = 'ok'\n"
            "pem = (\n"
            '    "-----BEGIN RSA PRIVATE KEY-----\\n"\n'
            '    "MIIEowIBAAKCAQEA1234567890abcdef\\n"\n'
            '    "-----END RSA PRIVATE KEY-----\\n"\n'
            ")\n"
            "footer = 42\n"
        )
        sanitized, count, lines = SecretScrubber.scrub_with_details(code)
        self.assertEqual(count, 1)
        self.assertEqual(lines, [3])
        self.assertEqual(len(sanitized.splitlines()), len(code.splitlines()))
        self.assertNotIn("MIIEowIBAAKCAQEA", sanitized)
        self.assertIn("[REDACTED_PRIVATE_KEY]", sanitized)
        # Deve continuar sendo código Python sintaticamente válido
        compile(sanitized, "<test_pem>", "exec")

    def test_context_builder_skips_oversized_first_file_and_keeps_smaller_ones(self):
        with open(os.path.join(self.root, "a_big.py"), "w", encoding="utf-8") as f:
            f.write("X = '" + ("A" * 15000) + "'\n")
        for i in range(5):
            with open(os.path.join(self.root, f"b_small_{i}.py"), "w", encoding="utf-8") as f:
                f.write(f"def fn_{i}():\n    return {i}\n")

        builder = ContextBuilder()
        ff = create_file_filter(profile="audit", root_path=self.root)
        result = builder.build_context(self.root, ff, max_chars=5000)

        self.assertGreater(result["included_count"], 0)
        self.assertIn("a_big.py", result["omitted_by_limit"])
        self.assertIn("b_small_0.py", result["context"])
        self.assertLessEqual(len(result["context"]), 5000)

    def test_context_builder_strictly_guarantees_max_chars_even_on_huge_tree(self):
        # Cria muitos arquivos para fazer árvore + manifesto excederem um limite pequeno
        for i in range(120):
            with open(os.path.join(self.root, f"mod_{i:03d}_extra_long_filename.py"), "w", encoding="utf-8") as f:
                f.write(f"VAL = {i}\n")

        builder = ContextBuilder()
        ff = create_file_filter(profile="audit", root_path=self.root)
        limit = 1800
        result = builder.build_context(self.root, ff, max_chars=limit)

        self.assertLessEqual(len(result["context"]), limit)
        self.assertTrue(result["truncated"])

    def test_pagination_validation_rejects_zero_files_and_invalid_ranges(self):
        with open(os.path.join(self.root, "only.py"), "w", encoding="utf-8") as f:
            f.write("line1\nline2\nline3\n")

        builder = ContextBuilder()
        ff = create_file_filter(profile="audit", root_path=self.root)

        # 0 arquivos elegíveis (pasta vazia)
        empty_dir = os.path.join(self.root, "empty")
        os.makedirs(empty_dir, exist_ok=True)
        with self.assertRaises(ValueError):
            builder.build_context(self.root, ff, subpaths=["empty"], start_line=1, end_line=2)

        # start_line < 1
        with self.assertRaises(ValueError):
            builder.build_context(self.root, ff, subpaths=["only.py"], start_line=0, end_line=2)

        # end_line < start_line
        with self.assertRaises(ValueError):
            builder.build_context(self.root, ff, subpaths=["only.py"], start_line=3, end_line=1)

        # Intervalo além do fim do arquivo é tratado sem erro e marca PARCIAL
        res = builder.build_context(self.root, ff, subpaths=["only.py"], start_line=10, end_line=20)
        self.assertEqual(res["integrity"]["completeness"], "PARCIAL")
        self.assertIn("fora do intervalo", res["context"])

    def test_scanner_blocks_symlinks_pointing_outside_project_root(self):
        outside_file = os.path.join(self.temp_dir.name, "secret_outside.txt")
        with open(outside_file, "w", encoding="utf-8") as f:
            f.write("TOP_SECRET_OUTSIDE_CONTENT\n")

        inside_ok = os.path.join(self.root, "safe.py")
        with open(inside_ok, "w", encoding="utf-8") as f:
            f.write("OK = True\n")

        fake_link = os.path.join(self.root, "escape.txt")
        with open(fake_link, "w", encoding="utf-8") as f:
            f.write("placeholder\n")

        real_islink = os.path.islink
        real_realpath = os.path.realpath

        def mock_islink(p):
            if os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(fake_link)):
                return True
            return real_islink(p)

        def mock_realpath(p):
            if os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(fake_link)):
                return real_realpath(outside_file)
            return real_realpath(p)

        ff = create_file_filter(profile="audit", root_path=self.root)
        with patch("core.scanner.os.path.islink", side_effect=mock_islink), patch(
            "core.scanner.os.path.realpath", side_effect=mock_realpath
        ):
            scanner = Scanner(self.root, ff)
            tree = scanner.scan()

        child_names = [c.name for c in tree.children]
        self.assertIn("safe.py", child_names)
        self.assertNotIn("escape.txt", child_names)
        self.assertIn(("escape.txt", "symlink fora do projeto"), scanner.ignored_items)

    def test_report_chunking_enforces_strict_max_kb_even_for_giant_single_line(self):
        giant_path = os.path.join(self.root, "minified.js")
        with open(giant_path, "w", encoding="utf-8") as f:
            # Uma única linha gigante de 10 KB sem quebras de linha
            f.write("const DATA = '" + ("a" * 10000) + "';")

        out_txt = os.path.join(self.root, "out.txt")
        ff = create_file_filter(profile="audit", root_path=self.root)
        gen = ReportGenerator()
        res = gen.generate(
            self.root,
            {giant_path},
            ff,
            out_txt,
            max_kb=2,
        )

        self.assertGreaterEqual(len(res["chunk_files"]), 5)
        for chunk_file in res["chunk_files"]:
            size_bytes = os.path.getsize(chunk_file)
            self.assertLessEqual(
                size_bytes,
                2 * 1024,
                f"Parte {chunk_file} excedeu 2 KB exatos: {size_bytes} bytes",
            )


if __name__ == "__main__":
    unittest.main()
