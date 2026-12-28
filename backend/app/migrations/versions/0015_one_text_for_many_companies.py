"""One text for many companies.

Job postings get same_text: how many companies the site that lists a job shows the same text for, when it's made from a template
(services/same.py, mark_templates). The next check notes it.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-28 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0015'
down_revision: str | None = '0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('same_text', sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('same_text')
