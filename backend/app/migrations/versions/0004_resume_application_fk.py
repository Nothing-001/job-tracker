"""The foreign key from resume_versions.application_id to applications, where the migrations left it out.

applications and resume_versions point at each other, so the model marks this key use_alter: created after both
tables exist. SQLite can't add a key to an existing table, so there it's written into CREATE TABLE and every
SQLite database has it. On a database that can (Postgres), op.create_table in 0001 leaves use_alter keys out and
nothing added it afterwards. This adds it where it's missing; on SQLite it does nothing.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

NAME = "fk_resume_application"


def _missing(bind) -> bool:
    keys = sa.inspect(bind).get_foreign_keys("resume_versions")
    return not any(k["constrained_columns"] == ["application_id"] for k in keys)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.supports_alter and _missing(bind):
        op.create_foreign_key(NAME, "resume_versions", "applications", ["application_id"], ["id"],
                              ondelete="SET NULL")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.supports_alter and not _missing(bind):
        op.drop_constraint(NAME, "resume_versions", type_="foreignkey")
