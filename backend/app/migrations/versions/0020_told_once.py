"""Told about a job once.

Job postings get matched_at: when a check first found the job on the list that Discover opens with. A notification names the ones
that weren't on it before (services/notify.py). What's on the list by now is noted when the next check starts.

Revision ID: 0020
Revises: 0019
Create Date: 2027-01-02 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0020'
down_revision: str | None = '0019'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('matched_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('matched_at')
