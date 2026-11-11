"""Create the IF Clubes schema."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import INTEGER


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

metadata = sa.MetaData()


def id_type():
    return sa.Integer().with_variant(INTEGER(unsigned=True), "mysql")


usuarios = sa.Table(
    "usuarios",
    metadata,
    sa.Column("id", id_type(), primary_key=True, autoincrement=True),
    sa.Column("nome", sa.String(120), nullable=False),
    sa.Column("email", sa.String(254), nullable=False),
    sa.Column("senha_hash", sa.String(255), nullable=False),
    sa.Column(
        "tipo",
        sa.Enum("aluno", "responsavel", "administrador", name="tipo_usuario"),
        nullable=False,
        server_default=sa.text("'aluno'"),
    ),
    sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    sa.PrimaryKeyConstraint("id"),
    sa.UniqueConstraint("email", name="uq_usuarios_email"),
)

clubes = sa.Table(
    "clubes",
    metadata,
    sa.Column("id", id_type(), primary_key=True, autoincrement=True),
    sa.Column("nome", sa.String(120), nullable=False),
    sa.Column("descricao", sa.Text(), nullable=False),
    sa.Column("categoria", sa.String(80), nullable=False),
    sa.Column("local", sa.String(180), nullable=False),
    sa.Column("horarios", sa.String(180), nullable=False),
    sa.Column("responsavel_id", id_type(), nullable=False),
    sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    sa.ForeignKeyConstraint(
        ["responsavel_id"],
        ["usuarios.id"],
        name="fk_clubes_responsavel",
        ondelete="CASCADE",
    ),
    sa.PrimaryKeyConstraint("id"),
)

membros_clubes = sa.Table(
    "membros_clubes",
    metadata,
    sa.Column("usuario_id", id_type(), nullable=False),
    sa.Column("clube_id", id_type(), nullable=False),
    sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    sa.ForeignKeyConstraint(
        ["usuario_id"], ["usuarios.id"], name="fk_membros_clubes_usuario", ondelete="CASCADE"
    ),
    sa.ForeignKeyConstraint(
        ["clube_id"], ["clubes.id"], name="fk_membros_clubes_clube", ondelete="CASCADE"
    ),
    sa.PrimaryKeyConstraint("usuario_id", "clube_id"),
)

eventos = sa.Table(
    "eventos",
    metadata,
    sa.Column("id", id_type(), primary_key=True, autoincrement=True),
    sa.Column("nome", sa.String(120), nullable=False),
    sa.Column("descricao", sa.Text(), nullable=False),
    sa.Column("data_hora", sa.DateTime(), nullable=False),
    sa.Column("local", sa.String(180), nullable=False),
    sa.Column("clube_id", id_type(), nullable=False),
    sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    sa.ForeignKeyConstraint(
        ["clube_id"], ["clubes.id"], name="fk_eventos_clube", ondelete="CASCADE"
    ),
    sa.PrimaryKeyConstraint("id"),
)

presencas_eventos = sa.Table(
    "presencas_eventos",
    metadata,
    sa.Column("usuario_id", id_type(), nullable=False),
    sa.Column("evento_id", id_type(), nullable=False),
    sa.Column("confirmado_em", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    sa.ForeignKeyConstraint(
        ["usuario_id"], ["usuarios.id"], name="fk_presencas_eventos_usuario", ondelete="CASCADE"
    ),
    sa.ForeignKeyConstraint(
        ["evento_id"], ["eventos.id"], name="fk_presencas_eventos_evento", ondelete="CASCADE"
    ),
    sa.PrimaryKeyConstraint("usuario_id", "evento_id"),
)

publicacoes = sa.Table(
    "publicacoes",
    metadata,
    sa.Column("id", id_type(), primary_key=True, autoincrement=True),
    sa.Column("conteudo", sa.Text(), nullable=False),
    sa.Column("autor_id", id_type(), nullable=False),
    sa.Column("clube_id", id_type(), nullable=False),
    sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    sa.ForeignKeyConstraint(
        ["autor_id"], ["usuarios.id"], name="fk_publicacoes_autor", ondelete="CASCADE"
    ),
    sa.ForeignKeyConstraint(
        ["clube_id"], ["clubes.id"], name="fk_publicacoes_clube", ondelete="CASCADE"
    ),
    sa.PrimaryKeyConstraint("id"),
)

comentarios = sa.Table(
    "comentarios",
    metadata,
    sa.Column("id", id_type(), primary_key=True, autoincrement=True),
    sa.Column("conteudo", sa.String(1500), nullable=False),
    sa.Column("autor_id", id_type(), nullable=False),
    sa.Column("publicacao_id", id_type(), nullable=False),
    sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    sa.ForeignKeyConstraint(
        ["autor_id"], ["usuarios.id"], name="fk_comentarios_autor", ondelete="CASCADE"
    ),
    sa.ForeignKeyConstraint(
        ["publicacao_id"], ["publicacoes.id"], name="fk_comentarios_publicacao", ondelete="CASCADE"
    ),
    sa.PrimaryKeyConstraint("id"),
)

sa.Index("idx_clubes_nome", clubes.c.nome)
sa.Index("idx_clubes_categoria", clubes.c.categoria)
sa.Index("idx_membros_clubes_clube", membros_clubes.c.clube_id)
sa.Index("idx_eventos_data_hora", eventos.c.data_hora)
sa.Index("idx_eventos_clube", eventos.c.clube_id)
sa.Index("idx_presencas_eventos_evento", presencas_eventos.c.evento_id)
sa.Index("idx_publicacoes_clube", publicacoes.c.clube_id)
sa.Index("idx_comentarios_publicacao", comentarios.c.publicacao_id)


def upgrade():
    existing_tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table in metadata.sorted_tables:
        if table.name not in existing_tables:
            table.create(op.get_bind())


def downgrade():
    metadata.drop_all(bind=op.get_bind(), checkfirst=True)