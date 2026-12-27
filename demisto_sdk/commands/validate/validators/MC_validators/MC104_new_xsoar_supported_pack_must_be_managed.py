from __future__ import annotations

from typing import Iterable, List

from demisto_sdk.commands.common.constants import (
    XSOAR_SUPPORT,
    GitStatuses,
    MarketplaceVersions,
)
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.validate.tools import get_platform_managed_and_source
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

ContentTypes = Pack

CONNECTUS_SOURCE = "connectus"


class NewXsoarSupportedPackMustBeManagedValidator(BaseValidator[ContentTypes]):
    error_code = "MC104"
    description = (
        "Validate that new packs with 'support: xsoar' and 'source: connectus' that contain "
        "an integration and support only the platform marketplace are managed."
    )
    rationale = (
        "New XSOAR-supported integrations from the connectus source that are available only "
        "on the platform marketplace must be delivered as managed content."
    )
    error_message = (
        "Pack '{0}' is a new XSOAR-supported pack with 'source: connectus' and an integration "
        "that supports only the 'platform' marketplace, so it must be managed. "
        "Please set 'managed: true' in pack_metadata.json."
    )
    related_field = "managed"
    expected_git_statuses = [GitStatuses.ADDED]
    is_auto_fixable = False

    def obtain_invalid_content_items(
        self, content_items: Iterable[ContentTypes]
    ) -> List[ValidationResult]:
        return [
            ValidationResult(
                validator=self,
                message=self.error_message.format(pack.object_id),
                content_object=pack,
            )
            for pack in content_items
            if (pack.support or "").casefold() == XSOAR_SUPPORT
            and set(pack.marketplaces) == {MarketplaceVersions.PLATFORM}
            and pack.content_items.integration
            and pack.source == CONNECTUS_SOURCE
            and not get_platform_managed_and_source(pack)[0]
        ]
