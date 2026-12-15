from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest
from docker.errors import DockerException

from demisto_sdk.commands.common.native_image import NativeImageConfig
from demisto_sdk.commands.pre_commit.hooks import docker
from demisto_sdk.commands.pre_commit.hooks.docker import (
    DockerHook,
    devtest_image,
    docker_tag_to_runfiles,
    get_missing_api_modules,
)
from demisto_sdk.commands.pre_commit.pre_commit_command import PreCommitContext
from demisto_sdk.commands.pre_commit.tests.pre_commit_test import Obj, create_hook


@pytest.fixture(autouse=True)
def native_image_config(mocker, repo) -> NativeImageConfig:
    native_image_config = NativeImageConfig.from_path(
        repo.docker_native_image_config.path
    )
    mocker.patch.object(
        NativeImageConfig, "get_instance", return_value=native_image_config
    )
    return native_image_config


def test_no_files(repo):
    """
    Given:
        no files supplied to the hook
    When:
        preparing hook
    Then:
        There are no raw hooks added to the config
    """
    raw_hook = create_hook({"args": [], "id": "test"})
    DockerHook(**raw_hook).prepare_hook()

    hooks = raw_hook["repo"]["hooks"]
    assert len(hooks) == 0


@pytest.mark.parametrize(
    "mode, expected_text",
    [
        ("nightly", ["i am the nightly args"]),
        (None, ["i am some argument"]),
    ],
)
def test_moded_properties(mocker, mode, expected_text):
    """
    Given:
        The same config file
    When:
        Calling precommit with different modes

    Then:
        The value is properly returned

    """
    file_path = Path("SomeFile.py")
    file = (file_path, Obj())
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.docker_tag_to_runfiles",
        return_value={"sometag": [file]},
    )
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.devtest_image",
        return_value="devtestimg",
    )
    mocker.patch.object(
        PreCommitContext, "files_to_run_with_objects", [(file_path, None)]
    )
    mocker.patch.object(PreCommitContext, "dry_run", True)

    raw_hook = create_hook({"args": [], "language": "docker", "id": "test"}, mode=mode)

    raw_hook["hook"]["args"] = ["i am some argument"]
    raw_hook["hook"]["args:nightly"] = ["i am the nightly args"]
    raw_hook["hook"]["args:other"] = ["i am some other argument"]

    DockerHook(**raw_hook).prepare_hook()

    hook = raw_hook["repo"]["hooks"][0]
    assert hook["args"] == expected_text
    assert not any(arg for arg in hook if ":" in arg)


def test_get_property():
    """
    Given:
        A config file
    When:
        Calling on same config with different modes
    Then:
        The proper config is returned

    """
    nightly_val = "nightlyval"

    value1 = "value1"

    def assert_get_prop_successful(mode, prop, expected_value):
        assert (
            DockerHook(
                **create_hook(
                    {
                        "prop1": value1,
                        "prop1:nightly": nightly_val,
                        "prop1:othermode": "someval",
                        "id": "test",
                    },
                    mode=mode,
                ),
            )._get_property(prop)
            == expected_value
        )

    assert_get_prop_successful("nightly", "prop1", nightly_val)
    assert_get_prop_successful(None, "prop1", value1)


def test_docker_tag_to_runfiles(mocker, native_image_config):
    mocked_responses = [
        Obj(
            object_id="id1",
            docker_image="demisto/python3:123.123.123.123",
            path=Path("file1.py"),
        ),
        Obj(object_id="id2", docker_image="image2", path=Path("file2.py")),
        Obj(
            object_id="id3",
            docker_image="demisto/python3:123.123.123.123",
            path=Path("file3.py"),
        ),
    ]
    native_latest_tag = "nativelatesttag"

    def set_mocks():
        mocker.patch(
            "demisto_sdk.commands.common.native_image.get_dev_native_image",
            return_value=native_latest_tag,
        )

    set_mocks()
    tag_to_files = docker_tag_to_runfiles(
        [(obj.path, obj) for obj in mocked_responses], "from-yml"
    )

    assert {
        f[0] for f in tag_to_files["demisto/python3:123.123.123.123"]
    } == {  # its ok this came back with duplicates
        Path("file3.py"),
        Path("file1.py"),
    }
    assert tag_to_files["image2"][0] == (
        Path("file2.py"),
        mocked_responses[1],
    )

    tag_to_files = docker_tag_to_runfiles(
        [(obj.path, obj) for obj in mocked_responses], "native:dev,from-yml"
    )
    assert len(tag_to_files) == 3
    assert native_latest_tag in tag_to_files


def test__set_properties():
    """
    Given:
        A config file
    When:
        Calling on same config with different modes
    Then:
        The proper config is in base_hook.
    """
    nightly_val = "nightlyval"

    value1 = "value1"

    def assert_get_prop_successful(mode, expected_value):
        hook = create_hook(
            {
                "prop1": value1,
                "prop1:nightly": nightly_val,
                "prop1:othermode": "someval",
                "other_prop": "whatever",
                "nonused:mode": "isignored",
                "id": "test",
            },
            mode=mode,
        )
        docker_hook = DockerHook(**hook)
        assert docker_hook.base_hook == expected_value

    assert_get_prop_successful(
        "nightly",
        {"prop1": nightly_val, "other_prop": "whatever", "id": "test"},
    )
    assert_get_prop_successful(
        None, {"prop1": value1, "other_prop": "whatever", "id": "test"}
    )


def test_isolate_container(mocker):
    """
    Given:
        - files to run a hook

    When:
        - The hook is configured to run in isolation

    Then:
        - Make sure that a hook is created for each file
    """
    hook = create_hook({"run_isolated": True, "id": "test"})
    file_path = Path("SomeFile.py")
    file = (file_path, Obj(object_id="id1"))

    file_path2 = Path("SomeFile2.py")
    file2 = (file_path2, Obj(object_id="id2"))
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.docker_tag_to_runfiles",
        return_value={"sometag": [file, file2]},
    )
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.devtest_image",
        return_value="devtestimg",
    )
    mocker.patch.object(
        PreCommitContext,
        "files_to_run_with_objects",
        [(file_path, None), (file_path2, None)],
    )
    mocker.patch.object(PreCommitContext, "dry_run", True)
    DockerHook(**hook).prepare_hook()
    assert len(hook["repo"]["hooks"]) == 2
    assert hook["repo"]["hooks"][0]["id"] == "test-sometag-id1"
    assert hook["repo"]["hooks"][1]["id"] == "test-sometag-id2"


def test_docker_pass_extra_args(mocker):
    """
    Given:
        - files to run a hook

    When:
        - The hook is configured to provide extra docker args

    Then:
        - Make sure that a hook is created with the extra docker args
    """
    hook = create_hook({"pass_docker_extra_args": "--rm=false", "id": "test"})
    file_path = Path("SomeFile.py")
    file = (file_path, Obj(object_id="id1"))
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.devtest_image",
        return_value="devtestimg",
    )
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.docker_tag_to_runfiles",
        return_value={"sometag": [file]},
    )
    mocker.patch.object(
        PreCommitContext,
        "files_to_run_with_objects",
        [(file_path, None)],
    )
    mocker.patch.object(PreCommitContext, "dry_run", True)
    DockerHook(**hook).prepare_hook()
    assert "--rm=false" in hook["repo"]["hooks"][0]["entry"]


def test_image_ref_argument(mocker):
    """
    Given:
        - An object to run pre-commit on

    When:
        - Providing the `image_ref` flag to override the image to a custom image

    Then:
        - The hook will run on the provided image ref instead of the image of the YAML

    """
    file_path = Path("SomeFile.py")
    files = [(file_path, Obj(object_id="id1"))]
    hook = create_hook({"id": "test"}, image_ref="python3-custom-image")
    mocker.patch.object(
        PreCommitContext,
        "files_to_run_with_objects",
        files,
    )
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.devtest_image",
        return_value="devtestimg",
    )
    DockerHook(**hook).prepare_hook()
    assert hook["repo"]["hooks"][0]["id"] == "test-python3-custom-image"


def test_docker_image_argument(mocker):
    """
    Given:
        - An object to run pre-commit on

    When:
        - Providing the `docker_image` to `native:candidate` and `image_ref` flag for a candidate to test a custom candidate

    Then:
        - The hook will run on the provided image ref instead of the image of the native image config file

    """
    file_path = Path("SomeFile.py")
    files = [
        (file_path, Obj(object_id="id1", docker_image="demisto/python3:3.10.13.89009"))
    ]
    hook = create_hook(
        {"id": "test"},
        image_ref="python3-candidate-image",
        docker_image="native:candidate",
    )
    mocker.patch.object(
        PreCommitContext,
        "files_to_run_with_objects",
        files,
    )
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.devtest_image",
        return_value="devtestimg",
    )
    DockerHook(**hook).prepare_hook()
    assert hook["repo"]["hooks"][0]["id"] == "test-python3-candidate-image"


_DOCKER_HOOK_MODULE = "demisto_sdk.commands.pre_commit.hooks.docker"


def _mock_get_or_create_test_image(mocker, image: str, errors: str):
    """Make devtest_image()'s get_or_create_test_image return (image, errors)."""
    devtest_image.cache_clear()
    mocker.patch(f"{_DOCKER_HOOK_MODULE}.docker_login", return_value=False)
    mocker.patch(f"{_DOCKER_HOOK_MODULE}.init_global_docker_client")
    docker_base = mocker.MagicMock()
    docker_base.get_or_create_test_image.return_value = (image, errors)
    mocker.patch(f"{_DOCKER_HOOK_MODULE}.get_docker", return_value=docker_base)


@pytest.mark.parametrize(
    "errors",
    [
        "Credentials store error: docker-credential-gcloud not installed",
        "500 Server Error ... input/output error",
        "denied: permission denied on repository",
    ],
)
def test_devtest_image_gar_error_local_skips(mocker, monkeypatch, errors):
    """
    Given a GAR image that fails to pull/build (any error), running locally.
    When calling devtest_image.
    Then it returns "" (skip the hook) instead of raising.
    """
    monkeypatch.delenv("CONTENT_GITLAB_CI", raising=False)
    _mock_get_or_create_test_image(
        mocker, "gcr.io/xsoar-registry/demistoextended/accessdata-p:1.0", errors
    )
    assert devtest_image("demistoextended/accessdata-p:1.0", False, False, False) == ""


def test_devtest_image_gar_error_in_ci_raises(mocker, monkeypatch):
    """
    Given a GAR image that fails, running in CI.
    When calling devtest_image.
    Then it raises DockerException (in CI the image must be available).
    """
    monkeypatch.setenv("CONTENT_GITLAB_CI", "true")
    _mock_get_or_create_test_image(
        mocker,
        "gcr.io/xsoar-registry/demistoextended/accessdata-p:1.0",
        "500 Server Error",
    )
    with pytest.raises(DockerException):
        devtest_image("demistoextended/accessdata-p:1.0", False, False, False)


def test_devtest_image_demisto_error_raises(mocker, monkeypatch):
    """
    Given a non-GAR demisto/ image that fails, running locally.
    When calling devtest_image.
    Then it raises (skip only applies to demistoextended GAR images).
    """
    monkeypatch.delenv("CONTENT_GITLAB_CI", raising=False)
    _mock_get_or_create_test_image(mocker, "demisto/python3:3.10", "500 Server Error")
    with pytest.raises(DockerException):
        devtest_image("demisto/python3:3.10", False, False, False)


def _create_api_module(api_modules_dir: Path, name: str, code: str = "") -> None:
    module_dir = api_modules_dir / name
    module_dir.mkdir(parents=True)
    (module_dir / f"{name}.py").write_text(code)


@pytest.mark.parametrize(
    "code, existing_modules, expected_missing",
    [
        pytest.param("import demistomock as demisto\n", {}, set(), id="no imports"),
        pytest.param(
            "from PublicApiModule import *  # noqa: E402\n",
            {"PublicApiModule": ""},
            set(),
            id="existing module",
        ),
        pytest.param(
            "from PrivateApiModule import *  # noqa: E402\n",
            {},
            {"PrivateApiModule"},
            id="missing module",
        ),
        pytest.param(
            "from PublicApiModule import *  # noqa: E402\n",
            {"PublicApiModule": "from PrivateApiModule import *  # noqa: E402\n"},
            {"PrivateApiModule"},
            id="missing module imported by an existing module",
        ),
        pytest.param(
            "from AApiModule import *  # noqa: E402\n",
            {
                "AApiModule": "from BApiModule import *  # noqa: E402\n",
                "BApiModule": "from AApiModule import *  # noqa: E402\n",
            },
            set(),
            id="circular imports between existing modules",
        ),
    ],
)
def test_get_missing_api_modules(
    monkeypatch, tmp_path, code, existing_modules, expected_missing
):
    """
    Given:
        - Integration code with various API module imports.
    When:
        - Calling get_missing_api_modules.
    Then:
        - Only the API modules that do not exist locally (directly or transitively) are returned.
    """
    monkeypatch.setattr(docker, "API_MODULES_SCRIPTS_DIR", tmp_path)
    for name, module_code in existing_modules.items():
        _create_api_module(tmp_path, name, module_code)

    assert get_missing_api_modules(code) == expected_missing


@dataclass(frozen=True)
class CodeObj:
    """A test double of an integration/script object, including its code file."""

    path: Path = Path("somefile")
    object_id: str = "id1"
    is_powershell: bool = False
    is_javascript: bool = False
    docker_image: str = "dockerimage"
    code: str = field(default="", compare=False)

    @property
    def docker_images(self):
        return [self.docker_image]

    @property
    def code_file(self):
        return SimpleNamespace(file_content=self.code)


@pytest.mark.parametrize(
    "skip_missing_api_modules, expected_hook_ids",
    [
        pytest.param(True, ["test-sometag-public"], id="enabled"),
        pytest.param(
            False, ["test-sometag-private", "test-sometag-public"], id="disabled"
        ),
    ],
)
def test_skip_missing_api_modules(
    mocker, monkeypatch, tmp_path, skip_missing_api_modules, expected_hook_ids
):
    """
    Given:
        - Two integrations, one importing an API module that does not exist locally (e.g. a private one).
    When:
        - Preparing a docker hook with skip_missing_api_modules enabled/disabled.
    Then:
        - When enabled, the integration with the missing API module is excluded and a warning is logged.
        - When disabled, both integrations run.
        - The skip_missing_api_modules key is not passed to the generated hooks.
    """
    monkeypatch.setattr(docker, "API_MODULES_SCRIPTS_DIR", tmp_path)
    _create_api_module(tmp_path, "PublicApiModule")
    private_obj = CodeObj(
        object_id="private", code="from PrivateApiModule import *  # noqa: E402\n"
    )
    public_obj = CodeObj(
        object_id="public", code="from PublicApiModule import *  # noqa: E402\n"
    )
    private_file = Path("Packs/Private/Integrations/Private/Private_test.py")
    public_file = Path("Packs/Public/Integrations/Public/Public_test.py")
    files_with_objects = [(private_file, private_obj), (public_file, public_obj)]

    mocker.patch.object(
        PreCommitContext, "files_to_run_with_objects", files_with_objects
    )
    mocker.patch.object(PreCommitContext, "dry_run", True)
    mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.devtest_image",
        return_value="devtestimg",
    )
    tag_to_runfiles = mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.docker_tag_to_runfiles",
        side_effect=lambda files, *_: {"sometag": sorted(files, key=str)},
    )
    warning = mocker.patch.object(docker.logger, "warning")

    hook = create_hook(
        {
            "id": "test",
            "run_isolated": True,
            "skip_missing_api_modules": skip_missing_api_modules,
        }
    )
    DockerHook(**hook).prepare_hook()

    passed_files = {file for file, _ in tag_to_runfiles.call_args[0][0]}
    assert (private_file in passed_files) is not skip_missing_api_modules
    assert public_file in passed_files
    assert [h["id"] for h in hook["repo"]["hooks"]] == expected_hook_ids
    assert all("skip_missing_api_modules" not in h for h in hook["repo"]["hooks"])
    skip_warnings = [
        call.args[0]
        for call in warning.call_args_list
        if "API modules were not found" in call.args[0]
    ]
    if skip_missing_api_modules:
        assert len(skip_warnings) == 1
        assert "private" in skip_warnings[0]
        assert "PrivateApiModule" in skip_warnings[0]
    else:
        assert not skip_warnings


def test_skip_missing_api_modules_all_excluded(mocker, monkeypatch, tmp_path):
    """
    Given:
        - A single integration importing an API module that does not exist locally.
    When:
        - Preparing a docker hook with skip_missing_api_modules enabled.
    Then:
        - No hooks are generated and docker images are not resolved.
    """
    monkeypatch.setattr(docker, "API_MODULES_SCRIPTS_DIR", tmp_path)
    obj = CodeObj(code="from PrivateApiModule import *  # noqa: E402\n")
    mocker.patch.object(
        PreCommitContext,
        "files_to_run_with_objects",
        [(Path("Packs/P/Integrations/P/P_test.py"), obj)],
    )
    tag_to_runfiles = mocker.patch(
        "demisto_sdk.commands.pre_commit.hooks.docker.docker_tag_to_runfiles"
    )

    hook = create_hook({"id": "test", "skip_missing_api_modules": True})
    DockerHook(**hook).prepare_hook()

    tag_to_runfiles.assert_not_called()
    assert hook["repo"]["hooks"] == []
