import pytest

from demisto_sdk.commands.validate.tests.test_tools import (
    create_modeling_rule_object,
    create_pack_object,
)
from demisto_sdk.commands.validate.validators.MC_validators.MC101_managed_pack_has_deployment_json import (
    DEPLOYMENT_JSON_FILENAME,
    ManagedPackHasDeploymentJsonValidator,
)
from demisto_sdk.commands.validate.validators.MC_validators.MC103_manual_original_pack_id import (
    ManualOriginalPackIdValidator,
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
