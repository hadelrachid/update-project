<p align="center">
  <img src="assets/banner.png" alt="Update-Project Banner" width="100%" />
</p>

<p align="center">
  <strong>🇧🇷 Português</strong> | <a href="README-en.md">🇺🇸 English</a>
</p>

[![Tests](https://github.com/hadelrachid/update-project/actions/workflows/tests.yml/badge.svg)](https://github.com/hadelrachid/update-project/actions/workflows/tests.yml)
[![Release](https://github.com/hadelrachid/update-project/actions/workflows/release.yml/badge.svg)](https://github.com/hadelrachid/update-project/releases)
[![Version](https://img.shields.io/badge/version-1.5.2-blue.svg)](https://github.com/hadelrachid/update-project/releases/tag/v1.5.2)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python: 3.10+](https://img.shields.io/badge/python-3.10+-green.svg)](https://www.python.org/)

Uma ferramenta leve e direta ao ponto feita para resolver um problema real do dia a dia de quem desenvolve: **empacotar, mapear e documentar bases de código inteiras de forma rápida e limpa** — seja para revisões de código, auditorias com IAs ou geração de pacotes prontos para entrega.

Roda em **3 modos** usando o mesmo núcleo:
- **Aplicativo Desktop (GUI)** em modo escuro (PySide6) com árvore interativa e seleção por caixas.
- **Linha de Comando (CLI)** para terminal e automações.
- **Servidor MCP (`--mcp`)** para conectar direto em agentes de IA (Antigravity, Claude Desktop, Cursor, VS Code / Kilo Code) **sem precisar de API Key** e **sem gerar arquivos `.txt` no disco**.

---

## 🎯 Por que criei o Update-Project?

Quando você precisa auditar um projeto maior com várias IAs (ChatGPT, Claude, Gemini, NVIDIA Nemotron) para pegar uma segunda opinião de arquitetura, copiar arquivos soltos gera perda de contexto e análises rasas.

O **Update-Project** resolve isso de forma simples:
1. **Contexto único e legível (`{projeto}.txt` e `project.txt`)**: gera um cabeçalho com metadados, a árvore hierárquica completa e o código-fonte de cada arquivo claramente separado.
2. **Pacote `.zip` limpo e rápido (`{projeto}.zip`)**: compacta apenas o que interessa, filtrando caches, dependências pesadas (`node_modules`, `vendor`, `.git`) e backups aninhados.
3. **Leitura direta em memória via MCP (`--mcp`)**: permite que agentes locais inspecionem árvore, estatísticas e módulos sob demanda, sem poluir a pasta do projeto.

---

## 🧠 Por que isso reduz alucinações em IAs? (*Context Engineering*)

Em revisões de código assistidas por IA, a maioria das alucinações não vem de "falta de inteligência" do modelo — vem de **contexto ruidoso ou incompleto**. O **Update-Project** ataca diretamente as 3 principais causas de erro em auditorias de código:

1. **Maior relação sinal/ruído (menos *lost in the middle*)**: quando um agente explora um repositório grande rodando comandos soltos, a janela de contexto se enche de listagens longas, caches e arquivos irrelevantes — degradando a atenção do modelo. Entregar a árvore limpa e o módulo filtrado em 1–2 chamadas mantém quase 100% de sinal útil.
2. **Fim da "ilusão de completude"**: modelos inventam ou fazem suposições erradas quando acreditam ter lido tudo, mas faltou uma interface ou migration. O **Manifesto de Integridade** declara explicitamente `COMPLETO`, `COMPLETO (com exclusões de regra)` ou `PARCIAL`, listando exatamente o que ficou de fora, o motivo e quais linhas foram mascaradas.
3. **Descoberta rápida de gargalos arquiteturais**: com `get_project_stats` e `get_module_context` via MCP (com paginação por linhas), a IA identifica *God Classes* e audita módulos críticos sob demanda sem estourar o limite de contexto.

---

## ✨ Principais Recursos (v1.5.2)

- **Esteira de Verificação (*FilterPipeline*)**: filtragem organizada em estações ordenadas e independentes (`ToolOutput` → `DefaultRules` → `ProfilePolicy` → `Gitignore` com `/raiz` e `!negação` → `CustomRules` → `ReportContent`), onde cada rejeição carrega o motivo exato para o manifesto.

- **Manifesto de Integridade e Completude (GUI, CLI e MCP)**: diferencia `COMPLETO`, `COMPLETO (com exclusões de regra)` e `PARCIAL` (quando há limite, erro ou arquivos não selecionados), listando motivos de exclusão, linhas mascaradas e fallbacks de codificação (`cp1252`/`latin-1`).
- **Detecção universal de código por conteúdo**: inclui `Dockerfile`, `Makefile`, `.go`, `.java`, `.toml`, `.scss`, `.MD` e qualquer arquivo textual automaticamente — sem lista fixa de extensões.
- **Estimativa heurística de tokens em tempo real (apenas texto) + botão Copiar Contexto**: exibe estimativa baseada no tamanho textual (ignorando binários/imagens) sem garantia de equivalência exata com tokenizadores específicos, e copia o contexto direto para a área de transferência sem criar `.txt`.
- **Escudo anti-vazamento de segredos (*Secret Scrubber*)**: mascara API keys, `define('DB_PASSWORD', ...)` (WordPress), JSON `"password"`/`"token"`, URLs de banco (`postgres://...`), `PASSWORD=...` sem aspas, `.env.*`, `*.pem` e `*.key` no `.txt`/Clipboard/MCP sem corromper código legítimo (`os.environ.get(...)`), informando exatamente quais linhas foram alteradas.
- **Suporte nativo a `.gitignore` (inclusive caminhos relativos, negações `!keep.log` e no MCP) + divisão em lotes (`--max-kb`)** com cabeçalhos de continuidade (`PARTE 02/05`) e identificação `// Arquivo: ... (continuação)`.
- **Pronto para Agent Skills (`SKILL.md`) e `pip install`**: compatível com Claude Code, Cursor, Codex, Antigravity e instalável via `pyproject.toml`.
- **Executáveis prontos para Windows, Linux e macOS**: compilados automaticamente via GitHub Actions na aba [Releases](https://github.com/hadelrachid/update-project/releases) — sem precisar instalar Python.
- **Performance em projetos grandes (WordPress, monorepos, milhares de arquivos)**:
  - Árvore carregada em lote na memória com barra de status fluida a 30 FPS (sem congelar a janela).
  - Compressão seletiva (`ZIP_STORED` para mídias/imagens/fontes já comprimidas e `ZIP_DEFLATED` para código-fonte), acelerando drasticamente a criação do ZIP.
- **Proteção contra backups gigantes**: ignora automaticamente arquivos compactados aninhados (`.zip`, `.rar`, `.7z`, `.wpress`) e pastas de backup (`ai1wm-backups`, `backups`).
- **Perfis de Exportação (`audit` vs `dist`)**:
  - **`audit` (Padrão)**: preserva testes, contratos e documentação técnica para revisão completa.
  - **`dist`**: pacote enxuto para entrega, removendo testes e arquivos internos.
- **Preferências salvas por projeto**: lembra o último diretório aberto, suas regras de exceção globais e quais pastas você desmarcou em cada projeto.
- **Escrita atômica resiliente no Windows**: grava em `.tmp` e substitui com retentativas progressivas contra bloqueios momentâneos de antivírus/indexador (`WinError 32`).
- **Aba "Integração IA (MCP)" pronta na interface**: gera o JSON com o caminho exato do seu PC e copia com 1 clique.
- **Arquitetura modular e testada**: camadas desacopladas com contratos formais (`typing.Protocol`), eventos imutáveis e **63 testes automatizados**.

---

## 📥 Download (Sem Instalar Python)

Se você só quer usar o programa direto, baixe o pacote pronto para o seu sistema operacional em:
👉 **[GitHub Releases](https://github.com/hadelrachid/update-project/releases)**

- **Windows**: `UpdateProject-windows-x64.zip`
- **Linux**: `UpdateProject-linux-x64.tar.gz`
- **macOS**: `UpdateProject-macos-arm64.zip`

---

## 💻 Rodando pelo Código-Fonte

### 1. Instalação
```bash
git clone https://github.com/hadelrachid/update-project.git
cd update-project
pip install -r requirements.txt
```

### 2. Interface Gráfica (Desktop)
```bash
python main.py
```
- **Aba Empacotador e Auditoria**: abra a pasta do projeto, escolha o perfil (`audit` ou `dist`), marque/desmarque pastas na árvore e clique em **Gerar Contexto (.txt) e Compactar (.zip)**.
- **Aba Regras de Exceção**: gerencie padrões globais salvos automaticamente.
- **Aba Integração IA (MCP)**: copie o JSON de configuração MCP pronto em 1 clique.

### 3. Linha de Comando (CLI)
```bash
# Perfil completo respeitando .gitignore (com testes e documentação)
python main.py "C:\caminho\do\seu\projeto" --profile audit --gitignore

# Dividir projeto grande em partes de até 150 KB
python main.py "C:\caminho\do\seu\projeto" --profile audit --gitignore --max-kb 150

# Perfil enxuto para entrega (sem mascarar segredos se desejar)
python main.py "C:\caminho\do\seu\projeto" --profile dist --gitignore --no-scrub

# Executar direto na pasta atual
python main.py --cli --gitignore

# Verificar versão
python main.py --version
```

### 4. Servidor MCP (`--mcp` — Integração Direta com Agentes de IA)
Sem dependências externas e sem precisar de API Key. Cole no `mcp_config.json` (Antigravity), `claude_desktop_config.json` (Claude Desktop) ou nas configurações MCP do Cursor / VS Code:

```json
{
  "mcpServers": {
    "update-project": {
      "command": "python",
      "args": ["C:/caminho/para/update-project/main.py", "--mcp"]
    }
  }
}
```
*(Se estiver usando o executável compilado, você pode apontar diretamente para `UpdateProject.exe` com `"args": ["--mcp"]` — o JSON exato já vem pronto na aba **Integração IA (MCP)** do app).*

**Ferramentas expostas pelo servidor MCP:**
- `get_project_tree` — árvore hierárquica filtrada por perfil (`audit`/`dist`) e subpastas.
- `get_project_stats` — contagem por extensão, tamanho total e maiores arquivos do projeto.
- `list_project_files` — lista limpa de caminhos relativos.
- `get_module_context` — contexto consolidado em memória por módulo (`subpaths`) com limite configurável de caracteres e listagem explícita de arquivos omitidos.

**Segurança de escopo (`UPDATE_PROJECT_ALLOWED_ROOTS`):**
- Por padrão (uso local), o servidor MCP aceita qualquer pasta acessível ao processo, bloqueando symlinks que apontem para fora do projeto.
- Para restringir o servidor apenas a diretórios específicos, defina a variável de ambiente `UPDATE_PROJECT_ALLOWED_ROOTS` (separada por `;` no Windows ou `:` no Linux/macOS).

---

## 🏗️ Arquitetura

O projeto é organizado em 4 camadas desacopladas (**Entry Points**, **Agent Integration**, **Context & Export** e **Scanning & Policy**), sem dependências circulares. Clique no diagrama abaixo para explorar o blueprint interativo:

[![Architecture diagram of hadelrachid/update-project](https://gitdiagram.com/hadelrachid/update-project/diagram.png)](https://gitdiagram.com/hadelrachid/update-project?utm_source=readme&utm_medium=picture)

---

## 🧪 Testes Automatizados

```bash
python -m unittest discover -s tests -t . -v
```

---

## 📄 Licença

Distribuído sob a licença [MIT](LICENSE). Fique à vontade para usar, adaptar e contribuir.
