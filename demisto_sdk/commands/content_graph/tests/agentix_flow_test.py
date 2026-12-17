import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from demisto_sdk.commands.common.constants import (
    AGENTIX_FLOW_ARTIFACT_KEY,
    FileType,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.tools import find_type, get_file
from demisto_sdk.commands.content_graph.objects import base_content, content_item
from demisto_sdk.commands.content_graph.objects.agentix_flow import AgentixFlow
from demisto_sdk.commands.content_graph.parsers.agentix_flow import (
    AgentixFlowParser,
)
from demisto_sdk.commands.prepare_content.prepare_upload_manager import (
    PrepareUploadManager,
)
from demisto_sdk.commands.upload.exceptions import NotIndivitudallyUploadableException
from TestSuite.pack import Pack

FLOW_NAME = "PhishingTriage"
FLOW_DATA: Dict[str, Any] = {
    "id": "phishing-triage",
    "version": -1,
    "name": "phishing-triage",
    "description": "Triage a reported phishing email.",
    "marketplaces": ["platform"],
}
SHIPPED_YML = f"agentixflow-{FLOW_NAME}.yml"
SHIPPED_ZIP = f"agentixflow-{FLOW_NAME}.zip"


@pytest.fixture(autouse=True)
def _content_path_is_the_test_repo(pack: Pack, monkeypatch):
    """Resolve the flow's pack (and its ``supportedModules``) from the test repo."""
    repo_path = Path(pack.path).parent.parent
    monkeypatch.setattr(content_item, "CONTENT_PATH", repo_path)
    monkeypatch.setattr(base_content, "CONTENT_PATH", repo_path)


def _is_neo4j_property_value(value) -> bool:
    """Neo4j node properties must be primitives or (homogeneous) lists of primitives."""
    primitives = (str, int, float, bool, type(None))
    if isinstance(value, primitives):
        return True
    if isinstance(value, (list, tuple, set)):
        return all(isinstance(v, primitives) for v in value)
    return False


def _parse(
    flow_dir: Path, pack_supported_modules: Optional[List[str]] = None
) -> AgentixFlow:
    parser = AgentixFlowParser(
        flow_dir,
        list(MarketplaceVersions),
        pack_supported_modules=pack_supported_modules or [],
    )
    return AgentixFlow.from_orm(parser)


def _dump(model: AgentixFlow, out_dir: Path) -> None:
    # Flows only ship to the platform marketplace.
    model.dump(out_dir, MarketplaceVersions.PLATFORM)


def _shipped_yml(out_dir: Path) -> dict:
    shipped = get_file(out_dir / SHIPPED_YML, keep_order=True)
    assert isinstance(shipped, dict)
    return shipped


def test_agentix_flow_to_dict_has_only_neo4j_compatible_values(pack: Pack):
    """
    Given:
        - An AgentixFlow (YAML + src/ code).
    When:
        - Converting the model to the dict used to create graph nodes.
    Then:
        - Every value is a type Neo4j accepts as a node property
          (regression: CypherTypeError in graph update), and no legacy
          ``definition`` data leaks into the node.
    """
    model = _parse(Path(pack.create_agentix_flow(FLOW_NAME, FLOW_DATA).path))

    node = model.to_dict()

    assert "definition" not in node
    non_primitive = {
        k: v for k, v in node.items() if k != "path" and not _is_neo4j_property_value(v)
    }
    assert not non_primitive


def test_agentix_flow_parser_minimal_yml(pack: Pack):
    """
    Given:
        - A minimal AgentixFlow yml (id, version, name, description) plus an
          unknown extra field.
    When:
        - Parsing it.
    Then:
        - ``object_id`` and ``display_name`` are populated, and the unknown
          field does not produce structure errors.
    """
    flow = pack.create_agentix_flow(
        FLOW_NAME, {**FLOW_DATA, "someFutureField": {"nested": True}}
    )
    parser = AgentixFlowParser(
        Path(flow.path), list(MarketplaceVersions), pack_supported_modules=[]
    )

    assert parser.object_id == FLOW_DATA["id"]
    assert parser.display_name == FLOW_DATA["name"]
    assert parser.description == FLOW_DATA["description"]
    assert not parser.structure_errors


def test_find_type_agentix_flow(pack: Pack):
    """
    Given:
        - An AgentixFlow yml under ``AgentixFlows/<F>/``.
    When:
        - Calling ``find_type``.
    Then:
        - ``FileType.AGENTIX_FLOW`` is returned.
    """
    flow = pack.create_agentix_flow(FLOW_NAME, FLOW_DATA)

    assert find_type(str(flow.path)) == FileType.AGENTIX_FLOW


@pytest.mark.parametrize(
    "rel_path, expected",
    [
        ("AgentixFlows/PhishingTriage/PhishingTriage.yml", True),
        ("AgentixFlows/agentixflow-PhishingTriage.yml", True),
        ("AgentixFlows/PhishingTriage/PhishingTriage_test.yml", False),
        ("AgentixFlows/PhishingTriage/src/config.yml", False),
        ("AgentixFlows/PhishingTriage/src/nodes/config.yaml", False),
    ],
)
def test_agentix_flow_match(rel_path: str, expected: bool):
    """
    Given:
        - A yml path under ``AgentixFlows/``: the flow YAML (source or dumped layout), a test file, or a file under ``src/``.
    When:
        - Calling ``AgentixFlow.match``.
    Then:
        - Only the flow YAML matches, never a file under ``src/``.
    """
    assert AgentixFlow.match({}, Path("Packs/MyPack") / rel_path) is expected


def test_agentix_flow_single_item_upload_is_not_supported(pack: Pack):
    """
    Given:
        - A parsed AgentixFlow.
    When:
        - Uploading it on its own.
    Then:
        - ``NotIndivitudallyUploadableException`` is raised, which tells the user to upload the whole pack.
    """
    flow = pack.create_agentix_flow(FLOW_NAME, FLOW_DATA)
    item = _parse(Path(flow.path).parent)

    with pytest.raises(NotIndivitudallyUploadableException):
        item._upload(client=None, marketplace=MarketplaceVersions.PLATFORM)


def test_prepare_content_on_a_single_flow_is_not_supported(pack: Pack):
    """
    Given:
        - The YAML of an AgentixFlow.
    When:
        - Running prepare-content on it.
    Then:
        - A ``ValueError`` points the user to the pack, instead of writing a YAML without its ``artifact`` and zip.
    """
    flow = pack.create_agentix_flow(FLOW_NAME, FLOW_DATA)

    with pytest.raises(ValueError, match="Run prepare-content on the pack folder"):
        PrepareUploadManager.prepare_for_upload(
            input=Path(flow.path), marketplace=MarketplaceVersions.PLATFORM
        )


def test_agentix_flow_folder_with_src_parses_the_yml(pack: Pack):
    """
    Given:
        - An AgentixFlow folder holding ``<F>.yml`` and ``src/``.
    When:
        - Parsing the folder.
    Then:
        - The parser resolves the YAML.
    """
    flow = pack.create_agentix_flow(FLOW_NAME, FLOW_DATA)
    flow_dir = Path(flow.path).parent  # ``flow.path`` is the YAML file

    parser = AgentixFlowParser(
        flow_dir, list(MarketplaceVersions), pack_supported_modules=[]
    )

    assert parser.path == flow_dir / f"{FLOW_NAME}.yml"
    assert parser.get_path_with_suffix(".yml") == flow_dir / f"{FLOW_NAME}.yml"


def test_agentix_flow_dump_writes_yml_with_artifact_and_zip(pack: Pack, tmp_path: Path):
    """
    Given:
        - An AgentixFlow.
    When:
        - Dumping the flow.
    Then:
        - Only ``agentixflow-<F>.yml`` and ``agentixflow-<F>.zip`` are written;
          the YAML is the source YAML plus ``artifact`` (the zip file name)
          as its last key, with no ``definition`` / ``zip_path`` /
          ``langgraph_version``.
    """
    flow = pack.create_agentix_flow(FLOW_NAME, FLOW_DATA)
    out_dir = tmp_path / "out"

    _dump(_parse(Path(flow.path)), out_dir)

    assert sorted(p.name for p in out_dir.iterdir()) == [SHIPPED_YML, SHIPPED_ZIP]
    shipped = _shipped_yml(out_dir)
    assert dict(shipped) == {**FLOW_DATA, AGENTIX_FLOW_ARTIFACT_KEY: SHIPPED_ZIP}
    assert list(shipped)[-1] == AGENTIX_FLOW_ARTIFACT_KEY
    for key in ("definition", "zip_path", "langgraph_version"):
        assert key not in shipped


def test_agentix_flow_dump_does_not_leak_artifact_into_the_source(
    pack: Pack, tmp_path: Path
):
    """
    Given:
        - An AgentixFlow.
    When:
        - Dumping the flow.
    Then:
        - ``artifact`` is not added to the model's cached data or to the
          source YAML file.
    """
    flow = pack.create_agentix_flow(FLOW_NAME, FLOW_DATA)
    source_text = Path(flow.path).read_text()
    model = _parse(Path(flow.path))

    _dump(model, tmp_path / "out")

    assert AGENTIX_FLOW_ARTIFACT_KEY not in model.data
    assert Path(flow.path).read_text() == source_text


def test_agentix_flow_dump_artifact_overrides_author_value(pack: Pack, tmp_path: Path):
    """
    Given:
        - A flow YAML that sets ``artifact`` itself.
    When:
        - Dumping the flow.
    Then:
        - The shipped ``artifact`` is the generated zip file name.
    """
    flow = pack.create_agentix_flow(
        FLOW_NAME, {**FLOW_DATA, AGENTIX_FLOW_ARTIFACT_KEY: "author.zip"}
    )
    out_dir = tmp_path / "out"

    _dump(_parse(Path(flow.path)), out_dir)

    assert _shipped_yml(out_dir)[AGENTIX_FLOW_ARTIFACT_KEY] == SHIPPED_ZIP


def test_agentix_flow_dump_yml_is_byte_identical_across_dumps(
    pack: Pack, tmp_path: Path
):
    """
    Given:
        - An AgentixFlow.
    When:
        - Dumping it twice.
    Then:
        - The shipped YAML is byte-identical.
    """
    pack.pack_metadata.update({"supportedModules": ["agentix"]})
    flow = pack.create_agentix_flow(FLOW_NAME, FLOW_DATA)
    model = _parse(Path(flow.path), ["agentix"])

    _dump(model, tmp_path / "a")
    _dump(model, tmp_path / "b")

    assert (tmp_path / "a" / SHIPPED_YML).read_bytes() == (
        tmp_path / "b" / SHIPPED_YML
    ).read_bytes()


def test_agentix_flow_dump_zip_keeps_src_prefix_and_excludes_noise(
    pack: Pack, tmp_path: Path
):
    """
    Given:
        - A flow ``src/`` tree with nested code, tests, ``__pycache__``,
          dotfiles, test data and non-matching files.
    When:
        - Dumping the flow.
    Then:
        - The zip holds only the matching ``.py`` files, sorted, with arcnames
          relative to the flow folder (``src/`` prefix kept).
    """
    flow = pack.create_agentix_flow(
        FLOW_NAME,
        FLOW_DATA,
        src_files={
            "graph.py": "G = 1\n",
            "sub/x.py": "X = 1\n",
            "sub/__init__.py": "",
            "graph_test.py": "",
            "test_graph.py": "",
            "conftest.py": "",
            "sub/__pycache__/x.cpython-311.py": "",
            ".hidden.py": "",
            ".venv/lib.py": "",
            "test_data/sample.py": "",
            "README.md": "",
        },
    )
    out_dir = tmp_path / "out"

    _dump(_parse(Path(flow.path)), out_dir)

    with zipfile.ZipFile(out_dir / SHIPPED_ZIP) as zf:
        names = zf.namelist()
        assert zf.read("src/sub/x.py") == b"X = 1\n"
    assert names == ["src/graph.py", "src/sub/__init__.py", "src/sub/x.py"]


def test_agentix_flow_dump_zip_is_deterministic(pack: Pack, tmp_path: Path):
    """
    Given:
        - An AgentixFlow with code under ``src/``.
    When:
        - Dumping it twice, with the source mtimes changed in between.
    Then:
        - Both zips are byte-identical.
    """
    flow = pack.create_agentix_flow(
        FLOW_NAME, FLOW_DATA, src_files={"graph.py": "G = 1\n", "sub/x.py": "X\n"}
    )
    model = _parse(Path(flow.path))

    _dump(model, tmp_path / "a")
    for py in flow.code_dir.rglob("*.py"):
        py.touch()
    _dump(model, tmp_path / "b")

    assert (tmp_path / "a" / SHIPPED_ZIP).read_bytes() == (
        tmp_path / "b" / SHIPPED_ZIP
    ).read_bytes()


@pytest.mark.parametrize(
    "src_files",
    [
        pytest.param(None, id="no src dir"),
        pytest.param({"graph_test.py": "", "README.md": ""}, id="no matching files"),
    ],
)
def test_agentix_flow_dump_raises_when_src_has_no_code(
    pack: Pack, tmp_path: Path, src_files
):
    """
    Given:
        - An AgentixFlow whose ``src/`` is missing or has no matching files.
    When:
        - Dumping the flow.
    Then:
        - A ``ValueError`` is raised, so the build fails loudly.
    """
    flow = pack.create_agentix_flow(FLOW_NAME, FLOW_DATA, src_files={"graph.py": ""})
    (flow.code_dir / "graph.py").unlink()
    flow.code_dir.rmdir()
    if src_files is not None:
        flow.build(src_files=src_files)

    with pytest.raises(
        ValueError, match=r"needs at least one \*\.py file.*Skipped: .*test_\*\.py"
    ):
        _dump(_parse(Path(flow.path)), tmp_path / "out")
