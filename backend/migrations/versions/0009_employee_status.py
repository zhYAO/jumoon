"""Allow administrators to change employee status."""
from alembic import op

revision = "0009_employee_status"
down_revision = "0008_employee_password_reset"


def upgrade():
    op.execute("""
        INSERT INTO iam_menu(parent_id,name,kind,permission,visible)
        SELECT id,'编辑用户',3,'system:user:update',false FROM iam_menu WHERE permission='system:user:query';
        INSERT INTO iam_role_menu(role_id,menu_id)
        SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
        WHERE r.code IN ('manager','executive') AND m.permission='system:user:update';
    """)


def downgrade():
    op.execute("""
        DELETE FROM iam_role_menu WHERE menu_id IN (SELECT id FROM iam_menu WHERE permission='system:user:update');
        DELETE FROM iam_menu WHERE permission='system:user:update';
    """)
