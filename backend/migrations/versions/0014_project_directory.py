"""Open the project register and record repeatable project creation requests."""
from alembic import op

revision = "0014_project_directory"
down_revision = "0013_role_directory"


def upgrade():
    op.execute("""
        ALTER TABLE finance_project ADD COLUMN creation_key uuid, ADD COLUMN created_at timestamptz;
        ALTER TABLE finance_project ALTER COLUMN created_at SET DEFAULT now();
        ALTER TABLE finance_project ADD CONSTRAINT finance_project_creation UNIQUE(owner_id,creation_key);
        INSERT INTO iam_menu(name,kind,path,permission,sort) VALUES ('项目管理',2,'/campaigns','project:query',10);
        INSERT INTO iam_menu(parent_id,name,kind,permission,visible)
        SELECT id,'新建项目',3,'project:create',false FROM iam_menu WHERE permission='project:query';
        INSERT INTO iam_role_menu SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
        WHERE r.code IN ('manager','bd','pm') AND m.permission IN ('project:query','project:create');
    """)


def downgrade():
    op.execute("""
        DELETE FROM iam_role_menu WHERE menu_id IN (SELECT id FROM iam_menu WHERE permission IN ('project:query','project:create'));
        DELETE FROM iam_menu WHERE permission='project:create';
        DELETE FROM iam_menu WHERE permission='project:query';
        ALTER TABLE finance_project DROP COLUMN creation_key, DROP COLUMN created_at;
    """)
