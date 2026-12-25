"""Reviews made from a long job's opening are made again.

Until 25 Dec 2026 the AI read the opening of a long job and the section under a heading like "Requirements". Where the app
knew no such heading, it judged the job by the opening alone: three in ten open jobs, and four in ten of those at 50 or more.
Reviews of long jobs that came out at 35 or more are marked, so that Claude looks at them again, best score first, as it does
at a free backup's (matching.review_candidates). Lower ones didn't come near 50 when they were tried again.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-25 15:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE job_postings SET ai_by = 'opening' WHERE ai_score >= 35 AND length(description) > 3200")


def downgrade() -> None:
    op.execute("UPDATE job_postings SET ai_by = NULL WHERE ai_by = 'opening'")
