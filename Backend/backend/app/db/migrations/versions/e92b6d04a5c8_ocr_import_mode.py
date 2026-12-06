"""Which kind of paper a scan is, so the worker picks the matching prompt.

Revision ID: e92b6d04a5c8
Revises: d41f7a2c9b10
"""

from alembic import op
import sqlalchemy as sa

revision = "e92b6d04a5c8"
down_revision = "d41f7a2c9b10"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ocr_imports", sa.Column("mode", sa.String(10), nullable=False, server_default="general"))


def downgrade():
    op.drop_column("ocr_imports", "mode")
