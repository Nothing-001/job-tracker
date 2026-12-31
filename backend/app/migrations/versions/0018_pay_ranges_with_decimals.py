"""Pay ranges with decimals that had stopped at their first figure.

"Compensation: 10,051.00 - 15,567.00 per month", without a currency, was read as 10,051 until 1 January 2027. The reader takes the
whole range now (services/pay.py). The jobs stored before get it here, and so does the figure that a check kept of each for the
estimates (stated_pay).

Revision ID: 0018
Revises: 0017
Create Date: 2027-01-01 01:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0018'
down_revision: str | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

postings = sa.table('job_postings', sa.column('id', sa.Integer), sa.column('user_id', sa.Integer), sa.column('dedupe_key', sa.String),
                    sa.column('description', sa.Text), sa.column('pay', sa.JSON(none_as_null=True)))
kept = sa.table('stated_pay', sa.column('user_id', sa.Integer), sa.column('key', sa.String), sa.column('pay', sa.JSON))


def upgrade() -> None:
    from app.services.pay import parse_pay

    db = op.get_bind()
    for job in db.execute(sa.select(postings).where(postings.c.pay.is_not(None), postings.c.description.is_not(None))).all():
        was, now = job.pay or {}, parse_pay(job.description)
        if was.get('source') != 'posting' or not now or now.max is None or now.max <= (was['max'] or 0):
            continue
        if (now.min, now.currency, now.period) != (was['min'], was['currency'], was['period']):
            continue  # another figure, and not the rest of this one
        db.execute(postings.update().where(postings.c.id == job.id).values(pay=now.as_dict()))
        db.execute(kept.update().where(kept.c.user_id == job.user_id, kept.c.key == job.dedupe_key).values(pay=now.as_dict()))


def downgrade() -> None:
    pass  # the ranges are right for the older version, too
