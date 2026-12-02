from typing import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_finding_impact_assumptions"
down_revision: str | None = "0004_requirement_deliverables"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("findings", sa.Column("impact", sa.Text(), nullable=True))
    op.add_column("findings", sa.Column("assumptions", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("findings", "assumptions")
    op.drop_column("findings", "impact")