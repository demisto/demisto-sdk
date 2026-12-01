import shutil
import time
from collections import defaultdict
from functools import lru_cache
from multiprocessing.pool import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import tqdm
from pydantic import BaseModel, DirectoryPath

from demisto_sdk.commands.common.constants import MarketplaceVersions
from demisto_sdk.commands.common.content_constant_paths import CONTENT_PATH
from demisto_sdk.commands.common.cpu_count import cpu_count
from demisto_sdk.commands.common.handlers import JSON_Handler
from demisto_sdk.commands.common.logger import logger
from demisto_sdk.commands.content_graph.common import (
    ContentType,
    PackDestination,
)
from demisto_sdk.commands.content_graph.objects.connector import Connector
from demisto_sdk.commands.content_graph.objects.modeling_rule import ModelingRule
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.content_graph.objects.parsing_rule import ParsingRule
from demisto_sdk.commands.content_graph.parsers.repository import RepositoryParser

json = JSON_Handler()

USE_MULTIPROCESSING = False  # toggle this for better debugging

# Content types that get a generated ``original_pack_id`` when duplicated by a managed pack.
ORIGINAL_PACK_ID_CONTENT_TYPES = (ContentType.MODELING_RULE, ContentType.PARSING_RULE)
OriginalPackIdRule = Union[ModelingRule, ParsingRule]
RuleIndex = Dict[Tuple[ContentType, str], List[Tuple[OriginalPackIdRule, Pack]]]


@lru_cache
def from_path(
    path: Path = CONTENT_PATH,
    packs_to_parse: Optional[Tuple[str]] = None,
    connectors_to_parse: Optional[Tuple[str, ...]] = None,
):
    """
    Returns a ContentDTO object with all the packs and connectors of the content repository.

    This function is outside of the class for better caching.
    The class function uses this function so the behavior is the same.

    Narrowing matrix (must stay symmetric for packs and connectors):
        - no packs filter, no connectors filter  -> parse ALL packs + ALL connectors
        - packs filter,    no connectors filter  -> parse those packs, no connectors
        - no packs filter, connectors filter     -> parse no packs, those connectors
        - both filters                           -> parse those packs + those connectors

    Args:
        path: Repository root.
        packs_to_parse: Optional subset of pack names. When omitted *and*
            ``connectors_to_parse`` is also omitted, all packs are parsed.
            When ``connectors_to_parse`` is provided but ``packs_to_parse`` is
            not, no packs are parsed.
        connectors_to_parse: Optional subset of connector directory names. When
            omitted *and* ``packs_to_parse`` is also omitted, all connectors
            under ``connectors/`` are parsed. When ``packs_to_parse`` is
            provided but ``connectors_to_parse`` is not, no connectors are
            parsed (callers that want a partial update of both must pass both
            explicitly, mirroring the pack-narrowing semantics).
    """
    repo_parser = RepositoryParser(path)
    if packs_to_parse:
        packs = tuple(repo_parser.iter_packs(packs_to_parse))
    elif connectors_to_parse is not None:
        # connectors-only narrowing: do not parse any packs
        packs = ()
    else:
        # full scan only when both filters are unset
        packs = tuple(repo_parser.iter_packs(None))

    if connectors_to_parse is not None:
        connectors = tuple(repo_parser.iter_connectors(connectors_to_parse))
    elif not packs_to_parse:
        connectors = tuple(repo_parser.iter_connectors())
    else:
        connectors = ()
    with tqdm.tqdm(
        total=len(packs) + len(connectors),
        unit="items",
        desc="Parsing packs and connectors",
        position=0,
        leave=True,
    ) as progress_bar:
        repo_parser.parse(
            packs_to_parse=packs,
            progress_bar=progress_bar,
            connectors_to_parse=connectors,
        )
    return ContentDTO.from_orm(repo_parser)


class ContentDTO(BaseModel):
    path: DirectoryPath = Path(CONTENT_PATH)  # type: ignore
    packs: List[Pack]
    connectors: List[Connector] = []

    @staticmethod
    def from_path(
        path: Path = CONTENT_PATH,
        packs_to_parse: Optional[Tuple[str, ...]] = None,
        connectors_to_parse: Optional[Tuple[str, ...]] = None,
    ):
        """
        Returns a ContentDTO object with all the packs and connectors of the content repository.
        """
        return from_path(path, packs_to_parse, connectors_to_parse)

    def dump(
        self,
        dir: DirectoryPath,
        marketplace: MarketplaceVersions,
        zip: bool = True,
        packs_to_dump: Optional[list] = None,
        output_stem: str = "content_packs",  # without extension
        destination: Optional[PackDestination] = None,
        *,
        should_resolve_original_pack_ids: bool = True,
        **kwargs,
    ):
        """Dump all packs, or only those matching ``destination``; ``kwargs`` (e.g. ``strip_internal``) are forwarded to ``Pack.dump``.

        ``should_resolve_original_pack_ids`` controls whether ``original_pack_id`` is computed for managed packs' rules.
        Keep it True for the full-repo CI artifacts flow; pass False for single-pack / user upload flows.
        """
        # Must run over ALL packs, before any filtering, so the original pack is found even when it is not dumped.
        if should_resolve_original_pack_ids:
            self.resolve_original_pack_ids()
        dir.mkdir(parents=True, exist_ok=True)
        logger.debug(f"Got packs to dump: {packs_to_dump}")
        packs_to_dump = (
            [pack for pack in self.packs if pack.object_id in packs_to_dump]
            if packs_to_dump is not None
            else self.packs
        )

        if destination is not None:
            packs_to_dump = [
                pack for pack in packs_to_dump if pack.destination == destination
            ]

        if not packs_to_dump:
            logger.debug("didn't got packs to dump, skipping")
            return

        logger.debug(
            f"Starting repository dump for packs: {[pack.object_id for pack in packs_to_dump]}"
        )
        start_time = time.time()
        if USE_MULTIPROCESSING:
            # Pool.starmap can't forward **kwargs, so we rebuild the args
            # tuple including only positional arguments. ``Pack.dump`` accepts
            # ``**kwargs`` (e.g. ``strip_internal``, ``tpb``), so we pass them
            # via ``functools.partial`` instead.
            from functools import partial

            dump_fn = partial(Pack.dump, **kwargs)
            with Pool(processes=cpu_count()) as pool:
                pool.starmap(
                    dump_fn,
                    (
                        (pack, self._artifact_path(dir, pack), marketplace)
                        for pack in packs_to_dump
                    ),
                )

        else:
            for pack in packs_to_dump:
                pack.dump(
                    self._artifact_path(dir, pack),
                    marketplace,
                    **kwargs,
                )

        time_taken = time.time() - start_time
        logger.debug(f"Repository dump ended. Took {time_taken} seconds")

        if zip:
            shutil.make_archive(str(dir.parent / output_stem), "zip", dir)
            shutil.rmtree(dir)

    def resolve_original_pack_ids(self) -> None:
        """Sets ``original_pack_id`` on modeling/parsing rules of managed packs that duplicate a rule of another pack.

        Only the in-memory model is set; ``prepare_for_upload`` writes it into the dumped YAML when the YAML lacks the key.
        A manual value is never recomputed, derived twins are never a source or a target, and an item shared by more
        than one pack (e.g. with a twin) is never mutated, so the value cannot leak into another pack's dump.
        Idempotent: a resolved item is skipped on the next call.
        """
        packs_by_item = self._packs_by_rule_identity()
        index = self._non_derived_rule_index()
        for pack in self.packs:
            if not pack.managed or getattr(pack, "is_derived", False):
                continue
            for item in self._original_pack_id_rules(pack):
                if item.original_pack_id or len(packs_by_item[id(item)]) > 1:
                    continue
                self._resolve_original_pack_id(
                    item, pack, index[(item.content_type, item.object_id)]
                )

    @staticmethod
    def _original_pack_id_rules(pack: Pack) -> List[OriginalPackIdRule]:
        """The pack's modeling and parsing rules (assets modeling rules excluded)."""
        return [
            item
            for item in pack.content_items
            if isinstance(item, (ModelingRule, ParsingRule))
            and item.content_type in ORIGINAL_PACK_ID_CONTENT_TYPES
        ]

    def _packs_by_rule_identity(self) -> Dict[int, Set[str]]:
        """``{id(item): {pack_id}}`` over every pack, twins included, to detect rule objects shared between packs."""
        packs_by_item: Dict[int, Set[str]] = defaultdict(set)
        for pack in self.packs:
            for item in self._original_pack_id_rules(pack):
                packs_by_item[id(item)].add(pack.object_id)
        return packs_by_item

    def _non_derived_rule_index(self) -> RuleIndex:
        """``{(content_type, object_id): [(item, pack)]}`` over non-derived packs, deduplicated by item identity."""
        index: RuleIndex = defaultdict(list)
        seen_items: Set[int] = set()
        for pack in self.packs:
            if getattr(pack, "is_derived", False):
                continue
            for item in self._original_pack_id_rules(pack):
                if id(item) in seen_items:
                    continue
                seen_items.add(id(item))
                index[(item.content_type, item.object_id)].append((item, pack))
        return index

    @staticmethod
    def _resolve_original_pack_id(
        item: OriginalPackIdRule,
        pack: Pack,
        same_id_entries: List[Tuple[OriginalPackIdRule, Pack]],
    ) -> None:
        """Sets ``item.original_pack_id`` when exactly one non-managed pack holds the same rule; otherwise leaves it unset."""
        candidate_packs = {
            other_pack.object_id: other_pack
            for other_item, other_pack in same_id_entries
            if other_item is not item and other_pack.object_id != pack.object_id
        }
        item_description = (
            f"{item.content_type.value} '{item.object_id}' in managed pack '{pack.object_id}'"
        )
        if not candidate_packs:
            logger.debug(
                f"No original pack found for {item_description}, original_pack_id is not set"
            )
            return
        non_managed_pack_ids = sorted(
            pack_id
            for pack_id, candidate_pack in candidate_packs.items()
            if not candidate_pack.managed
        )
        if len(non_managed_pack_ids) != 1:
            logger.warning(
                f"Cannot resolve original_pack_id for {item_description}: expected exactly one non-managed pack "
                f"among the candidate packs {sorted(candidate_packs)}, found {non_managed_pack_ids}. "
                f"Set original_pack_id manually in the item's YAML."
            )
            return
        item.original_pack_id = non_managed_pack_ids[0]
        logger.debug(
            f"Set original_pack_id='{item.original_pack_id}' on {item_description}"
        )

    @staticmethod
    def _artifact_path(output_dir: Path, pack: Pack) -> Path:
        """Artifact directory name for a pack: the derived id for a twin, else ``pack.path.name``."""
        if getattr(pack, "is_derived", False):
            return output_dir / pack.object_id
        return output_dir / pack.path.name

    def get_pack_destination_mapping(self) -> Dict[str, PackDestination]:
        """Returns ``{pack_id: destination}`` for all packs."""
        return {pack.object_id: pack.destination for pack in self.packs}

    def get_derived_pack_mapping(self) -> Dict[str, str]:
        """Returns ``{derived_pack_id: original_pack_id}`` for derived packs."""
        return {
            pack.object_id: pack.derived_from
            for pack in self.packs
            if getattr(pack, "is_derived", False) and pack.derived_from
        }

    def write_pack_destinations(
        self,
        output_path: Path,
        artifacts_dir: Optional[Path] = None,
        managed_artifacts_dir: Optional[Path] = None,
    ) -> None:
        """Write ``pack_destinations.json``: destination, ``current_version`` (empty -> None) and ``artifact_path`` rooted at the pack's dump dir."""
        entries: List[Dict[str, Any]] = []
        no_managed_artifacts = (
            artifacts_dir is not None and managed_artifacts_dir is None
        )
        for pack in self.packs:
            # Surfaced from the graph, with an empty value normalized to ``None``.
            graph_current_version = getattr(pack, "current_version", None)
            current_version: Optional[str] = (
                graph_current_version
                if isinstance(graph_current_version, str) and graph_current_version
                else None
            )
            entry: Dict[str, Any] = {
                "pack_id": pack.object_id,
                "pack_name": pack.name,
                "current_version": current_version,
                "destination": pack.destination.value.upper(),
                "source_path": str(pack.path),
                "is_derived": getattr(pack, "is_derived", False),
                "parent_pack_id": getattr(pack, "derived_from", None),
                "managed": pack.managed or False,
                "source": pack.source or "",
            }
            # Managed packs go to ``managed_artifacts_dir``, regular ones to ``artifacts_dir``; legacy calls fall back to the JSON's dir.
            base_dir: Optional[Path]
            if artifacts_dir is None:
                base_dir = output_path.parent
            elif pack.managed:
                base_dir = (
                    None
                    if managed_artifacts_dir is None
                    else managed_artifacts_dir.absolute()
                )
            else:
                base_dir = artifacts_dir.absolute()
            # Reuse ``dump()``'s helper so the recorded segment cannot drift from the real one.
            entry["artifact_path"] = (
                "" if base_dir is None else str(self._artifact_path(base_dir, pack))
            )
            if getattr(pack, "is_derived", False):
                entry["content_items"] = [
                    f"{ci.content_type.value}-{ci.object_id}"
                    for ci in pack.content_items
                    if pack._is_item_tightly_coupled(ci)
                ]
            entries.append(entry)

        if no_managed_artifacts:
            managed_count = sum(1 for pack in self.packs if pack.managed)
            if managed_count:
                logger.info(
                    f"No managed_artifacts_dir supplied: {managed_count} managed packs written with an empty artifact_path"
                )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            f.write(json.dumps({"packs": entries}, indent=2))
        logger.info(
            f"Wrote pack_destinations.json with {len(entries)} entries to {output_path}"
        )

    class Config:
        orm_mode = True
        allow_population_by_field_name = True
