from functools import cached_property
from pathlib import Path
from typing import Optional

from demisto_sdk.commands.common.constants import (
    AGENTIX_THREAT_HUNT_USE_CASE_DIR,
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


class AgentixThreatHuntUseCase(
    AgentixBase, content_type=ContentType.AGENTIX_THREAT_HUNT_USE_CASE
):
    """Represents an AgentixThreatHuntUseCase content item.

    Lives under ``Packs/<Pack>/AgentixThreatHuntUseCase/<Name>/`` as ``<Name>.yml``
    (the item) plus the ``<Name>_threathuntusecase.yml`` side file (the use case body).
    ``sub_type`` is optional in the source item; the uploaded item always has ``sub_type: threathunt``.
    """

    sub_type: Optional[str] = None

    @staticmethod
    def match(_dict: dict, path: Path) -> bool:
        """Match only ``<Name>/<Name>.yml`` under ``AgentixThreatHuntUseCase/``; never the side file or tests."""
        return (
            path.suffix in {".yml", ".yaml"}
            and AGENTIX_THREAT_HUNT_USE_CASE_DIR in path.parts
            and path.stem == path.parent.name
            and not is_agentix_threat_hunt_use_case_side_file(path)
            and not path.stem.endswith("_test")
        )

    @cached_property
    def threat_hunt_use_case_content_file(self) -> ThreatHuntUseCaseContentRelatedFile:
        """Accessor for the related ``<Name>_threathuntusecase.yml`` side file."""
        return ThreatHuntUseCaseContentRelatedFile(self.path, git_sha=self.git_sha)

    def prepare_for_upload(
        self,
        current_marketplace: MarketplaceVersions = MarketplaceVersions.PLATFORM,
        **kwargs,
    ) -> dict:
        """Flatten the item and the parsed ``<Name>_threathuntusecase.yml`` into one mapping.

        Used by prepare-content, ``Pack.dump`` and the zipped upload. The result has root
        ``id``/``version`` (no ``commonfields``), ``sub_type: threathunt`` and the body keys
        at the root (no ``content``); see ``AgentixYamlUnifier.unify_threat_hunt_use_case``.
        """
        data = super().prepare_for_upload(current_marketplace)
        return AgentixYamlUnifier.unify_threat_hunt_use_case(self.path, data)
