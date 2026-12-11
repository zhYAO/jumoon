"""Enable the read-only role directory for management staff."""
from alembic import op

revision = "0013_role_directory"
down_revision = "0012_audit_nickname"


def upgrade():
    op.execute("""
        ALTER TABLE iam_role ADD COLUMN builtin boolean NOT NULL DEFAULT false,
            ADD COLUMN sort integer NOT NULL DEFAULT 0, ADD COLUMN remark text;
        UPDATE iam_role r SET builtin=true, sort=p.sort
        FROM (VALUES ('super_admin',1),('manager',2),('pm',3),('bd',4),('operator',5),('finance',6))
            p(code,sort) WHERE p.code=r.code;
        INSERT INTO iam_menu(parent_id,name,kind,path,permission,sort)
        SELECT id,'角色管理',2,'role','system:role:query',20 FROM iam_menu WHERE parent_id IS NULL AND path='/system';
        INSERT INTO iam_role_menu SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
        WHERE r.code='manager' AND m.permission='system:role:query';
    """)


def downgrade():
    op.execute("""
        DELETE FROM iam_role_menu WHERE menu_id IN (SELECT id FROM iam_menu WHERE permission='system:role:query');
        DELETE FROM iam_menu WHERE permission='system:role:query';
        ALTER TABLE iam_role DROP COLUMN builtin, DROP COLUMN sort, DROP COLUMN remark;
    """)
