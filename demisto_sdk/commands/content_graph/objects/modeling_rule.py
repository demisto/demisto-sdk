from functools import cached_property
from pathlib import Path
from typing import Optional

from pydantic.fields import Field

from demisto_sdk.commands.common.constants import (
    MarketplaceVersions,
)
from demisto_sdk.commands.common.handlers import JSON_Handler
from demisto_sdk.commands.content_graph.common import (
    ORIGINAL_PACK_ID_KEY,
    ContentType,
)
from demisto_sdk.commands.content_graph.objects.content_item_xsiam import (
    ContentItemXSIAM,
)
from demisto_sdk.commands.content_graph.parsers.related_files import (
    SchemaRelatedFile,
    XifRelatedFile,
)
from demisto_sdk.commands.prepare_content.rule_unifier import RuleUnifier

json = JSON_Handler()


def add_original_pack_id_if_absent(
    data: dict, original_pack_id: Optional[str]
) -> dict:
    """Writes ``original_pack_id`` into the upload data of a modeling/parsing rule.

    A key already present in the YAML is a manual value: it is kept as is and never overwritten.
    Nothing is written when ``original_pack_id`` is empty.
    """
    if original_pack_id and ORIGINAL_PACK_ID_KEY not in data:
        data[ORIGINAL_PACK_ID_KEY] = original_pack_id
    return data


class ModelingRule(ContentItemXSIAM, content_type=ContentType.MODELING_RULE):  # type: ignore[call-arg]
    rules_key: Optional[str] = Field(default="", alias="rules")
    schema_key: Optional[str] = Field(default="", alias="schema")
    original_pack_id: Optional[str] = None

    def summary(
        self,
        marketplace: Optional[MarketplaceVersions] = None,
        incident_to_alert: bool = False,
    ) -> dict:
        summary = super().summary(marketplace, incident_to_alert)
        summary["datasets"] = list(json.loads(self.data.get("schema") or "{}").keys())
        return summary

    def prepare_for_upload(
        self,
        current_marketplace: MarketplaceVersions = MarketplaceVersions.MarketplaceV2,
        **kwargs,
    ) -> dict:
        if not kwargs.get("unify_only"):
            data = super().prepare_for_upload(current_marketplace)
        else:
            data = self._data_without_build_flags()
        data = add_original_pack_id_if_absent(data, self.original_pack_id)
        data = RuleUnifier.unify(self.path, data, current_marketplace)
        return data

    @staticmethod
    def match(_dict: dict, path: Path) -> bool:
        if "rules" in _dict and Path(path).suffix == ".yml":
            # we don't want to match the correlation rule
            if (
                not (
                    "global_rule_id" in _dict
                    or (
                        isinstance(_dict, list)
                        and _dict
                        and "global_rule_id" in _dict[0]
                    )
                )
                and "samples" not in _dict
            ):
                return True
        return False

    @cached_property
    def xif_file(self) -> XifRelatedFile:
        return XifRelatedFile(self.path, git_sha=self.git_sha)

    @cached_property
    def schema_file(self) -> SchemaRelatedFile:
        return SchemaRelatedFile(self.path, git_sha=self.git_sha)
