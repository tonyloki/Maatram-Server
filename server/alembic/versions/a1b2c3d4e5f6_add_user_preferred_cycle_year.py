"""Add preferred_cycle_year to users for per-user global year filter persistence."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "f1a2b3c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("preferred_cycle_year", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "preferred_cycle_year")
