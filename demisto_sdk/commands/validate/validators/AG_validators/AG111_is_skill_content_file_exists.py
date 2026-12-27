from __future__ import annotations

from typing import Iterable, List, Union

from demisto_sdk.commands.common.constants import (
    AGENTIX_HUNT_PLAN_DIR,
    AGENTIX_SKILLS_DIR,
)
from demisto_sdk.commands.common.logger import logger
from demisto_sdk.commands.content_graph.objects.agentix_hunt_plan import (
    AgentixHuntPlan,
)
from demisto_sdk.commands.content_graph.objects.agentix_skill import AgentixSkill
from demisto_sdk.commands.content_graph.parsers.related_files import RelatedFileType
from demisto_sdk.commands.prepare_content.agentix_markdown_unifier import (
    AGENTIX_HUNT_PLAN_FILE_SUFFIX,
    AGENTIX_SKILL_FILE_SUFFIX,
)
from demisto_sdk.commands.validate.validators.base_validator import (
    BaseValidator,
    ValidationResult,
)

ContentTypes = Union[AgentixSkill, AgentixHuntPlan]


class IsSkillContentFileExistsValidator(BaseValidator[ContentTypes]):
    error_code = "AG111"
    description = (
        "Checks that the AgentixSkill or AgentixHuntPlan follows the required package "
        "format (a 'NAME_skill.md' / 'NAME_huntplan.md' body file next to 'NAME.yml')."
    )
    error_message = (
        "The {0} '{1}' is missing its content file. "
        "Please create a file named '{2}{3}' in the item's directory "
        "('Packs/{4}/{5}/{2}/{2}{3}')."
    )
    related_field = "content"
    rationale = (
        "An AgentixSkill or AgentixHuntPlan package must contain a 'NAME.yml' schema "
        "file and a 'NAME_skill.md' / 'NAME_huntplan.md' body file in the same "
        "directory. The body is merged into the 'content' field at upload time, "
        "so the body file is required for the item to be valid."
    )
    related_file_type = [
        RelatedFileType.SKILL_CONTENT,
        RelatedFileType.AGENTIX_HUNT_PLAN_CONTENT,
    ]

    def obtain_invalid_content_items(
        self, content_items: Iterable[ContentTypes]
    ) -> List[ValidationResult]:
        content_items = list(content_items)
        logger.debug(f"[{self.error_code}] Running on {len(content_items)} item(s).")
        results: List[ValidationResult] = []
        for content_item in content_items:
            if isinstance(content_item, AgentixHuntPlan):
                item_type = "AgentixHuntPlan"
                exists = content_item.hunt_plan_content_file.exist
                suffix = AGENTIX_HUNT_PLAN_FILE_SUFFIX
                folder = AGENTIX_HUNT_PLAN_DIR
            else:
                item_type = "AgentixSkill"
                exists = content_item.skill_content_file.exist
                suffix = AGENTIX_SKILL_FILE_SUFFIX
                folder = AGENTIX_SKILLS_DIR
            logger.debug(
                f"[{self.error_code}] {item_type} '{content_item.display_name}': "
                f"content file exists={exists}."
            )
            if not exists:
                results.append(
                    ValidationResult(
                        validator=self,
                        message=self.error_message.format(
                            item_type,
                            content_item.display_name,
                            content_item.path.parent.name,
                            suffix,
                            content_item.pack_name,
                            folder,
                        ),
                        content_object=content_item,
                    )
                )
        logger.debug(
            f"[{self.error_code}] Finished. Found {len(results)} invalid item(s)."
        )
        return results
