import re
from pathlib import Path

import pytest

from demisto_sdk.commands.common.constants import MarketplaceVersions
from demisto_sdk.commands.content_graph.objects import content_item
from demisto_sdk.commands.content_graph.objects.base_content import BaseContent
from demisto_sdk.commands.prepare_content.prepare_upload_manager import (
    PrepareUploadManager,
)
from TestSuite.repo import Repo
from TestSuite.test_tools import ChangeCWD

# Raw YAML text (not a dict), so the timestamps stay unquoted, i.e. real YAML timestamps and not strings.
# The `inputs` area is a trimmed copy of content/Packs/CloudIDS/Playbooks/Cloud_IDS-IP_Blacklist-GCP_Firewall_Append.yml
PLAYBOOK_WITH_TIMESTAMPS_YML = """id: Timestamps Playbook
version: -1
name: Timestamps Playbook
description: Playbook with timestamps in its inputs daterange.
starttaskid: "0"
tasks:
  "0":
    id: "0"
    taskid: ead23198-fccb-45bb-8220-5ef5ee7dd8be
    type: start
    task:
      id: ead23198-fccb-45bb-8220-5ef5ee7dd8be
      version: -1
      name: ""
      iscommand: false
      brand: ""
    separatecontext: false
    view: |-
      {
        "position": {
          "x": 50,
          "y": 50
        }
      }
    note: false
    timertriggers: []
    ignoreworker: false
    skipunavailable: false
    quietmode: 0
view: |-
  {
    "linkLabelsPosition": {},
    "paper": {
      "dimensions": {
        "height": 100,
        "width": 380,
        "x": 50,
        "y": 50
      }
    }
  }
inputs:
- key: ""
  value: {}
  required: false
  description: Indicators to trigger the playbook
  playbookInputQuery:
    query: ""
    queryEntity: indicators
    results:
    daterange:
      fromdate: 0001-01-01T00:00:00Z
      todate: 0001-01-01T00:00:00Z
      period:
        by: ""
        byto: ""
        byfrom: ""
        tovalue:
        fromvalue:
        field: ""
      fromdatelicenseval: 0001-01-01T00:00:00Z
    runFromLastJobTime: false
- key: WithOffset
  value: {}
  required: false
  description: Daterange with a timezone offset
  playbookInputQuery:
    query: ""
    queryEntity: indicators
    results:
    daterange:
      fromdate: 2024-05-01T10:00:00+03:00
      todate: 2024-05-01T10:00:00+03:00
    runFromLastJobTime: false
outputs: []
quiet: true
tests:
- No tests (auto formatted)
fromversion: 6.0.0
"""


@pytest.fixture
def playbook_with_timestamps_path(repo: Repo, mocker) -> Path:
    """A TestSuite playbook whose YAML holds unquoted timestamps with 'Z' and with an offset."""
    # The item finds its pack under CONTENT_PATH; point it at the TestSuite repo
    mocker.patch.object(content_item, "CONTENT_PATH", Path(repo.path))
    playbook = repo.create_pack("TimestampsPack").create_playbook("TimestampsPlaybook")
    playbook.write(PLAYBOOK_WITH_TIMESTAMPS_YML)
    playbook.clear_from_path_cache()
    return Path(playbook.path)


def _assert_server_side_timestamps(text: str):
    """Asserts on the text that is sent to the server, not on the loaded values."""
    for key in ("fromdate", "todate", "fromdatelicenseval"):
        assert re.search(rf"^\s+{key}: 0001-01-01 00:00:00$", text, re.MULTILINE), (
            f"expected '{key}: 0001-01-01 00:00:00' in:\n{text}"
        )
    # 2024-05-01T10:00:00+03:00 -> naive UTC
    assert (
        len(re.findall(r"^\s+(?:fromdate|todate): 2024-05-01 07:00:00$", text, re.M))
        == 2
    ), text

    assert "+00:00" not in text
    assert "+03:00" not in text


def test_prepare_upload_manager_playbook_timestamps_are_naive_utc(
    playbook_with_timestamps_path: Path, repo: Repo, tmp_path: Path
):
    """
    Regression test for demisto-sdk PR #5591 (ruamel.yaml 0.17.40 -> 0.18).

    Given:
        - A playbook whose inputs daterange has unquoted YAML timestamps:
          'fromdate/todate/fromdatelicenseval: 0001-01-01T00:00:00Z' and an offset one, '2024-05-01T10:00:00+03:00'.
    When:
        - Preparing it for upload via PrepareUploadManager, as `demisto-sdk prepare-content` / `upload` do.
    Then:
        - The produced file has the timestamps as '0001-01-01 00:00:00' and '2024-05-01 07:00:00' (naive UTC).
        - The produced file does not contain '+00:00' / '+03:00'.
          ruamel.yaml>=0.18 loads timestamps as timezone aware datetimes, which are dumped as
          '0001-01-01 00:00:00+00:00', and the server rejects such playbooks:
          'parsing time ... cannot parse " 00:00:00+00:00" as "T"'.
    """
    with ChangeCWD(repo.path):
        output = PrepareUploadManager.prepare_for_upload(
            playbook_with_timestamps_path,
            output=tmp_path,
            marketplace=MarketplaceVersions.XSOAR,
        )

    _assert_server_side_timestamps(output.read_text())


def test_content_item_dump_playbook_timestamps_are_naive_utc(
    playbook_with_timestamps_path: Path, repo: Repo, tmp_path: Path
):
    """
    Regression test for demisto-sdk PR #5591 (ruamel.yaml 0.17.40 -> 0.18).

    Given:
        - A playbook whose inputs daterange has unquoted YAML timestamps:
          'fromdate/todate/fromdatelicenseval: 0001-01-01T00:00:00Z' and an offset one, '2024-05-01T10:00:00+03:00'.
    When:
        - Dumping it with ContentItem.dump, the file that `demisto-sdk upload` sends to the server
          (ContentItem._upload -> dump -> client.import_playbook).
    Then:
        - The dumped file has the timestamps as '0001-01-01 00:00:00' and '2024-05-01 07:00:00' (naive UTC).
        - The dumped file does not contain '+00:00' / '+03:00', which the server rejects:
          'parsing time ... cannot parse " 00:00:00+00:00" as "T"'.
    """
    with ChangeCWD(repo.path):
        item = BaseContent.from_path(playbook_with_timestamps_path)
        assert item
        item.dump(tmp_path, marketplace=MarketplaceVersions.XSOAR)

        _assert_server_side_timestamps((tmp_path / item.normalize_name).read_text())
