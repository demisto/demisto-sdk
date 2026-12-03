"""Data models shared by the xsoar-linter checkers."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class Rule:
    """
    A single xsoar-linter rule, e.g. E9003 (sleep-exists).

    Attributes:
        code: the rule code, e.g. "E9003". The first letter is the severity:
            "E" for an error (fails the run) and "W" for a warning.
        symbol: the readable rule name, e.g. "sleep-exists". Disable comments can use
            either the code or the symbol.
        message: the text shown for a finding. May contain `%s` placeholders that are
            filled with the `args` passed to `FileContext.report`.
    """

    code: str
    symbol: str
    message: str

    @property
    def is_error(self) -> bool:
        """Whether the rule is an error (its code starts with "E")."""
        return self.code.startswith("E")


@dataclass(frozen=True)
class Finding:
    """
    A rule violation found in a file.

    Attributes:
        line: the 1-based line number of the violation.
        col: the 0-based column of the violation.
        code: the code of the violated rule, e.g. "E9003".
        obj: the dotted name of the function/class that contains the violation,
            e.g. "Client.__init__". Empty for top-level code and whole-file findings.
        message: the rule message, with its placeholders already filled.
    """

    line: int
    col: int
    code: str
    obj: str
    message: str

    def sort_key(self) -> tuple:
        """The key findings are sorted by: line, column, code, then message."""
        return (self.line, self.col, self.code, self.message)

    def to_dict(self) -> Dict[str, Any]:
        """The finding as a dict with the keys line, col, code, obj and message."""
        return {
            "line": self.line,
            "col": self.col,
            "code": self.code,
            "obj": self.obj,
            "message": self.message,
        }


@dataclass(frozen=True)
class LintSettings:
    """
    Per-file settings, taken from the integration/script yml.

    Attributes:
        support: the support level of the pack, e.g. "xsoar" or "partner". It decides
            which checkers run. None is treated as "base".
        is_script: True for a script, False for an integration. Scripts do not need
            `test-module` (E9011) or a `NotImplementedError` in `main` (W9018).
        long_running: True for a long-running integration, which may call `sleep` (E9003).
        py2: True when the docker image runs Python 2. Type annotations (W9014) are
            then not required.
        commands: the command names defined in the integration yml. Each must be
            implemented in the code (E9010). Empty for scripts.
    """

    support: Optional[str] = "base"
    is_script: bool = False
    long_running: bool = False
    py2: bool = False
    commands: List[str] = field(default_factory=list)


@dataclass
class LintResult:
    """
    The outcome of linting one file.

    Attributes:
        findings: the findings that were not turned off by a disable comment,
            without duplicates and sorted by `Finding.sort_key`.
        fails: True when the run should fail (exit code 1): an error finding was
            reported, the file cannot be parsed, the support level is unknown, or the
            file has no statements and any finding was reported.
        skipped: True when the file was not parsed because of a
            `# xsoar-lint: skip-parse-file` comment.
    """

    findings: List[Finding] = field(default_factory=list)
    fails: bool = False
    skipped: bool = False
