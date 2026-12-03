from pathlib import Path
from typing import Optional

from demisto_sdk.commands.common.constants import AGENTIX_HUNT_MISSION_FILE_SUFFIX
from TestSuite.yml import YAML, yaml

DEFAULT_ASSETS_DIR = Path(__file__).parent / "assets" / "default_agentix_hunt_mission"


class AgentixHuntMission(YAML):
    """A TestSuite representation of an AgentixHuntMission content item.

    Each mission lives in its own folder under ``AgentixHuntMissions/`` with
    ``<Name>.yml`` (the item) and ``<Name>_mission.yml`` (the mission use case).
    The side file is written only when mission content is given.
    """

    def __init__(self, tmpdir: Path, name: str, repo):
        self._tmpdir_mission_path = tmpdir / name
        self._tmpdir_mission_path.mkdir(exist_ok=True)

        self.name = name
        self._repo = repo
        self.repo_path = repo.path
        self.path = str(self._tmpdir_mission_path)
        self.mission_path = (
            self._tmpdir_mission_path / f"{name}{AGENTIX_HUNT_MISSION_FILE_SUFFIX}"
        )

        super().__init__(
            tmp_path=self._tmpdir_mission_path / f"{name}.yml",
            repo_path=str(repo.path),
        )

    def write_mission(self, mission: dict) -> None:
        """Write the ``<Name>_mission.yml`` side file."""
        with open(self.mission_path, "w") as f:
            yaml.dump(mission, f)

    def read_mission(self) -> dict:
        """Read the ``<Name>_mission.yml`` side file."""
        return yaml.load(self.mission_path.open())

    def build(
        self,
        yml: Optional[dict] = None,
        mission: Optional[dict] = None,
    ):
        """Writes any not-None objects to files."""
        if yml is not None:
            self.write_dict(yml)
        if mission is not None:
            self.write_mission(mission)

    def create_default_agentix_hunt_mission(
        self,
        name: str = "Sample Hunt Mission",
        mission_id: str = "sample-hunt-mission",
    ):
        """Write the default item YAML and ``_mission.yml`` from ``assets/default_agentix_hunt_mission/``."""
        with open(DEFAULT_ASSETS_DIR / "hunt_mission.yml") as fh:
            yml = yaml.load(fh)
        with open(DEFAULT_ASSETS_DIR / "hunt_mission_mission.yml") as fh:
            mission = yaml.load(fh)
        yml["commonfields"]["id"] = mission_id
        yml["name"] = name
        mission["name"] = mission_id
        self.build(yml=yml, mission=mission)
