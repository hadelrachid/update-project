import json
import os
import sys
from typing import Any, Dict, IO, List, Optional

from core.context_builder import ContextBuilder
from core.filters import create_file_filter
from version import __app_name__, __version__

SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26")
DEFAULT_PROTOCOL_VERSION = "2024-11-05"


class McpServer:
    """
    Servidor MCP (Model Context Protocol) sobre stdio (JSON-RPC 2.0) sem dependências externas.
    Permite que qualquer cliente MCP (Antigravity, Claude Desktop, Cursor, VS Code / Kilo Code)
    inspecione a árvore, estatísticas e contexto consolidado em memória sem gerar arquivos .txt.
    """

    def __init__(
        self,
        context_builder: Optional[ContextBuilder] = None,
        allowed_roots: Optional[List[str]] = None,
    ):
        self.context_builder = context_builder or ContextBuilder()
        if allowed_roots is not None:
            self.allowed_roots = [os.path.realpath(os.path.abspath(r)) for r in allowed_roots if r]
        else:
            env_roots = os.environ.get("UPDATE_PROJECT_ALLOWED_ROOTS", "").strip()
            self.allowed_roots = (
                [os.path.realpath(os.path.abspath(r.strip())) for r in env_roots.split(os.pathsep) if r.strip()]
                if env_roots
                else []
            )

    def _enforce_allowed_root(self, path: str) -> None:
        if not self.allowed_roots:
            return
        real_target = os.path.realpath(os.path.abspath(path))
        for root in self.allowed_roots:
            prefix = root if root.endswith(os.sep) else root + os.sep
            if real_target == root or real_target.startswith(prefix):
                return
        raise PermissionError(
            f"Acesso negado: '{path}' está fora dos diretórios autorizados em UPDATE_PROJECT_ALLOWED_ROOTS."
        )

    def get_tool_definitions(self) -> List[Dict[str, Any]]:
        common_props = {
            "path": {
                "type": "string",
                "description": "Caminho absoluto da pasta raiz do projeto a ser analisado.",
            },
            "profile": {
                "type": "string",
                "enum": ["audit", "dist"],
                "default": "audit",
                "description": "Perfil de filtragem: 'audit' (mantém testes e docs) ou 'dist' (enxuto).",
            },
            "custom_ignore_patterns": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Padrões adicionais de arquivos ou pastas a ignorar (ex: ['*.log', 'legacy']).",
            },
            "subpaths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Subpastas ou arquivos relativos à raiz para restringir o escopo (ex: ['src/Plugins/commerce']).",
            },
            "respect_gitignore": {
                "type": "boolean",
                "default": True,
                "description": "Respeita automaticamente o arquivo .gitignore da raiz do projeto.",
            },
        }

        return [
            {
                "name": "get_project_tree",
                "description": (
                    "Retorna a árvore hierárquica filtrada de pastas e arquivos de um projeto "
                    "(em formato visual ASCII com ícones), respeitando o perfil audit/dist e regras de exceção."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": common_props,
                    "required": ["path"],
                },
            },
            {
                "name": "get_project_stats",
                "description": (
                    "Retorna métricas do projeto (total de pastas/arquivos, tamanho total, "
                    "contagem por extensão e os maiores arquivos) para diagnóstico rápido de arquitetura."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        **common_props,
                        "top_n": {
                            "type": "integer",
                            "default": 10,
                            "description": "Quantidade de maiores arquivos a listar.",
                        },
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "list_project_files",
                "description": (
                    "Lista os caminhos relativos de todos os arquivos válidos do projeto "
                    "(opcionalmente filtrados por subpastas ou extensões)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        **common_props,
                        "extensions": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Filtrar por extensões específicas (ex: ['.php', '.py']).",
                        },
                        "only_reportable": {
                            "type": "boolean",
                            "default": False,
                            "description": "Se true, lista apenas arquivos de código elegíveis para relatório.",
                        },
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "get_module_context",
                "description": (
                    "Gera e retorna em memória (sem gravar .txt no disco) o contexto consolidado "
                    "com código-fonte de um módulo ou projeto inteiro para auditoria de código."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        **common_props,
                        "max_chars": {
                            "type": "integer",
                            "default": 200000,
                            "description": (
                                "Limite máximo de caracteres retornados (padrão 200000). "
                                "Se atingido, lista explicitamente os arquivos omitidos para leitura em lotes."
                            ),
                        },
                        "include_tree": {
                            "type": "boolean",
                            "default": True,
                            "description": "Inclui a árvore de diretórios do escopo no topo do contexto.",
                        },
                        "start_line": {
                            "type": "integer",
                            "description": "Linha inicial (1-indexed) para paginação de arquivos grandes via subpaths.",
                        },
                        "end_line": {
                            "type": "integer",
                            "description": "Linha final (inclusive, 1-indexed) para paginação de arquivos grandes.",
                        },
                    },
                    "required": ["path"],
                },
            },
        ]

    def _call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        args = arguments or {}
        path = args.get("path", "")
        self._enforce_allowed_root(path)
        profile = args.get("profile", "audit")
        custom_ignore = args.get("custom_ignore_patterns") or []
        subpaths = args.get("subpaths")
        respect_gitignore = bool(args.get("respect_gitignore", True))

        file_filter = create_file_filter(
            profile=profile,
            custom_ignore_patterns=custom_ignore,
            root_path=path,
            respect_gitignore=respect_gitignore,
        )

        if name == "get_project_tree":
            data = self.context_builder.build_tree(path, file_filter, subpaths=subpaths)
            text = (
                f"Projeto: {data['project']} | Perfil: {data['profile']} | "
                f"Pastas: {data['total_dirs']} | Arquivos: {data['total_files']}\n\n"
                f"{data['tree']}"
            )
            return {"content": [{"type": "text", "text": text}], "isError": False}

        if name == "get_project_stats":
            top_n = int(args.get("top_n", 10))
            data = self.context_builder.build_stats(path, file_filter, subpaths=subpaths, top_n=top_n)
            return {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                "isError": False,
            }

        if name == "list_project_files":
            extensions = args.get("extensions")
            only_reportable = bool(args.get("only_reportable", False))
            data = self.context_builder.list_files(
                path,
                file_filter,
                subpaths=subpaths,
                extensions=extensions,
                only_reportable=only_reportable,
            )
            return {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                "isError": False,
            }

        if name == "get_module_context":
            max_chars = int(args.get("max_chars", 200_000))
            include_tree = bool(args.get("include_tree", True))
            start_line = args.get("start_line")
            end_line = args.get("end_line")
            data = self.context_builder.build_context(
                path,
                file_filter,
                subpaths=subpaths,
                max_chars=max_chars,
                include_tree=include_tree,
                start_line=int(start_line) if start_line is not None else None,
                end_line=int(end_line) if end_line is not None else None,
            )
            return {
                "content": [
                    {"type": "text", "text": data["context"]},
                    {
                        "type": "text",
                        "text": "INTEGRITY_MANIFEST_JSON:\n"
                        + json.dumps(data["integrity"], ensure_ascii=False, indent=2),
                    },
                ],
                "isError": False,
            }

        raise KeyError(f"Ferramenta desconhecida: {name}")

    def handle_request(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Processa uma mensagem JSON-RPC 2.0 e retorna a resposta (ou None para notificações)."""
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}

        # Notificações JSON-RPC não possuem 'id' e não devem gerar resposta
        if msg_id is None:
            return None

        try:
            if method == "initialize":
                requested_version = params.get("protocolVersion")
                negotiated_version = (
                    requested_version
                    if requested_version in SUPPORTED_PROTOCOL_VERSIONS
                    else DEFAULT_PROTOCOL_VERSION
                )
                result = {
                    "protocolVersion": negotiated_version,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": __app_name__.lower(),
                        "version": __version__,
                    },
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.get_tool_definitions()}
            elif method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments") or {}
                try:
                    result = self._call_tool(tool_name, tool_args)
                except Exception as exc:
                    result = {
                        "content": [{"type": "text", "text": f"Erro ao executar '{tool_name}': {exc}"}],
                        "isError": True,
                    }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }

            return {"jsonrpc": "2.0", "id": msg_id, "result": result}

        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32603, "message": str(exc)},
            }

    def serve_stdio(
        self,
        input_stream: Optional[IO[str]] = None,
        output_stream: Optional[IO[str]] = None,
    ) -> None:
        """Loop principal stdio (newline-delimited JSON-RPC 2.0)."""
        if input_stream is None:
            if hasattr(sys.stdin, "reconfigure"):
                sys.stdin.reconfigure(encoding="utf-8")
            input_stream = sys.stdin
        if output_stream is None:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8")
            output_stream = sys.stdout

        for raw_line in input_stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                output_stream.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
                output_stream.flush()
                continue

            if not isinstance(msg, dict):
                continue

            response = self.handle_request(msg)
            if response is not None:
                output_stream.write(json.dumps(response, ensure_ascii=False) + "\n")
                output_stream.flush()
