"""Remember confirmed Excel name matches per importing employee."""
from alembic import op

revision = "0020_payment_import_matches"
down_revision = "0019_project_creators"


def upgrade():
    op.execute("""
        CREATE TABLE finance_import_match (
            owner_id bigint NOT NULL REFERENCES iam_user,
            source_key bytea NOT NULL CHECK (octet_length(source_key) = 32),
            project_id bigint REFERENCES finance_project,
            applicant_id bigint REFERENCES iam_user,
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (owner_id, source_key),
            CHECK (num_nonnulls(project_id, applicant_id) = 1)
        )
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM finance_import_match) THEN
                RAISE EXCEPTION 'Cannot discard confirmed payment import matches';
            END IF;
        END $$;
        DROP TABLE finance_import_match;
    """)
