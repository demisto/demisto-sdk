import datetime
from io import StringIO

import pytest
from ruamel.yaml import YAML  # noqa: TID251
from ruamel.yaml.constructor import SafeConstructor  # noqa: TID251

from demisto_sdk.commands.common.handlers import DEFAULT_YAML_HANDLER
from demisto_sdk.commands.common.handlers.yaml.ruamel_handler import (
    TIMESTAMP_TAG,
    RUAMEL_Handler,
    _NaiveUTCTimestampSafeConstructor,
)


class TestYAMLHandler:
    def test_yaml_handler_without_indent(self, mocker):
        """
        Given:
            - A RUAMEL_Handler object without indent
        When:
            - Running dump method
        Then:
            - Ensure indent is not called
        """
        mocker.patch.object(YAML, "dump")
        mocker.patch.object(YAML, "indent")
        yaml = RUAMEL_Handler()
        yaml.dump({}, StringIO())
        assert yaml.yaml.indent.call_count == 0

    def test_yaml_handler_with_indent(self, mocker):
        """
        Given:
            - A RUAMEL_Handler object with indent
        When:
            - Running dump method
        Then:
            - Ensure indent is called
            - Ensure indent is called with the correct value
        """
        mocker.patch.object(YAML, "dump")
        mocker.patch.object(YAML, "indent")
        yaml_dump = RUAMEL_Handler(indent=4)
        yaml_dump.dump({}, StringIO())

        assert yaml_dump.yaml.indent.call_count == 1
        yaml_dump.yaml.indent.assert_called_with(sequence=4)


class TestYAMLHandlerTimestamps:
    """
    ruamel.yaml>=0.18 returns timezone-aware datetimes for timestamps, ruamel.yaml<0.18 returned naive UTC ones.
    The safe handler must keep returning naive UTC datetimes, as dumping an aware datetime
    produces '0001-01-01 00:00:00+00:00', which the server rejects (demisto-sdk PR #5591).
    """

    @pytest.mark.parametrize(
        "timestamp, expected",
        [
            ("0001-01-01T00:00:00Z", datetime.datetime(1, 1, 1, 0, 0)),
            ("2024-05-01T10:00:00+03:00", datetime.datetime(2024, 5, 1, 7, 0)),
            ("2024-05-01T10:00:00-05:00", datetime.datetime(2024, 5, 1, 15, 0)),
            ("2024-05-01T10:00:00", datetime.datetime(2024, 5, 1, 10, 0)),
            ("2024-05-01", datetime.date(2024, 5, 1)),
        ],
    )
    def test_safe_handler_returns_naive_utc_timestamps(self, timestamp, expected):
        """
        Given:
            - A YAML with a timestamp value (with 'Z', positive/negative offset, no timezone, or a date only)
        When:
            - Loading it with the safe RUAMEL_Handler
        Then:
            - Ensure the value is a naive datetime in UTC (or a date), regardless of the ruamel.yaml version
        """
        value = RUAMEL_Handler(typ="safe").load(StringIO(f"fromdate: {timestamp}"))[
            "fromdate"
        ]

        assert value == expected
        assert type(value) is type(expected)
        if isinstance(value, datetime.datetime):
            assert value.tzinfo is None

    def test_safe_handler_does_not_modify_ruamel_globally(self):
        """
        Given:
            - A safe RUAMEL_Handler
        When:
            - Using it to load a timestamp
        Then:
            - Ensure the base ruamel SafeConstructor and the rt handler are not affected
        """
        RUAMEL_Handler(typ="safe").load(StringIO("a: 2024-05-01T10:00:00+03:00"))

        base_constructor = YAML(typ="safe")
        assert base_constructor.Constructor is SafeConstructor
        assert (
            SafeConstructor.yaml_constructors[TIMESTAMP_TAG]
            is not _NaiveUTCTimestampSafeConstructor.yaml_constructors[TIMESTAMP_TAG]
        )

    def test_safe_load_then_default_dump_has_no_timezone(self):
        """
        Given:
            - A playbook field 'fromdate: 0001-01-01T00:00:00Z'
        When:
            - Loading it with the safe handler and dumping it with the default (rt) handler,
              as done when preparing content for upload
        Then:
            - Ensure the dumped value is '0001-01-01 00:00:00', without '+00:00'
        """
        data = RUAMEL_Handler(typ="safe").load(
            StringIO("fromdate: 0001-01-01T00:00:00Z\n")
        )

        output = DEFAULT_YAML_HANDLER.dumps(data)

        assert output.strip() == "fromdate: 0001-01-01 00:00:00"

    def test_rt_handler_round_trips_timestamp_unchanged(self):
        """
        Given:
            - A YAML with 'fromdate: 0001-01-01T00:00:00Z'
        When:
            - Loading and dumping it with the rt handler (used by format)
        Then:
            - Ensure the value is unchanged
        """
        handler = RUAMEL_Handler(typ="rt")

        output = handler.dumps(
            handler.load(StringIO("fromdate: 0001-01-01T00:00:00Z\n"))
        )

        assert output.strip() == "fromdate: 0001-01-01T00:00:00Z"

    def test_safe_handler_uses_naive_utc_constructor(self):
        """
        Given:
            - A safe RUAMEL_Handler, and an rt one
        When:
            - Accessing the underlying ruamel YAML instance
        Then:
            - Ensure the safe handler uses _NaiveUTCTimestampSafeConstructor (guards against dropping the assignment
              in a future refactor/upgrade), while the rt handler does not
        """
        assert (
            RUAMEL_Handler(typ="safe").yaml.Constructor
            is _NaiveUTCTimestampSafeConstructor
        )
        assert (
            RUAMEL_Handler(typ="rt").yaml.Constructor
            is not _NaiveUTCTimestampSafeConstructor
        )
