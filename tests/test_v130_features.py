import os
import shutil
import tempfile
import unittest

from core.filters import create_file_filter
from core.gitignore import load_gitignore_patterns
from core.report import ReportGenerator
from core.security import SecretScrubber
from core.tokens import estimate_tokens_from_bytes, format_size_and_tokens


class TestV130Features(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="test_v130_")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_secret_scrubber_redacts_common_credentials(self):
        sample = (
            "OPENAI_KEY = 'sk-proj-1234567890abcdefghijklmnop'\n"
            "NVIDIA = 'nvapi-abcdefghijklmnopqrstuvwxyz12345'\n"
            "GH = 'ghp_1234567890abcdefghijklmnopqrstuvwxyz'\n"
            "AWS = 'AKIAIOSFODNN7EXAMPLE'\n"
            "DB_PASSWORD = 'super_secret_password_999'\n"
            "NORMAL_VAR = 'hello_world'\n"
        )
        sanitized, count = SecretScrubber.scrub(sample)
        self.assertGreaterEqual(count, 5)
        self.assertNotIn("sk-proj-1234567890", sanitized)
        self.assertNotIn("nvapi-abcdef", sanitized)
        self.assertNotIn("ghp_1234567890", sanitized)
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", sanitized)
        self.assertNotIn("super_secret_password_999", sanitized)
        self.assertIn("NORMAL_VAR = 'hello_world'", sanitized)

    def test_gitignore_parser_and_filter_integration(self):
        with open(os.path.join(self.test_dir, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("# Comentario\n\n*.secret\n/custom_cache/\n!keep.secret\n")

        patterns = load_gitignore_patterns(self.test_dir)
        self.assertIn("*.secret", patterns)
        self.assertIn("custom_cache", patterns)
        self.assertNotIn("!keep.secret", patterns)

        f_with = create_file_filter(profile="audit", root_path=self.test_dir, respect_gitignore=True)
        f_without = create_file_filter(profile="audit", root_path=self.test_dir, respect_gitignore=False)

        self.assertTrue(f_with.should_ignore_file("keys.secret"))
        self.assertTrue(f_with.should_ignore_dir("custom_cache"))
        self.assertFalse(f_without.should_ignore_file("keys.secret"))

    def test_token_estimation_and_labels(self):
        self.assertEqual(estimate_tokens_from_bytes(0), 0)
        self.assertEqual(estimate_tokens_from_bytes(4000), 1000)

        tok_small, lbl_small = format_size_and_tokens(10_000)
        self.assertEqual(tok_small, 2500)
        self.assertIn("2.5k tokens", lbl_small)
        self.assertIn("todas as IAs", lbl_small)

        _, lbl_mid = format_size_and_tokens(200_000)
        self.assertIn("ChatGPT / Claude / Gemini", lbl_mid)

    def test_report_generator_scrubs_secrets_and_splits_chunks(self):
        f1 = os.path.join(self.test_dir, "a.py")
        f2 = os.path.join(self.test_dir, "b.py")
        with open(f1, "w", encoding="utf-8") as f:
            f.write("KEY = 'sk-proj-1234567890abcdefghijklmnop'\n" + ("# pad\n" * 300))
        with open(f2, "w", encoding="utf-8") as f:
            f.write("print('file b')\n" + ("# more\n" * 300))

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        out_txt = os.path.join(self.test_dir, "out.txt")
        meta = ReportGenerator().generate(
            self.test_dir, {f1, f2}, file_filter, out_txt, scrub_secrets=True, max_kb=2
        )

        self.assertGreaterEqual(meta["redacted_secrets"], 1)
        self.assertGreaterEqual(len(meta["chunk_files"]), 2)
        for chunk in meta["chunk_files"]:
            self.assertTrue(os.path.exists(chunk))

        with open(out_txt, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("[REDACTED_API_KEY]", content)
        self.assertNotIn("sk-proj-1234567890", content)


if __name__ == "__main__":
    unittest.main()
