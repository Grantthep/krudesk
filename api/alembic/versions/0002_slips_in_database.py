"""Store slip images in the database instead of on local disk.

Free hosts wipe the disk on every restart. In the table, slips are also covered by
the same row-level security and backups as everything else.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable: slips uploaded before this migration have no image here and read as 404.
    op.execute("ALTER TABLE payment_slips ADD COLUMN image bytea, DROP COLUMN file_path")


def downgrade() -> None:
    op.execute(
        "ALTER TABLE payment_slips DROP COLUMN image, ADD COLUMN file_path text NOT NULL DEFAULT ''"
    )
