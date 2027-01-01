"""Pay that was read wrongly from what a posting says.

Until 2 January 2027 a job in New York and Bengaluru showed what it pays in New York, an equity grant or the sum of an insurance passed
for the pay, "$6-to- $65 per hour" was $65, and "1.8 lakh per month" a year's pay. The reader knows better now (services/pay.py). The
jobs stored before are read again here if the figure is from their text, or there's none or only an estimate. One that states no pay after
all gets an estimate from the next check. What a check kept of such a job for the estimates (stated_pay) follows.

Revision ID: 0019
Revises: 0018
Create Date: 2027-01-02 05:30:00
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0019'
down_revision: str | None = '0018'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

postings = sa.table('job_postings', sa.column('id', sa.Integer), sa.column('user_id', sa.Integer), sa.column('dedupe_key', sa.String),
                    sa.column('location', sa.String), sa.column('description', sa.Text), sa.column('pay', sa.JSON(none_as_null=True)))
kept = sa.table('stated_pay', sa.column('id', sa.Integer), sa.column('user_id', sa.Integer), sa.column('key', sa.String),
                sa.column('pay', sa.JSON))


def upgrade() -> None:
    from app.services.fit import remote_open_to_india
    from app.services.pay import parse_pay

    db = op.get_bind()
    for job in db.execute(sa.select(postings).where(postings.c.description.is_not(None))).all():
        was = job.pay or {}
        figure = re.search('“(.+)”', was.get('note') or '', re.S)
        read = was.get('source') == 'posting' and figure and figure[1] in job.description.replace('\u00a0', ' ')
        if not read and was.get('source', 'ai') != 'ai':
            continue  # what you typed, or from a salary field
        now = parse_pay(job.description, in_india=remote_open_to_india(job.location or ''))
        if (now and now.as_dict() | {'note': was.get('note')} == was) or not (now or read):
            continue  # the same figure, or still none
        db.execute(postings.update().where(postings.c.id == job.id).values(pay=now and now.as_dict()))
        for row in db.execute(sa.select(kept).where(kept.c.user_id == job.user_id, kept.c.key == job.dedupe_key)).all():
            if row.pay == was and now and now.currency == 'INR':
                db.execute(kept.update().where(kept.c.id == row.id).values(pay=now.as_dict()))
            elif row.pay == was:
                db.execute(kept.delete().where(kept.c.id == row.id))


def downgrade() -> None:
    pass  # what's read now is right for the older version, too
