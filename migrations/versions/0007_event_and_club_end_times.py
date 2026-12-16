"""Store club meeting and event end times."""

from datetime import datetime, timedelta

import sqlalchemy as sa
from alembic import op


revision = "0007_event_and_club_end_times"
down_revision = "0006_multiple_club_responsibles"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("clubes", sa.Column("horario_fim", sa.String(5), nullable=True))
    op.add_column("eventos", sa.Column("data_hora_fim", sa.DateTime(), nullable=True))

    connection = op.get_bind()
    clubs = sa.table(
        "clubes",
        sa.column("id", sa.Integer),
        sa.column("horarios", sa.String),
    )
    for club_id, start_time in connection.execute(
        sa.select(clubs.c.id, clubs.c.horarios)
    ):
        try:
            end_time = (
                datetime.strptime(start_time, "%H:%M") + timedelta(hours=1)
            ).strftime("%H:%M")
        except (TypeError, ValueError):
            continue
        connection.execute(
            sa.text("UPDATE clubes SET horario_fim = :end_time WHERE id = :club_id"),
            {"end_time": end_time, "club_id": club_id},
        )

    events = sa.table(
        "eventos",
        sa.column("id", sa.Integer),
        sa.column("data_hora", sa.DateTime),
    )
    for event_id, start_time in connection.execute(
        sa.select(events.c.id, events.c.data_hora)
    ):
        if isinstance(start_time, str):
            start_time = datetime.fromisoformat(start_time)
        connection.execute(
            sa.text("UPDATE eventos SET data_hora_fim = :end_time WHERE id = :event_id"),
            {"end_time": start_time + timedelta(hours=1), "event_id": event_id},
        )


def downgrade():
    op.drop_column("eventos", "data_hora_fim")
    op.drop_column("clubes", "horario_fim")
