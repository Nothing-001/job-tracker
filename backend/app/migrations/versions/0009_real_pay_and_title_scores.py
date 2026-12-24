"""Real pay from every check, and a first look at titles.

A new table, stated_pay, keeps what jobs in India say they pay, for the AI to estimate other jobs' pay from. Job postings
get title_score, what the AI makes of a job's title before reading it whole. The estimates made before this rested mostly
on the AI's memory, some of them ten times too high, so they're cleared, and the next checks make new ones.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-24 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0009'
down_revision: str | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

postings = sa.table('job_postings', sa.column('id', sa.Integer), sa.column('pay', sa.JSON(none_as_null=True)))


def upgrade() -> None:
    op.create_table(
        'stated_pay',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=400), nullable=False),
        sa.Column('company', sa.String(length=200), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('years', sa.SmallInteger(), nullable=True),
        sa.Column('pay', sa.JSON(), nullable=False),
        sa.Column('seen_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'key', name='uq_stated_pay_user_key'),
    )
    with op.batch_alter_table('stated_pay', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_stated_pay_user_id'), ['user_id'], unique=False)
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('title_score', sa.SmallInteger(), nullable=True))
    db = op.get_bind()
    guessed = [i for i, pay in db.execute(sa.select(postings.c.id, postings.c.pay).where(postings.c.pay.is_not(None)))
               if (pay or {}).get('source') == 'ai']
    for i in guessed:
        db.execute(postings.update().where(postings.c.id == i).values(pay=None))


def downgrade() -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.drop_column('title_score')
    with op.batch_alter_table('stated_pay', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_stated_pay_user_id'))
    op.drop_table('stated_pay')
