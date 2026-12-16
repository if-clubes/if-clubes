"""Add image storage to clubs and posts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import LONGBLOB


revision = "0002_club_and_post_images"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def image_type():
    return sa.LargeBinary().with_variant(LONGBLOB(), "mysql")


def upgrade():
    op.add_column("clubes", sa.Column("imagem_dados", image_type(), nullable=True))
    op.add_column("clubes", sa.Column("imagem_mimetype", sa.String(32), nullable=True))
    op.add_column("publicacoes", sa.Column("imagem_dados", image_type(), nullable=True))
    op.add_column("publicacoes", sa.Column("imagem_mimetype", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("publicacoes", "imagem_mimetype")
    op.drop_column("publicacoes", "imagem_dados")
    op.drop_column("clubes", "imagem_mimetype")
    op.drop_column("clubes", "imagem_dados")
