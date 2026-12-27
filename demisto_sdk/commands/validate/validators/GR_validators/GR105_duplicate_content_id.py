from __future__ import annotations

from abc import ABC
from typing import FrozenSet, Iterable, List, Optional, Set, Tuple, Union, cast

from demisto_sdk.commands.common.logger import logger
from demisto_sdk.commands.common.regional_rules import (
    REGIONAL_RULES_PATH,
    REGIONAL_RULES_RELATIVE_PATH,
    RegionalRules,
)
from demisto_sdk.commands.common.tools import (
    get_content_item_supported_features,
    get_relative_path_from_packs_dir,
)
from demisto_sdk.commands.content_graph.objects import (
    AgentixAction,
    AgentixAgent,
    AgentixFlow,
    AgentixHuntPlan,
    AgentixSkill,
)
from demisto_sdk.commands.content_graph.objects.case_field import CaseField
from demisto_sdk.commands.content_graph.objects.case_layout import CaseLayout
from demisto_sdk.commands.content_graph.objects.case_layout_rule import CaseLayoutRule
from demisto_sdk.commands.content_graph.objects.classifier import Classifier
from demisto_sdk.commands.content_graph.objects.content_item import ContentItem
from demisto_sdk.commands.content_graph.objects.correlation_rule import CorrelationRule
from demisto_sdk.commands.content_graph.objects.dashboard import Dashboard
from demisto_sdk.commands.content_graph.objects.generic_definition import (
    GenericDefinition,
)
from demisto_sdk.commands.content_graph.objects.generic_field import GenericField
from demisto_sdk.commands.content_graph.objects.generic_module import GenericModule
from demisto_sdk.commands.content_graph.objects.generic_type import GenericType
from demisto_sdk.commands.content_graph.objects.incident_field import IncidentField
from demisto_sdk.commands.content_graph.objects.incident_type import IncidentType
from demisto_sdk.commands.content_graph.objects.indicator_field import IndicatorField
from demisto_sdk.commands.content_graph.objects.indicator_type import IndicatorType
from demisto_sdk.commands.content_graph.objects.integration import Integration
from demisto_sdk.commands.content_graph.objects.job import Job
from demisto_sdk.commands.content_graph.objects.knowledge import Knowledge
from demisto_sdk.commands.content_graph.objects.layout import Layout
from demisto_sdk.commands.content_graph.objects.layout_rule import LayoutRule
from demisto_sdk.commands.content_graph.objects.mapper import Mapper
from demisto_sdk.commands.content_graph.objects.modeling_rule import ModelingRule
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.content_graph.objects.parsing_rule import ParsingRule
from demisto_sdk.commands.content_graph.objects.platform_job import PlatformJob
from demisto_sdk.commands.content_graph.objects.playbook import Playbook
from demisto_sdk.commands.content_graph.objects.report import Report
from demisto_sdk.commands.content_graph.objects.script import Script
from demisto_sdk.commands.content_graph.objects.test_playbook import TestPlaybook
from demisto_sdk.commands.content_graph.objects.trigger import Trigger
from demisto_sdk.commands.content_graph.objects.widget import Widget
from demisto_sdk.commands.content_graph.objects.wizard import Wizard
from demisto_sdk.commands.content_graph.objects.xsiam_dashboard import XSIAMDashboard
from demisto_sdk.commands.content_graph.objects.xsiam_report import XSIAMReport
from demisto_sdk.commands.content_graph.standard_connector import (
    STANDARD_CONNECTOR_RULE_TYPES,
)
from demisto_sdk.commands.validate.standard_connector_rules import (
    StandardConnectorRuleChecker,
    get_pair_id,
    split_rule_check_paths,
)
from demisto_sdk.commands.validate.tools import get_colliding_regions
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

ContentTypes = Union[
    Integration,
    Script,
    Playbook,
    Pack,
    Dashboard,
    Classifier,
    Job,
    Layout,
    Mapper,
    Wizard,
    CorrelationRule,
    IncidentField,
    IncidentType,
    IndicatorField,
    IndicatorType,
    LayoutRule,
    ModelingRule,
    ParsingRule,
    Report,
    TestPlaybook,
    Trigger,
    Widget,
    GenericDefinition,
    GenericField,
    GenericModule,
    GenericType,
    XSIAMDashboard,
    XSIAMReport,
    CaseField,
    CaseLayout,
    CaseLayoutRule,
    AgentixAction,
    AgentixAgent,
    AgentixSkill,
    AgentixHuntPlan,
    AgentixFlow,
    Knowledge,
    PlatformJob,
]


class DuplicateContentIdValidator(BaseValidator[ContentTypes], ABC):
    error_code = "GR105"
    description = (
        "Ensures that content items sharing an ID are never active in the same "
        "region, so the platform can always resolve an ID unambiguously."
    )
    rationale = (
        "The same ID may legitimately be reused for variants of a content item, "
        "provided no region receives more than one of them. Two variants active "
        "in the same region cannot be told apart."
    )
    error_message = "Duplicate ID '{0}' also found in {1}. {2} {3}"
    related_field = "id"
    is_auto_fixable = False

    def obtain_invalid_content_items_using_graph(
        self, content_items: Iterable[ContentTypes], validate_all_files: bool
    ) -> List[ValidationResult]:
        items_to_validate: List[ContentTypes] = (
            [] if validate_all_files else list(content_items)
        )
        paths_of_content_items_to_validate = [
            get_relative_path_from_packs_dir(str(content_item.path))
            for content_item in items_to_validate
        ]

        # The graph returns every pair sharing a content type and an ID. That
        # is no longer sufficient grounds to fail: a repeated ID is legal as
        # long as the variants are never active in the same region.
        rules = RegionalRules.from_path()
        if rules is None:
            # Warning, not info: without the file a legitimately region-partitioned
            # pair is reported anyway, and the author cannot tell why from the
            # message alone. Say so where they will actually see it.
            logger.warning(
                f"[GR105] {REGIONAL_RULES_PATH} not found - region-aware duplicate "
                "handling is disabled, every duplicate ID will be reported."
            )

        colliding_pairs: List[Tuple[ContentTypes, ContentTypes, Set[str]]] = []
        for graph_item, graph_duplicates in self.graph.validate_duplicate_ids(
            paths_of_content_items_to_validate
        ):
            content_item = cast(ContentTypes, graph_item)
            for duplicate in cast(List[ContentTypes], graph_duplicates):
                colliding_regions = self._colliding_regions(
                    content_item, duplicate, rules
                )
                if colliding_regions is not None:
                    colliding_pairs.append((content_item, duplicate, colliding_regions))

        # Standard Connector exemption: applied after the region filter, and
        # only to rule pairs that pass every Standard Connector check.
        valid_pair_ids = self._get_standard_connector_valid_pair_ids(
            colliding_pairs, items_to_validate, validate_all_files, rules
        )
        return [
            ValidationResult(
                validator=self,
                message=self.error_message.format(
                    content_item.object_id,
                    get_relative_path_from_packs_dir(str(duplicate.path)),
                    self._region_clause(colliding_regions),
                    self._explain(content_item, duplicate, colliding_regions, rules),
                ),
                content_object=content_item,  # type: ignore[arg-type]
            )
            for content_item, duplicate, colliding_regions in colliding_pairs
            if get_pair_id(content_item, duplicate) not in valid_pair_ids
        ]

    def _get_standard_connector_valid_pair_ids(
        self,
        colliding_pairs: List[Tuple[ContentTypes, ContentTypes, Set[str]]],
        content_items: List[ContentTypes],
        validate_all_files: bool,
        rules: Optional[RegionalRules],
    ) -> Set[FrozenSet[str]]:
        """The rule pairs exempt from GR105: a valid original/Standard Connector copy pair.

        The checker (and its graph query) runs only when a reported pair is a
        Modeling/Parsing Rule pair, so other content types are unaffected.
        """
        if not any(
            content_item.content_type in STANDARD_CONNECTOR_RULE_TYPES
            for content_item, _, _ in colliding_pairs
        ):
            return set()
        rule_paths, _ = split_rule_check_paths(content_items)
        report = StandardConnectorRuleChecker(self.graph, rules).check(
            rule_paths, [], validate_all_files
        )
        return report.valid_pair_ids

    def _colliding_regions(
        self,
        content_item: ContentTypes,
        duplicate: ContentTypes,
        rules: Optional[RegionalRules],
    ) -> Optional[Set[str]]:
        """The regions in which both items are active, or None when they never are.

        `None` means the pair is legal; an empty set means they collide but the
        regions could not be named.
        """
        return get_colliding_regions(
            cast(ContentItem, content_item), cast(ContentItem, duplicate), rules
        )

    @staticmethod
    def _region_clause(colliding_regions: Set[str]) -> str:
        """States where the pair collides, or that this could not be determined.

        An empty set means the pair is reported because non-overlap could not be
        proven, not because they were found to share every region, so it must
        not be phrased as a known collision.
        """
        if not colliding_regions:
            return (
                "The region(s) in which both items are active could not be "
                "determined."
            )
        return (
            "Both items are active in the following region(s): "
            f"{', '.join(sorted(colliding_regions))}."
        )

    def _explain(
        self,
        content_item: ContentTypes,
        duplicate: ContentTypes,
        colliding_regions: Set[str],
        rules: Optional[RegionalRules] = None,
    ) -> str:
        """Explains why the pair collides, in the author's terms."""
        features_a = get_content_item_supported_features(content_item)
        features_b = get_content_item_supported_features(duplicate)
        path_a = get_relative_path_from_packs_dir(str(content_item.path))
        path_b = get_relative_path_from_packs_dir(str(duplicate.path))

        if not colliding_regions:
            # Reported because non-overlap could not be proven. Claiming an
            # overlap here would send the author looking for a conflict that
            # was never established.
            unresolvable = self._unresolvable_features(
                ((path_a, features_a), (path_b, features_b)), rules
            )
            # Name only the features that actually failed. A pair is reported as
            # soon as *one* side is unresolvable, so listing the side that
            # resolved fine sends the author hunting for a second typo that is
            # not there.
            offenders = (
                "; ".join(
                    f"{path}: {', '.join(sorted(names))}"
                    for path, names in unresolvable
                )
                or f"{path_a}: {self._fmt(features_a)}; {path_b}: {self._fmt(features_b)}"
            )
            return (
                "Their 'supportedFeatures' could not be resolved to any region "
                f"({offenders}), so it cannot be proven that the two are "
                "never active together. Check that every feature name appears under "
                f"'supported_features' in {REGIONAL_RULES_RELATIVE_PATH.as_posix()}, "
                "or change one of the IDs."
            )

        unrestricted = [
            path
            for path, features in ((path_a, features_a), (path_b, features_b))
            # An empty list means the same as an absent key - no restriction -
            # so both are reported as supported everywhere.
            if not features
        ]
        if unrestricted:
            # An item with no supportedFeatures is supported everywhere, so it
            # overlaps every other variant of the same ID.
            return (
                f"{' and '.join(unrestricted)} declare(s) no 'supportedFeatures' and is "
                "therefore supported everywhere, so it overlaps every other item "
                "sharing this ID. Give each variant a 'supportedFeatures' value "
                "whose regions do not overlap, or change one of the IDs."
            )
        explanation = (
            f"Their 'supportedFeatures' ({self._fmt(features_a)} and "
            f"{self._fmt(features_b)}) resolve to overlapping regions."
        )
        if features_a != features_b:
            # Only worth saying when the names actually differ; with identical
            # names there is no name mismatch for the author to look for.
            explanation += (
                " Note that different feature names still collide when they are "
                "enabled in the same region."
            )
        return explanation

    @staticmethod
    def _unresolvable_features(
        sides: Tuple[Tuple[str, Optional[FrozenSet[str]]], ...],
        rules: Optional[RegionalRules],
    ) -> List[Tuple[str, Set[str]]]:
        """The features per file that no region enables, skipping resolved ones.

        Without the rules file nothing can be resolved, so nothing can be
        singled out as the offender either.
        """
        if rules is None:
            return []
        offenders = []
        for path, features in sides:
            unknown = {
                feature
                for feature in features or ()
                if not rules.regions_enabling(feature)
            }
            if unknown:
                offenders.append((path, unknown))
        return offenders

    @staticmethod
    def _fmt(features: Optional[FrozenSet[str]]) -> str:
        """Renders a resolved `supportedFeatures` value.

        An absent key and an explicit empty list mean the same thing - no
        restriction, so supported everywhere - and therefore read alike.
        """
        if not features:
            return "not declared, so supported everywhere"
        return ", ".join(sorted(features))
