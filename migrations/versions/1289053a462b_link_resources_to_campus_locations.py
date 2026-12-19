"""Link resources to campus locations."""
from alembic import op
import sqlalchemy as sa

revision = "1289053a462b"
down_revision = "2c34729dfaa9"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("resources") as batch:
        batch.add_column(sa.Column("location_id", sa.Integer(), nullable=True))
        batch.create_index("ix_resources_location_id", ["location_id"])
        batch.create_foreign_key("fk_resources_campus_location", "campus_locations", ["location_id"], ["id"])
    connection = op.get_bind()
    locations = sa.table("campus_locations", sa.column("id", sa.Integer),
                         sa.column("name", sa.String), sa.column("x", sa.Float), sa.column("y", sa.Float))
    resources = sa.table("resources", sa.column("location", sa.String), sa.column("location_id", sa.Integer))
    for name in connection.execute(sa.select(resources.c.location).distinct()).scalars().all():
        location_id = connection.execute(sa.select(locations.c.id).where(locations.c.name == name)).scalar()
        if location_id is None:
            connection.execute(locations.insert().values(name=name, x=50, y=50))
            location_id = connection.execute(sa.select(locations.c.id).where(locations.c.name == name)).scalar_one()
        connection.execute(resources.update().where(resources.c.location == name).values(location_id=location_id))
    with op.batch_alter_table("resources") as batch:
        batch.alter_column("location_id", existing_type=sa.Integer(), nullable=False)


def downgrade():
    with op.batch_alter_table("resources") as batch:
        batch.drop_constraint("fk_resources_campus_location", type_="foreignkey")
        batch.drop_index("ix_resources_location_id")
        batch.drop_column("location_id")
