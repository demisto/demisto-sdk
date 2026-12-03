from pathlib import Path

import pytest

from demisto_sdk.commands.xsoar_linter import xsoar_linter
from demisto_sdk.commands.xsoar_linter.checkers.models import LintResult
from demisto_sdk.commands.xsoar_linter.xsoar_linter import (
    ProcessResults,
    print_errors_github_action,
    process_file,
    xsoar_linter_manager,
)


def test_process_file(graph_repo):
    """
    Given:
        An integration whose code has a print (error E9002).

    When:
        Calling process_file.

    Then:
        Assert the error is caught in the hook line format, and the return code is 1.
    """
    pack = graph_repo.create_pack("pack")
    integration = pack.create_integration(
        "integration", code='def main():\n    print("x")\n'
    )
    res = process_file(Path(integration.path))
    print_errors = [
        error
        for error in res.errors
        if error.endswith(
            ":2:4: E9002 main: Print is found, Please remove all prints from the code."
        )
    ]
    assert res.return_code == 1
    assert len(print_errors) == 1
    assert print_errors[0] in res.errors_and_warnings.splitlines()
    assert res.skipped_file == ""


def test_process_file_skip_parse_file(graph_repo):
    """
    Given:
        An integration whose code starts with `# xsoar-lint: skip-parse-file` and cannot be parsed.

    When:
        Calling process_file.

    Then:
        Assert there are no errors, the return code is 0, and the skipped file path is recorded.
    """
    pack = graph_repo.create_pack("pack")
    integration = pack.create_integration(
        "integration",
        code="# xsoar-lint: skip-parse-file\ndef broken(:\n    pass\n",
    )
    res = process_file(Path(integration.path))
    assert res.return_code == 0
    assert res.errors == []
    assert res.errors_and_warnings == ""
    assert res.skipped_file.endswith("integration.py")


def test_process_file_unknown_support_level(graph_repo, mocker):
    """
    Given:
        An integration whose support level has no rules.

    When:
        Calling process_file.

    Then:
        Assert the run fails with one error line that names the support level.
    """
    pack = graph_repo.create_pack("pack")
    integration = pack.create_integration("integration", code="def main():\n    pass\n")
    mocker.patch.object(
        xsoar_linter, "lint_file", return_value=LintResult(findings=[], fails=True)
    )
    settings = mocker.patch.object(xsoar_linter, "settings_from_integration_script")
    settings.return_value.support = "unknown-level"

    res = process_file(Path(integration.path))

    assert res.return_code == 1
    assert len(res.errors) == 1
    assert res.errors[0].endswith(
        "integration.py: unknown support level 'unknown-level'"
    )
    assert res.errors_and_warnings == ""


def test_process_file_unexpected_error(mocker):
    """
    Given:
        Loading the content item raises an unexpected error.

    When:
        Calling process_file.

    Then:
        Assert the run fails with a "Failed processing" error that names the file.
    """
    mocker.patch.object(
        xsoar_linter.BaseContent, "from_path", side_effect=RuntimeError("boom")
    )
    res = process_file(Path("Packs/A/Integrations/A/A.yml"))
    assert res.return_code == 1
    assert res.errors == [
        "Failed processing the following file: Packs/A/Integrations/A/A.yml: boom"
    ]


def test_process_file_not_an_integration_or_script(mocker):
    """
    Given:
        A path that is not an integration or a script.

    When:
        Calling process_file.

    Then:
        Assert nothing is linted and the run passes.
    """
    mocker.patch.object(xsoar_linter.BaseContent, "from_path", return_value=None)
    lint_file = mocker.patch.object(xsoar_linter, "lint_file")
    assert process_file(Path("Packs/A/README.md")) == ProcessResults()
    lint_file.assert_not_called()


def test_process_file_without_python_file(graph_repo, mocker):
    """
    Given:
        An integration whose .py file does not exist.

    When:
        Calling process_file.

    Then:
        Assert nothing is linted and the run passes.
    """
    pack = graph_repo.create_pack("pack")
    integration = pack.create_integration("integration", code="def main():\n    pass\n")
    Path(integration.code.path).unlink()
    lint_file = mocker.patch.object(xsoar_linter, "lint_file")
    assert process_file(Path(integration.path)) == ProcessResults()
    lint_file.assert_not_called()


class InProcessPool:
    """Runs pool.map in the current process, so mocks and patches apply."""

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def map(self, func, items):
        return [func(item) for item in items]


def test_xsoar_linter_manager(mocker):
    """
    Given:
        One file to lint.

    When:
        Calling xsoar_linter_manager.

    Then:
        Assert process_file runs once in the current process (no pool), and the start/finish
        log lines show the file count, one process and the duration.
    """
    pool = mocker.patch.object(xsoar_linter.multiprocessing, "Pool")
    worker = mocker.patch.object(
        xsoar_linter, "process_file", return_value=ProcessResults()
    )
    logger_info = mocker.patch.object(xsoar_linter.logger, "info")

    assert xsoar_linter_manager([Path("a.py")]) == 0

    assert worker.call_count == 1
    pool.assert_not_called()
    messages = [call.args[0] for call in logger_info.call_args_list]
    assert "[xsoar-lint] starting on 1 file(s) with 1 process(es)." in messages
    assert any(
        message.startswith("[xsoar-lint] finished 1 file(s) in ")
        and "errors=0, warnings=0, failed files=0, skipped=0." in message
        for message in messages
    )
    assert not any(message.startswith("[xsoar-lint] skipped ") for message in messages)


@pytest.mark.parametrize("cpus, files, expected_processes", [(8, 3, 3), (2, 5, 2)])
def test_xsoar_linter_manager_pool_size(mocker, cpus, files, expected_processes):
    """
    Given:
        More than one file, and a number of CPUs.

    When:
        Calling xsoar_linter_manager.

    Then:
        Assert the pool starts no more processes than files or CPUs.
    """
    mocker.patch.object(xsoar_linter, "cpu_count", return_value=cpus)
    pool = mocker.patch.object(
        xsoar_linter.multiprocessing, "Pool", side_effect=InProcessPool
    )
    mocker.patch.object(xsoar_linter, "process_file", return_value=ProcessResults())

    assert xsoar_linter_manager([Path(f"{i}.yml") for i in range(files)]) == 0

    pool.assert_called_once_with(processes=expected_processes)


def test_xsoar_linter_manager_logs_skipped_files(mocker):
    """
    Given:
        Two files, one of them skipped by `# xsoar-lint: skip-parse-file`.

    When:
        Calling xsoar_linter_manager.

    Then:
        Assert one info line names the skipped file, the finish line shows skipped=1,
        and the run passes.
    """
    mocker.patch.object(xsoar_linter.multiprocessing, "Pool", InProcessPool)
    mocker.patch.object(
        xsoar_linter,
        "process_file",
        side_effect=[
            ProcessResults(skipped_file="Packs/A/Integrations/A/A.py"),
            ProcessResults(),
        ],
    )
    logger_info = mocker.patch.object(xsoar_linter.logger, "info")

    assert xsoar_linter_manager([Path("A.yml"), Path("B.yml")]) == 0

    messages = [call.args[0] for call in logger_info.call_args_list]
    assert (
        "[xsoar-lint] skipped Packs/A/Integrations/A/A.py ('# xsoar-lint: skip-parse-file')."
        in messages
    )
    assert (
        len(
            [
                message
                for message in messages
                if message.startswith("[xsoar-lint] skipped ")
            ]
        )
        == 1
    )
    assert any(
        message.startswith("[xsoar-lint] finished 2 file(s) in ")
        and "failed files=0, skipped=1." in message
        for message in messages
    )


ERROR_LINE = "Packs/A/Integrations/A/A.py:2:4: E9002 main: Print is found."
WARNING_LINE = "Packs/A/Integrations/A/A.py:5:0: W9010 main: try and except not found."


@pytest.mark.parametrize(
    "warning_annotations, expected",
    [
        pytest.param(
            "",
            [
                "::error file=Packs/A/Integrations/A/A.py,line=2,col=4,title=XSOAR Linter E9002:: main: Print is found."
            ],
            id="errors only",
        ),
        pytest.param(
            "true",
            [
                "::error file=Packs/A/Integrations/A/A.py,line=2,col=4,title=XSOAR Linter E9002:: main: Print is found.",
                "::warning file=Packs/A/Integrations/A/A.py,line=5,col=0,title=XSOAR Linter W9010:: main: try and except not found.",
            ],
            id="with warning annotations",
        ),
    ],
)
def test_github_annotations(mocker, monkeypatch, capsys, warning_annotations, expected):
    """
    Given:
        A failed run on GitHub Actions with one error and one warning, with relative paths.

    When:
        Calling xsoar_linter_manager.

    Then:
        Assert an annotation is printed for the error with the relative path, and for the
        warning only when DEMISTO_SDK_XSOAR_LINTER_WARNING_ANNOTATIONS is set.
    """
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv(
        "DEMISTO_SDK_XSOAR_LINTER_WARNING_ANNOTATIONS", warning_annotations
    )
    mocker.patch.object(
        xsoar_linter,
        "process_file",
        return_value=ProcessResults(
            return_code=1,
            errors=[ERROR_LINE],
            warnings=[WARNING_LINE],
            errors_and_warnings=f"{ERROR_LINE}\n{WARNING_LINE}",
        ),
    )

    assert xsoar_linter_manager([Path("A.yml")]) == 1

    assert capsys.readouterr().out.splitlines() == expected


def test_print_errors_github_action_skips_unparsable_lines(capsys):
    """
    Given:
        A line that is not in the finding format.

    When:
        Calling print_errors_github_action.

    Then:
        Assert no annotation is printed for it.
    """
    print_errors_github_action(["Failed processing the following file: A.yml: boom"])
    assert capsys.readouterr().out == ""
