"""When a page that only lists a job was read.

Job postings get page_read_at: a check reads such a page once, for the way to the company's own posting (services/originals.py).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-28 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0014'
down_revision: str | None = '0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('page_read_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('page_read_at')
