"""account, ruoli e profilo

Revision ID: b4e5f6a7c8d9
Revises: c7d1e9f2a3b4
Create Date: 2026-11-28 19:00:00.000000

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "b4e5f6a7c8d9"
down_revision = "c7d1e9f2a3b4"
branch_labels = None
depends_on = None


def upgrade():
    # Gli account preesistenti restano attivi e con profilo vuoto.
    # I server_default restano nello schema: SQLite non permette di aggiungere
    # colonne NOT NULL senza un valore predefinito costante.
    op.add_column(
        "users", sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true())
    )
    op.add_column(
        "users",
        sa.Column(
            "display_name", sa.String(length=80), nullable=False, server_default=""
        ),
    )
    op.add_column(
        "users", sa.Column("bio", sa.Text(), nullable=False, server_default="")
    )


def downgrade():
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("bio")
        batch_op.drop_column("display_name")
        batch_op.drop_column("active")
