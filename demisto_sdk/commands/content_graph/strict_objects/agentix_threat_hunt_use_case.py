from typing import Optional

from pydantic import Extra

from demisto_sdk.commands.content_graph.strict_objects.base_strict_model import (
    AgentixBase,
)


class StrictAgentixThreatHuntUseCase(AgentixBase):
    """Strict-validation model for an ``AgentixThreatHuntUseCase`` content item.

    Uses the ``AgentixBase`` schema (``commonfields``, ``name``, ``description``
    and the common Agentix fields) plus the optional ``sub_type`` (e.g.
    ``threathunt``). The use case body lives in the ``<Name>_threathuntusecase.yml``
    side file and is not part of this model.
    """

    sub_type: Optional[str] = None

    class Config:
        """Unknown top-level fields are ignored (not forbidden), like AgentixSkill."""

        extra = Extra.ignore
