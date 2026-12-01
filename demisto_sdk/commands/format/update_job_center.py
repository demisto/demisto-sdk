from typing import Optional

from demisto_sdk.commands.common.constants import (
    FILETYPE_TO_DEFAULT_FROMVERSION,
    FileType,
)
from demisto_sdk.commands.format.update_generic_agentix import GenericAgentixFormat

# Minimal platform version supporting Job Center jobs.
JOB_CENTER_DEFAULT_FROMVERSION = FILETYPE_TO_DEFAULT_FROMVERSION[FileType.JOB_CENTER]


class JobCenterFormat(GenericAgentixFormat):
    """Formatter for Job Center items.

    Job Center items keep `id` and `version` at the YAML root (no `commonfields`),
    which GenericAgentixFormat already handles by falling back to the root dict.
    This class only supplies the Job Center default `fromversion`.
    """

    def update_yml(
        self, default_from_version: Optional[str] = "", file_type: str = ""
    ) -> None:
        super().update_yml(
            default_from_version=default_from_version or JOB_CENTER_DEFAULT_FROMVERSION,
            file_type=file_type,
        )
