"""Variable implementation for Home Assistant."""
import json
import logging
from collections.abc import Mapping
from typing import Any, Dict, Optional

import voluptuous as vol

from homeassistant.const import (
    ATTR_FRIENDLY_NAME,
    ATTR_ICON,
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_NAME,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    ServiceCall,
    State,
    callback,
)
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import config_validation as cv, entity_registry
from homeassistant.helpers.entity import entity_sources
from homeassistant.helpers.entity_component import EntityComponent
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.typing import ConfigType


_LOGGER = logging.getLogger(__name__)

DOMAIN = "variable"
ENTITY_ID_FORMAT = DOMAIN + ".{}"

CONF_ATTRIBUTES = "attributes"
CONF_VALUE = "value"
CONF_RESTORE = "restore"

ATTR_VARIABLE = "variable"
ATTR_VALUE = "value"
ATTR_VALUE_TEMPLATE = "value_template"
ATTR_ATTRIBUTES = "attributes"
ATTR_ATTRIBUTES_TEMPLATE = "attributes_template"
ATTR_REPLACE_ATTRIBUTES = "replace_attributes"
ATTR_RESTORED = "restored"

SERVICE_SET_VARIABLE = "set_variable"
SERVICE_SET_VARIABLE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_VARIABLE): cv.string,
        vol.Optional(ATTR_VALUE): cv.match_all,
        vol.Optional(ATTR_VALUE_TEMPLATE): cv.template,
        vol.Optional(ATTR_ATTRIBUTES): dict,
        vol.Optional(ATTR_ATTRIBUTES_TEMPLATE): cv.template,
        vol.Optional(ATTR_REPLACE_ATTRIBUTES): cv.boolean,
    }
)

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                cv.slug: vol.Any(
                    {
                        vol.Optional(CONF_NAME): cv.string,
                        vol.Optional(CONF_VALUE): cv.match_all,
                        vol.Optional(CONF_ATTRIBUTES): dict,
                        vol.Optional(CONF_RESTORE): cv.boolean,
                    },
                    None,
                )
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


async def async_set_variable(
    hass: HomeAssistant,
    variable: str,
    value: Any = None,
    value_template: Any = None,
    attributes: Optional[Dict[str, Any]] = None,
    attributes_template: Any = None,
    replace_attributes: bool = False,
) -> None:
    """Set variable via service call."""
    data = {
        ATTR_VARIABLE: variable,
        ATTR_VALUE: value,
        ATTR_VALUE_TEMPLATE: value_template,
        ATTR_ATTRIBUTES: attributes,
        ATTR_ATTRIBUTES_TEMPLATE: attributes_template,
        ATTR_REPLACE_ATTRIBUTES: replace_attributes,
    }
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_VARIABLE,
        {key: field for key, field in data.items() if field is not None},
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up variables."""
    component = EntityComponent[Variable](_LOGGER, DOMAIN, hass)

    entities = []

    for variable_id, variable_config in config[DOMAIN].items():
        if not variable_config:
            variable_config = {}

        name = variable_config.get(CONF_NAME)
        value = variable_config.get(CONF_VALUE)
        attributes = variable_config.get(CONF_ATTRIBUTES)
        restore = variable_config.get(CONF_RESTORE, False)

        entities.append(
            Variable(variable_id, name, value, attributes, restore)
        )

    registry = entity_registry.async_get(hass)

    @callback
    def async_make_state_adoptable(state: State | None) -> None:
        if (
            state is None
            or ATTR_RESTORED in state.attributes
            or state.entity_id in entity_sources(hass)
            or registry.async_is_registered(state.entity_id)
        ):
            return

        # The entity platform can take ownership of a restored placeholder.
        # Keep the early writer's state until the variable publishes its own.
        hass.states.async_set(
            state.entity_id,
            state.state,
            {**state.attributes, ATTR_RESTORED: True},
            context=state.context,
        )

    @callback
    def async_handle_startup_write(event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        if state is hass.states.get(event.data["entity_id"]):
            async_make_state_adoptable(state)

    unsubscribe = async_track_state_change_event(
        hass, [entity.entity_id for entity in entities], async_handle_startup_write
    )
    try:
        for entity in entities:
            async_make_state_adoptable(hass.states.get(entity.entity_id))
        await component.async_add_entities(entities)
    finally:
        unsubscribe()

    async def async_set_variable_service(call: ServiceCall) -> None:
        """Handle calls to the set_variable service."""
        entity_id = ENTITY_ID_FORMAT.format(call.data.get(ATTR_VARIABLE))
        entity = component.get_entity(entity_id)

        if entity:
            await entity.async_set_variable(
                call.data.get(ATTR_VALUE),
                call.data.get(ATTR_VALUE_TEMPLATE),
                call.data.get(ATTR_ATTRIBUTES),
                call.data.get(ATTR_ATTRIBUTES_TEMPLATE),
                call.data.get(ATTR_REPLACE_ATTRIBUTES, False),
            )
        else:
            _LOGGER.warning("Cannot update unregistered variable: %s", entity_id)

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_VARIABLE,
        async_set_variable_service,
        schema=SERVICE_SET_VARIABLE_SCHEMA,
    )

    return True


class Variable(RestoreEntity):
    """Representation of a variable."""

    def __init__(
        self,
        variable_id: str,
        name: Optional[str],
        value: Any,
        attributes: Optional[Dict[str, Any]],
        restore: bool,
    ) -> None:
        """Initialize a variable."""
        self.entity_id = ENTITY_ID_FORMAT.format(variable_id)
        self._attr_name = name
        self._value = value
        self._configured_attributes = dict(attributes or {})
        self._configured_metadata = {
            key: self._configured_attributes[key]
            for key in (ATTR_FRIENDLY_NAME, ATTR_UNIT_OF_MEASUREMENT)
            if key in self._configured_attributes
        }
        self._attributes = self._configured_attributes.copy()
        self._restore = restore
        self._attr_should_poll = False

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added."""
        await super().async_added_to_hass()
        if self._restore:
            state = await self.async_get_last_state()
            if state is None:
                state = self.hass.states.get(self.entity_id)
                if state is not None and state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
                    state = None
            if state is not None:
                self._value = state.state
                self._merge_attributes(state.attributes)

        self.async_on_remove(
            async_track_state_change_event(
                self.hass, self.entity_id, self._async_state_changed
            )
        )

    def _merge_attributes(
        self, attributes: Mapping[str, Any], *, replace: bool = False
    ) -> None:
        base = self._configured_attributes if replace else self._attributes
        self._attributes = {**base, **attributes, **self._configured_metadata}
        self._attributes.pop(ATTR_RESTORED, None)

    @callback
    def _async_state_changed(self, event: Event[EventStateChangedData]) -> None:
        """Keep direct state writes synchronized with the registered variable."""
        state = event.data["new_state"]
        if state is None or state is not self.hass.states.get(self.entity_id):
            return

        current_value = STATE_UNKNOWN if self._value is None else str(self._value)
        if state.state != current_value:
            self._value = state.state
        self._merge_attributes(state.attributes)
        if self._attributes != state.attributes:
            self.hass.states.async_set(
                self.entity_id, state.state, self._attributes, context=state.context
            )

    @property
    def name(self) -> Optional[str]:
        """Return the name of the variable."""
        return self._configured_metadata.get(ATTR_FRIENDLY_NAME, self._attr_name)

    @property
    def icon(self) -> Optional[str]:
        """Return the icon to be used for this entity."""
        if self._attributes:
            return self._attributes.get(ATTR_ICON)
        return None

    @property
    def state(self) -> Any:
        """Return the state of the component."""
        return self._value

    @property
    def extra_state_attributes(self) -> Dict[str, Any]:
        """Return the state attributes."""
        return self._attributes

    async def async_set_variable(
        self,
        value: Any = None,
        value_template: Any = None,
        attributes: Optional[Dict[str, Any]] = None,
        attributes_template: Any = None,
        replace_attributes: bool = False,
    ) -> None:
        """Update variable."""
        current_state = self.hass.states.get(self.entity_id)
        updated_value = None

        if attributes is None and attributes_template is not None:
            attributes_template.hass = self.hass

            try:
                rendered_attributes = attributes_template.async_render(
                    {"variable": current_state}, parse_result=False
                )
                attributes_data = json.loads(rendered_attributes)

                if isinstance(attributes_data, dict):
                    attributes = attributes_data

            except (TemplateError, json.JSONDecodeError, ValueError) as ex:
                _LOGGER.error(
                    "Could not render attributes_template for %s: %s",
                    self.entity_id,
                    ex,
                )

        # Handle value update
        if value is not None:
            updated_value = value

        elif value_template is not None:
            try:
                value_template.hass = self.hass
                updated_value = value_template.async_render(
                    {"variable": current_state}, parse_result=False
                )
            except TemplateError as ex:
                _LOGGER.error(
                    "Could not render value_template for %s: %s",
                    self.entity_id,
                    ex,
                )

        # Apply updates
        if attributes is not None:
            self._merge_attributes(attributes, replace=replace_attributes)

        if updated_value is not None:
            self._value = updated_value

        self.async_write_ha_state()
