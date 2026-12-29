import uuid

from django.conf import settings
from django.db import models


class DeviceToken(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="device_tokens")
    label = models.CharField(max_length=100)
    digest = models.CharField(max_length=64, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class TelemetryTrip(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    client_trip_id = models.UUIDField(unique=True)
    car = models.ForeignKey("shop.Car", on_delete=models.CASCADE, related_name="telemetry_trips")
    vin = models.CharField(max_length=17)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    obd_distance_km = models.FloatField(null=True, blank=True)
    gps_distance_km = models.FloatField(null=True, blank=True)
    fuel_consumed_l = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-started_at", "-id"]
        indexes = [models.Index(fields=["car", "-started_at", "-id"], name="telemetry_car_start_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ended_at__isnull=True) | models.Q(ended_at__gte=models.F("started_at")),
                name="telemetry_trip_time_order",
            ),
            *[
                models.CheckConstraint(
                    condition=models.Q(**{f"{field}__isnull": True}) | models.Q(**{f"{field}__gte": 0}),
                    name=f"telemetry_{field}_nonneg",
                )
                for field in ("obd_distance_km", "gps_distance_km", "fuel_consumed_l")
            ],
        ]


class TelemetryPoint(models.Model):
    trip = models.ForeignKey(TelemetryTrip, on_delete=models.CASCADE, related_name="points")
    seq = models.PositiveBigIntegerField()
    recorded_at = models.DateTimeField()
    latitude = models.FloatField()
    longitude = models.FloatField()
    accuracy_m = models.FloatField(null=True, blank=True)
    altitude_m = models.FloatField(null=True, blank=True)
    bearing_deg = models.FloatField(null=True, blank=True)
    gps_speed_kmh = models.FloatField(null=True, blank=True)
    obd_speed_kmh = models.FloatField(null=True, blank=True)
    rpm = models.FloatField(null=True, blank=True)
    fuel_level_pct = models.FloatField(null=True, blank=True)
    coolant_temp_c = models.FloatField(null=True, blank=True)
    fuel_rate_lph = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["seq"]
        constraints = [
            models.UniqueConstraint(fields=["trip", "seq"], name="telemetry_trip_seq_unique"),
            models.CheckConstraint(
                condition=models.Q(latitude__gte=-90, latitude__lte=90), name="telemetry_latitude_range"
            ),
            models.CheckConstraint(
                condition=models.Q(longitude__gte=-180, longitude__lte=180), name="telemetry_longitude_range"
            ),
            models.CheckConstraint(
                condition=models.Q(bearing_deg__isnull=True) | models.Q(bearing_deg__gte=0, bearing_deg__lt=360),
                name="telemetry_bearing_range",
            ),
            models.CheckConstraint(
                condition=models.Q(fuel_level_pct__isnull=True)
                | models.Q(fuel_level_pct__gte=0, fuel_level_pct__lte=100),
                name="telemetry_fuel_level_range",
            ),
            *[
                models.CheckConstraint(
                    condition=models.Q(**{f"{field}__isnull": True}) | models.Q(**{f"{field}__gte": 0}),
                    name=f"telemetry_point_{field}_nonneg",
                )
                for field in ("accuracy_m", "gps_speed_kmh", "obd_speed_kmh", "rpm", "fuel_rate_lph")
            ],
        ]
