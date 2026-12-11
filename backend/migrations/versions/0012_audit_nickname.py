"""Capture the operator's nickname when writing an audit event."""
from alembic import op

revision = "0012_audit_nickname"
down_revision = "0011_merge_executive"


def upgrade():
    op.execute("ALTER TABLE iam_operation_log ADD COLUMN actor_nickname text")


def downgrade():
    op.execute("ALTER TABLE iam_operation_log DROP COLUMN actor_nickname")
