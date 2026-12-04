"""Hide deleted employee accounts while retaining business and audit references."""
from alembic import op

revision = "0017_employee_deletion"
down_revision = "0016_payment_workbook_labels"


def upgrade():
    op.execute("""
        ALTER TABLE iam_user ADD COLUMN deleted_at timestamptz,
            ADD CONSTRAINT deleted_employee_disabled CHECK (deleted_at IS NULL OR NOT enabled);
        INSERT INTO iam_menu(parent_id,name,kind,permission,visible)
        SELECT id,'删除用户',3,'system:user:delete',false FROM iam_menu WHERE permission='system:user:query';
        INSERT INTO iam_role_menu SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
        WHERE r.code='manager' AND m.permission='system:user:delete';
    """)


def downgrade():
    op.execute("""
        DELETE FROM iam_role_menu WHERE menu_id IN (SELECT id FROM iam_menu WHERE permission='system:user:delete');
        DELETE FROM iam_menu WHERE permission='system:user:delete';
        ALTER TABLE iam_user DROP CONSTRAINT deleted_employee_disabled, DROP COLUMN deleted_at;
    """)
