import json
import os
import shutil
import tempfile
import unittest

from core.context_builder import ContextBuilder
from core.filters import create_file_filter
from core.mcp_server import McpServer
from core.report import ReportGenerator
from core.security import SecretScrubber


class TestV140AuditIntegrity(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="test_v140_")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_text_detection_includes_dockerfile_go_toml_uppercase_md_and_excludes_binary(self):
        # Arquivos que antes sumiam por causa da lista fixa ALLOWED_EXTENSIONS
        files = {
            "Dockerfile": "FROM python:3.12-slim\nRUN pip install -r requirements.txt\n",
            "main.go": "package main\nfunc main() {}\n",
            "pyproject.toml": "[project]\nname = 'demo'\n",
            "README.MD": "# Uppercase Markdown\n",
            "style.scss": "$color: #333;\n",
            "app.min.js": "console.log(1);",
        }
        for name, content in files.items():
            with open(os.path.join(self.test_dir, name), "w", encoding="utf-8") as f:
                f.write(content)

        # Binário real com bytes nulos
        bin_path = os.path.join(self.test_dir, "logo.png")
        with open(bin_path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        builder = ContextBuilder()
        result = builder.build_context(self.test_dir, file_filter)

        ctx = result["context"]
        self.assertIn("Dockerfile", ctx)
        self.assertIn("package main", ctx)
        self.assertIn("pyproject.toml", ctx)
        self.assertIn("Uppercase Markdown", ctx)
        self.assertIn("$color: #333;", ctx)

        # Binário e minificado são exclusões de regra -> COMPLETO (com exclusões de regra), nunca silenciosos
        omitted_map = {item["path"]: item["reason"] for item in result["integrity"]["omitted_items"]}
        self.assertEqual(omitted_map.get("logo.png"), "binário")
        self.assertEqual(omitted_map.get("app.min.js"), "minificado")
        self.assertEqual(result["integrity"]["completeness"], "COMPLETO (com exclusões de regra)")
        self.assertIn("COMPLETUDE: COMPLETO (com exclusões de regra)", ctx)

    def test_secret_scrubber_covers_wordpress_json_unquoted_and_db_urls_with_line_numbers(self):
        sample = (
            "line 1 ok\n"
            "define('DB_PASSWORD', 'wp_super_secret');\n"
            "DB_PASSWORD=unquoted_pass_123\n"
            '{"password": "json_secret_value"}\n'
            "DATABASE_URL = 'postgres://admin:pg_pass_999@db.local:5432/app'\n"
        )
        sanitized, count, lines = SecretScrubber.scrub_with_details(sample)
        self.assertEqual(count, 4)
        self.assertEqual(lines, [2, 3, 4, 5])
        self.assertNotIn("wp_super_secret", sanitized)
        self.assertNotIn("unquoted_pass_123", sanitized)
        self.assertNotIn("json_secret_value", sanitized)
        self.assertNotIn("pg_pass_999", sanitized)

    def test_default_filter_blocks_env_production_pem_and_old_chunks(self):
        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        project_name = os.path.basename(os.path.normpath(self.test_dir))

        self.assertTrue(file_filter.should_ignore_file(".env.production"))
        self.assertTrue(file_filter.should_ignore_file("server.pem"))
        self.assertTrue(file_filter.should_ignore_file("private.key"))
        self.assertTrue(file_filter.should_ignore_file(f"{project_name}_part1.txt"))

    def test_gitignore_relative_path_rules_work_in_filter_and_mcp(self):
        os.makedirs(os.path.join(self.test_dir, "src"), exist_ok=True)
        with open(os.path.join(self.test_dir, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("src/secret.py\n")
        with open(os.path.join(self.test_dir, "src", "secret.py"), "w", encoding="utf-8") as f:
            f.write("SECRET = 123\n")
        with open(os.path.join(self.test_dir, "src", "public.py"), "w", encoding="utf-8") as f:
            f.write("PUBLIC = 456\n")

        server = McpServer()
        resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "get_module_context", "arguments": {"path": self.test_dir}},
            }
        )
        self.assertFalse(resp["result"]["isError"])
        text = resp["result"]["content"][0]["text"]
        self.assertIn("PUBLIC = 456", text)
        self.assertNotIn("SECRET = 123", text)

        # Segundo bloco de conteúdo traz o manifesto JSON estruturado para agentes MCP
        manifest_text = resp["result"]["content"][1]["text"]
        self.assertTrue(manifest_text.startswith("INTEGRITY_MANIFEST_JSON:"))
        manifest_json = json.loads(manifest_text.split("\n", 1)[1])
        # Exclusão apenas por regra .gitignore -> COMPLETO (com exclusões de regra) com o item listado
        self.assertEqual(manifest_json["completeness"], "COMPLETO (com exclusões de regra)")
        omitted_map = {item["path"]: item["reason"] for item in manifest_json["omitted_items"]}
        self.assertEqual(omitted_map.get("src/secret.py"), ".gitignore")

    def test_latin1_fallback_preserves_accents_and_reports_warning(self):
        latin_file = os.path.join(self.test_dir, "legado.php")
        with open(latin_file, "wb") as f:
            f.write("<?php // ação e coração\n".encode("cp1252"))

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        out_txt = os.path.join(self.test_dir, "out.txt")
        meta = ReportGenerator().generate(self.test_dir, {latin_file}, file_filter, out_txt)

        with open(out_txt, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("ação e coração", content)
        self.assertIn("Avisos de codificação: legado.php (fallback cp1252)", content)
        self.assertEqual(len(meta["encoding_warnings"]), 1)

    def test_oversized_single_file_is_split_respecting_max_kb_with_continuity(self):
        big_file = os.path.join(self.test_dir, "big.py")
        with open(big_file, "w", encoding="utf-8") as f:
            for i in range(400):
                f.write(f"print('linha de teste numero {i:04d} para chunking')\n")

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        out_txt = os.path.join(self.test_dir, "out.txt")
        meta = ReportGenerator().generate(self.test_dir, {big_file}, file_filter, out_txt, max_kb=4)

        self.assertGreaterEqual(len(meta["chunk_files"]), 3)
        for chunk_path in meta["chunk_files"]:
            self.assertLessEqual(os.path.getsize(chunk_path), 4 * 1024 + 256)

        with open(meta["chunk_files"][1], "r", encoding="utf-8") as f:
            part2 = f.read()
        self.assertIn("PARTE: 02/", part2)
        self.assertIn("ANTERIOR: 01", part2)
        self.assertIn("// Arquivo:", part2)
        self.assertIn("(continuação)", part2)

    def test_partial_selection_and_ignored_dirs_never_claim_completo(self):
        os.makedirs(os.path.join(self.test_dir, "vendor", "lib"), exist_ok=True)
        with open(os.path.join(self.test_dir, "vendor", "lib", "dep.php"), "w", encoding="utf-8") as f:
            f.write("<?php // dep\n")
        with open(os.path.join(self.test_dir, ".env"), "w", encoding="utf-8") as f:
            f.write("SECRET=123\n")
        main_py = os.path.join(self.test_dir, "main.py")
        other_py = os.path.join(self.test_dir, "outro.py")
        with open(main_py, "w", encoding="utf-8") as f:
            f.write("print('main')\n")
        with open(other_py, "w", encoding="utf-8") as f:
            f.write("print('outro')\n")

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        out_txt = os.path.join(self.test_dir, "out.txt")
        # Exporta APENAS main.py
        meta = ReportGenerator().generate(self.test_dir, {main_py}, file_filter, out_txt)

        self.assertEqual(meta["integrity"]["completeness"], "PARCIAL")
        omitted_map = {item["path"]: item["reason"] for item in meta["integrity"]["omitted_items"]}
        self.assertEqual(omitted_map.get("vendor/"), "regra padrão")
        self.assertEqual(omitted_map.get(".env"), "regra padrão")
        self.assertEqual(omitted_map.get("outro.py"), "não selecionado")

    def test_gitignore_negation_keeps_explicitly_included_file(self):
        with open(os.path.join(self.test_dir, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("*.log\n!keep.log\n")
        file_filter = create_file_filter(profile="audit", root_path=self.test_dir, respect_gitignore=True)
        self.assertTrue(file_filter.should_ignore_file("debug.log"))
        self.assertFalse(file_filter.should_ignore_file("keep.log"))

    def test_secret_scrubber_masks_unquoted_password_and_smtp_password(self):
        sample = "PASSWORD=minha_senha_123\nSMTP_PASSWORD=smtp_secret_456\n"
        sanitized, count, lines = SecretScrubber.scrub_with_details(sample)
        self.assertEqual(count, 2)
        self.assertEqual(lines, [1, 2])
        self.assertNotIn("minha_senha_123", sanitized)
        self.assertNotIn("smtp_secret_456", sanitized)

    def test_reexport_with_fewer_chunks_removes_stale_part_files(self):
        f1 = os.path.join(self.test_dir, "small.py")
        with open(f1, "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        out_txt = os.path.join(self.test_dir, "out.txt")
        stale_p2 = os.path.join(self.test_dir, "out_part2.txt")
        stale_p3 = os.path.join(self.test_dir, "out_part3.txt")
        with open(stale_p2, "w", encoding="utf-8") as f:
            f.write("stale 2")
        with open(stale_p3, "w", encoding="utf-8") as f:
            f.write("stale 3")

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        meta = ReportGenerator().generate(self.test_dir, {f1}, file_filter, out_txt, max_kb=10)
        self.assertEqual(len(meta["chunk_files"]), 1)
        self.assertFalse(os.path.exists(stale_p2))
        self.assertFalse(os.path.exists(stale_p3))

    def test_cli_does_not_leak_gitignore_relative_dir(self):
        from main import run_cli

        os.makedirs(os.path.join(self.test_dir, "src", "private"), exist_ok=True)
        with open(os.path.join(self.test_dir, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("src/private/\n")
        with open(os.path.join(self.test_dir, "src", "private", "secret.py"), "w", encoding="utf-8") as f:
            f.write("TOP_SECRET_LEAK = 'nao_pode_vazar'\n")
        with open(os.path.join(self.test_dir, "src", "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")

        run_cli(self.test_dir, profile="audit", respect_gitignore=True)
        project_name = os.path.basename(os.path.normpath(self.test_dir))
        txt_path = os.path.join(self.test_dir, f"{project_name}.txt")
        with open(txt_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("print('ok')", content)
        self.assertNotIn("TOP_SECRET_LEAK", content)

    def test_secret_scrubber_preserves_valid_code_and_masks_quoted_and_yaml_secrets(self):
        sample = (
            'password = os.environ.get("DB_PASS")\n'
            'password = "real_pass_123"\n'
            'PASSWORD="real_pass_456"\n'
            'SECRET_KEY: yaml_secret_789\n'
            '{"token": "json_tok_999"}\n'
        )
        sanitized, count, lines = SecretScrubber.scrub_with_details(sample)
        # Linha 1 (código legítimo) deve permanecer intacta!
        self.assertIn('password = os.environ.get("DB_PASS")', sanitized)
        self.assertNotIn("real_pass_123", sanitized)
        self.assertNotIn("real_pass_456", sanitized)
        self.assertNotIn("yaml_secret_789", sanitized)
        self.assertNotIn("json_tok_999", sanitized)
        self.assertEqual(lines, [2, 3, 4, 5])
        self.assertEqual(count, 4)

    def test_mcp_line_pagination_reads_large_file_slices(self):
        big_py = os.path.join(self.test_dir, "big.py")
        with open(big_py, "w", encoding="utf-8") as f:
            for i in range(1, 51):
                f.write(f"line_{i} = {i}\n")

        server = McpServer()
        resp = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "get_module_context",
                    "arguments": {
                        "path": self.test_dir,
                        "subpaths": ["big.py"],
                        "start_line": 10,
                        "end_line": 15,
                        "include_tree": False,
                    },
                },
            }
        )
        self.assertFalse(resp["result"]["isError"])
        text = resp["result"]["content"][0]["text"]
        self.assertIn("line_10 = 10", text)
        self.assertIn("line_15 = 15", text)
        self.assertNotIn("line_9 = 9", text)
        self.assertNotIn("line_16 = 16", text)


if __name__ == "__main__":
    unittest.main()
