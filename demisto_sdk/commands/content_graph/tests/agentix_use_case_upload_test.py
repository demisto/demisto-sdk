"""prepare-content, Pack.dump, upload, zip, format and TestSuite coverage for AgentixUseCase."""

import zipfile
from pathlib import Path

import pytest

from demisto_sdk.commands.common.constants import (
    AGENTIX_USE_CASE_DIR,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.handlers import DEFAULT_YAML_HANDLER as yaml
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.agentix_use_case import (
    AgentixUseCase,
)
from demisto_sdk.commands.content_graph.objects.pack import Pack as PackModel
from demisto_sdk.commands.content_graph.parsers.pack import PackParser
from demisto_sdk.commands.content_graph.tests.test_tools import load_yaml
from TestSuite.pack import Pack
from TestSuite.repo import Repo
from TestSuite.test_tools import ChangeCWD

ITEM_NAME = "RmmAbuseDiscovery"
# Root key order of the flat unified item built from the graph test data.
FLAT_KEY_ORDER = [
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
    "objective",
    "in_scope",
    "sub_hypotheses_note",
    "sub_hypotheses",
    "investigation",
    "baselining",
]


def _expected_body() -> dict:
    """The test data body (it has no ``id``) without the ``name`` the flattening drops."""
    body = load_yaml("agentix_use_case_huntplan.yml")
    assert "id" not in body
    return {k: v for k, v in body.items() if k != "name"}


def _assert_flat(unified: dict) -> None:
    """Assert the unified item is flat, in key order, and carries the body values unchanged."""
    assert list(unified) == FLAT_KEY_ORDER
    assert "commonfields" not in unified
    assert "content" not in unified
    assert unified["id"] == "rmm-abuse-discovery"
    assert unified["version"] == -1
    assert unified["name"] == "RMM Abuse Discovery"
    assert unified["sub_type"] == "huntplan"
    assert {k: unified[k] for k in _expected_body()} == _expected_body()


@pytest.fixture
def agentix_use_case_pack(repo: Repo, mocker) -> Pack:
    """A pack with one AgentixUseCase built from the graph test data (item + side file)."""
    mocker.patch.object(PackParser, "parse_ignored_errors", return_value={})
    pack = repo.create_pack("HuntPack")
    pack.pack_metadata.update({"marketplaces": ["platform"]})
    pack.create_agentix_use_case(
        name=ITEM_NAME,
        yml=load_yaml("agentix_use_case.yml"),
        use_case=load_yaml("agentix_use_case_huntplan.yml"),
    )
    return pack


def _pack_model(pack: Pack) -> PackModel:
    return PackModel.from_orm(PackParser(Path(pack.path)))


def _only_agentix_use_case(pack: Pack) -> AgentixUseCase:
    items = _pack_model(pack).content_items.agentix_use_case
    assert len(items) == 1
    return items[0]


def test_testsuite_pack_parses_one_agentix_use_case(
    agentix_use_case_pack: Pack,
):
    """
    Given: a TestSuite pack created with create_agentix_use_case (item YAML + _huntplan.yml).
    When: parsing the pack into the graph model.
    Then: exactly one AgentixUseCase is parsed, from the item YAML, and nothing else.
    """
    pack_model = _pack_model(agentix_use_case_pack)

    items = list(pack_model.content_items)
    assert [item.content_type for item in items] == [ContentType.AGENTIX_USE_CASE]
    assert items[0].object_id == "rmm-abuse-discovery"
    assert items[0].path.name == f"{ITEM_NAME}.yml"
    assert agentix_use_case_pack.agentix_use_cases[0].use_case_path.exists()


def test_testsuite_default_agentix_use_case_parses(repo: Repo):
    """
    Given: a TestSuite AgentixUseCase filled from the default assets.
    When: parsing it.
    Then: it is a valid AgentixUseCase with no structure errors and an existing side file.
    """
    agentix_use_case = repo.create_pack("DefaultHunt").create_agentix_use_case()
    agentix_use_case.create_default_agentix_use_case()

    model = agentix_use_case.object
    assert isinstance(model, AgentixUseCase)
    assert model.object_id == "sample-agentix-use-case"
    assert model.name == "Sample Agentix Use Case"
    assert model.sub_type == "huntplan"
    assert not model.structure_errors
    assert model.agentix_use_case_content_file.exist
    assert agentix_use_case.read_use_case()["name"] == "sample-agentix-use-case"


def test_prepare_for_upload_flattens_use_case(agentix_use_case_pack: Pack):
    """
    Given: an AgentixUseCase with a _huntplan.yml side file without ``id``.
    When: calling prepare_for_upload for the platform marketplace.
    Then: one flat mapping: root id (from ``commonfields.id``)/version, sub_type, the item
          fields, then the body keys without the body name; no ``commonfields`` or ``content``.
    """
    data = _only_agentix_use_case(agentix_use_case_pack).prepare_for_upload(
        MarketplaceVersions.PLATFORM
    )

    _assert_flat(data)
    assert data["sub_hypotheses"][0]["id"] == "rmm-process-inventory"


def test_prepare_for_upload_body_with_id_raises(agentix_use_case_pack: Pack):
    """
    Given: an AgentixUseCase whose _huntplan.yml side file defines ``id``.
    When: calling prepare_for_upload.
    Then: a ValueError naming the side file is raised: the body must not define ``id``.
    """
    use_case = agentix_use_case_pack.agentix_use_cases[0]
    use_case.write_use_case({"id": "some-id", **use_case.read_use_case()})

    with pytest.raises(ValueError) as error:
        _only_agentix_use_case(agentix_use_case_pack).prepare_for_upload(
            MarketplaceVersions.PLATFORM
        )

    assert str(use_case.use_case_path) in str(error.value)
    assert "must not define 'id'" in str(error.value)


def test_prepare_for_upload_without_side_file(repo: Repo, mocker):
    """
    Given: an AgentixUseCase without a _huntplan.yml side file.
    When: calling prepare_for_upload.
    Then: the flat item is prepared without body keys, ``content`` or ``commonfields`` (no error).
    """
    mocker.patch.object(PackParser, "parse_ignored_errors", return_value={})
    pack = repo.create_pack("NoSideFile")
    pack.create_agentix_use_case(name=ITEM_NAME, yml=load_yaml("agentix_use_case.yml"))

    data = _only_agentix_use_case(pack).prepare_for_upload(MarketplaceVersions.PLATFORM)

    assert "content" not in data
    assert "commonfields" not in data
    assert data["id"] == "rmm-abuse-discovery"
    assert data["name"] == "RMM Abuse Discovery"
    assert data["sub_type"] == "huntplan"
    assert "origin" not in data


def test_prepare_upload_manager_single_item(
    agentix_use_case_pack: Pack, tmp_path: Path, mocker
):
    """
    Given: the path of an AgentixUseCase item YAML.
    When: running prepare-content (PrepareUploadManager) on it.
    Then: one unified file named agentixusecase-<Name>.yml is written, holding the flat item.
    """
    from demisto_sdk.commands.content_graph.objects import content_item
    from demisto_sdk.commands.prepare_content.prepare_upload_manager import (
        PrepareUploadManager,
    )

    # The item finds its pack under CONTENT_PATH; point it at the TestSuite repo
    mocker.patch.object(
        content_item, "CONTENT_PATH", Path(agentix_use_case_pack.repo_path)
    )
    item = agentix_use_case_pack.agentix_use_cases[0]
    with ChangeCWD(agentix_use_case_pack.repo_path):
        output = PrepareUploadManager.prepare_for_upload(
            Path(item.path),
            output=tmp_path,
            marketplace=MarketplaceVersions.PLATFORM,
        )

    assert output == tmp_path / f"agentixusecase-{ITEM_NAME}.yml"
    unified = yaml.load(output.read_text())
    _assert_flat(unified)


def test_pack_dump_writes_one_unified_item(agentix_use_case_pack: Pack, tmp_path: Path):
    """
    Given: a pack with one AgentixUseCase (item YAML + _huntplan.yml).
    When: dumping the pack, as prepare-content and the zipped upload do.
    Then: the AgentixUseCase folder holds exactly one unified item file,
          agentixusecase-<Name>.yml, holding the flat item; the side file is not dumped on
          its own anywhere.
    """
    output = tmp_path / "out"

    _pack_model(agentix_use_case_pack).dump(output, MarketplaceVersions.PLATFORM)

    dumped = sorted(p.name for p in (output / AGENTIX_USE_CASE_DIR).iterdir())
    assert dumped == [f"agentixusecase-{ITEM_NAME}.yml"]
    assert not [p for p in output.rglob("*_huntplan.yml")]
    unified = yaml.load((output / AGENTIX_USE_CASE_DIR / dumped[0]).read_text())
    _assert_flat(unified)


def test_zip_upload_includes_only_unified_item(
    agentix_use_case_pack: Pack, tmp_path: Path, mocker
):
    """
    Given: a pack with one AgentixUseCase.
    When: uploading the pack zipped (``upload -z``), with the server call mocked.
    Then: the uploaded zip has the flat unified item under AgentixUseCase/ and no
          _huntplan.yml.
    """
    from demisto_sdk.commands.content_graph.objects import pack as pack_module

    uploaded = {}
    unified_name = f"{AGENTIX_USE_CASE_DIR}/agentixusecase-{ITEM_NAME}.yml"

    def _fake_upload_zip(path: Path, **kwargs) -> bool:
        with zipfile.ZipFile(path) as zip_file:
            uploaded["names"] = zip_file.namelist()
            if unified_name in uploaded["names"]:
                uploaded["unified"] = yaml.load(zip_file.read(unified_name).decode())
        return True

    mocker.patch.object(pack_module, "upload_zip", side_effect=_fake_upload_zip)
    pack_model = _pack_model(agentix_use_case_pack)
    mocker.patch.object(PackModel, "_format_metadata", return_value={})

    assert pack_model._zip_and_upload(
        client=mocker.MagicMock(),
        target_demisto_version=mocker.MagicMock(),
        skip_validations=False,
        marketplace=MarketplaceVersions.PLATFORM,
        destination_dir=tmp_path,
    )

    hunt_files = [
        n
        for n in uploaded["names"]
        if AGENTIX_USE_CASE_DIR in n and not n.endswith("/")
    ]
    assert hunt_files == [unified_name]
    assert not [n for n in uploaded["names"] if n.endswith("_huntplan.yml")]
    _assert_flat(uploaded["unified"])


def test_agentix_use_case_content_type_names():
    """
    Given: the AgentixUseCase content type.
    When: reading its value, server name (unified file prefix), metadata name, display name
          and pack folder.
    Then: the server name is the plain ``value.lower()`` (no override), it appears exactly once
          in ``server_names()``, and the pack folder is the singular ``AgentixUseCase``.
    """
    content_type = ContentType.AGENTIX_USE_CASE

    assert content_type.value == "AgentixUseCase"
    assert content_type.server_name == "agentixusecase" == content_type.value.lower()
    assert ContentType.server_names().count("agentixusecase") == 1
    assert content_type.metadata_name == "agentixusecase"
    assert content_type.metadata_display_name == "Agentix Use Case"
    assert AGENTIX_USE_CASE_DIR == "AgentixUseCase"
    assert content_type.as_folder == "AgentixUseCase"


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(
            Path(f"Packs/P/AgentixUseCase/{ITEM_NAME}/{ITEM_NAME}.yml"),
            id="item file under Packs",
        ),
        pytest.param(
            Path(f"Packs/P/AgentixUseCase/{ITEM_NAME}"), id="item folder under Packs"
        ),
        pytest.param(
            Path(f"out/AgentixUseCase/{ITEM_NAME}/{ITEM_NAME}.yml"),
            id="item file outside Packs",
        ),
    ],
)
def test_content_type_by_path(path: Path):
    """
    Given: a path under the singular AgentixUseCase folder.
    When: resolving ContentType.by_path.
    Then: it is AGENTIX_USE_CASE.
    """
    assert ContentType.by_path(path) == ContentType.AGENTIX_USE_CASE


def test_rn_header_round_trip():
    """
    Given: the AgentixUseCase content type and the "Use Cases" release-notes header.
    When: converting in both directions.
    Then: the header is "Use Cases" and it maps back to AGENTIX_USE_CASE (also in the
          FileType RN header maps).
    """
    from demisto_sdk.commands.common.constants import (
        FILE_TYPE_BY_RN_HEADER,
        RN_HEADER_BY_FILE_TYPE,
        FileType,
    )

    assert ContentType.AGENTIX_USE_CASE.as_rn_header == "Use Cases"
    assert (
        ContentType.convert_header_to_content_type("Use Cases")
        == ContentType.AGENTIX_USE_CASE
    )
    assert RN_HEADER_BY_FILE_TYPE[FileType.AGENTIX_USE_CASE] == "Use Cases"
    assert FILE_TYPE_BY_RN_HEADER["Use Cases"] == FileType.AGENTIX_USE_CASE


@pytest.mark.parametrize(
    "file_name",
    [
        pytest.param(f"{ITEM_NAME}.yml", id="source item name"),
        pytest.param(f"agentixusecase-{ITEM_NAME}.yml", id="already prefixed"),
    ],
)
def test_normalize_name_uses_agentixusecase_prefix(
    agentix_use_case_pack: Pack, file_name: str
):
    """
    Given: an AgentixUseCase whose file is the source <Name>.yml or an already
           unified agentixusecase-<Name>.yml.
    When: reading normalize_name.
    Then: it is agentixusecase-<Name>.yml in both cases (prefixed once, never doubled).
    """
    item = _only_agentix_use_case(agentix_use_case_pack)
    item.path = item.path.with_name(file_name)

    assert item.normalize_name == f"agentixusecase-{ITEM_NAME}.yml"


def test_single_item_upload_is_zip_only(agentix_use_case_pack: Pack):
    """
    Given: an AgentixUseCase.
    When: uploading it as a single item (no -z), like AgentixSkill.
    Then: it raises NotImplementedError: no per-item server endpoint exists, so it is zip-only.
    """
    item = _only_agentix_use_case(agentix_use_case_pack)

    with pytest.raises(NotImplementedError):
        item._upload(client=None, marketplace=MarketplaceVersions.PLATFORM)


@pytest.mark.parametrize(
    "side_file_name",
    [
        pytest.param(f"{ITEM_NAME}_huntplan.yml", id="side file .yml"),
        pytest.param(f"{ITEM_NAME}_huntplan.yaml", id="side file .yaml"),
        pytest.param(f"{ITEM_NAME}_HuntPlan.yml", id="side file mixed case"),
    ],
)
def test_upload_entity_dir_skips_side_file(tmp_path: Path, side_file_name: str):
    """
    Given: an item folder under AgentixUseCase holding <Name>.yml and a side file
           (any case, .yml or .yaml).
    When: uploading that folder as an entity dir.
    Then: only <Name>.yml is passed on; the side file is never uploaded on its own.
    """
    from unittest.mock import patch

    from demisto_sdk.commands.upload.uploader import Uploader

    item_dir = tmp_path / "Packs" / "P" / AGENTIX_USE_CASE_DIR / ITEM_NAME
    item_dir.mkdir(parents=True)
    (item_dir / f"{ITEM_NAME}.yml").write_text("name: x\n")
    (item_dir / side_file_name).write_text("name: x\n")

    uploader = Uploader.__new__(Uploader)
    with patch.object(Uploader, "_upload_single", return_value=True) as upload_single:
        assert uploader._upload_entity_dir(item_dir)

    assert [call.args[0].name for call in upload_single.call_args_list] == [
        f"{ITEM_NAME}.yml"
    ]


def test_upload_entity_dir_mismatched_name(tmp_path: Path):
    """
    Given: an item folder Foo/ under AgentixUseCase holding Bar.yml and Bar_huntplan.yml.
    When: uploading that folder as an entity dir.
    Then: the side file is skipped and Bar.yml is passed on, where _upload_single
          reports it (it is not a valid item), instead of being silently dropped.
    """
    from unittest.mock import patch

    from demisto_sdk.commands.upload.uploader import Uploader

    item_dir = tmp_path / "Packs" / "P" / AGENTIX_USE_CASE_DIR / "Foo"
    item_dir.mkdir(parents=True)
    (item_dir / "Bar.yml").write_text("name: x\n")
    (item_dir / "Bar_huntplan.yml").write_text("name: x\n")

    uploader = Uploader.__new__(Uploader)
    with patch.object(Uploader, "_upload_single", return_value=True) as upload_single:
        assert uploader._upload_entity_dir(item_dir)

    assert [call.args[0].name for call in upload_single.call_args_list] == ["Bar.yml"]


def test_format_registration():
    """
    Given: the format type mapping.
    Then: agentixusecase uses GenericAgentixFormat and has a format schema.
    """
    from demisto_sdk.commands.common.constants import FileType
    from demisto_sdk.commands.format.format_module import FILE_TYPE_AND_LINKED_CLASS
    from demisto_sdk.commands.format.update_generic_agentix import (
        GenericAgentixFormat,
    )

    file_type = FileType.AGENTIX_USE_CASE.value
    assert FILE_TYPE_AND_LINKED_CLASS[file_type] is GenericAgentixFormat
    schema = Path(__file__).parents[2] / "common" / "schemas" / f"{file_type}.yml"
    assert schema.exists()


def test_format_keeps_item_fields_and_drops_unknown(agentix_use_case_pack: Pack):
    """
    Given: an AgentixUseCase item YAML with an unknown key, and its _huntplan.yml.
    When: running format on the item YAML.
    Then: format succeeds, keeps the item fields, drops the unknown key, and leaves the side
          file untouched.
    """
    from demisto_sdk.commands.format.format_module import run_format_on_file

    item = agentix_use_case_pack.agentix_use_cases[0]
    item.update({"bogus_key": 1})
    side_file_before = item.use_case_path.read_text()

    info, errors, _ = run_format_on_file(
        input=str(item.path),
        file_type="agentixusecase",
        from_version="",
        interactive=False,
        no_validate=True,
        assume_answer=True,
    )

    assert not errors
    assert any("Format Status" in line and "Success" in line for line in info)
    formatted = item.read_dict()
    assert "bogus_key" not in formatted
    assert formatted["sub_type"] == "huntplan"
    assert formatted["commonfields"] == {"id": "rmm-abuse-discovery", "version": -1}
    assert formatted["description"].startswith("Find which remote monitoring")
    assert formatted["supportedModules"] == ["agentix", "xsiam"]
    assert item.use_case_path.read_text() == side_file_before
