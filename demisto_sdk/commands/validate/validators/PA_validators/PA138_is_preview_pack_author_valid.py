from __future__ import annotations

from typing import Iterable, List

from demisto_sdk.commands.common.constants import PREVIEW_AUTHOR
from demisto_sdk.commands.common.tools import is_preview_support_level
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

ContentTypes = Pack


class IsPreviewPackAuthorValidValidator(BaseValidator[ContentTypes]):
    error_code = "PA138"
    description = (
        "Validate that a pack with the 'preview' support level has the Preview author."
    )
    rationale = (
        "Preview content is released under a fixed, Legal-approved author, so users can tell it "
        "apart from GA content."
    )
    error_message = (
        "Pack '{0}' has the 'preview' support level, so its 'author' in pack_metadata.json must be "
        f"'{PREVIEW_AUTHOR}', but it is '{{1}}'."
    )
    related_field = "author"
    is_auto_fixable = False

    def obtain_invalid_content_items(
        self, content_items: Iterable[ContentTypes]
    ) -> List[ValidationResult]:
        return [
            ValidationResult(
                validator=self,
                message=self.error_message.format(pack.object_id, pack.author),
                content_object=pack,
            )
            for pack in content_items
            if is_preview_support_level(pack.support) and pack.author != PREVIEW_AUTHOR
        ]
