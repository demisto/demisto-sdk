from functools import cached_property
from pathlib import Path
from typing import Optional

from demisto_sdk.commands.common.constants import (
    AGENTIX_HUNT_PLAN_DIR,
    AGENTIX_HUNT_PLAN_FILE_SUFFIX,
    AGENTIX_HUNT_PLAN_SUB_TYPE,
    MarketplaceVersions,
)
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.agentix_base import AgentixBase
from demisto_sdk.commands.content_graph.parsers.related_files import (
    AgentixHuntPlanContentRelatedFile,
)
from demisto_sdk.commands.prepare_content.agentix_markdown_unifier import (
    AGENTIX_HUNT_PLAN_TARGET_FIELD,
    AgentixMarkdownUnifier,
)


class AgentixHuntPlan(AgentixBase, content_type=ContentType.AGENTIX_HUNT_PLAN):
    """Represents an AgentixHuntPlan content item.

    Lives under ``Packs/<Pack>/AgentixHuntPlan/<Name>/`` as ``<Name>.yml`` (the
    item) plus ``<Name>_huntplan.md`` (the Markdown body, merged into ``content``
    at upload time, like an AgentixSkill). The uploaded item always has
    ``sub_type: huntplan``.
    """

    content: str = ""
    sub_type: Optional[str] = None
    supportedModules: Optional[list[str]] = None

    @staticmethod
    def match(_dict: dict, path: Path) -> bool:
        """Match only ``<Name>/<Name>.yml`` under ``AgentixHuntPlan/``; never tests."""
        return (
            path.suffix in {".yml", ".yaml"}
            and AGENTIX_HUNT_PLAN_DIR in path.parts
            and path.stem == path.parent.name
            and not path.stem.endswith("_test")
        )

    @cached_property
    def hunt_plan_content_file(self) -> AgentixHuntPlanContentRelatedFile:
        """Accessor for the related ``<Name>_huntplan.md`` file."""
        return AgentixHuntPlanContentRelatedFile(self.path, git_sha=self.git_sha)

    def prepare_for_upload(
        self,
        current_marketplace: MarketplaceVersions = MarketplaceVersions.PLATFORM,
        **kwargs,
    ) -> dict:
        """Merge ``<Name>_huntplan.md`` into ``content`` (the Skill code path) and force ``sub_type``."""
        data = super().prepare_for_upload(current_marketplace)
        data = AgentixMarkdownUnifier.unify(
            self.path,
            data,
            current_marketplace,
            target_field=AGENTIX_HUNT_PLAN_TARGET_FIELD,
            file_suffix=AGENTIX_HUNT_PLAN_FILE_SUFFIX,
        )
        sub_type = data.get("sub_type")
        if sub_type not in (None, AGENTIX_HUNT_PLAN_SUB_TYPE):
            raise ValueError(
                f"'{self.path}': 'sub_type' must be '{AGENTIX_HUNT_PLAN_SUB_TYPE}', "
                f"got {sub_type!r}"
            )
        data["sub_type"] = AGENTIX_HUNT_PLAN_SUB_TYPE
        return data
