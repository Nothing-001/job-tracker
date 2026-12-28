"""One card for a job, however many sites list it.

Job postings get same_as: for another listing of a job that has a card already, the card's id (services/same.py). taken: what
that card has from its other listings. And dismissed_at: what's found of a job after you dismissed it stays away, and what stood
beside it stays; for the ones dismissed before, that's now. The next check puts the listings together.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-28 08:00:00
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('same_as', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('taken', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('dismissed_at', sa.DateTime(), nullable=True))
    postings = sa.table('job_postings', sa.column('status', sa.String()), sa.column('dismissed_at', sa.DateTime()))
    op.execute(postings.update().where(postings.c.status == 'dismissed').values(dismissed_at=datetime.now(UTC).replace(tzinfo=None)))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('dismissed_at')
        batch_op.drop_column('taken')
        batch_op.drop_column('same_as')
