from __future__ import annotations

from typing import Iterable, List

from demisto_sdk.commands.common.preview_support import (
    PREVIEW_YAML_DESCRIPTION,
    is_preview_support_level,
    normalize_preview_text,
)
from demisto_sdk.commands.content_graph.objects.integration import Integration
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

ContentTypes = Integration


class IsPreviewIntegrationDescriptionValidValidator(BaseValidator[ContentTypes]):
    error_code = "IN173"
    description = (
        "Validate that the YAML description of an integration with the 'preview' support level "
        "starts with the Preview text."
    )
    rationale = (
        "Preview content has not reached GA quality, and the Legal-approved Preview text must be "
        "the first thing users read in the integration description."
    )
    error_message = (
        "Integration '{0}' has the 'preview' support level, so the 'description' in its YAML file "
        "must start with the Preview text, followed by the integration's own description:\n"
        f"{PREVIEW_YAML_DESCRIPTION}"
    )
    related_field = "description"
    is_auto_fixable = False

    def obtain_invalid_content_items(
        self, content_items: Iterable[ContentTypes]
    ) -> List[ValidationResult]:
        expected_start = normalize_preview_text(PREVIEW_YAML_DESCRIPTION)
        return [
            ValidationResult(
                validator=self,
                message=self.error_message.format(content_item.name),
                content_object=content_item,
            )
            for content_item in content_items
            if is_preview_support_level(content_item.support)
            and not normalize_preview_text(content_item.description or "").startswith(
                expected_start
            )
        ]
