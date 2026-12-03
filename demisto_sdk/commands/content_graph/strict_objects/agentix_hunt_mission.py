from pydantic import Extra

from demisto_sdk.commands.content_graph.strict_objects.base_strict_model import (
    AgentixBase,
)


class StrictAgentixHuntMission(AgentixBase):
    """Strict-validation model for an ``AgentixHuntMission`` content item.

    Uses the ``AgentixBase`` schema as is (``commonfields``, ``name``,
    ``description`` and the common Agentix fields). The mission use case lives
    in the ``<Name>_mission.yml`` side file and is not part of this model.
    """

    class Config:
        """Unknown top-level fields are ignored (not forbidden), like AgentixSkill."""

        extra = Extra.ignore
