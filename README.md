# Update-Project 📦🔍

[![Tests](https://github.com/hadelrachid/update-project/actions/workflows/tests.yml/badge.svg)](https://github.com/hadelrachid/update-project/actions/workflows/tests.yml)
[![Version](https://img.shields.io/badge/version-1.2.0-blue.svg)](https://github.com/hadelrachid/update-project/releases/tag/v1.2.0)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python: 3.10+](https://img.shields.io/badge/python-3.10+-green.svg)](https://www.python.org/)

Ferramenta desenvolvida para resolver uma dor real no dia a dia com desenvolvimento de software: **empacotar e documentar projetos inteiros de forma rápida, estruturada e limpa**, seja para revisão de código, auditorias de arquitetura com IAs ou geração de arquivos de distribuição.

Disponível tanto como aplicativo desktop com interface gráfica moderna em modo escuro (PySide6) quanto como utilitário CLI para terminal e automações.

---

## 🎯 Por que criei o Update-Project?

Quando precisamos analisar um projeto com ferramentas modernas de revisão ou modelos de IA (ChatGPT, Claude, DeepSeek, etc.), o fluxo tradicional de copiar e colar arquivos espalhados gera perda de contexto, análises incompletas e muita perda de tempo.

O **Update-Project** resolve isso de forma simples:
1. **Gera um arquivo de contexto único e organizado (`{projeto}.txt`)**: Monta um sumário com a árvore completa de pastas e o código-fonte de cada arquivo demarcado com clareza.
2. **Cria um pacote `.zip` limpo e otimizado**: Compacta apenas os arquivos que importam, ignorando lixo, caches e dependências pesadas (`node_modules`, `vendor`, `.git`, `.venv`, etc.).

---

## 🚀 Principais Melhorias Recentes (v1.2.0)

- **Alta performance em projetos grandes (WordPress, monorepos e pastas com milhares de arquivos):**
  - **Varredura fluida**: Árvore montada em bloco na memória com atualização suave a 30 FPS na interface, sem travar nem congelar a janela.
  - **Compressão seletiva inteligente**: Arquivos de mídia que já possuem compressão própria (imagens, fontes, áudios) são gravados diretamente no ZIP sem desperdiçar processamento da CPU, acelerando a compactação em até 10x.
- **Filtros e proteção contra loops de backup**: Ignora automaticamente arquivos de backup aninhados (`.zip`, `.rar`, `.wpress`, etc.) para evitar arquivos gigantes redundantes.
- **Paridade rigorosa entre CLI e GUI**: Os mesmos filtros e regras funcionam com exata fidelidade no terminal ou na interface gráfica.
- **Perfis de Exportação:**
  - **`audit` (Padrão)**: Preserva testes, contratos e documentações técnicas para uma visão completa do projeto.
  - **`dist`**: Modo enxuto para deploy e entrega, removendo testes e arquivos internos.
- **Gravação atômica e segura**: Arquivos são gerados primeiro em temporários (`.tmp`) e substituídos de forma atômica no disco, evitando arquivos corrompidos se a operação for interrompida.
- **Arquitetura modular e testada**: Código organizado em camadas com contratos formais (`Protocol`) e suíte com 16 testes automatizados.

---

## 💻 Como Usar

### 1. Pré-requisitos
- Python 3.10+
- Dependências instaladas:
```bash
git clone https://github.com/hadelrachid/update-project.git
cd update-project
pip install -r requirements.txt
```

### 2. Interface Gráfica (Modo Desktop)
Basta iniciar o programa sem argumentos:
```bash
python main.py
```
- Clique em **Abrir Pasta do Projeto...** para selecionar seu diretório.
- Escolha o perfil (**Auditoria** ou **Distribuição Enxuta**).
- Se quiser, adicione ou remova regras personalizadas na aba **Regras de Exceção**.
- Clique em **Gerar Contexto (.txt) e Compactar (.zip)**.

### 3. Linha de Comando (Modo CLI)
Ideal para scripts, terminal e esteiras de automação:
```bash
# Perfil completo com testes e documentação
python main.py "C:\caminho\do\seu\projeto" --profile audit

# Perfil enxuto para entrega
python main.py "C:\caminho\do\seu\projeto" --profile dist

# Verificar versão
python main.py --version
```

### 4. Integração Direta com IAs (Modo Servidor MCP — Sem API Key e Sem `.txt`)
O Update-Project inclui um servidor **MCP (Model Context Protocol)** via `stdio` sem dependências extras. Com ele, IAs compatíveis (**Antigravity, Claude Desktop, Cursor, VS Code / Kilo Code**) leem a árvore filtrada, métricas e código-fonte de qualquer módulo diretamente em memória, sem gerar arquivos `.txt` no disco:

```json
{
  "mcpServers": {
    "update-project": {
      "command": "python",
      "args": ["D:/trabalhos/python/update-project/main.py", "--mcp"]
    }
  }
}
```

Ferramentas expostas automaticamente para a IA:
- `get_project_tree` — árvore hierárquica filtrada por perfil (`audit`/`dist`) e subpastas.
- `get_project_stats` — contagem por extensão, tamanho total e maiores arquivos do projeto.
- `list_project_files` — lista limpa de caminhos relativos.
- `get_module_context` — contexto consolidado em memória por módulo (`subpaths`) com proteção de limite de caracteres.

---

## 🧪 Testes Automatizados

Para rodar a suíte de testes unitários:
```bash
python -m unittest discover -s tests -v
```

---

## 📄 Licença

Distribuído sob a licença [MIT](LICENSE). Fique à vontade para usar, contribuir e adaptar para seus fluxos de trabalho.
