"""Matching: your ratings, meaning scores and your own ranking.

Job postings get your Good/Maybe/No rating, how close their meaning is to your resume, and the score from the
ranking you chose; user settings keep the ranking's state (services/ranking.py). Nothing needs filling in:
an empty rank_score means the keyword score.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11 04:31:32
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('label', sa.SmallInteger(), nullable=True))
        batch_op.add_column(sa.Column('labeled_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('semantic_sim', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('rank_score', sa.Float(), nullable=True))

    with op.batch_alter_table('user_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('ranking', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('user_settings', schema=None) as batch_op:
        batch_op.drop_column('ranking')

    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('rank_score')
        batch_op.drop_column('semantic_sim')
        batch_op.drop_column('labeled_at')
        batch_op.drop_column('label')
