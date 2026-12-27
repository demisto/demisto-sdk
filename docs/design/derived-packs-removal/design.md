# Design: Removing "Derived Packs" while keeping COOC byte-identical

| | |
|---|---|
| **Status** | Approved decisions – ready for implementation |
| **Authors** | IDEX |
| **Date** | 2026-12-10 |
| **Repos** | `demisto-sdk` (HEAD `0e19ec8a9`), `infra` (HEAD `7f78408d2`), `content` (HEAD `b87c520ca0`) |
| **Companion analyses** | [`sdk-analysis.md`](sdk-analysis.md), [`infra-analysis.md`](infra-analysis.md) |

> Line numbers are taken from the HEADs above. The infra analysis was written at `c6b8b0136`. The 4 commits added since
> (`c6b8b0136..7f78408d2`) only touch `marketplace_services.py` / `upload_packs.py` (+3 lines, no derived logic), and every
> infra line below was re-checked at `7f78408d2`.

---

## Table of contents

1. [Background](#1-background)
2. [Goals / Non-goals](#2-goals--non-goals)
3. [Decisions (resolved)](#3-decisions-resolved)
4. [Preserved behavior contract](#4-preserved-behavior-contract)
5. [Target architecture](#5-target-architecture)
6. [SDK change list](#6-sdk-change-list)
7. [Infra change list](#7-infra-change-list)
8. [Content repo impact](#8-content-repo-impact)
9. [Compatibility matrix and SDK pinning](#9-compatibility-matrix-and-sdk-pinning)
10. [Phased rollout](#10-phased-rollout)
11. [Testing and verification](#11-testing-and-verification)
12. [Risks](#12-risks)
13. [Open questions](#13-open-questions)
14. [Task breakdown](#14-task-breakdown)
15. [Appendix A: Investigation A, COOC composition table](#appendix-a-investigation-a-cooc-composition-table)
16. [Appendix B: cross-reference to the analysis docs](#appendix-b-cross-reference-to-the-analysis-docs)
17. [Change log of this document](#change-log-of-this-document)

---

## 1. Background

### 1.1 Where "derived packs" came from

- **demisto-sdk `ba668ad9`** ("Demisto-sdk release 1.39.11", bundles #5483 split packs, #5516, #5527) introduced:
  - the derived-pack ("split pack", "twin") concept: `DerivedPackParser`, `PackParser.derived_pack`, and `Pack.is_derived` / `derived_from`;
  - tightly/loosely-coupled classification: `TIGHTLY_COUPLED_TYPES`, `excludefromtightlycoupled`;
  - generic eligibility: managed / support / deprecated / hidden / `DERIVED_PACKS_EXCLUDE`;
  - the source resolution `derivedSource > DERIVED_PACK_SOURCE > "connectus"`;
  - `managedPaired` / `exclusivelyManagedPaired`;
  - the validators PA136 and MC102;
  - the Neo4j family predicates;
  - the `pack_destinations.json` keys `is_derived`, `parent_pack_id`, `content_items`;
  - the managed mechanism that this design **keeps**: `PackDestination`, `Pack.destination`, `prepare-content --destination`, `write_pack_destinations`,
    isolation, PA137, GR118.

  The same commit carries three unrelated fixes that must survive:
  - the `mandatorily` Cypher parenthesis fix;
  - writing `depends_on.json` after the sweep;
  - a scoped test patch.
- **SDK follow-ups:**
  - `8d4a68db0` / `b1a788817` added and then fully reverted the item-file `managedPaired`, but the 1.39.12 CHANGELOG line still advertises it.
  - `5fa69ffd2` removed PA131 / PA132.
  - `4ccb1e302` removed `forceUpdate`.
  - `1ed43ada0` added the shared `_data_without_build_flags` / `get_value` and made the twin copy `is_content_private_only`.
- **infra `9b937ee6` / `61656564`** (MR !2008; the squash commit and the merge commit share the same tree and patch-id) added the infra consumers:
  - `PackDestinationsMap`, `EXCLUDED_DERIVED_SOURCES`, `is_natively_managed`;
  - the exact-version rule, `clear_managed_paired_flags`;
  - `create_artifacts` routing, `collect_tests` skipping;
  - `ENABLE_SPLIT_PACKS: "true"` in CI.
- **infra follow-ups:**
  - `2d9b856058` (!2045) *extended* the concept: the bypass `zip-derived`, `is_cooc_pack`, `DERIVED_PACK_SUFFIX`.
  - `84609ee029` (!2112) removed the Tightly/Loosely RN filtering.
  - `19b7960f3` (!2177) added `UPLOAD_REVISION_TRACKED_FEATURES` including `cooc`.
  - The branch `origin/fix/ciac-19206-ignore-non-cooc-derived-e434` ("keep only COOC twins") is **not merged**, is superseded by this design and must not be merged (F10).

### 1.2 How COOC works today (verified with probes on content `b87c520ca0`, SDK venv, `ENABLE_SPLIT_PACKS=true`)

COOC is a managed-content feature. In the content repo, exactly three packs, `AWS`, `Azure` and `GCP`, carry `"derivedSource": "cooc"` in `pack_metadata.json`. Each pack contains exactly one
content item: an Integration with the same name as the pack. They are `support: xsoar`, not hidden, not managed and not deprecated. They have no `excludefromtightlycoupled` key, no `deployment.json` and no
metadata `dependencies`.

```mermaid
flowchart TD
    subgraph content["content repo"]
        PM["Packs/AWS/pack_metadata.json<br/>derivedSource: cooc"]
    end
    subgraph sdk["demisto-sdk (ENABLE_SPLIT_PACKS=true in infra CI)"]
        PP["PackParser(AWS)"] -->|"eligible + has integration<br/>+ tightly coupled items"| DPP["DerivedPackParser<br/>id AWSManaged, name 'AWS Managed'<br/>managed=True, source=cooc<br/>is_derived=True, derived_from=AWS"]
        PP --> G[("Neo4j graph<br/>AWS + AWSManaged nodes<br/>integration with 2x IN_PACK")]
        DPP --> G
        G --> ISO["isolate_managed_packs"]
        ISO --> DTO["ContentDTO.dump + write_pack_destinations"]
    end
    subgraph infra["infra content-ci"]
        CA["create_artifacts.py"] --> PD["pack_destinations.json<br/>AWS: MARKETPLACE<br/>AWSManaged: MANAGED_CONTENT, is_derived, parent_pack_id=AWS, source=cooc"]
        PD --> UP["upload_packs.py<br/>AWS blocked on platform + protected from deletion<br/>deps on AWS stripped"]
        PD --> AGG["aggregate_pack_deployments<br/>AWSManaged -> Packs/AWS/deployment.json"]
        PD --> UMC["upload_managed_content<br/>feature=cooc, exact version, revision tracked<br/>clear_managed_paired_flags"]
        UMC --> B[("gs://.../managedcontent/cooc/AWSManaged/&lt;ver&gt;/")]
        BYP["preparing_bucket_and_bypassing<br/>is_cooc_pack(derivedSource) -> zip-derived<br/>PackParser(path).derived_pack"] --> B
    end
    PM --> PP
    DTO --> CA
```

Observed twin outputs (platform). These are the values the new design must reproduce, apart from the keys listed in [section 4.5](#45-intentional-output-differences-the-complete-list):

| Artifact | Field | Value |
|---|---|---|
| `metadata.json` (twin) | `id` / `name` | `AWSManaged` / `AWS Managed` |
| | `source`, `managed`, `internal` | `cooc`, `true`, `false` |
| | `is_derived`, `derived_from` | `true`, `AWS` |
| | `derivedSource` | **absent** (the twin parser does not carry `derived_source`) |
| | `managedPaired`, `exclusivelyManagedPaired` | `true`, `true` (infra later rewrites `managedPaired` to `false`) |
| | `dependencies` | `{}` |
| | `contentItems.integration[0].managedPaired` | `true` (infra later resets it to `false`) |
| | `marketplaces`, `currentVersion`, `serverMinVersion`, `contributors`, `supportedModules`, `authorImage` | copied from / resolved like the original |
| `pack_metadata.json` (twin) | whole file | raw copy of the original (`name: "AWS"`, `derivedSource: "cooc"`) |
| Twin dump tree | files | README, ReleaseNotes, the Integration (same as the original's) |
| `pack_destinations.json` (twin) | entry | `destination: MANAGED_CONTENT`, `source_path: Packs/AWS`, `is_derived: true`, `parent_pack_id: AWS`, `managed: true`, `source: cooc`, `artifact_path: …/content_packs_managed/AWSManaged`, `content_items: ["Integration-AWS"]` |
| `pack_destinations.json` (original) | entry | `MARKETPLACE`, `is_derived: false`, `parent_pack_id: null`, `managed: false`, `source: ""`, `artifact_path: …/content_packs/AWS` |
| Graph | twin node | `object_id` / `node_id` `AWSManaged`, `is_derived=True`, `derived_from=AWS`, `managed=True`, `source=cooc`, `derived_source=None`, `path=Packs/AWS`; `to_nodes` emits only the pack node |
| `metadata.json` (original, flag on) | extra keys | `managedPaired: true`, `exclusivelyManagedPaired: true`, `is_derived: false`, `derived_from: null`, `derivedSource: cooc` |

The same machinery also creates **~530 ConnectUS twins** (`source=connectus`, `internal=true`) for every eligible xsoar pack, for example `Zoom -> ZoomManaged` with 4 items. Removing those twins is the
main purpose of this change.

---

## 2. Goals / Non-goals

### Goals

1. Remove the "derived pack" concept and naming from demisto-sdk and infra. This covers everything in D3 and F3–F7, F11, including the whole loosely/tightly-coupled classification.
2. Keep **COOC exactly as today**:
   - the same `<X>Managed` id/name, `source=cooc`, items, files and metadata values;
   - the same bucket path `managedcontent/cooc/<X>Managed/`;
   - the same per-bucket behavior ([section 4.2](#42-cooc-per-bucket-behavior-f1)) and the same upload, bypass and rollout behavior.

   The only differences are the explicitly enumerated keys in [section 4.5](#45-intentional-output-differences-the-complete-list).
3. Keep the **managed mechanism** untouched: `managed: true`, `PackDestination`, `--destination`, PA137 / GR118 / MC101, isolation, `prepare_managed_and_source`,
   the `managedcontent/<feature>/<pack>/` layout and rollouts.
4. Make the COOC variant deterministic. It must depend on no env var and no feature flag (F6), only on `pack_metadata.json` (F4).
5. Provide a provable golden-equivalence procedure and a phased, reversible cross-repo rollout.

### Non-goals

- Changing `derivedSource` (the name, the semantics, or the strict-schema acceptance) (F2).
- Converting COOC to `managed:platform` + `source:platform` (Option 2 in the infra analysis; rejected by D1).
- Adding a validation for packs that set both `managed: true` and `derivedSource` (F4; see risk R14).
- Cleaning up already-published ConnectUS twins in buckets, BigQuery, `deployment.json` or tenants. That is an operational follow-up ([Phase 5](#phase-5-operational-cleanup-of-connectus-twins-out-of-scope)).
- Writing changelogs or release notes now. The SDK release will need a changelog entry (breaking, external API), which is created later on explicit request.
- Unrelated cleanups (e.g. the 0-byte `PA132_is_valid_default_datasource.py`, the legacy `errors.py:950` PA136 code).

---

## 3. Decisions (resolved)

**All decisions are resolved.** Nothing in this document awaits user confirmation. The former "Decisions requiring user confirmation" list (DC1–DC9) has been replaced by the
final decisions F1–F12 below. The traceability table in [3.4](#34-traceability-former-dc-items--final-decisions) maps the old items to the final ones.

### 3.1 Baseline decisions (unchanged)

| # | Decision |
|---|---|
| D1 | **Option 1.** A minimal, COOC-only "managed variant" is generated by the SDK, with identical output (identity, items, files, bucket path, infra behavior) apart from the keys in section 4.5. |
| D2 | `derivedSource` stays unchanged and is the trigger (restated as F2). |
| D3 | Remove everything else that is "derived": ConnectUS twins and the generic `ENABLE_SPLIT_PACKS` logic, generic eligibility, `DERIVED_PACK_SOURCE` / `DEFAULT_DERIVED_PACK_SOURCE` / `DERIVED_PACKS_EXCLUDE`, the tightly/loosely classification and `excludefromtightlycoupled`, `managedPaired` / `exclusivelyManagedPaired`, PA136, MC102, `is_managed_or_derived` and the family predicates, `get_derived_pack_mapping`, and all "derived" naming except `derivedSource`. |
| D4 | The managed mechanism stays: `managed:true`, `PackDestination`, `Pack.destination`, `pack_destinations.json` (minus derived-only fields), `--destination`, PA137, GR118, MC101, isolation, `prepare_managed_and_source`, `managedcontent/<feature>/<pack>/`, rollouts. |
| D5 | Cleanup of published ConnectUS twins is out of scope. It is only mentioned as an operational follow-up and a risk. |

### 3.2 Final decisions F1–F12

| # | Decision | Rationale |
|---|---|---|
| F1 | **COOC semantics.** COOC = the packs marked `derivedSource: "cooc"` (today AWS, Azure, GCP). **Platform:** only the generated `<X>Managed` variant (`source=cooc`, `managed=True`) is uploaded, and only as managed content under `managedcontent/cooc/<X>Managed/`. The original is blocked from the platform marketplace upload but protected from index/GCS deletion. **All other buckets:** only the original is uploaded. The variant exists in the graph and in `pack_destinations.json` with `artifact_path=""`, but it is not dumped or zipped. Details: [section 4.2](#42-cooc-per-bucket-behavior-f1). | This is exactly today's behavior. Recording it per bucket makes it a testable contract. |
| F2 | The `derivedSource` field name and meaning stay unchanged. | External content contract; the infra bypass reads it from raw `pack_metadata.json`. |
| F3 | **Loosely/tightly-coupled is removed entirely.** Deleted: `TIGHTLY_COUPLED_TYPES` (not renamed), `ContentType.is_tightly_coupled` / `tightly_coupled_types` / `loosely_coupled_types`, `_is_item_tightly_coupled` (parser and object), the "≥1 tightly item" eligibility rule, the per-type skip in `Pack.dump`, `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY`, MC102. **New variant composition:** all of the pack's content items, minus deprecated items (`is_deprecated_content_item`), minus `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD`. The usual per-marketplace filtering in `dump` still applies. | **Output-neutral for COOC:** AWS, Azure and GCP each contain exactly one Integration and no other content item. None of them is deprecated or has `excludefromtightlycoupled`, so the variant contents are identical to today's (probe in Appendix A). **Intended future behavior change:** a non-Integration item added to a COOC pack now reaches platform managed content. Today it is silently dropped, and only MC102 guards against it. |
| F4 | **The variant is generated iff all three hold:** `derivedSource` is non-empty; the pack is not hidden; the pack is not deprecated (`is_deprecated_pack`). Every other check is removed: `support == xsoar`, not-managed, `DERIVED_PACKS_EXCLUDE`, has-eligible-integration, has-tightly-item, the `ENABLE_SPLIT_PACKS` flag. `resolve_derived_pack_source`, `DERIVED_PACK_SOURCE` and `DEFAULT_DERIVED_PACK_SOURCE` (`connectus`) are deleted; `variant.source = derivedSource`. One shared predicate, `should_generate_managed_variant(pack)`, replaces the eligibility code that is duplicated today in the parser and in `objects/pack.py`. | It is the smallest deterministic rule, and AWS/Azure/GCP satisfy it, as they do today. Hidden/deprecated packs keep today's "no variant" behavior. The managed + `derivedSource` edge case is accepted without new validation (R14). |
| F5 | Remove `managedPaired` and `exclusivelyManagedPaired` completely, in the SDK (pack-level and item-level) and in infra (`clear_managed_paired_flags`, its resets and constants are deleted). No variant fields (`is_managed_variant`, `managed_variant_of`, nor the old `is_derived` / `derived_from`) are emitted into `metadata.json`. | Nobody reads them: no infra reader (`git grep`), and the question of external readers is closed (nobody). |
| F6 | No feature flag. The variant is generated whenever the F4 conditions hold. `ENABLE_SPLIT_PACKS` is deleted in the SDK and in infra CI (`.gitlab-ci.variables.yml:72` and the bypass job yml `gitlab-ci.preparing-bucket-and-bypassing.yml:84-85`). | Removes a hidden env dependency and the "silently no COOC" failure mode (infra-analysis C1). |
| F7 | **Rename with dual-write.** `pack_destinations.json` gains `is_managed_variant` (bool) and `managed_variant_of` (parent id or null). SDK **N** writes both the new and the old keys (`is_derived`, `parent_pack_id`) with identical values, and stops writing `content_items`. Infra **Phase 1a** reads "new key, else old key" via `.get` with defaults everywhere (`from_dict`, the exclusion pass at line 58, `is_natively_managed`, `aggregate_pack_deployments.resolve_source_pack_id`), deletes the dead helpers `is_derived_pack`, `derived_pack_ids` and `get_parent_pack_id`, and makes `create_artifacts.py:48-50` and the bypass (`dump_derived_pack` / `zip_derived`) tolerant via `getattr` fallbacks. Infra **Phase 3** reads only the new keys, switches to the new names, and stops writing and reading `content_items` (including the `CommonManaged` entry). SDK **N+1** stops writing the old keys. Graph/object names: `Pack.is_managed_variant`, `Pack.managed_variant_of`. | Every phase stays independently revertible ([section 9](#9-compatibility-matrix-and-sdk-pinning)), and "derived" disappears from the external contract after N+1. `content_items` is read only via `.get`, and nobody uses its value. |
| F8 | **Content cleanup first, then a single SDK removal.** (1) A content PR removes `excludefromtightlycoupled` from the 21 Integration ymls and removes MC102 / PA136 from content's `validation_config.toml`. This is safe with the pinned SDK 1.39.16 because the key is optional there. (2) Only after that PR is merged does SDK N remove the key everywhere: the 15 pykwalify schemas, the 10 strict models, the parser property, the object field, and the key pop inside `ContentItem._data_without_build_flags`. The method itself is **kept** because it is shared with the content-private build flags from `1ed43ada0`. | Content CI consumes SDK master in nightly and with `OVERRIDE_SDK_REF`. If SDK N reaches master before the content PR is merged, ST110 (`Extra.forbid`) fails on the 21 files. The former "two-step / accept-and-strip" option is dropped. |
| F9 | Variants are synthetic and exist only in memory. They are excluded from `validate -a` / `validate` targets (filter in `Initializer.gather_objects_to_run_on`), so content validation does not start validating 3 synthetic packs. Graph-based validations keep seeing them only as graph nodes, which is where they are visible today. | They have no files of their own, and the original is already validated. `-a` and `-g` behave the same. |
| F10 | The unmerged infra branch `origin/fix/ciac-19206-ignore-non-cooc-derived-e434` (commits `487e7e1f4a`, `229d9cc930`, tip `86a8b27b5f`) is superseded and **must not be merged**. Close it and delete the branch. Nothing is ported from it. | It overlaps Phase 1a (`from_dict`, `create_artifacts.py`) and relies on `is_derived`. Its intent (no non-COOC twins) is delivered by SDK N. |
| F11 | Retire PA136 and MC102. Delete the validators, their tests and their entries in `sdk_validation_config.toml`. The codes are not reserved or reused. | PA136 guards the twin naming and MC102 guards the tightly/loosely rule; neither concept exists any more. |
| F12 | Everything else in this design stays: the whole managed / marketplace / destination mechanism; the Cypher change `is_managed_or_derived` → `is_managed` with the self-loop preservation via `elementId(p1) = elementId(p2)`; the removal of `get_derived_pack_mapping`; the removal of the ~530 ConnectUS twins; never `git revert ba668ad9`; preserving the shared code from `1ed43ada0`; Phase 5 operational cleanup out of scope for code. | Continuity with the reviewed design. |

### 3.3 Design choices made in this document

| # | Choice | Rationale |
|---|---|---|
| DS1 | **Naming:** the twin becomes a **managed variant**. Identifiers: see [section 5.3](#53-naming). | "variant" describes what it is (a managed packaging of an existing pack) without implying a generic split concept. |
| DS2 | **Two small single-source helpers.** `should_generate_managed_variant(pack)` (F4) lives in `content_graph/common.py`, next to `is_deprecated_pack`. `is_item_in_managed_variant(item)` (F3) lives in `content_graph/parsers/pack.py`, its only caller. It cannot live in `common.py` because `upload/constants.py` (which defines `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD`) imports `common.py`. | This removes the "mirror, keep in sync" duplication between the parser and `objects/pack.py`. On the object side, the variant's item set is already encoded by its `IN_PACK` edges, so the object needs neither helper. |
| DS3 | Cypher: `is_managed_or_derived(p)` becomes `is_managed(p) = coalesce(p.managed, false)`. The family predicates are deleted and replaced with an explicit `elementId(a) = elementId(b)` self-loop guard. | A variant always has `managed=True`, so `OR is_derived` is redundant. The family predicate (`coalesce(derived_from, object_id)` equality) reduces to "variant involved, or same node", and both cases are covered exactly (R9). |
| DS4 | The graph rebuild relies on the existing parser hash (`ContentGraphInterface._get_latest_content_parser_hash` = `sha1_dir(content_graph/parsers)`, stored as `content_parser_latest_hash`). Release N changes `parsers/pack.py`, so every imported graph is treated as "infra changed" and rebuilt. As belt and braces, the first infra run after the pin bump also sets `DEMISTO_SDK_GRAPH_FORCE_CREATE=true`. | No new mechanism is needed. |
| DS5 | Keep the three bundled fixes from `ba668ad9` and the shared code from `1ed43ada0`. Remove the code **by hand**, never with `git revert ba668ad9`. | R11 / R12 of the SDK analysis. |
| DS6 | **SDK release N lands as a single PR.** The S2.x tasks are commits within it. | SDK master reaches infra nightly immediately (R4), so intermediate states must never reach master. |

### 3.4 Traceability: former DC items → final decisions

| Former item | Final |
|---|---|
| DC1 `managedPaired` / `exclusivelyManagedPaired` | F5 (Option A, approved) |
| DC2 `is_derived` / `derived_from` in `metadata.json` | F5 (no variant fields in `metadata.json`) + F7 (property rename) |
| DC3 generation flag | F6 (no flag) |
| DC4 trigger guards | F4 (exactly three conditions; "not managed" and "non-empty variant" are **dropped**) |
| DC5 `pack_destinations.json` keys | F7 (Option B: rename with dual-write; `content_items` dropped) |
| DC6 sequencing of `excludefromtightlycoupled` | F8 (Option A: content first, single SDK removal in N) |
| DC7 validation of variants | F9 (filter from validate targets) |
| DC8 unmerged infra branch | F10 (close/delete, do not merge, port nothing) |
| DC9 retired codes | F11 |

---

## 4. Preserved behavior contract

"Identical" means byte-identical after JSON parsing with the same key order. `metadata.json` is written with `sort_keys=True`; `pack_destinations.json` is written in
insertion order, so the order is part of the contract. The only exceptions are listed in [section 4.5](#45-intentional-output-differences-the-complete-list).

### 4.1 (a) COOC: `AWS`, `Azure`, `GCP` and their `…Managed` variants

| # | Invariant |
|---|---|
| A1 | A variant exists **iff** `should_generate_managed_variant(pack)` holds: `derivedSource` is non-empty, `hidden` is not true, and `is_deprecated_pack(pack)` is false (F4). No other condition applies: support level, `managed`, env vars, flags and item presence are all ignored. |
| A2 | Variant id = `<pack id>Managed` (`MANAGED_VARIANT_SUFFIX`); `name` = `display_name` = `"<pack name> Managed"`. |
| A3 | Variant `managed = True`, `source = derivedSource` verbatim (`cooc`), `internal = original.internal`. |
| A4 | Variant items = every content item of the original, minus items for which `is_deprecated_content_item` is true, minus types in `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` (TestPlaybook, TestScript, AgentixActionTest) (F3). For AWS/Azure/GCP this is the single Integration, exactly as today. |
| A5 | Items are shared objects with a second `IN_PACK` edge to the variant. The variant's `to_nodes` emits only its pack node. `save()` is a no-op. |
| A6 | Variant relationships = the original's relationships minus `DEPENDS_ON`, plus the relationships of the variant's items, so `dependencies: {}`. |
| A7 | The variant copies all metadata attributes (incl. `.pack-ignore` errors, contributors, `latest_rn_version`, `deprecated`, `private_pack_path`, `is_content_private_only`, `supportedModules`, `pack_metadata_dict`, `hidden`) and delegates `marketplaces`, `url`, `certification`, `author`, `categories` and `use_cases` to the original. It does **not** carry `derived_source`, so the `derivedSource` key is absent from the variant's `metadata.json`. |
| A8 | The variant dump contains the same README, ReleaseNotes and variant items. The normal per-marketplace and `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` filtering of `Pack.dump` still applies; there is no variant-specific skip. `pack_metadata.json` is the raw original copy. |
| A9 | Artifact dir: `<managed_artifacts_dir>/<pack id>Managed`. The original goes to `<artifacts_dir>/<folder>`. |
| A10 | `pack_destinations.json` values are as in section 1.2, plus `is_managed_variant` / `managed_variant_of` (F7). The old keys are kept in N and removed in N+1. `content_items` is no longer written (X7). |
| A11 | Graph: the variant is isolated like any managed pack. The original keeps its node. No `DEPENDS_ON` touches the variant. |
| A12 | The original keeps `derivedSource: cooc` in its `metadata.json` and `pack_metadata.json`. `StrictPackMetadata.derived_source` still accepts it (F2). |
| A13 | Infra: the per-bucket behavior of [4.2](#42-cooc-per-bucket-behavior-f1). In addition:<br/>• the variant reads `Packs/<X>/deployment.json` (via `managed_variant_of`);<br/>• feature `cooc`, exact-version matching, revision tracking, rollouts;<br/>• the bypass recognises the pack via raw `derivedSource` (`is_cooc_pack`) and zips the variant for platform. |

### 4.2 COOC per-bucket behavior (F1)

| Bucket / marketplace | Original `<X>` (e.g. `AWS`) | Variant `<X>Managed` (e.g. `AWSManaged`) |
|---|---|---|
| **`platform`** | Dumped to `content_packs/<X>` but **not uploaded** to the platform marketplace bucket or index. The mechanism is `packs_blocked_from_platform_marketplace()` = managed packs ∪ `excluded_original_pack_ids`, where `excluded_original_pack_ids` = parents of variant entries whose `source` ∈ `{cooc}` (`upload_packs.py:1303-1317`, `copy_and_upload_packs.py:595`). It **stays protected** from index and GCS deletion via `packs_protected_from_deletion()` (`upload_packs.py:346, 1077`). Dependencies on it are stripped (`--remove_managed_deps`). It is skipped by `collect_tests`. | Dumped to `content_packs_managed/<X>Managed` and uploaded **only as managed content** (`upload_managed_content`, feature `cooc`) to `managedcontent/cooc/<X>Managed/<ver>/`, with `managed=True`, `source=cooc`, exact-version matching, revision tracking, rollouts. Bypass: `zip-managed-variant` (`zip-derived` until Phase 3) dumps it for `PLATFORM`. |
| **Every other marketplace** (`xsoar`, `xsoar_saas`, `marketplacev2`, `xpanse`, …) | Uploaded normally as a regular marketplace pack. | Exists in the graph and in `pack_destinations.json` (`destination: MANAGED_CONTENT`, `artifact_path: ""`), but is **not dumped or zipped**. The mechanism is `create_artifacts.py`: managed content is platform-only, so `managed_output=None`, `_packs_for_marketplace` drops managed packs, and `write_pack_destinations` writes `artifact_path=""` for managed packs when `managed_artifacts_dir` is `None`. |

This table is today's behavior. The design changes none of it; only the predicate names change (`is_managed_variant` instead of `is_derived`).

### 4.3 (b) `managed: true` packs (content-private agentix / email-security / silent-playbooks / autonomous; synthetic `CommonManaged`)

| # | Invariant |
|---|---|
| B1 | `Pack.destination == MANAGED_CONTENT`, `prepare-content --destination managed` selection, and `artifact_path` under `managed_artifacts_dir` are unchanged. |
| B2 | PA137 (managed needs `source`), GR118, MC101 and `prepare_managed_and_source` are unchanged. |
| B3 | Isolation (`isolate_managed_packs`) gives the same severed set. The predicate is now `is_managed`, which is identical for these packs. |
| B4 | `pack_destinations.json` entry values are unchanged (`is_derived: false`, `parent_pack_id: null` in N). Dual-write adds `is_managed_variant: false`, `managed_variant_of: null`. These packs never had `content_items`, except the infra-written `CommonManaged` entry, which drops it in Phase 3. |
| B5 | `metadata.json` is unchanged except for X1–X3. |
| B6 | Infra `is_natively_managed` stays `true`, so they keep their versioning rule. |
| B7 | A `managed: true` pack without `derivedSource` never gets a variant. A pack with both gets one (F4 edge case, R14); no such pack exists in content or content-private today. |

### 4.4 (c) Regular marketplace packs

| # | Invariant |
|---|---|
| M1 | Dumped artifacts (files, yml/json content) are identical. For the 21 integrations that carried `excludefromtightlycoupled`, the key was stripped from artifacts before and is now absent from the source (F8), so the artifacts are identical. |
| M2 | `metadata.json` is identical except for X1–X3. |
| M3 | The `pack_destinations.json` entry is identical, plus the dual-write keys. |
| M4 | **Intended change:** packs that today get a ConnectUS twin (about 530, e.g. `Zoom`) no longer have a `<X>Managed` sibling in artifacts, `pack_destinations.json` or the graph. |
| M5 | **Expected (verify):** a ConnectUS twin is a managed pack that shares items with its original, so `_sever_cross_pack_content_relationships` deletes those shared items' non-preserved edges (e.g. `USES` to `Base`) before export. In incrementally updated graphs (`graph update -i`, which recomputes dependencies on the imported, already-isolated graph), the original's computed dependencies may be missing edges today. Once ConnectUS twins are gone, those edges survive, so `dependencies` / `depends_on.json` may **gain** entries for packs that had a ConnectUS twin. This never happens for COOC originals (their variant still exists) or for packs without a twin. The golden check must classify such diffs explicitly (X11). |

### 4.5 Intentional output differences (the complete list)

| # | Artifact | Key / element | Today | After | Decision |
|---|---|---|---|---|---|
| X1 | `metadata.json`, every pack (flag on) | `managedPaired`, `exclusivelyManagedPaired` | present | absent | F5 |
| X2 | `metadata.json`, every pack (flag on) | `contentItems.<type>[].managedPaired` | present | absent | F5 |
| X3 | `metadata.json`, every pack (always) | `is_derived`, `derived_from` | present | absent. No variant field is added (`is_managed_variant` / `managed_variant_of` are excluded from `metadata.json`) | F5 |
| X4 | Bucket COOC variant `metadata.json` | top-level `managedPaired: false` and item `managedPaired: false` (infra-injected) | present | absent (after infra Phase 3) | F5 |
| X5 | Bucket COOC variant `metadata.json` | `exclusivelyManagedPaired: true` | present | absent | F5 |
| X6 | `pack_destinations.json`, every entry | `is_managed_variant`, `managed_variant_of` | absent | added in N (after `source`); the old keys `is_derived` / `parent_pack_id` are kept in N and removed in N+1 | F7 |
| X7 | `pack_destinations.json`, variant entries (and infra `CommonManaged`) | `content_items` | present | absent (SDK from N; infra `CommonManaged` from Phase 3) | F7 |
| X8 | Artifacts, `pack_destinations.json`, graph | ConnectUS `<X>Managed` twins (~530) | present | absent | D3 |
| X9 | Graph node properties | `is_derived`, `derived_from`; item `exclude_from_tightly_coupled` | present | `is_managed_variant`, `managed_variant_of`; item property gone | F3, F7, F8 |
| X10 | Content source and all artifacts | `excludefromtightlycoupled` | in 21 source ymls; stripped from artifacts by `_data_without_build_flags` | absent from source (content PR) and from every artifact; the strip is gone | F8 |
| X11 | `dependencies` / `depends_on.json` of packs that had a ConnectUS twin | possibly missing edges | possibly restored | M5 |
| X12 | Validate results | MC102, PA136 | active | never reported | F11 |
| X13 | Validate `-a` objects | twins validated (infra CI, flag on) | variants not validated | F9 |

Nothing else may differ. In particular, the COOC variant's `id`, `name`, `source`, `managed`, `internal`, `marketplaces`, `currentVersion`, items, files, artifact paths and bucket path are **identical**.

---

## 5. Target architecture

### 5.1 Before

```mermaid
flowchart LR
    ENV["ENABLE_SPLIT_PACKS<br/>DERIVED_PACK_SOURCE<br/>DERIVED_PACKS_EXCLUDE"] --> PP
    MD["pack_metadata.json<br/>(derivedSource optional)"] --> PP["PackParser"]
    PP -->|"generic eligibility:<br/>not managed, xsoar, not deprecated,<br/>not hidden, not excluded,<br/>has Integration, has tightly item"| TW["DerivedPackParser<br/>source = derivedSource | env | connectus<br/>internal |= connectus<br/>items = TIGHTLY_COUPLED_TYPES - opt-out - deprecated"]
    TW -->|"~530 connectus + 3 cooc"| RP["RepositoryParser"]
    PP --> RP
    RP --> PK["Pack: is_derived, derived_from,<br/>is_managed_paired(), is_exclusively_managed_paired()"]
    PK --> MDJ["metadata.json<br/>+ managedPaired / exclusivelyManagedPaired<br/>+ is_derived / derived_from"]
    PK --> PDJ["pack_destinations.json<br/>is_derived / parent_pack_id / content_items"]
    PK --> CY["Cypher: is_managed_or_derived,<br/>pack_family_key, are_in_the_same_split_pack_family"]
    PK --> V["PA136, MC102, PA134 skip"]
```

### 5.2 After

```mermaid
flowchart LR
    MD["pack_metadata.json<br/>derivedSource: cooc"] --> PP["PackParser"]
    PP -->|"should_generate_managed_variant:<br/>derivedSource set<br/>and not hidden<br/>and not deprecated"| MV["ManagedVariantParser<br/>id X+Managed, name 'X Managed'<br/>managed=True, source=derivedSource<br/>internal=original.internal"]
    MV -->|"3 cooc only"| RP["RepositoryParser"]
    PP --> RP
    RP --> PK["Pack: is_managed_variant, managed_variant_of"]
    PK --> MDJ["metadata.json<br/>(no managedPaired / variant keys)"]
    PK --> PDJ["pack_destinations.json<br/>is_managed_variant / managed_variant_of<br/>(+ is_derived / parent_pack_id in N only)<br/>no content_items"]
    PK --> CY["Cypher: is_managed(p)<br/>+ elementId self-loop guard"]
    SEL["is_item_in_managed_variant<br/>(not deprecated,<br/>not CONTENT_TYPES_EXCLUDED_FROM_UPLOAD)"] -.-> MV
    INIT["validate initializer<br/>filters variants (F9)"] -.-> PK
```

### 5.3 Naming

| Today | After | Where |
|---|---|---|
| `DerivedPackParser` | `ManagedVariantParser` | `parsers/pack.py` |
| `PackParser.derived_pack`, `_generate_derived_pack()` | `PackParser.managed_variant`, `_generate_managed_variant()` | `parsers/pack.py` |
| `PackParser._is_derived_pack_eligible`, `_has_eligible_integration`, `Pack._is_derived_pack_eligible` | `should_generate_managed_variant(pack)` (single predicate, F4) | `content_graph/common.py` |
| `PackParser._is_item_tightly_coupled`, `Pack._is_item_tightly_coupled` | `is_item_in_managed_variant(item)` = not `is_deprecated_content_item(item)` and type ∉ `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` (F3). The object side needs no replacement. | `parsers/pack.py` |
| `ContentType.is_tightly_coupled`, `tightly_coupled_types`, `loosely_coupled_types` | **deleted** (F3) | `content_graph/common.py` |
| `TIGHTLY_COUPLED_TYPES` | **deleted**, not renamed (F3) | `content_graph/common.py` |
| `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY` | **deleted** (F3, F8) | `content_graph/common.py` |
| `DERIVED_PACK_SUFFIX` | `MANAGED_VARIANT_SUFFIX = "Managed"` | `content_graph/common.py` |
| `Pack.is_derived`, `Pack.derived_from` | `Pack.is_managed_variant`, `Pack.managed_variant_of` | `objects/pack.py`, graph node properties |
| `is_managed_or_derived(p)` | `is_managed(p)` | `queries/common.py` |
| `pack_family_key`, `are_in_the_same_split_pack_family` | deleted; `is_same_node(a, b)` = `elementId(a) = elementId(b)` | `queries/common.py` |
| `remove_split_pack_dependencies` | `remove_managed_pack_dependencies` | `queries/dependencies.py` |
| `depends_on_is_not_between_twins` | `depends_on_is_not_managed` | `queries/nodes.py` |
| `pack_destinations.json` `is_derived`, `parent_pack_id` | `is_managed_variant`, `managed_variant_of` (dual-write in N, F7) | wire format |
| infra `DERIVED_PACK_SUFFIX` | `MANAGED_VARIANT_SUFFIX` | `notify_bypass_triggerer.py`, `preparing_bucket_and_bypassing.py` |
| infra `EXCLUDED_DERIVED_SOURCES` | `MANAGED_VARIANT_SOURCES` | `pack_destinations.py` |
| infra `PackDestinationEntry.is_derived` / `parent_pack_id` | `.is_managed_variant` / `.managed_variant_of` (Phase 1a) | `pack_destinations.py` |
| infra `get_parent_pack_id`, `is_derived_pack`, `derived_pack_ids` | **deleted** (Phase 1a; no non-test callers) | `pack_destinations.py` |
| infra `excluded_derived_pack_ids` | **deleted** (Phase 3; its only consumer is the `managedPaired` reset) | `pack_destinations.py` |
| infra `EditedPack.derived`, `dump_derived_pack`, `zip_derived`, CLI `zip-derived` | `EditedPack.is_managed_variant`, `dump_managed_variant`, `zip_managed_variant`, CLI `zip-managed-variant` (renamed in Phase 3 for the COOC managed variant only; no deprecation alias, since `zip-derived` is not called outside infra, Q5) | `preparing_bucket_and_bypassing.py` |
| `derivedSource` / `derived_source` | **unchanged** (F2) | everywhere |

---

## 6. SDK change list

All paths are relative to `demisto_sdk/commands/` unless stated otherwise. **Release N** = the single main PR (DS6). It may be **merged only after infra Phase 1a and the content PR (Phase 1b) are both merged**. **N+1** = the follow-up that only stops writing the old `pack_destinations.json` keys.

### 6.1 `content_graph/common.py`

| Lines | Symbol | Action (N) |
|---|---|---|
| 334-347 | `ContentType.is_tightly_coupled`, `tightly_coupled_types`, `loosely_coupled_types` | Delete (F3). |
| 454-470 | `TIGHTLY_COUPLED_TYPES` (+ comment) | Delete (F3). No replacement constant. |
| 472-473 | `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY` | Delete (F3, F8). |
| 476-480 | `PackDestination` | Keep. |
| 483 | `DERIVED_PACK_SUFFIX` | Rename to `MANAGED_VARIANT_SUFFIX`. |
| 485-486 | `ENABLE_SPLIT_PACKS` | Delete (F6). |
| 488-496 | `DEFAULT_DERIVED_PACK_SOURCE`, `resolve_derived_pack_source` | Delete (F4). |
| 499-515 | `DERIVED_PACKS_EXCLUDE_ENV`, `DERIVED_PACK_ALLOWED_SUPPORT_LEVELS`, `DERIVED_PACKS_EXCLUDE_SEPARATOR`, `derived_pack_exclusions` | Delete (F4). Also drop the `XSOAR_SUPPORT` import if it becomes unused. |
| 518-549 | `DEPRECATED_FIELD`, `is_deprecated_entity`, `is_deprecated_content_item` | Keep (item selection, F3). Reword the comment at 518 to "used by the managed-variant rules". |
| 552-560 | `is_deprecated_pack` | **Keep** (F4 condition). |
| new | `should_generate_managed_variant(pack: Any) -> bool` | `bool(getattr(pack, "derived_source", None)) and not getattr(pack, "hidden", False) and not is_deprecated_pack(pack)`. Docstring: "The three F4 conditions; nothing else (no support, managed, env or flag check)." |

### 6.2 `content_graph/parsers/pack.py`

| Lines | Symbol | Action |
|---|---|---|
| 30-44, 63 | imports | Drop `DEFAULT_DERIVED_PACK_SOURCE`, `DERIVED_PACK_*`, `ENABLE_SPLIT_PACKS`, `derived_pack_exclusions`, `is_deprecated_pack`. Import `MANAGED_VARIANT_SUFFIX`, `should_generate_managed_variant`, `is_deprecated_content_item`. **Keep** `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` (now used by item selection). |
| new (module level) | `is_item_in_managed_variant(item: ContentItemParser) -> bool` | `item.content_type not in CONTENT_TYPES_EXCLUDED_FROM_UPLOAD and not is_deprecated_content_item(item)` (F3, DS2). |
| 222-223 | `PackMetadataParser.derived_source` | **Keep** (F2). Reword the comment (it currently points at `resolve_derived_pack_source`). |
| 350-353 | `self.derived_pack = … if ENABLE_SPLIT_PACKS and not metadata_only` | `self.managed_variant: Optional[ManagedVariantParser] = None if metadata_only else self._generate_managed_variant()`. |
| 361-367 | `_is_item_tightly_coupled` | Delete (F3). |
| 369-398 | `_is_derived_pack_eligible` | Delete. Replaced by `should_generate_managed_variant(self)` (F4). |
| 400-407 | `_has_eligible_integration` | Delete (F4). |
| 409-422 | `exclusively_managed_paired` | Delete (F5). |
| 424-463 | `_generate_derived_pack` → `_generate_managed_variant` | Return `None` unless `should_generate_managed_variant(self)`. `items = [item for item_list in self.content_items.iter_lists() for item in item_list if is_item_in_managed_variant(item)]`. **No** emptiness check, managed check or warning (F4). Variant id = `f"{object_id}{MANAGED_VARIANT_SUFFIX}"`. For each item: `item.add_to_pack(variant_id)`, `variant.content_items.append(item)`, `variant.relationships.update(item.relationships)`. Keep the comment explaining why `to_nodes` must not re-emit items. |
| 598 | `field_mapping["derived_source"]` | Keep. |
| 647-775 | `DerivedPackParser` | Rename to `ManagedVariantParser(original_parser, variant_id)`. Keep every copied attribute (661-697, 717-738) and every delegating property. Changes:<br/>• `source = original_parser.derived_source` (701-703);<br/>• `internal = original_parser.internal` (706-708; the `connectus` clause is deleted);<br/>• `is_managed_variant = True`, `managed_variant_of = original_parser.object_id`;<br/>• **delete** `exclusively_managed_paired` (712);<br/>• **do not** add `derived_source` (A7). |

### 6.3 `content_graph/parsers/repository.py`

| Lines | Action |
|---|---|
| 15-18, 41 | Import / type `ManagedVariantParser`. |
| 64-66 | Append `pack.managed_variant` when it is not `None`. |

### 6.4 `content_graph/parsers/content_item.py`

| Lines | Action |
|---|---|
| 17 | Drop the `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY` import. |
| 257-260 | Delete the `exclude_from_tightly_coupled` property (F8). **Keep `get_value`**: it is shared with `is_content_private` (line 265), from `1ed43ada0`. |

### 6.5 `content_graph/objects/content_item.py`

| Lines | Action |
|---|---|
| 39, 66 | Delete the `EXCLUDE_FROM_TIGHTLY_COUPLED_KEY` import and the field `exclude_from_tightly_coupled` (F8). |
| 310-314 | `_data_without_build_flags`: **keep the method**. It is called from `content_item.py:298`, `list.py:53`, `parsing_rule.py:27`, `integration_script.py:115` and `modeling_rule.py:45`, and still applies `remove_ci_injected_keys` (content-private build flags, `1ed43ada0`). Delete only the `data.pop(EXCLUDE_FROM_TIGHTLY_COUPLED_KEY, None)` line (313) and update the docstring. |

### 6.6 `content_graph/objects/pack.py`

| Lines | Symbol | Action |
|---|---|---|
| 41-55 | imports | Drop the derived symbols, `ENABLE_SPLIT_PACKS`, `is_deprecated_content_item`, `is_deprecated_pack`. Keep `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` (still used at 676 and 868). |
| 163-167 | `is_derived`, `derived_from`, `exclusively_managed_paired` | Rename to `is_managed_variant: bool = False` and `managed_variant_of: Optional[str] = None`. Delete `exclusively_managed_paired`. |
| 192-197 | `destination` | Keep. |
| 199-261 | `_is_item_tightly_coupled`, `_is_derived_pack_eligible`, `is_managed_paired`, `is_exclusively_managed_paired` | Delete (F3, F4, F5). The object keeps no eligibility predicate: its only callers were `is_managed_paired` / `is_exclusively_managed_paired` and MC102, which are all deleted. Any future object-side need must call `should_generate_managed_variant`. |
| 540-548 | `excluded_fields_from_metadata` | Add `"is_managed_variant"` and `"managed_variant_of"` (F5). Do **not** use `Field(exclude=True)`: that would also drop them from `to_dict()` and therefore from the graph node. |
| 562-564 | `derived_source` omission | **Keep** (A7 / A12). |
| 580-584 | `managedPaired` / `exclusivelyManagedPaired` | Delete (F5). |
| 698-704 | per-type skip for the twin in `dump` | **Delete** (F3). The variant's `content_items` already holds exactly the selected items: in the parser path via `ManagedVariantParser.content_items`, and in the graph path via its `IN_PACK` edges. The generic filters at 676-697 (`CONTENT_TYPES_EXCLUDED_FROM_UPLOAD`, marketplace) still apply. |
| 961-968 | `to_nodes` | Same logic, renamed check and comment. |
| 970-974 | `save` | Same logic, renamed check and comment. |
| 465-518 | `_dump_pack_metadata` | No change. |

### 6.7 `content_graph/objects/pack_metadata.py`

| Lines | Action |
|---|---|
| 19 | Drop the `ENABLE_SPLIT_PACKS` import. |
| 75-76 | `derived_source` (alias `derivedSource`): **keep**. Reword the comment. |
| 179-209 | Delete `pack_is_managed_paired`, `item_is_tightly_coupled` and the related comments. |
| 470-520 `_add_item_to_metadata_list` | Drop the two kwargs and the item `managedPaired` emission (480-482). |

### 6.8 `content_graph/objects/repository.py`

| Lines | Action |
|---|---|
| 170-175 | `_artifact_path`: `if pack.is_managed_variant: return output_dir / pack.object_id`. |
| 181-187 | Delete `get_derived_pack_mapping` (no in-repo caller, no infra caller). |
| 208-218 | Entry (N): keep `"is_derived"` / `"parent_pack_id"` in place, with values from `pack.is_managed_variant` / `pack.managed_variant_of`. Insert `"is_managed_variant"` and `"managed_variant_of"` right **after** `"source"` (and before `artifact_path`) (F7). **N+1:** remove the two old keys. |
| 235-240 | Delete the `content_items` block (F7). |

Resulting key order per version:

| SDK | `pack_destinations.json` entry keys (in order) |
|---|---|
| ≤ 1.39.16 | `pack_id, pack_name, current_version, destination, source_path, is_derived, parent_pack_id, managed, source, artifact_path[, content_items]` |
| **N** | `pack_id, pack_name, current_version, destination, source_path, is_derived, parent_pack_id, managed, source, is_managed_variant, managed_variant_of, artifact_path` |
| **N+1** | `pack_id, pack_name, current_version, destination, source_path, managed, source, is_managed_variant, managed_variant_of, artifact_path` |

### 6.9 Neo4j queries (`content_graph/interface/neo4j/queries/`)

| File:lines | Action |
|---|---|
| `common.py:41-48` | Delete `pack_family_key` and `are_in_the_same_split_pack_family`. Add `is_same_node(a, b) -> f"elementId({a}) = elementId({b})"`. |
| `common.py:51-53` | `is_managed_or_derived` becomes `is_managed(pack) -> f"coalesce({pack}.managed, false)"`. |
| `dependencies.py:43-55` | Drop the family line. `elementId(p1) <> elementId(p2)` already exists. Use `is_managed`. **Keep the `mandatorily` fix.** |
| `dependencies.py:77-86` | Keep the sweep, `prune_severed_dependencies` and `write_depends_on_artifact`. Call the renamed `remove_managed_pack_dependencies`. |
| `dependencies.py:89-106` | `WHERE is_managed(a) OR is_managed(b) OR is_same_node(a, b)` (R9 identity). Reword the log text. |
| `dependencies.py:142-151` | `r.from_metadata = false OR is_same_node(p1,p2) OR is_managed(p1) OR is_managed(p2)`. |
| `dependencies.py:196-212` | Drop the family line (the `elementId` inequality is already there). Use `is_managed`. Reword the comments. |
| `isolation.py:1-93` | Use `is_managed` + `is_same_node` in `_sever_managed_pack_dependencies`. `_sever_cross_pack_content_relationships` uses `is_managed`. Keep `PRESERVED_RELATIONSHIP_TYPES`. Reword the docstrings. |
| `nodes.py:76-84` | `depends_on_is_not_managed`: `type(r) <> DEPENDS_ON OR (NOT is_same_node(s,t) AND NOT is_managed(s) AND NOT is_managed(t))`. |
| `relationships.py:190-217` | `WHERE NOT is_same_node(p1,p2) AND NOT is_managed(p1) AND NOT is_managed(p2)`. **Keep the CREATE-vs-MERGE comment.** |

Equivalence argument: in every graph the SDK builds, a twin/variant has `managed=True`, so
`coalesce(managed) OR coalesce(is_derived)` ≡ `coalesce(managed)`. With the pack `object_id` uniqueness constraint,
`coalesce(derived_from, object_id)` equality ≡ "one side is a twin of the other" ∨ "same node". The first case implies `is_managed`, and the second is `is_same_node`.

### 6.10 Validation

| Item | Action |
|---|---|
| `validate/validators/PA_validators/PA136_derived_pack_naming_conflict.py` | Delete (F11). |
| `validate/validators/MC_validators/MC102_no_loose_item_added_to_tightly_coupled_pack.py` | Delete (F3, F11). |
| `validate/validators/PA_validators/PA134_supported_modules_coverage.py:57-59` | Delete the `is_derived` skip (F9 makes it redundant). |
| `validate/initializer.py:678-689` (`gather_objects_to_run_on`, `ALL_FILES` branch) | Filter out packs with `is_managed_variant` from `content_objects_to_run` (F9). `-g` / `-i` use `BaseContent.from_path` and never see variants. |
| `validate/sdk_validation_config.toml:433-434, 764-766` | Remove `MC102` and `PA136`. Keep `PA137`, `GR118`, and the `MC101` warning. |
| `PA137`, `GR118`, `MC101`, `validate/tools.py:42-73` | No change. MC101 does not fire on `AWSManaged` under `-a`, because variants are filtered out. |
| `common/errors.py:950` and `hook_validations/pack_unique_files.py:595` (legacy PA136, a different meaning) | No change (unrelated legacy code). |

Graph-based validators run against the graph. Variants are graph nodes there, as they already are in infra CI with the flag on. They have no dependencies and only share
the original's items, so GR118 and the other GR validators report the same results (verified in [11.2](#112-golden-equivalence-check-old-vs-new-sdk), step 8).

### 6.11 Schemas and strict models (N, gated on the content PR, F8)

Merge only after the content PR (Phase 1b) is on content master.

- Legacy pykwalify schemas (`common/schemas/`, 15 files): `agentixaction.yml`, `agentixagent.yml`, `assetsmodelingrule.yml`, `casefield.yml`, `classifier.yml`,
  `classifier_5_9_9.yml`, `correlationrule.yml`, `incidentfield.yml`, `incidenttype.yml`, `indicatorfield.yml`, `integration.yml`, `mapper.yml`, `modelingrule.yml`,
  `parsingrule.yml`, `reputation.yml`. Remove `excludefromtightlycoupled: {type: bool}`.
- Strict models (10 models in 9 files), remove `exclude_from_tightly_coupled`:
  - `strict_objects/base_strict_model.py:147-148` (`_BaseIntegrationScript`) and `:257-258` (`AgentixBase`);
  - `case_field.py:78`, `classifier.py:42`, `incident_type.py:23`, `indicator_field.py:62`, `indicator_type.py:53`, `mapper.py:33`, `modeling_rule.py:24`, `parsing_rule.py:24`.
- `strict_objects/pack_meta_data.py:112-113` `StrictPackMetadata.derived_source`: **keep** (F2). Reword the comment.

### 6.12 Tests (focused)

Rename `content_graph/tests/split_packs_test.py` (3569 lines) to `content_graph/tests/managed_packs_test.py` and trim it. Keep the managed coverage, adapt the twin coverage to
variants, and delete everything about generic derivation and tightly/loosely coupling.

| Class / test | Action |
|---|---|
| `TestPackDestination`, `TestPackDestinationProperty`, `TestPA137ManagedPackMustHaveSource`, `TestStrictPackMetadata`, `TestContentDTODestinationFiltering`, `TestPackDestinationsCurrentVersion`, `TestPackDestinationsArtifactPath`, `TestPackDestinationsDumpDirectories`, `TestContentDTOMappingAPI.test_get_pack_destination_mapping`, `TestPackDestinationsSourceVsDumpedSource`, `TestSharedDeprecationPredicate` (both item and pack parts: `is_deprecated_pack` is kept), helpers | Keep. Update the helpers' parameters. |
| `TestPackDestinationsJson` | Keep. Update the expected keys to the N order (dual-write, no `content_items`). |
| `TestDerivedPackParser` (incl. `test_derived_pack_inherits_is_content_private_only`, `test_derived_pack_inherits_the_pack_ignore_of_the_original`), `TestDerivedPackCarriesNoPackLevelDependencies`, `TestDependencyQueriesExcludeTwinsAndManagedPacks`, `TestPreserveQueryExcludesTwinDependsOn`, `TestDependsOnRemovalClearsTwinEdges`, `TestSplitPackDependencySweep`, non-family parts of `TestSplitPackFamilyPredicates` | **Adapt** to `ManagedVariantParser` / `derivedSource`-triggered variants. Drop the connectus and env cases. |
| `TestDeprecatedItemsAreNotTightlyCoupled` | **Replace** with new focused test #2. |
| `TestDerivedPackEligibility`, `TestDerivedPackRequiresAnIntegration` | **Replace** with new focused test #1. |
| `TestContentTypeCoupling`, `TestDerivedPackSuffix`, `TestResolveDerivedPackSource`, `TestIsItemTightlyCoupled`, `TestPA136DerivedPackNamingConflict`, `TestContentDTOMappingAPI.test_get_derived_pack_mapping`, `TestFeatureFlag`, family parts of `TestSplitPackFamilyPredicates`, `TestIsManagedPaired`, `TestManagedPairedTopLevelMetadata`, `TestManagedPairedContentItemMetadata`, `TestManagedPairedEndToEnd`, `TestExclusivelyManagedPairedMetadata`, `TestDerivedPackExclusions`, `TestExcludeFromTightlyCoupledOptOut` | Delete. |
| `content_graph/tests/managed_pack_isolation_test.py` | Rename the `create_pack(..., is_derived=, derived_from=)` helper parameters. **Adapt** `TestDerivedPacksAreIsolated.test_derived_pack_carrying_both_flags_is_isolated`, `test_dependency_between_a_pack_and_its_own_twin_is_severed`, `test_edge_between_items_sharing_the_origin_pack_of_a_twin_survives` and `test_both_in_pack_edges_of_a_tightly_coupled_item_survive` (renamed `…_of_a_variant_item_survive`). **Delete** `test_derived_pack_without_the_managed_flag_is_isolated`, `test_derived_pack_with_managed_false_is_isolated` and `test_twin_dependency_is_severed_by_family_key_alone`: a variant with `managed` false cannot exist any more, and the family key is gone. |
| `content_graph/tests/repository_parser_parse_test.py:55-56` | `managed_variant = None`. |
| `validate/tests/MC_validators_test.py` | Delete the MC102 tests and `_make_pack` (if it is MC102-only). Keep MC101. |
| `validate/tests/PA_validators_test.py` | Delete `test_PackSupportedModulesCoverageValidator_skips_derived_pack`. |

New focused tests (the complete set; no extra matrices):

1. **Generation iff F4:** a pack with `derivedSource` yields a variant. No variant is produced when `derivedSource` is unset, when `hidden: true`, or when the pack is deprecated (explicit `deprecated: true`). This is a single 4-case parametrize on `PackParser`.
2. **Composition:** a `derivedSource` pack with an Integration, a Script, a Playbook, a deprecated Integration and a TestPlaybook yields a variant holding exactly the Integration, the Script and the Playbook. The test also covers variant identity: id, name, `managed`, `source = derivedSource`, `internal`, `is_managed_variant`, `managed_variant_of`, and no `derived_source`.
3. **`metadata.json`:** `derivedSource` is propagated to the original's `metadata.json`. This is currently untested (SDK R10). It is absent from the variant's `metadata.json` and absent when unset. Neither file contains `is_managed_variant`, `managed_variant_of`, `is_derived`, `derived_from`, `managedPaired` or `exclusivelyManagedPaired`.
4. **`pack_destinations.json` dual-write:** the variant and original entries carry `is_managed_variant == is_derived` and `managed_variant_of == parent_pack_id`, in the N key order, with no `content_items`.
5. **Cypher self-loop:** the generated dependency / isolation / preserve queries contain the `elementId(…) = elementId(…)` guard (`is_same_node`). In the adapted isolation test, a `DEPENDS_ON` from a pack to itself is not kept.
6. **Validate targets:** `Initializer.gather_objects_to_run_on` in `ALL_FILES` mode excludes `is_managed_variant` packs (`validate/tests/validators_test.py`).

### 6.13 Docs

No user-facing `.md` under `demisto_sdk/` mentions derived packs (`git grep`). Only docstrings and comments need rewording: the ones listed above, plus the
`content_graph/commands/{common,create,update}.py`, `interface/graph.py:323-326` and `neo4j_graph.py:971-982` docstrings that mention "derived".
The SDK release will need a changelog entry. It is breaking because `PackParser.derived_pack`, `Pack.is_derived`, `ContentDTO.get_derived_pack_mapping`, the env vars and the `excludefromtightlycoupled` key are all removed. The entry is created later, on explicit request only.

---

## 7. Infra change list

Phases: **P1a** = tolerance (works with SDK 1.39.16 **and** SDK N/N+1, no pin change). **P3** = cleanup + pin bump to N (no longer works with 1.39.16). **P4** = pin bump to N+1 only.

### 7.1 CI / YAML

| Location | P1a | P3 |
|---|---|---|
| `.gitlab/ci/content-ci/ci/.gitlab-ci.variables.yml:72` `ENABLE_SPLIT_PACKS: "true"` | keep (the pinned 1.39.16 needs it) | **delete** (F6), in the same MR as the pin bump |
| `.gitlab/ci/content-ci/ci/gitlab-ci.preparing-bucket-and-bypassing.yml:84-85` `ENABLE_SPLIT_PACKS` (bypass job) | keep | **delete** (F6) |
| same file `:236-248` `zip-derived` step | keep (unchanged; this is the only caller of `zip-derived`, Q5) | call `zip-managed-variant` (same MR as the sub-command rename). Reword the comment |
| `.gitlab-ci.global.yml:1094-1100` nightly `pip install …@${SDK_REF}`; `.gitlab-ci.variables.yml:68-69` `SDK_REF` / `OVERRIDE_SDK_REF` | no change (they drive the merge gates of section 9) | no change |
| `.gitlab-ci.global.yml:675, 1518`; `.gitlab-ci.bucket-upload.yml:904` (`graph update -i`) | no change | run the first pipeline after the bump with `DEMISTO_SDK_GRAPH_FORCE_CREATE=true` (already set at `.gitlab-ci.global.yml:1724` and `bucket-upload.yml:247` for some jobs). The parser hash forces a rebuild anyway (DS4) |
| `pyproject.toml:51`, `poetry.lock:1163-1164` `demisto-sdk = "1.39.16"` | no change | bump to N (P4: bump to N+1) |
| GitLab project-level variables (`ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE`) | optional check by the user (O0.2) | **deleted by the user** if present: user-owned operational step, not part of the MR (O3.1; Q1 resolved) |
| `DERIVED_PACKS_EXCLUDE` in `.gitlab-ci.variables.yml` (former optional R6 mitigation) | **not adopted** (Q2 resolved: accept the window, mitigated by owner-controlled merge sequencing) | n/a |

### 7.2 `Tests/Marketplace/pack_destinations.py`

| Lines | P1a | P3 |
|---|---|---|
| 13-14 `COOC_PACK_SOURCE` | — | reword the comment |
| 16-18 `EXCLUDED_DERIVED_SOURCES` | — | rename to `MANAGED_VARIANT_SOURCES` (same value `{cooc}`) |
| 28-44 `PackDestinationEntry` | rename the fields `is_derived` → `is_managed_variant: bool = False` and `parent_pack_id` → `managed_variant_of: str \| None = None`. Keep `content_items` (default `[]`) | delete the `content_items` field |
| 50-63 exclusion pass (line 58) | read `entry.is_managed_variant` / `entry.managed_variant_of` | keep the semantics (a variant whose source is in `MANAGED_VARIANT_SOURCES` excludes its parent from platform); rename the locals |
| 96-116 `from_dict` (**108 `raw["is_derived"]`**, crash point C5) | `is_managed_variant = raw.get("is_managed_variant", raw.get("is_derived", False))`; `managed_variant_of = raw.get("managed_variant_of", raw.get("parent_pack_id"))`; `content_items = raw.get("content_items", [])` unchanged | read only the new keys: `raw.get("is_managed_variant", False)`, `raw.get("managed_variant_of")`. Stop reading `content_items` |
| 144-147 `get_parent_pack_id`, 171-173 `is_derived_pack`, 192-194 `derived_pack_ids` | **delete** (no non-test callers), together with their tests | — |
| 175-178 `is_natively_managed = managed and not is_derived` | use `is_managed_variant` | — |
| 202-221 `excluded_original_pack_ids`, `excluded_derived_pack_ids`, `packs_blocked_from_platform_marketplace`, `packs_protected_from_deletion` | — | keep `excluded_original_pack_ids` and the blocked / protected semantics (F1). Delete `excluded_derived_pack_ids` and `_excluded_derived_pack_ids`: the only consumer is the `managedPaired` reset (F5) |

### 7.3 Marketplace upload, artifacts, collection

| Location | P1a | P3 |
|---|---|---|
| `Tests/Marketplace/upload_packs.py:346, 1077` (`packs_protected_from_deletion`), `:1303-1317` (blocked / excluded originals), `:1359-1382` (`managed_dep_ids`) | — | no behavior change; reword the comments ("derived cooc twins" → "COOC managed variants") |
| `Tests/Marketplace/copy_and_upload_packs.py:595` | — | comments only |
| `Tests/scripts/create_artifacts_graph/create_artifacts.py:48-50` `_is_managed_content_pack = managed or is_derived` (crash point C4) | `bool(pack.managed) or bool(getattr(pack, "is_managed_variant", getattr(pack, "is_derived", False)))` | `bool(pack.managed) or pack.is_managed_variant`. Reword the comments at 197 / 212 / 371 / 403 |
| `Tests/scripts/collect_tests/collect_tests.py:355-375` `get_skipped_pack_ids` | — | rename the comments / logs. Behavior unchanged |

### 7.4 Managed content

| Location | P1a | P3 |
|---|---|---|
| `managed_content/aggregate_pack_deployments.py:268-276` `resolve_source_pack_id` | read `entry.is_managed_variant` / `entry.managed_variant_of` | — |
| same `:337-343, 425-450` | — | comments only; fix the stale "key is AWS not AWSManaged" comment |
| `managed_content/upload_managed_content.py:77-85` `MANAGED_PAIRED_*` | — | delete (F5) |
| same `:352-433` `_reset_managed_paired_*`, `clear_managed_paired_flags` | — | delete (F5). This removes the X4 injection |
| same `:471-479` `uses_exact_version_matching` | — | keep. Reword the docstring ("managed variants and `common` use exact versions") |
| same `:589, 597, 1269` `is_natively_managed` | — | keep |
| same `:920-924` reset for `excluded_derived_pack_ids` | — | delete (F5) |
| `managed_content/create_common_managed_pack.py:33, 187-213` `MANAGED_PAIRED_KEY` / `managedPaired` reset | — | delete (F5) |
| same `:456-468` `build_destination_entry` (`is_derived: False`, `parent_pack_id: None`, `content_items`) | also write `is_managed_variant: False`, `managed_variant_of: None` (dual-write; keep `content_items`) | drop the old pair **and** `content_items` (and the `content_items` parameter) (F7) |
| `managed_content/notify_bypass_triggerer.py:70, 566-568` `DERIVED_PACK_SUFFIX`, `is_branch_pack` | — | rename to `MANAGED_VARIANT_SUFFIX`. Logic unchanged |
| `managed_content/preparing_bucket_and_bypassing.py:34-47` docstring | — | reword |
| same `:156-157` `COOC_SOURCE`, `DERIVED_PACK_SUFFIX` | — | rename the suffix constant |
| same `:330-331` `EditedPack.derived` | — | rename to `is_managed_variant` |
| same `:459-461` `is_cooc_pack` (reads raw `derivedSource`) | — | **unchanged** (F2) |
| same `:464-466` `managed_pack_id` | — | unchanged |
| same `:500-510`, `:567`, `:574-575` | — | renames only |
| same `:581-614` `dump_derived_pack` / `zip_derived`: `sdk_pack_parser.ENABLE_SPLIT_PACKS` (crash point **C2**), `PackParser(path).derived_pack` (**C3**) | SDK-version tolerance only (no rename, no external compatibility shim, Q5): `flag_on = getattr(sdk_pack_parser, "ENABLE_SPLIT_PACKS", True)`; `variant = getattr(parser, "managed_variant", None) or getattr(parser, "derived_pack", None)`. The function body is otherwise unchanged (`Pack.from_orm(variant).dump(…, PLATFORM)`). | rename to `dump_managed_variant` / `zip_managed_variant` and simplify them for the COOC managed variant only. Drop the tolerance code and the flag check, and use `parser.managed_variant` directly. No deprecation alias (Q5) |
| same `:810, 821-844` `rename_managed_cooc_zip`, `publish_as_managed` (calls `clear_managed_paired_flags`) | — | drop the `clear_managed_paired_flags` call (F5). The rest is unchanged |
| same `:2705-2709` `zip-derived` sub-command | — (no alias; not called outside infra, Q5) | rename to `zip-managed-variant` (COOC managed variant only). No deprecation alias for `zip-derived` (Q5) |
| `managed_content/feature_classification.py` (`COOC`, `MANAGED_SUFFIX_FEATURES`, `UPLOAD_REVISION_TRACKED_FEATURES`, `feature_uses_managed_suffix`) | — | reword "COOC derived packs" to "COOC managed variants". Keep `connectus` until Phase 5 (the bucket still holds those packs) |
| `managed_content/validate_override_managed_content.py:25-40, 128-145` | — | comments only. Keep `is_feature_without_content_repo_dir` |
| `managed_content/override_managed_content.py:902-903, 1130-1131` | — | comments only |
| `managed_content/collect_undeployed_connectus_packs.py:617-621` | — | unchanged (needed while `<X>Managed` connectus packs exist in the bucket) |
| `Tests/Marketplace/marketplace_services.py:396-427` `update_metadata` | — | unchanged. The index naturally stops receiving X1–X3 |

### 7.5 Infra tests (follow the code)

- **P1a:**
  - `pack_destinations_test.py`: focused `from_dict` tests (new keys only, old keys only, both, neither → defaults). Delete the tests of the deleted helpers.
  - `create_artifacts_test.py`: `_is_managed_content_pack` with an object exposing `is_managed_variant` and with one exposing only `is_derived`.
  - `preparing_bucket_and_bypassing_test.py`: the SDK-version tolerance with an object that has `managed_variant` and a module without the flag attribute. The existing `ENABLE_SPLIT_PACKS` patching tests (255 / 281) stay until P3.
  - `create_common_managed_pack_test.py`: the dual-write entry.
  - Rename the `PackDestinationEntry(...)` keyword arguments in `test_collect_tests.py:2234-2241`, `upload_managed_content_test.py:3112-3124` and `aggregate_pack_deployments_test.py:430-445`.
  - Fixtures that feed raw `is_derived` dicts keep working via the fallback.
- **P3:**
  - Delete the `managedPaired` / `clear_managed_paired_flags` tests and the `ENABLE_SPLIT_PACKS` patching tests.
  - Make `from_dict` tests new-keys-only.
  - Remove the `content_items` expectations.
  - Migrate raw-dict fixtures that still carry `is_derived` / `parent_pack_id` to the new keys. Candidates found by `git grep is_derived`: `search_and_install_packs_test.py`, `search_and_install_managed_test.py`, `upload_packs_managed_test.py`, `collect_tests_managed_test.py`, `csp_adjudication_reporter_test.py`, `override_managed_content_sub_revision_test.py`, `open_prs_for_affected_content_items_test.py`.
  - Rename the fixtures.

### 7.6 Unmerged branch `origin/fix/ciac-19206-ignore-non-cooc-derived-e434` (decided: F10)

Commits `487e7e1f4a`, `229d9cc930` and tip `86a8b27b5f` add:
- `_is_ignored_derived(entry)` in `from_dict`;
- `_is_ignored_derived_pack(pack)` in `create_artifacts` (`_packs_for_marketplace`, `create_zips`, `create_dependencies`, `main`);
- rewordings, and edits to 5 test files.

**Decision:** the branch is superseded and **must not be merged**. Close the MR and delete the branch (task I0.1). Nothing is ported from it:
- its intent (no non-COOC twins) is delivered by SDK N;
- it overlaps P1a (`pack_destinations.py:96-116`, `create_artifacts.py:48-50`);
- it reads `pack.is_derived`, which N removes.

---

## 8. Content repo impact

The content work is a **single content PR (Phase 1b)**. It is a hard prerequisite for merging SDK N (F8), followed later by two one-line pin bumps.

| Item | Detail | When |
|---|---|---|
| `derivedSource` | Only in `Packs/AWS`, `Packs/Azure`, `Packs/GCP` `pack_metadata.json`. **Unchanged** (F2). | never |
| `excludefromtightlycoupled` | Remove the key from the 21 Integration ymls listed below. None are in AWS/Azure/GCP. content-private has none. | **Phase 1b** (content PR) |
| `validation_config.toml` (repo root) | It references both codes: `"MC102"` and `"PA136"` at lines 60-61 (`[use_git]`) and 98-99 (`[path_based_validations]`). Remove `"MC102"` and `"PA136"`; keep `"PA137"` and `"GR118"`. This is safe with 1.39.16: it only stops running two validators. It would also be safe after N, because `ValidateManager.filter_validators` silently ignores unknown codes, and the `validate-validation-config-file` (VA100) hook is commented out in content's `.pre-commit-config_template.yaml:331-334`. | **Phase 1b** (same content PR) |
| `.pack-ignore` | no file references `MC102` / `PA136` | — |
| `ENABLE_SPLIT_PACKS` / `pack_destinations` | not used in content | — |
| `pyproject.toml:28` `demisto-sdk = "1.39.16"` (GitHub Actions only) | — | Phase 3: bump to N; Phase 4: bump to N+1 |
| Behavior change visible to content developers | Local `graph` / `prepare-content -a` now include `AWSManaged`, `AzureManaged` and `GCPManaged` (F6). `validate -a` does not validate them (F9). | from N |

**The 21 files** (verified with `git grep -l excludefromtightlycoupled -- Packs` at `b87c520ca0`; 16 packs):

1. `Packs/AkamaiProlexic/Integrations/AkamaiProlexic/AkamaiProlexic.yml`
2. `Packs/AWS-SNS-Listener/Integrations/AWSSNSListener/AWSSNSListener.yml`
3. `Packs/Core/Integrations/CoreIOCs/CoreIOCs.yml`
4. `Packs/Core/Integrations/CortexCoreIR/CortexCoreIR.yml`
5. `Packs/Core/Integrations/CortexCoreXQLQueryEngine/CortexCoreXQLQueryEngine.yml`
6. `Packs/Core/Integrations/CortexPlatformCore/CortexPlatformCore.yml`
7. `Packs/DemistoRESTAPI/Integrations/CoreRESTAPI/CoreRESTAPI.yml`
8. `Packs/EDL/Integrations/EDL/EDL.yml`
9. `Packs/GenericWebhook/Integrations/GenericWebhook/GenericWebhook.yml`
10. `Packs/ImageOCR/Integrations/ImageOCR/ImageOCR.yml`
11. `Packs/MagnetForensics/Integrations/MagnetAutomate/MagnetAutomate.yml`
12. `Packs/MicrosoftTeams/Integrations/MicrosoftTeams/MicrosoftTeams.yml`
13. `Packs/Palo_Alto_Networks_WildFire/Integrations/WildFireReports/WildFireReports.yml`
14. `Packs/PaloAltoNetworks_DeviceSecurity/Integrations/PaloAltoNetworks_DeviceSecurity/PaloAltoNetworks_DeviceSecurity.yml`
15. `Packs/rasterize/Integrations/rasterize/rasterize.yml`
16. `Packs/SalesforceFusion/Integrations/SalesforceFusionIAM/SalesforceFusionIAM.yml`
17. `Packs/TAXIIServer/Integrations/TAXII2Server/TAXII2Server.yml`
18. `Packs/TAXIIServer/Integrations/TAXIIServer/TAXIIServer.yml`
19. `Packs/Workday/Integrations/WorkdayIAMEventsGenerator/WorkdayIAMEventsGenerator.yml`
20. `Packs/Workday/Integrations/WorkdaySignonEventGenerator/WorkdaySignonEventGenerator.yml`
21. `Packs/Zoom/Integrations/Zoom/Zoom.yml`

**Ordering constraint (F8).** Content CI runs inside infra pipelines, which install SDK `master` in nightly runs and whenever `OVERRIDE_SDK_REF=true` (`.gitlab-ci.global.yml:1094-1100`).
SDK N removes the key from the strict models (`Extra.forbid`). If N reaches SDK master while the 21 files still carry the key, two things happen:
- ST110 fails on all 21 files;
- because the strip is gone, the key would leak into those integrations' artifacts.

Therefore the content PR **must be merged to content master before the SDK PR is merged to SDK master**. The reverse is safe: 1.39.16 treats the key as optional.

**Side effect while infra still pins 1.39.16 with the flag on (between the content-PR merge and Phase 3).** The key was the opt-out from ConnectUS twins. Removing it lets 1.39.16 generate or extend those twins (probe on `b87c520ca0`, SDK venv `0e19ec8a9`, `ENABLE_SPLIT_PACKS=true`, key removal simulated):
- **12 packs gain a new ConnectUS twin:** AkamaiProlexic (1 item), AWS-SNS-Listener (1), Core (4), DemistoRESTAPI (1), EDL (6), GenericWebhook (1), ImageOCR (1), MagnetForensics (1), PaloAltoNetworks_DeviceSecurity (68), rasterize (1), SalesforceFusion (3), TAXIIServer (2).
- **4 existing twins grow:** MicrosoftTeams 2→3, Palo_Alto_Networks_WildFire 1→2, Workday 8→10, Zoom 4→5.

COOC is unaffected. The window closes at Phase 3, when all ConnectUS twins stop. See R6 / Q2 (resolved: accepted, mitigated by owner-controlled merge sequencing; no `DERIVED_PACKS_EXCLUDE` suppression).

**Release notes.** The PR edits integration ymls in 16 packs, so content's RN validators may require release notes and version bumps. Follow the standard content process. Version bumps re-upload those packs; their artifacts are otherwise identical, because the key was always stripped.

---

## 9. Compatibility matrix and SDK pinning

**Pinning facts:**
- infra `pyproject.toml:51` / `poetry.lock` pin `1.39.16`, checked by `poetry lock --check`.
- content `pyproject.toml:28` pins `1.39.16` (GitHub Actions only).
- `.gitlab-ci.global.yml:1094-1100` installs SDK `master` (`SDK_REF`) when `DEMISTO_SDK_NIGHTLY == "true"` or `OVERRIDE_SDK_REF == "true"`. Therefore **SDK master reaches infra nightly and content CI immediately**. Infra P1a **and** the content PR (P1b) must both be on master before the SDK PR merges.
- A pin revert path exists (1.39.12 was bumped and then reverted: `8fb100408` -> `7903cbe29`).

**SDK × infra**

| SDK \ infra | infra HEAD (today) | infra P1a (tolerant) | infra P3 (cleanup, pin N, no flag, new keys only) | infra P4 (pin N+1) |
|---|---|---|---|---|
| **1.39.16** + `ENABLE_SPLIT_PACKS=true` | ✅ today | ✅ identical to today (the bypass SDK-version tolerance uses `derived_pack`; `from_dict` and `create_artifacts` fall back to the old names) | ❌ invalid: P3 deletes the flag and reads only the new keys. P3 bumps the pin and removes the flag **atomically**; rollback = revert the whole P3 MR | ❌ invalid |
| **N** (dual-write, no flag, no `content_items`), e.g. nightly / `OVERRIDE_SDK_REF` | ❌ C2 / C3 `AttributeError` in `zip-derived`, C4 `AttributeError` in `create_artifacts` (C5 avoided thanks to dual-write) | ✅ COOC identical; ConnectUS twins gone | ✅ | ✅ (N+1 is a superset) |
| **N+1** (old keys dropped) | ❌ C5 `KeyError` on `raw["is_derived"]` + C2–C4 | ✅ (P1a reads the new keys first) | ✅ | ✅ |

**SDK × content**

| SDK \ content | content with the 21 keys | content after the P1b PR |
|---|---|---|
| 1.39.16 | ✅ | ✅ The key is optional. With the infra flag on, ConnectUS twins change for 16 packs (section 8, R6); this is irrelevant after N |
| N | ❌ ST110 (`Extra.forbid`) and pykwalify on the 21 files; the key would also leak into artifacts (no strip) | ✅ |
| N+1 | ❌ (same as N) | ✅ |

**`pack_destinations.json` contract per SDK version**

| SDK | `is_derived` / `parent_pack_id` | `is_managed_variant` / `managed_variant_of` | `content_items` |
|---|---|---|---|
| ≤ 1.39.16 | written | absent | written for derived entries |
| **N** | written (same values as the new keys) | written | **not written** |
| **N+1** | **not written** | written | not written |

Infra reads: HEAD → old keys; P1a → new key, else old key (`.get` with defaults), `content_items` via `.get` (unused); P3 / P4 → new keys only, `content_items` neither read nor written.

---

## 10. Phased rollout

> **Merge sequencing owner:** the user personally owns the merge sequencing of the infra, content and SDK PRs/MRs, including the temporary ConnectUS twin window between the Phase 1b merge and Phase 3 (R6, Q2).

```mermaid
flowchart LR
    P0["Phase 0<br/>baseline + audit<br/>close CIAC-19206"] --> P1a["Phase 1a<br/>infra tolerance<br/>(merged)"]
    P0 --> P1b["Phase 1b<br/>content PR: 21 ymls<br/>+ validation_config.toml<br/>(merged)"]
    P1a --> P2["Phase 2<br/>SDK N (dual-write)<br/>merge + release"]
    P1b --> P2
    P2 --> P3["Phase 3<br/>infra cleanup + pin N<br/>content pin N"]
    P3 --> P4["Phase 4<br/>SDK N+1 (no old keys)<br/>infra + content pin N+1"]
    P3 --> P5["Phase 5<br/>ConnectUS ops cleanup<br/>(owned by the user;<br/>out of code scope)"]
```

**Ordering constraints:**
- 1a and 1b are independent and may run in parallel.
- Phase 2 may be **developed** in parallel with them, but its **merge** requires both 1a and 1b merged.
- Phase 3 requires release N.
- Phase 4 requires Phase 3 merged, so that infra reads only the new keys before the old ones disappear.
- Keep the window between the 1b merge and the Phase 3 merge short (R6; owner-controlled merge sequencing).

### Phase 0: Baseline

- **Entry:** this document approved (done: F1–F12).
- **Work:**
  - Capture the golden **baseline** artifacts with SDK `1.39.16` and `ENABLE_SPLIT_PACKS=true` on content `b87c520ca0` (section 11.2), and commit the harness script to a scratch location (it is not part of any repo). The golden-equivalence sign-off (Phase 2) is by the user, as the COOC owner (Q4 resolved).
  - Optional, user-owned operational step: check which GitLab project-level variables are present (O0.2). Deletion is done by the user in Phase 3 (Q1 resolved).
  - Close and delete the CIAC-19206 branch (F10).
  - Q2 is resolved (accept the transient ConnectUS changes; mitigated by owner-controlled merge sequencing). No action.
- **Exit:** baseline archived; branch closed.
- **Rollback:** n/a.

### Phase 1a: Infra tolerance (one infra MR, no pin change)

- **Entry:** Phase 0 exit.
- **Work (section 7, P1a column):**
  - the `PackDestinationEntry` field rename and tolerant `from_dict` (C5);
  - the exclusion pass and `is_natively_managed` on the new attributes, and deletion of the dead helpers;
  - `resolve_source_pack_id` on the new attributes;
  - the `create_artifacts` `getattr` fallback (C4);
  - the bypass SDK-version tolerance (C2 / C3) in `dump_derived_pack` / `zip_derived`, limited to tolerating both SDK versions (no rename and no alias; `zip-derived` is not called outside infra, Q5);
  - the `build_destination_entry` dual-write;
  - focused tests.
- **Exit:**
  - Merged to infra master; infra unit tests green.
  - A standard content-ci pipeline (pinned 1.39.16, flag on) produces artifacts identical to the Phase 0 baseline.
  - A content-ci pipeline with `OVERRIDE_SDK_REF=true` and `SDK_REF=<SDK feature branch>`, run on the **content PR (1b) branch**, completes create-artifacts, upload (dev bucket) and the bypass `zip-derived` for a COOC pack, with the golden check passing.
- **Rollback:** revert the MR. Nothing depends on it until the SDK merges.

### Phase 1b: Content PR (F8)

- **Entry:** Phase 0 exit. It is independent of 1a.
- **Work:** remove `excludefromtightlycoupled` from the 21 ymls; remove `"MC102"` / `"PA136"` from `validation_config.toml` (both sections); add release notes if content's validators require them.
- **Exit:**
  - Merged to content master.
  - Content CI green with the pinned 1.39.16.
  - The dumped artifacts of the 21 integrations are unchanged apart from version and RN.
- **Rollback:** revert the content PR. This is valid **only while SDK N is not on SDK master**; after that, reverting re-introduces the key and breaks ST110 (R3).

### Phase 2: SDK release N (dual-write)

- **Entry:** **both** Phase 1a and Phase 1b merged.
- **Work:** section 6 (all N items, one PR, DS6) and the tests in 6.12. The changelog entry is needed but deferred (explicit request only).
- **Exit:**
  - SDK unit tests green.
  - Golden equivalence (11.2) shows only the expected diffs, signed off by the user as the COOC owner, including X4 / X5 and the X11 dependency additions (Q4 resolved).
  - Graph checks (11.3) pass.
  - `validate -a` result parity on content (11.2 step 8).
  - Nightly infra (SDK master) green for one cycle.
  - Release N published.
- **Rollback:** revert the SDK PR. Infra P1a works with both SDKs, and content without the key works with 1.39.16. Rebuilt graphs rebuild again (the parser hash changes back).

### Phase 3: Infra cleanup and pin bump to N (one infra MR) + content pin N

- **Entry:** release N available.
- **Work:**
  - Bump `pyproject.toml` / `poetry.lock` to N.
  - Delete `ENABLE_SPLIT_PACKS` from `.gitlab-ci.variables.yml:72` and from the bypass job yml (F6).
  - Rename the bypass sub-command `zip-derived` → `zip-managed-variant` (and `dump_derived_pack` / `zip_derived` → `dump_managed_variant` / `zip_managed_variant`), simplified for the COOC managed variant only, with no deprecation alias (Q5), and switch the yml to `zip-managed-variant` in the same MR.
  - Remove `clear_managed_paired_flags` and all `managedPaired` machinery (F5).
  - Use the new names and the new keys only; stop writing and reading `content_items` (F7).
  - All other P3 items in section 7.
  - Force graph create on the first run.
  - Content: a separate one-line PR bumps `pyproject.toml:28` to N.
  - **User-owned operational step (not a code change, not part of the MR):** together with or right after the infra MR merge, the user deletes the GitLab project-level variables that are no longer needed (`ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE`, if present) (O3.1; Q1, R8).
- **Exit:**
  - Full content-ci and bucket-upload pipeline on the dev bucket.
  - The COOC bucket artifacts for `AWSManaged` / `AzureManaged` / `GCPManaged` equal the current prod artifacts except X4 / X5.
  - AWS/Azure/GCP are still absent from the platform index and present in the xsoar / marketplacev2 indexes (F1).
  - No new `managedcontent/connectus/*` uploads.
  - Nightly green.
  - None of those GitLab project-level variables remain (O3.1).
- **Rollback:** revert the infra MR, which restores pin 1.39.16 and the flag together. The bucket is unaffected: ConnectUS twins were only no longer updated, never deleted. The content pin revert is independent.

### Phase 4: SDK N+1 (stop writing `is_derived` / `parent_pack_id`)

- **Entry:** Phase 3 merged and stable (infra reads only the new keys).
- **Work:** SDK N+1 removes the old keys from `write_pack_destinations` and their tests. Then infra bumps `pyproject.toml` / `poetry.lock` to N+1, and content bumps `pyproject.toml:28` to N+1.
- **Exit:**
  - N+1 released and pinned in infra and content.
  - A golden diff against N shows only the removal of the two old keys.
  - Nightly green.
- **Rollback:** revert N+1, or the pin bumps, independently. Infra P3 works with both N and N+1.

### Phase 5: Operational cleanup of ConnectUS twins (out of scope)

- **Owner:** the user (Q3 resolved). Owned by the user; executed outside the code changes.
- **Work, owned by the user:**
  - retire `managedcontent/connectus/<X>Managed/*`;
  - set `deployment.json` delete flags where tenants must uninstall (tenant handling decided by the user);
  - clean the BigQuery `pack_rollouts` / `pack_groups_rollout` rows;
  - decide on `FEATURE_NAMES` `connectus` and on `collect_undeployed_connectus_packs`.
- **Entry:** Phase 3 stable.
- **Exit / rollback:** defined by the user.

---

## 11. Testing and verification

### 11.1 Unit tests

- SDK: section 6.12 (6 new focused tests + adaptations / deletions).
- Infra: section 7.5.

All are focused on changed behavior. No new test infrastructure is added.

### 11.2 Golden equivalence check (old vs new SDK)

**Sample set:**
- `AWS`, `Azure`, `GCP` and their `…Managed` variants;
- one `managed: true` pack: any content-private agentix pack, or a synthetic pack built with `TestSuite` (`managed: true`, `source: <feature>`, `deployment.json`) if content-private is unavailable;
- one regular pack without a twin (`Base`);
- one regular pack that has a ConnectUS twin today and carried `excludefromtightlycoupled` (`Zoom`).

**Content commits:**
- `C0` = `b87c520ca0`, the Phase 0 baseline;
- `C1` = the first content master commit that contains the Phase 1b PR.

The harness is scripted, so OLD is re-run on `C1` at Phase 2 time. Both sides are compared on `C1`.

**Procedure:**

1. Prepare two venvs: **OLD** = SDK `1.39.16` with `ENABLE_SPLIT_PACKS=true`, and **NEW** = the SDK feature branch with no env.
2. Parser path. Run a Python harness in each venv:
   - call `from_path(CONTENT_PATH, packs_to_parse=(…sample…))`;
   - call `.dump(dir, marketplace, destination=None)` for `platform`, `xsoar_saas` and `marketplacev2`;
   - call `.write_pack_destinations(out/"pack_destinations.json", artifacts_dir=out/"content_packs", managed_artifacts_dir=out/"content_packs_managed")` for platform, and with `managed_artifacts_dir=None` for the non-platform marketplaces (F1: `artifact_path=""`).
3. Graph path (what infra uses): `demisto-sdk graph create -mp platform` with each venv on `C1`. Then run the same `marshal_graph` + `dump` + `write_pack_destinations` sequence as `create_artifacts.py`, and also export `depends_on.json`.
4. Normalize with `jq` (and nothing else):
   - OLD `metadata.json`: `del(.managedPaired, .exclusivelyManagedPaired, .is_derived, .derived_from) | (.contentItems // {} | .[] | .[]) |= del(.managedPaired)`;
   - OLD `pack_destinations.json`: `.packs[] |= del(.content_items)`;
   - NEW `pack_destinations.json`: `.packs[] |= del(.is_managed_variant, .managed_variant_of)`.
5. Compare with `diff -r OLD NEW` on the dump trees, every `metadata.json`, every `pack_metadata.json`, and `pack_destinations.json` (including key order).
6. **Expected result (zero-diff set):**
   - **zero diff** in the COOC `<X>Managed` artifact contents and paths (`content_packs_managed/<X>Managed/**`, `metadata.json`, `pack_metadata.json`, the `pack_destinations.json` entry);
   - **zero diff** for the COOC originals, including the non-platform `artifact_path: ""` variant entries;
   - **zero diff** for the `managed: true` pack;
   - **zero diff** for the regular marketplace packs (`Base`, and `Zoom` itself);
   - the only extra diff is that the `ZoomManaged` directory and its entry are absent (X8);
   - any `dependencies` / `depends_on.json` diff must be on a pack that had a ConnectUS twin (X11).
7. **Expected-diff list** (everything the normalization removes or the assertions check; it equals section 4.5):
   - `managedPaired` / `exclusivelyManagedPaired` (pack and item level) are gone from every `metadata.json` (X1, X2; bucket X4, X5);
   - no variant fields are in any `metadata.json`: no `is_managed_variant`, `managed_variant_of`, `is_derived` or `derived_from` (X3);
   - `pack_destinations.json` gains `is_managed_variant` / `managed_variant_of` with the same values as `is_derived` / `parent_pack_id`, in the N key order, and loses `content_items` (X6, X7);
   - all ConnectUS twin entries and artifacts are gone (X8);
   - `excludefromtightlycoupled` appears in no artifact (`grep -r excludefromtightlycoupled` on both dump trees returns nothing), and no graph node has `exclude_from_tightly_coupled` (X9, X10);
   - PA136 / MC102 are never reported (X12).
8. Validation parity: run `demisto-sdk validate -a` on `C1` with OLD (flag off, like content CI) and with NEW. The result sets must be identical except that MC102 / PA136 are no longer reported. No result may reference `AWSManaged` / `AzureManaged` / `GCPManaged` (F9).
9. Infra end-to-end (Phase 1a / 3 exit): download the dev-bucket `managedcontent/cooc/<X>Managed/<ver>/metadata.json` and the zip listing. Compare them with prod after the X4 / X5 normalization. Check the platform index (no AWS/Azure/GCP) and the xsoar / marketplacev2 indexes (AWS/Azure/GCP present) (F1).

### 11.3 Graph checks (NEW, after `graph create`)

- `MATCH (p:Pack {is_managed_variant: true}) RETURN p.object_id` returns exactly `AWSManaged`, `AzureManaged`, `GCPManaged`.
- Each variant has `managed = true`, `source = "cooc"`, `managed_variant_of = <X>`, `derived_source IS NULL`, and exactly one `IN_PACK` item: the Integration `<X>`.
- No `DEPENDS_ON` edge touches a variant. There is no `(p)-[:DEPENDS_ON]->(p)` self-loop.
- No node has an `is_derived`, `derived_from` or `exclude_from_tightly_coupled` property.
- `graph update -i <OLD graph zip>` triggers a full rebuild (log: infra / parser hash changed). After the rebuild, the checks above hold.
- The graph's `metadata.json` contains a `content_parser_latest_hash` different from the OLD one.

---

## 12. Risks

This list merges the SDK analysis risks (R1–R13) and the infra analysis risks (R1–R12), deduplicated and updated for F1–F12. Removed as no longer relevant:
- the flag-gated twin / hidden flag dependency (F6);
- external readers of `managedPaired` / `is_derived` in the index (F5: nobody);
- the "accept-and-strip" two-step for `excludefromtightlycoupled` (F8);
- the warning log for managed / empty `derivedSource` packs (F4 drops both checks).

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| R1 | **COOC breakage.** The variant is not produced or is shaped differently, so AWS/Azure/GCP land in the platform marketplace and the bypass fails. | Critical | F1 per-bucket contract; golden check (11.2) with the zero-diff set; graph checks (11.3); Phase 1a / 3 dev-bucket verification. |
| R2 | **Infra crash points C2–C5** (`ENABLE_SPLIT_PACKS` attribute, `derived_pack`, `Pack.is_derived`, `raw["is_derived"]`) if SDK N reaches infra before Phase 1a. | High | Merge gate: SDK N merges only after 1a is on infra master. Dual-write keeps C5 safe even if 1a is reverted. |
| R3 | **Content-PR-before-SDK ordering (ST110).** If SDK N is on master while content still has the 21 keys, ST110 (`Extra.forbid`) and pykwalify fail on 21 files, and the key leaks into artifacts. Reverting the content PR after N merges causes the same. | High | Merge gate: SDK N merges only after 1b is on content master. 1b's rollback window ends when N merges. |
| R4 | **Nightly SDK-master skew relative to Phase 1a / 1b.** Nightly and `OVERRIDE_SDK_REF` runs consume SDK master immediately, independent of the pins. Any SDK master commit with partial changes would reach them before 1a/1b. | High | DS6: one SDK PR; both gates (R2, R3); one green nightly cycle is a Phase 2 exit criterion. |
| R5 | **Stale graphs.** Imported graph zips hold twin nodes with `is_derived`. New `Pack.from_orm` ignores `is_derived`, so a stale twin (still `managed=True`) would be treated as a natively managed pack: dumped under `content_packs_managed/AWS` instead of `…/AWSManaged`, and stale ConnectUS twins would keep being emitted. | High | The parser hash (DS4) forces a rebuild; `DEMISTO_SDK_GRAPH_FORCE_CREATE` on the first run; graph check 11.3. |
| R6 | **Transient ConnectUS twin changes** between the 1b merge and Phase 3. With 1.39.16 and the flag on, removing the opt-out key creates 12 new twins (incl. Core, CoreRESTAPI, EDL, and PaloAltoNetworks_DeviceSecurity with 68 items) and grows 4 (section 8). | Medium | **Accepted – mitigated by owner-controlled merge sequencing** (keep the window between the Phase 1b merge and Phase 3 short: merge 1b right before Phase 2, and run Phase 3 promptly). The user owns the merge sequencing of the infra, content and SDK PRs (Q2 resolved). The `DERIVED_PACKS_EXCLUDE` suppression and a two-step schema removal are not adopted. |
| R7 | **Orphan ConnectUS artifacts.** About 530 `managedcontent/connectus/<X>Managed` packs, `deployment.json` entries, BigQuery rows and installed tenant copies stay behind. | Medium (operational) | **Mitigated.** Phase 5 is owned by the user and executed outside the code changes, including tenant handling (Q3 resolved); `collect_undeployed_connectus_packs` Managed-stripping is kept. |
| R8 | **CI variables defined outside the repo** (`ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE` in GitLab project / group / schedule settings). | Medium | **Mitigated.** The user deletes the GitLab project-level variables that are no longer needed, if present, as a user-owned operational step in Phase 3 (O3.1; Q1 resolved). They are harmless after N (ignored) in any case. |
| R9 | **Self-loop identity (SDK R6):** the family predicate also matched `elementId(p1) = elementId(p2)`. A naive replacement with `is_managed` alone would keep self-loops. | Medium | Explicit `is_same_node` guard (6.9); focused test #5; graph check. |
| R10 | **`git revert ba668ad9`** would re-introduce the `mandatorily` Cypher bug, the pre-sweep `depends_on.json` write and the leaking test patch. | High | Remove by hand (DS5); reviewers check that `dependencies.py:53` and `:85` are intact. |
| R11 | **Shared code from `1ed43ada0`:** `_data_without_build_flags` and `get_value` also serve the content-private flags. | High | Keep both. Only the key pop (line 313) and the key property are removed (6.4, 6.5). |
| R12 | **No regression test for `derivedSource` pass-through** (SDK R10). | Medium | New focused test #3. |
| R13 | **The unmerged CIAC-19206 branch gets merged by mistake.** It conflicts with 1a and reads `is_derived`. | Medium | F10: close the MR and delete the branch in Phase 0 (I0.1). |
| R14 | **F4 edge cases.** (a) A pack with both `managed: true` and `derivedSource` now gets a variant: a second managed pack from the same directory. (b) A `derivedSource` pack whose items are all deprecated or test-only gets an empty variant. (c) A `derivedSource` pack that becomes hidden or deprecated silently loses its variant, as today. | Low | No such pack exists (content and content-private checked). Graph check 11.3 asserts exactly 3 variants. Reviewers of `pack_metadata.json` changes watch for `derivedSource`. No new validation is added (F4). |
| R15 | **Future non-Integration items in a COOC pack now flow to platform managed content** (F3). Today they are dropped and only MC102 warns. | Low (intended) | This is the desired behavior. Call it out in the SDK changelog and to the COOC owners. Today it is output-neutral (each COOC pack has one Integration). |
| R16 | **Dependency changes for ConnectUS originals (X11)**, from the removal of the isolation side effects of shared items. | Medium | **Resolved.** The golden check classifies them; the user, as the COOC owner, signs off on the golden-equivalence result, including X4 / X5 and the X11 dependency additions (Q4 resolved). |
| R17 | **Unconditional generation in content flows (F6).** Local / content CI graphs and `prepare-content -a` gain 3 variants, and a developer may be surprised by `AWSManaged` output. | Low | F9 keeps validate unchanged (11.2 step 8); document it in the changelog. |
| R18 | **External SDK API removal** (`PackParser.derived_pack`, `Pack.is_derived`, `get_derived_pack_mapping`, the env vars, the `excludefromtightlycoupled` key) breaks unknown consumers. | Low | `git grep` shows only infra uses them (handled in 1a/3). Mark the release as breaking. |
| R19 | **Infra `zip-derived` used outside the repo** (schedules, other pipelines). | Low | **Resolved.** `zip-derived` is not called anywhere outside infra (Q5 resolved). No external compatibility shim or deprecation alias; Phase 1a only tolerates both SDK versions, and Phase 3 renames the sub-command and its yml caller in the same MR. |
| R20 | **Schema mirror drift (infra R7):** `create_common_managed_pack.build_destination_entry` hand-writes the SDK keys. | Low | 1a dual-write; Phase 3 writes the new keys only and no `content_items`. |
| R21 | **Content PR needs release notes / version bumps** for 16 packs, which re-uploads them. | Low | Standard content process; artifacts are otherwise identical (the key was always stripped). |
| R22 | **Misleading 1.39.12 CHANGELOG line** ("Added the managedPaired field…", reverted in `b1a788817`). | Low | Do not edit history. Mention it in the N changelog entry when it is written. |

---

## 13. Open questions

Answered by F1–F12 and removed:
- who reads `managedPaired` / `exclusivelyManagedPaired` / `is_derived` / `derived_from` (nobody, F5);
- the trigger guards (F4);
- the flag (F6);
- the key naming (F7);
- the opt-out sequencing (F8);
- variant validation (F9);
- the CIAC-19206 branch (F10);
- the retired codes (F11);
- `derivedSource` naming (F2).

Resolved:

1. **Q1 (resolved):** ~~Are `ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE` or `DERIVED_PACKS_EXCLUDE` set as GitLab variables outside the repo?~~ The user deletes any GitLab project-level variables that are no longer needed (`ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE`, if present) as a user-owned operational step in Phase 3 (O3.1). R8 is mitigated.
2. **Q2 (resolved):** ~~Timing of stopping ConnectUS twins and handling of the window between the 1b merge and Phase 3.~~ The natural stop at Phase 3 is accepted, and so are the transient ConnectUS changes in the window. The F8 order is kept (content PR first, single SDK removal in N). No `DERIVED_PACKS_EXCLUDE` mitigation and no two-step schema removal. R6 is accepted – mitigated by owner-controlled merge sequencing (the user owns the merge sequencing of the infra, content and SDK PRs; keep the window between the Phase 1b merge and Phase 3 short).

3. **Q3 (resolved):** ~~Who owns Phase 5 (ConnectUS retirement), and should tenants that installed ConnectUS twins get `delete: true`?~~ Owned by the user; executed outside the code changes. This includes the ConnectUS twin cleanup and the tenant handling. R7 is mitigated.
4. **Q4 (resolved):** ~~Who owns COOC and signs off on the golden-check result (incl. X4 / X5)? Are the dependency gains on former ConnectUS originals (X11) acceptable as a correction, or must they be reviewed pack by pack?~~ The user is the COOC owner and signs off on the golden-equivalence result, including X4 / X5 and the X11 dependency additions. R16 is resolved.
5. **Q5 (resolved):** ~~Is the `zip-derived` sub-command invoked anywhere outside the infra repo?~~ It is not called anywhere outside infra. No external compatibility shim or deprecation alias is needed: Phase 1a only tolerates both SDK versions in `dump_derived_pack` / `zip_derived`, and Phase 3 renames and simplifies them (and the `zip-derived` sub-command) for the COOC managed variant only. R19 is resolved.

No open questions remain.

---

## 14. Task breakdown

Rules:
- Tasks are grouped by phase and repo, and ordered by dependency.
- **No two tasks modify the same file in the same phase.**
- Within one MR/PR, the tasks are commits; SDK Phase 2 is a single PR (DS6).
- Every task ends with its verification step.
- Only focused tests are written, per section 6.12 / 7.5.

### Phase 0

| ID | Repo | Task | Files | Acceptance criteria | Verification | Depends on |
|---|---|---|---|---|---|---|
| O0.1 | — | Capture the golden baseline (OLD on `C0`) | harness, not committed | Archived dump trees, `metadata.json`, `pack_metadata.json`, `pack_destinations.json` (platform with managed dir; non-platform without), and `depends_on.json` for the sample set | Archive checksum recorded | — |
| O0.2 | GitLab settings (**user-owned operational step, not a code task**) | Optional: check which GitLab project-level variables are present (Q1 resolved; deletion is O3.1) | none | List of present variables known to the user for O3.1 | Check of the project CI/CD settings | — |
| I0.1 | infra | Close the CIAC-19206 MR and delete `origin/fix/ciac-19206-ignore-non-cooc-derived-e434` (F10) | none | MR closed, branch deleted | `git ls-remote origin fix/ciac-19206-ignore-non-cooc-derived-e434` is empty | — |

### Phase 1a: infra (one MR)

| ID | Task | Files | Acceptance criteria | Verification | Depends on |
|---|---|---|---|---|---|
| I1a.1 | Rename the `PackDestinationEntry` fields to `is_managed_variant` / `managed_variant_of`; tolerant `from_dict` (new key, else old key, `.get` defaults); exclusion pass and `is_natively_managed` on the new fields; delete `get_parent_pack_id`, `is_derived_pack`, `derived_pack_ids` and their tests; rename the constructor kwargs in the test fixtures | `Tests/Marketplace/pack_destinations.py`, `Tests/Marketplace/pack_destinations_test.py`, `Tests/scripts/infrastructure_tests/test_collect_tests.py`, `Tests/scripts/managed_content/tests/upload_managed_content_test.py` | `from_dict` accepts new-only, old-only, both and neither; no `KeyError`; `excluded_original_pack_ids == {AWS, Azure, GCP}` for a 1.39.16 and for an N-shaped file | `pytest` on the 4 test files | O0.1 |
| I1a.2 | `resolve_source_pack_id` reads `managed_variant_of` | `Tests/scripts/managed_content/aggregate_pack_deployments.py`, `Tests/scripts/managed_content/tests/aggregate_pack_deployments_test.py` | `AWSManaged` resolves to `Packs/AWS` for both file shapes | `pytest aggregate_pack_deployments_test.py` | I1a.1 |
| I1a.3 | `_is_managed_content_pack` with a `getattr` fallback (C4) | `Tests/scripts/create_artifacts_graph/create_artifacts.py`, `Tests/scripts/create_artifacts_graph/create_artifacts_test.py` | True for `managed`, for `is_managed_variant`, and for legacy `is_derived`; no `AttributeError` | `pytest create_artifacts_test.py` | — |
| I1a.4 | Bypass SDK-version tolerance (C2 / C3) in `dump_derived_pack` / `zip_derived`; no rename and no alias (Q5) | `Tests/scripts/managed_content/preparing_bucket_and_bypassing.py`, `Tests/scripts/managed_content/tests/preparing_bucket_and_bypassing_test.py` | Works with a module lacking `ENABLE_SPLIT_PACKS` and a parser exposing `managed_variant`; unchanged with 1.39.16 | `pytest preparing_bucket_and_bypassing_test.py` | — |
| I1a.5 | `build_destination_entry` dual-write (`is_managed_variant: False`, `managed_variant_of: None`; `content_items` kept) | `Tests/scripts/managed_content/create_common_managed_pack.py`, `Tests/scripts/managed_content/tests/create_common_managed_pack_test.py` | The `CommonManaged` entry carries both key pairs | `pytest create_common_managed_pack_test.py` | — |
| I1a.6 | **Dropped** (Q2 resolved: accept the window; no `DERIVED_PACKS_EXCLUDE`) | — | — | — | — |
| I1a.7 | Phase 1a exit pipelines | none | Pinned 1.39.16 run identical to the baseline; `OVERRIDE_SDK_REF` run on the 1b branch passes create-artifacts / dev upload / `zip-derived` | Golden diff (11.2) | I1a.1–I1a.5, S2 branch, K1b branch |

### Phase 1b: content (one PR; independent of 1a)

| ID | Task | Files | Acceptance criteria | Verification | Depends on |
|---|---|---|---|---|---|
| K1b.1 | Remove `excludefromtightlycoupled` from the 21 Integration ymls (+ RN if required) | the 21 paths in section 8 (+ their packs' `ReleaseNotes/` / `pack_metadata.json` only if RN validators require it) | `git grep excludefromtightlycoupled` returns nothing | Content CI green with 1.39.16 | O0.1 |
| K1b.2 | Remove `"MC102"` and `"PA136"` from `[use_git]` and `[path_based_validations]` | `validation_config.toml` | Neither code appears; `PA137` / `GR118` remain | `grep -n -E "MC102\|PA136" validation_config.toml` is empty; content CI green | — |

### Phase 2: demisto-sdk (single PR; merge only after 1a **and** 1b are merged)

| ID | Task | Files | Acceptance criteria | Verification | Depends on |
|---|---|---|---|---|---|
| S2.1 | Delete tightly/loosely, flag, env, source-resolution and exclusion helpers; rename the suffix; add `should_generate_managed_variant` | `demisto_sdk/commands/content_graph/common.py` | Matches 6.1; `is_deprecated_pack` / `is_deprecated_content_item` kept | `lsp diagnostics` / import check | — |
| S2.2 | `ManagedVariantParser`, `_generate_managed_variant`, `is_item_in_managed_variant`; delete the derived logic; `RepositoryParser` append | `content_graph/parsers/pack.py`, `content_graph/parsers/repository.py` | Matches 6.2 / 6.3 | Focused tests #1, #2 (in S2.9) | S2.1 |
| S2.3 | Remove the opt-out property / field and the strip pop; keep `_data_without_build_flags` and `get_value` | `content_graph/parsers/content_item.py`, `content_graph/objects/content_item.py` | Matches 6.4 / 6.5 | Existing content-private build-flag tests still green | S2.1 |
| S2.4 | `Pack` field rename; delete the eligibility / tightly / `managedPaired` methods and the dump skip; exclude the variant fields from `metadata.json`; `pack_metadata` cleanup | `content_graph/objects/pack.py`, `content_graph/objects/pack_metadata.py` | Matches 6.6 / 6.7 | Focused test #3 | S2.2 |
| S2.5 | `_artifact_path` rename; delete `get_derived_pack_mapping`; dual-write; drop `content_items` | `content_graph/objects/repository.py` | Matches 6.8 (N key order) | Focused test #4 | S2.4 |
| S2.6 | Cypher: `is_managed`, `is_same_node`, delete the family predicates, renames | `content_graph/interface/neo4j/queries/{common,dependencies,isolation,nodes,relationships}.py` | Matches 6.9; `mandatorily` fix and sweep intact | Focused test #5 | S2.4 |
| S2.7 | Delete the PA136 / MC102 validators and config entries; delete the PA134 skip; filter variants in the initializer; their tests | `validate/validators/PA_validators/PA136_derived_pack_naming_conflict.py`, `validate/validators/MC_validators/MC102_no_loose_item_added_to_tightly_coupled_pack.py`, `validate/validators/PA_validators/PA134_supported_modules_coverage.py`, `validate/sdk_validation_config.toml`, `validate/initializer.py`, `validate/tests/MC_validators_test.py`, `validate/tests/PA_validators_test.py`, `validate/tests/validators_test.py` | Matches 6.10 | Focused test #6; `pytest validate/tests/{MC,PA}_validators_test.py validators_test.py` | S2.4 |
| S2.8 | Remove `excludefromtightlycoupled` from the 15 schemas and the 10 strict models; reword the `StrictPackMetadata.derived_source` comment | 15 `common/schemas/*.yml`, 9 `content_graph/strict_objects/*.py`, `strict_objects/pack_meta_data.py` | Matches 6.11 | `pytest` on the strict-object / schema tests | K1b.1 merged |
| S2.9 | Tests: rename / trim `split_packs_test.py` → `managed_packs_test.py`; adapt the isolation tests; repository parser test; focused tests #1–#5 | `content_graph/tests/split_packs_test.py` (→ `managed_packs_test.py`), `content_graph/tests/managed_pack_isolation_test.py`, `content_graph/tests/repository_parser_parse_test.py` | Matches 6.12 | `pytest content_graph/tests/` | S2.2–S2.6 |
| S2.10 | Docstring rewording | `content_graph/commands/{common,create,update}.py`, `content_graph/interface/graph.py`, `content_graph/interface/neo4j/neo4j_graph.py` | No "derived pack" wording remains (except `derivedSource`) | `git grep -n -i "derived pack\|split pack\|tightly"` is empty | S2.1–S2.8 |
| S2.11 | Golden + graph + validate-parity checks (11.2 / 11.3) on `C1` | none (harness) | Only the expected diffs; golden-equivalence result signed off by the user as the COOC owner, incl. X4 / X5 / X11 (Q4) | Diff report attached to the PR | S2.1–S2.10, K1b merged |
| S2.12 | Merge and release N (changelog only on explicit request) | release process | N on PyPI; one green nightly | Nightly pipeline | S2.11, I1a merged, K1b merged |

### Phase 3: infra (one MR) + content pin

| ID | Repo | Task | Files | Acceptance criteria | Verification | Depends on |
|---|---|---|---|---|---|---|
| I3.1 | infra | Pin N; delete `ENABLE_SPLIT_PACKS` (both ymls); yml `zip-managed-variant` | `pyproject.toml`, `poetry.lock`, `.gitlab/ci/content-ci/ci/.gitlab-ci.variables.yml`, `.gitlab/ci/content-ci/ci/gitlab-ci.preparing-bucket-and-bypassing.yml` | `git grep ENABLE_SPLIT_PACKS` is empty; `poetry lock --check` passes | First pipeline with `DEMISTO_SDK_GRAPH_FORCE_CREATE=true` green | S2.12 |
| I3.2 | infra | New keys only in `from_dict`; drop the `content_items` field; delete `excluded_derived_pack_ids`; rename `EXCLUDED_DERIVED_SOURCES` → `MANAGED_VARIANT_SOURCES`; comments; migrate raw-dict fixtures | `Tests/Marketplace/pack_destinations.py`, `Tests/Marketplace/pack_destinations_test.py`, plus those of the 7.5 P3 raw-dict fixture files that carry the old keys | No reader of `is_derived` / `parent_pack_id` / `content_items` remains | `pytest` on those files | I3.3 |
| I3.3 | infra | Delete the `MANAGED_PAIRED_*` / reset / `clear_managed_paired_flags` code and the `excluded_derived_pack_ids` reset; docstring | `Tests/scripts/managed_content/upload_managed_content.py`, `Tests/scripts/managed_content/tests/upload_managed_content_test.py` | `git grep -i managedPaired` is empty in this file | `pytest upload_managed_content_test.py` | I3.1 |
| I3.4 | infra | Delete the `MANAGED_PAIRED_KEY` reset; `build_destination_entry` writes new keys only, no `content_items` | `Tests/scripts/managed_content/create_common_managed_pack.py`, `Tests/scripts/managed_content/tests/create_common_managed_pack_test.py` | Entry = new keys, no old keys, no `content_items` | `pytest create_common_managed_pack_test.py` | I3.1 |
| I3.5 | infra | Bypass: drop the SDK-version tolerance and the flag check; rename `dump_derived_pack` / `zip_derived` / `zip-derived` → `dump_managed_variant` / `zip_managed_variant` / `zip-managed-variant`, simplified for the COOC managed variant only, with no deprecation alias (Q5); other renames; drop the `clear_managed_paired_flags` call; suffix rename in `notify_bypass_triggerer` | `Tests/scripts/managed_content/preparing_bucket_and_bypassing.py`, its test, `Tests/scripts/managed_content/notify_bypass_triggerer.py`, its test | Uses `parser.managed_variant`; no `derived` identifiers; no `zip-derived` alias | `pytest` on both test files | I3.1, I3.3 |
| I3.6 | infra | `_is_managed_content_pack = bool(pack.managed) or pack.is_managed_variant`; comments | `Tests/scripts/create_artifacts_graph/create_artifacts.py`, `create_artifacts_test.py` | No `getattr` fallback | `pytest create_artifacts_test.py` | I3.1 |
| I3.7 | infra | Comment-only rewording | `Tests/Marketplace/upload_packs.py`, `Tests/Marketplace/copy_and_upload_packs.py`, `Tests/scripts/collect_tests/collect_tests.py`, `Tests/scripts/managed_content/aggregate_pack_deployments.py`, `feature_classification.py`, `validate_override_managed_content.py`, `override_managed_content.py` | No behavior diff | `git diff` contains comments only | I3.2 |
| I3.8 | infra | Phase 3 exit pipelines | none | Exit criteria of Phase 3 | Dev bucket + index checks (11.2 step 9) | I3.1–I3.7 |
| K3.1 | content | Bump `demisto-sdk` to N | `pyproject.toml` | Pin = N | GitHub Actions green | S2.12 |
| O3.1 | GitLab settings (**user-owned operational step, not a code task**) | Delete the GitLab project-level variables that are no longer needed: `ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE`, if present (Q1, R8) | none | None of those project-level variables remain | Check of the project CI/CD settings | I3.1 |

### Phase 4

| ID | Repo | Task | Files | Acceptance criteria | Verification | Depends on |
|---|---|---|---|---|---|---|
| S4.1 | demisto-sdk | Stop writing `is_derived` / `parent_pack_id`; update focused test #4; release N+1 | `content_graph/objects/repository.py`, `content_graph/tests/managed_packs_test.py` | N+1 key order (6.8) | `pytest`; golden diff vs N shows only the two removed keys | I3.8 |
| I4.1 | infra | Pin N+1 | `pyproject.toml`, `poetry.lock` | `poetry lock --check` passes | Nightly green | S4.1 |
| K4.1 | content | Pin N+1 | `pyproject.toml` | Pin = N+1 | GitHub Actions green | S4.1 |

### Phase 5 (operational, out of scope)

| ID | Task | Phase |
|---|---|---|
| O5.1 | ConnectUS twin retirement: bucket, `deployment.json`, BigQuery, tenants, `FEATURE_NAMES` (owner: the user; executed outside the code changes, Q3 resolved) | 5 |

---

## Appendix A: Investigation A, COOC composition table

For each row: does this logic piece affect COOC output today, and what happens to it under F3 / F4? The "today" column refers to AWS / Azure / GCP on content `b87c520ca0`.

**Evidence for output neutrality.** Probe on content `b87c520ca0`, SDK venv `0e19ec8a9`, `ENABLE_SPLIT_PACKS=true`:
- `AWS`, `Azure` and `GCP` each contain exactly one content item, the Integration of the same name (`Integration-AWS`, `Integration-Azure`, `Integration-GCP`).
- For each Integration, `is_deprecated_content_item` is `False` and `exclude_from_tightly_coupled` is `False`.
- Each pack is not hidden, not deprecated (`is_deprecated_pack` is `False`) and not managed.
- Today's twin holds exactly that Integration, with `source = cooc`.
- The `deprecated: true` lines inside `Azure.yml` are on individual commands/arguments, not on the integration. `is_deprecated_content_item` reads only the top-level field and the name/description convention.
- There are no TestPlaybooks or TestScripts in these packs.

Under the new rule ("all items − deprecated − `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD`"), each variant therefore holds exactly the same single Integration.

| # | Logic piece | Location (SDK unless noted) | Affects COOC output today? | Action |
|---|---|---|---|---|
| 1 | Flag gate `ENABLE_SPLIT_PACKS` | `parsers/pack.py:350-353`, `common.py:486` | **Yes** (no flag, no variant) | **Delete**; generation is unconditional (F6) |
| 2 | Eligibility: not `managed` | `parsers/pack.py:372` | No (not managed) | **Delete** (F4); edge case R14 |
| 3 | Eligibility: `support == xsoar` | `:377`, `common.py:503` | No (all xsoar) | **Delete** (F4) |
| 4 | Eligibility: pack not deprecated | `:383`, `common.py:552-560` | No (not deprecated) | **Keep** (F4), via `should_generate_managed_variant` → `is_deprecated_pack` |
| 5 | Eligibility: not hidden | `:388` | No (not hidden) | **Keep** (F4), via `should_generate_managed_variant` |
| 6 | Eligibility: `DERIVED_PACKS_EXCLUDE` | `:393`, `common.py:499-515` | No (not set in the infra repo; Q1) | **Delete** (F4) |
| 7 | ≥1 eligible Integration | `:400-407` | No (each has one) | **Delete** (F4) |
| 8 | ≥1 tightly coupled item | `:443` | No (each has one) | **Delete** (output-neutral; evidence: each COOC pack has a single Integration) |
| 9 | Item types `TIGHTLY_COUPLED_TYPES` (+ `ContentType.is_tightly_coupled` / `tightly_coupled_types` / `loosely_coupled_types`) | `common.py:334-347, 456-470` | Selects the Integration, but it is the only item | **Delete** (output-neutral; evidence: each COOC pack has a single Integration). Replaced by "all items" (F3) |
| 10 | Deprecated-item filter | `:365`, `common.py:524-549` | No today (no deprecated items), but shapes future output | **Keep** (in `is_item_in_managed_variant`) |
| 11 | `excludefromtightlycoupled` opt-out | `:363`, `parsers/content_item.py:257-260`, `objects/content_item.py:66, 313` | No (unused in these packs) | **Delete** (output-neutral). The key is removed from content first (1b), then from the SDK in N (F8) |
| 12 | `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` at selection | new in `is_item_in_managed_variant` | n/a (no test items in COOC packs) | **New** (F3). It mirrors the generic dump filter, so the variant never holds test items |
| 13 | `_is_item_tightly_coupled` (parser and object), `Pack._is_derived_pack_eligible`, `is_managed_paired`, `is_exclusively_managed_paired` | `parsers/pack.py:361-367`, `objects/pack.py:199-261` | Only via rows 8, 9, 11 and 28 | **Delete** (F3, F4, F5) |
| 14 | Id suffix `Managed` | `:446`, `common.py:483` | **Yes** | **Rename**: `MANAGED_VARIANT_SUFFIX` |
| 15 | Name `"<X> Managed"`, `display_name` | `:662-663` | **Yes** | Keep |
| 16 | `managed = True` | `:699` | **Yes** | Keep |
| 17 | Source resolution `derivedSource > DERIVED_PACK_SOURCE > connectus` | `:701-703`, `common.py:488-496` | **Yes**, first branch only (`cooc`) | Keep `source = derived_source`; **delete** the env var and default (F4) |
| 18 | `internal = original.internal or source == connectus` | `:706-708` | Value = `original.internal` (`false`) | Keep `internal = original.internal`; delete the `connectus` clause |
| 19 | `is_derived` / `derived_from` | `:709-710`, `objects/pack.py:164-165` | **Yes** (`pack_destinations.json`, artifact path, `to_nodes` / `save`, `metadata.json` keys) | **Rename** (`is_managed_variant` / `managed_variant_of`, F7); exclude from `metadata.json` (F5, X3) |
| 20 | `exclusively_managed_paired` copy | `:712`, `parsers/pack.py:409-422`, `objects/pack.py:167, 246-261` | **Yes** (`exclusivelyManagedPaired: true`) | **Delete** (F5, X5) |
| 21 | Attribute copies, `.pack-ignore`, contributors, `latest_rn_version`, `deprecated`, `private_pack_path`, `is_content_private_only`, `pack_metadata_dict`; delegated marketplaces / url / certification / author / categories / use_cases | `:661-697, 717-771` | **Yes** | Keep verbatim |
| 22 | `derived_source` **not** copied to the twin | (absence in `DerivedPackParser`) | **Yes** (`derivedSource` absent from the variant `metadata.json`) | Keep the absence (A7) |
| 23 | Relationships = original minus `DEPENDS_ON` | `:729-738` | **Yes** (`dependencies: {}`) | Keep |
| 24 | Shared items: `add_to_pack(variant_id)` + `relationships.update(item.relationships)` | `:458-461` | **Yes** (2× `IN_PACK`; duplicated relationship sets, e.g. 464 vs 232 `HAS_COMMAND`) | Keep (behavior-identical) |
| 25 | `RepositoryParser` appends the twin | `parsers/repository.py:64-66` | **Yes** | Keep (renamed attribute) |
| 26 | `Pack.dump` per-type skip for the twin | `objects/pack.py:698-704` | No (a no-op for single-item packs) | **Delete** (F3; output-neutral: the variant holds only selected items) |
| 27 | `to_nodes` emits only the pack node; `save` no-op | `objects/pack.py:961-974` | **Yes** | Keep (renamed) |
| 28 | `_artifact_path` (twin, giving `object_id`) | `objects/repository.py:170-175` | **Yes** (`content_packs_managed/AWSManaged`) | Keep (renamed) |
| 29 | `write_pack_destinations` `is_derived`, `parent_pack_id` | `objects/repository.py:214-215` | **Yes** | Keep the values; dual-write the renamed keys in N; drop the old keys in N+1 (F7) |
| 30 | `write_pack_destinations` `content_items` | `objects/repository.py:235-240` | Written, but read by nobody | **Delete** (F7, X7) |
| 31 | `dump_metadata` `managedPaired` / `exclusivelyManagedPaired` | `objects/pack.py:580-584` | **Yes** | **Delete** (F5, X1) |
| 32 | Item `managedPaired` in `contentItems` | `objects/pack_metadata.py:179-209, 470-520` | **Yes** | **Delete** (F5, X2) |
| 33 | `derivedSource` omission when `None` | `objects/pack.py:562-564` | **Yes** (originals keep it; variants omit it) | Keep |
| 34 | `_dump_pack_metadata` raw copy | `objects/pack.py:465-518` | **Yes** (variant `pack_metadata.json` = original) | Keep |
| 35 | Cypher `is_managed_or_derived`, family predicates | `queries/common.py:41-53` + 5 modules | No (the variant is `managed=True`) | Rename to `is_managed`; delete the family predicates; add the `is_same_node` guard (F12) |
| 36 | Isolation | `queries/isolation.py` | **Yes** (graph shape, dependencies) | Keep (renamed predicate) |
| 37 | PA136 / MC102 | validators | No output effect | **Delete** (F11) |
| 38 | PA134 `is_derived` skip | `PA134…py:57-59` | No | **Delete** (F9 filters variants out of `validate -a`) |
| 39 | infra `EXCLUDED_DERIVED_SOURCES` / exclusion pass / protected and blocked sets | `pack_destinations.py:16-18, 50-63, 202-221` | **Yes** (F1 per-bucket behavior) | Keep the semantics; rename (7.2) |
| 40 | infra `is_natively_managed` / exact-version rule | `pack_destinations.py:175-178`, `upload_managed_content.py:471-479` | **Yes** | Keep; read `is_managed_variant` (1a) |
| 41 | infra `resolve_source_pack_id` | `aggregate_pack_deployments.py:268-276` | **Yes** (`Packs/AWS/deployment.json` lookup) | Keep; read `managed_variant_of` (1a) |
| 42 | infra `is_cooc_pack` (`derivedSource`), `managed_pack_id`, `zip-derived` | `preparing_bucket_and_bypassing.py:459-466, 581-614, 2705-2709` | **Yes** | Keep; `getattr` SDK-version tolerance in 1a (no alias, Q5); new SDK API and rename in Phase 3 |
| 43 | infra `clear_managed_paired_flags` | `upload_managed_content.py:352-433`, `publish_as_managed` | **Yes** (`managedPaired: false`, item resets) | **Delete** (F5, X4) |

---

## Appendix B: cross-reference to the analysis docs

| Topic | [`sdk-analysis.md`](sdk-analysis.md) | [`infra-analysis.md`](infra-analysis.md) | This doc |
|---|---|---|---|
| Commit `ba668ad9` diff, per file | §1.3 | — | §1.1, §6 |
| Commit `9b937ee6` / `61656564` relation | — | §1 | §1.1 |
| Follow-up commits | §2 | §3 | §1.1 |
| Flag reality check | §3 | §4.1 | F6, §9 |
| SDK per-file inventory | §4.1-§4.14 | — | §6 |
| Infra per-file inventory | — | §4.1-§4.4 | §7 |
| `derivedSource` classification | §5.1 | §5.3 | F2, A12 |
| COOC end-to-end | §5.3 | §5.1-§5.5 | §1.2, §4.1, §4.2, Appendix A |
| Tests | §6 | §4.3 | §6.12, §7.5 |
| External contracts | §7 | §7 (C1-C17) | §4.5, §9 |
| Pinning | — | §8 | §9 |
| Risks | §8 (R1-R13) | §9 (R1-R12) | §12 (R1-R22) |

---

## Change log of this document

| Date | Revision |
|---|---|
| 2026-12-09 | Initial draft with options DC1–DC9 awaiting confirmation. |
| 2026-12-10 | Recorded the final decisions F1–F12 and marked the decisions resolved. Changes:<br/>• Added the COOC per-bucket contract (4.2).<br/>• Removed the tightly/loosely classification entirely; the new variant composition is all items − deprecated − `CONTENT_TYPES_EXCLUDED_FROM_UPLOAD` (F3).<br/>• Reduced generation to exactly three conditions (`derivedSource`, not hidden, not deprecated) with the shared `should_generate_managed_variant` (F4).<br/>• Removed `managedPaired` / `exclusivelyManagedPaired` and the variant fields from `metadata.json` (F5).<br/>• Removed `ENABLE_SPLIT_PACKS` everywhere (F6).<br/>• Adopted the rename + dual-write `pack_destinations.json` contract, with `content_items` dropped (F7).<br/>• Moved the `excludefromtightlycoupled` removal from N+1 into N, gated on a content-first PR (F8).<br/>• Marked variant validation filtering (F9) and closing CIAC-19206 (F10) as decided.<br/>• Retired PA136 / MC102 (F11).<br/>• Rewrote the rollout (Phases 0, 1a ∥ 1b, 2, 3, 4, 5), the compatibility matrix, the golden expected-diff list, the risks (R1–R22), the open questions (Q1–Q5) and the task breakdown.<br/>• Corrected the content config path to the repo-root `validation_config.toml`.<br/>• Added the transient ConnectUS side effect of the content-first ordering (R6 / Q2). |
| 2026-12-10 | Final update recording two user decisions. Changes:<br/>• Q2 resolved: the user owns the merge sequencing of the infra, content and SDK PRs, including the temporary ConnectUS twin window caused by F8. The F8 order is kept (content PR first, single SDK removal in N). R6 is accepted – mitigated by owner-controlled merge sequencing. The `DERIVED_PACKS_EXCLUDE` mitigation (former I1a.6 and the 7.1 row) is dropped, and no two-step schema removal is added.<br/>• Q1 resolved: the user deletes the GitLab project-level variables that are no longer needed in Phase 3 (new user-owned operational task O3.1; O0.2 is now marked as a user-owned operational step). R8 is mitigated.<br/>• Added the merge-sequencing ownership note at the top of section 10, plus the Phase 3 operational step and exit criterion. Updated 7.1, section 8, Phases 0 / 1a / 3, and sections 12, 13 and 14 to match. Q3–Q5 remain open. |
| 2026-12-10 | Final update recording the answers to Q3–Q5. No open questions remain. Changes:<br/>• Q3 resolved: Phase 5 (ConnectUS twin cleanup and tenant handling) is owned by the user and executed outside the code changes. Updated Phase 5, the rollout diagram, O5.1 and R7 (mitigated).<br/>• Q4 resolved: the user is the COOC owner and signs off on the golden-equivalence result, including X4 / X5 and the X11 dependency additions. Updated Phases 0 / 2, S2.11 and R16 (resolved).<br/>• Q5 resolved: `zip-derived` is not called outside infra. No external compatibility shim or deprecation alias: Phase 1a only tolerates both SDK versions in `dump_derived_pack` / `zip_derived`, and Phase 3 renames and simplifies them (and the sub-command) for the COOC managed variant only. Updated 5.3, 7.1, 7.4, 7.5, Phases 1a / 3, I1a.4, I1a.7, I3.5 and R19 (resolved).<br/>• Section 13: all questions resolved. |
