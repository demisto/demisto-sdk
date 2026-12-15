from typing import Optional

from pydantic import Extra

from demisto_sdk.commands.content_graph.strict_objects.base_strict_model import (
    AgentixBase,
)


class StrictAgentixHuntPlan(AgentixBase):
    """Strict-validation model for an ``AgentixHuntPlan`` content item.

    The ``AgentixBase`` schema plus the Skill-like ``content`` field (the
    ``<Name>_huntplan.md`` body). A legacy ``sub_type`` is ignored and never uploaded.
    """

    class Config:
        """Unknown top-level fields are ignored (not forbidden), like AgentixSkill."""

        extra = Extra.ignore

    content: Optional[str] = None
