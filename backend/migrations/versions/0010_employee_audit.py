"""Expose employee audit events and preserve safe change details."""
from alembic import op

revision = "0010_employee_audit"
down_revision = "0009_employee_status"


def upgrade():
    op.execute("""
        ALTER TABLE iam_operation_log ADD COLUMN actor_email text, ADD COLUMN target_email text,
            ADD COLUMN user_ip text, ADD COLUMN changes text, ADD COLUMN result_code integer NOT NULL DEFAULT 0;
        CREATE INDEX iam_operation_log_time ON iam_operation_log(created_at DESC, id DESC);
        INSERT INTO iam_menu(parent_id,name,kind,path,permission,sort)
        SELECT id,'操作日志',2,'operate-log','system:operate-log:query',30 FROM iam_menu
        WHERE parent_id IS NULL AND path='/system';
        INSERT INTO iam_role_menu(role_id,menu_id)
        SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
        WHERE r.code IN ('manager','executive') AND m.permission='system:operate-log:query';
    """)


def downgrade():
    op.execute("""
        DELETE FROM iam_role_menu WHERE menu_id IN (SELECT id FROM iam_menu WHERE permission='system:operate-log:query');
        DELETE FROM iam_menu WHERE permission='system:operate-log:query';
        DROP INDEX iam_operation_log_time;
        ALTER TABLE iam_operation_log DROP COLUMN result_code, DROP COLUMN changes, DROP COLUMN user_ip,
            DROP COLUMN target_email, DROP COLUMN actor_email;
    """)
