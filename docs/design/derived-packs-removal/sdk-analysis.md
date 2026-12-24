# Derived Packs Removal - demisto-sdk Analysis

> Status: ANALYSIS ONLY. No source, test, config or changelog file was modified.
> Scope: everything in `demisto-sdk` related to the "derived packs" concept (also called "split packs", "twin",
> "managed-paired" or "tightly coupled"). The work covers the introducing commit `ba668ad9`, every follow-up commit up to HEAD,
> and the current HEAD code.

## 0. Method

- Verified against real git history (`git show`, `git log -S`, `git log --grep`, `git diff ba668ad9 HEAD`).
- HEAD at the time of analysis: `0e19ec8a9` (`master`, 2026-12-07).
- Every hunk of `ba668ad9` was read file by file. Every commit in `ba668ad9..HEAD` that touches a file of that commit, or that matches a
  derived-related pickaxe/grep, was inspected (section 2).
- The line numbers in section 4 are HEAD line numbers.
- Classification legend used throughout:
  - **A**: derived-only. Delete.
  - **B**: shared/entangled. Simplify, keeping the non-derived behavior identical.
  - **K**: keep as is. Serves `managed: true` packs, regular marketplace packs or general infrastructure.
  - **K-COOC**: keep, because COOC consumes it (user-provided fact: COOC uses `derivedSource`).
  - **C**: false positive or unrelated. Ignore.
  - **GONE**: introduced by `ba668ad9` or a follow-up, and already removed or reverted before HEAD. Nothing to do.

## 1. The original commit `ba668ad9`

### 1.1 Nature of the commit

| Property | Value |
|---|---|
| Subject | `Demisto-sdk release 1.39.11 (#5530)` |
| Author / committer | `Content Bot` / `GitHub`, 2026-10-07 10:42:56 +0300 |
| Parents | **one** (`849c373a2` "fix gr114 valifation (#5527)") |
| Type | **Squash-merge** of release PR #5530. **Not** a merge commit. The squash message lists about 60 squashed branch commits (`ConnectUS Force Update - split packs routing`, `CIAC-16414: ...`, `add managedPaired`, `add exclusivelyManagedPaired key to metadata json`, `add support excludefromtightlycoupled field ...`, `change derived_source to derivedSource`, `set default source connectus to internal true`, `fix PA136 validation`, etc.) |
| Co-authors | ipolishuk, yedidyacohenpalo, Tal (tcarmeli), runner |
| Bundled release housekeeping | `pyproject.toml` 1.39.10 -> 1.39.11, `CHANGELOG.md` 1.39.11 section, deletion of `.changelog/5516.yml` and `.changelog/5527.yml` |
| Feature changelog line | 1.39.11 *Internal*: "Added support for the force update feature, centered on uploading marketplace packs also to the Managed Content bucket. Managed packs are now handled as a separate marketplace and ship as self-contained units with no pack dependencies. [#5483]" |

Size: 68 files, +6093 / -69.

### 1.2 Concepts introduced (all verified in the diff)

1. **Derived pack generation** behind `ENABLE_SPLIT_PACKS` (env, read once at import, default `false`).
   An eligible pack yields a virtual twin `<PackId>Managed`. A pack is eligible when it is not managed, has `support` = `xsoar`,
   is not deprecated, is not hidden, is not listed in `DERIVED_PACKS_EXCLUDE`, and has a tightly coupled, non-deprecated, non-opted-out integration.
   The twin has `managed=True`, `is_derived=True`, `derived_from=<PackId>`, and `source = resolve_derived_pack_source(original.derived_source)`.
   Its `internal` is forced to true when the source equals `"connectus"`. It holds only the tightly coupled items, attached through a second `IN_PACK` edge.
2. **Coupling classification**: `TIGHTLY_COUPLED_TYPES`, the `ContentType.is_tightly_coupled` helpers, the item opt-out `excludefromtightlycoupled`,
   and a shared deprecation predicate.
3. **Pack destination routing** for `managed: true` packs: `PackDestination`, `Pack.destination`, `ContentDTO.dump(destination=)`,
   `prepare-content --destination`, `pack_destinations.json`.
4. **Managed-pack isolation in the graph**: no `DEPENDS_ON` touching managed packs (or twins, or within one twin family), and no cross-pack item edges
   (new `isolation.py`, run before every export).
5. **Metadata output**: pack-level `managedPaired` and `exclusivelyManagedPaired`, plus item-level `managedPaired` in `metadata.json`
   `contentItems`, all only when the flag is on. `derivedSource` passes through to `metadata.json` whenever it is authored.
6. **Validations**: PA136 (derived ID collision), MC102 (no loose item in a fully tightly coupled pack), PA137 (managed pack must have a `source`),
   GR118 (cross-destination dependency), plus `is_derived` skips in PA132 and PA134.
7. **Release-notes `forceUpdate`** (`breakingChangesNotesLoosely` / `breakingChangesNotesTightly`): **GONE**, reverted in `4ccb1e302`.
8. Bundled **non-derived fixes** that must survive the removal (section 1.3, marked *K-fix*).

### 1.3 Verified commit diff (per file)

Legend in the last column: the class at HEAD.

#### Release housekeeping

| File | Change | Class |
|---|---|---|
| `.changelog/5516.yml`, `.changelog/5527.yml` | deleted (folded into CHANGELOG) | C |
| `CHANGELOG.md` | +1.39.11 section (#5516, #5527, #5483) | C (historical, do not edit) |
| `pyproject.toml` | version bump | C |

#### Legacy pykwalify schemas `demisto_sdk/commands/common/schemas/`

| File | Change | Class |
|---|---|---|
| `agentixaction.yml`, `agentixagent.yml`, `assetsmodelingrule.yml`, `casefield.yml`, `classifier.yml`, `classifier_5_9_9.yml`, `correlationrule.yml`, `incidentfield.yml`, `incidenttype.yml`, `indicatorfield.yml`, `integration.yml`, `mapper.yml`, `modelingrule.yml`, `parsingrule.yml`, `reputation.yml` (15) | `excludefromtightlycoupled: {type: bool}` | A (Q3) |
| `releasenotesconfig.yml` | `forceUpdate` map | GONE (`4ccb1e302`) |
| `common/tests/structure_test.py` | `forceUpdate` acceptance cases | GONE (`4ccb1e302`; it now asserts rejection) |

#### Content graph core

| File | Change | Class |
|---|---|---|
| `content_graph/common.py` | `ContentType.is_tightly_coupled` / `tightly_coupled_types` / `loosely_coupled_types`; `TIGHTLY_COUPLED_TYPES`; `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY`; `PackDestination`; `DERIVED_PACK_SUFFIX`; `ENABLE_SPLIT_PACKS`; `DEFAULT_DERIVED_PACK_SOURCE`; `resolve_derived_pack_source`; `DERIVED_PACKS_EXCLUDE_ENV` / `DERIVED_PACK_ALLOWED_SUPPORT_LEVELS` / `DERIVED_PACKS_EXCLUDE_SEPARATOR` / `derived_pack_exclusions`; `DEPRECATED_FIELD` / `is_deprecated_entity` / `is_deprecated_content_item` / `is_deprecated_pack`; new imports `enum`, deprecation regexes, `XSOAR_SUPPORT` | `PackDestination` K; rest A (see 4.1) |
| `content_graph/commands/common.py` | `isolate_managed_packs_before_export` | K |
| `content_graph/commands/create.py` | call isolation unconditionally before export | K |
| `content_graph/commands/update.py` | call isolation on the imported graph and before export (2 sites) | K |
| `content_graph/interface/graph.py` | abstract `isolate_managed_packs` | K |
| `content_graph/interface/neo4j/neo4j_graph.py` | `isolate_managed_packs` (+ `prune_severed_dependencies` on cached `_depends_on`) | K |
| `interface/neo4j/queries/common.py` | `pack_family_key`, `are_in_the_same_split_pack_family`, `is_managed_or_derived` | A / A / B |
| `interface/neo4j/queries/dependencies.py` | twin/managed guards in `get_all_level_packs_relationships`, `remove_existing_depends_on_relationships`, `create_depends_on_relationships`; new `remove_split_pack_dependencies`, `prune_severed_dependencies`; **K-fix** `mandatorily` parenthesis bug in `get_all_level_packs_relationships` (`...is_test {"AND r.mandatorily = true)" ...}` produced unbalanced Cypher when `mandatorily=False`); **K-fix** `write_depends_on_artifact` extracted, so `depends_on.json` is written *after* the sweep | B + K-fix |
| `interface/neo4j/queries/isolation.py` (new, 93 lines) | `_sever_managed_pack_dependencies`, `_sever_cross_pack_content_relationships`, `isolate_managed_packs` | B (keep, drop derived terms) |
| `interface/neo4j/queries/nodes.py` | `depends_on_is_not_between_twins` in `get_relationships_to_preserve` | B |
| `interface/neo4j/queries/relationships.py` | DEPENDS_ON guards in `build_depends_on_relationships_query`; comment about CREATE vs MERGE | B (+ keep comment) |
| `objects/content_item.py` | field `exclude_from_tightly_coupled`; strip key in `prepare_for_upload` (refactored later, see 2) | A / B |
| `objects/integration_script.py` | `unify_only` branch strips the key on a copy (refactored later, see 2) | B |
| `objects/pack.py` | imports; fields `is_derived`, `derived_from`, `exclusively_managed_paired`; `destination`; `_is_item_tightly_coupled`; `_is_derived_pack_eligible`; `is_managed_paired`; `is_exclusively_managed_paired`; `dump_metadata` (`derivedSource` omission + `managedPaired` / `exclusivelyManagedPaired`); `dump` (skip non-coupled items for twin); `to_nodes`; `save` | see 4.5 |
| `objects/pack_metadata.py` | `ENABLE_SPLIT_PACKS` import; field `derived_source` (alias `derivedSource`); `pack_is_managed_paired` / `item_is_tightly_coupled` in `_get_content_items_and_displays_metadata`; `_add_item_to_metadata_list` kwargs + item `managedPaired`; docstring shortened; `type:ignore` spacing | see 4.6 |
| `objects/repository.py` | `ContentDTO.dump(destination=)`, `_artifact_path`, `get_pack_destination_mapping`, `get_derived_pack_mapping`, `write_pack_destinations`, `JSON_Handler`, docstring | see 4.8 |
| `parsers/content_item.py` | `exclude_from_tightly_coupled` property; `get_value` import | A (but `get_value` is now shared, see 4.4) |
| `parsers/pack.py` | imports (incl. `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD`); `PackMetadataParser.derived_source`; `derived_pack` + `_generate_derived_pack` in `__init__`; `_is_item_tightly_coupled`, `_is_derived_pack_eligible`, `_has_eligible_integration`, `exclusively_managed_paired`, `_generate_derived_pack`; `field_mapping["derived_source"]`; `class DerivedPackParser`; reformat of `parse_ignored_errors` | see 4.2 |
| `parsers/repository.py` | `DerivedPackParser` import, `Union` typing, append `pack.derived_pack` | A / B |

#### Strict models

| File | Change | Class |
|---|---|---|
| `strict_objects/base_strict_model.py` (`_BaseIntegrationScript`, `AgentixBase`) | `exclude_from_tightly_coupled` | A (Q3) |
| `strict_objects/case_field.py`, `classifier.py`, `incident_type.py`, `indicator_field.py`, `indicator_type.py`, `mapper.py`, `modeling_rule.py`, `parsing_rule.py` | `exclude_from_tightly_coupled` | A (Q3) |
| `strict_objects/pack_meta_data.py` | `StrictPackMetadata.derived_source` (alias `derivedSource`) | **K-COOC** (was A) |
| `strict_objects/release_notes_config.py` | `StrictForceUpdate`, `force_update` | GONE (`4ccb1e302`) |
| `strict_objects/release_notes_config_test.py` | `forceUpdate` tests | GONE (rewritten to assert rejection) |

#### Validation

| File | Change | Class |
|---|---|---|
| `validate/sdk_validation_config.toml` | `MC102`, `PA136`, `PA137`, `GR118` added to both `select` lists | remove `MC102`/`PA136` (A), keep `PA137`/`GR118` (K) |
| `GR_validators/GR118_cross_destination_dependency.py` + `_all_files.py` + `_list_files.py` | GR118 (uses `Pack.destination` only) | K |
| `MC_validators/MC102_no_loose_item_added_to_tightly_coupled_pack.py` | MC102 | A |
| `PA_validators/PA132_is_valid_default_datasource.py` | `if not content_item.is_derived` guard | GONE (PA132 removed in `5fa69ffd2`; the file is a 0-byte leftover) |
| `PA_validators/PA134_supported_modules_coverage.py` | `if pack.is_derived: continue` | B (delete 3 lines) |
| `PA_validators/PA136_derived_pack_naming_conflict.py` | PA136 | A |
| `PA_validators/PA137_managed_pack_must_have_source.py` | PA137 | K |
| `validate/tests/MC_validators_test.py` (+201) | MC102 tests + `_make_pack` helper | A |
| `validate/tests/PA_validators_test.py` (+37) | `test_IsValidDefaultDataSourceNameValidator_skips_derived_pack` (GONE in `5fa69ffd2`), `test_PackSupportedModulesCoverageValidator_skips_derived_pack` | GONE / A |
| `validate/tests/test_tools.py` | scoped `patch.object(PackParser, "parse_ignored_errors")` instead of a leaking global `MagicMock` | K-fix |

#### CLI and tests

| File | Change | Class |
|---|---|---|
| `prepare_content/prepare_content_setup.py` | `--destination {marketplace,managed,all}`, `dump(destination=)`, `write_pack_destinations(output/"pack_destinations.json")` | K |
| `content_graph/tests/split_packs_test.py` (new, 3558 lines; 3569 at HEAD) | all derived + managed routing tests | mixed (6.1) |
| `content_graph/tests/managed_pack_isolation_test.py` (new, 823 lines) | isolation tests incl. twin cases | mixed (6.2) |
| `content_graph/tests/repository_parser_parse_test.py` | `fake_pack_parser.derived_pack = None` | A |

## 2. Follow-up commits

Searches run: `git log ba668ad9..HEAD -- <each touched file>`, plus `-S` for `derived`, `is_derived`, `derivedSource`, `ENABLE_SPLIT_PACKS`, `tightly_coupled`,
`managedPaired`, `exclusivelyManagedPaired`, `excludefromtightlycoupled`, `pack_destinations` and `is_managed_or_derived`, and `--grep` for `derived`, `split`,
`managedPaired|tightly|force.?update|cooc`.

| Commit | Title | Derived-relevant effect |
|---|---|---|
| `8d4a68db0` | Improve prepare force update (#5531) | Added `MANAGED_PAIRED_KEY = "managedPaired"`, `ContentItem._add_managed_paired()` (writes `managedPaired: true` **into each tightly coupled item's uploaded yml/json** during `prepare_for_upload`, flag-gated), the same call in the `IntegrationScript` `unify_only` branch, a `content_item.pack = self` back-reference in `Pack`, and +136 test lines. |
| `2bf84c9c0` | Demisto-sdk release 1.39.12 (#5537) | `CHANGELOG.md` 1.39.12: "Added the **managedPaired** field to tightly coupled content items during prepare. [#5531]". |
| `b1a788817` | Revert "Improve prepare force update (#5531)" (#5540) | **Fully reverts `8d4a68db0`**. The 1.39.12 CHANGELOG line still advertises it, but the code is not in HEAD. |
| `5fa69ffd2` | Demisto-sdk release 1.39.13 (#5545) (bundles "remove default data source (#5513)") | Removed PA131/PA132 (and with PA132 its `is_derived` guard + test), `default_data_source_id` (incl. the copy in `DerivedPackParser`), and 2 lines in `split_packs_test.py`. |
| `4ccb1e302` | revert force update rn (#5566) | Removed the `forceUpdate` release-notes object (schema, `StrictForceUpdate`, tests). Changelog type `breaking`: config files containing `forceUpdate` now fail validation. |
| `1ed43ada0` | is_content_private / is_content_private_only flags (CIAC-19165) (#5567) | Refactored the `excludefromtightlycoupled` strip into `ContentItem._data_without_build_flags()` (= `remove_ci_injected_keys(dict(self.data))` + pop of the key). `IntegrationScript` `unify_only` now calls it, and the `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY` import moved out of `integration_script.py`. `parsers/content_item.py` reuses `get_value` for `is_content_private`. `DerivedPackParser` now also copies `is_content_private_only`, with a new test `test_derived_pack_inherits_is_content_private_only` (+13 lines in `split_packs_test.py`). |

Commits in the range that touch files of `ba668ad9` but **not** derived code (verified with the searches above): `0639e9383`, `538e82a0a`, `dc999f228`,
`8405bdb2e`, `16bd3ed19`, `afc743e25`, `a94d336dc`, `e99a4af17` (strict extra fields for agentix/knowledge, unrelated).

Net effect: since `ba668ad9`, the derived concept was **not extended**. The only changes are the revert pair `8d4a68db0`/`b1a788817`, removals
(`forceUpdate`, PA132), and the `is_content_private_only` propagation into `DerivedPackParser`.

## 3. Feature-flag reality check (keep behavior identical)

`ENABLE_SPLIT_PACKS` (`content_graph/common.py:486`) is read once at import and defaults to `false`.

| Area | Runs with flag OFF? | Observable effect today | After removal |
|---|---|---|---|
| `PackParser._generate_derived_pack` | No | no twin packs | same |
| `Pack.is_derived` | always `False` | derived branches are dead code | same |
| `managedPaired` / `exclusivelyManagedPaired` in `metadata.json` | No | keys absent | same |
| `derivedSource` in `metadata.json` (`Pack.dump_metadata:562-566`) and in the copied `pack_metadata.json` (`_dump_pack_metadata`, raw copy) | **Yes** | emitted when authored, omitted otherwise | **must stay identical (K-COOC)** |
| `derivedSource` accepted by `StrictPackMetadata` (`Extra.forbid`) | **Yes** | no ST110 error | **must stay (K-COOC)** |
| `derived_source` Pack graph node property | **Yes** | set when authored | stays (K-COOC) |
| `excludefromtightlycoupled` stripping (`ContentItem._data_without_build_flags:310-314`) | **Yes** | key always removed from uploaded/dumped items | Q3 |
| `pack_destinations.json` `is_derived` / `parent_pack_id` | **Yes** | always `false` / `null` | Q5 |
| Neo4j `is_managed_or_derived` / family predicates | **Yes** | equal to `managed`-only / same-node, when no twins exist | identical (R6 aside) |
| PA136 | **Yes** (error) | fails if both `X` and `XManaged` packs exist | gone |
| MC102 | **Yes** (error) | `is_managed_paired()` is not flag-gated, so it runs on every eligible xsoar pack | gone |
| PA134 `is_derived` skip | Yes, but a no-op | none | same |

## 4. Inventory (HEAD line numbers)

### 4.1 `demisto_sdk/commands/content_graph/common.py`

| Lines | Symbol | Class | Note |
|---|---|---|---|
| 334-347 | `ContentType.is_tightly_coupled`, `tightly_coupled_types`, `loosely_coupled_types` | A | |
| 454-470 | `TIGHTLY_COUPLED_TYPES` | A | Only consumers: derived logic and MC102. (The release-notes "Tightly/Loosely" notes were removed in `4ccb1e302`) |
| 472-473 | `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY` | A (Q3) | keep only if the accept-and-strip BC path is kept |
| 476-480 | `PackDestination` | **K** | managed routing |
| 483 | `DERIVED_PACK_SUFFIX` | A | used by the twin id and PA136 |
| 485-486 | `ENABLE_SPLIT_PACKS` | A | |
| 488-489 | `DEFAULT_DERIVED_PACK_SOURCE = "connectus"` | **A (twin-only)** | Only readers: `resolve_derived_pack_source` and `DerivedPackParser.__init__` (`internal` forcing). It never touches a non-twin pack |
| 492-496 | `resolve_derived_pack_source` + env `DERIVED_PACK_SOURCE` | **A (twin-only)** | Only caller: `DerivedPackParser.__init__` (`parsers/pack.py:701`). It computes the twin's `source` from `derivedSource`. It is the only SDK code that *interprets* the value of `derivedSource` |
| 499-515 | `DERIVED_PACKS_EXCLUDE_ENV`, `DERIVED_PACK_ALLOWED_SUPPORT_LEVELS`, `DERIVED_PACKS_EXCLUDE_SEPARATOR`, `derived_pack_exclusions` | A | |
| 518-560 | `DEPRECATED_FIELD`, `is_deprecated_entity`, `is_deprecated_content_item`, `is_deprecated_pack` | A | only callers are derived eligibility/coupling (R7) |
| imports `enum`, `DEPRECATED_DESC_REGEX`, `DEPRECATED_NO_REPLACE_DESC_REGEX`, `PACK_NAME_DEPRECATED_REGEX`, `XSOAR_SUPPORT` | | B | `enum` stays (used by `PackDestination`). Drop the others if unused after deletion |

### 4.2 `demisto_sdk/commands/content_graph/parsers/pack.py`

| Lines | Symbol | Class | Note |
|---|---|---|---|
| 31-34, 40-43 | imports `DEFAULT_DERIVED_PACK_SOURCE`, `DERIVED_PACK_ALLOWED_SUPPORT_LEVELS`, `DERIVED_PACK_SUFFIX`, `ENABLE_SPLIT_PACKS`, `derived_pack_exclusions`, `is_deprecated_content_item`, `is_deprecated_pack`, `resolve_derived_pack_source` | A | |
| 63 | import `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` | A | Added by `ba668ad9`, used only by `exclusively_managed_paired` (verified) |
| 216-221, 229-230 | `source`, `managed`, `internal`, `is_content_private_only`, `managed_platform`, `source_platform` | K | |
| 222-223 | `PackMetadataParser.derived_source = metadata.get("derivedSource")` | **K-COOC** | Read for every pack, regardless of the flag. Reword the comment: it currently says "see `resolve_derived_pack_source()`" |
| 350-353 | `self.derived_pack` + `_generate_derived_pack()` | A | |
| 361-367 | `_is_item_tightly_coupled` | A | |
| 369-398 | `_is_derived_pack_eligible` | A | |
| 400-407 | `_has_eligible_integration` | A | |
| 409-422 | `exclusively_managed_paired` | A | |
| 424-463 | `_generate_derived_pack` | A | |
| 598 | `field_mapping["derived_source"] = "derivedSource"` | **K-COOC** | Used by `BaseContent._save` (via `Pack.save`, e.g. `format`/update flows). It writes the attribute back to `pack_metadata.json` only when truthy, so it round-trips an authored `derivedSource`. Keep for consistency with the other metadata keys |
| 647-775 | `class DerivedPackParser` (incl. the `is_content_private_only` copy from `1ed43ada0`, the `resolve_derived_pack_source` call, and the `internal` forcing) | A | |

### 4.3 `demisto_sdk/commands/content_graph/parsers/repository.py`

| Lines | Symbol | Class | Note |
|---|---|---|---|
| 4, 15-18 | `Union` + `DerivedPackParser` imports | A | |
| 41 | `List[Union[PackParser, DerivedPackParser]]` | B | becomes `List[PackParser]` |
| 64-66 | append `pack.derived_pack` | A | |

### 4.4 `demisto_sdk/commands/content_graph/parsers/content_item.py`

| Lines | Symbol | Class | Note |
|---|---|---|---|
| 15 | import `get_value` | **K** | Added by `ba668ad9`, but now also used by `is_content_private` (line 265, `1ed43ada0`) |
| 17 | import `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY` | A | |
| 257-260 | `exclude_from_tightly_coupled` | A | |

### 4.5 `demisto_sdk/commands/content_graph/objects/pack.py`

| Lines | Symbol | Class | Resulting behavior |
|---|---|---|---|
| 42-43, 51-53 | imports `DERIVED_PACK_ALLOWED_SUPPORT_LEVELS`, `ENABLE_SPLIT_PACKS`, `derived_pack_exclusions`, `is_deprecated_content_item`, `is_deprecated_pack` | A | `PackDestination` stays. `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` (line 86) pre-existed and stays |
| 163-167 | `is_derived`, `derived_from`, `exclusively_managed_paired` | A | |
| 192-197 | `destination` | K | |
| 199-205 | `_is_item_tightly_coupled` | A | callers: MC102, `write_pack_destinations` derived block, derived dump, metadata |
| 207-233 | `_is_derived_pack_eligible` | A | |
| 235-244 | `is_managed_paired` | A | callers: `dump_metadata`, `PackMetadata`, MC102 |
| 246-261 | `is_exclusively_managed_paired` | A | |
| 562-564 (`dump_metadata`) | `if self.derived_source is None: exclude "derived_source"` | **K-COOC** | Keeps `metadata.json` free of `"derivedSource": null` and emits the authored value (by alias). Must stay byte-identical |
| 580-584 (`dump_metadata`) | `managedPaired`, `exclusivelyManagedPaired` | A | |
| 698-704 (`dump`) | skip non-coupled items for a twin | A | |
| 961-968 (`to_nodes`) | twin emits only the pack node | B | `Nodes(self.to_dict(), *[ci.to_dict() for ci in self.content_items])` |
| 970-974 (`save`) | skip for derived | A | |
| 465-518, 566-571 | `_dump_pack_metadata`, `prepare_managed_and_source` | K | `_dump_pack_metadata` copies `pack_metadata.json` raw, so `derivedSource` is also preserved there (K-COOC, no code change needed) |

### 4.6 `demisto_sdk/commands/content_graph/objects/pack_metadata.py`

| Lines | Symbol | Class | Note |
|---|---|---|---|
| 19 | import `ENABLE_SPLIT_PACKS` | A | |
| 41-47 | `source`, `managed`, `managed_platform`, `source_platform`, `internal` | K | |
| 75-76 | `derived_source: Optional[str] = Field(None, alias="derivedSource")` | **K-COOC** | Model field. It feeds `metadata.json` and the graph node property. Reword the comment (it references `resolve_derived_pack_source()`) |
| 179-184, 190-193, 207-208 | `pack_is_managed_paired`, `item_is_tightly_coupled` | A | |
| 470-483, 519-520 | `_add_item_to_metadata_list(pack_is_managed_paired, item_is_tightly_coupled)` + item `managedPaired` | A | The docstring was also shortened by `ba668ad9` (cosmetic, optional restore) |

### 4.7 `demisto_sdk/commands/content_graph/objects/content_item.py` and `integration_script.py`

| File:Lines | Symbol | Class | Note |
|---|---|---|---|
| `content_item.py:39` | import `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY` | A (Q3) | |
| `content_item.py:66` | field `exclude_from_tightly_coupled` | A | also a graph node property |
| `content_item.py:298, 310-314` | `_data_without_build_flags` (from `1ed43ada0`) | B | Keep the method (it is shared with the CI-injected-key strip). Drop only the `excludefromtightlycoupled` pop, or keep it (Q3) |
| `integration_script.py:115` | `unify_only` uses `_data_without_build_flags()` | K | no change |

### 4.8 `demisto_sdk/commands/content_graph/objects/repository.py` (`ContentDTO`)

| Lines | Symbol | Class | Note |
|---|---|---|---|
| 106-168 | `dump(destination=)` | K | |
| 170-175 | `_artifact_path` | B | `output_dir / pack.path.name` |
| 177-179 | `get_pack_destination_mapping` | K | |
| 181-187 | `get_derived_pack_mapping` | A | no in-repo caller |
| 189-254 | `write_pack_destinations` | B | drop `is_derived`, `parent_pack_id` and the derived `content_items` block (235-240). Keep everything else (Q5) |

### 4.9 Strict models

| File:line | Symbol | Class |
|---|---|---|
| `strict_objects/pack_meta_data.py:112-113` | `StrictPackMetadata.derived_source` | **K-COOC** (`BaseStrictModel` has `extra = Extra.forbid`, `strict_objects/common.py:71`. Removing the field would make every COOC pack fail ST110). Reword the comment |
| `strict_objects/pack_meta_data.py:109-118` | `source`, `managed`, `internal`, `managed:platform`, `source:platform` | K |
| `base_strict_model.py:147-148, 257-258`; `case_field.py:78`, `classifier.py:42`, `incident_type.py:23`, `indicator_field.py:62`, `indicator_type.py:53`, `mapper.py:33`, `modeling_rule.py:24`, `parsing_rule.py:24` | `exclude_from_tightly_coupled` | A (Q3) |

### 4.10 Legacy YAML schemas: `excludefromtightlycoupled` in 15 files (list in 1.3). Class A (Q3).

### 4.11 Neo4j queries

When no twins exist, `pack_family_key(p) == p.object_id`, so `are_in_the_same_split_pack_family(a, b)` reduces to "same pack node", and `is_managed_or_derived(p)` reduces to `coalesce(p.managed, false)`.

| File:lines | Symbol | Class | Resulting code |
|---|---|---|---|
| `common.py:41-48` | `pack_family_key`, `are_in_the_same_split_pack_family` | A | |
| `common.py:51-53` | `is_managed_or_derived` | B | `is_managed(pack)` = `coalesce({pack}.managed, false)` |
| `dependencies.py:44-53` | all-level guards | B | drop family line; keep managed guards **and the `mandatorily` parenthesis fix (K-fix)** |
| `dependencies.py:77-86` | `create_pack_dependencies` sweep + `write_depends_on_artifact` | B / K-fix | keep the sweep for managed packs and the post-sweep artifact write |
| `dependencies.py:89-106` | `remove_split_pack_dependencies` | B | `is_managed(a) OR is_managed(b)` (R6) |
| `dependencies.py:109-126` | `prune_severed_dependencies` | K | |
| `dependencies.py:142-151` | `remove_existing_depends_on_relationships` | B | (R6) |
| `dependencies.py:196-212` | `create_depends_on_relationships` guards | B | |
| `isolation.py:1-93` | isolation | B | |
| `nodes.py:76-84` | `depends_on_is_not_between_twins` | B | |
| `relationships.py:190-217` | metadata DEPENDS_ON guards | B | keep the CREATE-vs-MERGE comment |
| `validations.py:658-702` | `validate_managed_playbook_dependencies` | K | |

Other graph wiring is all **K** with docstring cleanup: `interface/graph.py:323-326`, `neo4j_graph.py:37, 49, 971-982`, `commands/common.py:15-22`, `commands/create.py:13, 93`, `commands/update.py:21, 358, 450`, `content_graph_builder.py:89`.

### 4.12 Validators

| File | Code | Class |
|---|---|---|
| `PA136_derived_pack_naming_conflict.py` | PA136 | A |
| `MC102_no_loose_item_added_to_tightly_coupled_pack.py` | MC102 | A |
| `PA134_supported_modules_coverage.py:57-59` | `is_derived` skip | B |
| `PA132_is_valid_default_datasource.py` | 0-byte leftover file (the `is_derived` guard is GONE) | C (unrelated cleanup) |
| `PA137_managed_pack_must_have_source.py`, `GR118_*`, `MC101_*`, `validate/tools.py:42-73`, `AS101..AS109` | managed | K |
| `sdk_validation_config.toml:433-434, 764-766` | `MC102`, `PA136` | A; keep `PA137`, `GR118` |

There is no `validate/default_config.toml`. The config file is `sdk_validation_config.toml`.

### 4.13 CLI / prepare-content: `--destination`, `write_pack_destinations`, `prepare_managed_and_source`. All **K**.

### 4.14 False positives (C)

These are unchanged from the previous version: CO113/CO194 and the other connector "derived" wording; `connector.py` and `connector_handler_view.py`; the
`pre_commit_command.py:659` comment; `--connectus-version` / `min_connectus_version`; the legacy `errors.py` PA136/PA137 codes; `CHANGELOG.md` history;
test id_set "co-occurrences".

## 5. COOC, `managed: true` and regular packs

### 5.1 `derivedSource`: piece-by-piece classification (based on the code)

The term "COOC" does not appear anywhere in the repo or in its history (`git grep` and `git log --grep` return nothing).
The SDK's only *interpretation* of `derivedSource` is in twin generation. Every other piece is a plain pass-through that works for every pack,
with the flag off. That pass-through is what an external COOC consumer can rely on.

| Piece | Location | Runs for regular packs (flag off)? | Purpose | Class |
|---|---|---|---|---|
| Parse `derivedSource` | `PackMetadataParser.__init__` (`parsers/pack.py:222-223`) | Yes | read the authored value | **K-COOC** |
| `field_mapping["derived_source"]` | `parsers/pack.py:598` | Yes (on `Pack.save`) | round-trip on save | **K-COOC** |
| Model field `PackMetadata.derived_source` | `objects/pack_metadata.py:75-76` | Yes | carries the value to the graph and `metadata.json` | **K-COOC** |
| Graph node property `derived_source` | via `BaseContent.to_dict` | Yes | lets graph-based flows rebuild `Pack` with the value | **K-COOC** |
| Schema entry `StrictPackMetadata.derived_source` | `strict_objects/pack_meta_data.py:112-113` | Yes | without it, ST110 rejects COOC packs (`Extra.forbid`) | **K-COOC** |
| Propagation into `metadata.json` + `null` omission | `Pack.dump_metadata` (`objects/pack.py:562-566`, `by_alias=True`) | Yes | emits `derivedSource` only when authored | **K-COOC** |
| Propagation into the artifact's `pack_metadata.json` | `Pack._dump_pack_metadata` (raw copy) | Yes | implicit pass-through | **K-COOC** (no code) |
| `resolve_derived_pack_source()` | `common.py:492-496` | No (twin-only) | twin `source` = `derivedSource` > env > default | **A** |
| Env `DERIVED_PACK_SOURCE` | inside `resolve_derived_pack_source` | No | CI-level default for the twin `source` | **A** |
| `DEFAULT_DERIVED_PACK_SOURCE = "connectus"` | `common.py:488-489` | No | twin default source + twin `internal` forcing | **A** |
| Twin `source` / `internal` assignment | `DerivedPackParser.__init__` (`parsers/pack.py:699-708`) | No | twin identity | **A** |
| Code comments on the kept fields ("Per-pack override of the derived twin's source; see `resolve_derived_pack_source()`") | `parsers/pack.py:222`, `pack_metadata.py:75`, `strict_objects/pack_meta_data.py:112` | n/a | documentation | **B**: reword to "Source feature consumed by COOC; passed through to `metadata.json`" |
| Test `TestStrictPackMetadata.test_derived_source_is_accepted_by_the_strict_schema` | `split_packs_test.py:581-599` | n/a | locks schema acceptance | **K-COOC** (move to a surviving test file) |
| Tests `TestResolveDerivedPackSource`, `test_derived_pack_source_*`, `test_derived_pack_internal` | `split_packs_test.py:128-160, 389-455` | n/a | twin source | A |

There is no test today that locks the `metadata.json` emission of `derivedSource`. Add one during the removal (R10).

### 5.2 `managed: true` data flow (unchanged, all K)

```mermaid
flowchart LR
  A[pack_metadata.json managed source managed:platform source:platform derivedSource] --> B[PackMetadataParser]
  B --> C[Pack model PackMetadata fields]
  C --> D[Graph Pack node props]
  C --> E[Pack.destination]
  E --> F[ContentDTO.dump destination filter / prepare-content --destination]
  E --> G[write_pack_destinations artifact_path routing]
  C --> H[dump_metadata + _dump_pack_metadata]
  D --> I[isolate_managed_packs + DEPENDS_ON guards]
  C --> J[PA137 MC101 GR118 AS1xx managed playbook deps]
```

### 5.3 Do any "remove" items serve COOC, `managed: true` or regular packs? (code-based)

| Item | Dependency found in code? | Detail |
|---|---|---|
| `managedPaired` / `exclusivelyManagedPaired` | **No** | Only emitted with the flag on. `is_managed_paired()` returns `False` for every managed pack (eligibility rejects `managed`). Nothing connects it to `derivedSource`. Not read anywhere in the SDK. External readers: unknown (Q9) |
| PA136 | **No** (regular packs are only *harmed* by it) | It runs on all non-managed packs and errors when `XManaged` exists |
| MC102 | **No** (regular xsoar packs are only *harmed* by it) | not flag-gated |
| `excludefromtightlycoupled` | **Yes, indirectly** for every pack type | The schemas (15 legacy + 10 strict) accept it and `_data_without_build_flags` strips it from uploads/artifacts. Removing either changes behavior for any pack whose items carry the key (Q3, R1) |
| `pack_destinations.json` | **Yes** for managed packs | `destination`, `managed`, `source`, `artifact_path` (managed -> `managed_artifacts_dir`) are managed routing (K). Only `is_derived`, `parent_pack_id` and the derived `content_items` are derived (Q5) |
| `is_managed_or_derived` / isolation / DEPENDS_ON guards | **Yes** for managed packs | the managed half stays |
| `_artifact_path` | **Yes** | managed and regular packs use `pack.path.name` |
| `TIGHTLY_COUPLED_TYPES`, deprecation predicate, eligibility, env vars, `DerivedPackParser` | **No** | |
| `resolve_derived_pack_source` / `DEFAULT_DERIVED_PACK_SOURCE` / `DERIVED_PACK_SOURCE` | **No for regular packs**; possibly yes for COOC **if** COOC consumes twin artifacts (Q1) | only twins use them |

## 6. Tests

### 6.1 `content_graph/tests/split_packs_test.py` (3569 lines at HEAD)

- **A**: `TestContentTypeCoupling`, `TestDerivedPackSuffix`, `TestResolveDerivedPackSource`, `TestIsItemTightlyCoupled`, `TestDerivedPackParser`
  (incl. the twin source/internal tests and `test_derived_pack_inherits_is_content_private_only` from `1ed43ada0`), `TestPA136DerivedPackNamingConflict`,
  `TestContentDTOMappingAPI.test_get_derived_pack_mapping`, `TestFeatureFlag`, the family parts of `TestSplitPackFamilyPredicates`,
  `TestDerivedPackCarriesNoPackLevelDependencies`, `TestIsManagedPaired`, `TestManagedPairedTopLevelMetadata`, `TestManagedPairedContentItemMetadata`,
  `TestManagedPairedEndToEnd`, `TestExclusivelyManagedPairedMetadata`, `TestDerivedPackExclusions`, `TestSharedDeprecationPredicate`,
  `TestDerivedPackEligibility`, `TestDeprecatedItemsAreNotTightlyCoupled`, `TestDerivedPackRequiresAnIntegration`, `TestExcludeFromTightlyCoupledOptOut`,
  `test_derived_pack_inherits_the_pack_ignore_of_the_original`, helpers `_make_parser_content_item` and `_make_pack_parser` (which set `derived_source = None`).
- **K-COOC**: `TestStrictPackMetadata` (`derivedSource` accepted). It was A in the previous version.
- **B, keep and adapt** (managed coverage): `TestPackDestination`, `TestPackDestinationProperty`, `TestPA137ManagedPackMustHaveSource`,
  `TestContentDTODestinationFiltering`, `TestPackDestinationsJson`, `TestPackDestinationsCurrentVersion`, `TestPackDestinationsArtifactPath`,
  `TestPackDestinationsDumpDirectories`, `TestContentDTOMappingAPI.test_get_pack_destination_mapping`, the managed predicate test,
  `TestDependencyQueriesExcludeTwinsAndManagedPacks`, `TestPreserveQueryExcludesTwinDependsOn`, `TestDependsOnRemovalClearsTwinEdges`,
  `TestSplitPackDependencySweep`, `TestPackDestinationsSourceVsDumpedSource`, helpers `_mock_pack`, `_write_and_read`, `_artifact_mock_pack`,
  `_dump_and_write_destinations`, `_write_destinations_with_dump_dirs` (drop the derived params). Rename the file (Q6).

### 6.2 `content_graph/tests/managed_pack_isolation_test.py`

- A: `TestDerivedPacksAreIsolated`, `test_edge_between_items_sharing_the_origin_pack_of_a_twin_survives`, `test_both_in_pack_edges_of_a_tightly_coupled_item_survive`.
- B: `create_pack(..., is_derived=, derived_from=)` helper, `create_item` docstring.
- K: everything else.

### 6.3 Other tests

- `repository_parser_parse_test.py:55-56` `derived_pack = None`: A.
- `validate/tests/MC_validators_test.py`: MC102 tests and the `_make_pack` helper: A. MC101 tests: K.
- `validate/tests/PA_validators_test.py`: `test_PackSupportedModulesCoverageValidator_skips_derived_pack`: A. (The PA132 counterpart is GONE.)
- `validate/tests/test_tools.py` scoped patch: K-fix.
- `prepare_content/tests/marketplace_suffix_preparer_test.py`: K.

### 6.4 TestSuite / test data / docs

There are no derived-specific helpers in `TestSuite/` and no derived fixtures. `CHANGELOG.md` 1.39.11/1.39.12 is history: do not edit.

## 7. External contracts

| Contract | Today | After removal |
|---|---|---|
| `pack_metadata.json` / `metadata.json` key `derivedSource` | accepted, passed through | **unchanged (K-COOC)** |
| Item key `excludefromtightlycoupled` | accepted, stripped | Q3 |
| Env vars `ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE` | read by the SDK | ignored. Clean up infra CI |
| `metadata.json` `managedPaired` (pack + items), `exclusivelyManagedPaired` | flag-on only | never emitted |
| Item-file-level `managedPaired` (from #5531) | **not in HEAD** (reverted) | n/a. CHANGELOG 1.39.12 is misleading |
| Twin artifacts `<PackId>Managed/` with `source=<derivedSource or env or connectus>`, `internal=true` for connectus | flag-on only | never produced (Q1) |
| `pack_destinations.json` `is_derived`, `parent_pack_id`, `content_items` | always written (`false`/`null`; `content_items` twin-only) | Q5 |
| `ContentDTO.get_derived_pack_mapping()` | public, no in-repo caller | removed |
| Graph node props `is_derived`, `derived_from`, item `exclude_from_tightly_coupled`; second `IN_PACK` edge | `is_derived=false` always stored | removed. **`derived_source` stays** |
| Cypher helper names | internal | renamed/removed |
| Validation codes PA136, MC102 | active (error) | gone (Q8) |
| Release-notes `forceUpdate` | already rejected since `4ccb1e302` | n/a |
| CLI `prepare-content --destination` | managed routing | unchanged |

## 8. Risks

- **R1 - Content repo usage of `excludefromtightlycoupled`**: removing the schemas would break validation, and removing the strip would leak the key into artifacts (Q3).
- **R2 - Infra coupling** on `pack_destinations.json` derived keys, `managedPaired`, `get_derived_pack_mapping`, the env vars, or graph `is_derived`/`derived_from`.
- **R3 - Validate result change**: MC102 and PA136 currently fire regardless of the flag. Removing them is intended.
- **R4 - Cached bucket graphs** may hold twin nodes if the flag was ever enabled in CI. After removal, `is_managed` alone does not isolate a twin. Force a full rebuild or add a one-time cleanup.
- **R5 - Predicate rename** across 5 query modules.
- **R6 - Self-loop edge case** in `remove_existing_depends_on_relationships` / `remove_split_pack_dependencies`. Use `elementId(p1) = elementId(p2)` to stay identical.
- **R7 - Deprecation predicate**: delete it. Do not merge it into `PackParser.deprecated`.
- **R8 - (replaced)**: the previous version listed "`derivedSource` pass-through lost". This is now a **requirement**, not a risk: the pass-through must be kept.
- **R9 - Changelog / version**: removing public keys and validations is breaking for infra consumers. Write a changelog only on explicit request.
- **R10 - No regression test for the COOC path**: no test asserts that `derivedSource` reaches `metadata.json` (or that it is omitted when absent). A careless cleanup of
  `dump_metadata` could drop it silently. Add a focused test in the removal PR.
- **R11 - Bundled fixes**: `ba668ad9` also fixed the `mandatorily` Cypher parenthesis bug, moved the `depends_on.json` write after the sweep, and scoped a leaking
  test patch. A naive `git revert`-style removal would re-introduce these bugs. Remove the derived code by hand, not by reverting the commit.
- **R12 - Shared refactor from `1ed43ada0`**: `_data_without_build_flags` and `get_value` now serve the content-private flags too. They must not be deleted with the derived code.
- **R13 - Comment drift**: the comments on the kept `derived_source` fields point at `resolve_derived_pack_source()`. They become dangling after removal and must be reworded.

## 9. Open questions

1. **Q1 - How exactly does COOC consume `derivedSource`?** In the SDK, the value is either (a) passed through unchanged into the original pack's
   `metadata.json` / `pack_metadata.json` (kept), or (b) used as the `source` (feature directory) of the generated `<PackId>Managed` twin
   (twin-only, removed). If COOC relies on (b), removing twin generation breaks it. The SDK code cannot answer this; it must be confirmed with the COOC owners.
   Was `ENABLE_SPLIT_PACKS=true` ever set in a COOC pipeline?
2. **Q2 - `derivedSource`**: **answered**. Keep parsing, model field, `field_mapping`, strict schema and `metadata.json` propagation.
   Remaining sub-question: should the field be renamed/re-documented (it is no longer "derived")? Renaming would change the external key, so the recommendation is to keep the name.
3. **Q3 - `excludefromtightlycoupled`**: remove it everywhere, or keep it accepted-and-stripped for BC?
4. **Q4 - `ENABLE_SPLIT_PACKS` in CI** (see R4 and Q1).
5. **Q5 - `pack_destinations.json`**: drop `is_derived` / `parent_pack_id`, or keep them as constants for one release?
6. **Q6 - Test layout**: rename `split_packs_test.py` or move the surviving tests (incl. `TestStrictPackMetadata`).
7. **Q7 - Cypher identity (R6)**.
8. **Q8 - MC102 / PA136 codes**: delete or reserve.
9. **Q9 - Cross-repo order**: infra/content must stop consuming `managedPaired`, `is_derived` and the env vars before the SDK release.
10. **Q10 - `DERIVED_PACK_SOURCE` env var**: confirm no COOC/infra pipeline uses it outside twin generation. The SDK reads it only inside `resolve_derived_pack_source`.

## 10. Corrections vs the previous version

1. **Method**: removed the "no shell / git not executed" caveat. Everything is now verified against real git history.
2. **Commit nature**: `ba668ad9` is a **single-parent squash-merge** of release PR #5530 (1.39.11) by Content Bot. The previous version said "fast-forward pull" from the reflog. That was only the local pull, not the commit's nature.
3. **Confirmed origin**: `exclusivelyManagedPaired`, `excludefromtightlycoupled`, the deprecation predicate, pack-level and item-level `managedPaired`, `isolation.py`,
   `pack_destinations.json` and `is_managed_or_derived` were all introduced by `ba668ad9` (previously "to be confirmed").
4. **Reclassified A -> K-COOC**: `PackMetadataParser.derived_source`, `field_mapping["derived_source"]`, `PackMetadata.derived_source`, `StrictPackMetadata.derived_source`,
   the `derived_source` graph property, the `dump_metadata` `null`-omission block, and `TestStrictPackMetadata`.
5. **Kept as A, with justification**: `resolve_derived_pack_source`, `DEFAULT_DERIVED_PACK_SOURCE`, env `DERIVED_PACK_SOURCE` and the twin `source`/`internal` assignment. They are twin-only (sole caller: `DerivedPackParser.__init__`).
6. **Added (GONE)**: the PA132 `is_derived` guard and its test (added by `ba668ad9`, removed with PA132 in `5fa69ffd2`). PA132 is now a 0-byte file.
7. **Added (GONE)**: release-notes `forceUpdate` (`releasenotesconfig.yml`, `StrictForceUpdate`, `structure_test.py`, `release_notes_config_test.py`). Added by `ba668ad9`, removed by `4ccb1e302` (#5566, breaking).
8. **Added (GONE)**: #5531 `MANAGED_PAIRED_KEY`, `ContentItem._add_managed_paired` (item-file `managedPaired`) and the `content_item.pack = self` back-reference. Added by `8d4a68db0`, reverted by `b1a788817`.
   The previous version treated the CHANGELOG 1.39.12 line as live code.
9. **Added (A)**: `DerivedPackParser.is_content_private_only` and `test_derived_pack_inherits_is_content_private_only` (from `1ed43ada0`).
10. **Corrected (K)**: the `get_value` import in `parsers/content_item.py` is now shared with `is_content_private`. Keep it.
11. **Corrected (B)**: the `excludefromtightlycoupled` strip now lives in `ContentItem._data_without_build_flags()` (shared with `remove_ci_injected_keys`, `1ed43ada0`).
    `integration_script.py` no longer imports the key.
12. **Added (K-fix)**: bundled non-derived fixes in `ba668ad9` that must be preserved: the `mandatorily` Cypher parenthesis fix, the `write_depends_on_artifact` post-sweep write,
    the CREATE-vs-MERGE comment, and the scoped `parse_ignored_errors` patch in `validate/tests/test_tools.py`.
13. **Resolved "verify"**: the `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` import in `parsers/pack.py` was added by `ba668ad9` and is used only by `exclusively_managed_paired` (A). The one in `objects/pack.py` pre-existed (K).
14. **Corrected**: the `derived_source` Pack graph property is stored whenever `derivedSource` is authored, not "absent with the flag off".
15. **Corrected**: `split_packs_test.py` has 3569 lines (3558 in `ba668ad9`, +13 from `1ed43ada0`, -2 from `5fa69ffd2`).
16. **Risks**: R8 turned into a requirement. Added R10 (no COOC regression test), R11 (bundled fixes: do not revert the commit), R12 (shared refactor), R13 (comment drift).
17. **Open questions**: Q2 answered. Q1 narrowed to "pass-through vs twin `source`". Added Q10.
