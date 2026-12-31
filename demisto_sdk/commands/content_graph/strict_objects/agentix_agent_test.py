import pytest
from pydantic import ValidationError

from demisto_sdk.commands.content_graph.strict_objects.agentix_agent import Mcp


@pytest.mark.parametrize("tags", [[], ["namespace:XQLOptimizer"]])
def test_mcp_accepts_tags(tags):
    assert Mcp(server_url="https://mcp", tags=tags).tags == tags


def test_mcp_rejects_unknown_field():
    with pytest.raises(ValidationError):
        Mcp(server_url="https://mcp", unknown="x")
