"""Allow events to belong to an external organization."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import INTEGER


revision = "0005_independent_organization_events"
down_revision = "0004_club_meeting_days"
branch_labels = None
depends_on = None


def id_type():
    return sa.Integer().with_variant(INTEGER(unsigned=True), "mysql")


def upgrade():
    op.add_column("eventos", sa.Column("organizacao", sa.String(180), nullable=True))
    op.add_column("eventos", sa.Column("responsavel_id", id_type(), nullable=True))
    op.execute(
        sa.text(
            "UPDATE eventos SET responsavel_id = "
            "(SELECT clubes.responsavel_id FROM clubes WHERE clubes.id = eventos.clube_id)"
        )
    )

    with op.batch_alter_table("eventos") as batch_op:
        batch_op.alter_column(
            "clube_id",
            existing_type=id_type(),
            nullable=True,
        )
        batch_op.alter_column(
            "responsavel_id",
            existing_type=id_type(),
            nullable=False,
        )
        batch_op.create_foreign_key(
            "fk_eventos_responsavel",
            "usuarios",
            ["responsavel_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade():
    with op.batch_alter_table("eventos") as batch_op:
        batch_op.drop_constraint("fk_eventos_responsavel", type_="foreignkey")
        batch_op.alter_column(
            "clube_id",
            existing_type=id_type(),
            nullable=False,
        )

    op.drop_column("eventos", "responsavel_id")
    op.drop_column("eventos", "organizacao")
