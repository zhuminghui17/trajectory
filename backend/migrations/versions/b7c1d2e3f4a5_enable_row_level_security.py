"""Enable row level security on every table.

Hosted Postgres such as Supabase exposes the public schema through an auto-generated REST API.
With RLS on and no policies, that API can read or write nothing. The backend connects as the
table owner, which RLS does not restrict, so the app is unaffected. Plain Postgres (Railway,
local) ignores RLS for the owner too.

Revision ID: b7c1d2e3f4a5
Revises: a40b214399fe
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b7c1d2e3f4a5"
down_revision: str | None = "a40b214399fe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("challenges", "experiments", "agent_runs", "navigation_events", "page_embeddings", "analysis_results")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
