from functools import cached_property

from demisto_sdk.commands.common.constants import (
    FILETYPE_TO_DEFAULT_FROMVERSION,
    FileType,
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
    AGENTIX_HUNT_PLAN_FILE_SUFFIX,
    AgentixMarkdownUnifier,
)


class AgentixHuntPlanParser(
    AgentixBaseParser, content_type=ContentType.AGENTIX_HUNT_PLAN
):
    """Parser for AgentixHuntPlan content items.

    Lives at ``Packs/<Pack>/AgentixHuntPlan/<Name>/`` with ``<Name>.yml`` (the
    item: ``commonfields``, ``name``, ``description``, ...) and
    ``<Name>_huntplan.md`` (the Markdown body, merged into ``content`` during
    ``prepare-content``, like an AgentixSkill).
    """

    @cached_property
    def field_mapping(self):
        """Extends the base mapping so the ``display`` field is read from ``name``."""
        super().field_mapping.update({"display": "name"})
        return super().field_mapping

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
        """The item ``fromversion``, defaulting to the hunt plan default (8.15.0)."""
        return str(
            get_value(
                self.yml_data,
                self.field_mapping.get("fromversion", ""),
                FILETYPE_TO_DEFAULT_FROMVERSION[FileType.AGENTIX_HUNT_PLAN],
            )
        )

    @property
    def strict_object(self):
        """The strict pydantic model used to validate the item's YAML."""
        return StrictAgentixHuntPlan
