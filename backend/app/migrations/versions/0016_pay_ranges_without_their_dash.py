"""Pay ranges that had lost their dash.

Ads found through Google can say "Salary: 5L7L a year". Until 31 Dec 2026 that was read as 7 lakhs, stated by the job. The reader
puts the dash back now (services/pay.py); the jobs stored before get their whole range here, and so does the figure that a check kept
of each for the estimates (stated_pay).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-31 20:30:00
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0016'
down_revision: str | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

postings = sa.table('job_postings', sa.column('id', sa.Integer), sa.column('user_id', sa.Integer), sa.column('dedupe_key', sa.String),
                    sa.column('description', sa.Text), sa.column('pay', sa.JSON(none_as_null=True)))
kept = sa.table('stated_pay', sa.column('user_id', sa.Integer), sa.column('key', sa.String), sa.column('pay', sa.JSON))


def upgrade() -> None:
    db = op.get_bind()
    for job in db.execute(sa.select(postings).where(postings.c.pay.is_not(None), postings.c.description.like('%L a year%'))).all():
        top = re.fullmatch(r'Stated in the posting: “(\d+(?:\.\d+)?)L a year”', (job.pay or {}).get('note') or '')
        low = top and re.search(rf'(?<![\w.,])(\d+(?:\.\d+)?)L{re.escape(top[1])}L a year', job.description)
        if not top or not low or float(low[1]) >= float(top[1]):
            continue
        whole = job.pay | {'min': round(float(low[1]) * 100_000), 'note': f'Stated in the posting: “{low[1]}L - {top[1]}L”'}
        db.execute(postings.update().where(postings.c.id == job.id).values(pay=whole))
        db.execute(kept.update().where(kept.c.user_id == job.user_id, kept.c.key == job.dedupe_key).values(pay=whole))


def downgrade() -> None:
    pass  # the ranges are right for the older version, too
