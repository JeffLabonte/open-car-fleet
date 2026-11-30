from django.db import migrations

POSTGRESQL_CREATE = """
CREATE OR REPLACE FUNCTION prevent_car_fleet_change()
RETURNS trigger AS $$
BEGIN
    IF NEW.fleet_id IS DISTINCT FROM OLD.fleet_id THEN
        RAISE EXCEPTION 'A car cannot be moved to another fleet.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER car_fleet_immutable
BEFORE UPDATE OF fleet_id ON shop_car
FOR EACH ROW EXECUTE FUNCTION prevent_car_fleet_change();
"""

POSTGRESQL_DROP = """
DROP TRIGGER IF EXISTS car_fleet_immutable ON shop_car;
DROP FUNCTION IF EXISTS prevent_car_fleet_change();
"""

SQLITE_CREATE = """
CREATE TRIGGER car_fleet_immutable
BEFORE UPDATE OF fleet_id ON shop_car
FOR EACH ROW WHEN NEW.fleet_id IS NOT OLD.fleet_id
BEGIN
    SELECT RAISE(ABORT, 'A car cannot be moved to another fleet.');
END;
"""

SQLITE_DROP = "DROP TRIGGER IF EXISTS car_fleet_immutable;"


def create_fleet_immutability_guard(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(POSTGRESQL_CREATE)
    elif schema_editor.connection.vendor == "sqlite":
        schema_editor.execute(SQLITE_CREATE)


def drop_fleet_immutability_guard(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(POSTGRESQL_DROP)
    elif schema_editor.connection.vendor == "sqlite":
        schema_editor.execute(SQLITE_DROP)


class Migration(migrations.Migration):
    dependencies = [
        ("shop", "0028_inspection_point_group"),
    ]

    operations = [
        migrations.RunPython(create_fleet_immutability_guard, drop_fleet_immutability_guard),
    ]
