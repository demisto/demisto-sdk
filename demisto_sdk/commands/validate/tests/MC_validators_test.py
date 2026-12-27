from pathlib import Path
from typing import List

import pytest

from demisto_sdk.commands.common.constants import GitStatuses, MarketplaceVersions
from demisto_sdk.commands.content_graph.common import (
    TIGHTLY_COUPLED_TYPES,
    ContentType,
)
from demisto_sdk.commands.content_graph.objects.content_item import ContentItem
from demisto_sdk.commands.content_graph.objects.integration import Integration
from demisto_sdk.commands.content_graph.objects.pack import Pack
from demisto_sdk.commands.content_graph.objects.pack_content_items import (
    PackContentItems,
)
from demisto_sdk.commands.content_graph.objects.playbook import Playbook
from demisto_sdk.commands.content_graph.objects.test_playbook import TestPlaybook
from demisto_sdk.commands.validate.tests.test_tools import (
    create_modeling_rule_object,
    create_pack_object,
)
from demisto_sdk.commands.validate.validators.MC_validators.MC101_managed_pack_has_deployment_json import (
    DEPLOYMENT_JSON_FILENAME,
    ManagedPackHasDeploymentJsonValidator,
)
from demisto_sdk.commands.validate.validators.MC_validators.MC102_no_loose_item_added_to_tightly_coupled_pack import (
    NoLooseItemAddedToTightlyCoupledPackValidator,
)
from demisto_sdk.commands.validate.validators.MC_validators.MC103_manual_original_pack_id import (
    ManualOriginalPackIdValidator,
)
from demisto_sdk.commands.validate.validators.MC_validators.MC104_new_xsoar_supported_pack_must_be_managed import (
    NewXsoarSupportedPackMustBeManagedValidator,
)


@pytest.mark.parametrize(
    "managed, has_deployment_json, expected_result_len",
    [
        # Valid cases - should pass
        (False, False, 0),  # Non-managed pack, no deployment.json required
        (False, True, 0),  # Non-managed pack, deployment.json present (irrelevant)
        (True, True, 0),  # Managed pack with deployment.json present
        # Invalid cases - should fail
        (True, False, 1),  # Managed pack missing deployment.json
    ],
)
def test_ManagedPackHasDeploymentJsonValidator(
    managed, has_deployment_json, expected_result_len
):
    """
    Given:
        - Various combinations of packs with different managed values
          and presence/absence of deployment.json.

    When:
        - Running ManagedPackHasDeploymentJsonValidator.obtain_invalid_content_items.

    Then:
        - Managed packs (managed: true) must have a deployment.json file.
        - Non-managed packs are always valid regardless of deployment.json presence.
    """
    pack = create_pack_object(
        paths=["managed"],
        values=[managed],
    )

    if has_deployment_json:
        (pack.path / DEPLOYMENT_JSON_FILENAME).write_text("{}")

    invalid_content_items = (
        ManagedPackHasDeploymentJsonValidator().obtain_invalid_content_items([pack])
    )

    assert len(invalid_content_items) == expected_result_len


def test_ManagedPackHasDeploymentJsonValidator_error_message():
    """
    Given:
        - A managed pack (managed: true) without a deployment.json file.

    When:
        - Running ManagedPackHasDeploymentJsonValidator.obtain_invalid_content_items.

    Then:
        - The validation result message should mention the missing deployment.json.
    """
    pack = create_pack_object(
        paths=["managed"],
        values=[True],
    )

    invalid_content_items = (
        ManagedPackHasDeploymentJsonValidator().obtain_invalid_content_items([pack])
    )

    assert len(invalid_content_items) == 1
    assert "deployment.json" in invalid_content_items[0].message
    assert "managed" in invalid_content_items[0].message


# MC102 - NoLooseItemAddedToTightlyCoupledPackValidator

PACK_ID = "TestPack"


def _make_integration(object_id: str, deprecated: bool = False) -> Integration:
    return Integration(
        id=object_id,
        content_type=ContentType.INTEGRATION,
        node_id=f"{ContentType.INTEGRATION}:{object_id}",
        path=Path(f"{object_id}.yml"),
        fromversion="6.0.0",
        toversion="99.99.99",
        display_name=object_id,
        name=object_id,
        marketplaces=[MarketplaceVersions.XSOAR],
        deprecated=deprecated,
        type="python3",
        docker_image="demisto/python3:3.10.11.54799",
        category="Utilities",
        commands=[],
    )


def _make_playbook(object_id: str) -> Playbook:
    return Playbook(
        id=object_id,
        content_type=ContentType.PLAYBOOK,
        node_id=f"{ContentType.PLAYBOOK}:{object_id}",
        path=Path(f"{object_id}.yml"),
        fromversion="6.0.0",
        toversion="99.99.99",
        display_name=object_id,
        name=object_id,
        marketplaces=[MarketplaceVersions.XSOAR],
        deprecated=False,
        is_test=False,
    )


def _make_test_playbook(object_id: str) -> TestPlaybook:
    return TestPlaybook(
        id=object_id,
        content_type=ContentType.TEST_PLAYBOOK,
        node_id=f"{ContentType.TEST_PLAYBOOK}:{object_id}",
        path=Path(f"{object_id}.yml"),
        fromversion="6.0.0",
        toversion="99.99.99",
        display_name=object_id,
        name=object_id,
        marketplaces=[MarketplaceVersions.XSOAR],
        deprecated=False,
        is_test=True,
    )


# Maps the content types used here to their `PackContentItems` field.
CONTENT_TYPE_TO_PACK_FIELD = {
    ContentType.INTEGRATION: "integration",
    ContentType.PLAYBOOK: "playbook",
    ContentType.TEST_PLAYBOOK: "test_playbook",
}


def _make_pack(
    content_items: List[ContentItem],
    support: str = "xsoar",
) -> Pack:
    """Build a real ``Pack`` with the given items; ``support`` matters, since only xsoar packs are split."""
    pack_content_items = PackContentItems()
    for item in content_items:
        getattr(
            pack_content_items, CONTENT_TYPE_TO_PACK_FIELD[item.content_type]
        ).append(item)

    pack = Pack(
        object_id=PACK_ID,
        content_type=ContentType.PACK,
        node_id=f"Pack:{PACK_ID}",
        path=Path(PACK_ID),
        name=PACK_ID,
        display_name=PACK_ID,
        marketplaces=[MarketplaceVersions.XSOAR],
        current_version="1.0.0",
        description="A pack used to exercise MC102.",
        created="2024-01-01T00:00:00Z",
        support=support,
        author="Cortex XSOAR",
        certification="certified",
        hidden=False,
        deprecated=False,
        tags=[],
        categories=[],
        useCases=[],
        keywords=[],
        contentItems=pack_content_items,
    )
    for item in content_items:
        item.pack = pack
    return pack


def test_MC102_loosely_coupled_item_added_to_fully_tightly_coupled_pack_fails():
    """A loose playbook added to a fully tightly coupled pack is reported."""
    assert (
        ContentType.INTEGRATION in TIGHTLY_COUPLED_TYPES
        and ContentType.PLAYBOOK not in TIGHTLY_COUPLED_TYPES
    ), "test premise: an integration is tightly coupled and a playbook is loosely coupled"
    added_playbook = _make_playbook("MyPlaybook")
    _make_pack([_make_integration("MyIntegration"), added_playbook])

    results = (
        NoLooseItemAddedToTightlyCoupledPackValidator().obtain_invalid_content_items(
            [added_playbook]
        )
    )

    assert len(results) == 1
    assert "MyPlaybook" in results[0].message
    assert PACK_ID in results[0].message


def test_MC102_tightly_coupled_item_added_to_fully_tightly_coupled_pack_passes():
    """A tightly coupled integration added to a tightly coupled pack is not reported."""
    added_integration = _make_integration("NewIntegration")
    _make_pack([_make_integration("MyIntegration"), added_integration])

    assert not NoLooseItemAddedToTightlyCoupledPackValidator().obtain_invalid_content_items(
        [added_integration]
    )


def test_MC102_pack_already_holding_a_loosely_coupled_item_passes():
    """A pack that already mixed couplings is not reported."""
    added_playbook = _make_playbook("NewPlaybook")
    _make_pack(
        [
            _make_integration("MyIntegration"),
            _make_playbook("ExistingPlaybook"),
            added_playbook,
        ]
    )

    assert not NoLooseItemAddedToTightlyCoupledPackValidator().obtain_invalid_content_items(
        [added_playbook]
    )


def test_MC102_brand_new_pack_passes():
    """A brand-new pack, whose every item is part of this change, is not reported."""
    added_integration = _make_integration("MyIntegration")
    added_playbook = _make_playbook("MyPlaybook")
    _make_pack([added_integration, added_playbook])

    assert not NoLooseItemAddedToTightlyCoupledPackValidator().obtain_invalid_content_items(
        [added_integration, added_playbook]
    )


def test_MC102_non_xsoar_supported_pack_passes():
    """A partner-supported pack never splits, so it is not reported."""
    added_playbook = _make_playbook("MyPlaybook")
    _make_pack(
        [_make_integration("MyIntegration"), added_playbook],
        support="partner",
    )

    assert not NoLooseItemAddedToTightlyCoupledPackValidator().obtain_invalid_content_items(
        [added_playbook]
    )


def test_MC102_added_test_playbook_is_ignored():
    """An added test playbook is not reported: test items never reach Managed Content."""
    added_test_playbook = _make_test_playbook("MyTestPlaybook")
    _make_pack([_make_integration("MyIntegration"), added_test_playbook])

    assert not NoLooseItemAddedToTightlyCoupledPackValidator().obtain_invalid_content_items(
        [added_test_playbook]
    )


OWN_PACK = (
    "<own pack>"  # Placeholder for the rule's own pack ID, resolved inside the test.
)


@pytest.mark.parametrize(
    "original_pack_id, managed, expected_reason",
    [
        pytest.param("VendorPack", True, None, id="valid-manual-value"),
        pytest.param(None, False, None, id="no-original-pack-id"),
        pytest.param("", True, "the value is empty", id="empty-value"),
        pytest.param(
            "VendorPack",
            False,
            "it is allowed only in a managed (Standard Connector) pack",
            id="not-managed",
        ),
        pytest.param(
            OWN_PACK, True, "it must not point to the item's own pack", id="own-pack-id"
        ),
    ],
)
def test_ManualOriginalPackIdValidator(
    original_pack_id: str | None, managed: bool, expected_reason: str | None
):
    """
    Given:
        - A Modeling Rule with or without an original_pack_id key, in a managed or non-managed pack.

    When:
        - Running ManualOriginalPackIdValidator.obtain_invalid_content_items.

    Then:
        - No result for a valid manual value in a managed pack, or when the key is absent.
        - One result with the matching reason otherwise.
    """
    pack = create_pack_object(paths=["managed"], values=[managed])
    value = pack.object_id if original_pack_id == OWN_PACK else original_pack_id
    paths, values = (
        (["original_pack_id"], [value])
        if original_pack_id is not None
        else (None, None)
    )
    modeling_rule = create_modeling_rule_object(paths=paths, values=values)
    modeling_rule.pack = pack

    results = ManualOriginalPackIdValidator().obtain_invalid_content_items(
        [modeling_rule]
    )

    if expected_reason is None:
        assert not results
        return
    assert len(results) == 1
    assert results[0].message.startswith("The original_pack_id key in ")
    assert expected_reason in results[0].message


@pytest.mark.parametrize(
    "support, marketplaces, has_integration, managed, managed_platform, expected_failures",
    [
        pytest.param("xsoar", ["platform"], True, False, None, 1, id="not managed"),
        pytest.param(
            "xsoar", ["xsoar", "platform"], True, False, None, 0, id="also on xsoar"
        ),
        pytest.param(
            "xsoar",
            ["marketplacev2", "platform"],
            True,
            False,
            None,
            0,
            id="also on marketplacev2",
        ),
        pytest.param("xsoar", ["platform"], True, True, None, 0, id="managed"),
        pytest.param(
            "xsoar", ["platform"], True, False, True, 0, id="managed for platform"
        ),
        pytest.param("xsoar", ["platform"], False, False, None, 0, id="no integration"),
        pytest.param("xsoar", ["xsoar"], True, False, None, 0, id="not on platform"),
        pytest.param("partner", ["platform"], True, False, None, 0, id="partner"),
        pytest.param("community", ["platform"], True, False, None, 0, id="community"),
    ],
)
def test_MC104_new_xsoar_supported_pack_must_be_managed(
    support: str,
    marketplaces: List[str],
    has_integration: bool,
    managed: bool,
    managed_platform: bool | None,
    expected_failures: int,
):
    """
    Given: a pack with the given support level, marketplaces, content and managed fields.
    When: running MC104.
    Then: only unmanaged, xsoar-supported, platform-only connectus packs with an integration fail.
    """
    pack = create_pack_object(
        paths=["support", "marketplaces", "managed", "managed:platform", "source"],
        values=[support, marketplaces, managed, managed_platform, "connectus"],
    )
    if has_integration:
        pack.content_items.integration.append(_make_integration("MyIntegration"))

    results = (
        NewXsoarSupportedPackMustBeManagedValidator().obtain_invalid_content_items(
            [pack]
        )
    )

    assert len(results) == expected_failures
    if expected_failures:
        assert pack.object_id in results[0].message
        assert "managed: true" in results[0].message


@pytest.mark.parametrize(
    "metadata, expected_failures",
    [
        pytest.param({"source": "connectus"}, 1, id="connectus, managed missing"),
        pytest.param({"managed": False, "source": "connectus"}, 1, id="connectus"),
        pytest.param({"managed": True, "source": "connectus"}, 0, id="managed"),
        pytest.param({"managed": False}, 0, id="no source"),
        pytest.param({"managed": False, "source": "agentix"}, 0, id="other source"),
        pytest.param({"managed": True, "source": "agentix"}, 0, id="managed other"),
        pytest.param(
            {"managed": False, "source:platform": "connectus"},
            1,
            id="connectus for platform",
        ),
        pytest.param(
            {"managed": False, "source": "connectus", "source:platform": "agentix"},
            0,
            id="other source for platform",
        ),
        pytest.param(
            {"managed": True, "managed:platform": False, "source": "connectus"},
            1,
            id="unmanaged for platform",
        ),
    ],
)
def test_MC104_fails_only_unmanaged_connectus_packs(
    metadata: dict, expected_failures: int
):
    """
    Given: a new xsoar-supported, platform-only pack with an integration.
    When: running MC104.
    Then: it fails only when the platform source is connectus and the pack is not managed.
    """
    metadata = {"support": "xsoar", "marketplaces": ["platform"], **metadata}
    pack = create_pack_object(paths=list(metadata), values=list(metadata.values()))
    pack.content_items.integration.append(_make_integration("MyIntegration"))

    results = (
        NewXsoarSupportedPackMustBeManagedValidator().obtain_invalid_content_items(
            [pack]
        )
    )

    assert len(results) == expected_failures


@pytest.mark.parametrize(
    "git_status, expected_should_run",
    [
        pytest.param(GitStatuses.ADDED, True, id="new pack"),
        pytest.param(GitStatuses.MODIFIED, False, id="modified pack"),
        pytest.param(GitStatuses.RENAMED, False, id="renamed pack"),
        pytest.param(None, False, id="pack metadata unchanged"),
    ],
)
def test_MC104_runs_only_on_new_packs(
    git_status: GitStatuses | None, expected_should_run: bool
):
    """
    Given: a pack whose pack_metadata.json has the given git status.
    When: checking whether MC104 should run.
    Then: it runs only on newly added packs, so existing packs are not affected.
    """
    pack = create_pack_object()
    pack.git_status = git_status

    assert (
        NewXsoarSupportedPackMustBeManagedValidator().should_run(
            pack,
            ignorable_errors=[],
            support_level_dict={},
            running_execution_mode=None,
        )
        is expected_should_run
    )
