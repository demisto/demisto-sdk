from typing import Optional

from pydantic import Extra

from demisto_sdk.commands.content_graph.strict_objects.common import BaseStrictModel


class StrictJobCenter(BaseStrictModel):
    class Config:
        """
        Permissive stub: unknown top-level fields are ignored (not forbidden),
        so the full Job Center schema is not enforced yet.
        """

        extra = Extra.ignore

    id: str
    version: Optional[int] = None
    name: str
