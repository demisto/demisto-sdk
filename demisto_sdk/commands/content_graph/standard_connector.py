"""Shared "effective original pack" resolution for Standard Connector Modeling and Parsing Rules.

A Standard Connector (copy) pack is a managed, non-variant pack that duplicates rules of an original (non-managed,
non-variant) pack. Both the dump-time resolver (``ContentDTO.resolve_original_pack_ids``) and the Standard Connector
validations use this module, so they apply the same rules.
"""

from enum import Enum
from typing import Dict, Iterable, NamedTuple, Optional, Tuple

from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.validate.tools import get_platform_managed_and_source

# Content types that may be duplicated by a Standard Connector pack (assets modeling rules excluded).
STANDARD_CONNECTOR_RULE_TYPES: Tuple[ContentType, ...] = (
    ContentType.MODELING_RULE,
    ContentType.PARSING_RULE,
)


def is_platform_managed(pack: Pack) -> bool:
    """Managed status for the platform marketplace (``managed:platform`` wins over ``managed``)."""
    return get_platform_managed_and_source(pack)[0]


def is_original_pack(pack: Pack) -> bool:
    """A pack that may hold the original of a Standard Connector rule: not managed and not a managed variant."""
    return not pack.is_managed_variant and not is_platform_managed(pack)


def is_copy_pack(pack: Pack) -> bool:
    """A Standard Connector pack: managed and not a managed variant."""
    return not pack.is_managed_variant and is_platform_managed(pack)


class OriginalPackFailure(str, Enum):
    NOT_A_COPY = "not_a_copy"  # the item's pack is not a copy pack
    NO_CANDIDATE = "no_candidate"  # no other non-variant pack holds the rule
    ONLY_COPY_CANDIDATES = (
        "only_copy_candidates"  # candidates exist, all are copy packs
    )
    MULTIPLE_ORIGINALS = (
        "multiple_originals"  # more than one original pack holds the rule
    )
    MANUAL_IS_OWN_PACK = "manual_is_own_pack"
    MANUAL_PACK_NOT_FOUND = "manual_pack_not_found"
    MANUAL_PACK_NOT_ORIGINAL = (
        "manual_pack_not_original"  # managed or managed-variant target
    )
    MANUAL_NO_MATCHING_ITEM = (
        "manual_no_matching_item"  # target holds no active-together item
    )


class OriginalPackResolution(NamedTuple):
    original_pack_id: Optional[str]
    failure: Optional[OriginalPackFailure]
    candidate_pack_ids: Tuple[
        str, ...
    ]  # sorted, non-variant, other than the item's own pack
    original_candidate_ids: Tuple[str, ...]  # sorted subset that are original packs


def _non_variant_candidates(
    item_pack: Pack, candidate_packs: Iterable[Pack]
) -> Dict[str, Pack]:
    """``{pack_id: pack}`` for the candidates, deduplicated by ``object_id``, without managed-variant packs and the item's own pack."""
    return {
        pack.object_id: pack
        for pack in candidate_packs
        if not pack.is_managed_variant and pack.object_id != item_pack.object_id
    }


def _resolve_manual(
    item_pack: Pack,
    manual_original_pack_id: str,
    manual_target_pack: Optional[Pack],
    original_candidate_ids: Tuple[str, ...],
) -> Tuple[Optional[str], Optional[OriginalPackFailure]]:
    """Validates a manual ``original_pack_id``: returns ``(original_pack_id, None)`` or ``(None, failure)``."""
    if manual_original_pack_id == item_pack.object_id:
        return None, OriginalPackFailure.MANUAL_IS_OWN_PACK
    if manual_target_pack is None:
        return None, OriginalPackFailure.MANUAL_PACK_NOT_FOUND
    if not is_original_pack(manual_target_pack):
        return None, OriginalPackFailure.MANUAL_PACK_NOT_ORIGINAL
    if manual_original_pack_id not in original_candidate_ids:
        return None, OriginalPackFailure.MANUAL_NO_MATCHING_ITEM
    return manual_original_pack_id, None


def _resolve_automatic(
    candidate_pack_ids: Tuple[str, ...], original_candidate_ids: Tuple[str, ...]
) -> Tuple[Optional[str], Optional[OriginalPackFailure]]:
    """Picks the single original candidate: returns ``(original_pack_id, None)`` or ``(None, failure)``."""
    if not candidate_pack_ids:
        return None, OriginalPackFailure.NO_CANDIDATE
    if not original_candidate_ids:
        return None, OriginalPackFailure.ONLY_COPY_CANDIDATES
    if len(original_candidate_ids) == 1:
        return original_candidate_ids[0], None
    return None, OriginalPackFailure.MULTIPLE_ORIGINALS


def resolve_effective_original_pack(
    item_pack: Pack,
    candidate_packs: Iterable[Pack],
    manual_original_pack_id: Optional[str] = None,
    manual_target_pack: Optional[Pack] = None,
) -> OriginalPackResolution:
    """Resolves the effective original pack of a Standard Connector rule.

    Args:
        item_pack: The pack that holds the rule.
        candidate_packs: The packs of the other items with the same content type and ID (supplied by the caller).
        manual_original_pack_id: The manual ``original_pack_id`` of the rule, if set.
        manual_target_pack: The pack whose ``object_id`` equals ``manual_original_pack_id``, if it exists.

    Returns:
        The resolved original pack ID, or the failure kind, with the candidate pack IDs that were considered.
    """
    if not is_copy_pack(item_pack):
        return OriginalPackResolution(None, OriginalPackFailure.NOT_A_COPY, (), ())

    candidates = _non_variant_candidates(item_pack, candidate_packs)
    candidate_pack_ids = tuple(sorted(candidates))
    original_candidate_ids = tuple(
        pack_id
        for pack_id in candidate_pack_ids
        if is_original_pack(candidates[pack_id])
    )

    if manual_original_pack_id is not None:
        original_pack_id, failure = _resolve_manual(
            item_pack,
            manual_original_pack_id,
            manual_target_pack,
            original_candidate_ids,
        )
    else:
        original_pack_id, failure = _resolve_automatic(
            candidate_pack_ids, original_candidate_ids
        )
    return OriginalPackResolution(
        original_pack_id, failure, candidate_pack_ids, original_candidate_ids
    )
