"""Closed jobs: when each posting was last listed, and when it was taken down.

Job postings get seen_at, missed, gone, checked_at, closed_at and closed_by (services/closing.py) and, for jobs
from alert emails, the same job on the company's own site (twin_source, twin_url). Nothing needs filling in: existing postings start
as open, and the next check fills in when each was last listed.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: str | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('seen_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('missed', sa.SmallInteger(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('gone', sa.SmallInteger(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('checked_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('closed_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('closed_by', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('twin_source', sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column('twin_url', sa.String(length=1000), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('twin_url')
        batch_op.drop_column('twin_source')
        batch_op.drop_column('closed_by')
        batch_op.drop_column('closed_at')
        batch_op.drop_column('checked_at')
        batch_op.drop_column('gone')
        batch_op.drop_column('missed')
        batch_op.drop_column('seen_at')
