from __future__ import annotations

from typing import Iterable, List, Union

from demisto_sdk.commands.common.tools import get_relative_path_from_packs_dir
from demisto_sdk.commands.content_graph.objects.modeling_rule import ModelingRule
from demisto_sdk.commands.content_graph.objects.parsing_rule import ParsingRule
from demisto_sdk.commands.validate.standard_connector_rules import (
    get_original_pack_id_file_issue,
)
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

# AssetsModelingRule subclasses ModelingRule, so it is covered (and rejected by the Rule-type check).
ContentTypes = Union[ModelingRule, ParsingRule]


class ManualOriginalPackIdValidator(BaseValidator[ContentTypes]):
    error_code = "MC103"
    description = (
        "Validate that a manual original_pack_id is set only on a Modeling Rule or a Parsing Rule of a managed "
        "(Standard Connector) pack, is not empty, and does not point to the item's own pack."
    )
    rationale = (
        "original_pack_id links a Standard Connector rule to the rule it duplicates in its original pack. "
        "It is meaningful only on Modeling Rules and Parsing Rules of managed packs, and an empty or "
        "self-referencing value cannot identify an original pack."
    )
    error_message = "The original_pack_id key in {0} is invalid: {1}."
    related_field = "original_pack_id"
    is_auto_fixable = False

    def obtain_invalid_content_items(
        self, content_items: Iterable[ContentTypes]
    ) -> List[ValidationResult]:
        results: List[ValidationResult] = []
        for content_item in content_items:
            issue = get_original_pack_id_file_issue(content_item, content_item.in_pack)
            if issue is None:
                continue
            results.append(
                ValidationResult(
                    validator=self,
                    message=self.error_message.format(
                        get_relative_path_from_packs_dir(str(content_item.path)),
                        issue,
                    ),
                    content_object=content_item,
                )
            )
        return results
