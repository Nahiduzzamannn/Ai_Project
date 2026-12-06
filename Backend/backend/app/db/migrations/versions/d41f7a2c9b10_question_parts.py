"""Sub-questions of a creative question (CQ).

Revision ID: d41f7a2c9b10
Revises: c2e184a9917a
"""

from alembic import op
import sqlalchemy as sa

revision = "d41f7a2c9b10"
down_revision = "c2e184a9917a"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("questions", sa.Column("parts", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("questions", "parts")
