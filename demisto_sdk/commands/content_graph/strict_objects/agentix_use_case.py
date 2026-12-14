from typing import Literal, Optional

from pydantic import Extra

from demisto_sdk.commands.content_graph.strict_objects.base_strict_model import (
    AgentixBase,
)


class StrictAgentixUseCase(AgentixBase):
    """Strict-validation model for an ``AgentixUseCase`` content item.

    Uses the ``AgentixBase`` schema (``commonfields``, ``name``, ``description``
    and the common Agentix fields) plus the optional ``sub_type``, which must be
    ``huntplan`` when set. The use case body lives in the ``<Name>_huntplan.yml``
    side file and is not part of this model.
    """

    sub_type: Optional[Literal["huntplan"]] = None

    class Config:
        """Unknown top-level fields are ignored (not forbidden), like AgentixSkill."""

        extra = Extra.ignore
