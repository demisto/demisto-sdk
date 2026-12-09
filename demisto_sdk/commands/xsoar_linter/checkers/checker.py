"""Base class for the xsoar-linter tier checkers."""

import ast
from typing import Callable, ClassVar, Dict, List

from demisto_sdk.commands.xsoar_linter.checkers.context import FileContext
from demisto_sdk.commands.xsoar_linter.checkers.models import Rule

# The name of the entry-point function of an integration or script.
MAIN_FUNCTION = "main"


class Checker:
    """
    A group of rules that run together (one support tier).

    Subclasses declare their rules in `RULES` and implement any of:
        visit_<NodeType>(self, node)  e.g. visit_Call, visit_FunctionDef, visit_If
        leave_module(self)            runs once after the whole file was visited
    Findings are reported with `self.report(code, node, args)`.

    Attributes:
        RULES: the rules this checker reports. Set by each subclass.
        context: the state of the file being linted.
        settings: the settings of the file (the same as `context.settings`).
    """

    RULES: ClassVar[List[Rule]] = []

    def __init__(self, context: FileContext):
        """
        Args:
            context: the state of the file being linted.
        """
        self.context = context
        self.settings = context.settings

    def report(self, code: str, node: ast.AST = None, args=None) -> None:  # type: ignore[assignment]
        """
        Report a finding. See `FileContext.report`.

        Args:
            code: the rule code, e.g. "E9003".
            node: the node the finding is about. None reports it for the whole module.
            args: values for the `%s` placeholders in the rule message.
        """
        self.context.report(code, node, args)

    def leave_module(self) -> None:
        """Called once after every node in the file was visited."""

    def handlers(self) -> Dict[str, Callable[[ast.AST], None]]:
        """
        The `visit_<NodeType>` methods of the checker.

        Returns:
            Maps a node type name (e.g. "Call") to the method that handles it.
        """
        return {
            name[len("visit_") :]: getattr(self, name)
            for name in dir(self)
            if name.startswith("visit_")
        }


def run_checkers(context: FileContext, checkers: List[Checker]) -> None:
    """
    Visit every node of the file once and dispatch it to the checkers that handle it.
    Then call `leave_module` on every checker. Findings are added to `context.findings`.

    Args:
        context: the state of the file being linted.
        checkers: the checker instances to run, all created with `context`.
    """
    dispatch: Dict[str, List[Callable[[ast.AST], None]]] = {}
    for checker in checkers:
        for node_type, handler in checker.handlers().items():
            dispatch.setdefault(node_type, []).append(handler)
    if dispatch:
        for node in ast.walk(context.tree):
            for handler in dispatch.get(type(node).__name__, ()):
                handler(node)
    for checker in checkers:
        checker.leave_module()
