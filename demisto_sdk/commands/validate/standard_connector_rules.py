"""Standard Connector rule checks shared by the GR105 exemption, GR119 and GR120.

A Standard Connector (copy) pack may duplicate a Modeling Rule or a Parsing Rule of exactly one original pack.
This module checks every such group in the content graph once and reports:

* ``original_findings`` (GR119): the group composition (one original, at most one copy) and the existence checks
  of a manual ``original_pack_id``.
* ``match_findings`` (GR120): a copy whose name or marketplaces do not match its original.
* ``valid_pair_ids``: the ``{database_id, database_id}`` pairs that pass all the checks, and that GR105 therefore
  does not report. Both directions of a pair produce the same ``frozenset``, so the exemption is symmetric.

Any doubt leaves a pair out of ``valid_pair_ids``, so GR105 keeps reporting it.
"""

from typing import (
    Dict,
    FrozenSet,
    Iterable,
    List,
    NamedTuple,
    Optional,
    Sequence,
    Set,
    Tuple,
    cast,
)

from demisto_sdk.commands.common.constants import MarketplaceVersions
from demisto_sdk.commands.common.regional_rules import RegionalRules
from demisto_sdk.commands.common.tools import get_relative_path_from_packs_dir
from demisto_sdk.commands.content_graph.common import ORIGINAL_PACK_ID_KEY, ContentType
from demisto_sdk.commands.content_graph.interface.graph import (
    ContentGraphInterface,
    RuleDuplicatesWithPacks,
)
from demisto_sdk.commands.content_graph.objects.base_content import (
    BaseContent,
    BaseNode,
)
from demisto_sdk.commands.content_graph.objects.content_item import ContentItem
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.content_graph.standard_connector import (
    STANDARD_CONNECTOR_RULE_TYPES,
    OriginalPackFailure,
    is_copy_pack,
    is_original_pack,
    resolve_effective_original_pack,
)
from demisto_sdk.commands.validate.tools import get_colliding_regions

# A rule item together with its (non-variant) pack.
RuleWithPack = Tuple[ContentItem, Pack]

# Manual original_pack_id failures reported by GR119. NOT_A_COPY and MANUAL_IS_OWN_PACK are file-only checks (MC103),
# and the automatic failures are covered by the composition check.
REPORTED_MANUAL_FAILURES: FrozenSet[OriginalPackFailure] = frozenset(
    {
        OriginalPackFailure.MANUAL_PACK_NOT_FOUND,
        OriginalPackFailure.MANUAL_PACK_NOT_ORIGINAL,
        OriginalPackFailure.MANUAL_NO_MATCHING_ITEM,
    }
)


class StandardConnectorFinding(NamedTuple):
    content_item: ContentItem
    message: str


class StandardConnectorReport(NamedTuple):
    original_findings: List[StandardConnectorFinding]  # GR119
    match_findings: List[StandardConnectorFinding]  # GR120
    valid_pair_ids: Set[
        FrozenSet[str]
    ]  # {database_id, database_id} pairs exempt from GR105


def get_pair_id(item_a: BaseNode, item_b: BaseNode) -> Optional[FrozenSet[str]]:
    """The order-independent ID of a pair of graph items, or None when either item has no database ID."""
    if item_a.database_id is None or item_b.database_id is None:
        return None
    return frozenset({item_a.database_id, item_b.database_id})


def split_rule_check_paths(
    content_items: Iterable[BaseContent],
) -> Tuple[List[str], List[str]]:
    """Repo-relative rule file paths, and pack directory prefixes ("Packs/X/") for changed packs."""
    file_paths: List[str] = []
    pack_paths: List[str] = []
    for content_item in content_items:
        relative_path = get_relative_path_from_packs_dir(str(content_item.path))
        if content_item.content_type in STANDARD_CONNECTOR_RULE_TYPES:
            file_paths.append(relative_path)
        elif content_item.content_type == ContentType.PACK:
            pack_paths.append(f"{relative_path.rstrip('/')}/")
    return file_paths, pack_paths


def get_original_pack_id_file_issue(
    content_item: ContentItem, pack: Optional[Pack]
) -> Optional[str]:
    """The file-only checks of ticket validation 4 (MC103), or None when the YAML has no original_pack_id key.

    The raw YAML is read because the parser turns an empty value into None.
    """
    data = content_item.data
    if not isinstance(data, dict) or ORIGINAL_PACK_ID_KEY not in data:
        return None
    value = data[ORIGINAL_PACK_ID_KEY]
    if value is None or not str(value).strip():
        return "the value is empty"
    if content_item.content_type not in STANDARD_CONNECTOR_RULE_TYPES:
        return "it is allowed only on Modeling Rules and Parsing Rules"
    if pack is None or not is_copy_pack(pack):
        return "it is allowed only in a managed (Standard Connector) pack"
    if str(value) == pack.object_id:
        return f"it must not point to the item's own pack '{pack.object_id}'"
    return None


def get_copy_mismatch_reasons(
    copy_item: ContentItem, original_item: ContentItem
) -> List[str]:
    """Ticket validation 3: the reasons why a copy does not match its original (empty when it matches)."""
    reasons: List[str] = []
    if copy_item.name != original_item.name:
        reasons.append(
            f"the copy's name is '{copy_item.name}' but the original's name is '{original_item.name}'"
        )
    copy_marketplaces = set(copy_item.marketplaces)
    original_marketplaces = set(original_item.marketplaces)
    if not copy_marketplaces <= original_marketplaces:
        reasons.append(
            f"the copy's marketplaces {_format_ids(copy_marketplaces)} are not a subset of the original's "
            f"marketplaces {_format_ids(original_marketplaces)}"
        )
    if MarketplaceVersions.PLATFORM not in copy_marketplaces:
        reasons.append(
            f"the copy's marketplaces must include '{MarketplaceVersions.PLATFORM.value}'"
        )
    return reasons


def _format_ids(values: Iterable[str]) -> str:
    """Formats IDs (pack IDs, marketplaces) as a sorted, bracketed list: ``[a, b]``."""
    return f"[{', '.join(sorted(str(value) for value in values))}]"


def _relative_path(item: BaseContent) -> str:
    return get_relative_path_from_packs_dir(str(item.path))


def _get_composition_issue(group_packs: Dict[str, Pack]) -> Optional[str]:
    """Ticket validation 2: a group that contains a copy must have exactly one original and one copy."""
    originals = [
        pack_id for pack_id, pack in group_packs.items() if is_original_pack(pack)
    ]
    copies = [pack_id for pack_id, pack in group_packs.items() if is_copy_pack(pack)]
    if not copies or (len(originals) == 1 and len(copies) == 1):
        return None
    return (
        f"it is shared by the original pack(s) {_format_ids(originals)} and the Standard Connector pack(s) "
        f"{_format_ids(copies)}. A Standard Connector rule must have exactly one original pack and at most one "
        "Standard Connector copy."
    )


def _get_manual_failure_reason(
    failure: OriginalPackFailure, manual_value: Optional[str], item: ContentItem
) -> str:
    """The GR119 reason for a manual original_pack_id that failed the existence checks of ticket validation 4."""
    if failure == OriginalPackFailure.MANUAL_PACK_NOT_FOUND:
        return f"original_pack_id '{manual_value}' does not match any pack in the repository."
    if failure == OriginalPackFailure.MANUAL_PACK_NOT_ORIGINAL:
        return (
            f"original_pack_id '{manual_value}' points to a managed or managed-variant pack. "
            "It must point to a non-managed, non-variant pack."
        )
    return (
        f"original_pack_id '{manual_value}' points to a pack that has no {item.content_type.value} with ID "
        f"'{item.object_id}' that is active together with this item."
    )


def _get_group_packs(
    item_pack: Pack, duplicates: Sequence[RuleWithPack]
) -> Dict[str, Pack]:
    """``{pack_id: pack}`` for the item's pack and the packs of its other-pack duplicates."""
    group_packs = {item_pack.object_id: item_pack}
    group_packs.update({pack.object_id: pack for _, pack in duplicates})
    return group_packs


def _copy_resolves_to(
    copy_item: ContentItem,
    copy_pack: Pack,
    original_pack: Pack,
    group_packs: Dict[str, Pack],
) -> bool:
    """Whether the copy's effective original, resolved from the copy's side, is ``original_pack``.

    A manual value is accepted only when it points to ``original_pack``; any other value leaves the pair unresolved.
    """
    manual_value = getattr(copy_item, "original_pack_id", None)
    if manual_value is not None and manual_value != original_pack.object_id:
        return False
    candidates = [
        pack for pack_id, pack in group_packs.items() if pack_id != copy_pack.object_id
    ]
    resolution = resolve_effective_original_pack(
        copy_pack,
        candidates,
        manual_value,
        original_pack if manual_value is not None else None,
    )
    return resolution.original_pack_id == original_pack.object_id


class StandardConnectorRuleChecker:
    """Checks Standard Connector Modeling/Parsing Rule groups in the content graph (ticket validations 1-4)."""

    def __init__(
        self, graph: ContentGraphInterface, rules: Optional[RegionalRules]
    ) -> None:
        self.graph = graph
        self.rules = rules

    def check(
        self, file_paths: List[str], pack_paths: List[str], validate_all_files: bool
    ) -> StandardConnectorReport:
        """Runs the checks over the rules in ``file_paths`` / ``pack_paths``, or over all rules."""
        report = StandardConnectorReport([], [], set())
        if not validate_all_files and not file_paths and not pack_paths:
            return report
        rows = self.graph.get_rule_duplicates_with_packs(
            list(STANDARD_CONNECTOR_RULE_TYPES),
            file_paths,
            pack_paths,
            validate_all_files,
        )
        for row in rows:
            self._check_row(row, report)
        return report

    def _get_other_pack_duplicates(
        self, row: RuleDuplicatesWithPacks
    ) -> List[RuleWithPack]:
        """The duplicates in other packs that are active together with the item, including the region filter.

        Same-pack duplicates are left to GR105.
        """
        item = cast(ContentItem, row.item)
        return [
            (cast(ContentItem, duplicate), cast(Pack, duplicate_pack))
            for duplicate, duplicate_pack in row.duplicates
            if duplicate_pack.object_id != row.item_pack.object_id
            and get_colliding_regions(item, cast(ContentItem, duplicate), self.rules)
            is not None
        ]

    def _check_row(
        self, row: RuleDuplicatesWithPacks, report: StandardConnectorReport
    ) -> None:
        item = cast(ContentItem, row.item)
        item_pack = cast(Pack, row.item_pack)
        duplicates = self._get_other_pack_duplicates(row)
        group_packs = _get_group_packs(item_pack, duplicates)

        composition_issue = _get_composition_issue(group_packs) if duplicates else None
        if composition_issue:
            report.original_findings.append(
                StandardConnectorFinding(item, composition_issue)
            )
        composition_ok = composition_issue is None

        if is_copy_pack(item_pack):
            manual_target_pack = cast(Optional[Pack], row.manual_target_pack)
            self._check_copy_item(
                item, item_pack, duplicates, manual_target_pack, composition_ok, report
            )
        elif composition_ok and is_original_pack(item_pack):
            self._check_original_item(item, item_pack, duplicates, group_packs, report)

    def _check_copy_item(
        self,
        item: ContentItem,
        item_pack: Pack,
        duplicates: List[RuleWithPack],
        manual_target_pack: Optional[Pack],
        composition_ok: bool,
        report: StandardConnectorReport,
    ) -> None:
        """The item is a copy: resolve its effective original and compare it with the original's items."""
        manual_value = getattr(item, "original_pack_id", None)
        resolution = resolve_effective_original_pack(
            item_pack,
            [pack for _, pack in duplicates],
            manual_value,
            manual_target_pack,
        )
        failure = resolution.failure
        if failure is not None and failure in REPORTED_MANUAL_FAILURES:
            reason = _get_manual_failure_reason(failure, manual_value, item)
            report.original_findings.append(StandardConnectorFinding(item, reason))
            return
        if resolution.original_pack_id is None or not composition_ok:
            return
        for original_item, original_pack in duplicates:
            if original_pack.object_id == resolution.original_pack_id:
                self._check_pair(
                    item,
                    item_pack,
                    original_item,
                    original_pack,
                    report,
                    report_on_copy=True,
                )

    def _check_original_item(
        self,
        item: ContentItem,
        item_pack: Pack,
        duplicates: List[RuleWithPack],
        group_packs: Dict[str, Pack],
        report: StandardConnectorReport,
    ) -> None:
        """The item is an original: check each copy that resolves to the item's pack from the copy's side."""
        for copy_item, copy_pack in duplicates:
            if is_copy_pack(copy_pack) and _copy_resolves_to(
                copy_item, copy_pack, item_pack, group_packs
            ):
                self._check_pair(
                    copy_item, copy_pack, item, item_pack, report, report_on_copy=False
                )

    @staticmethod
    def _check_pair(
        copy_item: ContentItem,
        copy_pack: Pack,
        original_item: ContentItem,
        original_pack: Pack,
        report: StandardConnectorReport,
        report_on_copy: bool,
    ) -> None:
        """Compares a resolved copy/original pair: a mismatch is a GR120 finding, a clean pair is exempt from GR105.

        The finding is attributed to the item under validation (``report_on_copy`` tells which side that is).
        """
        reasons = "; ".join(get_copy_mismatch_reasons(copy_item, original_item))
        if reasons:
            if report_on_copy:
                message = (
                    f"it does not match its original in pack '{original_pack.object_id}' "
                    f"({_relative_path(original_item)}): {reasons}."
                )
                report.match_findings.append(
                    StandardConnectorFinding(copy_item, message)
                )
            else:
                message = (
                    f"its Standard Connector copy in pack '{copy_pack.object_id}' "
                    f"({_relative_path(copy_item)}) does not match it: {reasons}."
                )
                report.match_findings.append(
                    StandardConnectorFinding(original_item, message)
                )
            return
        if get_original_pack_id_file_issue(copy_item, copy_pack) is not None:
            return
        pair_id = get_pair_id(copy_item, original_item)
        if pair_id is not None:
            report.valid_pair_ids.add(pair_id)
