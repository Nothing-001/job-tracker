"""Source registry and cross-source tracking.

A new table, source_stats, keeps how each source has fared across checks (last success, failures, recent error
rate). Job postings get also_on (the other sources that list the same job) and repost_of (the earlier, closed
posting of a job put up again). Nothing needs filling in: the next check starts the counts.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-20 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'source_stats',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(length=400), nullable=False),
        sa.Column('checks', sa.Integer(), nullable=False),
        sa.Column('failures', sa.Integer(), nullable=False),
        sa.Column('recent', sa.JSON(), nullable=False),
        sa.Column('last_ok_at', sa.DateTime(), nullable=True),
        sa.Column('last_error', sa.String(length=500), nullable=True),
        sa.Column('last_error_at', sa.DateTime(), nullable=True),
        sa.Column('last_fetched', sa.Integer(), nullable=False),
        sa.Column('last_kept', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'source', name='uq_source_stat_user_source'),
    )
    with op.batch_alter_table('source_stats', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_source_stats_user_id'), ['user_id'], unique=False)
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('also_on', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('repost_of', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('repost_of')
        batch_op.drop_column('also_on')
    with op.batch_alter_table('source_stats', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_source_stats_user_id'))
    op.drop_table('source_stats')
