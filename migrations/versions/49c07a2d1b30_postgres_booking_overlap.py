"""Enforce approved booking intervals on PostgreSQL."""
from alembic import op

revision = "49c07a2d1b30"
down_revision = "3c09e13de988"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public")
        op.execute("""ALTER TABLE bookings ADD CONSTRAINT ex_bookings_approved_overlap
            EXCLUDE USING gist (resource_id WITH =,
            tsrange(booking_date + start_time, booking_date + end_time, '[)') WITH &&)
            WHERE (status = 'approved')""")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE bookings DROP CONSTRAINT ex_bookings_approved_overlap")
