"""Consolidate the former owner role into the existing administrator role."""
from alembic import op


revision = "0011_merge_executive"
down_revision = "0010_employee_audit"


def upgrade():
    op.execute("""
        LOCK TABLE iam_role, iam_role_menu, iam_role_dept, iam_user_role IN SHARE ROW EXCLUSIVE MODE;
        DO $merge$
        DECLARE old_id bigint; admin_id bigint;
        BEGIN
            SELECT id INTO STRICT old_id FROM iam_role WHERE code='executive';
            SELECT id INTO STRICT admin_id FROM iam_role WHERE code='manager';
            -- Stop if this installation has customized either role differently.
            IF EXISTS (
                SELECT 1 FROM iam_role old JOIN iam_role admin ON admin.id=admin_id WHERE old.id=old_id
                AND (old.enabled <> admin.enabled OR old.data_scope <> admin.data_scope
                    OR ARRAY(SELECT menu_id FROM iam_role_menu WHERE role_id=old_id ORDER BY menu_id)
                      <> ARRAY(SELECT menu_id FROM iam_role_menu WHERE role_id=admin_id ORDER BY menu_id)
                    OR ARRAY(SELECT dept_id FROM iam_role_dept WHERE role_id=old_id ORDER BY dept_id)
                      <> ARRAY(SELECT dept_id FROM iam_role_dept WHERE role_id=admin_id ORDER BY dept_id))
            ) THEN
                RAISE EXCEPTION 'Administrator and owner grants differ. Reconcile their grants before merging.';
            END IF;
            INSERT INTO iam_user_role(user_id,role_id)
                SELECT user_id,admin_id FROM iam_user_role WHERE role_id=old_id ON CONFLICT DO NOTHING;
            DELETE FROM iam_user_role WHERE role_id=old_id;
            DELETE FROM iam_role_menu WHERE role_id=old_id;
            DELETE FROM iam_role WHERE id=old_id;
        END $merge$;
    """)


def downgrade():
    # A downgrade cannot infer which administrators previously held one or both roles.
    raise RuntimeError("Role identities have been merged. Restore a pre-migration backup to reverse this revision.")
