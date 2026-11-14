"""Alarm control panel platform for haacreasdi."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.exceptions import HomeAssistantError

from .api import AcreApiClientError
from .const import MODE_FULLSET, MODE_PARTSET_A, MODE_PARTSET_B
from .entity import AcreEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import AcreDataUpdateCoordinator
    from .data import AcreConfigEntry

# ACRE mode button -> Home Assistant alarm state.
MODE_TO_STATE = {
    MODE_PARTSET_A: AlarmControlPanelState.ARMED_HOME,
    MODE_PARTSET_B: AlarmControlPanelState.ARMED_NIGHT,
    MODE_FULLSET: AlarmControlPanelState.ARMED_AWAY,
}


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001 Unused function argument: `hass`
    entry: AcreConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the alarm control panel platform."""
    async_add_entities([AcreAlarmControlPanel(entry.runtime_data.coordinator)])


class AcreAlarmControlPanel(AcreEntity, AlarmControlPanelEntity):
    """The ACRE SPC alarm system (all areas)."""

    _attr_name = "Alarm"
    _attr_code_arm_required = False
    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_HOME
        | AlarmControlPanelEntityFeature.ARM_NIGHT
        | AlarmControlPanelEntityFeature.ARM_AWAY
    )

    def __init__(self, coordinator: AcreDataUpdateCoordinator) -> None:
        """Initialize the alarm control panel."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_alarm_panel"

    @property
    def _status(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get("alarm_status", {})

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        """Return the current alarm state."""
        status = self._status
        if not status:
            return None
        if not status.get("is_armed"):
            return AlarmControlPanelState.DISARMED
        # Armed, but in a mode we could not match to a button label.
        return MODE_TO_STATE.get(
            status.get("active_mode", ""), AlarmControlPanelState.ARMED_CUSTOM_BYPASS
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the panel's own wording for the mode."""
        status = self._status
        buttons = status.get("buttons", {})
        return {
            "acre_status": status.get("label"),
            "acre_mode": status.get("active_mode"),
            "label_armed_home": buttons.get(MODE_PARTSET_A),
            "label_armed_night": buttons.get(MODE_PARTSET_B),
            "label_armed_away": buttons.get(MODE_FULLSET),
        }

    async def _async_run(self, coro: Any, action: str) -> None:
        try:
            await coro
        except AcreApiClientError as exception:
            msg = f"{action} failed: {exception}"
            raise HomeAssistantError(msg) from exception
        finally:
            await self.coordinator.async_request_refresh()

    async def async_alarm_disarm(self, code: str | None = None) -> None:  # noqa: ARG002
        """Unset all areas."""
        await self._async_run(self._client.async_unset(), "Unset")

    async def async_alarm_arm_home(self, code: str | None = None) -> None:  # noqa: ARG002
        """Set partset A."""
        await self._async_run(self._client.async_set_mode(MODE_PARTSET_A), "Arm")

    async def async_alarm_arm_night(self, code: str | None = None) -> None:  # noqa: ARG002
        """Set partset B."""
        await self._async_run(self._client.async_set_mode(MODE_PARTSET_B), "Arm")

    async def async_alarm_arm_away(self, code: str | None = None) -> None:  # noqa: ARG002
        """Set fullset."""
        await self._async_run(self._client.async_set_mode(MODE_FULLSET), "Arm")

    @property
    def _client(self) -> Any:
        return self.coordinator.config_entry.runtime_data.client
