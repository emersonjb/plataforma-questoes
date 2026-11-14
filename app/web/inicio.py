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

        ctx = contexto_inicio_aluno(db, conta)
    return render(request, f"inicio_{conta.papel}.html", **ctx)
