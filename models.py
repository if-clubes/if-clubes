from sqlalchemy import Enum, ForeignKey, Index, Integer, LargeBinary, String, UniqueConstraint, func
from sqlalchemy.dialects.mysql import INTEGER, LONGBLOB

from extensions import db


def id_type():
    return Integer().with_variant(INTEGER(unsigned=True), "mysql")


class Usuario(db.Model):
    __tablename__ = "usuarios"
    __table_args__ = (UniqueConstraint("email", name="uq_usuarios_email"),)

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    nome = db.Column(String(120), nullable=False)
    email = db.Column(String(254), nullable=False)
    senha_hash = db.Column(String(255), nullable=False)
    tipo = db.Column(
        Enum("aluno", "responsavel", "administrador", name="tipo_usuario"),
        nullable=False,
        default="aluno",
        server_default="aluno",
    )
    criado_em = db.Column(db.DateTime, nullable=False, server_default=func.current_timestamp())


class Categoria(db.Model):
    __tablename__ = "categorias"
    __table_args__ = (
        UniqueConstraint("nome_normalizado", name="uq_categorias_nome_normalizado"),
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    nome = db.Column(String(80), nullable=False)
    nome_normalizado = db.Column(String(320), nullable=False)


class Clube(db.Model):
    __tablename__ = "clubes"
    __table_args__ = (Index("idx_clubes_nome", "nome"), Index("idx_clubes_categoria", "categoria"))

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    nome = db.Column(String(120), nullable=False)
    descricao = db.Column(db.Text, nullable=False)
    categoria = db.Column(String(80), nullable=False)
    local = db.Column(String(180), nullable=False)
    horarios = db.Column(String(180), nullable=False)
    horario_fim = db.Column(String(5))
    dias_reuniao = db.Column(String(64), nullable=False, default="", server_default="")
    imagem_dados = db.Column(LargeBinary().with_variant(LONGBLOB(), "mysql"))
    imagem_mimetype = db.Column(String(32))
    responsavel_id = db.Column(
        id_type(),
        ForeignKey("usuarios.id", ondelete="CASCADE", name="fk_clubes_responsavel"),
        nullable=False,
    )
    criado_em = db.Column(db.DateTime, nullable=False, server_default=func.current_timestamp())


class ResponsavelClube(db.Model):
    __tablename__ = "responsaveis_clubes"
    __table_args__ = (Index("idx_responsaveis_clubes_clube", "clube_id"),)

    usuario_id = db.Column(
        id_type(),
        ForeignKey("usuarios.id", ondelete="CASCADE", name="fk_responsaveis_clubes_usuario"),
        primary_key=True,
    )
    clube_id = db.Column(
        id_type(),
        ForeignKey("clubes.id", ondelete="CASCADE", name="fk_responsaveis_clubes_clube"),
        primary_key=True,
    )


class MembroClube(db.Model):
    __tablename__ = "membros_clubes"
    __table_args__ = (Index("idx_membros_clubes_clube", "clube_id"),)

    usuario_id = db.Column(
        id_type(),
        ForeignKey("usuarios.id", ondelete="CASCADE", name="fk_membros_clubes_usuario"),
        primary_key=True,
    )
    clube_id = db.Column(
        id_type(),
        ForeignKey("clubes.id", ondelete="CASCADE", name="fk_membros_clubes_clube"),
        primary_key=True,
    )
    criado_em = db.Column(db.DateTime, nullable=False, server_default=func.current_timestamp())


class Evento(db.Model):
    __tablename__ = "eventos"
    __table_args__ = (
        Index("idx_eventos_data_hora", "data_hora"),
        Index("idx_eventos_clube", "clube_id"),
    )

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    nome = db.Column(String(120), nullable=False)
    descricao = db.Column(db.Text, nullable=False)
    data_hora = db.Column(db.DateTime, nullable=False)
    data_hora_fim = db.Column(db.DateTime)
    local = db.Column(String(180), nullable=False)
    organizacao = db.Column(String(180))
    responsavel_id = db.Column(
        id_type(),
        ForeignKey("usuarios.id", ondelete="CASCADE", name="fk_eventos_responsavel"),
        nullable=False,
    )
    clube_id = db.Column(
        id_type(), ForeignKey("clubes.id", ondelete="CASCADE", name="fk_eventos_clube"), nullable=True
    )
    criado_em = db.Column(db.DateTime, nullable=False, server_default=func.current_timestamp())


class PresencaEvento(db.Model):
    __tablename__ = "presencas_eventos"
    __table_args__ = (Index("idx_presencas_eventos_evento", "evento_id"),)

    usuario_id = db.Column(
        id_type(),
        ForeignKey("usuarios.id", ondelete="CASCADE", name="fk_presencas_eventos_usuario"),
        primary_key=True,
    )
    evento_id = db.Column(
        id_type(),
        ForeignKey("eventos.id", ondelete="CASCADE", name="fk_presencas_eventos_evento"),
        primary_key=True,
    )
    confirmado_em = db.Column(db.DateTime, nullable=False, server_default=func.current_timestamp())


class Publicacao(db.Model):
    __tablename__ = "publicacoes"
    __table_args__ = (Index("idx_publicacoes_clube", "clube_id"),)

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    conteudo = db.Column(db.Text, nullable=False)
    autor_id = db.Column(
        id_type(), ForeignKey("usuarios.id", ondelete="CASCADE", name="fk_publicacoes_autor"), nullable=False
    )
    clube_id = db.Column(
        id_type(), ForeignKey("clubes.id", ondelete="CASCADE", name="fk_publicacoes_clube"), nullable=False
    )
    imagem_dados = db.Column(LargeBinary().with_variant(LONGBLOB(), "mysql"))
    imagem_mimetype = db.Column(String(32))
    criado_em = db.Column(db.DateTime, nullable=False, server_default=func.current_timestamp())


class Comentario(db.Model):
    __tablename__ = "comentarios"
    __table_args__ = (Index("idx_comentarios_publicacao", "publicacao_id"),)

    id = db.Column(id_type(), primary_key=True, autoincrement=True)
    conteudo = db.Column(String(1500), nullable=False)
    autor_id = db.Column(
        id_type(), ForeignKey("usuarios.id", ondelete="CASCADE", name="fk_comentarios_autor"), nullable=False
    )
    publicacao_id = db.Column(
        id_type(),
        ForeignKey("publicacoes.id", ondelete="CASCADE", name="fk_comentarios_publicacao"),
        nullable=False,
    )
    criado_em = db.Column(db.DateTime, nullable=False, server_default=func.current_timestamp())