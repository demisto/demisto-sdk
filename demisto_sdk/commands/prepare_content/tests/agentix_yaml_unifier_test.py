from pathlib import Path

import pytest

from demisto_sdk.commands.common.constants import (
    AGENTIX_USE_CASE_FILE_SUFFIX,
)
from demisto_sdk.commands.prepare_content.agentix_yaml_unifier import (
    AGENTIX_USE_CASE_SUB_TYPE,
    AgentixYamlUnifier,
)

ITEM = {
    "commonfields": {"id": "rmm", "version": -1},
    "name": "rmm",
    "description": "Find RMM tools.",
    "sub_type": "huntplan",
    "fromversion": "8.15.0",
    "supportedModules": ["agentix", "xsiam"],
    "marketplaces": ["platform"],
}

BODY_TEXT = (
    "name: rmm\n"
    "origin: blog\n"
    "default_lookback_days: 7\n"
    "tags:\n  - rmm\n"
    "source_url: https://example.com/post\n"
    "objective: |-\n  Line one.\n\n  Line two ↔ three.\n"
    "threat_summary: |-\n  Summary.\n"
    "in_scope: |-\n  - **AnyDesk**\n"
    "indicators:\n  - type: sha256\n    value: abc\n"
    "sub_hypotheses_note: Run each one.\n"
    "sub_hypotheses:\n  - id: a\n    title: A\n"
    "investigation: Ask.\n"
    "baselining: Compare.\n"
    "source_and_coverage: Coverage.\n"
)


def _main_file(tmp_path: Path, side_file_text: str = "") -> Path:
    """Creates <tmp>/Rmm/Rmm.yml and, when text is given, <tmp>/Rmm/Rmm_huntplan.yml."""
    package_path = tmp_path / "Rmm"
    package_path.mkdir()
    if side_file_text:
        (package_path / f"Rmm{AGENTIX_USE_CASE_FILE_SUFFIX}").write_text(
            side_file_text, encoding="utf-8"
        )
    return package_path / "Rmm.yml"


def test_sub_type_is_huntplan():
    """
    Given: the AgentixUseCase sub type constant.
    Then: it is ``huntplan``.
    """
    assert AGENTIX_USE_CASE_SUB_TYPE == "huntplan"


def test_unify_agentix_use_case_body_without_id_flattens_in_key_order(
    tmp_path: Path,
):
    """
    Given: an item dict (commonfields, item keys) and a ``<Name>_huntplan.yml`` body
           without ``id``, with optional keys (source_url, threat_summary, indicators,
           source_and_coverage).
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: one flat mapping in the documented key order: head keys, other item keys, then the body
          keys in body order without the body name; ``id`` comes from ``commonfields.id``; no
          ``commonfields`` or ``content``.
    """
    assert "\nid:" not in f"\n{BODY_TEXT}"
    main_file = _main_file(tmp_path, BODY_TEXT)

    unified = AgentixYamlUnifier.unify_agentix_use_case(main_file, ITEM)

    assert list(unified) == [
        "id",
        "version",
        "name",
        "description",
        "sub_type",
        "fromversion",
        "supportedModules",
        "marketplaces",
        "origin",
        "default_lookback_days",
        "tags",
        "source_url",
        "objective",
        "threat_summary",
        "in_scope",
        "indicators",
        "sub_hypotheses_note",
        "sub_hypotheses",
        "investigation",
        "baselining",
        "source_and_coverage",
    ]
    assert "commonfields" not in unified
    assert "content" not in unified
    assert unified["id"] == "rmm"
    assert unified["version"] == -1
    assert unified["name"] == "rmm"
    assert unified["sub_type"] == "huntplan"


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(ITEM, id="item with commonfields.id"),
        pytest.param(
            {k: v for k, v in ITEM.items() if k != "commonfields"},
            id="item without any id",
        ),
    ],
)
def test_unify_agentix_use_case_body_id_raises(tmp_path: Path, data: dict):
    """
    Given: a ``<Name>_huntplan.yml`` body that defines ``id``, with an item that sets
           ``commonfields.id`` or sets no id at all.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: a ValueError naming the body file is raised: the body must not define ``id``, because
          the use case id comes from ``commonfields.id``.
    """
    main_file = _main_file(tmp_path, f"id: some-id\n{BODY_TEXT}")
    side_file = main_file.parent / f"Rmm{AGENTIX_USE_CASE_FILE_SUFFIX}"

    with pytest.raises(ValueError) as error:
        AgentixYamlUnifier.unify_agentix_use_case(main_file, data)

    assert str(side_file) in str(error.value)
    assert "must not define 'id'" in str(error.value)
    assert "commonfields.id" in str(error.value)


def test_unify_agentix_use_case_keeps_body_values(tmp_path: Path):
    """
    Given: a body with a block scalar (non-ASCII), lists and nested maps.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: each body value (minus ``name``) is equal to the parsed source, and the input
          dict is not mutated.
    """
    main_file = _main_file(tmp_path, BODY_TEXT)
    data = {**ITEM, "commonfields": dict(ITEM["commonfields"])}

    unified = AgentixYamlUnifier.unify_agentix_use_case(main_file, data)

    assert unified["objective"] == "Line one.\n\nLine two ↔ three."
    assert unified["indicators"] == [{"type": "sha256", "value": "abc"}]
    assert unified["sub_hypotheses"] == [{"id": "a", "title": "A"}]
    assert unified["tags"] == ["rmm"]
    assert unified["source_and_coverage"] == "Coverage."
    assert data == ITEM


def test_unify_agentix_use_case_sets_sub_type_when_missing(tmp_path: Path):
    """
    Given: an item dict without ``sub_type``.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: ``sub_type: huntplan`` is added right after ``description``.
    """
    main_file = _main_file(tmp_path, "name: rmm\norigin: ootb\n")
    data = {k: v for k, v in ITEM.items() if k != "sub_type"}

    unified = AgentixYamlUnifier.unify_agentix_use_case(main_file, data)

    assert unified["sub_type"] == "huntplan"
    assert list(unified)[:6] == [
        "id",
        "version",
        "name",
        "description",
        "sub_type",
        "fromversion",
    ]


@pytest.mark.parametrize(
    "sub_type",
    [
        pytest.param("threathunt", id="legacy threathunt"),
        pytest.param("other", id="unknown string"),
        pytest.param("HuntPlan", id="wrong case"),
        pytest.param(["huntplan"], id="list"),
    ],
)
def test_unify_agentix_use_case_other_sub_type_raises(tmp_path: Path, sub_type):
    """
    Given: an item dict with a ``sub_type`` other than ``huntplan`` (incl. the legacy
           ``threathunt``).
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: a ValueError is raised instead of overwriting it.
    """
    main_file = _main_file(tmp_path, "name: rmm\n")

    with pytest.raises(ValueError, match="sub_type"):
        AgentixYamlUnifier.unify_agentix_use_case(
            main_file, {**ITEM, "sub_type": sub_type}
        )


def test_unify_agentix_use_case_keeps_huntplan_sub_type(tmp_path: Path):
    """
    Given: an item dict with ``sub_type: huntplan``.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: ``sub_type`` stays ``huntplan``.
    """
    main_file = _main_file(tmp_path, "name: rmm\n")

    unified = AgentixYamlUnifier.unify_agentix_use_case(
        main_file, {**ITEM, "sub_type": "huntplan"}
    )

    assert unified["sub_type"] == "huntplan"


def test_unify_agentix_use_case_keeps_toversion_and_internal_in_item_order(
    tmp_path: Path,
):
    """
    Given: an item dict with ``toversion`` and ``internal`` placed before ``fromversion``.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: they follow the head keys in their item order, before the body keys.
    """
    main_file = _main_file(tmp_path, "name: rmm\norigin: ootb\n")
    data = {
        "commonfields": {"id": "rmm", "version": -1},
        "name": "rmm",
        "description": "d",
        "internal": True,
        "toversion": "9.0.0",
        "fromversion": "8.15.0",
    }

    unified = AgentixYamlUnifier.unify_agentix_use_case(main_file, data)

    assert list(unified) == [
        "id",
        "version",
        "name",
        "description",
        "sub_type",
        "fromversion",
        "internal",
        "toversion",
        "origin",
    ]


@pytest.mark.parametrize(
    "body_key", ["description", "tags", "fromversion", "sub_type", "version"]
)
def test_unify_agentix_use_case_key_collision_raises(tmp_path: Path, body_key: str):
    """
    Given: a body that sets a key the item also sets (other than the dropped ``name``).
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: a ValueError naming the key is raised, never a silent overwrite.
    """
    main_file = _main_file(tmp_path, f"name: rmm\n{body_key}: from-body\n")
    data = {**ITEM, "tags": ["item-tag"]}

    with pytest.raises(ValueError, match=f"key\\(s\\) {body_key} are set both"):
        AgentixYamlUnifier.unify_agentix_use_case(main_file, data)


def test_unify_agentix_use_case_id_in_root_and_commonfields_raises(
    tmp_path: Path,
):
    """
    Given: an item dict with ``id`` both in ``commonfields`` and at the root.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: a ValueError is raised.
    """
    main_file = _main_file(tmp_path, "name: rmm\n")

    with pytest.raises(ValueError, match="'id' is set both"):
        AgentixYamlUnifier.unify_agentix_use_case(main_file, {**ITEM, "id": "x"})


def test_unify_agentix_use_case_name_mismatch_warns_and_keeps_item_name(
    tmp_path: Path, mocker
):
    """
    Given: a body ``name`` that matches neither the item id nor the item name.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: a warning is logged, the item ``name`` is kept and the body ``name`` is dropped.
    """
    from demisto_sdk.commands.prepare_content import agentix_yaml_unifier

    warning = mocker.patch.object(agentix_yaml_unifier.logger, "warning")
    main_file = _main_file(tmp_path, "name: other\norigin: ootb\n")

    unified = AgentixYamlUnifier.unify_agentix_use_case(main_file, ITEM)

    assert unified["name"] == "rmm"
    assert "matches neither" in warning.call_args.args[0]


@pytest.mark.parametrize(
    "side_file_text",
    [
        pytest.param("", id="missing side file"),
        pytest.param("# only a comment\n", id="empty side file"),
        pytest.param("   \n", id="whitespace-only side file"),
    ],
)
def test_unify_agentix_use_case_without_body_returns_flat_item(
    tmp_path: Path, side_file_text: str
):
    """
    Given: a missing or empty ``<Name>_huntplan.yml``.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: the flat item alone is returned (warn and continue), without ``content`` or ``commonfields``.
    """
    main_file = _main_file(tmp_path, side_file_text)

    unified = AgentixYamlUnifier.unify_agentix_use_case(main_file, ITEM)

    assert list(unified) == [
        "id",
        "version",
        "name",
        "description",
        "sub_type",
        "fromversion",
        "supportedModules",
        "marketplaces",
    ]


@pytest.mark.parametrize(
    "side_file_text, reason",
    [
        pytest.param("objective: [unclosed\n", "not valid YAML", id="invalid YAML"),
        pytest.param("name: a\nname: b\n", "not valid YAML", id="duplicate keys"),
        pytest.param("- a\n- b\n", "must be a mapping", id="top-level list"),
        pytest.param("just a string\n", "must be a mapping", id="top-level scalar"),
        pytest.param("42\n", "must be a mapping", id="top-level number"),
    ],
)
def test_unify_agentix_use_case_broken_side_file_raises(
    tmp_path: Path, side_file_text: str, reason: str
):
    """
    Given: a ``<Name>_huntplan.yml`` that fails to parse, has duplicate keys, or whose
           top-level value is not a mapping.
    When: calling AgentixYamlUnifier.unify_agentix_use_case.
    Then: a ValueError naming the side file path and the reason is raised.
    """
    main_file = _main_file(tmp_path, side_file_text)
    side_file = main_file.parent / f"Rmm{AGENTIX_USE_CASE_FILE_SUFFIX}"

    with pytest.raises(ValueError) as error:
        AgentixYamlUnifier.unify_agentix_use_case(main_file, {"name": "RMM"})

    assert str(side_file) in str(error.value)
    assert reason in str(error.value)


def test_unify_inserts_parsed_side_file_into_target_field(tmp_path: Path):
    """
    Given: a YAML side file.
    When: calling the base AgentixYamlUnifier.unify with a target field.
    Then: the parsed side file is set under the target field (base behaviour is unchanged).
    """
    unified = AgentixYamlUnifier.unify(
        _main_file(tmp_path, "name: rmm\n"),
        {"a": 1},
        target_field="body",
        file_suffix=AGENTIX_USE_CASE_FILE_SUFFIX,
    )

    assert unified == {"a": 1, "body": {"name": "rmm"}}


def test_unify_without_target_field_raises(tmp_path: Path):
    """
    Given: a valid item path.
    When: calling AgentixYamlUnifier.unify without target_field.
    Then: a ValueError is raised, like AgentixMarkdownUnifier.
    """
    with pytest.raises(ValueError, match="target_field"):
        AgentixYamlUnifier.unify(
            _main_file(tmp_path, "name: rmm\n"),
            {},
            file_suffix=AGENTIX_USE_CASE_FILE_SUFFIX,
        )
