from functools import cached_property
from pathlib import Path
from typing import List, Optional

from demisto_sdk.commands.common.constants import (
    AGENTIX_HUNT_PLAN_FILE_SUFFIX,
    DEFAULT_AGENTIX_HUNT_PLAN_FROM_VERSION,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.tools import get_value
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.parsers.agentix_base import (
    AgentixBaseParser,
)
from demisto_sdk.commands.content_graph.strict_objects.agentix_hunt_plan import (
    StrictAgentixHuntPlan,
)
from demisto_sdk.commands.prepare_content.agentix_markdown_unifier import (
    AgentixMarkdownUnifier,
)


class AgentixHuntPlanParser(
    AgentixBaseParser, content_type=ContentType.AGENTIX_HUNT_PLAN
):
    """Parser for AgentixHuntPlan content items.

    Lives at ``Packs/<Pack>/AgentixHuntPlan/<Name>/`` with ``<Name>.yml`` (the
    item: ``commonfields``, ``name``, ``description``, ``sub_type``, ...) and
    ``<Name>_huntplan.md`` (the Markdown body, merged into ``content`` during
    ``prepare-content``, like an AgentixSkill).
    """

    def __init__(
        self,
        path: Path,
        pack_marketplaces: List[MarketplaceVersions],
        pack_supported_modules: List[str],
        git_sha: Optional[str] = None,
    ) -> None:
        super().__init__(
            path, pack_marketplaces, pack_supported_modules, git_sha=git_sha
        )
        self.internal: bool = self.yml_data.get("internal", False)

    @cached_property
    def field_mapping(self):
        super().field_mapping.update({"display": "name", "sub_type": "sub_type"})
        return super().field_mapping

    @property
    def sub_type(self) -> Optional[str]:
        """The optional sub type (only ``huntplan`` is valid); None when absent."""
        return get_value(self.yml_data, self.field_mapping.get("sub_type", ""))

    @property
    def content(self) -> str:
        """The hunt plan body, read from ``<Name>_huntplan.md`` next to ``<Name>.yml``."""
        if not self.git_sha:
            return AgentixMarkdownUnifier.get_content(
                self.path.parent, file_suffix=AGENTIX_HUNT_PLAN_FILE_SUFFIX
            )
        return AgentixMarkdownUnifier.get_content_with_sha(
            self.path, self.git_sha, file_suffix=AGENTIX_HUNT_PLAN_FILE_SUFFIX
        )

    @property
    def fromversion(self) -> str:
        """Agentix hunt plans need 8.15.0, so that is the implicit default."""
        return str(
            get_value(
                self.yml_data,
                self.field_mapping.get("fromversion", ""),
                DEFAULT_AGENTIX_HUNT_PLAN_FROM_VERSION,
            )
        )

    @property
    def strict_object(self):
        return StrictAgentixHuntPlan
