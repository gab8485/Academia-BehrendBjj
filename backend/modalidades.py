"""Modalidades publicadas pelo painel, com página e horários próprios."""
import re
import unicodedata
from html import unescape
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import Boolean, Column, ForeignKey, Integer, JSON, LargeBinary, String, Text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, deferred

from backend.database import Base, get_db
from backend.grade import DIAS, MODALIDADES_ORIGINAIS, ModalidadeOriginalExcluida, modalidades_excluidas
from backend.midias import FOTOS_MB, VIDEOS_MB, preparar_imagem, responder_midia, validar_mp4
from backend.models import Turma
from backend.security import require_roles
from backend.textos import TextoSite, fonte_pagina, gravar_texto

router = APIRouter(tags=["Modalidades"])
ADMIN = Depends(require_roles("admin"))


class ModalidadeSite(Base):
    __tablename__ = "modalidades_site"
    __table_args__ = {"sqlite_autoincrement": True}

    id = Column(Integer, primary_key=True)
    slug = Column(String(80), unique=True, nullable=False)
    nome = Column(String(80), nullable=False)
    descricao = Column(Text, nullable=False)
    instrutor = Column(String(100), nullable=False)
    publico = Column(String(100), nullable=False)
    publicada = Column(Boolean, nullable=False)
    excluida = Column(Boolean, nullable=False, default=False)
    experimental = Column(Boolean, nullable=False)
    horarios = Column(JSON, nullable=False)
    capa = deferred(Column(LargeBinary))
    video = deferred(Column(LargeBinary))


class TurmaModalidade(Base):
    __tablename__ = "turmas_modalidades_site"

    modalidade_id = Column(Integer, ForeignKey("modalidades_site.id"), primary_key=True)
    dia = Column(Integer, primary_key=True)
    hora = Column(String(5), primary_key=True)
    turma_id = Column(Integer, ForeignKey("turmas.id"), unique=True, nullable=False)


class HorarioModalidade(BaseModel):
    dia: int = Field(ge=0, le=6)
    hora: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


class DadosModalidade(BaseModel):
    nome: str = Field(min_length=2, max_length=80, pattern=r"\S")
    descricao: str = Field(max_length=8000)
    instrutor: str = Field(max_length=100)
    publico: str = Field(max_length=100)
    publicada: bool = False
    experimental: bool = False
    horarios: list[HorarioModalidade] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def validar(self):
        if len({(h.dia, h.hora) for h in self.horarios}) != len(self.horarios):
            raise ValueError("Há horários duplicados.")
        if self.publicada and not self.descricao.strip():
            raise ValueError("Preencha a descrição antes de publicar.")
        return self


def serializar(m, capa, video):
    return {
        "id": m.id, "slug": m.slug, "nome": m.nome, "descricao": m.descricao,
        "instrutor": m.instrutor, "publico": m.publico, "publicada": m.publicada,
        "experimental": m.experimental, "horarios": m.horarios,
        "capa": capa, "video": video,
    }


def consulta_modalidades(db):
    return db.query(ModalidadeSite, ModalidadeSite.capa.is_not(None), ModalidadeSite.video.is_not(None)).filter(ModalidadeSite.excluida.is_(False))


def sincronizar_turmas(db, modalidade):
    atuais = {(h["dia"], h["hora"]) for h in modalidade.horarios} if modalidade.publicada and modalidade.experimental else set()
    vinculos = db.query(TurmaModalidade).filter_by(modalidade_id=modalidade.id).all()
    for vinculo in vinculos:
        turma = db.get(Turma, vinculo.turma_id)
        turma.ativa = (vinculo.dia, vinculo.hora) in atuais
        if turma.ativa:
            turma.modalidade = modalidade.nome
            turma.publico = modalidade.publico or "Todos"
            turma.instrutor = modalidade.instrutor or "Equipe"
        atuais.discard((vinculo.dia, vinculo.hora))
    for dia, hora in sorted(atuais):
        turma = Turma(
            modalidade=modalidade.nome, publico=modalidade.publico or "Todos",
            dias_semana=DIAS[dia], horario=hora, instrutor=modalidade.instrutor or "Equipe",
            capacidade_maxima=20,
        )
        db.add(turma)
        db.flush()
        db.add(TurmaModalidade(modalidade_id=modalidade.id, dia=dia, hora=hora, turma_id=turma.id))


@router.get("/modalidades/{slug}", include_in_schema=False)
def pagina_modalidade(slug: str, db: Session = Depends(get_db)):
    if not db.query(ModalidadeSite.id).filter_by(slug=slug, publicada=True).first():
        raise HTTPException(404, "Modalidade não encontrada.")
    return FileResponse(Path(__file__).resolve().parent.parent / "modalidade.html")


@router.get("/api/v1/modalidades")
def listar_publicadas(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return [serializar(*linha) for linha in consulta_modalidades(db).filter(ModalidadeSite.publicada.is_(True)).order_by(ModalidadeSite.nome)]


class EdicaoModalidadeOriginal(BaseModel):
    nome: str = Field(min_length=2, max_length=80, pattern=r"\S")
    descricao: str = Field(max_length=8000)


def textos_originais(chave, db):
    pagina = f"{chave}.html"
    fonte = fonte_pagina(pagina)
    titulo = re.search(r'class="titulo-modalidade" data-texto="([^"]+)">([^<]*)</h1>', fonte)
    descricao = re.search(r'<section class="about1" id="about1">(.*?)</section>', fonte, re.S)
    paragrafos = re.findall(r'<p data-texto="([^"]+)">([^<]*)</p>', descricao[1])
    salvos = dict(db.query(TextoSite.chave, TextoSite.texto).filter_by(pagina=pagina).all())
    titulo_id = f"{titulo[1]}:0"
    valores = [(f"{identificador}:0", salvos.get(f"{identificador}:0", unescape(valor))) for identificador, valor in paragrafos]
    item = {
        "id": chave, "nome": salvos.get(titulo_id) or MODALIDADES_ORIGINAIS[chave],
        "descricao": "\n\n".join(valor for _, valor in valores if valor.strip()),
        "publicada": True, "original": True, "pagina": f"/{pagina}",
    }
    return item, titulo_id, valores


@router.get("/api/v1/modalidades/originais/nomes")
def listar_nomes_originais(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    excluidas = modalidades_excluidas(db)
    nomes = {}
    for chave, nome_original in MODALIDADES_ORIGINAIS.items():
        if chave not in excluidas:
            item, _, _ = textos_originais(chave, db)
            if item["nome"] != nome_original:
                nomes[chave] = item["nome"]
    return nomes


@router.put("/api/v1/modalidades/originais/{chave}", dependencies=[ADMIN])
def editar_original(chave: str, dados: EdicaoModalidadeOriginal, db: Session = Depends(get_db)):
    if chave not in MODALIDADES_ORIGINAIS or db.get(ModalidadeOriginalExcluida, chave):
        raise HTTPException(404, "Modalidade não encontrada.")
    item, titulo, paragrafos = textos_originais(chave, db)
    nome = dados.nome.strip()
    if len(nome) < 2:
        raise HTTPException(422, "Informe um nome com pelo menos duas letras ou números.")
    if nome != item["nome"]:
        gravar_texto(db, f"{chave}.html", titulo, nome)
    if dados.descricao.strip() != item["descricao"].strip():
        for indice, (identificador, _) in enumerate(paragrafos):
            gravar_texto(db, f"{chave}.html", identificador, dados.descricao.strip() if indice == 0 else "")
    db.commit()
    return textos_originais(chave, db)[0]


@router.get("/api/v1/modalidades/gestao", dependencies=[ADMIN])
def listar_gestao(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    excluidas = modalidades_excluidas(db)
    originais = [textos_originais(chave, db)[0] for chave in MODALIDADES_ORIGINAIS if chave not in excluidas]
    return originais + [serializar(*linha) for linha in consulta_modalidades(db).order_by(ModalidadeSite.nome)]


@router.get("/api/v1/modalidades/originais/excluidas")
def listar_originais_excluidas(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return sorted(modalidades_excluidas(db))


@router.delete("/api/v1/modalidades/originais/{chave}", status_code=204, dependencies=[ADMIN])
def excluir_original(chave: str, db: Session = Depends(get_db)):
    if chave not in MODALIDADES_ORIGINAIS:
        raise HTTPException(404, "Modalidade não encontrada.")
    if db.get(ModalidadeOriginalExcluida, chave) is None:
        db.add(ModalidadeOriginalExcluida(chave=chave))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            if db.get(ModalidadeOriginalExcluida, chave) is None:
                raise


@router.get("/api/v1/modalidades/{slug}")
def obter_modalidade(slug: str, response: Response, db: Session = Depends(get_db)):
    linha = consulta_modalidades(db).filter(ModalidadeSite.slug == slug, ModalidadeSite.publicada.is_(True)).first()
    if linha is None:
        raise HTTPException(404, "Modalidade não encontrada.")
    response.headers["Cache-Control"] = "no-store"
    return serializar(*linha)


def ler_arquivo(arquivo, limite):
    dados = arquivo.file.read(limite * 1024 * 1024 + 1)
    if len(dados) > limite * 1024 * 1024:
        raise HTTPException(413, f"O arquivo deve ter até {limite} MB.")
    return dados


@router.put("/api/v1/modalidades/gestao/{item_id}", dependencies=[ADMIN])
def salvar_modalidade(
    item_id: int, dados: str = Form(),
    capa: UploadFile | None = None, video: UploadFile | None = None,
    db: Session = Depends(get_db),
):
    try:
        perfil = DadosModalidade.model_validate_json(dados)
    except ValidationError as erro:
        raise HTTPException(422, erro.errors()[0]["msg"]) from erro
    valores = perfil.model_dump()
    for campo in ("nome", "descricao", "instrutor", "publico"):
        valores[campo] = valores[campo].strip()
    valores["horarios"].sort(key=lambda h: (h["dia"], h["hora"]))
    if item_id == 0:
        ascii_nome = unicodedata.normalize("NFKD", valores["nome"]).encode("ascii", "ignore").decode()
        slug = re.sub(r"[^a-z0-9]+", "-", ascii_nome.lower()).strip("-")
        if not slug:
            raise HTTPException(422, "Use um nome com letras ou números para criar o endereço.")
        modalidade = ModalidadeSite(slug=slug, **valores)
        db.add(modalidade)
    else:
        modalidade = db.get(ModalidadeSite, item_id, with_for_update=True)
        if modalidade is None or modalidade.excluida:
            raise HTTPException(404, "Modalidade não encontrada.")
        for campo, valor in valores.items():
            setattr(modalidade, campo, valor)
    if capa is not None:
        modalidade.capa, _ = preparar_imagem(ler_arquivo(capa, FOTOS_MB), "capa.webp")
    if video is not None:
        conteudo = ler_arquivo(video, VIDEOS_MB)
        validar_mp4(conteudo)
        modalidade.video = conteudo
    try:
        db.flush()
        sincronizar_turmas(db, modalidade)
        dados_salvos = serializar(modalidade, modalidade.capa is not None, modalidade.video is not None)
        db.commit()
    except IntegrityError as erro:
        db.rollback()
        raise HTTPException(409, "Já existe uma modalidade com esse endereço.") from erro
    return dados_salvos


@router.delete("/api/v1/modalidades/gestao/{item_id}", status_code=204, dependencies=[ADMIN])
def excluir_modalidade(item_id: int, db: Session = Depends(get_db)):
    modalidade = db.get(ModalidadeSite, item_id, with_for_update=True)
    if modalidade is None or modalidade.excluida:
        raise HTTPException(404, "Modalidade não encontrada.")
    modalidade.publicada = False
    sincronizar_turmas(db, modalidade)
    # Mantém o vínculo com os agendamentos e evita que a grade fixa reutilize essas turmas.
    modalidade.experimental = False
    modalidade.horarios = []
    modalidade.descricao = modalidade.instrutor = modalidade.publico = ""
    modalidade.capa = None
    modalidade.video = None
    modalidade.slug = f"_excluida_{item_id}"
    modalidade.excluida = True
    db.commit()


@router.api_route("/api/v1/modalidades/{slug}/midia/{tipo}", methods=["GET", "HEAD"])
def midia_modalidade(slug: str, tipo: str, request: Request, db: Session = Depends(get_db)):
    coluna = {"capa": ModalidadeSite.capa, "video": ModalidadeSite.video}.get(tipo)
    if coluna is None:
        raise HTTPException(404, "Mídia não encontrada.")
    conteudo = db.query(coluna).filter(ModalidadeSite.slug == slug, ModalidadeSite.publicada.is_(True)).scalar()
    if conteudo is None:
        raise HTTPException(404, "Mídia não encontrada.")
    return responder_midia("video/mp4" if tipo == "video" else "image/webp", conteudo, request.scope)


@router.get("/api/v1/modalidades/gestao/{item_id}/midia/{tipo}", dependencies=[ADMIN])
def previa_midia(item_id: int, tipo: str, request: Request, db: Session = Depends(get_db)):
    coluna = {"capa": ModalidadeSite.capa, "video": ModalidadeSite.video}.get(tipo)
    if coluna is None:
        raise HTTPException(404, "Mídia não encontrada.")
    conteudo = db.query(coluna).filter(ModalidadeSite.id == item_id, ModalidadeSite.excluida.is_(False)).scalar()
    if conteudo is None:
        raise HTTPException(404, "Mídia não encontrada.")
    return responder_midia("video/mp4" if tipo == "video" else "image/webp", conteudo, request.scope)
