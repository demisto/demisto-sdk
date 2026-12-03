import pytest

from demisto_sdk.commands.common.constants import (
    IS_CONTENT_PRIVATE_KEY,
    PACKS_DIR,
    PLAYBOOKS_DIR,
)
from demisto_sdk.commands.common.content.errors import (
    ContentInitializeError,
    ContentSerializeError,
)
from demisto_sdk.commands.common.content.objects.abstract_objects import YAMLObject
from demisto_sdk.commands.common.handlers import YAML_Handler
from demisto_sdk.commands.common.tools import src_root

TEST_DATA = src_root() / "tests" / "test_files"
TEST_CONTENT_REPO = TEST_DATA / "content_slim"
TEST_VALID_YAML = (
    TEST_CONTENT_REPO
    / PACKS_DIR
    / "Sample01"
    / PLAYBOOKS_DIR
    / "playbook-sample_new.yml"
)
TEST_NOT_VALID_YAML = TEST_DATA / "malformed.yaml"

yaml = YAML_Handler(width=50000)


class TestValidYAML:
    def test_valid_yaml_file_path(self):
        obj = YAMLObject(TEST_VALID_YAML)
        assert obj.to_dict() == yaml.load(TEST_VALID_YAML.open())

    def test_get_item(self):
        obj = YAMLObject(TEST_VALID_YAML)

        assert obj["fromversion"] == yaml.load(TEST_VALID_YAML.open())["fromversion"]

    @pytest.mark.parametrize(argnames="default_value", argvalues=["test_value", ""])
    def test_get(self, default_value: str):
        obj = YAMLObject(TEST_VALID_YAML)
        if default_value:
            assert obj.get("no such key", default_value) == default_value
        else:
            assert (
                obj["fromversion"] == yaml.load(TEST_VALID_YAML.open())["fromversion"]
            )

    def test_dump(self, datadir):
        expected_file = TEST_VALID_YAML.parent / f"prefix-{TEST_VALID_YAML.name}"
        obj = YAMLObject(TEST_VALID_YAML, "prefix")
        assert obj.dump()[0] == expected_file
        assert obj.to_dict() == yaml.load(expected_file.open())
        expected_file.unlink()


class TestInvalidYAML:
    def test_malformed_yaml_data_file_path(self, datadir):
        obj = YAMLObject(TEST_NOT_VALID_YAML)
        with pytest.raises(ContentSerializeError):
            obj.to_dict()

    def test_malformed_yaml_path(self, datadir):
        with pytest.raises(ContentInitializeError):
            YAMLObject("Not valid path")


def test_dump_strips_ci_injected_keys_and_copies_other_files_as_is(tmp_path):
    flagged = tmp_path / "flagged.yml"
    flagged.write_text(f"id: a\n{IS_CONTENT_PRIVATE_KEY}: true\n")
    plain = tmp_path / "plain.yml"
    plain.write_text("id:   b\n# a comment\n")

    dumped = YAMLObject(flagged).dump(tmp_path / "out")[0]
    dumped_content = yaml.load(dumped.open())
    assert dumped_content == {"id": "a"}
    copied = YAMLObject(plain).dump(tmp_path / "out")[0]
    assert copied.read_text() == plain.read_text()
