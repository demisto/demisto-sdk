from functools import cached_property
from pathlib import Path
from typing import Optional

from demisto_sdk.commands.common.constants import (
    DEFAULT_AGENTIX_THREAT_HUNT_USE_CASE_FROM_VERSION,
)
from demisto_sdk.commands.common.logger import logger
from demisto_sdk.commands.common.tools import (
    get_value,
    is_agentix_threat_hunt_use_case_side_file,
)
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.parsers.agentix_base import (
    AgentixBaseParser,
)
from demisto_sdk.commands.content_graph.parsers.content_item import (
    NotAContentItemException,
)
from demisto_sdk.commands.content_graph.strict_objects.agentix_threat_hunt_use_case import (
    StrictAgentixThreatHuntUseCase,
)


class AgentixThreatHuntUseCaseParser(
    AgentixBaseParser, content_type=ContentType.AGENTIX_THREAT_HUNT_USE_CASE
):
    """Parser for AgentixThreatHuntUseCase content items.

    Lives at ``Packs/<Pack>/AgentixThreatHuntUseCase/<Name>/`` with ``<Name>.yml`` (the
    item: ``commonfields``, ``name``, ``description``, ...) and the side file
    ``<Name>_threathuntusecase.yml`` (the use case body, copied verbatim). Only
    ``<Name>.yml`` is parsed as the item.
    """

    def get_path_with_suffix(self, suffix: str) -> Path:
        """Return only ``<folder>/<folder>.yml`` (or ``.yaml``); never the side file."""
        if not self.path.is_dir():
            if is_agentix_threat_hunt_use_case_side_file(self.path):
                raise NotAContentItemException
            return super().get_path_with_suffix(suffix)
        for item_suffix in (".yml", ".yaml"):
            item_path = self.path / f"{self.path.name}{item_suffix}"
            if item_path.is_file():
                return item_path
        logger.warning(
            f"Skipping AgentixThreatHuntUseCase folder '{self.path}': "
            f"no '{self.path.name}.yml' or '{self.path.name}.yaml' item file."
        )
        raise NotAContentItemException

    @cached_property
    def field_mapping(self):
        super().field_mapping.update({"display": "name", "sub_type": "sub_type"})
        return super().field_mapping

    @property
    def sub_type(self) -> Optional[str]:
        """The optional use case sub type (e.g. ``threathunt``); None when absent."""
        return get_value(self.yml_data, self.field_mapping.get("sub_type", ""))

    @property
    def fromversion(self) -> str:
        """Threat hunt use cases need 8.15.0, so that is the implicit default."""
        return str(
            get_value(
                self.yml_data,
                self.field_mapping.get("fromversion", ""),
                DEFAULT_AGENTIX_THREAT_HUNT_USE_CASE_FROM_VERSION,
            )
        )

    @property
    def strict_object(self):
        return StrictAgentixThreatHuntUseCase
