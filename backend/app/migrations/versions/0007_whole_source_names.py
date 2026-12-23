"""Job sources keep their whole name.

A Workday site's name can be long ("workday:rockwellautomation.wd1/External-Rockwell-Automation-Early-Careers"), and the
two columns held 60 characters. They hold 300 now, and names that were cut get their end back from the job's link, which
has the site's name in its path.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-23 14:00:00
"""

from collections.abc import Sequence
from urllib.parse import urlsplit

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD, NEW = 60, 300
jobs = sa.table('job_postings', sa.column('id', sa.Integer), *(sa.column(c, sa.String) for c in ('source', 'url', 'twin_source', 'twin_url')))


def _resize(old: int, new: int) -> None:
    with op.batch_alter_table('job_postings', schema=None) as batch_op:
        batch_op.alter_column('source', existing_type=sa.String(old), type_=sa.String(new), existing_nullable=False)
        batch_op.alter_column('twin_source', existing_type=sa.String(old), type_=sa.String(new), existing_nullable=True)


def _whole(source: str, url: str | None) -> str:
    """The name with its end back: what's left after its last "/" starts one part of the link's path."""
    host, slash, cut = source.rpartition('/')
    return next((host + slash + part for part in urlsplit(url or '').path.split('/') if slash and part.startswith(cut)), source)


def upgrade() -> None:
    _resize(OLD, NEW)
    db = op.get_bind()
    for name, link in ((jobs.c.source, jobs.c.url), (jobs.c.twin_source, jobs.c.twin_url)):
        for job, source, url in db.execute(sa.select(jobs.c.id, name, link).where(sa.func.length(name) == OLD)).all():
            db.execute(sa.update(jobs).where(jobs.c.id == job).values({name: _whole(source, url)}))


def downgrade() -> None:
    db = op.get_bind()
    for name in (jobs.c.source, jobs.c.twin_source):
        db.execute(sa.update(jobs).where(sa.func.length(name) > OLD).values({name: sa.func.substr(name, 1, OLD)}))
    _resize(NEW, OLD)
