from __future__ import annotations

from typing import Iterable, List, Union

from demisto_sdk.commands.common.constants import PREVIEW_README_NOTICE
from demisto_sdk.commands.common.tools import (
    is_preview_content_item,
    normalize_preview_text,
)
from demisto_sdk.commands.content_graph.objects.integration import Integration
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.content_graph.parsers.related_files import RelatedFileType
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

ContentTypes = Union[Pack, Integration]


class IsPreviewReadmeNoticeValidValidator(BaseValidator[ContentTypes]):
    error_code = "RM118"
    description = (
        "Validate that the README of a pack or an integration with the 'preview' support level "
        "contains the Preview notice."
    )
    rationale = (
        "Preview content has not reached GA quality, and the Legal-approved Preview notice must "
        "be shown in the README so users know the limits of the support, stability and "
        "environment."
    )
    error_message = (
        "The {0} '{1}' has the 'preview' support level, so its README must contain the Preview "
        "notice, word for word:\n"
        f"{PREVIEW_README_NOTICE}"
    )
    related_field = "readme"
    is_auto_fixable = False
    related_file_type = [RelatedFileType.README]

    def obtain_invalid_content_items(
        self, content_items: Iterable[ContentTypes]
    ) -> List[ValidationResult]:
        expected_notice = normalize_preview_text(PREVIEW_README_NOTICE)
        results: List[ValidationResult] = []
        for content_item in content_items:
            if not is_preview_content_item(content_item):
                continue
            readme = content_item.readme
            if expected_notice in normalize_preview_text(readme.file_content or ""):
                continue
            results.append(
                ValidationResult(
                    validator=self,
                    message=self.error_message.format(
                        "pack" if isinstance(content_item, Pack) else "integration",
                        content_item.object_id
                        if isinstance(content_item, Pack)
                        else content_item.name,
                    ),
                    content_object=content_item,
                    path=readme.file_path,
                )
            )
        return results
