"""Unit tests for the Standard Connector rule checker (GR105 exemption, GR119, GR120) and its helpers.

The graph is faked: rows are built from simple objects that carry only what the checker reads, so no Neo4j is needed.
"""

from pathlib import Path
from typing import Dict, List, Optional, Sequence

import pytest

from demisto_sdk.commands.common.constants import MarketplaceVersions
from demisto_sdk.commands.common.regional_rules import RegionalRules
from demisto_sdk.commands.content_graph.common import ORIGINAL_PACK_ID_KEY, ContentType
from demisto_sdk.commands.content_graph.interface.graph import RuleDuplicatesWithPacks
from demisto_sdk.commands.content_graph.standard_connector import (
    OriginalPackFailure,
    resolve_effective_original_pack,
)
from demisto_sdk.commands.validate.standard_connector_rules import (
    StandardConnectorReport,
    StandardConnectorRuleChecker,
    get_original_pack_id_file_issue,
    split_rule_check_paths,
)

VENDOR_MARKETPLACES = [MarketplaceVersions.MarketplaceV2, MarketplaceVersions.PLATFORM]
COPY_MARKETPLACES = [MarketplaceVersions.PLATFORM]

RULES = RegionalRules(
    {
        "_meta": {"supported_features": "union"},
        "us": {"supported_features": ["feat_us"]},
        "eu": {"supported_features": ["feat_eu"]},
    }
)


class FakePack:
    content_type = ContentType.PACK

    def __init__(
        self, object_id: str, managed: bool = False, is_managed_variant: bool = False
    ) -> None:
        self.object_id = object_id
        self.managed = managed
        self.managed_platform: Optional[bool] = None
        self.source = "standard_connector" if managed else ""
        self.source_platform: Optional[str] = None
        self.is_managed_variant = is_managed_variant
        self.supportedFeatures: Optional[List[str]] = None
        self.path = Path(f"Packs/{object_id}")


class FakeRule:
    """A rule item carrying only what the checker reads; ``raw_data`` stands for the YAML file content."""

    def __init__(
        self,
        pack: FakePack,
        name: str = "Shared Rule",
        marketplaces: Sequence[MarketplaceVersions] = VENDOR_MARKETPLACES,
        original_pack_id: Optional[str] = None,
        content_type: ContentType = ContentType.MODELING_RULE,
        supported_features: Optional[List[str]] = None,
        file_name: str = "rule.yml",
        raw_data: Optional[dict] = None,
    ) -> None:
        self.in_pack = pack
        self.object_id = "SharedRule"
        self.name = name
        self.marketplaces = list(marketplaces)
        self.original_pack_id = original_pack_id
        self.content_type = content_type
        self.supportedFeatures = supported_features
        self.path = Path(f"Packs/{pack.object_id}/ModelingRules/{file_name}")
        self.database_id = str(self.path)
        if raw_data is None:
            raw_data = (
                {ORIGINAL_PACK_ID_KEY: original_pack_id} if original_pack_id else {}
            )
        self.data = raw_data


class FakeGraph:
    """Builds the rows of ``get_rule_duplicates_with_packs`` from the given rules, as the graph query does."""

    def __init__(
        self, rules: Sequence[FakeRule], extra_packs: Sequence[FakePack] = ()
    ) -> None:
        self.rules = rules
        self.packs: Dict[str, FakePack] = {pack.object_id: pack for pack in extra_packs}
        self.packs.update({rule.in_pack.object_id: rule.in_pack for rule in rules})
        self.calls = 0

    def get_rule_duplicates_with_packs(
        self, content_types, file_paths, pack_paths, validate_all
    ) -> List[RuleDuplicatesWithPacks]:
        self.calls += 1
        rows = []
        for rule in self.rules:
            if not validate_all and str(rule.path) not in file_paths:
                continue
            duplicates = [
                (other, other.in_pack)
                for other in self.rules
                if other is not rule
                and other.object_id == rule.object_id
                and other.content_type == rule.content_type
            ]
            if duplicates or rule.original_pack_id is not None:
                manual_target = (
                    self.packs.get(rule.original_pack_id)
                    if rule.original_pack_id
                    else None
                )
                rows.append(
                    RuleDuplicatesWithPacks(
                        rule, rule.in_pack, duplicates, manual_target
                    )
                )  # type: ignore[arg-type]
        return rows


def run_checker(
    rules: Sequence[FakeRule],
    extra_packs: Sequence[FakePack] = (),
    regional_rules: Optional[RegionalRules] = None,
    file_paths: Optional[List[str]] = None,
) -> StandardConnectorReport:
    graph = FakeGraph(rules, extra_packs)
    checker = StandardConnectorRuleChecker(graph, regional_rules)  # type: ignore[arg-type]
    return checker.check(file_paths or [], [], validate_all_files=file_paths is None)


def finding_pack_ids(findings) -> List[str]:
    return sorted(finding.content_item.in_pack.object_id for finding in findings)


def pair(rule_a: FakeRule, rule_b: FakeRule) -> frozenset:
    return frozenset({rule_a.database_id, rule_b.database_id})


VENDOR = "VendorPack"
COPY = "CopyPack"


@pytest.mark.parametrize(
    "item_pack, candidates, manual_value, manual_target, expected_original, expected_failure",
    [
        pytest.param(
            FakePack(COPY, True),
            [FakePack(VENDOR)],
            None,
            None,
            VENDOR,
            None,
            id="single-original",
        ),
        pytest.param(
            FakePack(COPY, True),
            [FakePack(VENDOR), FakePack("Variant", True, True)],
            None,
            None,
            VENDOR,
            None,
            id="variant-candidate-ignored",
        ),
        pytest.param(
            FakePack(COPY, True),
            [FakePack("OtherCopy", True)],
            None,
            None,
            None,
            OriginalPackFailure.ONLY_COPY_CANDIDATES,
            id="only-copy-candidates",
        ),
        pytest.param(
            FakePack(COPY, True),
            [FakePack("VendorA"), FakePack("VendorB")],
            None,
            None,
            None,
            OriginalPackFailure.MULTIPLE_ORIGINALS,
            id="multiple-originals",
        ),
        pytest.param(
            FakePack(COPY, True),
            [FakePack(VENDOR)],
            VENDOR,
            FakePack(VENDOR),
            VENDOR,
            None,
            id="manual-ok",
        ),
        pytest.param(
            FakePack(COPY, True),
            [FakePack(VENDOR)],
            COPY,
            FakePack(COPY, True),
            None,
            OriginalPackFailure.MANUAL_IS_OWN_PACK,
            id="manual-own-pack",
        ),
        pytest.param(
            FakePack(COPY, True),
            [FakePack(VENDOR)],
            "Missing",
            None,
            None,
            OriginalPackFailure.MANUAL_PACK_NOT_FOUND,
            id="manual-missing-pack",
        ),
        pytest.param(
            FakePack(COPY, True),
            [FakePack("OtherCopy", True)],
            "OtherCopy",
            FakePack("OtherCopy", True),
            None,
            OriginalPackFailure.MANUAL_PACK_NOT_ORIGINAL,
            id="manual-managed-target",
        ),
        pytest.param(
            FakePack(COPY, True),
            [FakePack(VENDOR)],
            "Variant",
            FakePack("Variant", True, True),
            None,
            OriginalPackFailure.MANUAL_PACK_NOT_ORIGINAL,
            id="manual-variant-target",
        ),
        pytest.param(
            FakePack(COPY, True),
            [],
            VENDOR,
            FakePack(VENDOR),
            None,
            OriginalPackFailure.MANUAL_NO_MATCHING_ITEM,
            id="manual-no-matching-item",
        ),
        pytest.param(
            FakePack(VENDOR),
            [FakePack(COPY, True)],
            None,
            None,
            None,
            OriginalPackFailure.NOT_A_COPY,
            id="item-not-in-copy-pack",
        ),
    ],
)
def test_resolve_effective_original_pack(
    item_pack,
    candidates,
    manual_value,
    manual_target,
    expected_original,
    expected_failure,
):
    """
    Given:
    - A rule's pack, the packs of its same-ID duplicates, and an optional manual original_pack_id.
    When:
    - Resolving the effective original pack.
    Then:
    - Ensure the expected original pack or failure kind is returned.
    """
    resolution = resolve_effective_original_pack(
        item_pack, candidates, manual_value, manual_target
    )

    assert resolution.original_pack_id == expected_original
    assert resolution.failure == expected_failure


class TestCheckerFindings:
    def test_valid_pair_is_exempt_from_both_sides(self):
        """
        Given:
        - A vendor rule and a Standard Connector copy with the same name and a marketplaces subset that includes
          platform.
        When:
        - Running the checker in all-files mode, and in list-files mode on each side separately.
        Then:
        - Ensure there are no findings, and that every run yields the same exempt pair (symmetric exemption).
        """
        vendor = FakeRule(FakePack(VENDOR))
        copy = FakeRule(FakePack(COPY, managed=True), marketplaces=COPY_MARKETPLACES)

        full_report = run_checker([vendor, copy])
        vendor_side = run_checker([vendor, copy], file_paths=[str(vendor.path)])
        copy_side = run_checker([vendor, copy], file_paths=[str(copy.path)])

        assert not full_report.original_findings
        assert not full_report.match_findings
        assert (
            full_report.valid_pair_ids
            == vendor_side.valid_pair_ids
            == copy_side.valid_pair_ids
            == {pair(vendor, copy)}
        )

    def test_vendor_vendor_is_not_a_standard_connector_group(self):
        """
        Given:
        - The same rule in two original (non-managed) packs.
        When:
        - Running the checker.
        Then:
        - Ensure GR119 does not report (plain duplicates are left to GR105) and the pair is not exempt.
        """
        report = run_checker(
            [FakeRule(FakePack("VendorA")), FakeRule(FakePack("VendorB"))]
        )

        assert report == StandardConnectorReport([], [], set())

    @pytest.mark.parametrize(
        "pack_ids, managed_flags",
        [
            pytest.param(["CopyA", "CopyB"], [True, True], id="managed-managed"),
            pytest.param(
                [VENDOR, "CopyA", "CopyB"],
                [False, True, True],
                id="two-copies-one-original",
            ),
        ],
    )
    def test_bad_composition_is_reported(self, pack_ids, managed_flags):
        """
        Given:
        - A group with a copy pack that does not have exactly one original and one copy.
        When:
        - Running the checker.
        Then:
        - Ensure a GR119 composition finding is reported on every item of the group, and nothing is exempt.
        """
        rules = [
            FakeRule(FakePack(pack_id, managed=managed), marketplaces=COPY_MARKETPLACES)
            for pack_id, managed in zip(pack_ids, managed_flags)
        ]

        report = run_checker(rules)

        assert finding_pack_ids(report.original_findings) == sorted(pack_ids)
        assert "exactly one original pack" in report.original_findings[0].message
        assert not report.valid_pair_ids

    def test_same_pack_duplicate_is_not_exempt(self):
        """
        Given:
        - Two active-together files of one rule in the vendor pack, and a valid copy.
        When:
        - Running the checker.
        Then:
        - Ensure the same-pack pair is never exempt (it stays a GR105 error).
        """
        vendor_a = FakeRule(FakePack(VENDOR), file_name="rule_a.yml")
        vendor_b = FakeRule(vendor_a.in_pack, file_name="rule_b.yml")
        copy = FakeRule(FakePack(COPY, managed=True), marketplaces=COPY_MARKETPLACES)

        report = run_checker([vendor_a, vendor_b, copy])

        assert pair(vendor_a, vendor_b) not in report.valid_pair_ids

    @pytest.mark.parametrize(
        "copy_name, copy_marketplaces, expected_reason",
        [
            pytest.param(
                "Renamed", COPY_MARKETPLACES, "name is 'Renamed'", id="name-mismatch"
            ),
            pytest.param(
                "Shared Rule",
                [MarketplaceVersions.PLATFORM, MarketplaceVersions.XSOAR],
                "are not a subset",
                id="marketplaces-not-subset",
            ),
            pytest.param(
                "Shared Rule",
                [MarketplaceVersions.MarketplaceV2],
                "must include 'platform'",
                id="missing-platform",
            ),
        ],
    )
    def test_copy_mismatch_is_reported_on_both_sides(
        self, copy_name, copy_marketplaces, expected_reason
    ):
        """
        Given:
        - A resolved copy whose name or marketplaces do not match its original.
        When:
        - Running the checker.
        Then:
        - Ensure GR120 reports on both the copy and the original, and the pair is not exempt.
        """
        vendor = FakeRule(FakePack(VENDOR))
        copy = FakeRule(
            FakePack(COPY, managed=True), name=copy_name, marketplaces=copy_marketplaces
        )

        report = run_checker([vendor, copy])

        assert finding_pack_ids(report.match_findings) == [COPY, VENDOR]
        assert all(
            expected_reason in finding.message for finding in report.match_findings
        )
        assert not report.original_findings
        assert not report.valid_pair_ids

    def test_manual_value_without_duplicate_is_reported(self):
        """
        Given:
        - A copy with a manual original_pack_id pointing to an existing original pack that does not hold the rule.
        When:
        - Running the checker.
        Then:
        - Ensure a GR119 "no matching item" finding is reported on the copy.
        """
        copy = FakeRule(
            FakePack(COPY, managed=True),
            marketplaces=COPY_MARKETPLACES,
            original_pack_id=VENDOR,
        )

        report = run_checker([copy], extra_packs=[FakePack(VENDOR)])

        assert finding_pack_ids(report.original_findings) == [COPY]
        assert (
            "has no ModelingRule with ID 'SharedRule'"
            in report.original_findings[0].message
        )

    def test_manual_value_pointing_to_managed_pack_is_reported_and_not_exempt(self):
        """
        Given:
        - A vendor rule, and a copy whose manual original_pack_id points to another managed pack.
        When:
        - Running the checker.
        Then:
        - Ensure GR119 reports the copy, and the vendor/copy pair is not exempt from either side.
        """
        vendor = FakeRule(FakePack(VENDOR))
        copy = FakeRule(
            FakePack(COPY, managed=True),
            marketplaces=COPY_MARKETPLACES,
            original_pack_id="OtherCopy",
        )

        report = run_checker(
            [vendor, copy], extra_packs=[FakePack("OtherCopy", managed=True)]
        )

        assert finding_pack_ids(report.original_findings) == [COPY]
        assert (
            "points to a managed or managed-variant pack"
            in report.original_findings[0].message
        )
        assert not report.valid_pair_ids

    def test_region_separated_original_is_ignored(self):
        """
        Given:
        - A copy with a manual original_pack_id, whose original rule is active only in another region.
        When:
        - Running the checker with regional rules.
        Then:
        - Ensure the region-separated original is not counted, so GR119 reports "no matching item".
        """
        vendor = FakeRule(FakePack(VENDOR), supported_features=["feat_eu"])
        copy = FakeRule(
            FakePack(COPY, managed=True),
            marketplaces=COPY_MARKETPLACES,
            original_pack_id=VENDOR,
            supported_features=["feat_us"],
        )

        report = run_checker([vendor, copy], regional_rules=RULES)

        assert finding_pack_ids(report.original_findings) == [COPY]
        assert "has no ModelingRule" in report.original_findings[0].message
        assert not report.valid_pair_ids

    def test_file_issue_on_copy_blocks_the_exemption(self):
        """
        Given:
        - A copy that resolves automatically, but whose YAML has an empty original_pack_id key.
        When:
        - Running the checker.
        Then:
        - Ensure the pair is not exempt (fail closed: the MC103 issue keeps GR105 failing).
        """
        vendor = FakeRule(FakePack(VENDOR))
        copy = FakeRule(
            FakePack(COPY, managed=True),
            marketplaces=COPY_MARKETPLACES,
            raw_data={ORIGINAL_PACK_ID_KEY: ""},
        )

        report = run_checker([vendor, copy])

        assert not report.valid_pair_ids

    def test_list_files_without_paths_does_not_query(self):
        """
        Given:
        - List-files mode with no rule or pack paths.
        When:
        - Running the checker.
        Then:
        - Ensure the graph is not queried and the report is empty.
        """
        graph = FakeGraph([])

        report = StandardConnectorRuleChecker(graph, None).check(
            [], [], validate_all_files=False
        )  # type: ignore[arg-type]

        assert graph.calls == 0
        assert report == StandardConnectorReport([], [], set())


@pytest.mark.parametrize(
    "raw_data, content_type, pack, expected",
    [
        pytest.param(
            {}, ContentType.MODELING_RULE, FakePack(COPY, True), None, id="key-absent"
        ),
        pytest.param(
            {ORIGINAL_PACK_ID_KEY: " "},
            ContentType.MODELING_RULE,
            FakePack(COPY, True),
            "empty",
            id="empty",
        ),
        pytest.param(
            {ORIGINAL_PACK_ID_KEY: VENDOR},
            ContentType.ASSETS_MODELING_RULE,
            FakePack(COPY, True),
            "only on Modeling Rules and Parsing Rules",
            id="assets-modeling-rule",
        ),
        pytest.param(
            {ORIGINAL_PACK_ID_KEY: "Other"},
            ContentType.PARSING_RULE,
            FakePack(VENDOR),
            "only in a managed",
            id="non-managed-pack",
        ),
        pytest.param(
            {ORIGINAL_PACK_ID_KEY: COPY},
            ContentType.MODELING_RULE,
            FakePack(COPY, True),
            "own pack",
            id="own-pack-id",
        ),
        pytest.param(
            {ORIGINAL_PACK_ID_KEY: VENDOR},
            ContentType.PARSING_RULE,
            FakePack(COPY, True),
            None,
            id="valid",
        ),
    ],
)
def test_original_pack_id_file_issue(raw_data, content_type, pack, expected):
    """
    Given:
    - A rule whose raw YAML may carry an original_pack_id key, in a managed or non-managed pack.
    When:
    - Running the file-only checks of ticket validation 4.
    Then:
    - Ensure the first failing reason is returned, or None when the key is absent or valid.
    """
    rule = FakeRule(pack, content_type=content_type, raw_data=raw_data)

    issue = get_original_pack_id_file_issue(rule, pack)  # type: ignore[arg-type]

    if expected is None:
        assert issue is None
    else:
        assert expected in issue


def test_split_rule_check_paths():
    """
    Given:
    - A modeling rule, a parsing rule, a pack and a non-rule item.
    When:
    - Splitting them into rule file paths and pack path prefixes.
    Then:
    - Ensure rules go to file paths, the pack goes to pack prefixes with a trailing slash, and other items are skipped.
    """
    pack = FakePack(VENDOR)
    modeling_rule = FakeRule(pack)
    parsing_rule = FakeRule(
        pack, content_type=ContentType.PARSING_RULE, file_name="parsing.yml"
    )
    other_item = FakeRule(pack, content_type=ContentType.SCRIPT, file_name="script.yml")

    file_paths, pack_paths = split_rule_check_paths(
        [modeling_rule, parsing_rule, pack, other_item]
    )  # type: ignore[list-item]

    assert file_paths == [str(modeling_rule.path), str(parsing_rule.path)]
    assert pack_paths == [f"Packs/{VENDOR}/"]
