from typing import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_finding_clarification_question"
down_revision: str | None = "0002_workspace_records"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("findings", sa.Column("clarification_question", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("findings", "clarification_question")