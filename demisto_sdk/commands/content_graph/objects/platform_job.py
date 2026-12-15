from pathlib import Path

import demisto_client

from demisto_sdk.commands.common.constants import PLATFORM_JOBS_DIR, MarketplaceVersions
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.content_item import ContentItem
from demisto_sdk.commands.upload.exceptions import (
    NotIndivitudallyUploadableException,
)


class PlatformJob(ContentItem, content_type=ContentType.PLATFORM_JOB):  # type: ignore[call-arg]
    version: int = -1

    def _upload(
        self,
        client: demisto_client,
        marketplace: MarketplaceVersions,
    ) -> None:
        """
        Platform Job items can only be uploaded as part of a zipped pack.
        """
        raise NotIndivitudallyUploadableException(self)

    @staticmethod
    def match(_dict: dict, path: Path) -> bool:
        return (
            isinstance(_dict, dict)
            and PLATFORM_JOBS_DIR in path.parts
            and path.suffix == ".yml"
            and "id" in _dict
            and "jobType" in _dict
            and "commonfields" not in _dict
        )
