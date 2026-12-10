import subprocess
from typing import Any, Dict, Iterator, Optional, Union

import regex
from wcmatch.pathlib import Path

from demisto_sdk.commands.common.constants import (
    CLASSIFIERS_DIR,
    CORRELATION_RULES_DIR,
    DASHBOARDS_DIR,
    DEPRECATED_DESC_REGEX,
    DEPRECATED_NO_REPLACE_DESC_REGEX,
    DOC_FILES_DIR,
    GENERIC_DEFINITIONS_DIR,
    GENERIC_FIELDS_DIR,
    GENERIC_MODULES_DIR,
    GENERIC_TYPES_DIR,
    INCIDENT_FIELDS_DIR,
    INCIDENT_TYPES_DIR,
    INDICATOR_FIELDS_DIR,
    INDICATOR_TYPES_DIR,
    INTEGRATIONS_DIR,
    JOBS_DIR,
    LAYOUT_RULES_DIR,
    LAYOUTS_DIR,
    LISTS_DIR,
    MODELING_RULES_DIR,
    PACK_NAME_DEPRECATED_REGEX,
    PARSING_RULES_DIR,
    PLAYBOOKS_DIR,
    PRE_PROCESS_RULES_DIR,
    RELEASE_NOTES_DIR,
    REPORTS_DIR,
    SCRIPTS_DIR,
    TEST_PLAYBOOKS_DIR,
    TOOLS_DIR,
    TRIGGER_DIR,
    WIDGETS_DIR,
    WIZARDS_DIR,
    XDRC_TEMPLATE_DIR,
    XSIAM_DASHBOARDS_DIR,
    XSIAM_REPORTS_DIR,
    FileType,
)
from demisto_sdk.commands.common.content.objects.pack_objects import (
    AgentTool,
    AuthorImage,
    Classifier,
    ClassifierMapper,
    Contributors,
    CorrelationRule,
    Dashboard,
    DocFile,
    GenericDefinition,
    GenericField,
    GenericModule,
    GenericType,
    IncidentField,
    IncidentType,
    IndicatorField,
    IndicatorType,
    Integration,
    Job,
    LayoutObject,
    LayoutRule,
    Lists,
    ModelingRule,
    OldClassifier,
    PackIgnore,
    PackMetaData,
    ParsingRule,
    Playbook,
    PreProcessRule,
    Readme,
    ReleaseNote,
    ReleaseNoteConfig,
    Report,
    Script,
    SecretIgnore,
    Trigger,
    Widget,
    Wizard,
    XDRCTemplate,
    XSIAMDashboard,
    XSIAMReport,
)
from demisto_sdk.commands.common.content.objects_factory import path_to_pack_object
from demisto_sdk.commands.common.logger import logger
from demisto_sdk.commands.common.tools import is_object_in_id_set

# Allowed characters for a pack directory name that is passed to the signing tool.
SIGNABLE_PACK_DIR_NAME_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_.\-]*"


class Pack:
    def __init__(self, path: Union[str, Path]):
        self._path = Path(path)  # type: ignore
        # in case the given path are a Pack and not zipped pack - we init the metadata from the pack
        if not str(path).endswith(".zip"):
            self._metadata = PackMetaData(self._path.joinpath("metadata.json"))
        self._filter_items_by_id_set = False
        self._pack_info_from_id_set: Dict[Any, Any] = {}

    def _content_files_list_generator_factory(
        self, dir_name: str, suffix: str
    ) -> Iterator[Any]:
        """Generic content objects iterable generator

        Args:
            dir_name: Directory name, for example: Integrations, Documentations etc.
            suffix: file suffix to search for, if not supplied then any suffix.

        Returns:
            object: Any valid content object found in the given directory.
        """
        objects_path = (self._path / dir_name).glob(
            patterns=[f"*.{suffix}", f"*/*.{suffix}"]
        )
        for object_path in objects_path:
            if dir_name == LISTS_DIR and object_path.stem.endswith("_data"):
                continue
            content_object = path_to_pack_object(object_path)
            # skip content items that are not displayed in the id set, if the corresponding flag is used,
            # We excluding ReleaseNotes and TestPlaybooks, because they missing from the id set
            # but are needed in the pack's zip.
            if self._filter_items_by_id_set and content_object.type().value not in [
                FileType.RELEASE_NOTES.value,
                FileType.RELEASE_NOTES_CONFIG.value,
                FileType.TEST_PLAYBOOK.value,
                FileType.TEST_SCRIPT.value,
            ]:
                object_id = content_object.get_id()
                if is_object_in_id_set(
                    object_id, content_object.type().value, self._pack_info_from_id_set
                ):
                    yield content_object
                else:
                    logger.warning(
                        f'Skipping object {object_path} with id "{object_id}" since it is missing from '
                        f"the given id set. Items may be missing when their from/to version values are incompatible"
                        f" with the current settings."
                    )
            else:
                yield content_object

    def _content_dirs_list_generator_factory(self, dir_name) -> Iterator[Any]:
        """Generic content objects iterable generator

        Args:
            dir_name: Directory name, for example: Tools.

        Returns:
            object: Any valid content object found in the given directory.
        """
        objects_path = (self._path / dir_name).glob(patterns=["*/"])
        for object_path in objects_path:
            yield path_to_pack_object(object_path)

    @property
    def id(self) -> str:
        return self._path.parts[-1]

    @property
    def path(self) -> Path:
        return self._path

    @property
    def integrations(self) -> Iterator[Integration]:
        return self._content_files_list_generator_factory(
            dir_name=INTEGRATIONS_DIR, suffix="yml"
        )

    @property
    def integrations_count(self) -> int:
        return len(tuple(self.integrations))

    @property
    def scripts(self) -> Iterator[Script]:
        return self._content_files_list_generator_factory(
            dir_name=SCRIPTS_DIR, suffix="yml"
        )

    @property
    def scripts_count(self) -> int:
        return len(tuple(self.scripts))

    @property
    def playbooks(self) -> Iterator[Playbook]:
        return self._content_files_list_generator_factory(
            dir_name=PLAYBOOKS_DIR, suffix="yml"
        )

    @property
    def playbooks_count(self) -> int:
        return len(tuple(self.playbooks))

    @property
    def reports(self) -> Iterator[Report]:
        return self._content_files_list_generator_factory(
            dir_name=REPORTS_DIR, suffix="json"
        )

    @property
    def dashboards(self) -> Iterator[Dashboard]:
        return self._content_files_list_generator_factory(
            dir_name=DASHBOARDS_DIR, suffix="json"
        )

    @property
    def incident_types(self) -> Iterator[IncidentType]:
        return self._content_files_list_generator_factory(
            dir_name=INCIDENT_TYPES_DIR, suffix="json"
        )

    @property
    def incident_fields(self) -> Iterator[IncidentField]:
        return self._content_files_list_generator_factory(
            dir_name=INCIDENT_FIELDS_DIR, suffix="json"
        )

    @property
    def layouts(self) -> Iterator[LayoutObject]:
        return self._content_files_list_generator_factory(
            dir_name=LAYOUTS_DIR, suffix="json"
        )

    @property
    def pre_process_rules(self) -> Iterator[PreProcessRule]:
        return self._content_files_list_generator_factory(
            dir_name=PRE_PROCESS_RULES_DIR, suffix="json"
        )

    @property
    def lists(self) -> Iterator[Lists]:
        return self._content_files_list_generator_factory(
            dir_name=LISTS_DIR, suffix="json"
        )

    @property
    def classifiers(
        self,
    ) -> Iterator[Union[Classifier, OldClassifier, ClassifierMapper]]:
        return self._content_files_list_generator_factory(
            dir_name=CLASSIFIERS_DIR, suffix="json"
        )

    @property
    def indicator_types(self) -> Iterator[IndicatorType]:
        return self._content_files_list_generator_factory(
            dir_name=INDICATOR_TYPES_DIR, suffix="json"
        )

    @property
    def indicator_fields(self) -> Iterator[IndicatorField]:
        return self._content_files_list_generator_factory(
            dir_name=INDICATOR_FIELDS_DIR, suffix="json"
        )

    @property
    def test_playbooks(self) -> Iterator[Union[Playbook, Script]]:
        return self._content_files_list_generator_factory(
            dir_name=TEST_PLAYBOOKS_DIR, suffix="yml"
        )

    @property
    def widgets(self) -> Iterator[Widget]:
        return self._content_files_list_generator_factory(
            dir_name=WIDGETS_DIR, suffix="json"
        )

    @property
    def wizards(self) -> Iterator[Wizard]:
        return self._content_files_list_generator_factory(
            dir_name=WIZARDS_DIR, suffix="json"
        )

    @property
    def release_notes(self) -> Iterator[ReleaseNote]:
        return self._content_files_list_generator_factory(
            dir_name=RELEASE_NOTES_DIR, suffix="md"
        )

    @property
    def release_notes_config(self) -> Iterator[ReleaseNoteConfig]:
        return self._content_files_list_generator_factory(
            dir_name=RELEASE_NOTES_DIR, suffix="json"
        )

    @property
    def generic_definitions(self) -> Iterator[GenericDefinition]:
        return self._content_files_list_generator_factory(
            dir_name=GENERIC_DEFINITIONS_DIR, suffix="json"
        )

    @property
    def generic_modules(self) -> Iterator[GenericModule]:
        return self._content_files_list_generator_factory(
            dir_name=GENERIC_MODULES_DIR, suffix="json"
        )

    @property
    def generic_types(self) -> Iterator[GenericType]:
        return self._content_files_list_generator_factory(
            dir_name=GENERIC_TYPES_DIR, suffix="json"
        )

    @property
    def generic_fields(self) -> Iterator[GenericField]:
        return self._content_files_list_generator_factory(
            dir_name=GENERIC_FIELDS_DIR, suffix="json"
        )

    @property
    def tools(self) -> Iterator[AgentTool]:
        return self._content_dirs_list_generator_factory(dir_name=TOOLS_DIR)

    @property
    def doc_files(self) -> Iterator[DocFile]:
        return self._content_files_list_generator_factory(
            dir_name=DOC_FILES_DIR, suffix="*"
        )

    @property
    def jobs(self) -> Iterator[Job]:
        return self._content_files_list_generator_factory(JOBS_DIR, suffix="json")

    @property
    def parsing_rules(self) -> Iterator[ParsingRule]:
        return self._content_files_list_generator_factory(
            dir_name=PARSING_RULES_DIR, suffix="yml"
        )

    @property
    def modeling_rules(self) -> Iterator[ModelingRule]:
        return self._content_files_list_generator_factory(
            dir_name=MODELING_RULES_DIR, suffix="yml"
        )

    @property
    def modeling_rules_count(self) -> int:
        return len(tuple(self.modeling_rules))

    @property
    def correlation_rules(self) -> Iterator[CorrelationRule]:
        return self._content_files_list_generator_factory(
            dir_name=CORRELATION_RULES_DIR, suffix="yml"
        )

    @property
    def xsiam_dashboards(self) -> Iterator[XSIAMDashboard]:
        return self._content_files_list_generator_factory(
            dir_name=XSIAM_DASHBOARDS_DIR, suffix="json"
        )

    @property
    def xsiam_reports(self) -> Iterator[XSIAMReport]:
        return self._content_files_list_generator_factory(
            dir_name=XSIAM_REPORTS_DIR, suffix="json"
        )

    @property
    def triggers(self) -> Iterator[Trigger]:
        return self._content_files_list_generator_factory(
            dir_name=TRIGGER_DIR, suffix="json"
        )

    @property
    def xdrc_templates(self) -> Iterator[XDRCTemplate]:
        return self._content_files_list_generator_factory(
            dir_name=XDRC_TEMPLATE_DIR, suffix="json"
        )

    @property
    def layout_rules(self) -> Iterator[LayoutRule]:
        return self._content_files_list_generator_factory(
            dir_name=LAYOUT_RULES_DIR, suffix="json"
        )

    @property
    def pack_metadata(self) -> Optional[PackMetaData]:
        obj = None
        file = self._path / "pack_metadata.json"
        if file.exists():
            obj = PackMetaData(file)

        return obj

    @property
    def metadata(self) -> PackMetaData:
        return self._metadata

    @metadata.setter
    def metadata(self, metadata: Optional[PackMetaData]):
        self._metadata = metadata

    @property
    def secrets_ignore(self) -> Optional[SecretIgnore]:
        obj = None
        file = self._path / ".secrets-ignore"
        if file.exists():
            obj = SecretIgnore(file)

        return obj

    @property
    def pack_ignore(self) -> Optional[PackIgnore]:
        obj = None
        file = self._path / ".pack-ignore"
        if file.exists():
            obj = PackIgnore(file)

        return obj

    @property
    def readme(self) -> Optional[Readme]:
        obj = None
        file = self._path / "README.md"
        if file.exists():
            obj = Readme(path=file)

        return obj

    @property
    def author_image(self) -> Optional[AuthorImage]:
        obj = None
        file = self._path / "Author_image.png"
        if file.exists():
            obj = AuthorImage(file)

        return obj

    @property
    def contributors(self) -> Optional[Contributors]:
        obj = None
        file = self._path / "CONTRIBUTORS.json"
        if file.exists():
            obj = Contributors(path=file)

        return obj

    @property
    def filter_items_by_id_set(self) -> bool:
        return self._filter_items_by_id_set

    @filter_items_by_id_set.setter
    def filter_items_by_id_set(self, filter_by_id_set: bool):
        self._filter_items_by_id_set = filter_by_id_set

    @property
    def pack_info_from_id_set(self) -> dict:
        return self._pack_info_from_id_set

    @pack_info_from_id_set.setter
    def pack_info_from_id_set(self, pack_section_from_id_set: dict):
        self._pack_info_from_id_set = (
            pack_section_from_id_set.get(self.id, {})
            if pack_section_from_id_set
            else {}
        )

    def sign_pack(self, dumped_pack_dir: Path, sign_directory: Path):
        """Signs pack folder and creates signature file.

        Args:
            dumped_pack_dir (Path): Path to the updated pack to sign.
            sign_directory (Path): Path to the signDirectory executable file.

        """
        pack_dir_name = Path(str(dumped_pack_dir)).name
        if not regex.fullmatch(SIGNABLE_PACK_DIR_NAME_PATTERN, pack_dir_name):
            logger.error(
                f"Skipped signing pack {self.path.name}: the pack directory name {pack_dir_name!r} "
                "contains characters that are not allowed. Allowed characters are letters, digits, "
                "'_', '-' and '.', and the name must start with a letter or a digit."
            )
            return

        try:
            full_command = [
                str(sign_directory),
                str(dumped_pack_dir),
                "keyfile",
                "base64",
            ]

            signing_process = subprocess.Popen(
                full_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
            )
            output, err = signing_process.communicate()
            signing_process.wait()

            if err:
                logger.error(f"Failed to sign pack for {self.path.name} - {str(err)}")
                return

            logger.info(f"Signed {self.path.name} pack successfully")
        except Exception as error:
            logger.error(f"Error while trying to sign pack {self.path.name}.\n {error}")

    def _are_integrations_or_scripts_or_playbooks_exist(self) -> int:
        """
        Checks whether an integration/script/playbook/modeling_rules exist in the pack.

        Returns:
            int: number > 0 if there is at least one integration/script/playbook in the pack, 0 if not.
        """
        return (
            self.integrations_count
            or self.scripts_count
            or self.playbooks_count
            or self.modeling_rules_count
        )

    def is_deprecated(self) -> bool:
        """
        Returns whether a pack is deprecated.
        """
        pack_metadata = self.pack_metadata_as_dict()
        pack_name, pack_desc = (
            pack_metadata.get("name", ""),
            pack_metadata.get("description", ""),
        )

        return regex.match(PACK_NAME_DEPRECATED_REGEX, pack_name) and (
            regex.match(DEPRECATED_NO_REPLACE_DESC_REGEX, pack_desc)
            or regex.match(DEPRECATED_DESC_REGEX, pack_desc)
        )

    def should_be_deprecated(self) -> Optional[bool]:
        """
        Determines if a pack should be deprecated if all
        its content items (playbooks/scripts/integrations) are deprecated.

        Returns:
            Optional[bool]: True if pack should be deprecated according to the above, False if not,
                None in case the pack is already deprecated.
        """

        def _get_deprecated_content_entities_count(content_entities) -> int:
            return len([entity for entity in content_entities if entity.is_deprecated])

        if self.is_deprecated():
            return None

        if self._are_integrations_or_scripts_or_playbooks_exist():
            return (
                (
                    self.integrations_count
                    == _get_deprecated_content_entities_count(self.integrations)
                )
                and (
                    self.playbooks_count
                    == _get_deprecated_content_entities_count(self.playbooks)
                )
                and (
                    self.scripts_count
                    == _get_deprecated_content_entities_count(self.scripts)
                )
                and (
                    self.modeling_rules_count
                    == _get_deprecated_content_entities_count(self.modeling_rules)
                )
            )
        # if there aren't any playbooks/scripts/integrations -> no deprecated content -> pack shouldn't be deprecated.
        return False

    def pack_metadata_as_dict(self) -> Dict:
        """
        Get content of the pack metadata.
        """
        return pack_metadata.to_dict() if (pack_metadata := self.pack_metadata) else {}
