"""What only a job site says isn't what the posting states.

Google for Jobs and other sites have a salary field for each ad. The site that lists the job filled it in, and can have guessed:
jobleads.com had 6 to 9 lakhs for a campus hire at Qualcomm, whose text names no pay. Until 1 January 2027 that counted as stated by
the posting, so such a job scored low for whoever wants more. The jobs stored before get what a new one gets (postings.pay_of): the
figure stays where the link leads to the company's own site or the text bears it out. Else it's what the text says, or that site's
word. What a check kept of such a job for the estimates (stated_pay) follows, or the job would count twice.

Revision ID: 0017
Revises: 0016
Create Date: 2027-01-01 00:30:00
"""

import re
from collections.abc import Sequence
from urllib.parse import urlsplit

import sqlalchemy as sa
from alembic import op

revision: str = '0017'
down_revision: str | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WITH_A_FIELD = ('serpapi', 'jsearch', 'adzuna', 'jooble', 'himalayas', 'remoteok', 'jobicy')
postings = sa.table('job_postings', sa.column('id', sa.Integer), sa.column('user_id', sa.Integer), sa.column('dedupe_key', sa.String),
                    sa.column('source', sa.String), sa.column('url', sa.String), sa.column('company', sa.String),
                    sa.column('description', sa.Text), sa.column('pay', sa.JSON(none_as_null=True)))
kept = sa.table('stated_pay', sa.column('user_id', sa.Integer), sa.column('key', sa.String), sa.column('pay', sa.JSON))


def _bare(text: str | None) -> str:
    return re.sub(r'[^0-9a-z]', '', (text or '').lower())


def upgrade() -> None:
    from app.services.pay import Pay, bears_out, parse_pay

    db = op.get_bind()
    for job in db.execute(sa.select(postings).where(postings.c.source.in_(WITH_A_FIELD), postings.c.pay.is_not(None))).all():
        pay, site, company = job.pay or {}, (urlsplit(job.url or '').hostname or '').removeprefix('www.'), _bare(job.company)
        if (pay.get('source'), pay.get('confidence')) != ('posting', 'high') or not site or (len(company) > 3 and company in _bare(site)):
            continue
        said = parse_pay(job.description)
        if bears_out(said, Pay(**pay)):
            continue
        note = re.sub(r'^Stated in the (?:posting|ad)(?: \([^)]*\))?', f'Stated on {site}', pay['note'])
        now = said.as_dict() if said else pay | {'source': 'listing', 'confidence': 'medium', 'note': note}
        db.execute(postings.update().where(postings.c.id == job.id).values(pay=now))
        db.execute(kept.update().where(kept.c.user_id == job.user_id, kept.c.key == job.dedupe_key).values(pay=now))


def downgrade() -> None:
    pass  # the older version knows this kind of pay, too
