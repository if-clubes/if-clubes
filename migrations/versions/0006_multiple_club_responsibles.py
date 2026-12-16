"""Allow multiple responsible users per club."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import INTEGER


revision = "0006_multiple_club_responsibles"
down_revision = "0005_independent_org_events"
branch_labels = None
depends_on = None


def id_type():
    return sa.Integer().with_variant(INTEGER(unsigned=True), "mysql")


def upgrade():
    op.create_table(
        "responsaveis_clubes",
        sa.Column("usuario_id", id_type(), nullable=False),
        sa.Column("clube_id", id_type(), nullable=False),
        sa.PrimaryKeyConstraint("usuario_id", "clube_id"),
        sa.ForeignKeyConstraint(
            ["usuario_id"],
            ["usuarios.id"],
            name="fk_responsaveis_clubes_usuario",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["clube_id"],
            ["clubes.id"],
            name="fk_responsaveis_clubes_clube",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "idx_responsaveis_clubes_clube",
        "responsaveis_clubes",
        ["clube_id"],
    )
    op.execute(
        sa.text(
            "INSERT INTO responsaveis_clubes (usuario_id, clube_id) "
            "SELECT responsavel_id, id FROM clubes"
        )
    )


def downgrade():
    op.drop_index(
        "idx_responsaveis_clubes_clube",
        table_name="responsaveis_clubes",
    )
    op.drop_table("responsaveis_clubes")
