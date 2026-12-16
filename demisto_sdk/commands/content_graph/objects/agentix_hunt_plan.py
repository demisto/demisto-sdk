from functools import cached_property
from pathlib import Path
from typing import Any, Optional

from demisto_sdk.commands.common.constants import (
    AGENTIX_HUNT_PLAN_DIR,
    MarketplaceVersions,
)
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.agentix_base import AgentixBase
from demisto_sdk.commands.content_graph.parsers.related_files import (
    AgentixHuntPlanContentRelatedFile,
)
from demisto_sdk.commands.prepare_content.agentix_markdown_unifier import (
    AGENTIX_HUNT_PLAN_FILE_SUFFIX,
    AGENTIX_HUNT_PLAN_TARGET_FIELD,
    AgentixMarkdownUnifier,
)


class AgentixHuntPlan(AgentixBase, content_type=ContentType.AGENTIX_HUNT_PLAN):
    """Represents an AgentixHuntPlan content item.

    Lives under ``Packs/<Pack>/AgentixHuntPlan/<Name>/`` as ``<Name>.yml`` (the
    item) plus ``<Name>_huntplan.md`` (the Markdown body, merged into ``content``
    at upload time, like an AgentixSkill). The uploaded item is flat: ``id`` and
    ``version`` at the root (no ``commonfields``), ``content`` last.
    """

    content: str = ""
    supportedModules: Optional[list[str]] = None

    @staticmethod
    def match(_dict: dict, path: Path) -> bool:
        """Match an AgentixHuntPlan ``<Name>.yml`` file under ``AgentixHuntPlan/``."""
        return (
            path.suffix in {".yml", ".yaml"}
            and not path.stem.endswith("_test")
            and AGENTIX_HUNT_PLAN_DIR in path.parts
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
        """Merge ``<Name>_huntplan.md`` into ``content`` (the Skill code path), then flatten the item.

        Args:
            current_marketplace (MarketplaceVersions): The marketplace to prepare for.
            **kwargs: Unused, accepted for signature compatibility.

        Returns:
            dict: The flat item to upload, with ``content`` as the last key.
        """
        data = super().prepare_for_upload(current_marketplace)
        data = AgentixMarkdownUnifier.unify(
            self.path,
            data,
            current_marketplace,
            target_field=AGENTIX_HUNT_PLAN_TARGET_FIELD,
            file_suffix=AGENTIX_HUNT_PLAN_FILE_SUFFIX,
        )
        return self._flatten(data)

    def _flatten(self, data: dict) -> dict:
        """Flatten the item: ``commonfields`` moves to the root.

        Key order: id, version, name, description, fromversion, toversion, other keys, content.

        Args:
            data (dict): The unified item data, with a ``commonfields`` block.

        Returns:
            dict: The flat item.

        Raises:
            ValueError: If ``commonfields.id`` or ``commonfields.version`` is missing.
        """
        data = dict(data)
        commonfields = data.pop("commonfields", None) or {}
        for key in ("id", "version"):
            if commonfields.get(key) is None:
                raise ValueError(f"'{self.path}': 'commonfields.{key}' is missing")
        flat: dict[str, Any] = {
            "id": commonfields["id"],
            "version": commonfields["version"],
        }
        for key in ("name", "description", "fromversion", "toversion"):
            if key in data:
                flat[key] = data.pop(key)
        content = data.pop(AGENTIX_HUNT_PLAN_TARGET_FIELD, "")
        flat.update(data)
        flat[AGENTIX_HUNT_PLAN_TARGET_FIELD] = content
        return flat
