import copy
from pathlib import Path
from typing import Optional

from ruamel.yaml.error import YAMLError  # noqa:TID251 - only importing the error is OK

from demisto_sdk.commands.common.constants import (
    AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.logger import logger
from demisto_sdk.commands.common.tools import yaml_safe_load
from demisto_sdk.commands.prepare_content.agentix_markdown_unifier import (
    AgentixMarkdownUnifier,
)

# AgentixThreatHuntUseCase: the use case body lives in "<folder>_threat_hunt_use_case.yml"
# and is unified (parsed) into this field.
AGENTIX_THREAT_HUNT_USE_CASE_TARGET_FIELD = "content"


class AgentixYamlUnifier(AgentixMarkdownUnifier):
    """YAML variant of ``AgentixMarkdownUnifier``.

    Reads a YAML side file next to the main file and inserts its parsed content
    (not its raw text) into ``target_field``. Side-file lookup is inherited.
    """

    @classmethod
    def unify(
        cls,
        path: Path,
        data: dict,
        marketplace: Optional[MarketplaceVersions] = None,
        *,
        target_field: Optional[str] = None,
        file_name: Optional[str] = None,
        file_suffix: Optional[str] = None,
        **kwargs,
    ) -> dict:
        """Return a copy of ``data`` with ``target_field`` set to the parsed side file.

        A missing or empty side file warns and leaves ``target_field`` unset; a side file
        that is not valid YAML (incl. duplicate keys) or not a mapping raises ValueError.
        """
        if not target_field:
            raise ValueError("'target_field' must be provided.")

        unified = copy.deepcopy(data)
        # The inherited lookup is file-type agnostic; here it finds the YAML side file.
        side_file = cls._get_existing_markdown_file(
            path.parent, file_name=file_name, file_suffix=file_suffix
        )
        if not side_file:
            logger.warning(f"No YAML side file found in '{path.parent}'")
            return unified
        try:
            content = yaml_safe_load.load(side_file.read_text(encoding="utf-8"))
        except YAMLError as e:
            raise ValueError(
                f"YAML side file '{side_file}' is not valid YAML: {e}"
            ) from e
        if content is None:
            logger.warning(f"YAML side file '{side_file}' is empty")
            return unified
        if not isinstance(content, dict):
            raise ValueError(
                f"YAML side file '{side_file}' must be a mapping at the top level, "
                f"got {type(content).__name__}"
            )
        unified[target_field] = content
        logger.debug(f"Inserted content from '{side_file.name}' into '{target_field}'")
        return unified

    @classmethod
    def unify_threat_hunt_use_case(cls, path: Path, data: dict) -> dict:
        """Unify an AgentixThreatHuntUseCase: ``<folder>_threat_hunt_use_case.yml`` into ``content``."""
        return cls.unify(
            path,
            data,
            target_field=AGENTIX_THREAT_HUNT_USE_CASE_TARGET_FIELD,
            file_suffix=AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX,
        )
