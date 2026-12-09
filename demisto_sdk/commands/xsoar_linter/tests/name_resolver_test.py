"""
Unit tests for the name resolver used by E9010/E9011.

Each case marks the use to resolve with the name `TARGET` and checks its possible values.
The expected values were checked against astroid's inference in the removed pylint plugin.
"""

import ast
import textwrap
from typing import Any, List

import pytest

from demisto_sdk.commands.xsoar_linter.checkers.context import FileContext
from demisto_sdk.commands.xsoar_linter.checkers.models import LintSettings
from demisto_sdk.commands.xsoar_linter.checkers.name_resolver import (
    UNINFERABLE,
    NameResolver,
    UnsupportedValue,
)
from demisto_sdk.commands.xsoar_linter.checkers.pragmas import Suppressions


def resolve_target(source: str) -> List[Any]:
    """Evaluate the argument of the last `use(...)` call in the source."""
    tree = ast.parse(textwrap.dedent(source))
    context = FileContext(tree, LintSettings(), {}, Suppressions())
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "use"
    ]
    target = calls[-1].args[0]
    if isinstance(target, ast.Name):
        return NameResolver(context).resolve(target)
    return NameResolver(context).evaluate(target)


@pytest.mark.parametrize(
    "source, expected",
    [
        pytest.param("TARGET = 'a'\nuse(TARGET)", ["a"], id="constant"),
        pytest.param("A = 'a'\nTARGET = A\nuse(TARGET)", ["a"], id="other name"),
        pytest.param("use(TARGET)", [], id="never assigned"),
        pytest.param("from x import TARGET\nuse(TARGET)", [UNINFERABLE], id="import"),
        pytest.param(
            "TARGET = 'a'\nTARGET = 'b'\nuse(TARGET)", ["b"], id="later assignment"
        ),
        pytest.param(
            "use(TARGET)\nTARGET = 'a'", [], id="module use before the assignment"
        ),
        pytest.param(
            """
            TARGET = 'a'
            def f():
                use(TARGET)
            TARGET = 'b'
            """,
            ["b"],
            id="function sees the last module value",
        ),
        pytest.param(
            """
            TARGET = 'a'
            def f():
                use(TARGET)
                TARGET = 'b'
            """,
            ["a"],
            id="use before the local assignment falls back to the module",
        ),
        pytest.param(
            """
            TARGET = 'a'
            def f(TARGET):
                use(TARGET)
            """,
            [UNINFERABLE],
            id="argument shadows the module",
        ),
        pytest.param(
            """
            class K:
                TARGET = 'a'
                def f(self):
                    use(TARGET)
            """,
            [],
            id="class attribute not visible in a method",
        ),
        pytest.param(
            """
            def f():
                x = [TARGET for TARGET in ['a']]
                use(TARGET)
            """,
            [],
            id="comprehension variable stays inside",
        ),
        pytest.param("A = B\nB = A\nTARGET = A\nuse(TARGET)", [], id="cycle"),
    ],
)
def test_scopes(source: str, expected: List[Any]):
    """
    Given:
        - A name used in different scopes and positions.
    When:
        - Resolving it.
    Then:
        - Ensure the visible assignments are used, the same as astroid.
    """
    assert resolve_target(source) == expected


@pytest.mark.parametrize(
    "source, expected",
    [
        pytest.param(
            "if c:\n    TARGET = 'a'\nelse:\n    TARGET = 'b'\nuse(TARGET)",
            ["a", "b"],
            id="if and else",
        ),
        pytest.param(
            "TARGET = 'a'\nif c:\n    TARGET = 'b'\nuse(TARGET)",
            ["a", "b"],
            id="before and inside an if",
        ),
        pytest.param(
            "if c:\n    TARGET = 'a'\nTARGET = 'b'\nuse(TARGET)",
            ["a", "b"],
            id="inside an if and after it",
        ),
        pytest.param(
            "try:\n    TARGET = 'a'\nexcept E:\n    TARGET = 'b'\nuse(TARGET)",
            ["a", "b"],
            id="try and except",
        ),
        pytest.param(
            "try:\n    TARGET = 'a'\nexcept E:\n    pass\nelse:\n    TARGET = 'b'\nuse(TARGET)",
            ["b"],
            id="try else replaces the try body",
        ),
        pytest.param(
            "TARGET = 'a'\nfor i in x:\n    TARGET = 'b'\nuse(TARGET)",
            ["a", "b"],
            id="before and inside a loop",
        ),
        pytest.param(
            """
            def f():
                if c:
                    TARGET = 'a'
                elif use(TARGET):
                    pass
            """,
            [],
            id="if body not visible in its elif",
        ),
        pytest.param(
            """
            def setup():
                global TARGET
                TARGET = 'a'
            def f():
                use(TARGET)
            """,
            ["a"],
            id="global assignment in a function",
        ),
    ],
)
def test_several_assignments(source: str, expected: List[Any]):
    """
    Given:
        - A name assigned in more than one place.
    When:
        - Resolving it.
    Then:
        - Ensure assignments in different branches all count, and a later assignment in the
          same block replaces an earlier one.
    """
    assert resolve_target(source) == expected


@pytest.mark.parametrize(
    "source, expected",
    [
        pytest.param("A, TARGET = 'a', 'b'\nuse(TARGET)", ["b"], id="tuple unpacking"),
        pytest.param(
            "[A, (B, TARGET)] = ['a', ('b', 'c')]\nuse(TARGET)",
            ["c"],
            id="nested unpacking",
        ),
        pytest.param(
            "P = ('a', 'b')\nA, TARGET = P\nuse(TARGET)", ["b"], id="unpacking a name"
        ),
        pytest.param(
            "TARGET, *REST = 'a', 'b'\nuse(TARGET)", ["a"], id="name before *rest"
        ),
        pytest.param(
            "*REST, TARGET = 'a', 'b'\nuse(TARGET)",
            [UNINFERABLE],
            id="name after *rest",
        ),
        pytest.param(
            "for TARGET in ['a', 'b']:\n    use(TARGET)", ["a", "b"], id="loop variable"
        ),
        pytest.param("P = 'a'\nTARGET = P + '-b'\nuse(TARGET)", ["a-b"], id="concat"),
        pytest.param("P = 'a'\nTARGET = f'{P}-b'\nuse(TARGET)", ["a-b"], id="f-string"),
        pytest.param(
            "N = 1\nTARGET = f'a{N:02d}'\nuse(TARGET)", ["a01"], id="f-string with spec"
        ),
        pytest.param(
            "P = 'a'\nTARGET = '%s-b' % P\nuse(TARGET)", ["a-b"], id="percent"
        ),
        pytest.param(
            "TARGET = '%(p)s-b' % {'p': 'a'}\nuse(TARGET)", ["a-b"], id="percent dict"
        ),
        pytest.param(
            "P = 'a'\nTARGET = '{}-b'.format(P)\nuse(TARGET)", ["a-b"], id="format"
        ),
        pytest.param(
            "TARGET = 'a' if c else 'b'\nuse(TARGET)", ["a", "b"], id="conditional"
        ),
        pytest.param(
            "TARGET = 'a' if True else 'b'\nuse(TARGET)",
            ["a"],
            id="conditional with a known test",
        ),
        pytest.param("TARGET = 'a'\nTARGET += '-b'\nuse(TARGET)", ["a-b"], id="+="),
        pytest.param(
            "def name():\n    return 'a'\nTARGET = name()\nuse(TARGET)",
            ["a"],
            id="function call",
        ),
        pytest.param(
            "name = lambda: 'a'\nTARGET = name()\nuse(TARGET)", ["a"], id="lambda call"
        ),
        pytest.param(
            "def name():\n    pass\nTARGET = name()\nuse(TARGET)",
            [None],
            id="function without a return value",
        ),
        pytest.param(
            "TARGET = 'A'.lower()\nuse(TARGET)", [UNINFERABLE], id="str method call"
        ),
        pytest.param(
            "T = ('a',)\nA, TARGET = *T, 'b'\nuse(TARGET)",
            ["b"],
            id="starred name in the value",
        ),
        pytest.param(
            "class K:\n    def name(self):\n        return 'a'\nTARGET = K().name()\nuse(TARGET)",
            ["a"],
            id="method call",
        ),
        pytest.param(
            "class K:\n    @staticmethod\n    def name():\n        return 'a'\nTARGET = K.name()\nuse(TARGET)",
            ["a"],
            id="staticmethod call",
        ),
        pytest.param(
            "class B:\n    X = 'a'\nclass K(B):\n    pass\nTARGET = K.X\nuse(TARGET)",
            ["a"],
            id="inherited class attribute",
        ),
        pytest.param(
            "class K:\n    X = 'a'\n    X = 'b'\nTARGET = K.X\nuse(TARGET)",
            ["a", "b"],
            id="class attribute assigned twice",
        ),
        pytest.param(
            "class K:\n    def __init__(self):\n        self.x = 'a'\nTARGET = K().x\nuse(TARGET)",
            ["a"],
            id="instance attribute",
        ),
        pytest.param(
            "class K:\n    @property\n    def x(self):\n        return 'a'\nTARGET = K().x\nuse(TARGET)",
            ["a"],
            id="property",
        ),
        pytest.param(
            "import enum\nclass K(enum.Enum):\n    A = 'a'\nTARGET = K.A.value\nuse(TARGET)",
            ["a"],
            id="enum member value",
        ),
        pytest.param(
            """
            class K:
                X = 'a'
                def run(self):
                    use(self.X)
            """,
            ["a"],
            id="self attribute",
        ),
        pytest.param(
            "TARGET = input() + '-b'\nuse(TARGET)", [UNINFERABLE], id="unknown operand"
        ),
    ],
)
def test_values(source: str, expected: List[Any]):
    """
    Given:
        - A name assigned an expression.
    When:
        - Resolving it.
    Then:
        - Ensure the expression is evaluated when it is supported, and gives UNINFERABLE
          otherwise.
    """
    assert resolve_target(source) == expected


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("TARGET = ('a',)\nuse(TARGET)", id="tuple"),
        pytest.param("TARGET = {'a': 1}\nuse(TARGET)", id="dict"),
        pytest.param("def TARGET():\n    pass\nuse(TARGET)", id="function"),
        pytest.param("class TARGET:\n    pass\nuse(TARGET)", id="class"),
        pytest.param("class K:\n    pass\nTARGET = K()\nuse(TARGET)", id="instance"),
        pytest.param(
            "import enum\nclass K(enum.Enum):\n    A = 'a'\nTARGET = K.A\nuse(TARGET)",
            id="enum member",
        ),
    ],
)
def test_unsupported_values(source: str):
    """
    Given:
        - A name that holds a container, a function or a class.
    When:
        - Resolving it.
    Then:
        - Ensure UnsupportedValue is raised, so the caller ignores the name.
    """
    with pytest.raises(UnsupportedValue):
        resolve_target(source)
