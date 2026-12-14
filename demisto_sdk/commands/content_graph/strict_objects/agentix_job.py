from pydantic import Extra

from demisto_sdk.commands.content_graph.strict_objects.base_strict_model import (
    BaseOptionalVersionYaml,
)
from demisto_sdk.commands.content_graph.strict_objects.common import (
    BaseStrictModel,
    create_model,
)


class _StrictAgentixJob(BaseStrictModel):
    class Config:
        """
        Unknown top-level fields are ignored: agentix-content (job.yml, AG127/AG128)
        and the server own the job business rules, not the SDK.
        """

        extra = Extra.ignore

    id: str
    version: int
    name: str
    jobType: str


StrictAgentixJob = create_model(
    model_name="StrictAgentixJob",
    base_models=(
        _StrictAgentixJob,
        BaseOptionalVersionYaml,
    ),
)
