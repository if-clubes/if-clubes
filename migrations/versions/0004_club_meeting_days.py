"""Store recurring meeting days for each club."""

import sqlalchemy as sa
from alembic import op


revision = "0004_club_meeting_days"
down_revision = "0003_managed_club_categories"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "clubes",
        sa.Column("dias_reuniao", sa.String(64), nullable=False, server_default=""),
    )


def downgrade():
    op.drop_column("clubes", "dias_reuniao")
