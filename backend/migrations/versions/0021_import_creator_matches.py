"""Remember per-project creator aliases without changing historical payments."""
from alembic import op

revision = "0021_import_creator_matches"
down_revision = "0020_payment_import_matches"


def upgrade():
    op.execute("""
        ALTER TABLE finance_import_match
            ADD COLUMN membership_id bigint REFERENCES finance_project_creator(id),
            DROP CONSTRAINT finance_import_match_check,
            ADD CONSTRAINT finance_import_match_target
                CHECK (num_nonnulls(project_id, applicant_id, membership_id) = 1)
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM finance_import_match WHERE membership_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot discard confirmed creator matches';
            END IF;
        END $$;
        ALTER TABLE finance_import_match
            DROP CONSTRAINT finance_import_match_target,
            DROP COLUMN membership_id,
            ADD CONSTRAINT finance_import_match_check
                CHECK (num_nonnulls(project_id, applicant_id) = 1)
    """)
