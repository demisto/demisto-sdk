"""Per-file state shared by all checkers: the parsed tree, settings, suppressions and findings."""

import ast
from typing import Any, Dict, List, Optional, Sequence

from demisto_sdk.commands.xsoar_linter.checkers.models import (
    Finding,
    LintSettings,
    Rule,
)
from demisto_sdk.commands.xsoar_linter.checkers.pragmas import Suppressions

PARSE_ERROR_CODE = "E0001"
NAMED_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


class FileContext:
    """
    Everything a checker needs to inspect one file and report findings.

    Attributes:
        tree: the parsed module.
        settings: the settings of the file, taken from its yml.
        rules: the enabled rules (of the checkers that run for the support level),
            by code. Findings for any other code are dropped.
        suppressions: the disable comments of the file.
        findings: the findings reported so far.
        parents: maps every node in the tree to its parent node. The module has no entry.
    """

    def __init__(
        self,
        tree: ast.Module,
        settings: LintSettings,
        rules: Dict[str, Rule],
        suppressions: Suppressions,
    ):
        """
        Args:
            tree: the parsed module.
            settings: the settings of the file, taken from its yml.
            rules: the enabled rules, by code.
            suppressions: the disable comments of the file.
        """
        self.tree = tree
        self.settings = settings
        self.rules = rules
        self.suppressions = suppressions
        self.findings: List[Finding] = []
        self.parents: Dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                self.parents[child] = parent

    def parent(self, node: ast.AST) -> Optional[ast.AST]:
        """
        Args:
            node: a node in the tree.

        Returns:
            The parent node, or None for the module.
        """
        return self.parents.get(node)

    def scope_name(self, node: ast.AST) -> str:
        """
        Dotted name of the function/class that contains the node, e.g. `Client.__init__`.
        A function or class node is named after itself. Top-level code gives ''.

        Args:
            node: a node in the tree.

        Returns:
            The dotted name. A lambda adds `<lambda>`.
        """
        names = []
        current: Optional[ast.AST] = node
        while current is not None:
            if isinstance(current, NAMED_SCOPES):
                names.append(current.name)
            elif isinstance(current, ast.Lambda):
                names.append("<lambda>")
            current = self.parents.get(current)
        return ".".join(reversed(names))

    def report(
        self,
        code: str,
        node: Optional[ast.AST] = None,
        args: Optional[Sequence[Any]] = None,
    ) -> None:
        """
        Report a finding for an enabled rule, unless a disable comment turns it off.
        Findings without a node are reported for the whole module, at line 1 column 0,
        and only an own-line comment covering line 1 (or skip-file) turns them off.

        Args:
            code: the rule code, e.g. "E9003". Ignored when the rule is not enabled.
            node: the node the finding is about. Its line, column and scope name are
                used. None reports the finding for the whole module.
            args: values for the `%s` placeholders in the rule message.
        """
        rule = self.rules.get(code)
        if not rule:
            return
        if node is None:
            line, col, obj = 1, 0, ""
            disabled = self.suppressions.is_disabled_for_module(code)
        else:
            line, col, obj = node.lineno, node.col_offset, self.scope_name(node)  # type: ignore[attr-defined]
            disabled = self.suppressions.is_disabled(code, line)
        if disabled:
            return
        message = rule.message % tuple(args) if args else rule.message
        self.findings.append(Finding(line, col, code, obj, message))


def parse_error_finding(error: Exception, module_name: str) -> Finding:
    """
    The finding reported when a file cannot be decoded or parsed.

    Args:
        error: the error raised while decoding or by `ast.parse`. A SyntaxError's line and
            offset give the position. Without a line (e.g. a null byte, a bad encoding
            declaration, or another error type) it is line 1, column 0 and the message
            has no "(module, line N)" part, the same as pylint.
        module_name: the file name without the extension, shown in the message.

    Returns:
        An E0001 finding.
    """
    lineno = getattr(error, "lineno", None)
    if isinstance(error, SyntaxError) and lineno:
        return Finding(
            line=lineno,
            col=error.offset or 0,
            code=PARSE_ERROR_CODE,
            obj="",
            message=f"Parsing failed: '{error.msg} ({module_name}, line {lineno})'",
        )
    text = error.msg if isinstance(error, SyntaxError) else str(error)
    return Finding(
        line=1,
        col=0,
        code=PARSE_ERROR_CODE,
        obj="",
        message=f"Parsing failed: '{text}'",
    )
