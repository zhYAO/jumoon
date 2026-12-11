"""Index payment scopes, time filters, session expiry and normalized project names."""
from alembic import op

revision = "0018_performance_indexes"
down_revision = "0017_employee_deletion"

# Freeze Python str.strip() semantics for this revision.
WHITESPACE = (r"\u0009\u000A\u000B\u000C\u000D\u001C\u001D\u001E\u001F\u0020\u0085\u00A0\u1680"
              r"\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200A\u2028\u2029"
              r"\u202F\u205F\u3000")
NAME = f"btrim(name, E'{WHITESPACE}')"
INDEXES = (
    ("finance_paid_applicant", "finance_paid_payment (applicant_id, paid_at DESC, id DESC)"),
    ("finance_paid_recorder", "finance_paid_payment (recorded_by, paid_at DESC, id DESC)"),
    ("finance_paid_time", "finance_paid_payment (paid_at DESC, id DESC)"),
    ("finance_request_project", "finance_request (project_id, id DESC)"),
    ("finance_request_event_time", "finance_request_event (created_at DESC, id DESC)"),
    ("finance_request_event_actor_req", "finance_request_event (actor_id, request_id)"),
    ("iam_user_role_role", "iam_user_role (role_id, user_id)"),
    ("iam_session_expires", "iam_session (expires_at)"),
    ("iam_access_expires", "iam_access (expires_at)"),
)


def upgrade():
    op.execute(f"""
        DO $$
        DECLARE conflicts text;
        BEGIN
            SELECT string_agg(quote_literal(normalized), ', ' ORDER BY normalized) INTO conflicts
            FROM (SELECT {NAME} AS normalized FROM finance_project
                  GROUP BY {NAME} HAVING count(*) > 1) duplicates;
            IF conflicts IS NOT NULL THEN
                RAISE EXCEPTION '项目名称重复：%', conflicts;
            END IF;
        END $$;
    """)
    op.execute(f"CREATE UNIQUE INDEX finance_project_unique_name ON finance_project ({NAME})")
    for index, target in INDEXES:
        op.execute(f"CREATE INDEX {index} ON {target}")


def downgrade():
    for index, _ in reversed(INDEXES):
        op.drop_index(index)
    op.drop_index("finance_project_unique_name")
