"""Button platform for haacreasdi."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.exceptions import HomeAssistantError

from .api import AcreApiClientError
from .entity import AcreEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import AcreDataUpdateCoordinator
    from .data import AcreConfigEntry

# key = the <input name="..."> of the submit button on the SPC Home page.
# The displayed label (<input value="...">) is configurable in the ACRE panel
# and is read from the page at runtime; `name` here is only the fallback used
# until the label has been seen on the page.
ENTITY_DESCRIPTIONS = (
    ButtonEntityDescription(
        key="partset_a_area1",
        name="Partset A",
        icon="mdi:shield-home-outline",
    ),
    ButtonEntityDescription(
        key="partset_b_area1",
        name="Partset B",
        icon="mdi:door-closed-lock",
    ),
    ButtonEntityDescription(
        key="fullset_area1",
        name="Fullset",
        icon="mdi:shield-lock",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001 Unused function argument: `hass`
    entry: AcreConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the button platform."""
    async_add_entities(
        AcreButton(
            coordinator=entry.runtime_data.coordinator,
            entity_description=entity_description,
        )
        for entity_description in ENTITY_DESCRIPTIONS
    )


class AcreButton(AcreEntity, ButtonEntity):
    """Button that presses a submit button on the SPC Home page."""

    def __init__(
        self,
        coordinator: AcreDataUpdateCoordinator,
        entity_description: ButtonEntityDescription,
    ) -> None:
        """Initialize the button class."""
        super().__init__(coordinator)
        self.entity_description = entity_description
        self._attr_unique_id = (
            f"{coordinator.config_entry.entry_id}_{entity_description.key}"
        )
        # Last label seen on the page. Kept because the button may not be
        # shown on the page in every state (e.g. while the alarm is set).
        self._label: str | None = None
        self._update_label()

    def _update_label(self) -> None:
        """Read the current button label from the latest page data."""
        data = self.coordinator.data or {}
        buttons = data.get("alarm_status", {}).get("buttons", {})
        label = buttons.get(self.entity_description.key)
        if label:
            self._label = label

    def _handle_coordinator_update(self) -> None:
        """Pick up a changed label, then write the state."""
        self._update_label()
        super()._handle_coordinator_update()

    @property
    def name(self) -> str:
        """Return the label shown on the panel's web page."""
        return self._label or str(self.entity_description.name)

    async def async_press(self) -> None:
        """Press the button on the panel's web form."""
        try:
            await self.coordinator.config_entry.runtime_data.client.async_press_button(
                button_name=self.entity_description.key,
                button_value=self.name,
            )
        except AcreApiClientError as exception:
            msg = f"Pressing '{self.name}' failed: {exception}"
            raise HomeAssistantError(msg) from exception
        # Refresh so the alarm status sensor reflects the new state.
        await self.coordinator.async_request_refresh()
