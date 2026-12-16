"""Create a reusable, normalized list of club categories."""

import unicodedata

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import INTEGER


revision = "0003_managed_club_categories"
down_revision = "0002_club_and_post_images"
branch_labels = None
depends_on = None

DEFAULT_CATEGORIES = ("Esporte", "Dança", "Musical")


def normalize_category(name):
    decomposed = unicodedata.normalize("NFKD", name).casefold()
    without_accents = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return " ".join(without_accents.split())


def id_type():
    return sa.Integer().with_variant(INTEGER(unsigned=True), "mysql")


def upgrade():
    op.create_table(
        "categorias",
        sa.Column("id", id_type(), autoincrement=True, nullable=False),
        sa.Column("nome", sa.String(80), nullable=False),
        sa.Column("nome_normalizado", sa.String(320), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nome_normalizado", name="uq_categorias_nome_normalizado"),
    )

    connection = op.get_bind()
    existing_rows = connection.execute(
        sa.text("SELECT id, categoria FROM clubes ORDER BY id")
    ).fetchall()
    canonical_by_key = {
        normalize_category(name): name for name in DEFAULT_CATEGORIES
    }

    legacy_names = sorted(
        {" ".join((row.categoria or "").split()) for row in existing_rows},
        key=lambda name: (normalize_category(name), name.casefold(), name),
    )
    for name in legacy_names:
        normalized_name = normalize_category(name)
        if normalized_name:
            canonical_by_key.setdefault(normalized_name, name)
        else:
            canonical_by_key.setdefault("sem categoria", "Sem categoria")

    for row in existing_rows:
        display_name = " ".join((row.categoria or "").split())
        normalized_name = normalize_category(display_name) or "sem categoria"
        canonical_name = canonical_by_key[normalized_name]
        connection.execute(
            sa.text("UPDATE clubes SET categoria = :categoria WHERE id = :id"),
            {"categoria": canonical_name, "id": row.id},
        )

    categories = sorted(set(canonical_by_key.values()), key=lambda name: (name.casefold(), name))
    op.bulk_insert(
        sa.table(
            "categorias",
            sa.column("nome", sa.String(80)),
            sa.column("nome_normalizado", sa.String(320)),
        ),
        [
            {"nome": name, "nome_normalizado": normalize_category(name)}
            for name in categories
        ],
    )


def downgrade():
    op.drop_table("categorias")
