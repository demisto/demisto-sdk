from pathlib import Path
from typing import Optional

from demisto_sdk.commands.common.constants import (
    AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX,
)
from TestSuite.yml import YAML, yaml

DEFAULT_ASSETS_DIR = (
    Path(__file__).parent / "assets" / "default_agentix_threat_hunt_use_case"
)


class AgentixThreatHuntUseCase(YAML):
    """A TestSuite representation of an AgentixThreatHuntUseCase content item.

    Each use case lives in its own folder under ``AgentixThreatHuntUseCase/`` with
    ``<Name>.yml`` (the item) and ``<Name>_threat_hunt_use_case.yml`` (the use case body).
    The side file is written only when use case content is given.
    """

    def __init__(self, tmpdir: Path, name: str, repo):
        self._tmpdir_use_case_path = tmpdir / name
        self._tmpdir_use_case_path.mkdir(exist_ok=True)

        self.name = name
        self._repo = repo
        self.repo_path = repo.path
        self.path = str(self._tmpdir_use_case_path)
        self.use_case_path = (
            self._tmpdir_use_case_path
            / f"{name}{AGENTIX_THREAT_HUNT_USE_CASE_FILE_SUFFIX}"
        )

        super().__init__(
            tmp_path=self._tmpdir_use_case_path / f"{name}.yml",
            repo_path=str(repo.path),
        )

    def write_use_case(self, use_case: dict) -> None:
        """Write the ``<Name>_threat_hunt_use_case.yml`` side file."""
        with open(self.use_case_path, "w") as f:
            yaml.dump(use_case, f)

    def read_use_case(self) -> dict:
        """Read the ``<Name>_threat_hunt_use_case.yml`` side file."""
        return yaml.load(self.use_case_path.open())

    def build(
        self,
        yml: Optional[dict] = None,
        use_case: Optional[dict] = None,
    ):
        """Writes any not-None objects to files."""
        if yml is not None:
            self.write_dict(yml)
        if use_case is not None:
            self.write_use_case(use_case)

    def create_default_agentix_threat_hunt_use_case(
        self,
        name: str = "Sample Threat Hunt Use Case",
        use_case_id: str = "sample-threat-hunt-use-case",
    ):
        """Write the default item YAML and ``_threat_hunt_use_case.yml`` from ``assets/default_agentix_threat_hunt_use_case/``."""
        with open(DEFAULT_ASSETS_DIR / "threat_hunt_use_case.yml") as fh:
            yml = yaml.load(fh)
        with open(
            DEFAULT_ASSETS_DIR / "threat_hunt_use_case_threat_hunt_use_case.yml"
        ) as fh:
            use_case = yaml.load(fh)
        yml["commonfields"]["id"] = use_case_id
        yml["name"] = name
        use_case["name"] = use_case_id
        self.build(yml=yml, use_case=use_case)
