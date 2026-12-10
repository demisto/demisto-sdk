from pathlib import Path

import pytest

from demisto_sdk.commands.common.constants import (
    AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX,
)
from demisto_sdk.commands.prepare_content.agentix_yaml_unifier import (
    AGENTIX_THREAT_HUNT_USE_CASE_TARGET_FIELD,
    AgentixYamlUnifier,
)


def _main_file(tmp_path: Path, side_file_text: str = "") -> Path:
    """Creates <tmp>/Rmm/Rmm.yml and, when text is given, <tmp>/Rmm/Rmm_threathuntusecase.yml."""
    package_path = tmp_path / "Rmm"
    package_path.mkdir()
    if side_file_text:
        (package_path / f"Rmm{AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX}").write_text(
            side_file_text, encoding="utf-8"
        )
    return package_path / "Rmm.yml"


def test_target_field_is_content():
    """
    Given: the AgentixThreatHuntUseCase unify target field.
    Then: it is ``content``.
    """
    assert AGENTIX_THREAT_HUNT_USE_CASE_TARGET_FIELD == "content"


def test_unify_threat_hunt_use_case_inlines_parsed_side_file(tmp_path: Path):
    """
    Given: an item folder with a ``<Name>_threathuntusecase.yml`` side file (block scalar, list, nested map).
    When: calling AgentixYamlUnifier.unify_threat_hunt_use_case.
    Then: ``content`` holds the parsed YAML (not the raw text), and the input dict is not mutated.
    """
    main_file = _main_file(
        tmp_path,
        "name: rmm\n"
        "default_lookback_days: 7\n"
        "tags:\n  - rmm\n"
        "objective: |-\n  Line one.\n\n  Line two ↔ three.\n"
        "sub_hypotheses:\n  - id: a\n    title: A\n",
    )
    data = {"commonfields": {"id": "rmm", "version": -1}, "name": "RMM"}

    unified = AgentixYamlUnifier.unify_threat_hunt_use_case(main_file, data)

    assert unified["content"] == {
        "name": "rmm",
        "default_lookback_days": 7,
        "tags": ["rmm"],
        "objective": "Line one.\n\nLine two ↔ three.",
        "sub_hypotheses": [{"id": "a", "title": "A"}],
    }
    assert unified["name"] == "RMM"
    assert "content" not in data


def test_unify_threat_hunt_use_case_keeps_sub_type(tmp_path: Path):
    """
    Given: an item dict with ``sub_type: threathunt`` and a ``<Name>_threathuntusecase.yml`` side file.
    When: calling AgentixYamlUnifier.unify_threat_hunt_use_case.
    Then: ``sub_type`` is passed through unchanged next to the inlined ``content``.
    """
    main_file = _main_file(tmp_path, "name: rmm\n")
    data = {
        "commonfields": {"id": "rmm", "version": -1},
        "name": "RMM",
        "sub_type": "threathunt",
    }

    unified = AgentixYamlUnifier.unify_threat_hunt_use_case(main_file, data)

    assert unified["sub_type"] == "threathunt"
    assert unified["content"] == {"name": "rmm"}


@pytest.mark.parametrize(
    "side_file_text",
    [
        pytest.param("", id="missing side file"),
        pytest.param("# only a comment\n", id="empty side file"),
        pytest.param("   \n", id="whitespace-only side file"),
    ],
)
def test_unify_threat_hunt_use_case_leaves_content_unset(
    tmp_path: Path, side_file_text: str
):
    """
    Given: a missing or empty ``<Name>_threathuntusecase.yml``.
    When: calling AgentixYamlUnifier.unify_threat_hunt_use_case.
    Then: the data is returned unchanged, without ``content`` (warn and continue).
    """
    main_file = _main_file(tmp_path, side_file_text)
    data = {"name": "RMM"}

    assert AgentixYamlUnifier.unify_threat_hunt_use_case(main_file, data) == data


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
def test_unify_threat_hunt_use_case_broken_side_file_raises(
    tmp_path: Path, side_file_text: str, reason: str
):
    """
    Given: a ``<Name>_threathuntusecase.yml`` that fails to parse, has duplicate keys, or whose
           top-level value is not a mapping.
    When: calling AgentixYamlUnifier.unify_threat_hunt_use_case.
    Then: a ValueError naming the side file path and the reason is raised.
    """
    main_file = _main_file(tmp_path, side_file_text)
    side_file = main_file.parent / f"Rmm{AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX}"

    with pytest.raises(ValueError) as error:
        AgentixYamlUnifier.unify_threat_hunt_use_case(main_file, {"name": "RMM"})

    assert str(side_file) in str(error.value)
    assert reason in str(error.value)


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
            file_suffix=AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX,
        )
