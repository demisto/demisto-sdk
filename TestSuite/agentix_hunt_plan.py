from pathlib import Path
from typing import Optional

from demisto_sdk.commands.prepare_content.agentix_markdown_unifier import (
    AGENTIX_HUNT_PLAN_FILE_SUFFIX,
)
from TestSuite.file import File
from TestSuite.yml import YAML, yaml

DEFAULT_ASSETS_DIR = Path(__file__).parent / "assets" / "default_agentix_hunt_plan"


class AgentixHuntPlan(YAML):
    """A TestSuite representation of an AgentixHuntPlan content item.

    Each hunt plan lives in its own folder under ``AgentixHuntPlan/`` with
    ``<Name>.yml`` (the item) and ``<Name>_huntplan.md`` (the Markdown body).
    """

    def __init__(self, tmpdir: Path, name: str, repo):
        self._tmpdir_hunt_plan_path = tmpdir / name
        self._tmpdir_hunt_plan_path.mkdir(exist_ok=True)

        self.name = name
        self._repo = repo
        self.repo_path = repo.path
        self.path = str(self._tmpdir_hunt_plan_path)

        super().__init__(
            tmp_path=self._tmpdir_hunt_plan_path / f"{name}.yml",
            repo_path=str(repo.path),
        )
        self.hunt_plan_content_file = File(
            self._tmpdir_hunt_plan_path / f"{name}{AGENTIX_HUNT_PLAN_FILE_SUFFIX}",
            str(repo.path),
        )

    def build(
        self,
        yml: Optional[dict] = None,
        hunt_plan_content: Optional[str] = None,
    ):
        """Writes any not-None objects to files."""
        if yml is not None:
            self.write_dict(yml)
        if hunt_plan_content is not None:
            self.hunt_plan_content_file.write(hunt_plan_content)

    def create_default_agentix_hunt_plan(
        self,
        name: str = "Sample Agentix Hunt Plan",
        hunt_plan_id: str = "sample-agentix-hunt-plan",
    ):
        """Write the default item YAML and ``_huntplan.md`` from ``assets/default_agentix_hunt_plan/``."""
        with open(DEFAULT_ASSETS_DIR / "agentix_hunt_plan.yml") as fh:
            yml = yaml.load(fh)
        hunt_plan_content = (
            DEFAULT_ASSETS_DIR / f"agentix_hunt_plan{AGENTIX_HUNT_PLAN_FILE_SUFFIX}"
        ).read_text()
        yml["commonfields"]["id"] = hunt_plan_id
        yml["name"] = name
        self.build(yml=yml, hunt_plan_content=hunt_plan_content)
