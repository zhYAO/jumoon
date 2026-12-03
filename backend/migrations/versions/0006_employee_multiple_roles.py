"""Allow multiple grants, checking that every employee keeps at least one."""
from alembic import op

revision = "0006_employee_multiple_roles"
down_revision = "0005_required_employee_role"


def upgrade():
    op.drop_constraint("iam_employee_requires_role", "iam_user", type_="foreignkey")
    op.drop_constraint("iam_one_role_per_employee", "iam_user_role", type_="unique")
    op.execute("""
        CREATE FUNCTION iam_check_employee_roles() RETURNS trigger LANGUAGE plpgsql AS $check$
        DECLARE employee_id bigint;
        BEGIN
            IF TG_OP = 'TRUNCATE' THEN
                IF EXISTS (SELECT 1 FROM iam_user) THEN
                    RAISE EXCEPTION 'Employee accounts require roles' USING ERRCODE='23514';
                END IF;
                RETURN NULL;
            END IF;

            IF TG_TABLE_NAME = 'iam_user' THEN
                employee_id := NEW.id;
            ELSE
                employee_id := OLD.user_id;
                -- Concurrent removals must contend on one employee row even at
                -- repeatable read, or each could see the other's remaining grant.
                UPDATE iam_user SET enabled=enabled WHERE id=employee_id;
            END IF;
            IF EXISTS (SELECT 1 FROM iam_user WHERE id=employee_id)
              AND NOT EXISTS (SELECT 1 FROM iam_user_role WHERE user_id=employee_id) THEN
                RAISE EXCEPTION 'Employee % requires a role', employee_id USING ERRCODE='23514';
            END IF;
            RETURN NULL;
        END $check$;
        CREATE CONSTRAINT TRIGGER iam_employee_requires_role AFTER INSERT OR UPDATE OF id ON iam_user
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION iam_check_employee_roles();
        CREATE CONSTRAINT TRIGGER iam_grant_removal_requires_role AFTER DELETE OR UPDATE OF user_id ON iam_user_role
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION iam_check_employee_roles();
        CREATE TRIGGER iam_check_truncated_grants AFTER TRUNCATE ON iam_user_role
            FOR EACH STATEMENT EXECUTE FUNCTION iam_check_employee_roles();
    """)


def downgrade():
    # The unique constraint fails atomically if any employee still has multiple roles.
    op.create_unique_constraint("iam_one_role_per_employee", "iam_user_role", ["user_id"])
    op.execute("""
        DROP TRIGGER iam_employee_requires_role ON iam_user;
        DROP TRIGGER iam_grant_removal_requires_role ON iam_user_role;
        DROP TRIGGER iam_check_truncated_grants ON iam_user_role;
        DROP FUNCTION iam_check_employee_roles();
    """)
    op.create_foreign_key("iam_employee_requires_role", "iam_user", "iam_user_role",
                          ["id"], ["user_id"], deferrable=True, initially="DEFERRED")
