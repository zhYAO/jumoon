"""Retain deleted projects and payment requests with their original audit history."""
from alembic import op

revision = "0018_business_deletion"
down_revision = "0017_employee_deletion"


def upgrade():
    op.execute("""
        ALTER TABLE finance_project ADD COLUMN deleted_at timestamptz,
            ADD COLUMN deleted_by bigint REFERENCES iam_user,
            ADD CONSTRAINT project_deletion_actor CHECK ((deleted_at IS NULL) = (deleted_by IS NULL));
        ALTER TABLE finance_request ADD COLUMN deleted_at timestamptz,
            ADD COLUMN deleted_by bigint REFERENCES iam_user,
            ADD CONSTRAINT request_deletion_actor CHECK ((deleted_at IS NULL) = (deleted_by IS NULL));
        CREATE INDEX finance_request_active_project ON finance_request(project_id) WHERE deleted_at IS NULL;
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM finance_project WHERE deleted_at IS NOT NULL)
               OR EXISTS (SELECT FROM finance_request WHERE deleted_at IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot discard business deletion history';
            END IF;
        END $$;
        DROP INDEX finance_request_active_project;
        ALTER TABLE finance_request DROP COLUMN deleted_at, DROP COLUMN deleted_by;
        ALTER TABLE finance_project DROP COLUMN deleted_at, DROP COLUMN deleted_by;
    """)
