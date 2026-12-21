from pathlib import Path
from types import SimpleNamespace

import pytest

from demisto_sdk.commands.common.constants import GitStatuses, MarketplaceVersions
from demisto_sdk.commands.common.regional_rules import RegionalRules
from demisto_sdk.commands.content_graph.objects.agentix_flow import AgentixFlow
from demisto_sdk.commands.content_graph.parsers.agentix_flow import (
    AgentixFlowParser,
)
from demisto_sdk.commands.validate.tests.test_tools import create_playbook_object
from demisto_sdk.commands.validate.tools import (
    collect_all_inputs_from_inputs_section,
    collect_all_inputs_in_use,
    compare_lists,
    get_colliding_regions,
    is_indicator_pb,
    should_skip_rn_check,
)
from demisto_sdk.commands.validate.validators.GR_validators.GR105_duplicate_content_id_all_files import (
    DuplicateContentIdValidatorAllFiles,
)
from TestSuite.pack import Pack


@pytest.mark.parametrize(
    "content_item, expected_result",
    [
        (
            create_playbook_object(
                paths=["tasks.0.task.key", "tasks.1.task.key"],
                values=[{"inputs.hello": "test"}, {"inputs.example": "test"}],
            ),
            {
                "Systems",
                "Comments",
                "Timeout",
                "File",
                "hello: test",
                "example: test",
                "ReportFileType",
            },
        ),
        (
            create_playbook_object(
                paths=["tasks.0.task.key", "tasks.1.task.key"],
                values=[{"inputs": "test"}, {"inputs": "test2"}],
            ),
            {"Systems", "File", "ReportFileType", "Timeout", "Comments"},
        ),
    ],
)
def test_collect_all_inputs_in_use(content_item, expected_result):
    """
    Given:
        - A playbook with inputs in certain tasks
          Case 1:
            The first task input is: 'inputs.hello: test'
            The second task input is: 'inputs.example: test'
          Case 2:
            The first task input is: 'inputs: test'
            The second task input is: 'inputs: test2'
    When:
        - Running collect_all_inputs_in_use
    Then:
        - It should return a set of input names and values from any task in the playbook, provided the inputs match the pattern: inputs.<input_name>
        Case 1: The output should be a set object containing all default task inputs and the newly added inputs:
            'hello: test'
            'example: test'
        Case 2: The output should be: Only the default inputs, as the inputs do not match the pattern inputs.<input_name>)
    """
    assert collect_all_inputs_in_use(content_item) == expected_result


@pytest.mark.parametrize(
    "content_item, expected_result",
    [
        (
            create_playbook_object(
                paths=["inputs"],
                values=[
                    [
                        {"key": "inputs.test1", "testing text": "text"},
                        {"key": "inputs.test1", "testing text": "text"},
                    ]
                ],
            ),
            {"inputs.test1"},
        ),
        (
            create_playbook_object(
                paths=["inputs"],
                values=[[{"key": "inputs.test2     ", "testing text": "text"}]],
            ),
            {"inputs.test2"},
        ),
    ],
)
def test_collect_all_inputs_from_inputs_section(content_item, expected_result):
    """
    Given:
        - A playbook with inputs defined in the inputs section
        Case 1: both inputs have the same name and value
        Case 2: the input has a space in the name
    When:
        - Running collect_all_inputs_from_inputs_section.
    Then:
        - A set with all inputs defined in the inputs section with no duplicates or empty spaces are returned.
    """
    assert collect_all_inputs_from_inputs_section(content_item) == expected_result


def test_compare_lists():
    """
    Given:
        - A `main_list` containing the elements "a", "b", and "c".
        - A `sub_list` containing the elements "a", "b", "b", and "d".

    When:
        - The function `compare_lists` is called with `sub_list` and `main_list` as arguments.

    Then:
        - Ensuring the value returned is a list containing the elements "b" and "d", which are present in `sub_list` but not in `main_list`.
    """
    main_list = ["a", "b", "c"]
    sub_list = ["a", "b", "b", "d"]
    assert compare_lists(sub_list, main_list) == [
        "b",
        "d",
    ]


def test_is_indicator_pb_positive_case():
    """
    Given:
        - A playbook with indicators as input query.
    When:
        - Running is_indicator_pb
    Then:
        - It should return True.
    """
    playbook = create_playbook_object(
        ["inputs"],
        [
            [
                {
                    "value": {},
                    "required": False,
                    "description": "",
                    "playbookInputQuery": {"query": "", "queryEntity": "indicators"},
                }
            ],
        ],
    )
    assert is_indicator_pb(playbook)


@pytest.mark.parametrize(
    "git_status", [GitStatuses.ADDED, GitStatuses.MODIFIED, GitStatuses.DELETED]
)
def test_should_skip_rn_check_agentix_flow(pack: Pack, git_status: GitStatuses):
    """
    Given:
        - An AgentixFlow content item that was added / modified / deleted in git.
    When:
        - Running should_skip_rn_check.
    Then:
        - It returns True, like the other Agentix content types
          (AgentixAction, AgentixAgent, AgentixSkill, Knowledge), so RN106/RN107
          don't require release notes for flows.
    """
    flow = pack.create_agentix_flow("PhishingTriage")
    parser = AgentixFlowParser(
        Path(flow.path), list(MarketplaceVersions), pack_supported_modules=[]
    )
    content_item = AgentixFlow.from_orm(parser)
    content_item.git_status = git_status

    assert should_skip_rn_check(content_item)


def test_is_indicator_pb_negative_case():
    """
    Given:
        - A playbook with indicators as input query.
    When:
        - Running is_indicator_pb
    Then:
        - It should return True.
    """
    playbook = create_playbook_object()
    assert not is_indicator_pb(playbook)


REGION_RULES = RegionalRules(
    {
        "us": {"supported_features": ["feat_us"]},
        "eu": {"supported_features": ["feat_eu"]},
    }
)


def _item_with_features(features):
    return SimpleNamespace(supportedFeatures=features, in_pack=None)


@pytest.mark.parametrize(
    "features_a, features_b, rules, expected",
    [
        pytest.param(["feat_us"], ["feat_eu"], None, set(), id="no-rules-file"),
        pytest.param(["feat_us"], ["feat_us"], REGION_RULES, {"us"}, id="same-region"),
        pytest.param(
            ["feat_us"], ["feat_eu"], REGION_RULES, None, id="separate-regions"
        ),
        pytest.param(
            ["feat_us"], ["feat_unknown"], REGION_RULES, set(), id="unresolvable"
        ),
    ],
)
def test_get_colliding_regions(features_a, features_b, rules, expected):
    """
    Given:
        - Two items sharing an ID, with their supportedFeatures and optional regional rules.
    When:
        - Running get_colliding_regions.
    Then:
        - It returns the shared regions, None when the items are never active together, or an empty set
          when non-overlap cannot be proven, with the same result as GR105's region filter.
    """
    item_a, item_b = _item_with_features(features_a), _item_with_features(features_b)
    assert get_colliding_regions(item_a, item_b, rules) == expected
    assert (
        DuplicateContentIdValidatorAllFiles()._colliding_regions(item_a, item_b, rules)
        == expected
    )


@pytest.mark.parametrize(
    "git_status",
    [None, "M", "A"],
)
def test_should_skip_rn_check_agentix_hunt_plan(git_status):
    """
    Given:
        - An AgentixHuntPlan, unchanged, modified or added.
    When:
        - Calling should_skip_rn_check.
    Then:
        - The RN check is skipped, like every other Agentix type.
    """
    from demisto_sdk.commands.common.constants import GitStatuses
    from demisto_sdk.commands.validate.tests.test_tools import (
        create_agentix_hunt_plan_object,
    )
    from demisto_sdk.commands.validate.tools import should_skip_rn_check

    item = create_agentix_hunt_plan_object()
    item.git_status = GitStatuses(git_status) if git_status else None
    assert should_skip_rn_check(item)
