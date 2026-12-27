import zipfile
from pathlib import Path
from typing import List

import pytest
from packaging.version import Version
from pydantic import ValidationError

from demisto_sdk.commands.common.constants import (
    PLATFORM_JOBS_DIR,
    FileType,
    GitStatuses,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.legacy_git_tools import git_path
from demisto_sdk.commands.common.tools import (
    find_type,
    find_type_by_path,
    get_json,
    get_yaml,
)
from demisto_sdk.commands.content_graph.common import ContentType, RelationshipType
from demisto_sdk.commands.content_graph.objects.pack import Pack as PackModel
from demisto_sdk.commands.content_graph.objects.platform_job import PlatformJob
from demisto_sdk.commands.content_graph.parsers.content_item import (
    ContentItemParser,
)
from demisto_sdk.commands.content_graph.parsers.pack import PackParser
from demisto_sdk.commands.content_graph.parsers.platform_job import PlatformJobParser
from demisto_sdk.commands.content_graph.strict_objects.platform_job import (
    StrictPlatformJob,
)
from demisto_sdk.commands.format import update_generic
from demisto_sdk.commands.format.format_constants import SUCCESS_RETURN_CODE
from demisto_sdk.commands.format.format_module import (
    FILE_TYPE_AND_LINKED_CLASS,
    run_format_on_file,
)
from demisto_sdk.commands.format.update_generic_agentix import GenericAgentixFormat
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

PLATFORM_JOB_NAME = "CaseFollowup"
PLATFORM_JOB_SCHEMA_PATH = (
    f"{git_path()}/demisto_sdk/commands/common/schemas/platformjob.yml"
)

PLATFORM_JOB_YML = {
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


def _create_platform_job(repo: Repo):
    pack = repo.create_pack("PlatformJobPack")
    pack.pack_metadata.update({"marketplaces": ["platform"]})
    item_dir = Path(pack.path) / PLATFORM_JOBS_DIR / PLATFORM_JOB_NAME
    item_dir.mkdir(parents=True)
    item_path = item_dir / f"{PLATFORM_JOB_NAME}.yml"
    pack._create_yaml_based(PLATFORM_JOB_NAME, item_dir, PLATFORM_JOB_YML)
    return pack, item_path


def test_platform_job_content_type_naming():
    """
    Given:
        - The PlatformJob content type.
    Then:
        - Its folder, server/metadata names and RN header are wired correctly,
          and it does not collide with the legacy XSOAR Job type.
    """
    assert ContentType.PLATFORM_JOB.as_folder == PLATFORM_JOBS_DIR
    assert ContentType.PLATFORM_JOB.server_name == "platformjob"
    assert ContentType.PLATFORM_JOB.metadata_name == "platformjob"
    assert ContentType.PLATFORM_JOB.as_rn_header == "Platform Jobs"
    assert (
        ContentType.convert_header_to_content_type("Platform Jobs")
        == ContentType.PLATFORM_JOB
    )
    assert (
        ContentType.convert_header_to_content_type(
            ContentType.PLATFORM_JOB.as_rn_header
        )
        == ContentType.PLATFORM_JOB
    )
    assert (
        ContentType.by_path(Path(f"Packs/P/{PLATFORM_JOBS_DIR}/X/X.yml"))
        == ContentType.PLATFORM_JOB
    )
    assert ContentType.by_path(Path("Packs/P/Jobs/job-x.json")) == ContentType.JOB
    assert ContentType.JOB.server_name == "job"
    assert ContentType.JOB.as_rn_header == "Jobs"
    assert ContentType.convert_header_to_content_type("Jobs") == ContentType.JOB
    server_names = ContentType.server_names()
    assert "platformjob" in server_names
    assert "job" in server_names
    assert (
        find_type_by_path(Path(f"Packs/P/{PLATFORM_JOBS_DIR}/X/X.yml"))
        == FileType.PLATFORM_JOB
    )
    assert find_type_by_path(Path("Packs/P/Jobs/job-x.json")) == FileType.JOB


@pytest.mark.parametrize(
    "overrides, error_field",
    [
        pytest.param({"version": "not-an-int"}, "version", id="version not int"),
        pytest.param({"jobType": None}, "jobType", id="jobType missing"),
        pytest.param({"id": None}, "id", id="id missing"),
        pytest.param({"name": None}, "name", id="name missing"),
    ],
)
def test_strict_platform_job_rejects_bad_structure(overrides, error_field):
    """
    Given:
        - A Platform Job dict missing a required field or with a non-int version.
    When:
        - Parsing it with StrictPlatformJob.
    Then:
        - A validation error is raised for that field.
    """
    data = {**PLATFORM_JOB_YML, **overrides}
    data = {k: v for k, v in data.items() if v is not None}
    with pytest.raises(ValidationError) as exc:
        StrictPlatformJob.parse_obj(data)
    assert error_field in {error["loc"][0] for error in exc.value.errors()}


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({}, id="full example"),
        pytest.param({"triggerType": "weekly"}, id="unknown triggerType"),
        pytest.param({"status": "SOMETHING"}, id="unknown status"),
        pytest.param({"jobType": "not_a_known_type"}, id="unknown jobType"),
        pytest.param({"metadata": "agent"}, id="metadata not a map"),
        pytest.param(
            {"triggerSpec": {"intervalMinutes": "often"}}, id="intervalMinutes not int"
        ),
        pytest.param({"marketplaces": ["not-a-marketplace"]}, id="unknown marketplace"),
        pytest.param({"unknownTopLevel": 1}, id="unknown top-level key"),
        pytest.param({"is_content_private": True}, id="CI-injected key"),
    ],
)
def test_strict_platform_job_leaves_business_rules_to_agentix_content(overrides):
    """
    Given:
        - A Platform Job with values the server or agentix-content (job.yml,
          AG127/AG128) reject, or unknown keys.
    When:
        - Parsing it with StrictPlatformJob.
    Then:
        - It is accepted: the SDK checks only id, version, name and jobType.
    """
    StrictPlatformJob.parse_obj({**PLATFORM_JOB_YML, **overrides})


def test_strict_platform_job_requires_only_four_fields():
    """
    Given:
        - A Platform Job with only id, version, name and jobType.
    When:
        - Parsing it with StrictPlatformJob.
    Then:
        - It is accepted.
    """
    StrictPlatformJob.parse_obj(
        {"id": "j", "version": -1, "name": "J", "jobType": "agent_to_entity"}
    )


def test_platform_job_parser_and_model(repo: Repo):
    """
    Given:
        - A pack with a Platform Job item whose id/version are at the YAML root.
    When:
        - Parsing it with the content-graph parser and building the model.
    Then:
        - The parser/model expose the correct id, version, type and marketplaces.
    """
    _, item_path = _create_platform_job(repo)

    parser = ContentItemParser.from_path(item_path)
    assert isinstance(parser, PlatformJobParser)
    assert parser.object_id == "job-case-followup"
    assert parser.structure_errors == []

    model = PlatformJob.from_orm(parser)
    assert model.object_id == "job-case-followup"
    assert model.version == -1
    assert model.name == "Case Followup"
    assert model.content_type == ContentType.PLATFORM_JOB
    assert model.marketplaces == [MarketplaceVersions.PLATFORM]
    assert model.fromversion == "8.15.0"


def test_platform_job_pack_dump(repo: Repo, tmp_path: Path):
    """
    Given:
        - A pack with a Platform Job item.
    When:
        - Dumping the pack for the platform marketplace (upload flow).
    Then:
        - The item is dumped as PlatformJobs/platformjob-<name>.yml with every
          root key preserved, and it is listed in the pack metadata.
    """
    pack, _ = _create_platform_job(repo)
    pack_model = PackModel.from_orm(PackParser(Path(pack.path)))
    assert [i.object_id for i in pack_model.content_items.platform_job] == [
        "job-case-followup"
    ]

    pack_model.dump(tmp_path, MarketplaceVersions.PLATFORM)

    dumped = tmp_path / PLATFORM_JOBS_DIR / f"platformjob-{PLATFORM_JOB_NAME}.yml"
    assert dumped.exists()
    data = get_yaml(dumped)
    for key, value in PLATFORM_JOB_YML.items():
        assert data[key] == value, key
    assert "commonfields" not in data

    metadata = get_json(tmp_path / "metadata.json")
    assert metadata["contentItems"]["platformjob"][0]["id"] == "job-case-followup"


def test_platform_job_find_type(repo: Repo):
    """
    Given:
        - A Platform Job YAML item.
    When:
        - Running find_type on it, and PlatformJob.match on non-matching inputs.
    Then:
        - FileType.PLATFORM_JOB is returned, and match rejects other shapes.
    """
    _, item_path = _create_platform_job(repo)
    assert find_type(str(item_path)) == FileType.PLATFORM_JOB

    assert PlatformJob.match(PLATFORM_JOB_YML, item_path)
    assert not PlatformJob.match(PLATFORM_JOB_YML, Path("Packs/P/Jobs/X/X.yml"))
    assert not PlatformJob.match(
        {"commonfields": {"id": "x"}, "id": "x", "jobType": "y"}, item_path
    )
    assert not PlatformJob.match({"id": "x", "name": "y"}, item_path)


def test_platform_job_strict_object_requires_root_id_and_name(repo: Repo):
    """
    Given:
        - A Platform Job item missing the root `id` and `name`.
    When:
        - Parsing it.
    Then:
        - Structure errors are reported for exactly those fields, while unknown
          keys are ignored by the permissive stub.
    """
    pack = repo.create_pack("PlatformJobPack")
    item_dir = Path(pack.path) / PLATFORM_JOBS_DIR / PLATFORM_JOB_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in PLATFORM_JOB_YML.items() if k not in ("id", "name")}
    pack._create_yaml_based(PLATFORM_JOB_NAME, item_dir, yml)

    parser = PlatformJobParser(
        item_dir / f"{PLATFORM_JOB_NAME}.yml",
        [MarketplaceVersions.PLATFORM],
        pack_supported_modules=[],
    )
    assert {error.field_name for error in parser.structure_errors} == {
        ("id",),
        ("name",),
    }


_MISSING = object()


@pytest.mark.parametrize(
    "fromversion, expected",
    [
        pytest.param(_MISSING, "8.15.0", id="missing key defaults to 8.15.0"),
        pytest.param("8.16.0", "8.16.0", id="explicit value kept"),
        pytest.param(None, "8.15.0", id="null defaults to 8.15.0"),
        pytest.param("", "8.15.0", id="empty string defaults to 8.15.0"),
    ],
)
def test_platform_job_parser_default_fromversion(repo: Repo, fromversion, expected):
    """
    Given:
        - A Platform Job item whose `fromversion` is missing, explicit, null or empty.
    When:
        - Parsing it.
    Then:
        - A missing, null or empty fromversion defaults to 8.15.0,
          and an explicit value wins.
    """
    pack = repo.create_pack("PlatformJobPack")
    item_dir = Path(pack.path) / PLATFORM_JOBS_DIR / PLATFORM_JOB_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in PLATFORM_JOB_YML.items() if k != "fromversion"}
    if fromversion is not _MISSING:
        yml["fromversion"] = fromversion
    pack._create_yaml_based(PLATFORM_JOB_NAME, item_dir, yml)

    parser = PlatformJobParser(
        item_dir / f"{PLATFORM_JOB_NAME}.yml", [MarketplaceVersions.PLATFORM], []
    )
    assert parser.fromversion == expected
    assert PlatformJob.from_orm(parser).fromversion == expected


def test_platform_job_missing_name_reported_by_st110(repo: Repo):
    """
    Given:
        - A Platform Job item missing the root `name`.
    When:
        - Running the ST110 SchemaValidator on its parser (a model cannot be
          built without `name`, like the other ST110 missing-field tests).
    Then:
        - Exactly one "field required" result is returned for `name`.
    """
    pack = repo.create_pack("PlatformJobPack")
    item_dir = Path(pack.path) / PLATFORM_JOBS_DIR / PLATFORM_JOB_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in PLATFORM_JOB_YML.items() if k != "name"}
    pack._create_yaml_based(PLATFORM_JOB_NAME, item_dir, yml)

    parser = PlatformJobParser(
        item_dir / f"{PLATFORM_JOB_NAME}.yml", [MarketplaceVersions.PLATFORM], []
    )
    results = SchemaValidator().obtain_invalid_content_items([parser])
    assert len(results) == 1
    assert (
        results[0].message
        == f"Structure error (value_error.missing) in field name of {PLATFORM_JOB_NAME}.yml:"
        " The field name is required but missing"
    )


def test_platform_job_upload_constants():
    """
    Then:
        - PlatformJob is neither excluded from upload nor flagged as unsupported.
    """
    assert ContentType.PLATFORM_JOB not in CONTENT_TYPES_EXCLUDED_FROM_UPLOAD
    assert ContentType.PLATFORM_JOB not in CONTENT_TYPES_NOT_SUPPORTED_IN_UPLOAD


def test_platform_job_not_individually_uploadable(repo: Repo, mocker):
    """
    Given:
        - A Platform Job item.
    When:
        - Uploading it on its own, and uploading its pack item-by-item (no zip)
          to the platform marketplace.
    Then:
        - NotIndivitudallyUploadableException is raised (must be uploaded zipped),
          and the client is never called.
    """
    pack, item_path = _create_platform_job(repo)
    client = mocker.MagicMock()

    item = PlatformJob.from_orm(
        PlatformJobParser(item_path, [MarketplaceVersions.PLATFORM], [])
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


def test_platform_job_zipped_pack_upload(repo: Repo, tmp_path: Path, mocker):
    """
    Given:
        - A pack with a Platform Job item.
    When:
        - Uploading the pack zipped to the platform marketplace (client mocked).
    Then:
        - The uploaded pack zip contains PlatformJobs/platformjob-<name>.yml.
    """
    pack, _ = _create_platform_job(repo)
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
    assert f"{PLATFORM_JOBS_DIR}/platformjob-{PLATFORM_JOB_NAME}.yml" in uploaded_names


def test_platform_job_agent_dependency(repo: Repo):
    """
    Given:
        - A Platform Job item whose metadata references an agent and a prompt.
    When:
        - Parsing it.
    Then:
        - An optional USES_BY_ID relationship to the agent (AgentixAgent) is created,
          and no relationship is created for the prompt.
    """
    _, item_path = _create_platform_job(repo)
    parser = PlatformJobParser(item_path, [MarketplaceVersions.PLATFORM], [])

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
def test_platform_job_agent_dependency_skipped(repo: Repo, metadata):
    """
    Given:
        - A Platform Job item whose metadata has no usable `agent_id`.
    When:
        - Parsing it.
    Then:
        - No dependency relationship is created.
    """
    pack = repo.create_pack("PlatformJobPack")
    item_dir = Path(pack.path) / PLATFORM_JOBS_DIR / PLATFORM_JOB_NAME
    item_dir.mkdir(parents=True)
    yml = {k: v for k, v in PLATFORM_JOB_YML.items() if k != "metadata"}
    if metadata is not None:
        yml["metadata"] = metadata
    pack._create_yaml_based(PLATFORM_JOB_NAME, item_dir, yml)

    parser = PlatformJobParser(
        item_dir / f"{PLATFORM_JOB_NAME}.yml", [MarketplaceVersions.PLATFORM], []
    )
    assert not parser.relationships.get(RelationshipType.USES_BY_ID)


def test_platform_job_format_resets_root_version(repo: Repo, mocker):
    """
    Given:
        - A Platform Job YAML with a non-default root version.
    When:
        - Running the platformjob formatter on it.
    Then:
        - It succeeds, the required keys survive, version is reset to -1 at the
          root and no commonfields is added. Format keeps only the minimal
          schema keys; jobs are produced by agentix-content, not formatted.
    """
    mocker.patch.object(update_generic, "get_remote_file", return_value={})
    pack = repo.create_pack("PlatformJobPack")
    item_dir = Path(pack.path) / PLATFORM_JOBS_DIR / PLATFORM_JOB_NAME
    item_dir.mkdir(parents=True)
    pack._create_yaml_based(
        PLATFORM_JOB_NAME, item_dir, {**PLATFORM_JOB_YML, "version": 3}
    )
    item_path = item_dir / f"{PLATFORM_JOB_NAME}.yml"

    formatter = GenericAgentixFormat(
        input=str(item_path), path=PLATFORM_JOB_SCHEMA_PATH, assume_answer=True
    )
    assert formatter.run_format() == SUCCESS_RETURN_CODE

    data = get_yaml(item_path)
    for key in ("id", "name", "jobType"):
        assert data[key] == PLATFORM_JOB_YML[key], key
    assert data["version"] == -1
    assert "commonfields" not in data


def test_platform_job_format_module_mapping():
    """
    Then:
        - The platformjob file type is formatted by GenericAgentixFormat,
          like the other Agentix types.
    """
    assert (
        FILE_TYPE_AND_LINKED_CLASS[FileType.PLATFORM_JOB.value] is GenericAgentixFormat
    )


def test_platform_job_schema_validates_minimal_job(repo: Repo):
    """
    Given:
        - A Platform Job with only the required keys and the CI-injected flag.
    When:
        - Validating it against the platformjob.yml pykwalify schema.
    Then:
        - It is valid, so the schema file is well formed and requires only
          the fields StrictPlatformJob requires.
    """
    from pykwalify.core import Core

    pack = repo.create_pack("PlatformJobPack")
    item_dir = Path(pack.path) / PLATFORM_JOBS_DIR / PLATFORM_JOB_NAME
    item_dir.mkdir(parents=True)
    minimal = {k: PLATFORM_JOB_YML[k] for k in ("id", "version", "name", "jobType")}
    pack._create_yaml_based(
        PLATFORM_JOB_NAME, item_dir, {**minimal, "is_content_private": True}
    )
    Core(
        source_file=str(item_dir / f"{PLATFORM_JOB_NAME}.yml"),
        schema_files=[PLATFORM_JOB_SCHEMA_PATH],
    ).validate(raise_exception=True)


@pytest.mark.parametrize("git_status", [GitStatuses.MODIFIED, GitStatuses.ADDED, None])
def test_platform_job_should_skip_rn_check(repo: Repo, git_status):
    """
    Given:
        - A Platform Job item with any git status.
    When:
        - Running should_skip_rn_check.
    Then:
        - The RN check is skipped (like other Agentix items).
    """
    _, item_path = _create_platform_job(repo)
    item = PlatformJob.from_orm(
        PlatformJobParser(item_path, [MarketplaceVersions.PLATFORM], [])
    )
    item.git_status = git_status
    assert should_skip_rn_check(item) is True


def test_platform_job_run_format_on_file_skips_legacy_validate(repo: Repo, mocker):
    """
    Given:
        - A Platform Job item.
    When:
        - Running format through run_format_on_file with validation requested
          (the `demisto-sdk format` default).
    Then:
        - Format succeeds without errors (the legacy validate, which does not
          support platformjob, is skipped like for Agentix items) and keeps
          the required keys.
    """
    mocker.patch.object(update_generic, "get_remote_file", return_value={})
    _, item_path = _create_platform_job(repo)

    info, errors, skipped = run_format_on_file(
        str(item_path),
        FileType.PLATFORM_JOB.value,
        from_version="",
        interactive=False,
        no_validate=False,
        assume_answer=True,
    )
    assert info
    assert not errors
    data = get_yaml(item_path)
    for key in ("id", "version", "name", "jobType"):
        assert data[key] == PLATFORM_JOB_YML[key], key


def test_platform_job_without_agent_id_parses_without_dependency(repo: Repo):
    """
    Given:
        - A Platform Job (ai_soc) whose `metadata` has no `agent_id` or `prompt_id`.
    When:
        - Parsing it, building the model and running the ST110 SchemaValidator.
    Then:
        - It parses with no dependency relationship and no error is reported.
    """
    pack = repo.create_pack("PlatformJobPack")
    item_dir = Path(pack.path) / PLATFORM_JOBS_DIR / PLATFORM_JOB_NAME
    item_dir.mkdir(parents=True)
    yml = {
        "id": "job-ai-soc",
        "version": -1,
        "name": "AI SOC",
        "jobType": "ai_soc",
        "entityType": "ai_flow",
        "entityId": "x",
        "uniquenessKey": "ai_soc_CaseFollowup",
        "metadata": {},
    }
    pack._create_yaml_based(PLATFORM_JOB_NAME, item_dir, yml)

    parser = PlatformJobParser(
        item_dir / f"{PLATFORM_JOB_NAME}.yml", [MarketplaceVersions.PLATFORM], []
    )
    assert not parser.relationships.get(RelationshipType.USES_BY_ID)
    assert PlatformJob.from_orm(parser).object_id == "job-ai-soc"
    assert not SchemaValidator().obtain_invalid_content_items([parser])


def test_platform_jobs_folder_detected_and_agentix_jobs_not():
    """
    Given:
        - A path under `PlatformJobs/` and one under the old `AgentixJobs/` folder.
    When:
        - Running find_type_by_path on them.
    Then:
        - Only the `PlatformJobs` path is detected as FileType.PLATFORM_JOB.
    """
    assert (
        find_type_by_path(Path("Packs/P/PlatformJobs/X/X.yml")) == FileType.PLATFORM_JOB
    )
    assert (
        find_type_by_path(Path("Packs/P/AgentixJobs/X/X.yml")) != FileType.PLATFORM_JOB
    )
