"""Materiais do professor para o aluno (SPEC §6.12.5).

Qualquer tipo de arquivo, até `material_max_mb`. Guardados em `uploads/materiais/<sha[:2]>/<sha>`
(arquivos idênticos uma vez só) e sempre servidos como download, nunca exibidos no navegador.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Conta, Edital, Material
from app.services import config_global, permissoes
from app.services.erros import Invalido, NaoEncontrado, SemPermissao
from app.tempo import agora

PASTA = "materiais"
VALIDADE_ENVIO = timedelta(minutes=15)
LIMITE_DESCRICAO = 20_000


def url_do_arquivo(material_id: int) -> str:
    return f"/api/v1/materiais/{material_id}/arquivo"


def url_de_envio(token: str) -> str:
    return f"/api/v1/materiais/envio/{token}"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --------------------------------------------------------------------------- validação


def limite_bytes(db: Session) -> int:
    return int(config_global.obter(db, "material_max_mb")) * 1024 * 1024


def verificar_tamanho(db: Session, tamanho: int) -> None:
    if tamanho <= 0:
        raise Invalido("Arquivo vazio")
    limite = limite_bytes(db)
    if tamanho > limite:
        raise Invalido(f"Arquivo maior que o limite de {limite // (1024 * 1024)} MB", "arquivo_grande")


def nome_de_arquivo_seguro(nome: Any) -> str:
    """Só o nome final, sem caminho, aspas nem caracteres de controle (vai no Content-Disposition)."""
    bruto = str(nome or "").replace("\\", "/").split("/")[-1]
    limpo = "".join(ch for ch in bruto if ch.isprintable() and ch != '"').strip()
    if limpo in ("", ".", ".."):
        return "arquivo"
    return limpo[:255]


def _nome(valor: Any) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise Invalido("Informe o nome do material")
    return valor.strip()[:255]


def _descricao(valor: Any) -> str:
    if valor is None:
        return ""
    if not isinstance(valor, str):
        raise Invalido("descricao_md deve ser texto")
    if len(valor) > LIMITE_DESCRICAO:
        raise Invalido(f"A descrição passa de {LIMITE_DESCRICAO} caracteres")
    return valor.strip()


# --------------------------------------------------------------------------- acesso


def _edital_do_professor(db: Session, professor: Conta, edital_id: int, *, para_enviar: bool) -> Edital:
    edital = permissoes.obter_edital(db, professor, edital_id)
    if not permissoes.eh_professor_vinculado(professor, edital):
        raise SemPermissao("Apenas o professor vinculado ao edital gerencia os materiais")
    if para_enviar and edital.arquivado:
        raise Invalido("Edital arquivado: não recebe materiais novos", "edital_arquivado")
    return edital


def obter(db: Session, conta: Conta, material_id: int) -> Material:
    """Material disponível e não removido, para o aluno dono ou o professor vinculado."""
    m = db.get(Material, material_id)
    if m is None or m.status != "disponivel" or m.removido_em is not None:
        raise NaoEncontrado("Material não encontrado")
    permissoes.exigir_participante_do_chat(conta, permissoes.obter_edital(db, conta, m.edital_id))
    return m


def _do_professor(db: Session, professor: Conta, material_id: int) -> Material:
    m = obter(db, professor, material_id)
    _edital_do_professor(db, professor, m.edital_id, para_enviar=False)
    return m


# --------------------------------------------------------------------------- arquivo em disco


def _gravar_arquivo(conteudo: bytes) -> tuple[str, str]:
    sha = hashlib.sha256(conteudo).hexdigest()
    relativo = Path(PASTA) / sha[:2] / sha
    destino = get_settings().uploads_dir / relativo
    if not destino.is_file():
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporario = destino.with_name(f".{sha}.{secrets.token_hex(4)}.tmp")
        temporario.write_bytes(conteudo)
        temporario.replace(destino)
    return sha, str(relativo)


def _preencher(db: Session, m: Material, conteudo: bytes) -> None:
    verificar_tamanho(db, len(conteudo))
    m.sha256, m.caminho = _gravar_arquivo(conteudo)
    m.tamanho = len(conteudo)
    m.status = "disponivel"
    m.token_envio_hash = None
    m.envio_expira_em = None


_A_APAGAR = "materiais_a_apagar"


def _apos_commit(sessao: Session) -> None:
    for caminho in sessao.info.pop(_A_APAGAR, []):
        caminho.unlink(missing_ok=True)


def _apos_rollback(sessao: Session) -> None:
    sessao.info.pop(_A_APAGAR, None)


def _apagar_depois_do_commit(db: Session, caminho: Path) -> None:
    """O arquivo só sai do disco se a remoção do material for de fato gravada no banco."""
    if not event.contains(db, "after_commit", _apos_commit):
        event.listen(db, "after_commit", _apos_commit)
        event.listen(db, "after_rollback", _apos_rollback)
    db.info.setdefault(_A_APAGAR, []).append(caminho)


def caminho_no_disco(m: Material) -> Path:
    caminho = get_settings().uploads_dir / (m.caminho or "")
    if not m.caminho or not caminho.is_file():
        raise NaoEncontrado("Arquivo do material não está no disco")
    return caminho


# --------------------------------------------------------------------------- operações


def criar(
    db: Session, professor: Conta, edital_id: int, nome: Any, descricao_md: Any, nome_arquivo: Any, conteudo: bytes
) -> Material:
    """Envio direto (web, REST multipart ou MCP com texto/base64): o material já nasce disponível."""
    edital = _edital_do_professor(db, professor, edital_id, para_enviar=True)
    m = Material(
        edital_id=edital.id,
        professor_id=professor.id,
        nome=_nome(nome),
        descricao_md=_descricao(descricao_md),
        nome_arquivo=nome_de_arquivo_seguro(nome_arquivo),
    )
    _preencher(db, m, conteudo)
    db.add(m)
    db.flush()
    return m


def preparar(db: Session, professor: Conta, edital_id: int, nome: Any, descricao_md: Any, nome_arquivo: Any) -> tuple[Material, str]:
    """Cria o material em `aguardando_envio` e devolve o token da URL de envio (uso único, 15 min, sem Bearer)."""
    edital = _edital_do_professor(db, professor, edital_id, para_enviar=True)
    limpar_expirados(db)
    token = secrets.token_urlsafe(32)
    m = Material(
        edital_id=edital.id,
        professor_id=professor.id,
        nome=_nome(nome),
        descricao_md=_descricao(descricao_md),
        nome_arquivo=nome_de_arquivo_seguro(nome_arquivo),
        status="aguardando_envio",
        token_envio_hash=_hash(token),
        envio_expira_em=agora() + VALIDADE_ENVIO,
    )
    db.add(m)
    db.flush()
    return m, token


def receber_envio(db: Session, token: str, conteudo: bytes) -> Material:
    """Recebe o arquivo pela URL de envio. A URL é a credencial: vale uma vez, por pouco tempo."""
    limpar_expirados(db)
    m = db.scalar(select(Material).where(Material.token_envio_hash == _hash(token or "")))
    if m is None or m.status != "aguardando_envio":
        raise NaoEncontrado("Link de envio inválido, já usado ou expirado. Prepare o material de novo.", "link_invalido")
    edital = db.get(Edital, m.edital_id)
    if edital is None or edital.professor_id != m.professor_id:
        raise SemPermissao("O professor que preparou o envio não está mais vinculado ao edital")
    _preencher(db, m, conteudo)
    db.flush()
    return m


def limpar_expirados(db: Session) -> int:
    """Materiais que nunca receberam o arquivo somem depois do prazo (sob demanda, como os ciclos)."""
    r = db.execute(
        delete(Material).where(Material.status == "aguardando_envio", Material.envio_expira_em <= agora())
    )
    return r.rowcount or 0


def listar(db: Session, conta: Conta, edital_id: int) -> list[Material]:
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_participante_do_chat(conta, edital)
    limpar_expirados(db)
    return list(
        db.scalars(
            select(Material)
            .where(Material.edital_id == edital.id, Material.status == "disponivel", Material.removido_em.is_(None))
            .order_by(Material.id.desc())
        )
    )


def para_anexar(db: Session, professor: Conta, edital: Edital, ids: list[int]) -> list[Material]:
    """Materiais que podem ir anexados a uma mensagem nova deste edital."""
    escolhidos = []
    for material_id in ids:
        m = db.get(Material, material_id)
        if m is None or m.edital_id != edital.id or m.removido_em is not None:
            raise Invalido(f"Material {material_id} não encontrado neste edital")
        if m.status != "disponivel":
            raise Invalido(f"O material {material_id} ainda não recebeu o arquivo (envie pela URL de envio)")
        if m.mensagem_id is not None:
            raise Invalido(f"O material {material_id} já está anexado a outra mensagem")
        escolhidos.append(m)
    return escolhidos


def editar(db: Session, professor: Conta, material_id: int, nome: Any = None, descricao_md: Any = None) -> Material:
    m = _do_professor(db, professor, material_id)
    if nome is not None:
        m.nome = _nome(nome)
    if descricao_md is not None:
        m.descricao_md = _descricao(descricao_md)
    db.flush()
    return m


def excluir(db: Session, professor: Conta, material_id: int) -> Material:
    """Sai da área de materiais; a mensagem que o anexava mostra "material removido".
    O arquivo é apagado do disco quando nenhum outro material o usa."""
    m = _do_professor(db, professor, material_id)
    m.removido_em, m.removido_por = agora(), professor.id
    db.flush()
    ainda_usado = db.scalar(
        select(Material.id).where(
            Material.sha256 == m.sha256, Material.removido_em.is_(None), Material.status == "disponivel"
        ).limit(1)
    )
    if ainda_usado is None and m.caminho:
        _apagar_depois_do_commit(db, get_settings().uploads_dir / m.caminho)
    return m


# --------------------------------------------------------------------------- serialização


def material_dict(m: Material) -> dict[str, Any]:
    return {
        "id": m.id,
        "edital_id": m.edital_id,
        "nome": m.nome,
        "descricao_md": m.descricao_md,
        "nome_arquivo": m.nome_arquivo,
        "tamanho": m.tamanho,
        "status": m.status,
        "professor": {"id": m.professor_id, "nome_exibicao": m.professor.nome_exibicao},
        "mensagem_numero": m.mensagem.numero if m.mensagem else None,
        "criado_em": m.criado_em,
        "url": url_do_arquivo(m.id) if m.status == "disponivel" else None,
    }


def anexo_dict(m: Material) -> dict[str, Any]:
    if m.removido_em is not None:
        return {"id": m.id, "removido": True}
    return {"id": m.id, "nome": m.nome, "nome_arquivo": m.nome_arquivo, "tamanho": m.tamanho, "url": url_do_arquivo(m.id)}
