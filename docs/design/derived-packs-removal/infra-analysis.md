# Derived Packs Removal - infra Repository Analysis

> Status: ANALYSIS ONLY. No file in `infra` was modified, and its git state was not changed (only read-only `git show/log/diff/grep/branch --contains/merge-base`
> and `sed`/`grep` reads were used).
> Repositories read: `infra` (HEAD `c6b8b0136`, branch `master`), plus read-only checks in `content`, `content-private` and `demisto-sdk`.
> Companion document: `sdk-analysis.md` (same folder).
>
> Classification legend (same as the SDK analysis):
> - **A**: derived-only. Delete.
> - **B**: entangled with COOC, `managed: true` or the marketplace flow. Simplify and keep the non-derived behavior (the resulting behavior is described).
> - **K**: keep as is.
> - **C**: false positive.
> - **B-COOC**: a sub-class of B. Today the code serves COOC **through the derived twin**. What happens to it depends on decision **D1** (section 5.6).

---

## 0. Executive summary (read this first)

1. **`9b937ee6` and `61656564` are the same change.** GitLab merged MR !2008 with "squash + merge commit". `9b937ee6` is the squash commit and
   `61656564` is the merge commit that brings it into `master`. The two have the same tree (`35d8a17`) and the same patch-id (`5f75da2d`).
2. **Q1 answer: COOC uses the twin, not just the field (option b).** Infra does not read `derivedSource` from the SDK `metadata.json` anywhere.
   COOC (packs `AWS`, `Azure`, `GCP`) works today only because the SDK generates the **derived twin** `<Pack>Managed` with `source = derivedSource = "cooc"`.
   Infra then detects COOC by the **twin entry** in `pack_destinations.json` (`is_derived: true`, `source: "cooc"`, `parent_pack_id`).
   The only place that reads `derivedSource` itself is the bypass tool, and it reads the raw `pack_metadata.json` in the content repo before it calls
   the SDK twin API. **Removing twin generation from the SDK breaks COOC.**
3. **Infra turns on twin generation globally.** `.gitlab-ci.variables.yml:72` sets `ENABLE_SPLIT_PACKS: "true"` for every content-ci pipeline, and
   `gitlab-ci.preparing-bucket-and-bypassing.yml:85` sets it again for the bypass. This also creates a twin for **every eligible xsoar pack**
   (rough estimate: about 530 content packs). Those twins get the default source `connectus` (`internal: true`), and they are what infra publishes as the
   **ConnectUS** managed feature (`managedcontent/connectus/<X>Managed`). So the "derived packs" concept in infra is not only COOC: it also drives ConnectUS.
4. **Hard crash points if the SDK removes the symbols first:** `PackDestinationEntry` parses `raw["is_derived"]` as a required key.
   `create_artifacts._is_managed_content_pack` reads `pack.is_derived`. The bypass reads `sdk_pack_parser.ENABLE_SPLIT_PACKS` and `PackParser(...).derived_pack`.
   Infra nightly installs SDK `master` (`DEMISTO_SDK_NIGHTLY` / `OVERRIDE_SDK_REF`). **Infra must become tolerant before the SDK change merges to master.**
5. An **unmerged** infra branch, `origin/fix/ciac-19206-ignore-non-cooc-derived-e434` ("keep only COOC twins as derived packs", CIAC-19206), already
   implements "ignore every derived entry whose source is not `cooc`". It is not in `master`.

---

## 1. Commit relation: `9b937ee6` vs `61656564`

| Property | `9b937ee69e6e8bac9c42db9d30aa51e2a2e8eeac` | `61656564a3302e3052af473296ccb51eec4b3d9e` |
|---|---|---|
| Subject | `Update Demisto-SDK version 1.39.11 in Infra` | `Merge branch 'update_infra_with_demisto_sdk_1.39.11' into 'master'` + body `See merge request xdr/cortex-content/infra!2008` |
| Author | `GITLAB_STATUS_TOKEN` (project bot) | Adi Edri |
| Committer | Adi Edri | Adi Edri |
| Author/commit date | 2026-10-07 07:34:49 +0000 | 2026-10-07 07:34:49 +0000 (identical) |
| Parents | **1**: `cf42a9dc6` (master tip "Merge branch 'sk_update_aud'") | **2**: `cf42a9dc6` (master) + `9b937ee69` |
| Tree | `35d8a174789712c56ab1fd18882a42a76591b22f` | `35d8a174789712c56ab1fd18882a42a76591b22f` (**identical**) |
| `git patch-id --stable` vs. first parent | `5f75da2d2023fafeb59635ff3004f212859ab078` | `5f75da2d2023fafeb59635ff3004f212859ab078` (**identical**) |
| `git diff 9b937ee69 61656564` | empty | |
| On `master` first-parent history | no (reachable only through the merge's 2nd parent) | **yes** (position 110 in `--first-parent` from HEAD) |
| Stat | 139 files, +43,494 / -2,500 | same, when diffed against the first parent |
| `branch --contains` | `master` and every later branch | same |

**In plain terms:** the MR used GitLab's "Squash commits" option with the "Merge commit" method. GitLab first collapsed all the branch commits into one
new commit (`9b937ee6`, written by the GitLab bot) on top of `master`. It then created a regular merge commit (`61656564`) whose second parent is that squash
commit. The merge brings in nothing beyond the squash commit (same tree, same patch). The user is right: it is one change that appears twice.
It is **not** a cherry-pick. Use `61656564` when walking `master --first-parent`, and `9b937ee6` (or `61656564^1..61656564`) to read the diff.

Pre-squash history, for traceability only. None of these commits is on `master`:
- `4fba8a7032` (ipolishuk, 2026-10-06) "Merge branch 'dev-force-update-connectus' into update_infra_with_demisto_sdk_1.39.11". Only on
  `origin/update_infra_with_demisto_sdk_1.39.11`. Its tree differs from `9b937ee6` in 4 files (a changelog file and 2 lines in `create_common_managed_pack.py`).
- `dev-force-update-connectus` received `connectus-split-packs-routing` via `95b5548df` (2026-09-16, squash `927c2716c` "Connectus split packs routing"),
  `deploy-connectus-managed-packs` (`cc50b3501`), `add-edit-pin` (`fbf2b25f8d`) and others.
- The SDK counterpart is `ba668ad9` (SDK 1.39.11, branch `connectus-split-packs-routing`, CIAC-16414). The infra MR pins `demisto-sdk` 1.39.11 in
  `pyproject.toml` / `poetry.lock`.

---

## 2. Touched files (139) with per-file summary

The MR bundles **four** independent features:
(i) the SDK 1.39.11 bump;
(ii) **CIAC-16414** "force update ConnectUS" + "pack destinations" (this is where the derived-pack consumption lives);
(iii) **CIAC-17155**, the scheduled ConnectUS pending-deployment report;
(iv) a large batch of managed-content operations features (pin / remove-pin / revert-to-stable / sub-revision / managed dashboard / verify install).

Only (ii) is derived-relevant. The **Derived?** column says whether the file carries derived-pack logic today.

### 2.1 Derived-relevant files (non-test)

| File | +/- | Summary of the change | Derived? |
|---|---|---|---|
| `.gitlab/ci/content-ci/ci/.gitlab-ci.variables.yml` | +4/-2 | Adds `ENABLE_SPLIT_PACKS: "true"` (comment: "adds a derived non-managed pack per split candidate to the graph and to pack_destinations.json (is_derived, parent_pack_id)") | **yes** |
| `Tests/Marketplace/pack_destinations.py` | new, 260 | `PackDestination`, `PackDestinationEntry` (incl. `is_derived`, `parent_pack_id`, `content_items`, `current_version`), `PackDestinationsMap` (COOC exclusion via derived entries, `is_natively_managed`, `derived_pack_ids`, `excluded_original_pack_ids` / `excluded_derived_pack_ids`, `packs_blocked_from_platform_marketplace`, `packs_protected_from_deletion`), `load_pack_destinations` | **yes** (+ managed routing) |
| `Tests/Marketplace/upload_packs.py` | +92/-26 | Replaces the hard-coded `CONTENT_REPO_MANAGED_PACKS` (`{"Azure","AWS","GCP"}`) with `pack_destinations_map`: platform blocking of managed packs + excluded originals; protection from index/GCS cleanup; `--remove_managed_deps` strips dependencies on excluded originals; mandatory `--pack-destinations-path` | **yes** (COOC originals) |
| `Tests/Marketplace/copy_and_upload_packs.py` | +20 | Mandatory `--pack-destinations-path`; skips `packs_blocked_from_platform_marketplace()` on platform | **yes** (COOC originals) |
| `Tests/Marketplace/marketplace_constants.py` | +69/-51 | **Removes** the old COOC helpers (`CONTENT_REPO_MANAGED_PACKS`, `MANAGED_PACK_ID_MAP` AWS->AWSManaged, `get_managed_pack_id`, `update_metadata_for_managed_pack`, ...). Adds `ManagedPaired` and `ForceUpdateConfig` changelog keys (later **removed** by `84609ee029`) | was yes, now no |
| `Tests/Marketplace/marketplace_services.py` | +445/-19 | Adds `is_tightly_coupled_rn_header` (uses SDK `ContentType.is_tightly_coupled`), the Tightly/Loosely `managedPaired` changelog object, the managed changelog body, and drops the `is_content_repo_managed_pack` dependency filter. The Tightly/Loosely part was **removed** by `84609ee029` | now no (only a comment remains) |
| `Tests/Marketplace/search_and_install_packs.py`, `search_and_uninstall_pack.py`, `reinstall_packs.py`, `Tests/configure_and_test_integration_instances.py` | small | Accept `--pack_destinations_path` and skip `managed_content_pack_ids()` when installing | managed only (K) |
| `Tests/scripts/create_artifacts_graph/create_artifacts.py` | +326/-10 | Splits the dump into `content_packs` / `content_packs_managed` (parallel dump). `_is_managed_content_pack = managed or is_derived`. Calls `ContentDTO.write_pack_destinations` | **yes** (`is_derived`) |
| `Tests/scripts/collect_tests/collect_tests.py` | +169/-36 | `get_skipped_pack_ids` = managed + (platform) `excluded_original_pack_ids`; filters the diff | **yes** (COOC originals) |
| `Tests/scripts/managed_content/aggregate_pack_deployments.py` | +134/-74 | `resolve_source_pack_id` (a derived pack reads `parent_pack_id`'s directory), `resolve_feature` from `entry.source`. Drops `CONTENT_REPO_MANAGED_PACKS` | **yes** |
| `Tests/scripts/managed_content/upload_managed_content.py` | +792/-168 | The managed list comes from `pack_destinations.json`. `MANAGED_PAIRED_KEY` + `clear_managed_paired_flags` for excluded derived twins. Exact-version rule for non-natively-managed packs (`is_natively_managed`). Upload plan / fast path. Managed `changelog.json`. **Removes** the old COOC rename (`update_metadata_for_managed_pack`) | **yes** |
| `Tests/scripts/managed_content/create_common_managed_pack.py` | new, 562 | Synthetic `CommonManaged` (from `Base`). Appends its own `pack_destinations.json` entry with `is_derived: False`, `parent_pack_id: None`, `content_items`. Resets `managedPaired` if present | partial (schema mirror) |
| `Tests/scripts/managed_content/feature_classification.py` | new, 51 | `COOC_FEATURE_NAME`, `MANAGED_SUFFIX_FEATURES = {connectus, common, cooc}` | COOC (K) |
| `Tests/scripts/managed_content/validate_managed_content.py` | mod | Drops the `--additional-packs-dir` COOC scan (`CONTENT_REPO_MANAGED_PACKS`) | was yes, now no |
| `Tests/scripts/managed_content/override_managed_content.py` / `validate_override_managed_content.py` | mod | `--pack-destinations-path` (optional). The feature is `--feature-name` or the metadata `source` ("connectus packs carry no 'source'"). Packs of `MANAGED_SUFFIX_FEATURES` are "generated build artifacts" with no content dir | **yes** (twins) |
| `Tests/scripts/prepare_content_packs_for_testing.sh` | +205/-17 | Managed pack list from `pack_destinations.json`. Passes `--pack-destinations-path` to upload/override | managed (K) |
| `.gitlab/ci/content-ci/ci/gitlab-ci.upload-managed-content.yml` | +21 | Drops `--additional-packs-dir` (COOC from content repo, "Remove after CIAC-16414") | was yes, now no |
| `.gitlab/ci/content-ci/ci/.gitlab-ci.on-push.yml` | +328 | `--pack-destinations-output`, `--managed-artifacts-output`, the CommonManaged step, aggregate/delete flags, the managed upload to the build bucket. Removes the hard-coded COOC `MANAGED_PACKS` append | managed (K) |

### 2.2 Files with no derived logic (bundle features i, iii, iv)

- **Release/housekeeping:** `.changelogs/+sdk_1_39_11.feature.md`, `CIAC-16414-force-update-connectus.feature.md`, `CIAC-16414-pack-destinations.feature.md`,
  `CIAC-17155.feature.md`, `.cspell/project-words.txt` (new words, no derived terms), `pyproject.toml` / `poetry.lock` (SDK 1.39.11).
- **CI wiring:** `.gitlab-ci.yml` (includes the 4 new pipelines), `.gitlab-ci.workflow.yml` (workflow rules for dashboard/revert; `FEATURE_NAMES` incl. `cooc`),
  `.gitlab-ci.global.yml` (+277: managed-content anchors; the "split packs to machines" text is unrelated), `.gitlab-ci.bucket-upload.yml` (passes `--pack-destinations-path`),
  `.gitlab-ci.slack-notify.yml`, `gitlab-ci.compute-managed-content-deployment.yml`, `gitlab-ci.override-managed-content.yml`,
  new `gitlab-ci.collect-data-for-managed-dashboard.yml`, `gitlab-ci.pin-deployment.yml`, `gitlab-ci.remove-pin-deployment.yml`, `gitlab-ci.revert-to-stable-deployment.yml`,
  `.gitlab/ci/infra/.gitlab-ci.build-machines-cleanup.yml` (managed-content cleanup), `.gitlab/ci/infra/.gitlab-ci.pre-commit.yml` (1 line).
- **Managed-content operations (new):** `bigquery/pin_rollout_rows.py`, `bigquery/revert_process.py`, `bigquery/revert_resolution.py`,
  `build_pinned_deployment_json.py`, `collect_undeployed_connectus_packs.py`, `deployment_overrides.py`, `pin_deployment.py`, `pinned_deployment_common.py`,
  `pinned_deployment_config.py`, `pr_mr_resolver.py`, `remove_pin_deployment.py`, `report_page.py`, `report_style.py`, `send_connectus_pending_to_webhook.py`,
  `sub_revision.py`, `summary_printer.py`, `update_build_bucket_deployments.py`, `validate_pin_request.py`, `verify_managed_install.py`,
  `verify_managed_uninstall.py`, `CONNECTUS_DEPLOY_SLACK_CONTRACT.md`.
- **Modified (no derived logic):** `bigquery/cli.py`, `compute_process.py`, `models.py`, `operations.py`, `override_process.py`, `schemas.py`, `upload_process.py`,
  `utils.py`, `build_deployment_json.sh`, `create_content_private_tags.py`, `slack_message_builder.py`, `sync_deployment_to_bucket.py`,
  `update_dev_bucket_deployments.py`, `Tests/scripts/check_jobs_done.py`, `Tests/scripts/common.py`, `compute_diff_files.sh`, `extract_content_private.py`,
  `install_content_and_test_integrations.sh`, `reinstall_packs_on_cloud_instances.sh`, `uninstall_packs_and_reset_bucket_cloud.sh`
  (rsync excluding `managedcontent/`), `Utils/gitlab_triggers/trigger_cleanup_build_machines.sh`.
- **Tests (55 files):** the matching `*_test.py` for each of the above. The derived-heavy ones are listed in 4.3.

---

## 3. Follow-up commits (`61656564..master`, first-parent)

Searches run: `git log --first-parent -S` for `derivedSource`, `derived_source`, `is_derived`, `ENABLE_SPLIT_PACKS`, `pack_destinations`,
`get_derived_pack_mapping`, `managedPaired`, `exclusivelyManagedPaired`, `parent_pack_id`, `derived_pack`, `excluded_original_pack_ids`, `zip-derived`,
`COOC_PACK_SOURCE` and `Tightly`, plus `--grep -i -E 'derived|split.?pack|cooc|managedPaired|tightly|CIAC-16414|CIAC-18915'` and `--all --grep cooc`.

| Commit (merge) | Date / author | MR | Derived-relevant effect |
|---|---|---|---|
| `2d9b856058` create-bucket-and-bypass | 2026-11-11 Tal Carmeli | !2045 | **Extends the derived concept.** New `preparing_bucket_and_bypassing.py` (2,313 lines) with `is_cooc_pack` (reads `derivedSource`), `zip-derived` (calls SDK `PackParser(...).derived_pack` + `Pack.from_orm(...).dump`), `DERIVED_PACK_SUFFIX`, `publish_as_managed`. New `notify_bypass_triggerer.py` (`DERIVED_PACK_SUFFIX`). `ENABLE_SPLIT_PACKS: "true"` in `gitlab-ci.preparing-bucket-and-bypassing.yml`. `aggregate_pack_deployments.collect_delete_flags` (a derived pack reads its parent's `deployment.json`) |
| `84609ee029` yc/revert_force_update_rn | 2026-11-23 Koby Meir | !2112 | **Removal** (CIAC-18913/18915): deletes the Tightly/Loosely filtering, the `ManagedPaired` changelog object, `ForceUpdateConfig` and `is_tightly_coupled_rn_header` from `marketplace_services.py` / `marketplace_constants.py` / `upload_managed_content.py`. This mirrors SDK `4ccb1e302`. Since then, infra no longer imports `ContentType.is_tightly_coupled` |
| `a4bb323369` collect-tests-rules-always-install | 2026-12-01 ipolishuk | !2134 | collect_tests refactor (LeanGraph). It keeps `get_skipped_pack_ids` (managed + excluded originals). No functional derived change |
| `750b2cb9a1` infra_release_v0.7.0 | 2026-12-02 Yedidya Cohen | !2162 | `CHANGELOG.md` only (CIAC-18913/18915 lines mention Tightly/managedPaired) |
| `19b7960f3` fix_cooc_upload_without_rollout | 2026-12-07 ipolishuk | !2177 | Adds `UPLOAD_REVISION_TRACKED_FEATURES` (incl. `cooc`), "since COOC derived packs are uploaded on exact version" |
| SDK pin bumps | | | `8fb100408` 1.39.12 (**reverted** by `7903cbe29`), `1d6905d15` 1.39.13, `d252adb05` 1.39.14, `f487fb112` 1.39.15, `ec656d911` 1.39.16 (current) |

Not on `master`:
- `origin/fix/ciac-19206-ignore-non-cooc-derived-e434` (`487e7e1f4a`, `229d9cc930`, 2026-11-16, ipolishuk) "feat(CIAC-19206): keep only COOC twins as derived packs".
  It adds `_is_ignored_derived(entry) = entry.is_derived and entry.source != "cooc"` in `PackDestinationsMap.from_dict` (drops such entries with one warning)
  and `_is_ignored_derived_pack` in `create_artifacts.py` (excluded from dumps and dependencies). It also rewords the `ENABLE_SPLIT_PACKS` comment to "adds the derived
  COOC twins ... non-COOC derived packs are ignored by infra". This is the infra half of a "COOC-only twins" model (see D1 option 1).
- `connectus-split-packs-routing` branch commits (`876bc9fcc`, `9c86d08b3`, ...): pre-squash history of the MR.

---

## 4. Inventory at infra HEAD (`c6b8b0136`)

### 4.1 CI / YAML

| Location | Symbol | What it does | Class | Resulting behavior after removal |
|---|---|---|---|---|
| `.gitlab/ci/content-ci/ci/.gitlab-ci.variables.yml:72` | `ENABLE_SPLIT_PACKS: "true"` | Globally enables SDK twin generation for every content-ci job (graph, create-artifacts, upload, managed upload) | **B-COOC** | Delete once the SDK no longer reads it. Under D1-opt1 the SDK generates COOC twins without a flag. Under D1-opt2 there are no twins |
| `.gitlab/ci/content-ci/ci/gitlab-ci.preparing-bucket-and-bypassing.yml:83-85` | `ENABLE_SPLIT_PACKS: "true"` in `.preparing-bucket-and-bypassing-variables` | Required by `zip-derived` | **B-COOC** | Delete with the flag |
| same file `:236`, `:245-248` | comment + `preparing_bucket_and_bypassing.py zip-derived` step | Zips `<Pack>Managed` twins of non-managed COOC packs | **B-COOC** | Opt1: keep (rename to "zip-cooc"). Opt2: delete. The COOC pack then goes through `prepare-content` + rename (path already exists, see 4.2) |
| `.gitlab-ci.on-push.yml:736`, `:740`, `:745-748` | `--pack-destinations-output`, `--managed-artifacts-output`, `create_artifacts.py` | Writes `pack_destinations.json` + the managed dump | K | unchanged |
| `.gitlab-ci.on-push.yml:752-765` | CommonManaged step | Appends the synthetic `CommonManaged` entry | K | unchanged |
| `.gitlab-ci.on-push.yml:607-627`, `:764`, `:789`, `:879` | `aggregate_pack_deployments.py`, `upload_managed_content.py`, `--pack-destinations-path` | managed upload | K | unchanged |
| `.gitlab-ci.bucket-upload.yml:51/83/118/154/185/1069` | `copy_and_upload_packs.py ... --pack-destinations-path` | prod copy | K | unchanged |
| `.gitlab-ci.global.yml:1098` | `pip3 install git+...demisto-sdk@${SDK_REF}` | Nightly/override installs SDK `master` | K (risk, section 8) | |
| `.gitlab-ci.global.yml:1448-1461` | `.split-packs-to-machines` | Test-machine sharding | C | |
| `.gitlab/ci/infra/.gitlab-ci.api-drift-monitoring.yml:71` | "endpoint-derived ids" | unrelated | C | |
| `.gitlab-ci.workflow.yml` | `FEATURE_NAMES: "connectus,common,agentix,autonomus,cooc,..."` | dashboard features | K | (drop `connectus` only if ConnectUS twins are retired, Q-B) |

Not present anywhere in infra (verified with `git grep`): `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE`, `exclusivelyManagedPaired`, `get_derived_pack_mapping`,
`excludefromtightlycoupled`, `is_managed_or_derived`, `derived_from`, `TIGHTLY_COUPLED`, `is_tightly_coupled`. GitLab project/group CI variables are not visible in the repo (Q-C).

### 4.2 Python / bash (non-test)

#### `Tests/Marketplace/pack_destinations.py`

| Lines | Symbol | What it does | Class | Resulting behavior |
|---|---|---|---|---|
| 13-14 | `COOC_PACK_SOURCE = "cooc"` | COOC feature name ("carried ... via derivedSource, by their SDK-generated twins") | K (reword comment) | |
| 16-18 | `EXCLUDED_DERIVED_SOURCES` | Sources whose **derived** entry excludes its parent | **B-COOC** | Opt1: keep (COOC only). Opt2: replace with "managed entries whose source is `cooc`" (or delete if the original no longer exists separately) |
| 21-25 | `PackDestination` | routing enum | K | |
| 28-44 | `PackDestinationEntry.is_derived` (37), `parent_pack_id` (38), `content_items` (41) | SDK schema mirror | **B** | `is_derived` must become optional (`raw.get("is_derived", False)`) **before** the SDK drops it. Delete the fields when the SDK no longer emits them (Opt2) |
| 50-63 | `__init__` exclusion pass | `is_derived and source in EXCLUDED_DERIVED_SOURCES and parent_pack_id` -> `excluded_original_pack_ids` / `excluded_derived_pack_ids` | **B-COOC** | Opt1: unchanged. Opt2: both sets empty, or computed from managed `cooc` entries |
| 96-116 | `from_dict` (`raw["is_derived"]` at 108 = **required key**, `parent_pack_id` 109 `.get`) | parse | **B** | `.get(...)` for both (crash guard, phase 1) |
| 144-147 | `get_parent_pack_id` | | **A** | no non-test caller. Delete |
| 158-169 | `is_managed_content`, `is_marketplace`, `is_managed_pack` | | K | docstring 167 "content-private, COOC and split-derived alike" -> reword |
| 171-173 | `is_derived_pack` | | **A** | no non-test caller. Delete |
| 175-178 | `is_natively_managed` = `managed and not is_derived` | Drives the exact-version rule | **B-COOC** | Opt1: keep. Opt2: `entry.managed`, and the exact-version rule moves to the feature (`cooc` added next to `common`, see `upload_managed_content` 471-479) |
| 192-194 | `derived_pack_ids` | | **A** | no non-test caller. Delete |
| 196-200 | `managed_pack_ids_for_marketplace` | | K | |
| 202-210 | `excluded_original_pack_ids`, `excluded_derived_pack_ids` | | **B-COOC** | as 50-63 |
| 212-221 | `packs_blocked_from_platform_marketplace`, `packs_protected_from_deletion` | managed + excluded originals | **B** (managed half K) | Opt2: `managed_content_pack_ids()` only; protection set empty |
| 237-260 | `load_pack_destinations` | | K | |

#### Marketplace upload

| Location | Symbol | What it does | Class | Resulting behavior |
|---|---|---|---|---|
| `Tests/Marketplace/upload_packs.py:343-349` | invalid-pack cleanup skip (`packs_protected_from_deletion`) | Keeps AWS/Azure/GCP in the platform index although not re-uploaded | **B-COOC** | Opt2: no protected set; AWS/Azure/GCP would then be **deleted** from the platform index unless they are uploaded there (behavior change, Q-A) |
| `upload_packs.py:1074-1081` | `get_deleted_packs` skip | same | **B-COOC** | same |
| `upload_packs.py:1302-1320` | platform blocking of managed + excluded originals | | **B** (managed K, originals COOC) | Opt2: managed only |
| `upload_packs.py:1356-1363` | `managed_dep_ids = excluded_original_pack_ids` for `--remove_managed_deps` | strips deps on AWS/Azure/GCP | **B-COOC** | Opt2: empty set (managed packs have no deps), or the COOC originals by another rule |
| `Tests/Marketplace/copy_and_upload_packs.py:593-598` | prod copy skip | mirrors upload | **B** | as 1302 |
| `Tests/Marketplace/marketplace_services.py:1935` | docstring "no Tightly/Loosely Coupled filtering" | history | C | optional cleanup |
| `Tests/Marketplace/marketplace_services.py:395-427` | `update_metadata` copies every `pack_metadata` field | pass-through of SDK `metadata.json` (incl. `derivedSource`, and `managedPaired` while the flag is on) into the index | K | see risk R6 |
| `search_and_install_packs.py:1260-1277`, `search_and_uninstall_pack.py:256-274,484-507`, `configure_and_test_integration_instances.py:1359,1483,1955` | skip `managed_content_pack_ids()` | | K | |

#### Artifacts / collection

| Location | Symbol | What it does | Class | Resulting behavior |
|---|---|---|---|---|
| `Tests/scripts/create_artifacts_graph/create_artifacts.py:48-50` | `_is_managed_content_pack = bool(pack.managed) or bool(pack.is_derived)` | managed/regular split of the dump | **B** | `bool(pack.managed)`. **Equivalent today**: the SDK twin always has `managed=True`, so `or is_derived` is redundant. Safe to change now, and it removes an `AttributeError` once `Pack.is_derived` is gone |
| same `:197, 212, 371, 403` | comments "managed and derived packs" | | B (comments) | reword |
| same `:405-409` | `content_dto.write_pack_destinations(...)` | | K | |
| `Tests/scripts/collect_tests/collect_tests.py:355-375` | `get_skipped_pack_ids` (+ platform `excluded_original_pack_ids`) | test collection never installs AWS/Azure/GCP on platform | **B-COOC** | Opt2: managed only (AWS/Azure/GCP become installable on platform test machines) |
| same `:361-362`, `:796` | docstring/log "original pack of an excluded derived twin" | | B (text) | |
| `Tests/scripts/prepare_content_packs_for_testing.sh:125-160, 305-314, 491` | managed list from `pack_destinations.json` | | K | `:128/:130` "derived" wording = C. `:314` "legacy COOC resolution" message is stale (no such code in `override_managed_content.py` today) = C |

#### Managed content

| Location | Symbol | What it does | Class | Resulting behavior |
|---|---|---|---|---|
| `managed_content/aggregate_pack_deployments.py:268-276` | `resolve_source_pack_id` (derived -> `parent_pack_id` dir) | `AWSManaged` reads `Packs/AWS/deployment.json` | **B-COOC** | Opt1: keep. Opt2: identity (`pack_name`) |
| same `:337-343` | comment "cooc base packs routed as-is ... key is AWS not AWSManaged (O3)" | stale: the key is the twin id | C/B (comment) | |
| same `:435, :443` | `collect_delete_flags` via `resolve_source_pack_id` | | **B-COOC** | as above |
| same `:271-275`, `:567` | text | | B / C | |
| `managed_content/upload_managed_content.py:77-85` | `MANAGED_PAIRED_KEY`, `MANAGED_PAIRED_FILE_SUFFIXES`, `MANAGED_PAIRED_YML_LINE` | | **B-COOC** | delete when the SDK stops emitting `managedPaired` |
| same `:330` | `prepare_managed_metadata` docstring "SDK-written identity of a derived pack is left untouched" | | B (text) | |
| same `:352-433` | `_reset_managed_paired_*`, `clear_managed_paired_flags` (**adds** top-level `managedPaired: false` to `metadata.json` when missing) | sets `managedPaired=false` on COOC twins | **B-COOC** | Delete with the SDK key. If kept, it keeps **injecting** `managedPaired: false` into COOC twins (an output difference to decide on) |
| same `:471-479`, `:491` | `uses_exact_version_matching(natively_managed, feature)` | exact for non-natively-managed (twins) and `common` | **B-COOC** | Opt1: unchanged. Opt2: `feature in {common, cooc}` (keeps COOC exact). ConnectUS twins (if retired) no longer matter |
| same `:597`, `:1269` | `is_natively_managed(pack_id)` | | **B-COOC** | as above |
| same `:920-924` | reset for `excluded_derived_pack_ids` | | **B-COOC** | delete with the key |
| same `:1193-1225`, `:762-790`, `:274-300` | feature from `entry.source` / `metadata.source` | twin `source` = `derivedSource` (`cooc`) or `connectus` | K | input changes with D1 |
| `managed_content/create_common_managed_pack.py:456-468` | `build_destination_entry` with `"is_derived": False`, `"parent_pack_id": None` | mirrors SDK schema | **B** | drop the two keys when the SDK does (keep them while infra still requires `is_derived`) |
| same `:33`, `:187-191`, `:207-213` | `managedPaired` reset-if-present | | **B** | no-op once the SDK stops emitting it. Delete |
| same `:32`, `:148` | `MANAGED_SUFFIX` (`CommonManaged`) | | K | |
| `managed_content/feature_classification.py:15-24, 60-74` | `COOC_FEATURE_NAME`, `MANAGED_SUFFIX_FEATURES`, `UPLOAD_REVISION_TRACKED_FEATURES`, `feature_uses_managed_suffix` | | K | comment 22-23 "COOC derived packs" -> reword. Drop `connectus` only per Q-B |
| `managed_content/bigquery/upload_process.py:333-334` | comment | | K | |
| `managed_content/update_dev_bucket_deployments.py:35, 315-330` | `is_cooc` (never take delete from branch) | | K | |
| `managed_content/validate_override_managed_content.py:25, 30-40, 131-145` | `is_feature_without_content_repo_dir` (packs of `MANAGED_SUFFIX_FEATURES` are "demisto-sdk build artifacts"); "connectus packs have no 'source'" | twins have no content dir | **B** | COOC (opt1) and `common` keep it. `connectus` per Q-B |
| `managed_content/override_managed_content.py:902-903`, `:1130-1131` | comments: "connectus packs carry no 'source'", "a derived pack already arrives named `<X>Managed`" | | B (text) | |
| `managed_content/collect_undeployed_connectus_packs.py:617-621` | strip `Managed` for PR/MR resolution | bucket ids `<X>Managed` | K | needed while `<X>Managed` packs exist in the bucket |
| `managed_content/notify_bypass_triggerer.py:70, 566-568` | `DERIVED_PACK_SUFFIX = "Managed"`, `is_branch_pack` | maps `AWSManaged` back to folder `AWS` | **B-COOC** | keep the logic, rename the constant (`COOC_PACK_SUFFIX`) |
| `managed_content/preparing_bucket_and_bypassing.py:34-47` | docstring (COOC + zip-derived) | | B-COOC (text) | |
| same `:156-157` | `COOC_SOURCE`, `DERIVED_PACK_SUFFIX` ("demisto-sdk DERIVED_PACK_SUFFIX") | | **B-COOC** | rename the constant. The `<X>Managed` naming stays for COOC |
| same `:330-331` | `EditedPack.derived` | | **B-COOC** | Opt2: delete (always False) |
| same `:459-461` | **`is_cooc_pack`: `"cooc" in (metadata.get("derivedSource"), platform_source(metadata))`** | the only direct reader of `derivedSource` in infra (raw content `pack_metadata.json`) | **K / B-COOC** | Opt1: unchanged. Opt2: `platform_source(metadata) == "cooc"` (already supported) |
| same `:464-466` | `managed_pack_id` (`<folder>Managed`) | | K (COOC naming) | |
| same `:501-510` | COOC -> `EditedPack(pack_id=<folder>Managed, derived=not managed)` | | **B-COOC** | Opt2: always `derived=False` (managed path) |
| same `:565-575` | log + `prepare_input_file` excludes derived | | B-COOC | |
| same `:578-613` | **`dump_derived_pack` / `zip_derived`**: checks `sdk_pack_parser.ENABLE_SPLIT_PACKS`, `PackParser(path).derived_pack`, `Pack.from_orm(derived).dump(..., PLATFORM)` | direct SDK twin API | **B-COOC** (A under opt2) | Opt1: re-point to the narrowed SDK API. Opt2: delete |
| same `:810`, `:821-878` | `resolve_zip`, `rename_managed_cooc_zip`, `publish_as_managed` (id/name -> `<X>Managed`, `managed=True`, `clear_managed_paired_flags`), `finalize_managed_zip(s)` | the **managed** COOC path (whole pack, renamed) | K | it already implements the Opt2 delivery for the bypass |
| same `:2705-2709` | `zip-derived` sub-command | | **B-COOC** | as `zip_derived` |
| `Tests/creating_disposable_tenants/update_tenant_configmap.py:48` | `MANAGED_CONTENT_FEATURE_COOC_ENABLED: "true"` | tenant flag | K | |

### 4.3 Tests (derived-heavy, by `git grep -c`)

`upload_managed_content_test.py` (65), `preparing_bucket_and_bypassing_test.py` (63, incl. `ENABLE_SPLIT_PACKS` patching at 255/281 and `test_is_cooc_pack`
170-182), `upload_packs_managed_test.py` (59), `pack_destinations_test.py` (39), `aggregate_pack_deployments_test.py` (30),
`collect_tests_managed_test.py` (30), `create_common_managed_pack_test.py` (16), `create_artifacts_test.py` (10), `bigquery/tests/upload_process_test.py` (8),
`slack_message_builder_test.py` (7), `override_managed_content_test.py` (6), `search_and_install_managed_test.py` (6), `validate_managed_content_test.py` (4),
`collect_undeployed_connectus_packs_test.py` (4), `validate_override_managed_content_test.py` (3), `update_dev_bucket_deployments_test.py` (2),
`infrastructure_tests/test_collect_tests.py:2240-2241` (`is_derived=False, parent_pack_id=None`), and single hits in `override_managed_content_sub_revision_test.py`,
`search_and_install_packs_test.py`, `marketplace_constants_test.py`, `csp_adjudication_reporter_test.py` (C). Class: same as the code they cover (mostly B-COOC).

### 4.4 False positives (C)

`api_drift_monitoring/*` ("endpoint-derived"), `Tests/ai-triage/*` (`derived_struct_data`), `Tests/docker_files_build/*`, `Tests/scripts/csp_validation/*`,
`collect_viso_tenants_to_bigquery.py` (`DerivedField`), `pagerduty_oncall_helper.py`, `machines_daily_routine.py`, `failure_parser.py`,
`convert_test_playbook_result_to_jira_issues.py`, `Utils/sync_content_pr.py`, `rit_automations/rit_executor.py`, `split_packs_to_machines.py`, `.split(` calls in
`override_managed_content.py:1044-1045` / `validate_override_managed_content.py:339-340`, `trigger_cleanup_build_machines.sh:22,26`,
`marketplace_services.py:1825`, `bigquery/*` "derived" docstrings, `validate_pin_request.py:158,177`, binary `signContent` / `signDirectory`, `CHANGELOG.md` history lines (8, 47, 91, 184-185, 416).

---

## 5. COOC end-to-end and `derivedSource` usage (Q1)

### 5.1 What COOC is

- The acronym is **not expanded** anywhere in infra, content or the SDK (Q-E).
- **Members** (content repo HEAD): exactly `Packs/AWS`, `Packs/Azure`, `Packs/GCP`. Each has `"derivedSource": "cooc"`, `support: xsoar`, no `managed`, no `source`,
  and marketplaces `xsoar`, `marketplacev2`, `platform`. No content or content-private pack has `source`/`source:platform` = `cooc`.
- **History:**
  - Until content commit `419555c410a` (2026-10-07, "Prepare content for force update connectus (#45950)"), the three packs had `"source": "cooc", "managed": true`.
    Infra (`cf42a9dc6`) hard-coded `CONTENT_REPO_MANAGED_PACKS = {"Azure","AWS","GCP"}` and `MANAGED_PACK_ID_MAP` (AWS->AWSManaged, ...), and
    `update_metadata_for_managed_pack` renamed the **whole pack** at managed upload.
  - The same day, SDK 1.39.11 + infra MR !2008 replaced this with `derivedSource: "cooc"`. The packs stay regular marketplace packs, and the SDK twin
    `<X>Managed` carries **only the tightly coupled items** to managed content.
- Managed bucket feature: `cooc` (`feature_classification.COOC_FEATURE_NAME`). Tenant flag `MANAGED_CONTENT_FEATURE_COOC_ENABLED`.

### 5.2 Data flow (regular content-ci pipeline, platform)

```mermaid
flowchart TD
  A["content Packs/AWS/pack_metadata.json<br/>derivedSource: cooc"] --> B["SDK PackParser<br/>(ENABLE_SPLIT_PACKS=true from infra CI)"]
  B --> C["original AWS: regular pack<br/>derived_source='cooc' (pass-through)"]
  B --> D["twin AWSManaged: managed=True, is_derived=True,<br/>derived_from=AWS, source=resolve_derived_pack_source('cooc')='cooc',<br/>only tightly coupled items"]
  C --> E["graph update / marshal_graph"]
  D --> E
  E --> F["create_artifacts.py: content_packs (AWS) / content_packs_managed (AWSManaged)"]
  E --> G["ContentDTO.write_pack_destinations -> pack_destinations.json<br/>AWS: is_derived=false, managed=false, source=''<br/>AWSManaged: is_derived=true, parent_pack_id=AWS, managed=true, source=cooc"]
  G --> H["PackDestinationsMap: EXCLUDED_DERIVED_SOURCES={cooc}<br/>excluded_original={AWS}, excluded_derived={AWSManaged}"]
  H --> I["upload_packs / copy_and_upload (platform):<br/>AWS blocked from marketplace, protected in index, deps on AWS stripped"]
  H --> J["collect_tests (platform): AWS skipped"]
  H --> K["aggregate_pack_deployments: AWSManaged reads Packs/AWS/deployment.json, feature=cooc"]
  F --> L["upload_managed_content: AWSManaged -> managedcontent/cooc/AWSManaged/AWSManaged_x.y.z.zip<br/>deps cleared, managedPaired reset to false, exact-version match"]
```

On `xsoar` / `marketplacev2`, `AWS` uploads normally. `AWSManaged` is dropped (not a managed-content marketplace).

Bypass flow (`preparing_bucket_and_bypassing.py`):
- `collect` uses `is_cooc_pack(raw pack_metadata.json)`: `derivedSource == "cooc"` or platform source `cooc`.
- Non-managed COOC -> `zip-derived`, which calls the SDK `PackParser(path).derived_pack` and `Pack.from_orm(twin).dump(PLATFORM)`.
- Managed COOC -> `prepare-content` + `publish_as_managed` rename.

### 5.3 Exactly where `derivedSource` is read

| Reader | Reads | From |
|---|---|---|
| SDK `PackMetadataParser` -> `DerivedPackParser` -> `resolve_derived_pack_source` | `derivedSource` -> twin `source` | SDK code (twin-only) |
| infra `preparing_bucket_and_bypassing.is_cooc_pack:461` | `metadata.get("derivedSource")` | **raw** content `pack_metadata.json` (not SDK output) |
| infra main flow | **never** `derivedSource`. It reads `entry.source` of the **twin** entry in `pack_destinations.json` (`pack_destinations.py:58`) and `metadata.json` `source` of the twin (`upload_managed_content.py:293`) | SDK output, **twin only** |
| infra `marketplace_services.update_metadata` | copies all metadata fields (so `derivedSource: "cooc"` reaches the AWS index entry) | pass-through, not interpreted |

### 5.4 Q1 answer (definitive)

**COOC uses `derivedSource` as the source of the generated twin (option b), not as a pass-through value.**

Evidence:
1. `pack_destinations.py:13-18,57-60`: COOC is recognized only as "a **derived** entry whose `source` is `cooc`". The original `AWS` "carries no source".
2. `create_artifacts.py:48-50`, `upload_managed_content.py:920-924`, `aggregate_pack_deployments.py:268-276`: the published COOC artifact is the twin.
3. `preparing_bucket_and_bypassing.py:578-600`: it explicitly fails when `ENABLE_SPLIT_PACKS` is off or when `PackParser(...).derived_pack is None`.
4. `.gitlab-ci.variables.yml:72` / `gitlab-ci.preparing-bucket-and-bypassing.yml:84-85`: "demisto-sdk generates the derived `<pack>Managed` twin of the COOC packs only with it".
5. `feature_classification.py:22-24`, `upload_process.py:333-334`: "COOC derived packs are uploaded on exact version".

The `metadata.json` pass-through is harmless and is **not** consumed by infra. Whether some external consumer (server/marketplace UI) reads it is unknown (Q-D).

**Consequence:** "remove the derived packs concept" and "keep COOC exactly as today" conflict. Today's COOC artifact **is** a derived pack
(a subset of `AWS` holding only its tightly coupled items, named `AWSManaged`, `source: cooc`, `managed: true`).

### 5.5 What "COOC exactly as today" requires from the SDK (minimum surface)

To keep COOC byte-for-byte, the SDK must still produce, for each pack with `derivedSource` set:
- a pack `<Id>Managed`, name `"<Name> Managed"`, `managed=True`, `source=<derivedSource>`, `internal` copied, no pack dependencies, only tightly coupled items
  (`TIGHTLY_COUPLED_TYPES` minus deprecated minus `excludefromtightlycoupled`), dumped for platform;
- in `pack_destinations.json`, an entry with the twin's id, `destination: MANAGED_CONTENT`, `artifact_path=<managed_dir>/<Id>Managed`, `source=<derivedSource>`,
  and a link to the original (today `is_derived` + `parent_pack_id`);
- the original pack staying a regular pack (and being blocked from the platform marketplace by infra).

Pieces infra does **not** need for this: generic eligibility for every xsoar pack, `DEFAULT_DERIVED_PACK_SOURCE="connectus"`, `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE`,
the `ENABLE_SPLIT_PACKS` flag itself, `managedPaired` / `exclusivelyManagedPaired` (infra only resets `managedPaired` to false),
`get_derived_pack_mapping`, PA136 and MC102.

### 5.6 Decision D1 (blocking)

| Option | SDK | content | infra | Keeps COOC "exactly"? |
|---|---|---|---|---|
| **Opt1: COOC-only twin** | Keep a narrowed twin generator: trigger = `derivedSource` present (no flag, no generic eligibility, no `connectus` default). Keep the `pack_destinations.json` link fields | none | Merge the CIAC-19206 idea (ignore non-`cooc` derived entries), then remove `ENABLE_SPLIT_PACKS`. Keep the B-COOC code | **yes** |
| **Opt2: COOC as a whole managed pack** | Remove twins completely. Keep the `derivedSource` pass-through (or drop it) | `AWS`/`Azure`/`GCP`: `managed:platform: true` + `source:platform: cooc` (plain `managed: false` default) | Re-introduce a rename to `<X>Managed` in the main upload (the bypass already has `publish_as_managed`). Rewrite the exclusion: platform skips managed `cooc` packs by `managed`. Exact-version by feature | **no**: the platform artifact would contain the **whole** pack (all items), and the `AWS` id/index entry on platform changes |
| Opt3: drop COOC managed delivery | Remove twins | Remove `derivedSource` | Remove the COOC code | no |

---

## 6. `managed: true` packs and the regular marketplace flow

### 6.1 Fully `managed: true` packs (content-private: agentix 316, email-security 8, silent-playbooks 2, autonomous 1; plus the synthetic `CommonManaged`)

- `pack_metadata.json` `managed`/`source` (or `:platform`) -> SDK `Pack.destination = MANAGED_CONTENT` -> `create_artifacts` puts them in `content_packs_managed`
  -> `pack_destinations.json` entry with `is_derived: false`, `parent_pack_id: null`.
- `PackDestinationsMap`: `managed_content_pack_ids()` / `is_natively_managed() == True` -> major.minor version matching (exact for `common`).
- They are blocked from the platform marketplace and skipped in install/collect. The managed upload goes under `managedcontent/<source>/<Id>/`.

Where they touch derived code:
- `_is_managed_content_pack` (`or is_derived` is redundant);
- `is_natively_managed` (`not is_derived`, always true for them);
- `required raw["is_derived"]` (always `false` for them);
- `create_common_managed_pack.build_destination_entry`.

**None of their behavior depends on twins.** After the removal they behave identically, provided `is_derived` parsing becomes optional and
`is_natively_managed` becomes `managed`.

### 6.2 Regular marketplace packs

- `content_packs.zip` -> `upload_packs.py` / `copy_and_upload_packs.py` -> marketplace bucket + index. They are affected by derived code only through:
  - (a) the COOC originals block/protect/strip-deps on platform (B-COOC);
  - (b) the SDK `metadata.json`, which while `ENABLE_SPLIT_PACKS=true` carries `managedPaired` / `exclusivelyManagedPaired` (pack + `contentItems`) for eligible
    xsoar packs. `update_metadata` copies these into the index metadata (R6);
  - (c) the graph: twin nodes and the second `IN_PACK` edges exist in the CI graph. The SDK isolation keeps them out of the regular `DEPENDS_ON`.
- Removal effect on a non-COOC regular pack: none, except that `managedPaired` / `exclusivelyManagedPaired` disappear from its `metadata.json` (and index) on all marketplaces.

### 6.3 ConnectUS twins (non-COOC derived packs). This is not in the three keep-lists

- With `ENABLE_SPLIT_PACKS=true` and no `DERIVED_PACK_SOURCE` in the repo, every eligible xsoar pack gets `<X>Managed` with `source: connectus`, `internal: true`.
  A rough local estimate with a simplified eligibility check gives **about 530** content packs (exact number: run the SDK).
- `upload_managed_content.main` uploads **all** `MANAGED_CONTENT` entries on platform (`managed_pack_ids_for_marketplace`). So, per code path, these twins are published
  under `managedcontent/connectus/<X>Managed/`, with BigQuery rollouts and `deployment.json` entries (tests use `ZoomManaged` and `AHAManaged`).
  `override_managed_content.py:903`: "connectus packs carry no 'source'". `validate_override_managed_content.py:30-40`: "demisto-sdk build artifacts".
- Removing twin generation **stops publishing ConnectUS** (and COOC). This is outside the three keep-lists, so it is presumably intended, but it needs
  explicit confirmation and a bucket/BigQuery/tenant retirement plan (Q-B, R3).

---

## 7. Cross-repo contracts and ordering

| # | SDK contract | Infra consumer (HEAD) | Breaks how, if the SDK removes it first | Order |
|---|---|---|---|---|
| C1 | Env `ENABLE_SPLIT_PACKS` (read at import, `content_graph/common.py:486`) | `.gitlab-ci.variables.yml:72`, `preparing-bucket...yml:85` | Silently ignored. **Twins disappear**: COOC and ConnectUS stop being published, and AWS/Azure/GCP are uploaded to the platform marketplace | Decide D1 first. Remove the infra variable **after** the SDK no longer needs it |
| C2 | Module attribute `parsers.pack.ENABLE_SPLIT_PACKS` | `preparing_bucket_and_bypassing.py:589` | `AttributeError` | infra **first** (or together, under Opt1 with the new API) |
| C3 | `PackParser.derived_pack`, `Pack.from_orm(DerivedPackParser)` + `Pack.dump` | `preparing_bucket_and_bypassing.py:591-597` | `AttributeError` | infra **first** |
| C4 | `Pack.is_derived` (pydantic field) | `create_artifacts.py:50` | `AttributeError` | infra **first** (change to `bool(pack.managed)`, equivalent today) |
| C5 | `pack_destinations.json` key `is_derived` | `pack_destinations.py:108` (`raw["is_derived"]`), `create_common_managed_pack.py:464` | `KeyError` in every consumer (upload, collect, aggregate, managed upload, install) | infra **first** (`raw.get("is_derived", False)`) |
| C6 | `pack_destinations.json` `parent_pack_id`, `content_items` | `pack_destinations.py:109,112` (`.get`) | tolerant | none (cleanup after) |
| C7 | `pack_destinations.json` `source`, `managed`, `destination`, `artifact_path`, `source_path`, `current_version`, `pack_id`, `pack_name` | everywhere | n/a (keep) | keep |
| C8 | Twin `source` = `derivedSource` (`cooc`) | `EXCLUDED_DERIVED_SOURCES`, feature `cooc` | COOC exclusion and upload stop | D1 |
| C9 | Twin naming `<Id>Managed` / `"<Name> Managed"` (`DERIVED_PACK_SUFFIX`) | `preparing_bucket_and_bypassing.py:157,466,840`, `notify_bypass_triggerer.py:70,568`, `collect_undeployed_connectus_packs.py:621`, bucket layout | naming drift | keep the naming for COOC (both options) |
| C10 | `metadata.json` `managedPaired` (pack + items) | `upload_managed_content.clear_managed_paired_flags` (also **adds** `false`), `create_common_managed_pack._reset_managed_paired` | tolerant (resets only existing keys; adds top-level `false`) | after (cleanup). Decide whether COOC twins keep `managedPaired: false` |
| C11 | `metadata.json` `exclusivelyManagedPaired` | none in infra (index pass-through only) | none in infra | external consumers (Q-D) |
| C12 | `ContentDTO.write_pack_destinations(output_path, artifacts_dir, managed_artifacts_dir)` | `create_artifacts.py:405` | n/a (keep signature) | keep |
| C13 | `ContentDTO.get_derived_pack_mapping` | none | none | SDK alone |
| C14 | `ContentType.is_tightly_coupled` / `TIGHTLY_COUPLED_TYPES` | none since `84609ee029` | none | SDK alone (but Opt1 still needs it internally) |
| C15 | Graph: twin nodes, `is_derived` / `derived_from` props, second `IN_PACK` | `marshal_graph` in `create_artifacts`; cached graph zips imported with `graph update -i` (`.gitlab-ci.global.yml:1518`, `.gitlab-ci.bucket-upload.yml:904`) | stale twin nodes in imported graphs | force a full graph rebuild on the SDK bump (R5) |
| C16 | Env `DERIVED_PACK_SOURCE`, `DERIVED_PACKS_EXCLUDE` | not in repo (maybe in GitLab project variables) | n/a | verify (Q-C) |
| C17 | Content key `excludefromtightlycoupled` | not infra. **21 content integration ymls** use it (e.g. `Core`, `rasterize`, `WildFireReports`, `AkamaiProlexic`; none in AWS/Azure/GCP) | SDK schema rejection if removed | content first, or the SDK keeps accept-and-strip |

**Required ordering:**

1. **D1 decision** (COOC model) and **Q-B** (retire ConnectUS twins).
2. **Infra phase 1 (backward-compatible, no SDK change):**
   - C4 `bool(pack.managed)`;
   - C5 `raw.get("is_derived", False)`;
   - guard C2/C3 (Opt1: switch to the new COOC API once it exists; Opt2: replace `zip-derived` with the managed path);
   - Opt1: also merge the CIAC-19206 "ignore non-cooc derived" logic, so that ConnectUS twins stop being uploaded while the flag is still on.
   This must land **before** the SDK change reaches SDK `master`, because nightly installs SDK `master`.
3. **Content (Opt2 only):** switch AWS/Azure/GCP metadata. This must land together with infra phase 2 (and the SDK twin removal), or COOC delivery breaks in between.
   Also handle `excludefromtightlycoupled` (C17).
4. **SDK change**, then release `1.39.x`.
5. **Infra phase 2:** bump the `demisto-sdk` pin (`pyproject.toml` + `poetry.lock`; content `pyproject.toml` for GitHub Actions), delete `ENABLE_SPLIT_PACKS`, delete A items
   (`get_parent_pack_id`, `is_derived_pack`, `derived_pack_ids`), and simplify B items. Force a graph rebuild.
6. **Bucket/BigQuery/tenant cleanup** for the retired twins (R3).

---

## 8. SDK version pinning in infra

- `infra/pyproject.toml:51` `demisto-sdk = "1.39.16"`; `infra/poetry.lock:1163-1164` `version = "1.39.16"`. CI runs `poetry lock --check` (`.gitlab-ci.global.yml` `.install_venv`).
- `.install_venv` installs from the lock, **except** when `DEMISTO_SDK_NIGHTLY == "true"` or `OVERRIDE_SDK_REF == "true"`. In those cases it runs
  `pip3 install git+https://github.com/demisto/demisto-sdk@${SDK_REF}` (`SDK_REF: "master"` by default, `.gitlab-ci.variables.yml:68-69`).
  **SDK `master` therefore reaches infra nightly builds immediately**, so infra must be tolerant before the SDK PR merges.
- The content repo pins separately: `content/pyproject.toml:28` `demisto-sdk = "1.39.16"`, with the note "Only affects GitHub Actions. To control the SDK version elsewhere,
  modify the infra repo's pyproject file".
- Bumps arrive through `update_infra_with_demisto_sdk_<ver>` MRs (squash + merge commit, like the commits analyzed here). Note that 1.39.12 was bumped and then **reverted**
  (`8fb100408` -> `7903cbe29`), so a revert path exists.

---

## 9. Risks

- **R1: COOC breakage (critical).** If SDK twin generation is removed without D1 being implemented, the following happen at once:
  - `AWSManaged` / `AzureManaged` / `GCPManaged` are no longer produced or updated;
  - `excluded_original_pack_ids` becomes empty, so `AWS` / `Azure` / `GCP` are **uploaded to the platform marketplace bucket and index**, their dependencies are no longer stripped,
    and they become collectible/installable on platform test machines;
  - the bypass fails (`BypassError` / `AttributeError`).
- **R2: Hard crashes from attribute/key removal:** C2, C3, C4, C5. Nightly (SDK `master`) is the first to break.
- **R3: Already-published twins.**
  - Bucket: `managedcontent/cooc/<X>Managed/*` (COOC), and per code path `managedcontent/connectus/<X>Managed/*` (about 530 twins), plus `deployment.json` entries,
    BigQuery `pack_rollouts` / `pack_groups_rollout` rows, pinned deployments and dashboard reports.
  - Tenants that installed them keep the installed versions. Nothing uninstalls them unless `deployment.json` `delete: true` is set for each pack.
  - `update_dev_bucket_deployments` never takes delete from the branch for `cooc`.
- **R4: Platform index for COOC originals (Opt2).** `packs_protected_from_deletion` currently keeps AWS/Azure/GCP in the platform index while they are not uploaded.
  If they become managed on platform, the index cleanup must keep excluding them, or the change must be intentional.
- **R5: Stale graphs.** Bucket-cached graph zips (`content_graph/<mp>.zip`) imported with `graph update -i` contain twin nodes, `is_derived` / `derived_from` and the second
  `IN_PACK` edges. A new SDK without `DerivedPackParser` may keep these nodes during an incremental update, and `is_managed` alone isolates them differently
  (SDK risk R4). Force a full rebuild.
- **R6: Marketplace index metadata change.** With the flag on, the SDK emits `managedPaired` / `exclusivelyManagedPaired` into regular packs' `metadata.json`.
  `update_metadata` copies non-RN fields into the index. Removing them changes what servers see. Verify in the bucket and with consumers (Q-D).
- **R7: Schema mirror drift.** `create_common_managed_pack.build_destination_entry` hand-writes SDK keys (`is_derived`, `parent_pack_id`). It must follow the SDK schema change.
- **R8: `managedPaired: false` injection.** `clear_managed_paired_flags(add_if_missing=True)` adds the key to COOC twins even when the SDK no longer emits it.
  Under Opt1 that keeps an output key that the SDK side considers removed.
- **R9: Content `excludefromtightlycoupled`** (21 files). Under Opt1 it is still meaningful (it shapes the COOC twins only if those packs use it; today none of AWS/Azure/GCP do).
- **R10: Version skew** between infra (lock), content GitHub Actions (own pin) and nightly (SDK `master`).
- **R11: Hidden CI variables.** `ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE` or `DERIVED_PACKS_EXCLUDE` may also be set as GitLab project/group/schedule variables, which overrides the repo.
- **R12: Unmerged CIAC-19206 branch.** It overlaps with phase 1. Merging it later on top of phase 1 will conflict.

---

## 10. Open questions

1. **Q-A / D1: COOC model after the removal.**
   - Opt1 (COOC-only twin in the SDK, triggered by `derivedSource`) is the only option that keeps COOC exactly as today.
   - Opt2 (whole pack `managed:platform` + `source:platform: cooc` + rename) changes the platform artifact content and the `AWS` platform index entry.
   Which one?
2. **Q-B: ConnectUS twins.** Are the `connectus` `<X>Managed` twins in production? Should they be retired (stop uploading, set `delete: true` in `deployment.json`, clean BigQuery and the bucket)?
   Is CIAC-19206 the agreed direction?
3. **Q-C:** Are `ENABLE_SPLIT_PACKS`, `DERIVED_PACK_SOURCE` or `DERIVED_PACKS_EXCLUDE` set in GitLab project/group/schedule CI variables (not visible in the repo)?
4. **Q-D:** Does any consumer (server, marketplace UI, tenant sync) read `managedPaired`, `exclusivelyManagedPaired` or `derivedSource` from the bucket `metadata.json` / index?
5. **Q-E:** What does "COOC" stand for, and who owns it (for sign-off on D1)?
6. **Q-F:** Should COOC twins keep the `managedPaired: false` key that infra injects, or should it go too?
7. **Q-G:** `excludefromtightlycoupled` in 21 content ymls: remove them from content, or have the SDK keep accept-and-strip (SDK Q3)?
8. **Q-H:** Should the `pack_destinations.json` link fields (`is_derived` / `parent_pack_id`) be renamed for Opt1 (e.g. `cooc_parent_pack_id`), or kept as is for compatibility?
