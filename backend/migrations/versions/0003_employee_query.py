"""Employee directory, preset role scopes and its first live menu."""

from alembic import op

revision = "0003_employee_query"
down_revision = "0002_mvp_roles"


def upgrade():
    op.execute("""
        ALTER TABLE iam_role ADD COLUMN name text,
            ADD COLUMN data_scope smallint NOT NULL DEFAULT 5 CHECK (data_scope BETWEEN 1 AND 5);
        CREATE TABLE iam_role_dept (
            role_id bigint REFERENCES iam_role ON DELETE CASCADE,
            dept_id bigint REFERENCES iam_dept ON DELETE CASCADE,
            PRIMARY KEY (role_id, dept_id)
        );
        ALTER TABLE iam_user ADD COLUMN created_at timestamptz;
        ALTER TABLE iam_user ALTER COLUMN created_at SET DEFAULT now();

        UPDATE iam_role r SET name=p.name, data_scope=p.scope
        FROM (VALUES ('super_admin','超级管理员',1), ('manager','管理员',1),
                     ('executive','老板',1), ('pm','项目经理',5), ('bd','商务 BD',3),
                     ('operator','运营',3), ('finance','财务',5)) AS p(code,name,scope)
        WHERE r.code=p.code;

        INSERT INTO iam_menu(name,kind,path,icon,sort)
        SELECT '系统管理',1,'/system','SettingOutlined',30
        WHERE NOT EXISTS (SELECT 1 FROM iam_menu WHERE parent_id IS NULL AND path='/system');
        WITH parent AS (
            SELECT min(id) AS id FROM iam_menu WHERE parent_id IS NULL AND path='/system'
        )
        INSERT INTO iam_menu(parent_id,name,kind,path,permission,icon,sort)
        SELECT id,'用户管理',2,'user','system:user:query','UserOutlined',10 FROM parent
        WHERE NOT EXISTS (SELECT 1 FROM iam_menu m WHERE m.parent_id=parent.id
                          AND m.path IN ('user','/system/user'));
        UPDATE iam_menu m SET permission='system:user:query'
        FROM iam_menu p WHERE p.id=m.parent_id AND p.path='/system'
          AND m.kind=2 AND m.path IN ('user','/system/user');
        INSERT INTO iam_role_menu(role_id,menu_id)
        SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
        JOIN iam_menu p ON p.id=m.parent_id AND p.path='/system'
        WHERE r.code IN ('manager','executive') AND m.kind=2 AND m.path IN ('user','/system/user')
        ON CONFLICT DO NOTHING;
    """)


def downgrade():
    # Keep navigation grants that may have been configured since enabling the page.
    op.execute("""
        DROP TABLE iam_role_dept;
        ALTER TABLE iam_role DROP COLUMN data_scope, DROP COLUMN name;
        ALTER TABLE iam_user DROP COLUMN created_at;
    """)
