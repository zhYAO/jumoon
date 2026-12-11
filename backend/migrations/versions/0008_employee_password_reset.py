"""Grant the employee password reset operation to administrators."""
from alembic import op

revision = "0008_employee_password_reset"
down_revision = "0007_finance_paid"


def upgrade():
    op.execute("""
        INSERT INTO iam_menu(parent_id,name,kind,permission,visible)
        SELECT id,'重置密码',3,'system:user:update-password',false FROM iam_menu
        WHERE permission='system:user:query';
        INSERT INTO iam_role_menu(role_id,menu_id)
        SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
        WHERE r.code IN ('manager','executive') AND m.permission='system:user:update-password'
        ON CONFLICT DO NOTHING;
    """)


def downgrade():
    op.execute("""
        DELETE FROM iam_role_menu WHERE menu_id IN (SELECT id FROM iam_menu WHERE permission='system:user:update-password');
        DELETE FROM iam_menu WHERE permission='system:user:update-password';
    """)
