import pytest

from demisto_sdk.commands.common.preview_support import (
    PREVIEW_AUTHOR,
    PREVIEW_README_NOTICE,
    PREVIEW_YAML_DESCRIPTION,
    normalize_preview_text,
)
from demisto_sdk.commands.validate.tests.test_tools import (
    REPO,
    create_integration_object,
    create_pack_object,
)
from demisto_sdk.commands.validate.validators.IN_validators.IN173_is_preview_integration_description_valid import (
    IsPreviewIntegrationDescriptionValidValidator,
)
from demisto_sdk.commands.validate.validators.PA_validators.PA138_is_preview_pack_author_valid import (
    IsPreviewPackAuthorValidValidator,
)
from demisto_sdk.commands.validate.validators.RM_validators.RM118_is_preview_readme_notice_valid import (
    IsPreviewReadmeNoticeValidValidator,
)
from TestSuite.repo import ChangeCWD

QUOTED_README_NOTICE = "\n".join(
    f"> {line}".rstrip() for line in PREVIEW_README_NOTICE.splitlines()
)


@pytest.mark.parametrize(
    "support, author, expected_failures",
    [
        ("preview", PREVIEW_AUTHOR, 0),
        ("preview", "Cortex XSOAR", 1),
        ("PREVIEW", "Someone", 1),
        ("xsoar", "Cortex XSOAR", 0),
        ("partner", "Someone", 0),
    ],
)
def test_PA138_is_preview_pack_author_valid(support, author, expected_failures):
    """
    Given: a pack with a support level and an author.
    When: running PA138.
    Then: only a preview pack without the Preview author fails.
    """
    pack = create_pack_object(paths=["support", "author"], values=[support, author])
    results = IsPreviewPackAuthorValidValidator().obtain_invalid_content_items([pack])
    assert len(results) == expected_failures
    if expected_failures:
        assert PREVIEW_AUTHOR in results[0].message


@pytest.mark.parametrize(
    "support, description, expected_failures",
    [
        ("preview", f"{PREVIEW_YAML_DESCRIPTION} Own description.", 0),
        ("preview", PREVIEW_YAML_DESCRIPTION, 0),
        (
            "preview",
            PREVIEW_YAML_DESCRIPTION.replace(" ", "\n", 3) + " Own description.",
            0,
        ),
        ("preview", "Own description.", 1),
        ("preview", f"Own description. {PREVIEW_YAML_DESCRIPTION}", 0),
        (
            "preview",
            "Own description. "
            + PREVIEW_YAML_DESCRIPTION.replace("This connector", "This integration"),
            0,
        ),
        ("preview", f"{PREVIEW_YAML_DESCRIPTION[:-10]} Own description.", 1),
        ("xsoar", "Own description.", 0),
    ],
)
def test_IN173_is_preview_integration_description_valid(
    support, description, expected_failures
):
    """
    Given: an integration of a pack with a support level and a YAML description.
    When: running IN173.
    Then: only a preview integration whose description does not contain the Preview text fails.
    """
    with ChangeCWD(REPO.path):
        integration = create_integration_object(
            paths=["description"],
            values=[description],
            pack_info={"support": support},
        )
        results = IsPreviewIntegrationDescriptionValidValidator().obtain_invalid_content_items(
            [integration]
        )
    assert len(results) == expected_failures


def test_integration_validators_use_the_pack_support_level():
    """
    Given: an integration whose YAML has the 'community' supportlevelheader, in a 'preview' pack.
    When: running IN173 and RM118.
    Then: both fail, since the pack support level decides and not the integration's own header.
    """
    with ChangeCWD(REPO.path):
        integration = create_integration_object(
            paths=["description", "supportlevelheader"],
            values=["Own description.", "community"],
            pack_info={"support": "preview"},
            readme_content="## Overview",
        )
        assert integration.support == "community"
        description_results = IsPreviewIntegrationDescriptionValidValidator().obtain_invalid_content_items(
            [integration]
        )
        readme_results = (
            IsPreviewReadmeNoticeValidValidator().obtain_invalid_content_items(
                [integration]
            )
        )
    assert len(description_results) == 1
    assert len(readme_results) == 1


@pytest.mark.parametrize(
    "support, readme, expected_failures",
    [
        ("preview", f"{PREVIEW_README_NOTICE}\n\n## Overview", 0),
        ("preview", f"{QUOTED_README_NOTICE}\n\n## Overview", 0),
        ("preview", f"# Pack\n\n{PREVIEW_README_NOTICE}", 0),
        ("preview", "## Overview", 1),
        ("preview", "", 1),
        ("preview", "This connector is currently in Preview.", 1),
        (
            "preview",
            PREVIEW_README_NOTICE.replace("This connector", "This integration"),
            0,
        ),
        ("xsoar", "## Overview", 0),
    ],
)
def test_RM118_is_preview_readme_notice_valid_integration(
    support, readme, expected_failures
):
    """
    Given: an integration of a pack with a support level and a README.
    When: running RM118.
    Then: only a preview integration whose README lacks the Preview notice fails.
    """
    with ChangeCWD(REPO.path):
        integration = create_integration_object(
            pack_info={"support": support}, readme_content=readme
        )
        results = IsPreviewReadmeNoticeValidValidator().obtain_invalid_content_items(
            [integration]
        )
    assert len(results) == expected_failures


@pytest.mark.parametrize(
    "support, readme, expected_failures",
    [
        ("preview", PREVIEW_README_NOTICE, 0),
        ("preview", "## Overview", 1),
        ("xsoar", "## Overview", 0),
    ],
)
def test_RM118_is_preview_readme_notice_valid_pack(support, readme, expected_failures):
    """
    Given: a pack with a support level and a README.
    When: running RM118.
    Then: only a preview pack whose README lacks the Preview notice fails.
    """
    pack = create_pack_object(
        paths=["support", "author"],
        values=[support, PREVIEW_AUTHOR],
        readme_text=readme,
    )
    results = IsPreviewReadmeNoticeValidValidator().obtain_invalid_content_items([pack])
    assert len(results) == expected_failures


def test_normalize_preview_text_ignores_quote_marks_and_wrapping():
    assert normalize_preview_text(QUOTED_README_NOTICE) == normalize_preview_text(
        PREVIEW_README_NOTICE
    )
