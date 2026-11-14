"""Custom types for ha-acre-haasdi."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.loader import Integration

    from .api import AcreApiClient
    from .coordinator import AcreDataUpdateCoordinator


type AcreConfigEntry = ConfigEntry[AcreData]


@dataclass
class AcreData:
    """Data for the ha-acre-haasdi integration."""

    client: AcreApiClient
    coordinator: AcreDataUpdateCoordinator
    integration: Integration
