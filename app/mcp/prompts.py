"""Prompts MCP: os mesmos fluxos da skill, para clientes que exibem prompts como comandos (SPEC §9)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

RAIZ_SKILL = Path(__file__).resolve().parents[2] / "skill" / "concursos"

LEITURA_LOCAL = (
    "Antes de agir, leia `~/.concursos/config.toml` (instância, servidores MCP e professores configurados) e, quando o "
    "fluxo envolver um professor, o arquivo de persona indicado ali e as instruções base do professor. Os tokens ficam "
    "na configuração MCP do cliente, nunca em arquivos. Responda sempre em pt-BR."
)


@dataclass(frozen=True)
class PromptDef:
    nome: str
    papel: str
    descricao: str
    arquivos: tuple[str, ...]


PROMPTS = [
    PromptDef("menu", "aluno", "Mostra o menu do agente de estudos", ("SKILL.md",)),
    PromptDef(
        "corrigir", "aluno", "Corrige os ciclos e trata as conversas pendentes", ("fluxos/corrigir-ciclos.md", "instrucoes-base-professor.md")
    ),
    PromptDef("conversar", "aluno", "Conversa agora com o professor de um edital", ("fluxos/conversar.md", "instrucoes-base-professor.md")),
    PromptDef("novo_edital", "aluno", "Inclui um novo edital (guiado)", ("fluxos/novo-edital.md",)),
    PromptDef("gerar_questoes", "aluno", "Gera novas questões para um edital", ("fluxos/gerar-questoes.md", "instrucoes-base-professor.md")),
    PromptDef("editar_persona", "aluno", "Edita a persona de um professor", ("fluxos/editar-persona.md", "persona-modelo.md")),
    PromptDef(
        "corrigir_ciclo",
        "professor",
        "Corrige um ciclo (e trata conversas encerradas) com esta conta de professor",
        ("fluxos/corrigir-ciclos.md", "instrucoes-base-professor.md"),
    ),
]


def do_papel(papel: str) -> list[PromptDef]:
    return [p for p in PROMPTS if p.papel == papel]


def texto(prompt: PromptDef) -> str:
    partes = [LEITURA_LOCAL]
    for nome in prompt.arquivos:
        arquivo = RAIZ_SKILL / nome
        if arquivo.is_file():
            partes.append(arquivo.read_text(encoding="utf-8"))
        else:
            partes.append(f"(Arquivo `{nome}` da skill não encontrado no servidor; siga a skill local `concursos`.)")
    return "\n\n---\n\n".join(partes)
