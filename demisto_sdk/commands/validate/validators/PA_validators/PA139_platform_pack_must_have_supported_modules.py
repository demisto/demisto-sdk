from __future__ import annotations

from typing import Iterable, List

from demisto_sdk.commands.common.constants import BASE_PACK, MarketplaceVersions
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

ContentTypes = Pack

# Packs that intentionally support platform without declaring supportedModules.
EXEMPT_PACKS = {BASE_PACK, "CommonDashboards"}


class PlatformPackMustHaveSupportedModulesValidator(BaseValidator[ContentTypes]):
    error_code = "PA139"
    description = (
        "Validate that packs supporting the platform marketplace declare a non-empty "
        "'supportedModules' field in pack_metadata.json."
    )
    rationale = (
        "A platform pack without supportedModules is implicitly available to all "
        "modules, so the supported modules must be declared explicitly."
    )
    error_message = (
        "Pack '{0}' supports the 'platform' marketplace but does not declare "
        "'supportedModules' in pack_metadata.json. Please add a non-empty "
        "'supportedModules' list."
    )
    related_field = "supportedModules"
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
            # A derived pack has no pack_metadata.json of its own; the original pack is validated instead.
            if not pack.is_derived
            and pack.object_id not in EXEMPT_PACKS
            and MarketplaceVersions.PLATFORM in pack.marketplaces
            and not pack.supportedModules
        ]
