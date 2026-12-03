from typing import List, Literal, Optional

from pydantic import Extra, Field

from demisto_sdk.commands.common.constants import MarketplaceVersions
from demisto_sdk.commands.content_graph.strict_objects.base_strict_model import (
    BaseOptionalVersionYaml,
)
from demisto_sdk.commands.content_graph.strict_objects.common import (
    DESCRIPTION_DYNAMIC_MODEL,
    NAME_DYNAMIC_MODEL,
    BaseStrictModel,
    SupportedFeaturesList,
    create_model,
)


class AgentixJobMetadata(BaseStrictModel):
    class Config:
        """Extra metadata keys are allowed."""

        extra = Extra.allow

    agent_id: Optional[str] = None
    prompt_id: Optional[str] = None


class AgentixJobTriggerSpec(BaseStrictModel):
    class Config:
        """Extra trigger spec keys are allowed."""

        extra = Extra.allow

    intervalMinutes: Optional[int] = None
    count: Optional[int] = None


class _StrictAgentixJob(BaseStrictModel):
    class Config:
        """
        Unknown top-level fields are ignored (not forbidden), so an Agentix Job
        carrying a field not yet defined in this schema does not fail ST110.
        """

        extra = Extra.ignore

    id: str
    version: int
    name: str
    jobType: str
    description: Optional[str] = None
    system: Optional[bool] = None
    locked: Optional[bool] = None
    marketplaces: Optional[List[MarketplaceVersions]] = None
    supportedModules: Optional[List[str]] = Field(None, alias="supportedModules")
    supportedFeatures: Optional[SupportedFeaturesList] = None
    jobName: Optional[str] = None
    uniquenessKey: Optional[str] = None
    metadata: Optional[AgentixJobMetadata] = None
    entityType: Optional[str] = None
    entityId: Optional[str] = None
    assignee: Optional[str] = None
    status: Optional[str] = None
    triggerType: Optional[Literal["interval", "onetime"]] = None
    triggerSpec: Optional[AgentixJobTriggerSpec] = None
    queuePolicy: Optional[str] = None
    is_content_private: Optional[bool] = None


StrictAgentixJob = create_model(
    model_name="StrictAgentixJob",
    base_models=(
        _StrictAgentixJob,
        BaseOptionalVersionYaml,
        NAME_DYNAMIC_MODEL,
        DESCRIPTION_DYNAMIC_MODEL,
    ),
)
