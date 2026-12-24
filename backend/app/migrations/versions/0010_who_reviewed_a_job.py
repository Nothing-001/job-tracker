"""Who reviewed a job.

Job postings get ai_by, the AI provider that gave the review, so that Claude can look again at what a free backup scored
while it was away. The reviews made before this don't say, and stay as they are.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-24 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('ai_by', sa.String(length=20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('ai_by')
