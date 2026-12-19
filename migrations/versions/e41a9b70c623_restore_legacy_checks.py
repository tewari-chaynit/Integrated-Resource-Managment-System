"""Restore checks missing from older SQLite installations."""
from alembic import op
from sqlalchemy import inspect, text

revision = "e41a9b70c623"
down_revision = "d010660c3d32"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        return
    checks = {
        "resources": [("ck_resources_capacity", "capacity > 0")],
        "bookings": [("ck_bookings_time", "end_time > start_time"),
                     ("ck_bookings_priority", "priority BETWEEN 1 AND 5")],
    }
    for table, definitions in checks.items():
        existing = {" ".join(c["sqltext"].lower().split()) for c in inspect(connection).get_check_constraints(table)}
        missing = [(name, expression) for name, expression in definitions if expression.lower() not in existing]
        for _, expression in missing:
            if connection.scalar(text(f"SELECT COUNT(*) FROM {table} WHERE NOT ({expression})")):
                raise RuntimeError(f"Existing {table} records violate {expression}. Restore or correct the data before upgrading.")
        if missing:
            with op.batch_alter_table(table) as batch:
                for name, expression in missing:
                    batch.create_check_constraint(name, expression)


def downgrade():
    # The baseline already includes these checks.
    pass
