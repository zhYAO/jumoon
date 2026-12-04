"""Use payment workbook names in the role directory."""
from alembic import op

revision = "0016_payment_workbook_labels"
down_revision = "0015_payment_requests"


def upgrade():
    op.execute("""UPDATE iam_menu SET name='导入付款明细表' WHERE permission='finance:request:import';
                  UPDATE iam_menu SET name='导出付款明细表' WHERE permission='finance:request:export'""")


def downgrade():
    op.execute("""UPDATE iam_menu SET name='导入付款 Excel' WHERE permission='finance:request:import';
                  UPDATE iam_menu SET name='导出付款 Excel' WHERE permission='finance:request:export'""")
