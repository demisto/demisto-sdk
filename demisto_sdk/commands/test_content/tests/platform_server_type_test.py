import pytest

from demisto_sdk.commands.common.constants import TEST_PLAYBOOKS, PB_Status
from demisto_sdk.commands.test_content.execute_test_content import execute_test_content
from demisto_sdk.commands.test_content.TestContentClasses import (
    BuildContext,
    CloudServerContext,
    TestContext,
    TestPlaybook,
)
from demisto_sdk.commands.test_content.tests.build_context_test import (
    create_xsiam_build,
    generate_content_conf_json,
    generate_test_configuration,
    get_mocked_build_context,
)

CLOUD_SERVER_TYPES = ["XSIAM", "XSOAR SAAS", "PLATFORM"]
MACHINE = "qa2-test-111111"


@pytest.fixture(autouse=True)
def no_ssh(mocker):
    mocker.patch(
        "demisto_sdk.commands.test_content.TestContentClasses.is_redhat_instance",
        return_value=False,
    )


def build_for(
    mocker,
    tmp_path,
    server_type: str,
    tests: list = None,
    machines: tuple = (MACHINE,),
) -> BuildContext:
    tests = tests or [generate_test_configuration(playbook_id="playbook")]
    playbook_ids = [test["playbookID"] for test in tests]
    conf = generate_content_conf_json(tests=tests)
    if server_type == "XSOAR":
        # On-prem servers read their assignment from the "xsoar-machine" key.
        machines = ("xsoar-machine",)
    machine_assignment = {
        machine: {"tests": {TEST_PLAYBOOKS: playbook_ids}} for machine in machines
    }
    if server_type == "XSOAR":
        return get_mocked_build_context(
            mocker,
            tmp_path,
            content_conf_json=conf,
            machine_assignment_content=machine_assignment,
        )
    return create_xsiam_build(
        mocker,
        tmp_path,
        content_conf_json=conf,
        machine_assignment_content=machine_assignment,
        server_type=server_type,
        cloud_machine_ids=",".join(machines),
    )


def test_platform_creates_a_cloud_server_per_assigned_machine(mocker, tmp_path):
    """
    Given: a PLATFORM build with two assigned machines.
    When: creating the build context.
    Then: each machine gets a cloud server context with its assigned playbooks queued.
    """
    machines = (MACHINE, "qa2-test-222222")

    build_context = build_for(mocker, tmp_path, "PLATFORM", machines=machines)

    assert [server.machine for server in build_context.servers] == list(machines)
    for server in build_context.servers:
        assert isinstance(server, CloudServerContext)
        assert server.filtered_tests == ["playbook"]
        assert server.tests_to_run.qsize() == 1


@pytest.mark.parametrize(
    "server_type, expected_skipped",
    [
        ("PLATFORM", {"xsiam_only", "xsoar_only"}),
        ("XSIAM", {"platform_only", "xsoar_only"}),
        ("XSOAR SAAS", {"platform_only", "xsiam_only"}),
        ("XSOAR", {"platform_only", "xsiam_only"}),
    ],
)
def test_conf_json_marketplaces_per_server_type(
    mocker, tmp_path, server_type, expected_skipped
):
    """
    Given: conf.json tests marked platform, marketplacev2, xsoar and unmarked.
    When: building the tests queue for each server type.
    Then: only the tests of the matching marketplace (and unmarked ones) run.
    """
    tests = [
        generate_test_configuration(
            playbook_id="platform_only", marketplaces="platform"
        ),
        generate_test_configuration(
            playbook_id="xsiam_only", marketplaces="marketplacev2"
        ),
        generate_test_configuration(playbook_id="xsoar_only", marketplaces="xsoar"),
        generate_test_configuration(playbook_id="unmarked"),
    ]

    build_context = build_for(mocker, tmp_path, server_type, tests=tests)

    assert set(build_context.tests_data_keeper.skipped_tests) == expected_skipped


@pytest.mark.parametrize(
    "server_type, is_saas, is_xsiam_based",
    [
        ("PLATFORM", True, True),
        ("XSIAM", True, True),
        ("XSOAR SAAS", True, False),
        ("XSOAR", False, False),
    ],
)
def test_server_type_flags(mocker, tmp_path, server_type, is_saas, is_xsiam_based):
    build_context = build_for(mocker, tmp_path, server_type)

    assert build_context.is_saas_server_type is is_saas
    assert build_context.is_xsiam_based_server_type is is_xsiam_based


@pytest.mark.parametrize(
    "server_type, expected_calls",
    [("PLATFORM", 1), ("XSIAM", 1), ("XSOAR SAAS", 0)],
)
def test_manual_alerts_check(mocker, tmp_path, server_type, expected_calls):
    check = mocker.patch.object(CloudServerContext, "check_if_can_create_manual_alerts")

    build_for(mocker, tmp_path, server_type)

    assert check.call_count == expected_calls


def create_test_context(build_context: BuildContext) -> TestContext:
    server = build_context.servers[0]
    playbook = TestPlaybook(
        build_context, build_context.conf.tests[0], server_context=server
    )
    return TestContext(build_context, playbook, server.client, server)


@pytest.mark.parametrize(
    "server_type, playbook_state, expected_closed",
    [
        ("PLATFORM", PB_Status.FAILED, True),
        ("XSIAM", PB_Status.FAILED, True),
        ("XSOAR SAAS", PB_Status.FAILED, False),
        ("XSOAR", PB_Status.FAILED, False),
        ("PLATFORM", PB_Status.COMPLETED, True),
        ("XSOAR SAAS", PB_Status.COMPLETED, True),
    ],
)
def test_incident_cleanup(
    mocker, tmp_path, server_type, playbook_state, expected_closed
):
    test_context = create_test_context(build_for(mocker, tmp_path, server_type))
    test_context.incident_id = "1"
    close_incident = mocker.patch.object(TestPlaybook, "close_incident")

    test_context._clean_incident_if_successful(playbook_state)

    assert close_incident.called is expected_closed


@pytest.mark.parametrize(
    "server_type, expected_path",
    [
        ("PLATFORM", "incident-view/alerts_and_insights?caseId=7"),
        ("XSIAM", "incident-view/alerts_and_insights?caseId=7"),
        ("XSOAR SAAS", "WorkPlan/7"),
    ],
)
def test_investigation_url(mocker, tmp_path, server_type, expected_path):
    test_context = create_test_context(build_for(mocker, tmp_path, server_type))
    mocker.patch.object(
        TestPlaybook, "create_incident", return_value=mocker.MagicMock(id="7")
    )
    mocker.patch.object(
        TestContext, "_poll_for_playbook_state", return_value=PB_Status.COMPLETED
    )
    mocker.patch.object(TestPlaybook, "close_incident")
    log_info = mocker.patch.object(TestPlaybook, "log_info")

    test_context._run_incident_test()

    ui_url = test_context.server_context.cloud_ui_path
    assert any(
        call.args[0].startswith(f"Investigation URL: {ui_url}{expected_path}")
        for call in log_info.call_args_list
    )


@pytest.mark.parametrize("server_type", CLOUD_SERVER_TYPES)
def test_nightly_report_is_uploaded_per_server_type(mocker, server_type):
    """
    Given: a nightly run.
    When: executing test content.
    Then: the report is uploaded under the server type's own folder, so
        PLATFORM results do not overwrite XSIAM results of the same build.
    """
    build_context = mocker.patch(
        "demisto_sdk.commands.test_content.execute_test_content.BuildContext"
    ).return_value
    build_context.servers = []
    build_context.tests_data_keeper.failed_playbooks = set()
    mocker.patch(
        "demisto_sdk.commands.test_content.execute_test_content.ParallelLoggingManager"
    )

    execute_test_content(
        nightly=True,
        server_type=server_type,
        server_version="NonAMI",
        build_number="1",
    )

    upload = build_context.tests_data_keeper.upload_playbook_result_json_to_bucket
    assert upload.call_args.args[:2] == (server_type, "playbook_report_1.xml")
