"""Sample: command names held in variables, in the forms the name resolver supports (E9010)."""

import os

COND = os.getenv("COND")
PREFIX = "vendor"

TUPLE_A, TUPLE_B = "tuple-a", "tuple-b"
[LIST_A, (NESTED_A, NESTED_B)] = ["list-a", ("nested-a", "nested-b")]
STARRED_A, *REST = "starred-a", "starred-b"
PAIR = ("pair-a", "pair-b")
PAIR_FIRST, PAIR_SECOND = PAIR
STORED_FSTRING = f"{PREFIX}-stored-fstring"
PERCENT = "%s-percent" % PREFIX
DOT_FORMAT = "{}-dot-format".format(PREFIX)
IFEXP = "ifexp-a" if COND else "ifexp-b"
CONCAT_TWO = ("concat-a" if COND else "concat-b") + "-x"
AUGMENTED = "augmented"
AUGMENTED += "-x"
REPLACED = "replaced-old"
REPLACED = "replaced-new"
if COND:
    BRANCH = "branch-if"
else:
    BRANCH = "branch-else"
try:
    TRY_BODY = "try-body"
except ValueError:
    TRY_BODY = "try-handler"


def command_name() -> str:
    if COND:
        return "returned-a"
    return "returned-b"


RETURNED = command_name()


def set_global() -> None:
    global GLOBAL_COMMAND
    GLOBAL_COMMAND = "global-command"


def other_name():
    return input()


UNKNOWN_CALL = other_name()
UNKNOWN_FSTRING = f"{os.sep}-unknown-fstring"


def main() -> None:
    command = demisto.command()
    for LOOP_VALUE in ["loop-a", "loop-b"]:
        if command == LOOP_VALUE:
            pass
    if command == "test-module":
        pass
    elif command in (TUPLE_A, TUPLE_B, LIST_A, NESTED_A, NESTED_B, STARRED_A):
        pass
    elif command in (PAIR_FIRST, PAIR_SECOND, STORED_FSTRING, PERCENT, DOT_FORMAT):
        pass
    elif command in (IFEXP, CONCAT_TWO, AUGMENTED, REPLACED, BRANCH, TRY_BODY):
        pass
    elif command in (RETURNED, GLOBAL_COMMAND, UNKNOWN_CALL, UNKNOWN_FSTRING):
        pass
    else:
        raise NotImplementedError(command)
