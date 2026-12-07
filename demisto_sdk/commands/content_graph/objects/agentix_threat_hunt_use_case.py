from functools import cached_property
from pathlib import Path

from demisto_sdk.commands.common.constants import (
    AGENTIX_THREAT_HUNT_USE_CASES_DIR,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.tools import is_agentix_threat_hunt_use_case_side_file
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.agentix_base import AgentixBase
from demisto_sdk.commands.content_graph.parsers.related_files import (
    ThreatHuntUseCaseContentRelatedFile,
)
from demisto_sdk.commands.prepare_content.agentix_yaml_unifier import (
    AgentixYamlUnifier,
)


class AgentixThreatHuntUseCase(AgentixBase, content_type=ContentType.AGENTIX_THREAT_HUNT_USE_CASE):
    """Represents an AgentixThreatHuntUseCase content item.

    Lives under ``Packs/<Pack>/AgentixThreatHuntUseCases/<Name>/`` as ``<Name>.yml``
    (the item) plus the ``<Name>_mission.yml`` side file (the mission use case).
    """

    @staticmethod
    def match(_dict: dict, path: Path) -> bool:
        """Match only ``<Name>/<Name>.yml`` under ``AgentixThreatHuntUseCases/``; never the side file or tests."""
        return (
            path.suffix in {".yml", ".yaml"}
            and AGENTIX_THREAT_HUNT_USE_CASES_DIR in path.parts
            and path.stem == path.parent.name
            and not is_agentix_threat_hunt_use_case_side_file(path)
            and not path.stem.endswith("_test")
        )

    @cached_property
    def mission_content_file(self) -> ThreatHuntUseCaseContentRelatedFile:
        """Accessor for the related ``<Name>_mission.yml`` side file."""
        return ThreatHuntUseCaseContentRelatedFile(self.path, git_sha=self.git_sha)

    def prepare_for_upload(
        self,
        current_marketplace: MarketplaceVersions = MarketplaceVersions.PLATFORM,
        **kwargs,
    ) -> dict:
        """Inline the parsed ``<Name>_mission.yml`` into ``content``, as AgentixSkill does with ``_skill.md``."""
        data = super().prepare_for_upload(current_marketplace)
        return AgentixYamlUnifier.unify_threat_hunt_use_case(self.path, data)
