from __future__ import annotations

from typing import Iterable, List

from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

ContentTypes = Pack


class SkipVersionBumpAllowedValidator(BaseValidator[ContentTypes]):
    error_code = "PA140"
    description = (
        "Validate that only managed packs with a non-empty 'source' set "
        "'skipVersionBump: true' in pack_metadata.json."
    )
    rationale = (
        "Packs with 'skipVersionBump: true' can be changed without a version bump or release notes, "
        "which is meant only for managed packs."
    )
    error_message = (
        "Pack '{0}' is not allowed to set 'skipVersionBump: true'. "
        "It requires 'managed: true' and a non-empty 'source'."
    )
    related_field = "skipVersionBump"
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
            if pack.skip_version_bump and not (pack.managed and pack.source)
        ]
