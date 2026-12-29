from car_docs.models import CarDoc
from shop.models.attachment import Attachment
from shop.models.car import Car, CarPart, CarPartStatusHistory
from shop.models.fleet import (
    Fleet,
    FleetInvitation,
    FleetMembership,
    KnownShop,
    KnownShopProof,
)
from shop.models.inspection import Inspection
from shop.models.inspection_point import InspectionPoint
from shop.models.job import WorkJob
from shop.models.report import Report
from shop.models.telemetry import DeviceToken, TelemetryPoint, TelemetryTrip
from shop.models.user import ShopUser
from shop.models.worker_job import WorkerJob

__all__ = [
    "Car",
    "CarPart",
    "CarPartStatusHistory",
    "CarDoc",
    "Fleet",
    "FleetInvitation",
    "FleetMembership",
    "KnownShop",
    "KnownShopProof",
    "Inspection",
    "InspectionPoint",
    "WorkJob",
    "Report",
    "Attachment",
    "ShopUser",
    "WorkerJob",
    "DeviceToken",
    "TelemetryTrip",
    "TelemetryPoint",
]
