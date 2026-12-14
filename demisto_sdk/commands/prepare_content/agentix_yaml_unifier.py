import copy
from pathlib import Path
from typing import Optional

from ruamel.yaml.error import YAMLError  # noqa:TID251 - only importing the error is OK

from demisto_sdk.commands.common.constants import (
    AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.logger import logger
from demisto_sdk.commands.common.tools import yaml_safe_load
from demisto_sdk.commands.prepare_content.agentix_markdown_unifier import (
    AgentixMarkdownUnifier,
)

# AgentixThreatHuntUseCase: the unified item is one flat mapping (no ``commonfields``, no ``content``).
AGENTIX_THREAT_HUNT_USE_CASE_SUB_TYPE = "threathunt"
# Item-level keys that open the flat mapping, in this order (when present).
# The other item-level keys follow in their item order, then the body keys in their body order.
AGENTIX_THREAT_HUNT_USE_CASE_HEAD_KEYS = (
    "id",
    "version",
    "name",
    "description",
    "sub_type",
    "fromversion",
)
# Body keys that are dropped: ``name`` repeats the item id.
AGENTIX_THREAT_HUNT_USE_CASE_DROPPED_BODY_KEYS = ("name",)
# Body keys that are rejected: the use case ``id`` comes from the item ``commonfields.id``.
AGENTIX_THREAT_HUNT_USE_CASE_RESERVED_BODY_KEYS = ("id",)


class AgentixYamlUnifier(AgentixMarkdownUnifier):
    """YAML variant of ``AgentixMarkdownUnifier``.

    Reads a YAML side file next to the main file and inserts its parsed content
    (not its raw text) into the item. Side-file lookup is inherited.
    """

    @classmethod
    def _load_side_file(
        cls,
        path: Path,
        *,
        file_name: Optional[str] = None,
        file_suffix: Optional[str] = None,
    ) -> Optional[dict]:
        """Return the parsed YAML side file next to ``path``, or None when it is missing or empty.

        A missing or empty side file warns; a side file that is not valid YAML (incl. duplicate
        keys) or not a mapping raises ValueError.
        """
        # The inherited lookup is file-type agnostic; here it finds the YAML side file.
        side_file = cls._get_existing_markdown_file(
            path.parent, file_name=file_name, file_suffix=file_suffix
        )
        if not side_file:
            logger.warning(f"No YAML side file found in '{path.parent}'")
            return None
        try:
            content = yaml_safe_load.load(side_file.read_text(encoding="utf-8"))
        except YAMLError as e:
            raise ValueError(
                f"YAML side file '{side_file}' is not valid YAML: {e}"
            ) from e
        if content is None:
            logger.warning(f"YAML side file '{side_file}' is empty")
            return None
        if not isinstance(content, dict):
            raise ValueError(
                f"YAML side file '{side_file}' must be a mapping at the top level, "
                f"got {type(content).__name__}"
            )
        logger.debug(f"Loaded YAML side file '{side_file.name}'")
        return content

    @classmethod
    def unify(
        cls,
        path: Path,
        data: dict,
        marketplace: Optional[MarketplaceVersions] = None,
        *,
        target_field: Optional[str] = None,
        file_name: Optional[str] = None,
        file_suffix: Optional[str] = None,
        **kwargs,
    ) -> dict:
        """Return a copy of ``data`` with ``target_field`` set to the parsed side file.

        A missing or empty side file warns and leaves ``target_field`` unset; a side file
        that is not valid YAML (incl. duplicate keys) or not a mapping raises ValueError.
        """
        if not target_field:
            raise ValueError("'target_field' must be provided.")

        unified = copy.deepcopy(data)
        content = cls._load_side_file(
            path, file_name=file_name, file_suffix=file_suffix
        )
        if content is not None:
            unified[target_field] = content
            logger.debug(f"Inserted the YAML side file into '{target_field}'")
        return unified

    @classmethod
    def unify_threat_hunt_use_case(cls, path: Path, data: dict) -> dict:
        """Flatten an AgentixThreatHuntUseCase item and its ``<folder>_threathuntusecase.yml`` body.

        The result is one flat mapping, without ``commonfields`` and ``content``:

        1. ``id``, ``version`` (from ``commonfields``), ``name``, ``description``,
           ``sub_type`` (always ``threathunt``), ``fromversion``;
        2. the other item-level keys (e.g. ``toversion``, ``supportedModules``,
           ``marketplaces``, ``internal``), in their item order;
        3. the body keys, in their body order, without the body ``name``.

        Raises ValueError when the body defines ``id`` (the use case id comes from
        ``commonfields.id``), when a key is set both at the item level and in the body, when
        ``id``/``version`` are set both in ``commonfields`` and at the item root, or when the
        item ``sub_type`` is not ``threathunt``. A body ``name`` that matches neither the item
        ``id`` nor the item ``name`` only warns (the item value is kept). A missing or empty
        body warns and returns the flat item alone; a broken body raises (see ``_load_side_file``).
        """
        item = copy.deepcopy(dict(data))
        common_fields = item.pop("commonfields", None) or {}
        if not isinstance(common_fields, dict):
            raise ValueError(
                f"'{path}': 'commonfields' must be a mapping, "
                f"got {type(common_fields).__name__}"
            )
        for key in ("id", "version"):
            if key not in common_fields:
                continue
            if key in item:
                raise ValueError(
                    f"'{path}': '{key}' is set both in 'commonfields' and at the root"
                )
            item[key] = common_fields[key]

        sub_type = item.get("sub_type")
        if sub_type not in (None, AGENTIX_THREAT_HUNT_USE_CASE_SUB_TYPE):
            raise ValueError(
                f"'{path}': 'sub_type' must be '{AGENTIX_THREAT_HUNT_USE_CASE_SUB_TYPE}', "
                f"got {sub_type!r}"
            )
        item["sub_type"] = AGENTIX_THREAT_HUNT_USE_CASE_SUB_TYPE

        flat = {
            key: item.pop(key)
            for key in AGENTIX_THREAT_HUNT_USE_CASE_HEAD_KEYS
            if key in item
        }
        flat.update(item)

        body = cls._load_side_file(
            path, file_suffix=AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX
        )
        if not body:
            return flat

        if reserved := [
            key
            for key in AGENTIX_THREAT_HUNT_USE_CASE_RESERVED_BODY_KEYS
            if key in body
        ]:
            body_file = cls._get_existing_markdown_file(
                path.parent, file_suffix=AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX
            )
            raise ValueError(
                f"'{body_file or path}': the use case body must not define "
                f"{', '.join(repr(key) for key in reserved)}; the use case id comes from "
                "'commonfields.id' in the item YAML"
            )

        body_name = body.get("name")
        if body_name is not None and body_name not in (
            flat.get("id"),
            flat.get("name"),
        ):
            logger.warning(
                f"'{path}': the use case body name {body_name!r} matches neither the item "
                f"id {flat.get('id')!r} nor the item name {flat.get('name')!r}; "
                "keeping the item name"
            )
        body_keys = [
            key
            for key in body
            if key not in AGENTIX_THREAT_HUNT_USE_CASE_DROPPED_BODY_KEYS
        ]
        if collisions := [key for key in body_keys if key in flat]:
            raise ValueError(
                f"'{path}': key(s) {', '.join(collisions)} are set both in the item and in "
                f"the '{AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX}' body"
            )
        flat.update({key: body[key] for key in body_keys})
        logger.debug(f"Flattened the threat hunt use case body into '{path.name}'")
        return flat
