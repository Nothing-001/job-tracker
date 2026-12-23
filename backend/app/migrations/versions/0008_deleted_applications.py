"""A job whose application was deleted goes back to New.

It kept the status "added" with no application behind it: Discover showed it under In pipeline, where it could only be added
again. Deleting an application now sends its job back (postings.take_off_board); this does it for the ones deleted before.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-24 02:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0008'
down_revision: str | None = '0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE job_postings SET status = 'new' WHERE status = 'added' AND application_id IS NULL")


def downgrade() -> None:
    pass  # which ones they were isn't kept, and the version before works with them as they are now
