from __future__ import annotations

from abc import ABC
from typing import Iterable, List, Union

from demisto_sdk.commands.common.regional_rules import RegionalRules
from demisto_sdk.commands.content_graph.objects.modeling_rule import ModelingRule
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.content_graph.objects.parsing_rule import ParsingRule
from demisto_sdk.commands.validate.standard_connector_rules import (
    StandardConnectorRuleChecker,
    split_rule_check_paths,
)
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

# Pack is included so that a changed pack_metadata.json (managed, marketplaces) re-checks every rule of the pack.
ContentTypes = Union[ModelingRule, ParsingRule, Pack]


class StandardConnectorRuleMatchesOriginalValidator(BaseValidator[ContentTypes], ABC):
    error_code = "GR120"
    description = (
        "Validates that a Standard Connector copy of a Modeling Rule or Parsing Rule has the same name as its "
        "original, and that its marketplaces are a subset of the original's marketplaces and include platform."
    )
    rationale = (
        "A Standard Connector copy replaces its original on the platform. A different name, or a marketplace the "
        "original does not support, makes the copy diverge from the rule it duplicates."
    )
    error_message = "{0} '{1}' in pack '{2}': {3}"
    related_field = "name, marketplaces"
    is_auto_fixable = False

    def obtain_invalid_content_items_using_graph(
        self, content_items: Iterable[ContentTypes], validate_all_files: bool
    ) -> List[ValidationResult]:
        file_paths, pack_paths = split_rule_check_paths(
            [] if validate_all_files else content_items
        )
        report = StandardConnectorRuleChecker(
            self.graph, RegionalRules.from_path()
        ).check(file_paths, pack_paths, validate_all_files)
        return [
            ValidationResult(
                validator=self,
                message=self.error_message.format(
                    finding.content_item.content_type.value,
                    finding.content_item.object_id,
                    finding.content_item.pack_id,
                    finding.message,
                ),
                content_object=finding.content_item,  # type: ignore[arg-type]
            )
            for finding in report.match_findings
        ]
