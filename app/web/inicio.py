"""Web: página inicial por papel."""
from __future__ import annotations

from fastapi import Request

from app.web.comum import Db, Logado, novo_router, render

router = novo_router()


@router.get("/")
def inicio(request: Request, db: Db, conta: Logado):
    ctx = {}
    if conta.papel == "aluno":
        from app.web.estudo import contexto_inicio_aluno

        from app.services import correcao

        ctx = contexto_inicio_aluno(db, conta)
        ctx["pend"] = {p["edital"]["id"]: p for p in correcao.pendencias_do_aluno(db, conta)["editais"]}
        publicadas = correcao.listar(db, conta)
        ctx["ultima_correcao"] = max(publicadas, key=lambda c: c.publicada_em or c.criado_em) if publicadas else None
    elif conta.papel == "professor":
        from app.web.correcao import contexto_inicio_professor

        ctx = contexto_inicio_professor(db, conta)
    return render(request, f"inicio_{conta.papel}.html", **ctx)
