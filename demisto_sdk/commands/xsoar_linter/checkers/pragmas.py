"""
Disable comments for xsoar-linter rules.

Two prefixes are accepted and behave the same:
    # xsoar-lint: disable=E9003
    # pylint: disable=E9003        (kept so existing content keeps working)

Supported keywords: disable, enable, disable-next, disable-msg, enable-msg, skip-file.
`disable=all` and `skip-file` ignore the whole file. The file must still parse (same as pylint).

`# xsoar-lint: skip-parse-file` (only with the xsoar-lint prefix, on its own line) skips the
file before it is parsed. Use it only for files that use syntax newer than the Python
demisto-sdk runs on, which would otherwise fail with E0001.
Rules can be named by code (E9003) or symbol (sleep-exists). Unknown names are ignored.

Where a comment applies:
    * `disable-next=X` applies to the next line only.
    * A comment at the end of a code line applies to that line only, unless the line
      opens a block (def, class, if, for, while, with, try, ...), in which case it
      applies to the whole block.
    * A comment on its own line applies from that line to the end of the block it is in
      (the end of the file at top level), or until a later comment changes it.
      When it comes before the first statement of a function or class, it also covers
      the def/class line.
    * Findings for the whole file (reported at line 1) are turned off only by a comment
      on its own line that covers line 1, or by skip-file. A comment at the end of the
      first code line does not turn them off (same as pylint).
"""

import ast
import io
import re
import tokenize
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

PRAGMA_PATTERN = re.compile(r"\b(?:xsoar-lint|pylint)\s*:\s*(?P<body>[^#\n]*)")
CLAUSE_PATTERN = re.compile(r"^\s*(?P<keyword>[a-z-]+)\s*(?:=\s*(?P<names>.*))?$")
DISABLE_KEYWORDS = {"disable", "disable-msg"}
ENABLE_KEYWORDS = {"enable", "enable-msg"}
NEXT_LINE_KEYWORDS = {"disable-next"}
SKIP_FILE_KEYWORDS = {"skip-file", "disable-all"}
# Found with a plain text search, because the file may not parse. A reason may follow after `#`.
SKIP_PARSE_FILE_PATTERN = re.compile(
    r"^[ \t]*#[ \t]*xsoar-lint[ \t]*:[ \t]*skip-parse-file[ \t]*(?:#.*)?$", re.MULTILINE
)

# Block statements whose header line can carry a comment that covers the whole block.
DEFINITION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
STATEMENT_LIST_FIELDS = ("body", "orelse", "finalbody")


@dataclass(frozen=True)
class Pragma:
    """
    One disable comment clause, e.g. `# xsoar-lint: disable=E9003`.

    Attributes:
        line: the 1-based line number of the comment.
        own_line: True when the comment is alone on its line, False when it follows code.
        keyword: the keyword of the clause, e.g. "disable", "enable" or "disable-next".
        codes: the codes of the rules the clause names (symbols already converted to
            codes). Unknown names are left out.
    """

    line: int
    own_line: bool
    keyword: str
    codes: Tuple[str, ...]


@dataclass
class Suppressions:
    """
    Answers: is rule `code` turned off on line `line`?

    Attributes:
        skip_file: True when the whole file is ignored (`skip-file` or `disable=all`).
        ranges: maps a rule code to a list of (first line, last line, enabled), in the
            order the comments were applied. When ranges overlap, the last one wins.
        own_line_ranges: the same, but only for disable/enable comments on their own
            line. Used for whole-file findings.
    """

    skip_file: bool = False
    ranges: Dict[str, List[Tuple[int, int, bool]]] = field(default_factory=dict)
    own_line_ranges: Dict[str, List[Tuple[int, int, bool]]] = field(
        default_factory=dict
    )

    def is_disabled(self, code: str, line: int) -> bool:
        """
        Args:
            code: the rule code, e.g. "E9003".
            line: the 1-based line number of the finding.

        Returns:
            True when the rule is turned off on that line.
        """
        if self.skip_file:
            return True
        return _latest_is_disabled(self.ranges.get(code, []), line)

    def is_disabled_for_module(self, code: str) -> bool:
        """
        Is rule `code` turned off for a finding about the whole file (reported at line 1)?

        Args:
            code: the rule code, e.g. "E9010".

        Returns:
            True when skip-file is set or an own-line comment turns the rule off on line 1.
        """
        if self.skip_file:
            return True
        return _latest_is_disabled(self.own_line_ranges.get(code, []), 1)

    def add_range(
        self, code: str, first: int, last: int, enabled: bool, own_line: bool = False
    ) -> None:
        """
        Record that a comment turns a rule off (or back on) for a range of lines.

        Args:
            code: the rule code, e.g. "E9003".
            first: the first line of the range (1-based, inclusive).
            last: the last line of the range (inclusive).
            enabled: True for an enable comment, False for a disable comment.
            own_line: True when the comment is a disable/enable comment on its own line.
                The range is then also added to `own_line_ranges`.
        """
        self.ranges.setdefault(code, []).append((first, last, enabled))
        if own_line:
            self.own_line_ranges.setdefault(code, []).append((first, last, enabled))


def _latest_is_disabled(ranges: List[Tuple[int, int, bool]], line: int) -> bool:
    """
    Args:
        ranges: (first line, last line, enabled) of one rule, in the order they were applied.
        line: the 1-based line number to check.

    Returns:
        True when the last range that contains the line is a disable range.
        False when no range contains it.
    """
    for first, last, enabled in reversed(ranges):
        if first <= line <= last:
            return not enabled
    return False


def has_skip_parse_file(source: str) -> bool:
    """
    Whether the source has a `# xsoar-lint: skip-parse-file` comment on its own line.

    Args:
        source: the python source code. It does not have to parse.
    """
    return bool(SKIP_PARSE_FILE_PATTERN.search(source))


def read_pragmas(source: str, known_names: Dict[str, str]) -> Tuple[List[Pragma], bool]:
    """
    Find all disable comments in the source.

    Args:
        source: the python source code.
        known_names: maps every rule code and symbol to its code.

    Returns:
        The pragmas in line order, and whether the whole file should be skipped.
    """
    pragmas: List[Pragma] = []
    skip_file = False
    lines = source.splitlines()
    for token in _comment_tokens(source):
        line_number, column = token.start
        own_line = not lines[line_number - 1][:column].strip()
        # A comment can hold several pragmas, e.g. `# pylint: disable=X  # xsoar-lint: disable=Y`.
        clauses = [
            clause
            for match in PRAGMA_PATTERN.finditer(token.string)
            for clause in match["body"].split(";")
        ]
        for clause in clauses:
            clause_match = CLAUSE_PATTERN.match(clause)
            if not clause_match:
                continue
            keyword = clause_match["keyword"]
            names = re.split(r"[,\s]+", clause_match["names"] or "")
            if keyword in SKIP_FILE_KEYWORDS or (
                keyword in DISABLE_KEYWORDS and "all" in names
            ):
                skip_file = True
                continue
            codes = tuple(known_names[name] for name in names if name in known_names)
            if codes:
                pragmas.append(Pragma(line_number, own_line, keyword, codes))
    return pragmas, skip_file


def build_suppressions(
    source: str, tree: Optional[ast.Module], known_names: Dict[str, str]
) -> Suppressions:
    """
    Read the disable comments of a file and work out which lines each one covers.

    Args:
        source: the python source code.
        tree: the parsed module, used to find the blocks comments apply to. Without it,
            an own-line comment covers the rest of the file and a trailing comment
            covers its own line only.
        known_names: maps every rule code and symbol to its code.

    Returns:
        The suppressions of the file.
    """
    pragmas, skip_file = read_pragmas(source, known_names)
    suppressions = Suppressions(skip_file=skip_file)
    if skip_file or not pragmas:
        return suppressions

    last_line = max(len(source.splitlines()), 1)
    blocks = BlockMap(tree, last_line) if tree else None
    for pragma in pragmas:
        first, last, enabled = _pragma_range(pragma, blocks, last_line)
        own_line = pragma.own_line and pragma.keyword in (
            DISABLE_KEYWORDS | ENABLE_KEYWORDS
        )
        for code in pragma.codes:
            suppressions.add_range(code, first, last, enabled, own_line)
    return suppressions


def _pragma_range(
    pragma: Pragma, blocks: Optional["BlockMap"], last_line: int
) -> Tuple[int, int, bool]:
    """
    The lines a disable comment covers. See the module docstring for the rules.

    Args:
        pragma: the disable comment clause.
        blocks: the blocks of the module, or None when there is no tree.
        last_line: the last line of the file.

    Returns:
        (first line, last line, enabled). An unknown keyword gives an enable range
        on its own line, which changes nothing.
    """
    if pragma.keyword in NEXT_LINE_KEYWORDS:
        return pragma.line + 1, pragma.line + 1, False
    enabled = pragma.keyword in ENABLE_KEYWORDS
    if not enabled and pragma.keyword not in DISABLE_KEYWORDS:
        return pragma.line, pragma.line, True  # unknown keyword: no effect
    if not blocks:
        return (
            (pragma.line, last_line, enabled)
            if pragma.own_line
            else (pragma.line, pragma.line, enabled)
        )
    if pragma.own_line:
        first, last = blocks.enclosing_block(pragma.line)
        return first, last, enabled
    return pragma.line, blocks.header_block_end(pragma.line), enabled


class BlockMap:
    """
    Line ranges of the blocks in a module, used to decide where a comment applies.

    Attributes:
        last_line: the last line of the file.
        header_ends: maps the header line of a block statement (def, class, if, for,
            ...) to the last line a trailing comment on that header covers.
        blocks: (first line, last line, definition line or 0) of every statement list
            (body, else, finally). The definition line is set only for the body of a
            def/class.
        _first_statement: maps the first line of a body block to the line of its first
            statement.
    """

    def __init__(self, tree: ast.Module, last_line: int):
        """
        Args:
            tree: the parsed module.
            last_line: the last line of the file.
        """
        self.last_line = last_line
        self.header_ends: Dict[int, int] = {}
        self.blocks: List[Tuple[int, int, int]] = []
        self._first_statement: Dict[int, int] = {}
        for node in ast.walk(tree):
            self._add_node(node)

    def _add_node(self, node: ast.AST) -> None:
        """
        Record the header and the statement lists of a block node. Other nodes are ignored.

        Args:
            node: any node of the tree.
        """
        statement_lists = [
            getattr(node, name)
            for name in STATEMENT_LIST_FIELDS
            if isinstance(getattr(node, name, None), list) and getattr(node, name)
        ]
        statement_lists = [
            items for items in statement_lists if isinstance(items[0], ast.stmt)
        ]
        if not statement_lists or isinstance(node, ast.Module):
            return
        header_line = _start_line(node)
        body = statement_lists[0]
        if isinstance(node, DEFINITION_NODES):
            header_end = node.end_lineno or header_line
        else:
            header_end = body[-1].end_lineno or header_line
        self.header_ends[header_line] = max(
            self.header_ends.get(header_line, 0), header_end
        )

        definition_line = header_line if isinstance(node, DEFINITION_NODES) else 0
        self.blocks.append(
            (header_line + 1, body[-1].end_lineno or header_line, definition_line)
        )
        self._first_statement[header_line + 1] = body[0].lineno
        for items in statement_lists[1:]:
            self.blocks.append(
                (items[0].lineno - 1, items[-1].end_lineno or items[0].lineno, 0)
            )

    def header_block_end(self, line: int) -> int:
        """
        Args:
            line: the line of a trailing comment.

        Returns:
            The last line the comment covers: the end of the block when the line opens
            one, otherwise the line itself.
        """
        return self.header_ends.get(line, line)

    def enclosing_block(self, line: int) -> Tuple[int, int]:
        """
        The range an own-line comment on `line` covers: from it to the end of its block.

        Args:
            line: the line of the own-line comment.

        Returns:
            (first line, last line). Starts at the def/class line when the comment comes
            before the first statement of a function or class. At top level, ends at the
            end of the file.
        """
        best: Optional[Tuple[int, int, int]] = None
        for block in self.blocks:
            first, last, _ = block
            if first <= line <= last and (
                best is None or last - first < best[1] - best[0]
            ):
                best = block
        if best is None:
            return line, self.last_line
        first, last, definition_line = best
        if definition_line and line < self._first_statement.get(first, line + 1):
            return definition_line, last
        return line, last


def _start_line(node: ast.AST) -> int:
    """
    The first line of a block node.

    Some block nodes carry no position of their own, e.g. a `case` clause of a
    `match` statement (ast.match_case). For those, use the earliest line of
    the nodes inside it (the `case` pattern comes first).

    Args:
        node: a block node.

    Returns:
        The 1-based first line of the node.
    """
    line = getattr(node, "lineno", None)
    if line is not None:
        return line
    return min(
        child.lineno
        for child in ast.walk(node)
        if child is not node and getattr(child, "lineno", None) is not None
    )


def _comment_tokens(source: str) -> Iterable[tokenize.TokenInfo]:
    """
    The comment tokens of the source, in order. Stops quietly at a tokenize error.

    Args:
        source: the python source code.
    """
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.COMMENT:
                yield token
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return
