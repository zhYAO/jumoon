"""Seven preset employee roles from the MVP role and data-scope board."""
from alembic import op

revision = "0002_mvp_roles"
down_revision = "0001_iam"


def upgrade():
    op.execute("""
        INSERT INTO iam_role(code) VALUES
        ('super_admin'), ('manager'), ('pm'), ('bd'), ('operator'), ('finance'), ('executive')
        ON CONFLICT (code) DO NOTHING
    """)


def downgrade():
    # Role membership can have been configured independently after this seed.
    pass
