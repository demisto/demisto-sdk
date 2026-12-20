from functools import cached_property
from pathlib import Path
from typing import List, Optional, Set

from demisto_sdk.commands.common.constants import (
    FILETYPE_TO_DEFAULT_FROMVERSION,
    FileType,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.tools import get_value
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.parsers.yaml_content_item import (
    YAMLContentItemParser,
)
from demisto_sdk.commands.content_graph.strict_objects.platform_job import (
    StrictPlatformJob,
)


class PlatformJobParser(YAMLContentItemParser, content_type=ContentType.PLATFORM_JOB):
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
        self.connect_to_dependencies()

    def connect_to_dependencies(self) -> None:
        """Registers the job's agent (`metadata.agent_id`) as an optional dependency.

        The dependency is non-mandatory so that a job referencing an agent from
        another pack does not make that pack a mandatory dependency.
        """
        metadata = self.yml_data.get("metadata")
        if not isinstance(metadata, dict):
            return
        agent_id = metadata.get("agent_id")
        if agent_id and isinstance(agent_id, str):
            self.add_dependency_by_id(
                agent_id, ContentType.AGENTIX_AGENT, is_mandatory=False
            )

    @cached_property
    def field_mapping(self):
        super().field_mapping.update({"object_id": "id"})
        return super().field_mapping

    @property
    def fromversion(self) -> str:
        """Returns the item's fromversion, defaulting to the Platform Job minimum
        when the key is missing, null or empty."""
        return str(
            get_value(self.yml_data, self.field_mapping.get("fromversion", ""), None)
            or FILETYPE_TO_DEFAULT_FROMVERSION[FileType.PLATFORM_JOB]
        )

    @property
    def supported_marketplaces(self) -> Set[MarketplaceVersions]:
        return {
            MarketplaceVersions.PLATFORM,
        }

    @property
    def strict_object(self):
        return StrictPlatformJob
