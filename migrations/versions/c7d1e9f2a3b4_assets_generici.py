"""allegati generici

Revision ID: c7d1e9f2a3b4
Revises: f6e9889b1118
Create Date: 2026-11-27 12:00:00.000000

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "c7d1e9f2a3b4"
down_revision = "f6e9889b1118"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()

    # Il vincolo "una immagine + un audio" diventa un numero qualsiasi di
    # allegati, quindi kind e il suo UNIQUE non servono più.
    with op.batch_alter_table("assets", schema=None) as batch_op:
        batch_op.add_column(sa.Column("position", sa.Integer(), nullable=True))
        batch_op.drop_constraint("uq_asset_slide_kind", type_="unique")
        batch_op.drop_column("kind")

    counters = {}
    for asset_id, slide_id in bind.execute(
        sa.text("SELECT id, slide_id FROM assets ORDER BY slide_id, id")
    ):
        counters[slide_id] = counters.get(slide_id, 0) + 1
        bind.execute(
            sa.text("UPDATE assets SET position = :position WHERE id = :id"),
            {"position": counters[slide_id], "id": asset_id},
        )

    with op.batch_alter_table("assets", schema=None) as batch_op:
        batch_op.alter_column(
            "position", existing_type=sa.Integer(), nullable=False
        )


def downgrade():
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT id, slide_id, mime FROM assets ORDER BY slide_id, id")
    ).fetchall()

    # Lo schema vecchio non rappresenta allegati arbitrari né più file dello
    # stesso tipo su una slide: in questi casi il downgrade viene rifiutato.
    seen = set()
    for asset_id, slide_id, mime in rows:
        if mime.startswith("image/"):
            kind = "image"
        elif mime.startswith("audio/"):
            kind = "audio"
        else:
            raise RuntimeError(
                "Downgrade non supportato: esistono allegati non immagine/audio."
            )
        key = (slide_id, kind)
        if key in seen:
            raise RuntimeError(
                "Downgrade non supportato: più allegati dello stesso tipo "
                "su una slide."
            )
        seen.add(key)

    with op.batch_alter_table("assets", schema=None) as batch_op:
        batch_op.add_column(sa.Column("kind", sa.String(length=16), nullable=True))

    for asset_id, slide_id, mime in rows:
        kind = "image" if mime.startswith("image/") else "audio"
        bind.execute(
            sa.text("UPDATE assets SET kind = :kind WHERE id = :id"),
            {"kind": kind, "id": asset_id},
        )

    with op.batch_alter_table("assets", schema=None) as batch_op:
        batch_op.alter_column(
            "kind", existing_type=sa.String(length=16), nullable=False
        )
        batch_op.create_unique_constraint(
            "uq_asset_slide_kind", ["slide_id", "kind"]
        )
        batch_op.drop_column("position")
