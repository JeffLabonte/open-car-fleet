import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from shop.models.fleet import Fleet


class CarPart(models.Model):
    """A tracked part or component on a car with a current status."""

    STATUS_NEW = "new"
    STATUS_OK = "ok"
    STATUS_ORDERED = "ordered"
    STATUS_PENDING = "pending"
    STATUS_TO_BE_REPLACED = "to_be_replaced"
    STATUS_REPAIRED = "repaired"
    STATUS_REPLACED = "replaced"
    STATUS_AVAILABLE = "available"

    STATUS_CHOICES = [
        (STATUS_NEW, _("New")),
        (STATUS_OK, _("OK")),
        (STATUS_ORDERED, _("Ordered")),
        (STATUS_PENDING, _("Pending")),
        (STATUS_TO_BE_REPLACED, _("To be replaced")),
        (STATUS_REPAIRED, _("Repaired")),
        (STATUS_REPLACED, _("Replaced")),
        (STATUS_AVAILABLE, _("Available")),
    ]

    car = models.ForeignKey("Car", related_name="parts", on_delete=models.CASCADE)
    name = models.CharField(max_length=200)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_NEW)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "created_at"]

    def save(self, *args, **kwargs):
        auto_history = kwargs.pop("auto_history", True)
        previous_status = ""
        if self.pk:
            previous_status = CarPart.objects.filter(pk=self.pk).values_list("status", flat=True).first() or ""
        super().save(*args, **kwargs)
        if auto_history and (self.pk is None or previous_status != self.status):
            CarPartStatusHistory.objects.create(
                part=self,
                previous_status=previous_status,
                new_status=self.status,
            )

    def update_status(self, status: str, note: str = "", *, save: bool = True) -> "CarPartStatusHistory":
        previous_status = self.status
        self.status = status
        if note:
            self.notes = note if not self.notes else f"{self.notes.strip()}\n{note.strip()}"
        if save:
            self.save(auto_history=False)
        history = CarPartStatusHistory.objects.create(
            part=self,
            previous_status=previous_status,
            new_status=self.status,
            note=note,
        )
        return history

    def __str__(self) -> str:
        return f"{self.name} ({self.get_status_display()}) for {self.car}"


class CarPartStatusHistory(models.Model):
    """Audit trail of every status change for a car part."""

    part = models.ForeignKey(CarPart, related_name="status_history", on_delete=models.CASCADE)
    previous_status = models.CharField(max_length=30, blank=True)
    new_status = models.CharField(max_length=30)
    note = models.TextField(blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-pk"]

    def __str__(self) -> str:
        return f"{self.part.name}: {self.previous_status or 'initial'} -> {self.new_status}"


class CarQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if "fleet" in kwargs or "fleet_id" in kwargs:
            raise ValidationError(_("A car cannot be moved to another fleet."))
        return super().update(**kwargs)


class Car(models.Model):
    """A vehicle tracked by the shop.

    Fields:
    - id: UUID primary key
    - usual_name: short human-friendly name (e.g. "Daily Driver")
    - make: manufacturer / model name
    - colour: required paint colour
    - year: production year
    - vin: vehicle identification number
    - license_plate: registration plate
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    fleet = models.ForeignKey(
        Fleet,
        on_delete=models.CASCADE,
        related_name="cars",
    )
    mileage = models.PositiveIntegerField(null=True, blank=True)
    usual_name = models.CharField(max_length=200, blank=True)
    make = models.CharField(max_length=100)
    colour = models.CharField(max_length=50, blank=True)
    model = models.CharField(max_length=100)
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    vin = models.CharField(max_length=50, unique=True, null=True, blank=True)
    license_plate = models.CharField(max_length=20, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    objects = CarQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if self.pk:
            previous_fleet_id = type(self).objects.filter(pk=self.pk).values_list("fleet_id", flat=True).first()
            if previous_fleet_id is not None and previous_fleet_id != self.fleet_id:
                raise ValidationError(_("A car cannot be moved to another fleet."))

        if not (self.usual_name or "").strip():
            self.usual_name = " ".join(
                part
                for part in (
                    (self.model or "").strip(),
                    str(self.year) if self.year else "",
                    (self.license_plate or "").strip(),
                )
                if part
            )
        else:
            self.usual_name = self.usual_name.strip()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.usual_name or self.make} ({self.license_plate or self.vin or self.id})"
