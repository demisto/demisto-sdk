import zipfile
from pathlib import Path
from typing import List

import pytest
from packaging.version import Version

from demisto_sdk.commands.common.constants import (
    JOB_CENTERS_DIR,
    FileType,
    GitStatuses,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.legacy_git_tools import git_path
from demisto_sdk.commands.common.tools import find_type, get_json, get_yaml
from demisto_sdk.commands.content_graph.common import ContentType, RelationshipType
from demisto_sdk.commands.content_graph.objects.job_center import JobCenter
from demisto_sdk.commands.content_graph.objects.pack import Pack as PackModel
from demisto_sdk.commands.content_graph.parsers.content_item import (
    ContentItemParser,
)
from demisto_sdk.commands.content_graph.parsers.job_center import JobCenterParser
from demisto_sdk.commands.content_graph.parsers.pack import PackParser
from demisto_sdk.commands.format import update_generic
from demisto_sdk.commands.format.format_constants import SUCCESS_RETURN_CODE
from demisto_sdk.commands.format.format_module import (
    FILE_TYPE_AND_LINKED_CLASS,
    run_format_on_file,
)
from demisto_sdk.commands.format.update_job_center import (
    JOB_CENTER_DEFAULT_FROMVERSION,
    JobCenterFormat,
)
from demisto_sdk.commands.upload.constants import (
    CONTENT_TYPES_EXCLUDED_FROM_UPLOAD,
    CONTENT_TYPES_NOT_SUPPORTED_IN_UPLOAD,
)
from demisto_sdk.commands.upload.exceptions import (
    NotIndivitudallyUploadableException,
)
from demisto_sdk.commands.validate.tools import should_skip_rn_check
from demisto_sdk.commands.validate.validators.ST_validators.ST110_is_valid_scheme import (
    SchemaValidator,
)
from TestSuite.repo import Repo

JOB_CENTER_NAME = "CaseFollowup"
JOB_CENTER_SCHEMA_PATH = (
    f"{git_path()}/demisto_sdk/commands/common/schemas/jobcenter.yml"
)

JOB_CENTER_YML = {
    "id": "job-case-followup",
    "version": -1,
    "name": "Case Followup",
    "system": True,
    "locked": False,
    "fromversion": "8.15.0",
    "toversion": "99.99.99",
    "supportedModules": ["agentix"],
    "jobType": "agent_to_entity",
    "jobName": "Case Followup",
    "uniquenessKey": "case-followup",
    "metadata": {"agent_id": "followup-agent", "prompt_id": "followup-prompt"},
    "entityType": "case",
    "entityId": "<case-id>",
    "assignee": "analyst@example.com",
    "status": "ENABLED",
    "triggerType": "interval",
    "triggerSpec": {"intervalMinutes": 30, "count": 6},
    "queuePolicy": "skip",
}


def _create_job_center(repo: Repo):
    pack = repo.create_pack("JobCenterPack")
    pack.pack_metadata.update({"marketplaces": ["platform"]})
    item_dir = Path(pack.path) / JOB_CENTERS_DIR / JOB_CENTER_NAME
    item_dir.mkdir(parents=True)
    item_path = item_dir / f"{JOB_CENTER_NAME}.yml"
    pack._create_yaml_based(JOB_CENTER_NAME, item_dir, JOB_CENTER_YML)
    return pack, item_path


def test_job_center_content_type_naming():
    """
    Given:
        - The JobCenter content type.
    Then:
        - Its folder, server/metadata names and RN header are wired correctly,
          and it does not collide with the legacy XSOAR Job type.
    """
    assert ContentType.JOB_CENTER.as_folder == JOB_CENTERS_DIR
    assert ContentType.JOB_CENTER.server_name == "jobcenter"
    assert ContentType.JOB_CENTER.metadata_name == "jobcenter"
    assert ContentType.JOB_CENTER.as_rn_header == "Job Centers"
    assert (
        ContentType.convert_header_to_content_type("Job Centers")
        == ContentType.JOB_CENTER
    )
    assert (
        ContentType.convert_header_to_content_type(ContentType.JOB_CENTER.as_rn_header)
        == ContentType.JOB_CENTER
    )
    assert (
        ContentType.by_path(Path(f"Packs/P/{JOB_CENTERS_DIR}/X/X.yml"))
        == ContentType.JOB_CENTER
    )
    assert ContentType.by_path(Path("Packs/P/Jobs/job-x.json")) == ContentType.JOB


def test_job_center_parser_and_model(repo: Repo):
    """
    Given:
        - A pack with a Job Center item whose id/version are at the YAML root.
    When:
        - Parsing it with the content-graph parser and building the model.
    Then:
        - The parser/model expose the correct id, version, type and marketplaces.
    """
    _, item_path = _create_job_center(repo)

    parser = ContentItemParser.from_path(item_path)
    assert isinstance(parser, JobCenterParser)
    assert parser.object_id == "job-case-followup"
    assert parser.structure_errors == []

    model = JobCenter.from_orm(parser)
    assert model.object_id == "job-case-followup"
    assert model.version == -1
    assert model.name == "Case Followup"
    assert model.content_type == ContentType.JOB_CENTER
    assert model.marketplaces == [MarketplaceVersions.PLATFORM]
    assert model.fromversion == "8.15.0"


def test_job_center_pack_dump(repo: Repo, tmp_path: Path):
    """
    Given:
        - A pack with a Job Center item.
    When:
        - Dumping the pack for the platform marketplace (upload flow).
    Then:
        - The item is dumped as JobCenters/jobcenter-<name>.yml with every
          root key preserved, and it is listed in the pack metadata.
    """
    pack, _ = _create_job_center(repo)
    pack_model = PackModel.from_orm(PackParser(Path(pack.path)))
    assert [i.object_id for i in pack_model.content_items.job_center] == [
        "job-case-followup"
    ]

    pack_model.dump(tmp_path, MarketplaceVersions.PLATFORM)

    dumped = tmp_path / JOB_CENTERS_DIR / f"jobcenter-{JOB_CENTER_NAME}.yml"
    assert dumped.exists()
    data = get_yaml(dumped)
    for key, value in JOB_CENTER_YML.items():
        assert data[key] == value, key
    assert "commonfields" not in data

    metadata = get_json(tmp_path / "metadata.json")
    assert metadata["contentItems"]["jobcenter"][0]["id"] == "job-case-followup"


def test_job_center_find_type(repo: Repo):
    """
    Given:
        - A Job Center YAML item.
    When:
        - Running find_type on it, and JobCenter.match on non-matching inputs.
    Then:
        - FileType.JOB_CENTER is returned, and match rejects other shapes.
    """
    _, item_path = _create_job_center(repo)
    assert find_type(str(item_path)) == FileType.JOB_CENTER

    assert JobCenter.match(JOB_CENTER_YML, item_path)
    assert not JobCenter.match(JOB_CENTER_YML, Path("Packs/P/Jobs/X/X.yml"))
    assert not JobCenter.match(
        {"commonfields": {"id": "x"}, "id": "x", "jobType": "y"}, item_path
    )
    assert not JobCenter.match({"id": "x", "name": "y"}, item_path)


def test_job_center_strict_object_requires_root_id_and_name(repo: Repo):
    """
    Given:
        - A Job Center item missing the root `id` and `name`.
    When:
        - Parsing it.
    Then:
        - Structure errors are reported for exactly those fields, while unknown
          keys are ignored by the permissive stub.
    """
    pack = repo.create_pack("JobCenterPack")
    item_dir = Path(pack.path) / JOB_CENTERS_DIR / JOB_CENTER_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in JOB_CENTER_YML.items() if k not in ("id", "name")}
    pack._create_yaml_based(JOB_CENTER_NAME, item_dir, yml)

    parser = JobCenterParser(
        item_dir / f"{JOB_CENTER_NAME}.yml",
        [MarketplaceVersions.PLATFORM],
        pack_supported_modules=[],
    )
    assert {error.field_name for error in parser.structure_errors} == {
        ("id",),
        ("name",),
    }


@pytest.mark.parametrize(
    "fromversion, expected",
    [
        pytest.param(None, "8.15.0", id="absent defaults to 8.15.0"),
        pytest.param("8.16.0", "8.16.0", id="explicit value kept"),
    ],
)
def test_job_center_parser_default_fromversion(repo: Repo, fromversion, expected):
    """
    Given:
        - A Job Center item with no `fromversion`, or with an explicit one.
    When:
        - Parsing it.
    Then:
        - An absent fromversion defaults to 8.15.0, and an explicit value wins.
    """
    pack = repo.create_pack("JobCenterPack")
    item_dir = Path(pack.path) / JOB_CENTERS_DIR / JOB_CENTER_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in JOB_CENTER_YML.items() if k != "fromversion"}
    if fromversion is not None:
        yml["fromversion"] = fromversion
    pack._create_yaml_based(JOB_CENTER_NAME, item_dir, yml)

    parser = JobCenterParser(
        item_dir / f"{JOB_CENTER_NAME}.yml", [MarketplaceVersions.PLATFORM], []
    )
    assert parser.fromversion == expected
    assert JobCenter.from_orm(parser).fromversion == expected


def test_job_center_missing_name_reported_by_st110(repo: Repo):
    """
    Given:
        - A Job Center item missing the root `name`.
    When:
        - Running the ST110 SchemaValidator on its parser (a model cannot be
          built without `name`, like the other ST110 missing-field tests).
    Then:
        - Exactly one "field required" result is returned for `name`.
    """
    pack = repo.create_pack("JobCenterPack")
    item_dir = Path(pack.path) / JOB_CENTERS_DIR / JOB_CENTER_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in JOB_CENTER_YML.items() if k != "name"}
    pack._create_yaml_based(JOB_CENTER_NAME, item_dir, yml)

    parser = JobCenterParser(
        item_dir / f"{JOB_CENTER_NAME}.yml", [MarketplaceVersions.PLATFORM], []
    )
    results = SchemaValidator().obtain_invalid_content_items([parser])
    assert len(results) == 1
    assert (
        results[0].message
        == f"Structure error (value_error.missing) in field name of {JOB_CENTER_NAME}.yml:"
        " The field name is required but missing"
    )


def test_job_center_upload_constants():
    """
    Then:
        - JobCenter is neither excluded from upload nor flagged as unsupported.
    """
    assert ContentType.JOB_CENTER not in CONTENT_TYPES_EXCLUDED_FROM_UPLOAD
    assert ContentType.JOB_CENTER not in CONTENT_TYPES_NOT_SUPPORTED_IN_UPLOAD


def test_job_center_not_individually_uploadable(repo: Repo, mocker):
    """
    Given:
        - A Job Center item.
    When:
        - Uploading it on its own, and uploading its pack item-by-item (no zip)
          to the platform marketplace.
    Then:
        - NotIndivitudallyUploadableException is raised (must be uploaded zipped),
          and the client is never called.
    """
    pack, item_path = _create_job_center(repo)
    client = mocker.MagicMock()

    item = JobCenter.from_orm(
        JobCenterParser(item_path, [MarketplaceVersions.PLATFORM], [])
    )
    with pytest.raises(NotIndivitudallyUploadableException, match="zipped"):
        item.upload(
            client=client,
            marketplace=MarketplaceVersions.PLATFORM,
            target_demisto_version=Version("8.15.0"),
        )

    pack_model = PackModel.from_orm(PackParser(Path(pack.path)))
    with pytest.raises(NotIndivitudallyUploadableException):
        pack_model.upload(
            client=client,
            marketplace=MarketplaceVersions.PLATFORM,
            target_demisto_version=Version("8.15.0"),
            destination_zip_dir=Path(pack.path).parent,
            zip=False,
        )
    client.assert_not_called()
    assert not client.mock_calls


def test_job_center_zipped_pack_upload(repo: Repo, tmp_path: Path, mocker):
    """
    Given:
        - A pack with a Job Center item.
    When:
        - Uploading the pack zipped to the platform marketplace (client mocked).
    Then:
        - The uploaded pack zip contains JobCenters/jobcenter-<name>.yml.
    """
    pack, _ = _create_job_center(repo)
    pack_model = PackModel.from_orm(PackParser(Path(pack.path)))

    uploaded_names: List[str] = []

    def _capture(file: str, **_kwargs):
        with zipfile.ZipFile(file) as zipped_pack:
            uploaded_names.extend(zipped_pack.namelist())
        return None  # None == uploaded successfully

    client = mocker.MagicMock()
    client.upload_content_packs.side_effect = _capture

    pack_model.upload(
        client=client,
        marketplace=MarketplaceVersions.PLATFORM,
        target_demisto_version=Version("8.15.0"),
        destination_zip_dir=tmp_path,
        zip=True,
    )

    client.upload_content_packs.assert_called_once()
    assert f"{JOB_CENTERS_DIR}/jobcenter-{JOB_CENTER_NAME}.yml" in uploaded_names


def test_job_center_agent_dependency(repo: Repo):
    """
    Given:
        - A Job Center item whose metadata references an agent and a prompt.
    When:
        - Parsing it.
    Then:
        - An optional USES_BY_ID relationship to the agent (AgentixAgent) is created,
          and no relationship is created for the prompt.
    """
    _, item_path = _create_job_center(repo)
    parser = JobCenterParser(item_path, [MarketplaceVersions.PLATFORM], [])

    relationships = parser.relationships.get(RelationshipType.USES_BY_ID, [])
    assert [
        (r["target"], r["target_type"], r["mandatorily"]) for r in relationships
    ] == [("followup-agent", ContentType.AGENTIX_AGENT, False)]
    assert all(
        rel_type == RelationshipType.USES_BY_ID or not rels
        for rel_type, rels in parser.relationships.items()
    )


@pytest.mark.parametrize(
    "metadata",
    [
        pytest.param(None, id="no metadata"),
        pytest.param("not-a-dict", id="metadata not a dict"),
        pytest.param({"prompt_id": "followup-prompt"}, id="no agent_id"),
        pytest.param({"agent_id": 5}, id="agent_id not a str"),
        pytest.param({"agent_id": ""}, id="empty agent_id"),
    ],
)
def test_job_center_agent_dependency_skipped(repo: Repo, metadata):
    """
    Given:
        - A Job Center item whose metadata has no usable `agent_id`.
    When:
        - Parsing it.
    Then:
        - No dependency relationship is created.
    """
    pack = repo.create_pack("JobCenterPack")
    item_dir = Path(pack.path) / JOB_CENTERS_DIR / JOB_CENTER_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in JOB_CENTER_YML.items() if k != "metadata"}
    if metadata is not None:
        yml["metadata"] = metadata
    pack._create_yaml_based(JOB_CENTER_NAME, item_dir, yml)

    parser = JobCenterParser(
        item_dir / f"{JOB_CENTER_NAME}.yml", [MarketplaceVersions.PLATFORM], []
    )
    assert not parser.relationships.get(RelationshipType.USES_BY_ID)


def test_job_center_format_preserves_all_keys(repo: Repo, mocker):
    """
    Given:
        - A full Job Center YAML (root id/version, no commonfields).
    When:
        - Running the jobcenter formatter on it.
    Then:
        - Every key and value survives, root version stays -1,
          and no commonfields is added.
    """
    mocker.patch.object(update_generic, "get_remote_file", return_value={})
    _, item_path = _create_job_center(repo)

    formatter = JobCenterFormat(
        input=str(item_path), path=JOB_CENTER_SCHEMA_PATH, assume_answer=True
    )
    assert formatter.run_format() == SUCCESS_RETURN_CODE

    data = get_yaml(item_path)
    assert data == JOB_CENTER_YML
    assert "commonfields" not in data
    assert data["version"] == -1


def test_job_center_format_sets_defaults(repo: Repo, mocker):
    """
    Given:
        - A Job Center YAML without fromversion, with a non-default version,
          an unknown key, and extra metadata keys.
    When:
        - Running the jobcenter formatter on it.
    Then:
        - fromversion defaults to 8.15.0, version is reset to -1 at the root,
          the unknown root key is removed, and extra metadata keys are kept.
    """
    mocker.patch.object(update_generic, "get_remote_file", return_value={})
    pack = repo.create_pack("JobCenterPack")
    item_dir = Path(pack.path) / JOB_CENTERS_DIR / JOB_CENTER_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in JOB_CENTER_YML.items() if k != "fromversion"}
    yml["version"] = 3
    yml["unknownKey"] = "drop-me"
    yml["metadata"] = {**JOB_CENTER_YML["metadata"], "extra": {"nested": 1}}
    pack._create_yaml_based(JOB_CENTER_NAME, item_dir, yml)
    item_path = item_dir / f"{JOB_CENTER_NAME}.yml"

    formatter = JobCenterFormat(
        input=str(item_path), path=JOB_CENTER_SCHEMA_PATH, assume_answer=True
    )
    assert formatter.run_format() == SUCCESS_RETURN_CODE

    data = get_yaml(item_path)
    assert data["fromversion"] == JOB_CENTER_DEFAULT_FROMVERSION == "8.15.0"
    assert data["version"] == -1
    assert "unknownKey" not in data
    assert "commonfields" not in data
    assert data["metadata"]["extra"] == {"nested": 1}


def test_job_center_format_module_mapping():
    """
    Then:
        - The jobcenter file type is formatted by JobCenterFormat.
    """
    assert FILE_TYPE_AND_LINKED_CLASS[FileType.JOB_CENTER.value] is JobCenterFormat


def test_job_center_schema_validates_example(repo: Repo):
    """
    Given:
        - The full Job Center example YAML.
    When:
        - Validating it against the jobcenter.yml pykwalify schema.
    Then:
        - It is valid.
    """
    from pykwalify.core import Core

    _, item_path = _create_job_center(repo)
    Core(source_file=str(item_path), schema_files=[JOB_CENTER_SCHEMA_PATH]).validate(
        raise_exception=True
    )


@pytest.mark.parametrize("git_status", [GitStatuses.MODIFIED, GitStatuses.ADDED, None])
def test_job_center_should_skip_rn_check(repo: Repo, git_status):
    """
    Given:
        - A Job Center item with any git status.
    When:
        - Running should_skip_rn_check.
    Then:
        - The RN check is skipped (like other Agentix items).
    """
    _, item_path = _create_job_center(repo)
    item = JobCenter.from_orm(
        JobCenterParser(item_path, [MarketplaceVersions.PLATFORM], [])
    )
    item.git_status = git_status
    assert should_skip_rn_check(item) is True


def test_job_center_run_format_on_file_skips_legacy_validate(repo: Repo, mocker):
    """
    Given:
        - A Job Center item.
    When:
        - Running format through run_format_on_file with validation requested
          (the `demisto-sdk format` default).
    Then:
        - Format succeeds without errors (the legacy validate, which does not
          support jobcenter, is skipped like for Agentix items).
    """
    mocker.patch.object(update_generic, "get_remote_file", return_value={})
    _, item_path = _create_job_center(repo)

    info, errors, skipped = run_format_on_file(
        str(item_path),
        FileType.JOB_CENTER.value,
        from_version="",
        interactive=False,
        no_validate=False,
        assume_answer=True,
    )
    assert info
    assert not errors
    assert get_yaml(item_path) == JOB_CENTER_YML
