import zipfile
from fnmatch import fnmatch
from pathlib import Path
from typing import List

from pydantic import DirectoryPath

from demisto_sdk.commands.common.constants import (
    AGENTIX_FLOW_ARTIFACT_KEY,
    AGENTIX_FLOW_CODE_DIR,
    AGENTIX_FLOW_ZIP_EXCLUDE_DIRS,
    AGENTIX_FLOW_ZIP_EXCLUDE_FILE_GLOBS,
    AGENTIX_FLOW_ZIP_INCLUDE_GLOBS,
    AGENTIX_FLOWS_DIR,
    MarketplaceVersions,
)
from demisto_sdk.commands.common.logger import logger
from demisto_sdk.commands.common.tools import write_dict
from demisto_sdk.commands.content_graph.common import ContentType
from demisto_sdk.commands.content_graph.objects.agentix_base import AgentixBase
from demisto_sdk.commands.upload.exceptions import NotIndivitudallyUploadableException

# Fixed zip entry metadata, so the same sources always give the same bytes.
_ZIP_DATE_TIME = (1980, 1, 1, 0, 0, 0)
_ZIP_FILE_MODE = 0o644 << 16
_ZIP_COMPRESSION = zipfile.ZIP_DEFLATED


class AgentixFlow(AgentixBase, content_type=ContentType.AGENTIX_FLOW):
    """Represents an AgentixFlow content item.

    The item folder ``Packs/<PackName>/AgentixFlows/<FlowName>/`` holds:
    - ``<FlowName>.yml``: the content item (top-level ``id`` and ``version``,
      no ``commonfields``), the flow's only metadata file and the only file
      parsed into the graph.
    - ``src/**``: the LangGraph code.

    ``dump`` writes the YAML, with ``artifact`` set to the zip file name, and
    ``agentixflow-<FlowName>.zip`` (the code) next to it.
    """

    @staticmethod
    def match(_dict: dict, path: Path) -> bool:
        """Match an AgentixFlow YAML file under ``AgentixFlows/``, never a file under a flow's ``src/``."""
        parts = path.parts
        if (
            path.suffix in {".yml", ".yaml"}
            and not path.stem.endswith("_test")
            and AGENTIX_FLOWS_DIR in parts
            and AGENTIX_FLOW_CODE_DIR not in parts[parts.index(AGENTIX_FLOWS_DIR) + 1 :]
        ):
            return True
        return False

    def _upload(self, client, marketplace: MarketplaceVersions) -> None:
        """A flow ships only inside its pack: its code zip is written next to the YAML by ``dump()``."""
        raise NotIndivitudallyUploadableException(self)

    @property
    def flow_dir(self) -> Path:
        return (self.path_to_read or self.path).parent

    @property
    def flow_zip_name(self) -> str:
        """The shipped zip file name, also the YAML ``artifact`` value
        (relative to the YAML's own folder). Keep this the single source."""
        return f"{Path(self.normalize_name).stem}.zip"

    def dump(  # type: ignore[override]
        self,
        dir: DirectoryPath,
        marketplace: MarketplaceVersions,
        **kwargs,
    ) -> None:
        """Dump the flow YAML, with ``artifact`` set, and the zipped ``src/`` code.

        Raises:
            ValueError: if ``src/`` has no code files.
        """
        if not self.path.exists():
            logger.warning(f"Could not find file {self.path}, skipping dump")
            return
        # Check the code before writing anything.
        code_files = self._collect_code_files()

        zip_name = self.flow_zip_name
        prepared = self.prepare_for_upload(current_marketplace=marketplace, **kwargs)
        # A new dict: prepare_for_upload returns the cached self.data.
        data = {**prepared, AGENTIX_FLOW_ARTIFACT_KEY: zip_name}
        dir.mkdir(exist_ok=True, parents=True)
        write_dict(dir / self.normalize_name, data=data, handler=self.handler)
        self._write_zip(code_files, dir / zip_name)

    def _collect_code_files(self) -> List[Path]:
        """The files under ``src/`` to zip, sorted by their POSIX arcname."""
        code_dir = self.flow_dir / AGENTIX_FLOW_CODE_DIR
        files = set()
        for pattern in AGENTIX_FLOW_ZIP_INCLUDE_GLOBS:
            for file in code_dir.rglob(pattern):
                rel = file.relative_to(code_dir)
                if (
                    file.is_file()
                    and not any(
                        part in AGENTIX_FLOW_ZIP_EXCLUDE_DIRS or part.startswith(".")
                        for part in rel.parts[:-1]
                    )
                    and not any(
                        fnmatch(file.name, glob)
                        for glob in AGENTIX_FLOW_ZIP_EXCLUDE_FILE_GLOBS
                    )
                ):
                    files.add(file)
        if not files:
            raise ValueError(
                f"AgentixFlow {self.flow_dir} has no code to ship: '{AGENTIX_FLOW_CODE_DIR}/' needs at least one "
                f"{', '.join(AGENTIX_FLOW_ZIP_INCLUDE_GLOBS)} file. Skipped: files matching "
                f"{', '.join(AGENTIX_FLOW_ZIP_EXCLUDE_FILE_GLOBS)}, and folders named "
                f"{', '.join(sorted(AGENTIX_FLOW_ZIP_EXCLUDE_DIRS))} or starting with '.'."
            )
        return sorted(files, key=lambda f: f.relative_to(self.flow_dir).as_posix())

    def _write_zip(self, files: List[Path], zip_path: Path) -> None:
        """Write a deterministic zip; arcnames keep the ``src/`` prefix."""
        with zipfile.ZipFile(zip_path, "w") as zf:
            for file in files:
                info = zipfile.ZipInfo(
                    file.relative_to(self.flow_dir).as_posix(),
                    date_time=_ZIP_DATE_TIME,
                )
                info.external_attr = _ZIP_FILE_MODE
                info.compress_type = _ZIP_COMPRESSION
                zf.writestr(info, file.read_bytes())
        logger.debug(f"Wrote AgentixFlow code zip {zip_path} ({len(files)} files)")
