"""Assets (imagens): imutáveis, deduplicados por sha256 (SPEC §5)."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Asset, Conta
from app.services import permissoes
from app.services.erros import Invalido, NaoEncontrado

_REF = re.compile(r"asset:(\d+)")
_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}


def _mime_real(conteudo: bytes) -> str | None:
    """Detecta o tipo pelos bytes iniciais; o MIME declarado pelo cliente não é confiável."""
    if conteudo.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if conteudo.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if conteudo[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if conteudo[:4] == b"RIFF" and conteudo[8:12] == b"WEBP":
        return "image/webp"
    return None


def url_do_asset(asset_id: int) -> str:
    return f"/api/v1/assets/{asset_id}"


def asset_dict(a: Asset) -> dict[str, Any]:
    return {"id": a.id, "mime": a.mime, "tamanho": a.tamanho, "sha256": a.sha256, "url": url_do_asset(a.id)}


def salvar(db: Session, conta: Conta, conteudo: bytes) -> Asset:
    permissoes.exigir_leitor(conta)
    cfg = get_settings()
    if not conteudo:
        raise Invalido("Arquivo vazio")
    if len(conteudo) > cfg.max_upload_bytes:
        raise Invalido(f"Imagem maior que o limite de {cfg.max_upload_bytes // (1024 * 1024)} MB", "arquivo_grande")
    mime = _mime_real(conteudo)
    if mime is None:
        raise Invalido("Formato não aceito: envie PNG, JPEG, GIF ou WebP", "mime_invalido")
    sha = hashlib.sha256(conteudo).hexdigest()
    existente = db.scalar(select(Asset).where(Asset.sha256 == sha))
    if existente is not None:
        return existente
    relativo = Path(sha[:2]) / f"{sha}.{_EXT[mime]}"
    destino = cfg.uploads_dir / relativo
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(conteudo)
    asset = Asset(sha256=sha, mime=mime, tamanho=len(conteudo), caminho=str(relativo), enviado_por=conta.id)
    db.add(asset)
    db.flush()
    return asset


def obter(db: Session, conta: Conta, asset_id: int) -> tuple[Asset, Path]:
    permissoes.exigir_leitor(conta)
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise NaoEncontrado("Imagem não encontrada")
    caminho = get_settings().uploads_dir / asset.caminho
    if not caminho.is_file():
        raise NaoEncontrado("Arquivo da imagem não está no disco")
    return asset, caminho


def ids_referenciados(*textos: str | None) -> list[int]:
    ids: dict[int, None] = {}
    for texto in textos:
        if texto:
            for m in _REF.finditer(texto):
                ids[int(m.group(1))] = None
    return list(ids)


def referenciados(db: Session, *textos: str | None) -> list[dict[str, Any]]:
    """Lista (id, mime, URL) dos assets citados como `asset:<id>` nos textos (SPEC §5)."""
    ids = ids_referenciados(*textos)
    if not ids:
        return []
    achados = {a.id: a for a in db.scalars(select(Asset).where(Asset.id.in_(ids)))}
    return [asset_dict(achados[i]) for i in ids if i in achados]
