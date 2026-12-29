"""add postcode to registrations and org flag

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-12-29 18:10:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b2c3d4e5f6a8'
down_revision = 'a1b2c3d4e5f7'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = insp.get_table_names()

    if 'organisaties' in tables:
        cols = [c['name'] for c in insp.get_columns('organisaties')]
        with op.batch_alter_table('organisaties', schema=None) as batch_op:
            if 'registreer_postcode' not in cols:
                default_val = sa.text('false') if bind.dialect.name == 'postgresql' else sa.text('0')
                batch_op.add_column(sa.Column('registreer_postcode', sa.Boolean(), server_default=default_val, nullable=False))

    if 'registrations' in tables:
        cols = [c['name'] for c in insp.get_columns('registrations')]
        with op.batch_alter_table('registrations', schema=None) as batch_op:
            if 'postcode' not in cols:
                batch_op.add_column(sa.Column('postcode', sa.String(length=20), nullable=True))


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = insp.get_table_names()

    if 'registrations' in tables:
        cols = [c['name'] for c in insp.get_columns('registrations')]
        with op.batch_alter_table('registrations', schema=None) as batch_op:
            if 'postcode' in cols:
                batch_op.drop_column('postcode')

    if 'organisaties' in tables:
        cols = [c['name'] for c in insp.get_columns('organisaties')]
        with op.batch_alter_table('organisaties', schema=None) as batch_op:
            if 'registreer_postcode' in cols:
                batch_op.drop_column('registreer_postcode')
