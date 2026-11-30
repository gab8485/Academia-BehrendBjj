"""Configuração da grade e dos links públicos pelo admin."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, HttpUrl, model_validator
from sqlalchemy import Column, Integer, JSON
from sqlalchemy.dialects.postgresql import insert as insert_postgres
from sqlalchemy.dialects.sqlite import insert as insert_sqlite
from sqlalchemy.orm import Session

from backend.database import Base, get_db
from backend.grade import GRADE, GradeSite, filtrar_grade, grade_de_horarios, listar_horarios, modalidades_excluidas
from backend.security import require_roles
from backend.services import sincronizar_turmas_experimentais

router = APIRouter(prefix="/api/v1/configuracao-site", tags=["Configuração do site"])
ADMIN = Depends(require_roles("admin"))


class Horario(BaseModel):
    dia: int = Field(ge=0, le=6)
    grupo: Literal["adulto", "infantil"]
    hora: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    formato: Literal["Gi", "NoGi"]


class GradeSemanal(BaseModel):
    versao: int = Field(ge=0)
    horarios: list[Horario] = Field(max_length=150)

    @model_validator(mode="after")
    def validar_horarios(self):
        unicos = {(h.dia, h.grupo, h.hora) for h in self.horarios}
        if len(unicos) != len(self.horarios):
            raise ValueError("Há horários duplicados no mesmo dia e grupo.")
        return self


class LinksSite(Base):
    __tablename__ = "links_site"

    id = Column(Integer, primary_key=True)
    links = Column(JSON, nullable=False)


class LinksPublicos(BaseModel):
    mapa: HttpUrl | None = None
    instagram: HttpUrl | None = None
    whatsapp: HttpUrl | None = None
    youtube: HttpUrl | None = None

    @model_validator(mode="after")
    def validar_links(self):
        for nome in type(self).model_fields:
            url = getattr(self, nome)
            if url and (url.scheme != "https" or url.username or url.password):
                raise ValueError(f"Use um link HTTPS válido para {nome}.")
        return self


def inserir(db: Session, tabela):
    insert = insert_postgres if db.get_bind().dialect.name == "postgresql" else insert_sqlite
    return insert(tabela)


@router.get("/grade")
def obter_grade(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    registro = db.get(GradeSite, 1)
    excluidas = modalidades_excluidas(db)
    grade = grade_de_horarios(registro.horarios) if registro else GRADE
    return {
        "versao": registro.versao if registro else 0,
        "horarios": listar_horarios(filtrar_grade(grade, excluidas)),
        "modalidades_excluidas": sorted(excluidas),
    }


@router.put("/grade", dependencies=[ADMIN])
def salvar_grade(dados: GradeSemanal, db: Session = Depends(get_db)):
    registro = db.get(GradeSite, 1)
    versao_atual = registro.versao if registro else 0
    if dados.versao != versao_atual:
        raise HTTPException(409, "A grade foi alterada. Recarregue a página antes de salvar novamente.")
    anterior = grade_de_horarios(registro.horarios) if registro else GRADE
    grade = grade_de_horarios([horario.model_dump() for horario in dados.horarios])
    excluidas = modalidades_excluidas(db)
    grade_filtrada = filtrar_grade(grade, excluidas)
    horarios = listar_horarios(grade_filtrada)
    if len(horarios) != len(dados.horarios):
        raise HTTPException(422, "A grade contém uma modalidade excluída.")
    versao = dados.versao + 1
    comando = inserir(db, GradeSite).values(id=1, versao=versao, horarios=horarios)
    resultado = db.execute(comando.on_conflict_do_update(
        index_elements=["id"],
        set_={"versao": versao, "horarios": horarios},
        where=GradeSite.versao == dados.versao,
    ))
    if resultado.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "A grade foi alterada. Recarregue a página antes de salvar novamente.")
    sincronizar_turmas_experimentais(db, grade_filtrada, anterior)
    db.commit()
    return {"versao": versao, "horarios": horarios, "modalidades_excluidas": sorted(excluidas)}


@router.get("/links")
def obter_links(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    registro = db.get(LinksSite, 1)
    return registro.links if registro else {}


@router.put("/links", dependencies=[ADMIN])
def salvar_links(dados: LinksPublicos, db: Session = Depends(get_db)):
    links = dados.model_dump(mode="json", exclude_none=True)
    comando = inserir(db, LinksSite).values(id=1, links=links)
    db.execute(comando.on_conflict_do_update(index_elements=["id"], set_={"links": links}))
    db.commit()
    return links
