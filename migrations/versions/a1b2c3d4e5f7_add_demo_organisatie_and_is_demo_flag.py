"""add demo organisatie and is_demo flag

Revision ID: a1b2c3d4e5f7
Revises: f3a4b5c6d7e8
Create Date: 2026-11-30 15:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from datetime import datetime, timezone


# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f7'
down_revision = 'f3a4b5c6d7e8'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = insp.get_table_names()

    if 'organisaties' in tables:
        cols = [c['name'] for c in insp.get_columns('organisaties')]
        with op.batch_alter_table('organisaties', schema=None) as batch_op:
            if 'is_demo' not in cols:
                default_val = sa.text('false') if bind.dialect.name == 'postgresql' else sa.text('0')
                batch_op.add_column(sa.Column('is_demo', sa.Boolean(), server_default=default_val, nullable=False))

        # Check of Demo-organisatie al bestaat
        orgs_table = sa.table(
            'organisaties',
            sa.column('id', sa.Integer),
            sa.column('naam', sa.String),
            sa.column('slug', sa.String),
            sa.column('actief', sa.Boolean),
            sa.column('is_demo', sa.Boolean),
            sa.column('aangemaakt_op', sa.DateTime)
        )

        existing_demo = bind.execute(
            sa.select(orgs_table.c.id).where(orgs_table.c.slug == 'demo')
        ).fetchone()

        if not existing_demo:
            now_dt = datetime.now(timezone.utc)
            bind.execute(
                orgs_table.insert().values(
                    naam='Demo',
                    slug='demo',
                    actief=True,
                    is_demo=True,
                    aangemaakt_op=now_dt
                )
            )

        # Probeer demo data te seeden via utils indien app context/ORM beschikbaar is
        try:
            from utils.demo_seed import reset_demo_organisation
            reset_demo_organisation()
        except Exception:
            pass


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = insp.get_table_names()

    if 'organisaties' in tables:
        cols = [c['name'] for c in insp.get_columns('organisaties')]
        with op.batch_alter_table('organisaties', schema=None) as batch_op:
            if 'is_demo' in cols:
                batch_op.drop_column('is_demo')
