"""Grade semanal usada nas aulas experimentais e nas confirmações."""

from sqlalchemy import Column, Integer, JSON
from backend.database import Base


SEG_QUA = (
    ("adulto", "06:15", "Gi"), ("adulto", "10:15", "NoGi"),
    ("adulto", "12:15", "Gi"), ("adulto", "17:30", "NoGi"),
    ("adulto", "19:30", "Gi"), ("adulto", "21:00", "Gi"),
    ("infantil", "09:00", "Gi"), ("infantil", "16:30", "Gi"),
    ("infantil", "18:30", "Gi"),
)
TER_QUI = (
    ("adulto", "08:00", "Gi"), ("adulto", "12:00", "NoGi"),
    ("adulto", "18:00", "Gi"), ("adulto", "20:00", "Gi"),
    ("infantil", "10:00", "Gi"), ("infantil", "19:00", "Gi"),
)
GRADE = {
    0: SEG_QUA, 1: TER_QUI, 2: SEG_QUA, 3: TER_QUI,
    4: (
        ("adulto", "06:15", "NoGi"), ("adulto", "08:00", "Gi"),
        ("adulto", "17:30", "Gi"), ("adulto", "19:30", "NoGi"),
        ("infantil", "18:30", "NoGi"),
    ),
    5: (("adulto", "11:00", "Gi"), ("infantil", "10:00", "Gi")),
}


DIAS = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")


def horarios_experimentais(grade):
    horarios = {}
    for dia, aulas in sorted(grade.items()):
        for grupo, hora, formato in aulas:
            horarios.setdefault((grupo, hora, formato), []).append(dia)
    return horarios


def listar_horarios(grade):
    return [
        {"dia": dia, "grupo": grupo, "hora": hora, "formato": formato}
        for dia, aulas in sorted(grade.items())
        for grupo, hora, formato in sorted(aulas, key=lambda aula: (aula[1], aula[0]))
    ]


class GradeSite(Base):
    __tablename__ = "grade_site"

    id = Column(Integer, primary_key=True)
    versao = Column(Integer, nullable=False)
    horarios = Column(JSON, nullable=False)


def grade_de_horarios(horarios):
    grade = {}
    for item in horarios:
        grade.setdefault(item["dia"], []).append((item["grupo"], item["hora"], item["formato"]))
    return grade


def carregar_grade(db):
    registro = db.get(GradeSite, 1)
    return grade_de_horarios(registro.horarios) if registro is not None else GRADE
