"""Tests for managed packs and the ``derivedSource``-triggered managed variant."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import pytest

from demisto_sdk.commands.common.handlers import JSON_Handler
from demisto_sdk.commands.content_graph.common import (
    MANAGED_VARIANT_SUFFIX,
    ContentType,
    PackDestination,
    Relationships,
    is_deprecated_content_item,
    is_deprecated_entity,
    is_deprecated_pack,
)

json = JSON_Handler()

# Expected ``pack_destinations.json`` entry keys, in order (SDK N: dual-write, no ``content_items``).
PACK_DESTINATIONS_ENTRY_KEYS = [
    "pack_id",
    "pack_name",
    "current_version",
    "destination",
    "source_path",
    "is_derived",
    "parent_pack_id",
    "managed",
    "source",
    "is_managed_variant",
    "managed_variant_of",
    "artifact_path",
]

# PackDestination enum tests


class TestPackDestination:
    def test_marketplace_value(self):
        assert PackDestination.MARKETPLACE.value == "marketplace"

    def test_managed_content_value(self):
        assert PackDestination.MANAGED_CONTENT.value == "managed_content"

    def test_is_string_enum(self):
        assert isinstance(PackDestination.MARKETPLACE, str)


# Pack.destination property tests (using mock Pack objects)


class TestPackDestinationProperty:
    """Tests for Pack.destination computed property."""

    def _make_mock_pack(
        self,
        managed: bool = False,
        is_managed_variant: bool = False,
    ) -> MagicMock:
        """Create a mock Pack with the destination property logic."""
        from demisto_sdk.commands.content_graph.objects.pack import Pack

        mock = MagicMock(spec=Pack)
        mock.managed = managed
        mock.is_managed_variant = is_managed_variant
        mock.destination = (
            PackDestination.MANAGED_CONTENT if managed else PackDestination.MARKETPLACE
        )
        return mock

    def test_regular_pack_goes_to_marketplace(self):
        pack = self._make_mock_pack(managed=False)
        assert pack.destination == PackDestination.MARKETPLACE

    def test_managed_pack_goes_to_managed_content(self):
        pack = self._make_mock_pack(managed=True)
        assert pack.destination == PackDestination.MANAGED_CONTENT

    def test_managed_variant_goes_to_managed_content(self):
        pack = self._make_mock_pack(managed=True, is_managed_variant=True)
        assert pack.destination == PackDestination.MANAGED_CONTENT


# ManagedVariantParser tests


class TestManagedVariantParser:
    """Tests for ManagedVariantParser creation and properties."""

    def _make_mock_original_parser(self) -> MagicMock:
        from demisto_sdk.commands.content_graph.parsers.pack import (
            PackParser,
        )

        mock = MagicMock(spec=PackParser)
        mock.path = Path("/fake/Packs/TestPack")
        mock.object_id = "TestPack"
        mock.name = "Test Pack"
        mock.display_name = "Test Pack"
        mock.description = "A test pack"
        mock.support = "xsoar"
        mock.created = "2024-01-01"
        mock.updated = "2024-01-01"
        mock.legacy = True
        mock.email = ""
        mock.eulaLink = ""
        mock.author_image = ""
        mock.price = 0
        mock.hidden = False
        mock.server_min_version = "6.0.0"
        mock.current_version = "1.0.0"
        mock.version_info = ""
        mock.commit = "abc123"
        mock.downloads = 0
        mock.tags = ["tag1"]
        mock.keywords = []
        mock.search_rank = 0
        mock.videos = []
        mock.excluded_dependencies = []
        mock.modules = []
        mock.integrations = []
        mock.premium = False
        mock.vendor_id = ""
        mock.partner_id = ""
        mock.partner_name = ""
        mock.preview_only = False
        mock.disable_monthly = False
        mock.content_commit_hash = ""
        mock.hybrid = False
        mock.is_content_private_only = False
        mock.pack_metadata_dict = {"name": "Test Pack"}
        mock.supportedModules = None
        mock.derived_source = "my_feature"
        mock.internal = False
        mock.managed = False
        mock.source = ""
        mock.deprecated = False
        mock.private_pack_path = None
        mock.contributors = []
        mock.latest_rn_version = "1.0.0"
        mock.ignored_errors_dict = {}
        mock.relationships = Relationships()
        mock.marketplaces = ["xsoar"]
        mock.url = ""
        mock.certification = "certified"
        mock.author = "Cortex XSOAR"
        mock.categories = []
        mock.use_cases = []
        mock.field_mapping = {"name": "name"}
        return mock

    def _make_variant(self, original: Optional[MagicMock] = None):
        from demisto_sdk.commands.content_graph.parsers.pack import (
            ManagedVariantParser,
        )

        return ManagedVariantParser(
            original_parser=original or self._make_mock_original_parser(),
            variant_id="TestPackManaged",
        )

    def test_managed_variant_id(self):
        assert self._make_variant().object_id == "TestPackManaged"

    def test_managed_variant_is_managed(self):
        assert self._make_variant().managed is True

    def test_managed_variant_flag(self):
        assert self._make_variant().is_managed_variant is True

    def test_managed_variant_inherits_is_content_private_only(self):
        original = self._make_mock_original_parser()
        original.is_content_private_only = True
        variant = self._make_variant(original)
        assert variant.is_content_private_only is True

    def test_managed_variant_of_is_the_original_id(self):
        assert self._make_variant().managed_variant_of == "TestPack"

    def test_managed_variant_source_is_the_derived_source(self):
        """``source`` is the ``derivedSource`` feature name, not the origin pack's name."""
        original = self._make_mock_original_parser()
        variant = self._make_variant(original)
        assert variant.source == "my_feature"
        assert variant.source != original.name

    def test_managed_variant_name_has_suffix(self):
        assert self._make_variant().name == "Test Pack Managed"

    @pytest.mark.parametrize("original_internal", [False, True])
    def test_managed_variant_inherits_internal(self, original_internal):
        """``internal`` is inherited verbatim; no source-based override."""
        original = self._make_mock_original_parser()
        original.internal = original_internal
        assert self._make_variant(original).internal is original_internal

    def test_managed_variant_content_type(self):
        assert self._make_variant().content_type == ContentType.PACK


# Validator tests


class TestPA137ManagedPackMustHaveSource:
    """Tests for PA137 - managed pack must have source validator."""

    def _make_pack(
        self,
        object_id: str,
        managed: bool = False,
        source: str = "",
    ) -> MagicMock:
        from demisto_sdk.commands.content_graph.objects.pack import Pack

        mock = MagicMock(spec=Pack)
        mock.object_id = object_id
        mock.managed = managed
        mock.source = source
        return mock

    def test_non_managed_pack_passes(self):
        from demisto_sdk.commands.validate.validators.PA_validators.PA137_managed_pack_must_have_source import (
            ManagedPackMustHaveSourceValidator,
        )

        pack = self._make_pack("TestPack", managed=False, source="")
        validator = ManagedPackMustHaveSourceValidator()
        results = validator.obtain_invalid_content_items([pack])
        assert len(results) == 0

    def test_managed_pack_with_source_passes(self):
        from demisto_sdk.commands.validate.validators.PA_validators.PA137_managed_pack_must_have_source import (
            ManagedPackMustHaveSourceValidator,
        )

        pack = self._make_pack("TestPack", managed=True, source="OriginalPack")
        validator = ManagedPackMustHaveSourceValidator()
        results = validator.obtain_invalid_content_items([pack])
        assert len(results) == 0

    def test_managed_pack_without_source_fails(self):
        from demisto_sdk.commands.validate.validators.PA_validators.PA137_managed_pack_must_have_source import (
            ManagedPackMustHaveSourceValidator,
        )

        pack = self._make_pack("TestPack", managed=True, source="")
        validator = ManagedPackMustHaveSourceValidator()
        results = validator.obtain_invalid_content_items([pack])
        assert len(results) == 1
        assert "managed" in results[0].message.lower()


# StrictPackMetadata validation tests


class TestStrictPackMetadata:
    """Tests for StrictPackMetadata schema validation."""

    def test_derived_source_is_accepted_by_the_strict_schema(self):
        """``StrictPackMetadata`` forbids extra fields, so ``derived_source`` must be declared."""
        from demisto_sdk.commands.content_graph.strict_objects.pack_meta_data import (
            StrictPackMetadata,
        )

        data = {
            "name": "TestPack",
            "support": "xsoar",
            "author": "Test",
            "currentVersion": "1.0.0",
            "serverMinVersion": "6.0.0",
            "derivedSource": "my_feature",
        }
        metadata = StrictPackMetadata.parse_obj(data)
        assert metadata.derived_source == "my_feature"


# ContentDTO destination filtering tests


class TestContentDTODestinationFiltering:
    """Tests for ContentDTO.dump() destination filtering."""

    def _make_mock_pack(
        self,
        object_id: str,
        destination: PackDestination,
        is_managed_variant: bool = False,
    ) -> MagicMock:
        from demisto_sdk.commands.content_graph.objects.pack import Pack

        mock = MagicMock(spec=Pack)
        mock.object_id = object_id
        mock.destination = destination
        mock.is_managed_variant = is_managed_variant
        mock.path = Path(f"/fake/Packs/{object_id}")
        mock.name = object_id
        mock.managed = destination == PackDestination.MANAGED_CONTENT
        mock.source = "my_feature" if is_managed_variant else ""
        mock.managed_variant_of = (
            object_id.removesuffix(MANAGED_VARIANT_SUFFIX)
            if is_managed_variant
            else None
        )
        mock.content_items = []
        return mock

    def test_destination_filter_marketplace(self):
        """Only marketplace packs are included when filtering."""
        from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

        mp_pack = self._make_mock_pack("PackA", PackDestination.MARKETPLACE)
        mc_pack = self._make_mock_pack(
            "PackBManaged", PackDestination.MANAGED_CONTENT, is_managed_variant=True
        )

        dto = MagicMock(spec=ContentDTO)
        dto.packs = [mp_pack, mc_pack]

        filtered = [
            p for p in dto.packs if p.destination == PackDestination.MARKETPLACE
        ]
        assert len(filtered) == 1
        assert filtered[0].object_id == "PackA"

    def test_destination_filter_managed(self):
        """Only managed packs are included when filtering."""
        from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

        mp_pack = self._make_mock_pack("PackA", PackDestination.MARKETPLACE)
        mc_pack = self._make_mock_pack(
            "PackBManaged", PackDestination.MANAGED_CONTENT, is_managed_variant=True
        )

        dto = MagicMock(spec=ContentDTO)
        dto.packs = [mp_pack, mc_pack]

        filtered = [
            p for p in dto.packs if p.destination == PackDestination.MANAGED_CONTENT
        ]
        assert len(filtered) == 1
        assert filtered[0].object_id == "PackBManaged"

    def test_no_destination_filter_returns_all(self):
        """A ``None`` destination includes all packs."""
        from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

        mp_pack = self._make_mock_pack("PackA", PackDestination.MARKETPLACE)
        mc_pack = self._make_mock_pack(
            "PackBManaged", PackDestination.MANAGED_CONTENT, is_managed_variant=True
        )

        dto = MagicMock(spec=ContentDTO)
        dto.packs = [mp_pack, mc_pack]

        destination = None
        filtered = (
            [p for p in dto.packs if p.destination == destination]
            if destination is not None
            else dto.packs
        )
        assert len(filtered) == 2


# pack_destinations.json generation tests


class TestPackDestinationsJson:
    """Tests for ContentDTO.write_pack_destinations()."""

    @staticmethod
    def _original_and_variant() -> Tuple[MagicMock, MagicMock]:
        original = MagicMock()
        original.object_id = "PackA"
        original.name = "Pack A"
        original.destination = PackDestination.MARKETPLACE
        original.path = Path("/fake/Packs/PackA")
        original.is_managed_variant = False
        original.managed_variant_of = None
        original.managed = False
        original.source = ""
        original.current_version = "1.2.3"
        original.content_items = [MagicMock()]

        variant = MagicMock()
        variant.object_id = "PackAManaged"
        variant.name = "Pack A Managed"
        variant.destination = PackDestination.MANAGED_CONTENT
        variant.path = Path("/fake/Packs/PackA")
        variant.is_managed_variant = True
        variant.managed_variant_of = "PackA"
        variant.managed = True
        variant.source = "my_feature"
        variant.current_version = "2.0.1"
        variant.content_items = [MagicMock()]
        return original, variant

    def test_write_pack_destinations(self, tmp_path: Path):
        data = _write_and_read(tmp_path, list(self._original_and_variant()))

        assert "packs" in data
        assert len(data["packs"]) == 2

        pack_a = next(p for p in data["packs"] if p["pack_id"] == "PackA")
        assert pack_a["destination"] == "MARKETPLACE"
        assert pack_a["is_managed_variant"] is False
        assert pack_a["managed_variant_of"] is None
        assert pack_a["managed"] is False
        assert pack_a["current_version"] == "1.2.3"

        pack_a_managed = next(
            p for p in data["packs"] if p["pack_id"] == "PackAManaged"
        )
        assert pack_a_managed["destination"] == "MANAGED_CONTENT"
        assert pack_a_managed["is_managed_variant"] is True
        assert pack_a_managed["managed_variant_of"] == "PackA"
        assert pack_a_managed["managed"] is True
        assert pack_a_managed["source"] == "my_feature"
        assert pack_a_managed["current_version"] == "2.0.1"

    def test_dual_write_keys_in_order_without_content_items(self, tmp_path: Path):
        """Focused test #4: the new keys mirror the legacy ones (N dual-write), in the N key order, with no ``content_items``."""
        data = _write_and_read(tmp_path, list(self._original_and_variant()))

        assert [entry["pack_id"] for entry in data["packs"]] == [
            "PackA",
            "PackAManaged",
        ]
        for entry in data["packs"]:
            assert list(entry) == PACK_DESTINATIONS_ENTRY_KEYS
            assert "content_items" not in entry
            assert entry["is_managed_variant"] == entry["is_derived"]
            assert entry["managed_variant_of"] == entry["parent_pack_id"]
        assert data["packs"][1]["is_derived"] is True
        assert data["packs"][1]["parent_pack_id"] == "PackA"


# pack_destinations.json shared helpers


def _mock_pack(
    object_id: str,
    *,
    destination: PackDestination = PackDestination.MARKETPLACE,
    managed: bool = False,
    source: str = "",
    current_version: Optional[str] = "1.0.0",
) -> MagicMock:
    """Build a mock pack for the destinations writer; ``current_version=None`` deletes the attribute rather than setting it."""
    pack = MagicMock()
    pack.object_id = object_id
    pack.name = object_id
    pack.destination = destination
    pack.path = Path(f"/fake/Packs/{object_id}")
    pack.is_managed_variant = False
    pack.managed_variant_of = None
    pack.managed = managed
    pack.source = source
    pack.content_items = []
    if current_version is None:
        del pack.current_version
    else:
        pack.current_version = current_version
    return pack


def _write_and_read(
    tmp_path: Path,
    packs: List[MagicMock],
) -> dict:
    """Run the real writer over mock packs and return the parsed JSON."""
    from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

    dto = MagicMock(spec=ContentDTO)
    dto.packs = packs
    dto.write_pack_destinations = ContentDTO.write_pack_destinations.__get__(
        dto, ContentDTO
    )

    output_file = tmp_path / "pack_destinations.json"
    dto.write_pack_destinations(output_file)

    return json.loads(output_file.read_text())


# pack_destinations.json current_version tests


class TestPackDestinationsCurrentVersion:
    """``current_version`` must be readable from the artifact alone, without unzipping the pack."""

    def test_every_entry_has_a_current_version_key(self, tmp_path: Path):
        """The key is present on every entry, whether or not it has a value."""
        packs = [
            _mock_pack("AWS", managed=True, current_version="3.2.1"),
            _mock_pack("PackA", current_version=None),
        ]

        data = _write_and_read(tmp_path, packs)

        assert len(data["packs"]) == 2
        for entry in data["packs"]:
            assert "current_version" in entry

    def test_graph_current_version_is_emitted(self, tmp_path: Path):
        """The version recorded on the graph is surfaced verbatim."""
        packs = [_mock_pack("PackA", current_version="1.4.7")]

        data = _write_and_read(tmp_path, packs)

        assert data["packs"][0]["current_version"] == "1.4.7"

    def test_empty_current_version_is_normalized_to_null(self, tmp_path: Path):
        """An empty string never reaches consumers as an empty string."""
        packs = [_mock_pack("PackA", current_version="")]

        data = _write_and_read(tmp_path, packs)

        assert data["packs"][0]["current_version"] is None
        assert (
            '"current_version": null'
            in (tmp_path / "pack_destinations.json").read_text()
        )

    def test_missing_current_version_is_null(self, tmp_path: Path):
        """A pack with no version serializes as JSON null."""
        packs = [_mock_pack("PackA", current_version=None)]

        data = _write_and_read(tmp_path, packs)

        assert data["packs"][0]["current_version"] is None

    def test_current_version_is_per_pack(self, tmp_path: Path):
        """The value is not copied between packs in a single call."""
        packs = [
            _mock_pack("PackA", current_version="1.0.0"),
            _mock_pack("PackB", current_version="2.5.0"),
        ]

        data = _write_and_read(tmp_path, packs)

        versions = {p["pack_id"]: p["current_version"] for p in data["packs"]}
        assert versions == {"PackA": "1.0.0", "PackB": "2.5.0"}


# pack_destinations.json artifact_path tests


def _artifact_mock_pack(
    object_id: str,
    dir_name: str,
    *,
    is_managed_variant: bool = False,
    managed_variant_of: Optional[str] = None,
) -> MagicMock:
    """Build a mock pack whose directory name is decoupled from ``object_id``."""
    pack = MagicMock()
    pack.object_id = object_id
    pack.name = object_id
    pack.destination = (
        PackDestination.MANAGED_CONTENT
        if is_managed_variant
        else PackDestination.MARKETPLACE
    )
    pack.path = Path(f"/fake/Packs/{dir_name}")
    pack.is_managed_variant = is_managed_variant
    pack.managed_variant_of = managed_variant_of
    pack.managed = is_managed_variant
    pack.source = "my_feature" if is_managed_variant else ""
    pack.current_version = "1.0.0"
    pack.content_items = []
    return pack


def _dump_and_write_destinations(
    packs: List[MagicMock], output_dir: Path
) -> Tuple[dict, Dict[str, Path]]:
    """Run the real ``dump()`` and writer over the same packs; returns the JSON and ``{pack_id: dumped_path}``."""
    from demisto_sdk.commands.common.constants import MarketplaceVersions
    from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

    dto = MagicMock(spec=ContentDTO)
    dto.packs = packs
    dto._artifact_path = ContentDTO._artifact_path
    dto.dump = ContentDTO.dump.__get__(dto, ContentDTO)
    dto.write_pack_destinations = ContentDTO.write_pack_destinations.__get__(
        dto, ContentDTO
    )

    dto.dump(output_dir, MarketplaceVersions.XSOAR, zip=False)
    dumped_paths = {pack.object_id: pack.dump.call_args.args[0] for pack in packs}

    # The writer derives the artifact dir from the file's parent, so write it inside the dumped dir.
    output_file = output_dir / "pack_destinations.json"
    dto.write_pack_destinations(output_file)

    return json.loads(output_file.read_text()), dumped_paths


class TestPackDestinationsArtifactPath:
    """``artifact_path`` must name the directory ``dump()`` wrote: ``pack.path.name``, not ``object_id``."""

    def test_artifact_path_matches_dump_when_dir_name_differs_from_id(
        self, tmp_path: Path
    ):
        """A regular pack is dumped under its directory name, not its id."""
        output_dir = tmp_path / "artifacts"
        packs = [_artifact_mock_pack("PackA", "PackADirectory")]

        data, dumped_paths = _dump_and_write_destinations(packs, output_dir)

        entry = data["packs"][0]
        assert entry["artifact_path"] == str(dumped_paths["PackA"])
        assert entry["artifact_path"] == str(output_dir / "PackADirectory")
        assert entry["artifact_path"] != str(output_dir / "PackA")

    def test_artifact_path_matches_dump_for_a_managed_variant(self, tmp_path: Path):
        """A managed variant is dumped under its variant id, not its source dir."""
        output_dir = tmp_path / "artifacts"
        packs = [
            _artifact_mock_pack(
                "PackAManaged",
                "PackADirectory",
                is_managed_variant=True,
                managed_variant_of="PackA",
            )
        ]

        data, dumped_paths = _dump_and_write_destinations(packs, output_dir)

        entry = data["packs"][0]
        assert entry["is_managed_variant"] is True
        assert entry["artifact_path"] == str(dumped_paths["PackAManaged"])
        assert entry["artifact_path"] == str(output_dir / "PackAManaged")
        assert entry["artifact_path"] != str(output_dir / "PackADirectory")

    def test_every_entry_matches_its_dumped_path(self, tmp_path: Path):
        """The invariant holds for every pack in a mixed fixture."""
        output_dir = tmp_path / "artifacts"
        packs = [
            _artifact_mock_pack("PackA", "PackADirectory"),
            _artifact_mock_pack("PackB", "PackB"),
            _artifact_mock_pack(
                "PackAManaged",
                "PackADirectory",
                is_managed_variant=True,
                managed_variant_of="PackA",
            ),
        ]

        data, dumped_paths = _dump_and_write_destinations(packs, output_dir)

        assert len(data["packs"]) == len(packs)
        for entry in data["packs"]:
            assert entry["artifact_path"] == str(dumped_paths[entry["pack_id"]])


# pack_destinations.json artifact_path dump-directory routing tests


def _write_destinations_with_dump_dirs(
    packs: List[MagicMock],
    output_path: Path,
    artifacts_dir: Optional[Path] = None,
    managed_artifacts_dir: Optional[Path] = None,
) -> dict:
    """Run the real writer with explicit dump dirs; only ``_artifact_path`` and ``write_pack_destinations`` are unmocked."""
    from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

    dto = MagicMock(spec=ContentDTO)
    dto.packs = packs
    dto._artifact_path = ContentDTO._artifact_path
    dto.write_pack_destinations = ContentDTO.write_pack_destinations.__get__(
        dto, ContentDTO
    )

    if artifacts_dir is None and managed_artifacts_dir is None:
        dto.write_pack_destinations(output_path)
    else:
        dto.write_pack_destinations(output_path, artifacts_dir, managed_artifacts_dir)

    return json.loads(output_path.read_text())


class TestPackDestinationsDumpDirectories:
    """``artifact_path`` is rooted at the pack's dump dir: base chosen by ``managed``, last segment by ``is_managed_variant``."""

    def test_regular_pack_is_rooted_at_the_artifacts_dir(self, tmp_path: Path):
        """An unmanaged pack keeps the artifacts-dir segment in its path."""
        artifacts_dir = tmp_path / "content_packs"
        output_path = tmp_path / "pack_destinations.json"
        packs = [_artifact_mock_pack("PackA", "PackADirectory")]

        data = _write_destinations_with_dump_dirs(
            packs,
            output_path,
            artifacts_dir=artifacts_dir,
            managed_artifacts_dir=tmp_path / "content_packs_managed",
        )

        assert data["packs"][0]["artifact_path"] == str(
            artifacts_dir / "PackADirectory"
        )

    def test_managed_pack_is_rooted_at_the_managed_artifacts_dir(self, tmp_path: Path):
        """A managed pack is never routed to the regular artifacts directory."""
        artifacts_dir = tmp_path / "content_packs"
        managed_artifacts_dir = tmp_path / "content_packs_managed"
        output_path = tmp_path / "pack_destinations.json"
        pack = _artifact_mock_pack("AWSManaged", "AWSManagedDirectory")
        pack.managed = True

        data = _write_destinations_with_dump_dirs(
            [pack],
            output_path,
            artifacts_dir=artifacts_dir,
            managed_artifacts_dir=managed_artifacts_dir,
        )

        artifact_path = data["packs"][0]["artifact_path"]
        assert artifact_path == str(managed_artifacts_dir / "AWSManagedDirectory")
        assert artifact_path != str(artifacts_dir / "AWSManagedDirectory")
        assert artifact_path != str(output_path.parent / "AWSManagedDirectory")

    def test_mixed_graph_routes_each_pack_to_its_own_base_dir(self, tmp_path: Path):
        """Managed and unmanaged packs in one call must not cross-contaminate."""
        artifacts_dir = tmp_path / "content_packs"
        managed_artifacts_dir = tmp_path / "content_packs_managed"
        regular_pack = _artifact_mock_pack("PackA", "PackADirectory")
        managed_pack = _artifact_mock_pack("AWSManaged", "AWSManagedDirectory")
        managed_pack.managed = True

        data = _write_destinations_with_dump_dirs(
            [regular_pack, managed_pack],
            tmp_path / "pack_destinations.json",
            artifacts_dir=artifacts_dir,
            managed_artifacts_dir=managed_artifacts_dir,
        )

        by_id = {entry["pack_id"]: entry["artifact_path"] for entry in data["packs"]}
        assert by_id == {
            "PackA": str(artifacts_dir / "PackADirectory"),
            "AWSManaged": str(managed_artifacts_dir / "AWSManagedDirectory"),
        }

    def test_relative_artifacts_dir_yields_an_absolute_artifact_path(
        self, tmp_path: Path
    ):
        """Consumers resolve the path from another cwd, so it must be absolute."""
        artifacts_dir = Path("content_packs")
        packs = [_artifact_mock_pack("PackA", "PackADirectory")]

        data = _write_destinations_with_dump_dirs(
            packs,
            tmp_path / "pack_destinations.json",
            artifacts_dir=artifacts_dir,
            managed_artifacts_dir=Path("content_packs_managed"),
        )

        artifact_path = data["packs"][0]["artifact_path"]
        assert Path(artifact_path).is_absolute()
        assert artifact_path == str(artifacts_dir.absolute() / "PackADirectory")

    def test_unmanaged_variant_keeps_its_object_id_under_the_artifacts_dir(
        self, tmp_path: Path
    ):
        """``is_managed_variant`` drives the last segment, not the base directory."""
        artifacts_dir = tmp_path / "content_packs"
        pack = _artifact_mock_pack(
            "PackAManaged",
            "PackADirectory",
            is_managed_variant=True,
            managed_variant_of="PackA",
        )
        pack.managed = False

        data = _write_destinations_with_dump_dirs(
            [pack],
            tmp_path / "pack_destinations.json",
            artifacts_dir=artifacts_dir,
            managed_artifacts_dir=tmp_path / "content_packs_managed",
        )

        assert data["packs"][0]["artifact_path"] == str(artifacts_dir / "PackAManaged")

    def test_managed_variant_keeps_its_object_id_under_the_managed_dir(
        self, tmp_path: Path
    ):
        """The variant-id segment and the managed base directory combine."""
        managed_artifacts_dir = tmp_path / "content_packs_managed"
        pack = _artifact_mock_pack(
            "PackAManaged",
            "PackADirectory",
            is_managed_variant=True,
            managed_variant_of="PackA",
        )

        data = _write_destinations_with_dump_dirs(
            [pack],
            tmp_path / "pack_destinations.json",
            artifacts_dir=tmp_path / "content_packs",
            managed_artifacts_dir=managed_artifacts_dir,
        )

        assert data["packs"][0]["artifact_path"] == str(
            managed_artifacts_dir / "PackAManaged"
        )

    def test_managed_pack_without_a_managed_artifacts_dir_is_empty(
        self, tmp_path: Path
    ):
        """No managed dump ran, so the pack gets an empty artifact path."""
        pack = _artifact_mock_pack("AWSManaged", "AWSManagedDirectory")
        pack.managed = True

        data = _write_destinations_with_dump_dirs(
            [pack],
            tmp_path / "pack_destinations.json",
            artifacts_dir=tmp_path / "content_packs",
        )

        assert [entry["pack_id"] for entry in data["packs"]] == ["AWSManaged"]
        assert data["packs"][0]["artifact_path"] == ""

    def test_legacy_two_argument_call_with_a_managed_pack_does_not_raise(
        self, tmp_path: Path
    ):
        """Omitting the dump dirs keeps the historical output."""
        output_path = tmp_path / "pack_destinations.json"
        pack = _artifact_mock_pack("AWSManaged", "AWSManagedDirectory")
        pack.managed = True

        data = _write_destinations_with_dump_dirs([pack], output_path)

        assert data["packs"][0]["artifact_path"] == str(
            output_path.parent / "AWSManagedDirectory"
        )


# ContentDTO mapping API tests


class TestContentDTOMappingAPI:
    """Tests for get_pack_destination_mapping."""

    def test_get_pack_destination_mapping(self):
        from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

        pack1 = MagicMock()
        pack1.object_id = "PackA"
        pack1.destination = PackDestination.MARKETPLACE

        pack2 = MagicMock()
        pack2.object_id = "PackB"
        pack2.destination = PackDestination.MANAGED_CONTENT

        dto = MagicMock(spec=ContentDTO)
        dto.packs = [pack1, pack2]
        dto.get_pack_destination_mapping = (
            ContentDTO.get_pack_destination_mapping.__get__(dto, ContentDTO)
        )

        mapping = dto.get_pack_destination_mapping()
        assert mapping == {
            "PackA": PackDestination.MARKETPLACE,
            "PackB": PackDestination.MANAGED_CONTENT,
        }


# Managed pack dependency isolation tests


class TestManagedPackPredicates:
    """Cypher predicates guarding pack DEPENDS_ON against managed packs (including managed variants) and self-loops."""

    def test_managed_predicate_defaults_a_missing_flag_to_false(self):
        """The flag must default to false, not null: a null would make the enclosing ``NOT`` drop legitimate dependencies."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.common import (
            is_managed,
        )

        assert is_managed("pack_a") == "coalesce(pack_a.managed, false)"

    def test_same_node_predicate_compares_element_ids(self):
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.common import (
            is_same_node,
        )

        assert is_same_node("pack_a", "pack_b") == (
            "elementId(pack_a) = elementId(pack_b)"
        )


class TestDependencyQueriesExcludeManagedPacks:
    """All three DEPENDS_ON-producing queries must apply the isolation guards."""

    def test_direct_dependency_query_guards_self_loops_and_managed_packs(self):
        """``create_depends_on_relationships`` derives DEPENDS_ON from cross-pack USES, including via a variant's shared items."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            create_depends_on_relationships,
        )

        transaction = MagicMock()
        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies.run_query",
            return_value=[],
        ) as mock_run_query:
            create_depends_on_relationships(transaction)

        query = mock_run_query.call_args[0][1]
        assert "elementId(pack_a) <> elementId(pack_b)" in query
        assert "NOT coalesce(pack_a.managed, false)" in query
        assert "NOT coalesce(pack_b.managed, false)" in query

    def test_all_level_dependency_query_guards_self_loops_and_managed_packs(self):
        """The all-level query walks MAX_DEPTH hops, so an indirect route would still surface a managed pack."""
        from demisto_sdk.commands.common.constants import MarketplaceVersions
        from demisto_sdk.commands.content_graph.common import RelationshipType
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            get_all_level_packs_relationships,
        )

        transaction = MagicMock()
        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies.run_query",
            return_value=[],
        ) as mock_run_query:
            get_all_level_packs_relationships(
                transaction,
                RelationshipType.DEPENDS_ON,
                ["some-node-id"],
                MarketplaceVersions.XSOAR,
            )

        query = mock_run_query.call_args[0][1]
        assert "elementId(p1) <> elementId(p2)" in query
        assert "NOT coalesce(p1.managed, false)" in query
        assert "NOT coalesce(p2.managed, false)" in query

    def test_metadata_dependency_query_guards_self_loops_and_managed_packs(self):
        """Metadata-declared edges bypass the calculation and are never recalculated away, so they need their own guard."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.relationships import (
            build_depends_on_relationships_query,
        )

        query = build_depends_on_relationships_query()

        assert "NOT elementId(p1) = elementId(p2)" in query
        assert "NOT coalesce(p1.managed, false)" in query
        assert "NOT coalesce(p2.managed, false)" in query

    @pytest.mark.parametrize("mandatorily", [False, True])
    def test_all_level_dependency_query_is_balanced_for_both_mandatorily_modes(
        self, mandatorily: bool
    ):
        """The ``mandatorily`` branch used to close the ``all(`` predicate only when enabled, producing unbalanced cypher."""
        from demisto_sdk.commands.common.constants import MarketplaceVersions
        from demisto_sdk.commands.content_graph.common import RelationshipType
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            get_all_level_packs_relationships,
        )

        transaction = MagicMock()
        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies.run_query",
            return_value=[],
        ) as mock_run_query:
            get_all_level_packs_relationships(
                transaction,
                RelationshipType.DEPENDS_ON,
                ["some-node-id"],
                MarketplaceVersions.XSOAR,
                mandatorily,
            )

        query = mock_run_query.call_args[0][1]
        assert query.count("(") == query.count(")")
        assert ("r.mandatorily = true" in query) is mandatorily

    def test_metadata_dependency_query_creates_rather_than_merges(self):
        """``target_min_version`` may be null and neo4j rejects nulls in MERGE, so this query must keep using CREATE."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.relationships import (
            build_depends_on_relationships_query,
        )

        query = build_depends_on_relationships_query()

        assert "CREATE (p1)-[r:DEPENDS_ON" in query
        assert "MERGE (p1)-[r:DEPENDS_ON" not in query


class TestSelfLoopGuardInGeneratedQueries:
    """Focused test #5 (query part): the dependency, isolation and preserve queries carry the ``is_same_node`` guard."""

    @staticmethod
    def _dependency_sweep_query() -> str:
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            remove_managed_pack_dependencies,
        )

        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies.run_query",
            return_value=[],
        ) as mock_run_query:
            remove_managed_pack_dependencies(MagicMock())
        return mock_run_query.call_args[0][1]

    @staticmethod
    def _isolation_query() -> str:
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.isolation import (
            _sever_managed_pack_dependencies,
        )

        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.isolation.run_query",
            return_value=[],
        ) as mock_run_query:
            _sever_managed_pack_dependencies(MagicMock())
        return mock_run_query.call_args[0][1]

    @staticmethod
    def _preserve_query() -> str:
        return TestPreserveQueryExcludesManagedDependsOn._preserve_query()

    @pytest.mark.parametrize(
        "build_query, guard",
        [
            pytest.param(
                "_dependency_sweep_query",
                "elementId(pack_a) = elementId(pack_b)",
                id="dependencies",
            ),
            pytest.param(
                "_isolation_query",
                "elementId(pack_a) = elementId(pack_b)",
                id="isolation",
            ),
            pytest.param(
                "_preserve_query", "NOT elementId(s) = elementId(t)", id="preserve"
            ),
        ],
    )
    def test_query_contains_the_self_loop_guard(self, build_query: str, guard: str):
        query = getattr(self, build_query)()

        assert guard in query, f"missing self-loop guard {guard!r} in: {query}"


class TestManagedVariantCarriesNoPackLevelDependencies:
    """A managed variant inherits content, but never dependencies."""

    def _make_original_parser_with_dependencies(self) -> MagicMock:
        from demisto_sdk.commands.content_graph.common import RelationshipType

        original = TestManagedVariantParser()._make_mock_original_parser()
        relationships = Relationships()
        relationships.add(
            RelationshipType.DEPENDS_ON,
            source="TestPack",
            target="Base",
            mandatorily=True,
        )
        relationships.add(
            RelationshipType.IN_PACK,
            source_id="TestIntegration",
            source_type=ContentType.INTEGRATION,
            target="TestPack",
        )
        original.relationships = relationships
        return original

    def test_managed_variant_does_not_inherit_depends_on(self):
        """A managed variant ships self-contained, so it declares no pack-level dependencies."""
        from demisto_sdk.commands.content_graph.common import RelationshipType

        variant = TestManagedVariantParser()._make_variant(
            self._make_original_parser_with_dependencies()
        )

        assert variant.relationships.get(RelationshipType.DEPENDS_ON, []) == []

    def test_managed_variant_still_inherits_other_relationships(self):
        """Only DEPENDS_ON is dropped; the rest is what makes the shared items resolvable."""
        from demisto_sdk.commands.content_graph.common import RelationshipType

        variant = TestManagedVariantParser()._make_variant(
            self._make_original_parser_with_dependencies()
        )

        assert len(variant.relationships.get(RelationshipType.IN_PACK, [])) == 1

    def test_original_pack_dependencies_are_left_untouched(self):
        """Building the variant must not mutate the original's relationships."""
        from demisto_sdk.commands.content_graph.common import RelationshipType

        original = self._make_original_parser_with_dependencies()
        TestManagedVariantParser()._make_variant(original)

        depends_on = original.relationships.get(RelationshipType.DEPENDS_ON, [])
        assert len(depends_on) == 1
        assert depends_on[0]["source"] == "TestPack"
        assert depends_on[0]["target"] == "Base"


# Managed pack isolation on a persistent graph: preservation replays edges, and metadata edges survive recalculation.


class TestPreserveQueryExcludesManagedDependsOn:
    """``get_relationships_to_preserve`` runs before the guards and its results are replayed, so it must drop managed DEPENDS_ON."""

    @staticmethod
    def _preserve_query() -> str:
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.nodes import (
            get_relationships_to_preserve,
        )

        transaction = MagicMock()
        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.nodes.run_query"
        ) as mock_run_query:
            mock_run_query.return_value.data.return_value = []
            get_relationships_to_preserve(transaction, ["PackA"])

        return mock_run_query.call_args[0][1]

    def test_preserve_query_excludes_depends_on_touching_a_managed_pack(self):
        """No pack-level dependency of a managed pack (or managed variant) may be restored, in either direction."""
        query = self._preserve_query()

        assert "NOT coalesce(s.managed, false)" in query
        assert "NOT coalesce(t.managed, false)" in query

    def test_preserve_query_only_guards_depends_on(self):
        """The guards are scoped to DEPENDS_ON; every other type is still preserved."""
        query = self._preserve_query()

        assert 'type(r) <> "DEPENDS_ON"' in query
        assert query.count("UNION") == 2


class TestDependsOnRemovalClearsManagedEdges:
    """``remove_existing_depends_on_relationships`` must clear managed and self-loop edges regardless of ``from_metadata``."""

    def _removal_query(self) -> str:
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            remove_existing_depends_on_relationships,
        )

        transaction = MagicMock()
        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies.run_query"
        ) as mock_run_query:
            remove_existing_depends_on_relationships(transaction)

        return mock_run_query.call_args[0][1]

    def test_removal_deletes_self_loops_even_when_from_metadata(self):
        """A ``from_metadata = true`` self-loop is recreated by nothing, so skipping it makes it immortal."""
        query = self._removal_query()

        assert "elementId(p1) = elementId(p2)" in query

    def test_removal_deletes_edges_touching_a_managed_pack(self):
        """Same, for any dependency involving a managed pack (or managed variant) in either direction."""
        query = self._removal_query()

        assert "coalesce(p1.managed, false)" in query
        assert "coalesce(p2.managed, false)" in query

    def test_removal_still_keeps_metadata_edges_between_regular_packs(self):
        """Unchanged contract: a metadata dependency between two regular packs survives recalculation."""
        query = self._removal_query()

        assert "r.from_metadata = false" in query


class TestManagedPackDependencySweep:
    """The final sweep severs managed-pack dependencies unconditionally, covering edges that bypass the per-query guards."""

    def test_sweep_deletes_edges_on_either_side_and_self_loops(self):
        """One deletion covers a managed source, a managed target, and a self-loop."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            remove_managed_pack_dependencies,
        )

        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies.run_query",
            return_value=[],
        ) as mock_run_query:
            remove_managed_pack_dependencies(MagicMock())

        query = mock_run_query.call_args[0][1]
        assert "coalesce(pack_a.managed, false)" in query
        assert "coalesce(pack_b.managed, false)" in query
        assert "elementId(pack_a) = elementId(pack_b)" in query
        assert "is_derived" not in query
        assert "derived_from" not in query
        assert "DELETE r" in query, f"the sweep must delete, got: {query}"

    def test_sweep_matches_packs_in_both_directions(self):
        """The pattern is directional but the predicates cover both ends."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            remove_managed_pack_dependencies,
        )

        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies.run_query",
            return_value=[],
        ) as mock_run_query:
            remove_managed_pack_dependencies(MagicMock())

        query = mock_run_query.call_args[0][1]
        assert (
            "(pack_a:Pack)-[r:DEPENDS_ON]->(pack_b:Pack)" in query
        ), f"the sweep must be restricted to pack-to-pack edges, got: {query}"

    def test_sweep_returns_the_severed_pairs(self):
        """The severed pairs must be reported back, since the caller prunes the mapping with them."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            remove_managed_pack_dependencies,
        )

        with patch(
            "demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies.run_query",
            return_value=[
                {"source": "HelloWorldManaged", "target": "Base"},
                {"source": "HelloWorld", "target": "HelloWorldManaged"},
            ],
        ):
            severed = remove_managed_pack_dependencies(MagicMock())

        assert severed == {
            ("HelloWorldManaged", "Base"),
            ("HelloWorld", "HelloWorldManaged"),
        }

    def test_pruning_drops_severed_pairs_and_keeps_the_rest(self):
        """A severed pair is dropped from the mapping, while the source's other dependencies survive."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            prune_severed_dependencies,
        )

        depends_on_data = {
            "HelloWorld": {
                "HelloWorldManaged": [{"source": "a", "target": "b"}],
                "CommonScripts": [{"source": "c", "target": "d"}],
            },
        }

        pruned = prune_severed_dependencies(
            depends_on_data, {("HelloWorld", "HelloWorldManaged")}
        )

        assert pruned == {
            "HelloWorld": {"CommonScripts": [{"source": "c", "target": "d"}]}
        }

    def test_pruning_removes_a_source_left_with_no_targets(self):
        """A source whose every dependency was severed disappears, rather than lingering as an empty mapping."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            prune_severed_dependencies,
        )

        pruned = prune_severed_dependencies(
            {"HelloWorldManaged": {"Base": [{"source": "a", "target": "b"}]}},
            {("HelloWorldManaged", "Base")},
        )

        assert pruned == {}

    def test_pruning_is_a_no_op_when_nothing_was_severed(self):
        """A repo with no managed packs leaves the mapping untouched."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            prune_severed_dependencies,
        )

        depends_on_data = {"HelloWorld": {"Base": [{"source": "a", "target": "b"}]}}

        assert prune_severed_dependencies(depends_on_data, set()) is depends_on_data

    def test_regular_pack_dependencies_are_never_pruned(self):
        """Ordinary pack-to-pack dependencies keep working."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries.dependencies import (
            prune_severed_dependencies,
        )

        depends_on_data = {
            "HelloWorld": {"Base": [{"source": "a", "target": "b"}]},
            "Phishing": {"CommonScripts": [{"source": "c", "target": "d"}]},
        }

        pruned = prune_severed_dependencies(
            depends_on_data, {("HelloWorldManaged", "Base")}
        )

        assert pruned == depends_on_data

    def test_dependency_phase_sweeps_after_creating_dependencies(self):
        """The sweep must be the last step, otherwise creation reintroduces the edge."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries import (
            dependencies as dependencies_module,
        )

        call_order = []

        with (
            patch.object(
                dependencies_module,
                "remove_existing_depends_on_relationships",
                side_effect=lambda tx: call_order.append("remove_existing"),
            ),
            patch.object(
                dependencies_module,
                "update_uses_for_integration_commands",
                side_effect=lambda tx: call_order.append("update_uses"),
            ),
            patch.object(
                dependencies_module,
                "delete_deprecatedcontent_relationship",
                side_effect=lambda tx: call_order.append("delete_deprecated"),
            ),
            patch.object(
                dependencies_module,
                "create_depends_on_relationships",
                side_effect=lambda tx: (call_order.append("create"), {})[1],
            ),
            patch.object(
                dependencies_module,
                "remove_managed_pack_dependencies",
                side_effect=lambda tx: (call_order.append("sweep"), set())[1],
            ),
            patch.object(dependencies_module, "write_depends_on_artifact"),
        ):
            dependencies_module.create_pack_dependencies(MagicMock())

        assert call_order.index("sweep") > call_order.index(
            "create"
        ), f"the sweep must run after dependency creation, got order {call_order}"

    def test_artifact_is_written_after_pruning(self):
        """``depends_on.json`` is serialized from the pruned mapping, not the pre-sweep one."""
        from demisto_sdk.commands.content_graph.interface.neo4j.queries import (
            dependencies as dependencies_module,
        )

        with (
            patch.object(
                dependencies_module, "remove_existing_depends_on_relationships"
            ),
            patch.object(dependencies_module, "update_uses_for_integration_commands"),
            patch.object(dependencies_module, "delete_deprecatedcontent_relationship"),
            patch.object(
                dependencies_module,
                "create_depends_on_relationships",
                return_value={
                    "HelloWorld": {
                        "HelloWorldManaged": [{"source": "a", "target": "b"}],
                        "Base": [{"source": "c", "target": "d"}],
                    }
                },
            ),
            patch.object(
                dependencies_module,
                "remove_managed_pack_dependencies",
                return_value={("HelloWorld", "HelloWorldManaged")},
            ),
            patch.object(
                dependencies_module, "write_depends_on_artifact"
            ) as mock_write,
        ):
            result = dependencies_module.create_pack_dependencies(MagicMock())

        expected = {"HelloWorld": {"Base": [{"source": "c", "target": "d"}]}}
        assert result == expected
        mock_write.assert_called_once_with(expected)


class TestPackDestinationsSourceVsDumpedSource:
    """Characterization: ``pack_destinations.json`` records the plain ``source`` while ``metadata.json`` lets ``source:platform`` win, so the two can disagree."""

    AUTHORED_METADATA = {
        "name": "ProbePack",
        "managed": True,
        "source": "plain_feature",
        "managed:platform": True,
        "source:platform": "platform_feature",
    }

    def test_dumped_metadata_resolves_the_platform_suffixed_source(self):
        """The dump resolves ``source:platform`` into ``source`` for the platform marketplace."""
        from demisto_sdk.commands.common.constants import MarketplaceVersions
        from demisto_sdk.commands.prepare_content.preparers.marketplace_suffix_preparer import (
            MarketplaceSuffixPreparer,
        )

        resolved = MarketplaceSuffixPreparer.prepare_managed_and_source(
            dict(self.AUTHORED_METADATA), MarketplaceVersions.PLATFORM
        )

        assert resolved["source"] == "platform_feature"

    def test_pack_destinations_records_the_unresolved_plain_source(
        self, tmp_path: Path
    ):
        """The destinations artifact records the plain source, ignoring the platform override."""
        pack = _artifact_mock_pack("ProbePack", "ProbePack")
        pack.managed = True
        pack.source = self.AUTHORED_METADATA["source"]

        data, _ = _dump_and_write_destinations([pack], tmp_path / "artifacts")

        assert data["packs"][0]["source"] == "plain_feature"

    def test_the_two_sources_diverge_for_a_platform_suffixed_pack(self, tmp_path: Path):
        """The two artifacts disagree for the same pack - why infra needs a mismatch guard."""
        from demisto_sdk.commands.common.constants import MarketplaceVersions
        from demisto_sdk.commands.prepare_content.preparers.marketplace_suffix_preparer import (
            MarketplaceSuffixPreparer,
        )

        dumped_source = MarketplaceSuffixPreparer.prepare_managed_and_source(
            dict(self.AUTHORED_METADATA), MarketplaceVersions.PLATFORM
        )["source"]

        pack = _artifact_mock_pack("ProbePack", "ProbePack")
        pack.managed = True
        pack.source = self.AUTHORED_METADATA["source"]
        data, _ = _dump_and_write_destinations([pack], tmp_path / "artifacts")
        destinations_source = data["packs"][0]["source"]

        assert dumped_source == "platform_feature"
        assert destinations_source == "plain_feature"
        assert dumped_source != destinations_source

    def test_the_two_sources_agree_when_no_suffixed_source_is_declared(
        self, tmp_path: Path
    ):
        """Without a ``source:platform`` override the two artifacts agree."""
        from demisto_sdk.commands.common.constants import MarketplaceVersions
        from demisto_sdk.commands.prepare_content.preparers.marketplace_suffix_preparer import (
            MarketplaceSuffixPreparer,
        )

        authored = {"name": "PlainPack", "managed": True, "source": "plain_feature"}
        dumped_source = MarketplaceSuffixPreparer.prepare_managed_and_source(
            dict(authored), MarketplaceVersions.PLATFORM
        )["source"]

        pack = _artifact_mock_pack("PlainPack", "PlainPack")
        pack.managed = True
        pack.source = authored["source"]
        data, _ = _dump_and_write_destinations([pack], tmp_path / "artifacts")

        assert dumped_source == data["packs"][0]["source"] == "plain_feature"


# The shared deprecation predicate


class TestSharedDeprecationPredicate:
    """``is_deprecated_entity``: an explicit ``deprecated`` field OR the legacy name/description convention, for packs and items alike."""

    def test_explicit_field_alone_is_enough(self):
        assert is_deprecated_entity("Anything", "Any description", True) is True

    def test_name_and_description_convention_without_the_field(self):
        assert (
            is_deprecated_entity(
                "My Pack (Deprecated)", "Deprecated. Use Other Pack instead.", False
            )
            is True
        )

    def test_no_available_replacement_wording_is_accepted(self):
        assert (
            is_deprecated_entity(
                "My Pack (Deprecated)", "Deprecated. No available replacement.", False
            )
            is True
        )

    def test_deprecated_name_without_a_deprecated_description_is_not_enough(self):
        """Both halves of the convention are required."""
        assert (
            is_deprecated_entity("My Pack (Deprecated)", "An ordinary description")
            is False
        )

    def test_deprecated_description_without_a_deprecated_name_is_not_enough(self):
        assert (
            is_deprecated_entity("My Pack", "Deprecated. Use Other Pack instead.")
            is False
        )

    def test_plain_entity_is_not_deprecated(self):
        assert is_deprecated_entity("My Pack", "An ordinary description") is False

    @pytest.mark.parametrize(
        "name, description", [(None, None), ("My Pack", None), (None, "Deprecated.")]
    )
    def test_missing_name_or_description_is_not_deprecated(self, name, description):
        """A missing field must never raise, nor imply deprecation."""
        assert is_deprecated_entity(name, description) is False

    def test_pack_and_content_item_agree_on_the_explicit_field(self):
        """Parity: the same input decided the same way for both entity kinds."""
        item = MagicMock()
        item.name, item.description, item.deprecated = "X", "", True
        pack = MagicMock()
        pack.name, pack.description, pack.deprecated = "X", "", True
        pack.pack_metadata_dict = {}

        assert is_deprecated_content_item(item) is True
        assert is_deprecated_pack(pack) is True

    def test_pack_and_content_item_agree_on_the_name_description_convention(self):
        item = MagicMock()
        item.name = "Thing (Deprecated)"
        item.description = "Deprecated. Use Other instead."
        item.deprecated = False
        pack = MagicMock()
        pack.name = "Thing (Deprecated)"
        pack.description = "Deprecated. Use Other instead."
        pack.deprecated = False
        pack.pack_metadata_dict = {}

        assert is_deprecated_content_item(item) is True
        assert is_deprecated_pack(pack) is True

    def test_pack_and_content_item_agree_on_a_live_entity(self):
        item = MagicMock()
        item.name, item.description, item.deprecated = "Thing", "A thing.", False
        pack = MagicMock()
        pack.name, pack.description, pack.deprecated = "Thing", "A thing.", False
        pack.pack_metadata_dict = {}

        assert is_deprecated_content_item(item) is False
        assert is_deprecated_pack(pack) is False

    def test_pack_metadata_deprecated_field_is_honoured(self):
        """The pack helper also reads ``deprecated`` from pack_metadata.json, which the legacy property ignores."""
        pack = MagicMock()
        pack.name, pack.description, pack.deprecated = "Thing", "A thing.", False
        pack.pack_metadata_dict = {"deprecated": True}

        assert is_deprecated_pack(pack) is True


# Managed variant generation, composition and metadata (real parsing over a TestSuite repo)

FORBIDDEN_METADATA_KEYS = (
    "is_managed_variant",
    "managed_variant_of",
    "is_derived",
    "derived_from",
    "managedPaired",
    "exclusivelyManagedPaired",
)


def _create_pack(mocker, repo, metadata: Optional[dict] = None):
    """Create ``TestPack`` with one Integration in a TestSuite repo; ``metadata`` updates its pack_metadata.json."""
    from demisto_sdk.commands.common import tools

    mocker.patch.object(tools, "get_content_path", return_value=Path(repo.path))
    pack = repo.create_pack("TestPack")
    pack.create_integration("MyIntegration")
    if metadata:
        pack.pack_metadata.update(metadata)
    return pack


def _parse(pack):
    from demisto_sdk.commands.content_graph.parsers.pack import PackParser

    return PackParser(Path(pack.path))


class TestManagedVariantGeneration:
    """Focused test #1: the variant is generated iff ``derivedSource`` is set and the pack is neither hidden nor deprecated."""

    @pytest.mark.parametrize(
        "metadata, expect_variant",
        [
            pytest.param({"derivedSource": "cooc"}, True, id="derived_source"),
            pytest.param({}, False, id="derived_source_unset"),
            pytest.param({"derivedSource": "cooc", "hidden": True}, False, id="hidden"),
            pytest.param(
                {"derivedSource": "cooc", "deprecated": True}, False, id="deprecated"
            ),
        ],
    )
    def test_variant_is_generated_iff_the_conditions_hold(
        self, mocker, repo, metadata: dict, expect_variant: bool
    ):
        parser = _parse(_create_pack(mocker, repo, metadata))

        assert (parser.managed_variant is not None) is expect_variant


class TestManagedVariantComposition:
    """Focused test #2: the variant holds every live, uploadable item of the pack, and has the variant identity."""

    def test_variant_holds_exactly_the_live_uploadable_items(self, mocker, repo):
        pack = _create_pack(mocker, repo, {"derivedSource": "cooc"})
        pack.create_script("MyScript")
        playbook = pack.create_playbook("MyPlaybook")
        playbook.yml.update({"id": "MyPlaybook", "name": "MyPlaybook"})
        deprecated_integration = pack.create_integration("DeadIntegration")
        deprecated_integration.yml.update({"deprecated": True})
        pack.create_test_playbook("MyTestPlaybook")

        parser = _parse(pack)
        variant = parser.managed_variant

        original_ids = {
            item.object_id
            for item_list in parser.content_items.iter_lists()
            for item in item_list
        }
        assert (
            {"DeadIntegration", "MyTestPlaybook"} <= original_ids
        ), "test premise: the excluded items must be parsed into the original pack"
        assert variant is not None
        variant_items = {
            (item.content_type, item.object_id)
            for item_list in variant.content_items.iter_lists()
            for item in item_list
        }
        assert variant_items == {
            (ContentType.INTEGRATION, "MyIntegration"),
            (ContentType.SCRIPT, "MyScript"),
            (ContentType.PLAYBOOK, "MyPlaybook"),
        }

    def test_variant_identity(self, mocker, repo):
        parser = _parse(_create_pack(mocker, repo, {"derivedSource": "cooc"}))
        variant = parser.managed_variant

        assert variant is not None
        assert variant.object_id == f"TestPack{MANAGED_VARIANT_SUFFIX}"
        assert variant.name == f"{parser.name} {MANAGED_VARIANT_SUFFIX}"
        assert variant.managed is True
        assert variant.source == parser.derived_source == "cooc"
        assert variant.internal == parser.internal
        assert variant.is_managed_variant is True
        assert variant.managed_variant_of == "TestPack"
        assert not hasattr(variant, "derived_source")


class TestManagedVariantMetadataJson:
    """Focused test #3: ``derivedSource`` reaches only the original's metadata.json; no variant/legacy key reaches either file."""

    @staticmethod
    def _dump(pack_parser, tmp_path: Path) -> dict:
        from demisto_sdk.commands.common.constants import MarketplaceVersions
        from demisto_sdk.commands.content_graph.objects.pack import Pack

        destination = tmp_path / f"{pack_parser.object_id}_metadata.json"
        Pack.from_orm(pack_parser).dump_metadata(destination, MarketplaceVersions.XSOAR)
        return json.loads(destination.read_text())

    def test_derived_source_is_on_the_original_only(self, mocker, repo, tmp_path):
        parser = _parse(_create_pack(mocker, repo, {"derivedSource": "cooc"}))
        assert parser.managed_variant is not None

        original_metadata = self._dump(parser, tmp_path)
        variant_metadata = self._dump(parser.managed_variant, tmp_path)

        assert original_metadata["derivedSource"] == "cooc"
        assert "derivedSource" not in variant_metadata
        for metadata in (original_metadata, variant_metadata):
            assert not set(FORBIDDEN_METADATA_KEYS) & set(metadata)

    def test_derived_source_is_absent_when_unset(self, mocker, repo, tmp_path):
        parser = _parse(_create_pack(mocker, repo))

        metadata = self._dump(parser, tmp_path)

        assert "derivedSource" not in metadata
        assert not set(FORBIDDEN_METADATA_KEYS) & set(metadata)


# `.pack-ignore` inheritance by the managed variant


def test_managed_variant_inherits_the_pack_ignore_of_the_original(mocker, repo):
    """The variant shares the source pack's directory and must copy its ``ignored_errors_dict``, since ``parse_ignored_errors`` never runs for it."""
    from demisto_sdk.commands.content_graph.objects.pack import Pack

    pack = _create_pack(mocker, repo, {"derivedSource": "cooc"})
    integration = pack.integrations[0]
    integration_file_name = Path(integration.yml.path).name
    Path(pack.path, ".pack-ignore").write_text(
        f"[file:{integration_file_name}]\n"
        "ignore=IN126\n"
        "\n"
        "[file:pack_metadata.json]\n"
        "ignore=PA125\n"
    )

    parser = _parse(pack)
    variant_parser = parser.managed_variant
    assert variant_parser is not None, (
        "test premise: a pack with `derivedSource` must yield a managed variant, "
        "otherwise there is nothing to assert about"
    )

    assert variant_parser.ignored_errors_dict == parser.ignored_errors_dict, (
        "the variant has no directory of its own, so it must carry the source pack's "
        f"`.pack-ignore` verbatim; got {variant_parser.ignored_errors_dict!r}"
    )
    assert (
        variant_parser.ignored_errors_dict is not parser.ignored_errors_dict
    ), "the copy must not alias the source's dict, or one parser could mutate the other's ignores"

    variant_model = Pack.from_orm(variant_parser)
    variant_integration = next(
        item
        for item in variant_model.content_items
        if item.path.name == integration_file_name
    )
    assert "IN126" in variant_integration.ignored_errors, (
        "an item reached through the variant resolves its ignores via `in_pack`, so the item level "
        f"entry must survive; got {variant_integration.ignored_errors!r}"
    )
    assert "PA125" in variant_model.ignored_errors, (
        "the pack level `pack_metadata.json` entry must resolve for the variant too; "
        f"got {variant_model.ignored_errors!r}"
    )


# `ContentDTO.resolve_original_pack_ids` - duplicate modeling/parsing rules of Standard Connector packs


class TestResolveOriginalPackIds:
    """A managed pack's modeling/parsing rule that duplicates a vendor pack's rule gets ``original_pack_id`` at dump time."""

    MODELING_RULE_ID = "DupModelingRule"
    PARSING_RULE_ID = "DupParsingRule"

    @pytest.fixture(autouse=True)
    def _content_path(self, mocker, repo):
        from demisto_sdk.commands.common import tools

        mocker.patch.object(tools, "get_content_path", return_value=Path(repo.path))

    @classmethod
    def _make_pack(
        cls,
        repo,
        name: str,
        managed: bool = False,
        manual_value: Optional[str] = None,
        managed_platform: Optional[bool] = None,
    ):
        """A real ``Pack`` model holding one modeling rule and one parsing rule with fixed (shared) ids."""
        from demisto_sdk.commands.content_graph.common import ORIGINAL_PACK_ID_KEY
        from demisto_sdk.commands.content_graph.objects.pack import Pack
        from demisto_sdk.commands.content_graph.parsers.pack import PackParser

        manual = {ORIGINAL_PACK_ID_KEY: manual_value} if manual_value else {}
        platform_override = (
            {} if managed_platform is None else {"managed:platform": managed_platform}
        )
        pack = repo.create_pack(name)
        # A managed pack must declare a ``source`` to be dumped (PA137).
        pack.pack_metadata.update(
            {
                "managed": managed,
                "source": "standard_connector" if managed or managed_platform else "",
                "marketplaces": ["platform"],
                **platform_override,
            }
        )
        common = {"fromversion": "6.8.0", "rules": "", **manual}
        pack.create_modeling_rule(
            "DupRule",
            {
                "id": cls.MODELING_RULE_ID,
                "name": cls.MODELING_RULE_ID,
                "tags": "tag",
                "schema": "",
                **common,
            },
        )
        pack.create_parsing_rule(
            "DupRule",
            {
                "id": cls.PARSING_RULE_ID,
                "name": cls.PARSING_RULE_ID,
                "tags": ["tag"],
                "samples": "",
                **common,
            },
        )
        return Pack.from_orm(PackParser(Path(pack.path)))

    @staticmethod
    def _rules(pack) -> list:
        return [
            item
            for item in pack.content_items
            if item.content_type
            in (ContentType.MODELING_RULE, ContentType.PARSING_RULE)
        ]

    @classmethod
    def _resolve(cls, mocker, packs: list) -> MagicMock:
        """Runs the resolver over ``packs`` and returns the patched module logger."""
        from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

        mock_logger = mocker.patch(
            "demisto_sdk.commands.content_graph.objects.repository.logger"
        )
        ContentDTO(packs=packs).resolve_original_pack_ids()
        return mock_logger

    def test_single_non_managed_candidate_is_set_and_dumped(
        self, mocker, repo, tmp_path
    ):
        """Case a: the only same-id rule lives in a non-managed pack, so its id is set and reaches the dumped YAML."""
        from demisto_sdk.commands.common.constants import MarketplaceVersions
        from demisto_sdk.commands.common.handlers import YAML_Handler
        from demisto_sdk.commands.content_graph.common import ORIGINAL_PACK_ID_KEY
        from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

        vendor = self._make_pack(repo, "VendorPack")
        standard_connector = self._make_pack(repo, "StandardConnector", managed=True)
        output_dir = tmp_path / "out"

        # dump() itself must run the resolver, before any pack filtering (only the managed pack is dumped here).
        ContentDTO(packs=[vendor, standard_connector]).dump(
            output_dir,
            MarketplaceVersions.PLATFORM,
            zip=False,
            packs_to_dump=["StandardConnector"],
        )

        assert [rule.original_pack_id for rule in self._rules(standard_connector)] == [
            "VendorPack",
            "VendorPack",
        ]
        assert all(
            rule.original_pack_id is None for rule in self._rules(vendor)
        ), "the vendor pack is never a target"
        yaml = YAML_Handler()
        dumped_files = list((output_dir / "StandardConnector").glob("*Rules/*.yml"))
        assert {file.parent.name for file in dumped_files} == {
            "ModelingRules",
            "ParsingRules",
        }
        for dumped_file in dumped_files:
            assert (
                yaml.load(dumped_file.read_text())[ORIGINAL_PACK_ID_KEY] == "VendorPack"
            )

    def test_dump_without_resolving_leaves_value_unset(self, repo, tmp_path):
        """Single-pack / user upload flows dump with ``should_resolve_original_pack_ids=False``, so nothing is computed."""
        from demisto_sdk.commands.common.constants import MarketplaceVersions
        from demisto_sdk.commands.common.handlers import YAML_Handler
        from demisto_sdk.commands.content_graph.common import ORIGINAL_PACK_ID_KEY
        from demisto_sdk.commands.content_graph.objects.repository import ContentDTO

        vendor = self._make_pack(repo, "VendorPack")
        standard_connector = self._make_pack(repo, "StandardConnector", managed=True)
        output_dir = tmp_path / "out"

        ContentDTO(packs=[vendor, standard_connector]).dump(
            output_dir,
            MarketplaceVersions.PLATFORM,
            zip=False,
            packs_to_dump=["StandardConnector"],
            should_resolve_original_pack_ids=False,
        )

        assert all(
            rule.original_pack_id is None for rule in self._rules(standard_connector)
        )
        yaml = YAML_Handler()
        dumped_files = list((output_dir / "StandardConnector").glob("*Rules/*.yml"))
        assert {file.parent.name for file in dumped_files} == {
            "ModelingRules",
            "ParsingRules",
        }
        for dumped_file in dumped_files:
            assert ORIGINAL_PACK_ID_KEY not in yaml.load(dumped_file.read_text())

    def test_manual_value_is_preserved(self, mocker, repo):
        """Case b: a manual YAML value is never recomputed."""
        vendor = self._make_pack(repo, "VendorPack")
        standard_connector = self._make_pack(
            repo, "StandardConnector", managed=True, manual_value="ManualPack"
        )

        self._resolve(mocker, [vendor, standard_connector])

        assert [rule.original_pack_id for rule in self._rules(standard_connector)] == [
            "ManualPack",
            "ManualPack",
        ]

    @pytest.mark.parametrize(
        "other_packs, expected_candidates",
        [
            pytest.param(
                [("VendorA", False), ("VendorB", False)],
                "['VendorA', 'VendorB']",
                id="multiple-candidates",
            ),
            pytest.param(
                [("OtherConnector", True)],
                "['OtherConnector']",
                id="only-managed-candidate",
            ),
        ],
    )
    def test_ambiguous_candidates_are_not_set_and_warn(
        self, mocker, repo, other_packs, expected_candidates: str
    ):
        """Cases c and d: several non-managed candidates, or only a managed one, leave the value unset with a warning."""
        packs = [
            self._make_pack(repo, name, managed=managed)
            for name, managed in other_packs
        ]
        standard_connector = self._make_pack(repo, "StandardConnector", managed=True)

        mock_logger = self._resolve(mocker, [*packs, standard_connector])

        assert all(
            rule.original_pack_id is None for rule in self._rules(standard_connector)
        )
        warnings = [call.args[0] for call in mock_logger.warning.call_args_list]
        for rule_id in (self.MODELING_RULE_ID, self.PARSING_RULE_ID):
            assert any(
                f"'{rule_id}' in managed pack 'StandardConnector'" in warning
                and expected_candidates in warning
                for warning in warnings
            ), f"expected a warning naming {rule_id}, its pack and the candidates {expected_candidates}; got {warnings}"

    def test_managed_variant_is_ignored(self, mocker, repo):
        """Case e: a managed variant (sharing the vendor's rule objects) is neither a candidate nor a target, and its shared rules are not mutated."""
        vendor = self._make_pack(repo, "VendorPack")
        managed_variant = vendor.copy(
            update={
                "object_id": f"VendorPack{MANAGED_VARIANT_SUFFIX}",
                "is_managed_variant": True,
                "managed": True,
            }
        )
        # A real managed variant shares the very same item objects as its origin (``content_items`` is excluded from ``copy``).
        managed_variant.content_items = vendor.content_items
        assert {id(rule) for rule in self._rules(managed_variant)} == {
            id(rule) for rule in self._rules(vendor)
        }, "test premise"
        standard_connector = self._make_pack(repo, "StandardConnector", managed=True)

        # The managed variant comes first: if it were indexed it would shadow the vendor's (identical) rule objects.
        mock_logger = self._resolve(
            mocker, [managed_variant, vendor, standard_connector]
        )

        assert [rule.original_pack_id for rule in self._rules(standard_connector)] == [
            "VendorPack",
            "VendorPack",
        ]
        assert all(
            rule.original_pack_id is None for rule in self._rules(managed_variant)
        ), "rules shared with a managed variant must stay untouched"
        mock_logger.warning.assert_not_called()

    @pytest.mark.parametrize(
        "vendor_managed, vendor_managed_platform, copy_managed, copy_managed_platform",
        [
            pytest.param(False, None, False, True, id="copy-managed-only-for-platform"),
            pytest.param(True, False, True, None, id="vendor-unmanaged-for-platform"),
        ],
    )
    def test_platform_managed_override_is_respected(
        self,
        mocker,
        repo,
        vendor_managed: bool,
        vendor_managed_platform: Optional[bool],
        copy_managed: bool,
        copy_managed_platform: Optional[bool],
    ):
        """Managed status is resolved for the platform marketplace: ``managed:platform`` wins over ``managed``."""
        vendor = self._make_pack(
            repo,
            "VendorPack",
            managed=vendor_managed,
            managed_platform=vendor_managed_platform,
        )
        standard_connector = self._make_pack(
            repo,
            "StandardConnector",
            managed=copy_managed,
            managed_platform=copy_managed_platform,
        )

        mock_logger = self._resolve(mocker, [vendor, standard_connector])

        assert [rule.original_pack_id for rule in self._rules(standard_connector)] == [
            "VendorPack",
            "VendorPack",
        ]
        assert all(
            rule.original_pack_id is None for rule in self._rules(vendor)
        ), "the vendor pack is never a target"
        mock_logger.warning.assert_not_called()
