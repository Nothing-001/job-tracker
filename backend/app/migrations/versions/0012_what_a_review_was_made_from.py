"""What a review was made from.

Job postings get ai_basis, a fingerprint of the resume and the search the AI was told about when it reviewed the job, so that a
change of either gets the best jobs reviewed again. Reviews made before have none, so they're made again too: until now the AI
read the oldest resume first and only part of the newest (matching.resume_text_for).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-26 08:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('ai_basis', sa.String(length=12), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('ai_basis')
