from functools import cached_property
from pathlib import Path

from pydantic import BaseModel, Field

from demisto_sdk.commands.common.constants import MarketplaceVersions
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.agentix_base import AgentixBase
from demisto_sdk.commands.content_graph.parsers.related_files import (
    SystemInstructionsRelatedFile,
)
from demisto_sdk.commands.prepare_content.agentix_markdown_unifier import (
    AGENTIX_AGENT_FILE_SUFFIX,
    AGENTIX_AGENT_TARGET_FIELD,
    AgentixMarkdownUnifier,
)


class Mcp(BaseModel):
    server_url: str
    tags: list[str] = []


class AgentixAgent(AgentixBase, content_type=ContentType.AGENTIX_AGENT):
    color: str
    visibility: str
    actionids: list[str] = []
    skillids: list[str] = []
    systeminstructions: str = ""
    conversationstarters: list[str] = []
    builtinactions: list[str] = []
    autoenablenewactions: bool = False
    roles: list[str] = []
    sharedwithroles: list[str] = []
    knowledgeids: list[str] = []
    mcps: list[Mcp] = Field(default_factory=list, exclude=True)

    @staticmethod
    def match(_dict: dict, path: Path) -> bool:
        if "color" in _dict and path.suffix == ".yml":
            return True
        return False

    @cached_property
    def system_instructions_file(self) -> SystemInstructionsRelatedFile:
        """Get the system instructions related file."""
        return SystemInstructionsRelatedFile(self.path, git_sha=self.git_sha)

    def prepare_for_upload(
        self,
        current_marketplace: MarketplaceVersions = MarketplaceVersions.PLATFORM,
        **kwargs,
    ) -> dict:
        """
        Prepare the AgentixAgent for upload by unifying system instructions.

        This method merges the system instructions from the separate file
        into the YAML data during content creation.

        Args:
            current_marketplace: Target marketplace (default: PLATFORM)
            **kwargs: Additional arguments

        Returns:
            Unified YAML dict with systeminstructions field populated from file
        """
        data = super().prepare_for_upload(current_marketplace)
        data = AgentixMarkdownUnifier.unify(
            self.path,
            data,
            current_marketplace,
            target_field=AGENTIX_AGENT_TARGET_FIELD,
            file_suffix=AGENTIX_AGENT_FILE_SUFFIX,
        )
        return data
