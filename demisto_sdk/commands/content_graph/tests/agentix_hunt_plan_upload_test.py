"""prepare-content, Pack.dump, upload, zip, format and TestSuite coverage for AgentixHuntPlan."""

import zipfile
from pathlib import Path
from typing import Optional

import pytest

from demisto_sdk.commands.common.constants import (
    AGENTIX_HUNT_PLAN_DIR,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.handlers import DEFAULT_YAML_HANDLER as yaml
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.agentix_hunt_plan import (
    AgentixHuntPlan,
)
from demisto_sdk.commands.content_graph.objects.pack import Pack as PackModel
from demisto_sdk.commands.content_graph.parsers.pack import PackParser
from demisto_sdk.commands.content_graph.tests.test_tools import load_yaml
from TestSuite.pack import Pack
from TestSuite.repo import Repo
from TestSuite.test_tools import ChangeCWD

ITEM_NAME = "RmmAbuseDiscovery"
TEST_DATA = Path(__file__).parent / "test_data"


def _body() -> str:
    return (TEST_DATA / "agentix_hunt_plan_huntplan.md").read_text()


EXPECTED_KEYS = [
    "id",
    "version",
    "name",
    "description",
    "fromversion",
    "supportedModules",
    "marketplaces",
    "content",
]


def _assert_unified(unified: dict, content: Optional[str] = None) -> None:
    """Assert the flat unified shape: root id/version first, no commonfields/sub_type, content last."""
    assert list(unified) == EXPECTED_KEYS
    assert unified["id"] == "rmm-abuse-discovery"
    assert unified["version"] == -1
    assert unified["name"] == "RMM Abuse Discovery"
    assert unified["description"].startswith("Find which remote monitoring")
    assert unified["fromversion"] == "8.15.0"
    assert unified["marketplaces"] == ["platform"]
    assert unified["content"] == (_body().strip() if content is None else content)
    assert "commonfields" not in unified
    assert "sub_type" not in unified


@pytest.fixture
def agentix_hunt_plan_pack(repo: Repo, mocker) -> Pack:
    """A pack with one AgentixHuntPlan built from the graph test data (item + _huntplan.md)."""
    mocker.patch.object(PackParser, "parse_ignored_errors", return_value={})
    pack = repo.create_pack("HuntPack")
    pack.pack_metadata.update({"marketplaces": ["platform"]})
    pack.create_agentix_hunt_plan(
        name=ITEM_NAME,
        yml=load_yaml("agentix_hunt_plan.yml"),
        hunt_plan_content=_body(),
    )
    return pack


def _pack_model(pack: Pack) -> PackModel:
    return PackModel.from_orm(PackParser(Path(pack.path)))


def _only_agentix_hunt_plan(pack: Pack) -> AgentixHuntPlan:
    items = _pack_model(pack).content_items.agentix_hunt_plan
    assert len(items) == 1
    return items[0]


def test_testsuite_pack_parses_one_agentix_hunt_plan(
    agentix_hunt_plan_pack: Pack,
):
    """
    Given: a TestSuite pack created with create_agentix_hunt_plan (item YAML + _huntplan.md).
    When: parsing the pack into the graph model.
    Then: exactly one AgentixHuntPlan is parsed, from the item YAML, and nothing else.
    """
    pack_model = _pack_model(agentix_hunt_plan_pack)

    items = list(pack_model.content_items)
    assert [item.content_type for item in items] == [ContentType.AGENTIX_HUNT_PLAN]
    assert items[0].object_id == "rmm-abuse-discovery"
    assert items[0].path.name == f"{ITEM_NAME}.yml"
    assert items[0].content == _body().strip()
    assert Path(
        agentix_hunt_plan_pack.agentix_hunt_plans[0].hunt_plan_content_file.path
    ).exists()


def test_testsuite_default_agentix_hunt_plan_parses(repo: Repo):
    """
    Given: a TestSuite AgentixHuntPlan filled from the default assets.
    When: parsing it.
    Then: it is a valid AgentixHuntPlan with no structure errors, an existing side file and its content.
    """
    agentix_hunt_plan = repo.create_pack("DefaultHunt").create_agentix_hunt_plan()
    agentix_hunt_plan.create_default_agentix_hunt_plan()

    model = agentix_hunt_plan.object
    assert isinstance(model, AgentixHuntPlan)
    assert model.object_id == "sample-agentix-hunt-plan"
    assert model.name == "Sample Agentix Hunt Plan"
    assert model.content.startswith("## Objective")
    assert not model.structure_errors
    assert model.hunt_plan_content_file.exist


def test_prepare_for_upload_merges_markdown_into_content(agentix_hunt_plan_pack: Pack):
    """
    Given: an AgentixHuntPlan with a _huntplan.md body.
    When: calling prepare_for_upload for the platform marketplace.
    Then: the item is flat (root id/version, no sub_type) with the stripped Markdown under ``content``, last.
    """
    data = _only_agentix_hunt_plan(agentix_hunt_plan_pack).prepare_for_upload(
        MarketplaceVersions.PLATFORM
    )

    _assert_unified(data)


def test_prepare_for_upload_strips_legacy_sub_type(repo: Repo, mocker):
    """
    Given: an old built wrapper YAML that still has ``sub_type: huntplan`` (any value).
    When: calling prepare_for_upload.
    Then: it is accepted and ``sub_type`` is dropped from the flat output.
    """
    mocker.patch.object(PackParser, "parse_ignored_errors", return_value={})
    yml = load_yaml("agentix_hunt_plan.yml")
    yml["sub_type"] = "huntplan"
    pack = repo.create_pack("LegacySubType")
    pack.create_agentix_hunt_plan(name=ITEM_NAME, yml=yml, hunt_plan_content=_body())
    item = _only_agentix_hunt_plan(pack)
    assert not item.structure_errors

    _assert_unified(item.prepare_for_upload(MarketplaceVersions.PLATFORM))


def test_prepare_for_upload_keeps_toversion_and_extra_keys_in_order(
    agentix_hunt_plan_pack: Pack,
):
    """
    Given: a wrapper with toversion, internal and tags placed before commonfields.
    When: calling prepare_for_upload.
    Then: toversion follows fromversion, other keys keep their relative order, content is last.
    """
    item = _only_agentix_hunt_plan(agentix_hunt_plan_pack)
    original = dict(item.data)
    item.data.clear()
    item.data.update({"internal": True, "tags": ["t"], "toversion": "99.99.99"})
    item.data.update(original)

    data = item.prepare_for_upload(MarketplaceVersions.PLATFORM)

    assert list(data) == [
        "id",
        "version",
        "name",
        "description",
        "fromversion",
        "toversion",
        "internal",
        "tags",
        "supportedModules",
        "marketplaces",
        "content",
    ]


def test_prepare_for_upload_requires_commonfields_id(agentix_hunt_plan_pack: Pack):
    """
    Given: a wrapper whose commonfields has no id.
    When: calling prepare_for_upload.
    Then: a clear ValueError is raised instead of emitting a null id.
    """
    item = _only_agentix_hunt_plan(agentix_hunt_plan_pack)
    item.data["commonfields"] = {"version": -1}

    with pytest.raises(ValueError, match="'commonfields.id' is missing"):
        item.prepare_for_upload(MarketplaceVersions.PLATFORM)


def test_prepare_for_upload_without_side_file(repo: Repo, mocker):
    """
    Given: an AgentixHuntPlan without a _huntplan.md file.
    When: calling prepare_for_upload.
    Then: the item is prepared with an empty ``content`` (no error), like a skill.
    """
    mocker.patch.object(PackParser, "parse_ignored_errors", return_value={})
    pack = repo.create_pack("NoSideFile")
    pack.create_agentix_hunt_plan(
        name=ITEM_NAME, yml=load_yaml("agentix_hunt_plan.yml")
    )

    data = _only_agentix_hunt_plan(pack).prepare_for_upload(
        MarketplaceVersions.PLATFORM
    )

    _assert_unified(data, content="")


def test_prepare_upload_manager_single_item(
    agentix_hunt_plan_pack: Pack, tmp_path: Path, mocker
):
    """
    Given: the path of an AgentixHuntPlan item YAML.
    When: running prepare-content (PrepareUploadManager) on it.
    Then: one unified file named agentixhuntplan-<Name>.yml is written, holding the unified item.
    """
    from demisto_sdk.commands.content_graph.objects import content_item
    from demisto_sdk.commands.prepare_content.prepare_upload_manager import (
        PrepareUploadManager,
    )

    # The item finds its pack under CONTENT_PATH; point it at the TestSuite repo
    mocker.patch.object(
        content_item, "CONTENT_PATH", Path(agentix_hunt_plan_pack.repo_path)
    )
    item = agentix_hunt_plan_pack.agentix_hunt_plans[0]
    with ChangeCWD(agentix_hunt_plan_pack.repo_path):
        output = PrepareUploadManager.prepare_for_upload(
            Path(item.path),
            output=tmp_path,
            marketplace=MarketplaceVersions.PLATFORM,
        )

    assert output == tmp_path / f"agentixhuntplan-{ITEM_NAME}.yml"
    unified = yaml.load(output.read_text())
    _assert_unified(unified)


def test_pack_dump_writes_one_unified_item(
    agentix_hunt_plan_pack: Pack, tmp_path: Path
):
    """
    Given: a pack with one AgentixHuntPlan (item YAML + _huntplan.md).
    When: dumping the pack, as prepare-content and the zipped upload do.
    Then: the AgentixHuntPlan folder holds exactly one unified item file,
          agentixhuntplan-<Name>.yml, holding the unified item; the side file is not dumped on
          its own anywhere.
    """
    output = tmp_path / "out"

    _pack_model(agentix_hunt_plan_pack).dump(output, MarketplaceVersions.PLATFORM)

    dumped = sorted(p.name for p in (output / AGENTIX_HUNT_PLAN_DIR).iterdir())
    assert dumped == [f"agentixhuntplan-{ITEM_NAME}.yml"]
    assert not [p for p in output.rglob("*_huntplan.md")]
    unified = yaml.load((output / AGENTIX_HUNT_PLAN_DIR / dumped[0]).read_text())
    _assert_unified(unified)


def test_zip_upload_includes_only_unified_item(
    agentix_hunt_plan_pack: Pack, tmp_path: Path, mocker
):
    """
    Given: a pack with one AgentixHuntPlan.
    When: uploading the pack zipped (``upload -z``), with the server call mocked.
    Then: the uploaded zip has the unified item under AgentixHuntPlan/ and no
          _huntplan.md.
    """
    from demisto_sdk.commands.content_graph.objects import pack as pack_module

    uploaded = {}
    unified_name = f"{AGENTIX_HUNT_PLAN_DIR}/agentixhuntplan-{ITEM_NAME}.yml"

    def _fake_upload_zip(path: Path, **kwargs) -> bool:
        with zipfile.ZipFile(path) as zip_file:
            uploaded["names"] = zip_file.namelist()
            if unified_name in uploaded["names"]:
                uploaded["unified"] = yaml.load(zip_file.read(unified_name).decode())
        return True

    mocker.patch.object(pack_module, "upload_zip", side_effect=_fake_upload_zip)
    pack_model = _pack_model(agentix_hunt_plan_pack)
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
        if AGENTIX_HUNT_PLAN_DIR in n and not n.endswith("/")
    ]
    assert hunt_files == [unified_name]
    assert not [n for n in uploaded["names"] if n.endswith("_huntplan.md")]
    _assert_unified(uploaded["unified"])


def test_agentix_hunt_plan_content_type_names():
    """
    Given: the AgentixHuntPlan content type.
    When: reading its value, server name (unified file prefix), metadata name, display name
          and pack folder.
    Then: the server name is the plain ``value.lower()`` (no override), it appears exactly once
          in ``server_names()``, and the pack folder is the singular ``AgentixHuntPlan``.
    """
    content_type = ContentType.AGENTIX_HUNT_PLAN

    assert content_type.value == "AgentixHuntPlan"
    assert content_type.server_name == "agentixhuntplan" == content_type.value.lower()
    assert ContentType.server_names().count("agentixhuntplan") == 1
    assert content_type.metadata_name == "agentixhuntplan"
    assert content_type.metadata_display_name == "Agentix Hunt Plan"
    assert AGENTIX_HUNT_PLAN_DIR == "AgentixHuntPlan"
    assert content_type.as_folder == "AgentixHuntPlan"


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(
            Path(f"Packs/P/AgentixHuntPlan/{ITEM_NAME}/{ITEM_NAME}.yml"),
            id="item file under Packs",
        ),
        pytest.param(
            Path(f"Packs/P/AgentixHuntPlan/{ITEM_NAME}"), id="item folder under Packs"
        ),
        pytest.param(
            Path(f"out/AgentixHuntPlan/{ITEM_NAME}/{ITEM_NAME}.yml"),
            id="item file outside Packs",
        ),
    ],
)
def test_content_type_by_path(path: Path):
    """
    Given: a path under the singular AgentixHuntPlan folder.
    When: resolving ContentType.by_path.
    Then: it is AGENTIX_HUNT_PLAN.
    """
    assert ContentType.by_path(path) == ContentType.AGENTIX_HUNT_PLAN


def test_rn_header_round_trip():
    """
    Given: the AgentixHuntPlan content type and the "Hunt Plans" release-notes header.
    When: converting in both directions.
    Then: the header is "Hunt Plans" and it maps back to AGENTIX_HUNT_PLAN (also in the
          FileType RN header maps).
    """
    from demisto_sdk.commands.common.constants import (
        FILE_TYPE_BY_RN_HEADER,
        RN_HEADER_BY_FILE_TYPE,
        FileType,
    )

    assert ContentType.AGENTIX_HUNT_PLAN.as_rn_header == "Hunt Plans"
    assert (
        ContentType.convert_header_to_content_type("Hunt Plans")
        == ContentType.AGENTIX_HUNT_PLAN
    )
    assert RN_HEADER_BY_FILE_TYPE[FileType.AGENTIX_HUNT_PLAN] == "Hunt Plans"
    assert FILE_TYPE_BY_RN_HEADER["Hunt Plans"] == FileType.AGENTIX_HUNT_PLAN


@pytest.mark.parametrize(
    "file_name",
    [
        pytest.param(f"{ITEM_NAME}.yml", id="source item name"),
        pytest.param(f"agentixhuntplan-{ITEM_NAME}.yml", id="already prefixed"),
    ],
)
def test_normalize_name_uses_agentixhuntplan_prefix(
    agentix_hunt_plan_pack: Pack, file_name: str
):
    """
    Given: an AgentixHuntPlan whose file is the source <Name>.yml or an already
           unified agentixhuntplan-<Name>.yml.
    When: reading normalize_name.
    Then: it is agentixhuntplan-<Name>.yml in both cases (prefixed once, never doubled).
    """
    item = _only_agentix_hunt_plan(agentix_hunt_plan_pack)
    item.path = item.path.with_name(file_name)

    assert item.normalize_name == f"agentixhuntplan-{ITEM_NAME}.yml"


def test_single_item_upload_is_zip_only(agentix_hunt_plan_pack: Pack):
    """
    Given: an AgentixHuntPlan.
    When: uploading it as a single item (no -z), like AgentixSkill.
    Then: it raises NotImplementedError: no per-item server endpoint exists, so it is zip-only.
    """
    item = _only_agentix_hunt_plan(agentix_hunt_plan_pack)

    with pytest.raises(NotImplementedError):
        item._upload(client=None, marketplace=MarketplaceVersions.PLATFORM)


def test_upload_entity_dir_skips_side_file(tmp_path: Path):
    """
    Given: an item folder under AgentixHuntPlan holding <Name>.yml and <Name>_huntplan.md.
    When: uploading that folder as an entity dir.
    Then: only <Name>.yml is passed on; the Markdown body is never uploaded alone (like _skill.md).
    """
    from unittest.mock import patch

    from demisto_sdk.commands.upload.uploader import Uploader

    item_dir = tmp_path / "Packs" / "P" / AGENTIX_HUNT_PLAN_DIR / ITEM_NAME
    item_dir.mkdir(parents=True)
    (item_dir / f"{ITEM_NAME}.yml").write_text("name: x\n")
    (item_dir / f"{ITEM_NAME}_huntplan.md").write_text("## Body\n")

    uploader = Uploader.__new__(Uploader)
    with patch.object(Uploader, "_upload_single", return_value=True) as upload_single:
        assert uploader._upload_entity_dir(item_dir)

    assert [call.args[0].name for call in upload_single.call_args_list] == [
        f"{ITEM_NAME}.yml"
    ]


def test_format_registration():
    """
    Given: the format type mapping.
    Then: agentixhuntplan uses GenericAgentixFormat and has a format schema.
    """
    from demisto_sdk.commands.common.constants import FileType
    from demisto_sdk.commands.format.format_module import FILE_TYPE_AND_LINKED_CLASS
    from demisto_sdk.commands.format.update_generic_agentix import (
        GenericAgentixFormat,
    )

    file_type = FileType.AGENTIX_HUNT_PLAN.value
    assert FILE_TYPE_AND_LINKED_CLASS[file_type] is GenericAgentixFormat
    schema = Path(__file__).parents[2] / "common" / "schemas" / f"{file_type}.yml"
    assert schema.exists()


def test_format_keeps_item_fields_and_drops_unknown(agentix_hunt_plan_pack: Pack):
    """
    Given: an AgentixHuntPlan item YAML with an unknown key, and its _huntplan.md.
    When: running format on the item YAML.
    Then: format succeeds, keeps the item fields, drops the unknown key, and leaves the side
          file untouched.
    """
    from demisto_sdk.commands.format.format_module import run_format_on_file

    item = agentix_hunt_plan_pack.agentix_hunt_plans[0]
    item.update({"bogus_key": 1})
    side_file_before = Path(item.hunt_plan_content_file.path).read_text()

    info, errors, _ = run_format_on_file(
        input=str(item.path),
        file_type="agentixhuntplan",
        from_version="",
        interactive=False,
        no_validate=True,
        assume_answer=True,
    )

    assert not errors
    assert any("Format Status" in line and "Success" in line for line in info)
    formatted = item.read_dict()
    assert "bogus_key" not in formatted
    assert "sub_type" not in formatted
    assert formatted["commonfields"] == {"id": "rmm-abuse-discovery", "version": -1}
    assert formatted["description"].startswith("Find which remote monitoring")
    assert formatted["supportedModules"] == ["agentix", "xsiam"]
    assert Path(item.hunt_plan_content_file.path).read_text() == side_file_before
