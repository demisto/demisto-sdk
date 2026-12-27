"""Fixed values of the Preview support tier.

The wording is approved by Legal (epic CIAC-19127) and is also used by the content-generator mode
(content-configuration, ``rules/code-generator/rules.md``, section "Preview Support Tier").
It must be used as is, so it is only ever compared and never edited.
"""

import re

PREVIEW_SUPPORT_LEVEL = "preview"
PREVIEW_AUTHOR = "Palo Alto Networks (Preview)"

PREVIEW_YAML_DESCRIPTION = (
    "This connector provides early access to pre-GA functionality. Because it has not yet reached "
    "General Availability (GA) standards, features are still evolving, support is limited, and "
    "breaking changes may occur. Testing in a non-production environment is recommended."
)

PREVIEW_README_NOTICE = """\
This connector is currently in Preview, providing early access to integrations built for \
emerging use cases. Preview content has not yet reached General Availability (GA) quality \
standards and differs from standard releases in the following ways:"""


def normalize_preview_text(text: str) -> str:
    """Makes the comparison insensitive to line wrapping, blockquote marks and extra whitespace.

    Args:
        text: The text to normalize.

    Returns:
        The text without leading ``>`` marks, with every whitespace run collapsed to one space.
    """
    without_quote_marks = re.sub(r"(?m)^[ \t]*>[ \t]?", "", text or "")
    collapsed = " ".join(without_quote_marks.split())
    # Packs say either "This connector" or "This integration", both are accepted.
    return re.sub(r"\bThis (?:connector|integration)\b", "This integration", collapsed)


def is_preview_support_level(support: str) -> bool:
    return (support or "").strip().casefold() == PREVIEW_SUPPORT_LEVEL


def is_preview_content_item(content_item) -> bool:
    """Whether the pack of the content item has the preview support level.

    An integration's own ``support`` follows its ``supportlevelheader``, which can differ from
    the pack, so the pack's support level is the one that decides.

    Args:
        content_item: A pack, or a content item that belongs to a pack.

    Returns:
        True when the pack's support level is ``preview``.
    """
    pack = getattr(content_item, "pack", None)
    if pack is None or pack is content_item:
        return is_preview_support_level(getattr(content_item, "support", ""))
    return is_preview_support_level(getattr(pack, "support", ""))
