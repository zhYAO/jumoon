"""Require exactly one role per account at transaction commit."""
from alembic import op

revision = "0005_required_employee_role"
down_revision = "0004_employee_create"


def upgrade():
    # 0004 makes user_id unique. The reverse FK also prevents removing the last
    # role while allowing account and role assignment in the same transaction.
    op.create_foreign_key(
        "iam_employee_requires_role", "iam_user", "iam_user_role", ["id"], ["user_id"],
        deferrable=True, initially="DEFERRED",
    )


def downgrade():
    op.drop_constraint("iam_employee_requires_role", "iam_user", type_="foreignkey")
