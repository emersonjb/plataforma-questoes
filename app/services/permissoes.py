"""Matriz de autorização (SPEC §4.4) num único lugar."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conta, Edital
from app.services.erros import NaoEncontrado, SemPermissao


def obter_edital(db: Session, conta: Conta, edital_id: int) -> Edital:
    """Qualquer aluno ou professor lê qualquer edital; o admin não."""
    exigir_leitor(conta)
    edital = db.get(Edital, edital_id)
    if edital is None:
        raise NaoEncontrado("Edital não encontrado")
    return edital


def exigir_leitor(conta: Conta) -> None:
    if conta.papel not in ("aluno", "professor"):
        raise SemPermissao("Editais e questões são acessíveis apenas a alunos e professores")


def eh_dono(conta: Conta, edital: Edital) -> bool:
    return conta.papel == "aluno" and edital.aluno_id == conta.id


def eh_professor_vinculado(conta: Conta, edital: Edital) -> bool:
    return conta.papel == "professor" and edital.professor_id == conta.id


def exigir_dono(conta: Conta, edital: Edital) -> None:
    if not eh_dono(conta, edital):
        raise SemPermissao("Apenas o aluno dono do edital pode fazer isso")


def exigir_professor_vinculado(conta: Conta, edital: Edital) -> None:
    if not eh_professor_vinculado(conta, edital):
        raise SemPermissao("Apenas o professor vinculado ao edital pode fazer isso")


def exigir_dono_ou_professor(conta: Conta, edital: Edital) -> None:
    """Estrutura do edital e dados de estudo do aluno naquele edital."""
    if not (eh_dono(conta, edital) or eh_professor_vinculado(conta, edital)):
        raise SemPermissao("Acesso restrito ao dono do edital e ao professor vinculado")


def exigir_participante_do_chat(conta: Conta, edital: Edital) -> None:
    """Chat e materiais são privados entre o aluno dono e o professor vinculado (SPEC §4.4, §6.12)."""
    if not (eh_dono(conta, edital) or eh_professor_vinculado(conta, edital)):
        raise SemPermissao("O chat e os materiais do edital são privados entre o aluno dono e o professor vinculado")


def professor_tem_vinculo_com_aluno(db: Session, professor: Conta, aluno_id: int) -> bool:
    if professor.papel != "professor":
        return False
    return (
        db.scalar(select(Edital.id).where(Edital.aluno_id == aluno_id, Edital.professor_id == professor.id).limit(1))
        is not None
    )


def exigir_acesso_ficha_geral(db: Session, conta: Conta, aluno_id: int) -> None:
    if conta.papel == "aluno" and conta.id == aluno_id:
        return
    if professor_tem_vinculo_com_aluno(db, conta, aluno_id):
        return
    raise SemPermissao("Ficha geral acessível apenas ao aluno e aos professores vinculados a ele")
