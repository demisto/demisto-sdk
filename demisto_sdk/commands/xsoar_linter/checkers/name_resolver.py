"""
Resolve names (e.g. `FETCH_COMMAND`) to the constant values assigned to them in the same file.

Background:
    Rules E9010 (unimplemented-commands-exist) and E9011 (unimplemented-test-module) in
    `BaseChecker` check that every command in the integration yml is handled in the code.
    A command counts as handled when its name is a dict key or the right side of an if
    comparison. The name is often not written as a string literal but through a variable:

        FETCH_COMMAND = "fetch-incidents"
        ...
        if command == FETCH_COMMAND:
        commands = {f"{PREFIX}-get-alert": get_alert_command}

    To see that "fetch-incidents" is handled, the linter has to know what string
    `FETCH_COMMAND` holds. The old pylint plugin got this from astroid's inference
    (`node.infer()`). This module does the same job with the standard `ast` module only.

What it supports:
    * Lookup: in the scope of the use, the assignments that come before the use. When
      there are none, every assignment in the enclosing function or module, including
      assignments made with `global` inside a function. Class attributes are not visible
      inside methods.
    * Several assignments: a later assignment replaces an earlier one only when both are
      directly in the same block (for example both at module level). Assignments in
      different branches (`if`/`else`, `try`/`except`, loop bodies) all count, so a name
      can have several values. An assignment in a branch that excludes the use (the `if`
      body, for a use in its `elif`) is ignored.
    * Values: constants, other names, `a if test else b` (one branch when the test is a
      known value), unpacking by position (`a, b = ...`), `for` loop variables over a
      literal list or tuple, `+` and `%` on known values, f-strings, `"...".format(...)`
      when every argument has one known value, `+=`, and calls of a function or lambda
      defined in the file (the values of its return statements).
    Anything else (attributes, method calls, values from other files or modules) is
    unknown. An unknown value never matches a command name, so a command that is only
    reached through one gives E9010/E9011, the same as with the old plugin.
"""

import ast
import operator
from itertools import product
from typing import (
    Any,
    Callable,
    Dict,
    Iterator,
    List,
    NamedTuple,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)

from demisto_sdk.commands.xsoar_linter.checkers.context import FileContext

FUNCTION_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
SCOPES = FUNCTION_SCOPES + COMPREHENSIONS + (ast.ClassDef, ast.Module)
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
# Values that are not a single constant. A name that can hold one makes the caller give up.
UNSUPPORTED_NODES = (ast.Tuple, ast.List, ast.Set, ast.Dict, ast.Lambda) + DEFINITIONS
TRY_STATEMENTS = tuple(
    getattr(ast, name) for name in ("Try", "TryStar") if hasattr(ast, name)
)
OPERATIONS: Dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Mod: operator.mod,
}
CONVERSIONS: Dict[int, Callable[[Any], str]] = {
    ord("s"): str,
    ord("r"): repr,
    ord("a"): ascii,
}
MAX_DEPTH = 10
MAX_COMBINATIONS = 100
# An unpacking step that takes every element (a for loop over a literal).
EACH_ELEMENT = -1
ENUM_BASES = {"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"}

VALUE = "value"  # bound to an expression we can try to evaluate
UNKNOWN = "unknown"  # bound to something we cannot evaluate (argument, import, `with` target...)


class Uninferable:
    """A value that cannot be worked out. It never equals a command name."""

    def __repr__(self) -> str:
        return "UNINFERABLE"


UNINFERABLE = Uninferable()
NONE_CONSTANT = ast.Constant(value=None)  # what a function without a return value gives


class Instance(NamedTuple):
    """
    An instance of a class defined in the file, e.g. the value of `Client()` or of `self`.
    It is not a single constant, so a name that holds one makes the caller give up.

    Attributes:
        cls: the class definition.
        member: for a member of an enum class, the expression assigned to it in the class
            body. Its `.value` gives that expression.
    """

    cls: ast.ClassDef
    member: Any = None


BindingAdder = Callable[[str, "Binding"], None]


class UnsupportedValue(Exception):
    """The name points at something that is not a single value, such as a tuple, list, dict or function."""


class Binding(NamedTuple):
    """
    One place where a name is assigned.

    Attributes:
        end: (line, column) after which the binding is visible. A use in the same scope
            counts the binding only when the use comes after this position.
        kind: VALUE or UNKNOWN (see the constants above).
        statement: the statement that makes the binding. A later binding directly in the
            same block (same parent node) replaces it.
        value: the assigned expression (or the def/class node), set only for VALUE bindings.
        path: for unpacking, the index to take at each level, e.g. (1,) for `b` in
            `a, b = ...`. EACH_ELEMENT takes every element (for loops).
        optional: True for a loop variable. It never replaces an earlier binding.
    """

    end: Tuple[int, int]
    kind: str
    statement: ast.AST
    value: Any = None  # an ast node, or an Instance / ClassDef for `self` and `cls`
    path: Tuple[int, ...] = ()
    optional: bool = False


class NameResolver:
    """
    Finds the possible values of a name. See the module docstring for what is supported.

    Attributes:
        context: the state of the file, used for the parent of each node.
        _bindings: cache of `collect_bindings` results, by scope node.
    """

    def __init__(self, context: FileContext):
        """
        Args:
            context: the state of the file being linted.
        """
        self.context = context
        self._bindings: Dict[ast.AST, Dict[str, List[Binding]]] = {}

    def resolve(self, name: ast.Name, depth: int = 0) -> List[Any]:
        """
        The possible values of a name at the place it is used.

        Args:
            name: the name node at the place it is used.
            depth: how many names were followed so far, to stop at MAX_DEPTH.

        Returns:
            The possible values. UNINFERABLE stands for a value that cannot be worked out.
            Empty when the name is not assigned in any scope the use can see.

        Raises:
            UnsupportedValue: the name can hold a tuple, list, set, dict, function or class.
        """
        return self.evaluate(name, depth)

    def evaluate(self, node: ast.AST, depth: int = 0) -> List[Any]:
        """
        The possible values of an expression.

        Args:
            node: the expression.
            depth: how many names were followed so far. Above MAX_DEPTH, gives UNINFERABLE.

        Returns:
            The possible values (see `resolve`).

        Raises:
            UnsupportedValue: the expression can be a tuple, list, set, dict, lambda,
                function or class.
        """
        values: List[Any] = []
        for leaf in self._expressions(node, depth):
            values.extend(self._leaf_values(leaf, depth))
        return values

    # ------------------------------------ following names ------------------------------------

    def _expressions(self, node: Any, depth: int) -> List[Any]:
        """
        Follow names, attributes of local classes, `a if test else b`, `:=` and calls of
        local functions, methods and classes down to the expressions that make the value.

        Args:
            node: an expression, or UNINFERABLE.
            depth: how many names were followed so far.

        Returns:
            The expressions, with UNINFERABLE for a part that cannot be followed.
        """
        if node is UNINFERABLE or depth > MAX_DEPTH:
            return [UNINFERABLE]
        if isinstance(node, ast.Name):
            return [
                leaf
                for binding in self._visible_bindings(node)
                for leaf in self._binding_expressions(binding, depth + 1)
            ]
        if isinstance(node, ast.NamedExpr):
            return self._expressions(node.value, depth + 1)
        if isinstance(node, ast.IfExp):
            return [
                leaf
                for branch in self._if_branches(node, depth)
                for leaf in self._expressions(branch, depth + 1)
            ]
        if isinstance(node, ast.Attribute):
            return self._attribute_expressions(node, depth) or [node]
        if isinstance(node, ast.Call):
            return self._call_expressions(node, depth)
        return [node]

    def _binding_expressions(self, binding: Binding, depth: int) -> List[Any]:
        """
        The expressions a binding gives, after taking the unpacking path.

        Args:
            binding: the binding.
            depth: how many names were followed so far.
        """
        if binding.kind == UNKNOWN:
            return [UNINFERABLE]
        expressions: List[Any] = [binding.value]
        for step in binding.path:
            expressions = [
                element
                for expression in expressions
                for leaf in self._expressions(expression, depth)
                for element in self._elements(leaf, step, depth)
            ]
        return [
            leaf
            for expression in expressions
            for leaf in self._expressions(expression, depth)
        ]

    def _if_branches(self, node: ast.IfExp, depth: int) -> List[ast.expr]:
        """
        Both branches of `a if test else b`, or only one when the first known value of the
        test decides it.

        Args:
            node: the conditional expression.
            depth: how many names were followed so far.
        """
        tests = self._operand_values(node.test, depth)
        if tests[0] is not UNINFERABLE:
            return [node.body if tests[0] else node.orelse]
        return [node.body, node.orelse]

    def _elements(self, leaf: Any, step: int, depth: int) -> List[Any]:
        """
        The element(s) of a literal that one unpacking step takes. A `*name` element is
        expanded when the name holds a tuple or list literal.

        Args:
            leaf: an expression, or UNINFERABLE.
            step: an index, or EACH_ELEMENT for a loop.
            depth: how many names were followed so far.

        Returns:
            The element expressions, or [UNINFERABLE] when the leaf is not a tuple or list
            literal (a set also works for a loop), has a `*` element that cannot be
            expanded, or is too short.
        """
        literals = (
            (ast.Tuple, ast.List, ast.Set)
            if step == EACH_ELEMENT
            else (ast.Tuple, ast.List)
        )
        if not isinstance(leaf, literals):
            return [UNINFERABLE]
        elements = self._expanded_elements(leaf, depth)
        if elements is None:
            return [UNINFERABLE]
        if step == EACH_ELEMENT:
            return elements
        return [elements[step]] if step < len(elements) else [UNINFERABLE]

    def _expanded_elements(self, literal: Any, depth: int) -> Optional[List[Any]]:
        """
        Args:
            literal: a tuple, list or set literal.
            depth: how many names were followed so far.

        Returns:
            Its elements, with each `*name` replaced by the elements of the tuple or list
            literal the name holds. None when a `*` element holds anything else.
        """
        elements: List[Any] = []
        for element in literal.elts:
            if not isinstance(element, ast.Starred):
                elements.append(element)
                continue
            expanded = self._expressions(element.value, depth + 1)
            if len(expanded) != 1 or not isinstance(expanded[0], (ast.Tuple, ast.List)):
                return None
            inner = self._expanded_elements(expanded[0], depth + 1)
            if inner is None:
                return None
            elements.extend(inner)
        return elements

    def _call_expressions(self, node: ast.Call, depth: int) -> List[Any]:
        """
        The value of a call of a function, lambda, method or class defined in the file.

        Args:
            node: the call.
            depth: how many names were followed so far.

        Returns:
            The returned expressions, an Instance for a class, the call itself for a method
            of something that is not a local class (e.g. `"...".format(x)`), or
            UNINFERABLE for any other call.
        """
        if isinstance(node.func, ast.Attribute):
            functions = self._attribute_expressions(node.func, depth)
            if functions is None:
                return [node]
        else:
            functions = self._expressions(node.func, depth + 1)
        leaves: List[Any] = []
        for function in functions:
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                leaves.extend(self._return_expressions(function, depth + 1))
            elif isinstance(function, ast.Lambda):
                leaves.extend(self._expressions(function.body, depth + 1))
            elif isinstance(function, ast.ClassDef):
                leaves.append(Instance(function))
            else:
                leaves.append(UNINFERABLE)
        return leaves or [UNINFERABLE]

    def _attribute_expressions(
        self, node: ast.Attribute, depth: int
    ) -> Optional[List[Any]]:
        """
        The value of `owner.name` when the owner is a class defined in the file or an
        instance of one.

        Args:
            node: the attribute expression.
            depth: how many names were followed so far.

        Returns:
            The expressions of the attribute (UNINFERABLE when it is not found), or None
            when no possible owner is a local class or instance.
        """
        owners = self._expressions(node.value, depth + 1)
        if not any(isinstance(owner, (ast.ClassDef, Instance)) for owner in owners):
            return None
        leaves: List[Any] = []
        for owner in owners:
            if isinstance(owner, ast.ClassDef):
                leaves.extend(self._class_attribute(owner, node.attr, False, depth))
            elif (
                isinstance(owner, Instance)
                and owner.member is not None
                and node.attr == "value"
            ):
                leaves.extend(self._expressions(owner.member, depth + 1))
            elif isinstance(owner, Instance):
                leaves.extend(self._class_attribute(owner.cls, node.attr, True, depth))
            else:
                leaves.append(UNINFERABLE)
        return leaves

    def _class_attribute(
        self, cls: ast.ClassDef, name: str, on_instance: bool, depth: int
    ) -> List[Any]:
        """
        The value of an attribute of a local class, the way astroid finds it: on an
        instance, every `self.<name> = ...` assignment in the methods of the class and its
        local bases. Then every assignment of the name in the bodies of the class and its
        local bases (all of them, not only the last). A property read on an instance gives
        what it returns.

        Args:
            cls: the class.
            name: the attribute name.
            on_instance: True for `instance.name`, False for `Class.name`.
            depth: how many names were followed so far.

        Returns:
            The expressions of the attribute, or [UNINFERABLE] when it is not found. A
            member of an enum class gives an Instance.
        """
        classes = self._class_ancestry(cls, depth)
        values: List[Any] = []
        if on_instance:
            for klass in classes:
                values.extend(_instance_assignments(klass, name))
        for klass in classes:
            for binding in self._scope_bindings(klass).get(name, []):
                if isinstance(binding.value, DEFINITIONS):
                    values.append(binding.value)
                elif self._is_enum(klass, depth):
                    values.append(Instance(klass, binding.value))
                else:
                    values.extend(self._binding_expressions(binding, depth + 1))
        leaves: List[Any] = []
        for value in values:
            if on_instance and _is_property(value):
                leaves.extend(self._return_expressions(value, depth + 1))
            elif isinstance(
                value, (Instance, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                leaves.append(value)
            else:
                leaves.extend(self._expressions(value, depth + 1))
        return leaves or [UNINFERABLE]

    def _class_ancestry(self, cls: ast.ClassDef, depth: int) -> List[ast.ClassDef]:
        """
        Args:
            cls: a class defined in the file.
            depth: how many names were followed so far.

        Returns:
            The class, then its bases that are defined in the file, depth first, in order.
        """
        ancestry: List[ast.ClassDef] = []
        stack: List[ast.ClassDef] = [cls]
        while stack:
            klass = stack.pop()
            if klass in ancestry or len(ancestry) > MAX_DEPTH:
                continue
            ancestry.append(klass)
            bases = [
                leaf
                for base in klass.bases
                for leaf in self._expressions(base, depth + 1)
                if isinstance(leaf, ast.ClassDef)
            ]
            stack.extend(reversed(bases))
        return ancestry

    def _is_enum(self, cls: ast.ClassDef, depth: int) -> bool:
        """
        Args:
            cls: a class defined in the file.
            depth: how many names were followed so far.

        Returns:
            True when the class or one of its local bases has an `Enum`-like base.
        """
        return any(
            _base_name(base) in ENUM_BASES
            for klass in self._class_ancestry(cls, depth)
            for base in klass.bases
        )

    def _return_expressions(
        self, function: Union[ast.FunctionDef, ast.AsyncFunctionDef], depth: int
    ) -> List[Any]:
        """
        The expressions the return statements of a function give.

        Args:
            function: the function definition.
            depth: how many names were followed so far.

        Returns:
            The returned expressions. None for a function without a return value,
            UNINFERABLE for a generator.
        """
        own_nodes = list(_own_nodes(function))
        if any(isinstance(node, (ast.Yield, ast.YieldFrom)) for node in own_nodes):
            return [UNINFERABLE]
        returns = [node for node in own_nodes if isinstance(node, ast.Return)]
        if not returns:
            return [NONE_CONSTANT]
        return [
            leaf
            for statement in returns
            for leaf in self._expressions(statement.value or NONE_CONSTANT, depth)
        ]

    # ------------------------------------ computing values ------------------------------------

    def _leaf_values(self, leaf: Any, depth: int) -> List[Any]:
        """
        The values of an expression that `_expressions` could not follow further.

        Args:
            leaf: the expression, or UNINFERABLE.
            depth: how many names were followed so far.

        Raises:
            UnsupportedValue: the expression is a tuple, list, set, dict, lambda, function
                or class.
        """
        if leaf is UNINFERABLE:
            return [UNINFERABLE]
        if isinstance(leaf, ast.Constant):
            return [leaf.value]
        if isinstance(leaf, UNSUPPORTED_NODES + (Instance,)):
            raise UnsupportedValue()
        if isinstance(leaf, ast.BinOp):
            return self._operation_values(leaf, depth)
        if isinstance(leaf, ast.JoinedStr):
            return self._formatted_string_values(leaf, depth)
        if (
            isinstance(leaf, ast.Call)
            and isinstance(leaf.func, ast.Attribute)
            and leaf.func.attr == "format"
        ):
            return [self._format_call_value(leaf.func.value, leaf, depth)]
        return [UNINFERABLE]

    def _operand_values(self, node: ast.expr, depth: int) -> List[Any]:
        """
        The values of a part of a larger expression.

        Args:
            node: the part.
            depth: how many names were followed so far.

        Returns:
            The values, or [UNINFERABLE] when there are none or the part is not a single
            value (a tuple, function, ...).
        """
        try:
            return self.evaluate(node, depth + 1) or [UNINFERABLE]
        except UnsupportedValue:
            return [UNINFERABLE]

    def _single_value(self, node: ast.expr, depth: int) -> Any:
        """
        Args:
            node: an expression.
            depth: how many names were followed so far.

        Returns:
            The value when the expression has exactly one, otherwise UNINFERABLE.
        """
        values = self._operand_values(node, depth)
        return values[0] if len(values) == 1 else UNINFERABLE

    def _operation_values(self, node: ast.BinOp, depth: int) -> List[Any]:
        """
        `a + b` and `a % b`, for every combination of the values of both sides.

        Args:
            node: the binary operation.
            depth: how many names were followed so far.
        """
        operation = OPERATIONS.get(type(node.op))
        if operation is None:
            return [UNINFERABLE]
        if isinstance(node.op, ast.Mod) and isinstance(
            node.right, (ast.Tuple, ast.Dict)
        ):
            rights = self._literal_values(node.right, depth)
        else:
            rights = self._operand_values(node.right, depth)
        combinations = _combinations([self._operand_values(node.left, depth), rights])
        if combinations is None:
            return [UNINFERABLE]
        return [_apply(operation, *combination) for combination in combinations]

    def _literal_values(self, node: ast.expr, depth: int) -> List[Any]:
        """
        The values of a tuple or dict literal on the right side of `%`.

        Args:
            node: a tuple or dict literal.
            depth: how many names were followed so far.

        Returns:
            One tuple or dict per combination of the values of its elements.
        """
        if isinstance(node, ast.Dict):
            keys = node.keys
            if any(key is None for key in keys):
                return [UNINFERABLE]
            elements: List[ast.expr] = [*keys, *node.values]  # type: ignore[list-item]
            size = len(keys)

            def build(*items: Any) -> Any:
                return dict(zip(items[:size], items[size:]))

        elif isinstance(node, ast.Tuple):
            elements = node.elts
            if any(isinstance(element, ast.Starred) for element in elements):
                return [UNINFERABLE]

            def build(*items: Any) -> Any:
                return tuple(items)

        else:
            return [UNINFERABLE]
        combinations = _combinations(
            [self._operand_values(element, depth) for element in elements]
        )
        if combinations is None:
            return [UNINFERABLE]
        return [_apply(build, *combination) for combination in combinations]

    def _formatted_string_values(self, node: ast.JoinedStr, depth: int) -> List[Any]:
        """
        The values of an f-string, one per combination of the values of its `{...}` parts.

        Args:
            node: the f-string.
            depth: how many names were followed so far.
        """
        parts: List[List[Any]] = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append([value.value])
            elif isinstance(value, ast.FormattedValue):
                parts.append(
                    [
                        self._format_value(item, value, depth)
                        for item in self._operand_values(value.value, depth)
                    ]
                )
            else:
                parts.append([UNINFERABLE])
        combinations = _combinations(parts)
        if combinations is None:
            return [UNINFERABLE]
        return [
            _apply(lambda *texts: "".join(texts), *combination)
            for combination in combinations
        ]

    def _format_value(self, value: Any, node: ast.FormattedValue, depth: int) -> Any:
        """
        One `{...}` part of an f-string, after its `!s`/`!r`/`!a` conversion and `:spec`.

        Args:
            value: one value of the expression inside the braces.
            node: the `{...}` part.
            depth: how many names were followed so far.

        Returns:
            The formatted text, or UNINFERABLE.
        """
        spec = ""
        if node.format_spec is not None:
            if not isinstance(node.format_spec, ast.JoinedStr):
                return UNINFERABLE
            specs = self._formatted_string_values(node.format_spec, depth + 1)
            if len(specs) != 1 or not isinstance(specs[0], str):
                return UNINFERABLE
            spec = specs[0]
        conversion = CONVERSIONS.get(node.conversion)
        return _apply(
            lambda item: format(conversion(item) if conversion else item, spec), value
        )

    def _format_call_value(
        self, template_node: ast.expr, call: ast.Call, depth: int
    ) -> Any:
        """
        `"...".format(...)` when the string and every argument have exactly one known value.

        Args:
            template_node: the expression `.format` is called on.
            call: the call.
            depth: how many names were followed so far.

        Returns:
            The formatted string, or UNINFERABLE.
        """
        if any(isinstance(argument, ast.Starred) for argument in call.args) or any(
            keyword.arg is None for keyword in call.keywords
        ):
            return UNINFERABLE
        template = self._single_value(template_node, depth)
        arguments = [self._single_value(argument, depth) for argument in call.args]
        keywords = {
            str(keyword.arg): self._single_value(keyword.value, depth)
            for keyword in call.keywords
        }
        if not isinstance(template, str):
            return UNINFERABLE
        return _apply(
            lambda *items: template.format(
                *items[: len(arguments)], **dict(zip(keywords, items[len(arguments) :]))
            ),
            *arguments,
            *keywords.values(),
        )

    # ------------------------------------ scopes and bindings ------------------------------------

    def _visible_bindings(self, name: ast.Name) -> List[Binding]:
        """
        The bindings a use of the name can see. See "Lookup" and "Several assignments" in
        the module docstring.

        Args:
            name: the name node at the place it is used.
        """
        use_position = (name.lineno, name.col_offset)
        use_statement = self._statement(name)
        for index, scope in enumerate(self._scope_chain(name)):
            if index and isinstance(scope, ast.ClassDef):
                continue  # class attributes are not visible inside methods
            bindings = self._scope_bindings(scope).get(name.id, [])
            if index == 0:
                bindings = [
                    binding for binding in bindings if binding.end <= use_position
                ]
            bindings = self._latest(
                [
                    binding
                    for binding in bindings
                    if not self._exclusive(binding.statement, use_statement)
                ]
            )
            if bindings:
                return bindings
        return []

    def _latest(self, bindings: List[Binding]) -> List[Binding]:
        """
        Drop each binding that a later one directly in the same block replaces. Loop
        variables replace nothing, and bindings in exclusive branches are both kept.

        Args:
            bindings: the bindings of one name in one scope, in source order.
        """
        kept: List[Binding] = []
        for binding in bindings:
            if not binding.optional:
                block = self.context.parent(binding.statement)
                kept = [
                    earlier
                    for earlier in kept
                    if self.context.parent(earlier.statement) is not block
                    or self._exclusive(earlier.statement, binding.statement)
                ]
            kept.append(binding)
        return kept

    def _exclusive(self, first: ast.AST, second: Optional[ast.AST]) -> bool:
        """
        Whether two statements are in branches that never both run: the body and the else
        of an `if`, two `except` handlers, or an `except` handler and the `else` of a `try`.

        Args:
            first: a statement.
            second: another statement, or None.
        """
        if second is None:
            return False
        path: Dict[
            ast.AST, ast.AST
        ] = {}  # ancestor of `first` -> its child towards `first`
        child, node = first, self.context.parent(first)
        while node is not None:
            path[node] = child
            child, node = node, self.context.parent(node)
        if second in path:
            return False
        child, node = second, self.context.parent(second)
        while node is not None:
            if node in path:
                return _different_branches(node, path[node], child)
            child, node = node, self.context.parent(node)
        return False

    def _statement(self, node: ast.AST) -> Optional[ast.AST]:
        """
        Args:
            node: a node in the tree.

        Returns:
            The statement that contains the node, or None.
        """
        current: Optional[ast.AST] = node
        while current is not None and not isinstance(current, ast.stmt):
            current = self.context.parent(current)
        return current

    def _scope_chain(self, node: ast.AST) -> List[ast.AST]:
        """
        The scopes that contain a node, innermost first, ending with the module.

        Args:
            node: a node in the tree.
        """
        chain: List[ast.AST] = []
        current = self.context.parent(node)
        while current is not None:
            if isinstance(current, SCOPES):
                chain.append(current)
            current = self.context.parent(current)
        return chain

    def _scope_bindings(self, scope: ast.AST) -> Dict[str, List[Binding]]:
        """
        The bindings of a scope, collected once and cached. In a method, the first
        argument is bound to an instance of the class (`self`), or to the class itself
        for a classmethod (`cls`).

        Args:
            scope: a module, class, function, lambda or comprehension node.
        """
        if scope not in self._bindings:
            bindings = collect_bindings(scope)
            owner = self.context.parent(scope)
            first = _implicit_argument(scope, owner)
            if first is not None and bindings.get(first[0]):
                name, value = first
                bindings[name][0] = bindings[name][0]._replace(kind=VALUE, value=value)
            self._bindings[scope] = bindings
        return self._bindings[scope]


def collect_bindings(scope: ast.AST) -> Dict[str, List[Binding]]:
    """
    All names assigned directly in the scope (not in nested functions/classes), in source order.
    In a function, names declared `global` are left out. In the module, the assignments to
    those names inside functions are added.

    Args:
        scope: a module, class, function, lambda or comprehension node.

    Returns:
        Maps each name to its bindings, in source order.
    """
    bindings = _own_bindings(scope)
    if isinstance(scope, FUNCTION_SCOPES):
        for name in _global_names(scope):
            bindings.pop(name, None)
    if isinstance(scope, ast.Module):
        for function in ast.walk(scope):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = _global_names(function)
            if not names:
                continue
            function_bindings = _own_bindings(function)
            for name in names:
                bindings.setdefault(name, []).extend(function_bindings.get(name, []))
        for name_bindings in bindings.values():
            name_bindings.sort(key=lambda binding: binding.end)
    return bindings


def _own_bindings(scope: ast.AST) -> Dict[str, List[Binding]]:
    """
    The bindings made directly in a scope, in source order, without the `global` handling.

    Args:
        scope: a module, class, function, lambda or comprehension node.
    """
    bindings: Dict[str, List[Binding]] = {}

    def add(name: str, binding: Binding) -> None:
        bindings.setdefault(name, []).append(binding)

    if isinstance(scope, FUNCTION_SCOPES):
        for argument in ast.walk(scope.args):
            if isinstance(argument, ast.arg):
                add(argument.arg, Binding(_end(scope.args), UNKNOWN, scope))
    if isinstance(scope, COMPREHENSIONS):
        for generator in scope.generators:
            _bind_target(
                add,
                generator.target,
                generator.iter,
                (EACH_ELEMENT,),
                generator,
                _end(generator.iter),
                optional=True,
            )
        return bindings

    body = scope.body if isinstance(scope.body, list) else [scope.body]  # type: ignore[attr-defined]
    # (node, the statement that contains it)
    stack: List[Tuple[ast.AST, ast.AST]] = [(node, node) for node in reversed(body)]
    while stack:
        node, statement = stack.pop()
        if isinstance(node, DEFINITIONS):
            add(node.name, Binding(_end(node), VALUE, node, node))
            continue
        if isinstance(node, (ast.Lambda,) + COMPREHENSIONS):
            continue
        _bind_node(add, node, statement)
        stack.extend(
            (
                child,
                child
                if isinstance(child, (ast.stmt, ast.excepthandler))
                else statement,
            )
            for child in reversed(list(ast.iter_child_nodes(node)))
        )
    return bindings


def _bind_node(add: BindingAdder, node: ast.AST, statement: ast.AST) -> None:
    """
    Add the bindings one node makes, if any.

    Args:
        add: called with each name and its binding.
        node: any node of the scope.
        statement: the statement that contains the node.
    """
    if isinstance(node, ast.Assign):
        for target in node.targets:
            _bind_target(add, target, node.value, (), node, _end(node))
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        _bind_target(add, node.target, node.value, (), node, _end(node))
    elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
        # `x += y` is `x = x + y`, where the right `x` is the value before this statement.
        value = ast.BinOp(left=node.target, op=node.op, right=node.value)
        add(node.target.id, Binding(_end(node), VALUE, node, value))
    elif isinstance(node, (ast.For, ast.AsyncFor)):
        _bind_target(
            add,
            node.target,
            node.iter,
            (EACH_ELEMENT,),
            node,
            _end(node.iter),
            optional=True,
        )
    elif isinstance(node, ast.NamedExpr) and isinstance(node.target, ast.Name):
        add(node.target.id, Binding(_end(node), VALUE, statement, node.value))
    elif isinstance(node, ast.withitem) and node.optional_vars is not None:
        _bind_unknown(add, node.optional_vars, statement, _end(node.optional_vars))
    elif isinstance(node, ast.ExceptHandler) and node.name:
        add(node.name, Binding(_end(node), UNKNOWN, node))
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        for alias in node.names:
            name = (alias.asname or alias.name).split(".")[0]
            add(name, Binding(_end(node), UNKNOWN, node))


def _bind_target(
    add: BindingAdder,
    target: ast.AST,
    value: ast.AST,
    path: Tuple[int, ...],
    statement: ast.AST,
    end: Tuple[int, int],
    optional: bool = False,
) -> None:
    """
    Bind the names in an assignment target. In `a, (b, c) = value`, `c` gets the path (1, 1).
    In a target with `*rest`, the names before it get their position, and `*rest` and the
    names after it are UNKNOWN (the same as astroid).

    Args:
        add: called with each name and its binding.
        target: the target expression.
        value: the assigned expression.
        path: the unpacking path so far.
        statement: the statement that makes the binding.
        end: the position after which the binding is visible.
        optional: True for a loop variable.
    """
    if isinstance(target, ast.Name):
        add(target.id, Binding(end, VALUE, statement, value, path, optional))
    elif isinstance(target, (ast.Tuple, ast.List)):
        known = True
        for index, element in enumerate(target.elts):
            known = known and not isinstance(element, ast.Starred)
            if known:
                _bind_target(
                    add, element, value, path + (index,), statement, end, optional
                )
            else:
                _bind_unknown(add, element, statement, end, optional)
    else:
        _bind_unknown(add, target, statement, end, optional)


def _bind_unknown(
    add: BindingAdder,
    target: ast.AST,
    statement: ast.AST,
    end: Tuple[int, int],
    optional: bool = False,
) -> None:
    """
    Bind every assigned name in a target as UNKNOWN. Names that are only read (like `d` in
    `d[key] = 1`) are not bound.

    Args:
        add: called with each name and its binding.
        target: the target expression.
        statement: the statement that makes the binding.
        end: the position after which the binding is visible.
        optional: True for a loop variable.
    """
    for node in ast.walk(target):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            add(node.id, Binding(end, UNKNOWN, statement, optional=optional))


def _global_names(function: ast.AST) -> Set[str]:
    """
    Args:
        function: a function or lambda node.

    Returns:
        The names the function declares `global`.
    """
    return {
        name
        for node in _own_nodes(function)
        if isinstance(node, ast.Global)
        for name in node.names
    }


def _own_nodes(function: ast.AST) -> Iterator[ast.AST]:
    """
    The nodes in a function body, not inside nested functions, lambdas or classes.

    Args:
        function: a function or lambda node.
    """
    body = function.body if isinstance(function.body, list) else [function.body]  # type: ignore[attr-defined]
    stack: List[ast.AST] = list(body)
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.Lambda,) + DEFINITIONS):
            stack.extend(ast.iter_child_nodes(node))


def _end(node: ast.AST) -> Tuple[int, int]:
    """
    Args:
        node: any node.

    Returns:
        (line, column) where the node ends, (0, 0) for nodes without a position.
    """
    return (
        getattr(node, "end_lineno", 0) or 0,
        getattr(node, "end_col_offset", 0) or 0,
    )


def _implicit_argument(
    scope: ast.AST, owner: Optional[ast.AST]
) -> Optional[Tuple[str, Any]]:
    """
    Args:
        scope: a scope node.
        owner: its parent node.

    Returns:
        (name, value) of the first argument of a method: an Instance of the class, or the
        class for a classmethod. None for a staticmethod, a method without arguments, or
        anything that is not a method.
    """
    if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)) or not isinstance(
        owner, ast.ClassDef
    ):
        return None
    decorators = {_base_name(decorator) for decorator in scope.decorator_list}
    arguments = scope.args.posonlyargs + scope.args.args
    if "staticmethod" in decorators or not arguments:
        return None
    value: Any = owner if "classmethod" in decorators else Instance(owner)
    return arguments[0].arg, value


def _instance_assignments(cls: ast.ClassDef, name: str) -> List[Any]:
    """
    The values assigned to `self.<name>` in the methods of a class (not its bases).

    Args:
        cls: the class.
        name: the attribute name.

    Returns:
        The assigned expressions, with UNINFERABLE for an assignment that is not a plain
        `self.<name> = value` (e.g. unpacking or `+=`).
    """
    values: List[Any] = []
    for method in cls.body:
        first = _implicit_argument(method, cls)
        if first is None or not isinstance(first[1], Instance):
            continue
        for node in _own_nodes(method):
            targets: Sequence[ast.AST] = []
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif (
                isinstance(node, (ast.AnnAssign, ast.AugAssign))
                and getattr(node, "value", None) is not None
            ):
                targets = [node.target]
            for target in targets:
                for attribute in ast.walk(target):
                    if not (
                        isinstance(attribute, ast.Attribute)
                        and attribute.attr == name
                        and isinstance(attribute.value, ast.Name)
                        and attribute.value.id == first[0]
                    ):
                        continue
                    plain = target is attribute and isinstance(
                        node, (ast.Assign, ast.AnnAssign)
                    )
                    values.append(node.value if plain else UNINFERABLE)  # type: ignore[attr-defined]
    return values


def _is_property(node: Any) -> bool:
    """
    Args:
        node: any value.

    Returns:
        True for a function decorated with `@property`.
    """
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
        _base_name(decorator) == "property" for decorator in node.decorator_list
    )


def _base_name(node: ast.AST) -> str:
    """
    Args:
        node: a base class or decorator expression.

    Returns:
        The last name in it: "Enum" for `enum.Enum`, "property" for `property`. Empty for
        anything else.
    """
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _different_branches(node: ast.AST, first: ast.AST, second: ast.AST) -> bool:
    """
    Whether two children of an `if` or `try` are in branches that never both run.

    Args:
        node: the common parent.
        first: the child of `node` towards the first statement.
        second: the child of `node` towards the second statement.
    """
    first_field, second_field = _field_of(node, first), _field_of(node, second)
    if isinstance(node, ast.If):
        return "test" not in (first_field, second_field) and first_field != second_field
    if isinstance(node, TRY_STATEMENTS):
        if first_field == second_field == "handlers":
            return first is not second
        return {first_field, second_field} == {"handlers", "orelse"}
    return False


def _field_of(node: ast.AST, child: ast.AST) -> Optional[str]:
    """
    Args:
        node: a node.
        child: one of its children.

    Returns:
        The name of the field of `node` that holds `child`, e.g. "body" or "orelse".
    """
    for name, value in ast.iter_fields(node):
        if value is child or (
            isinstance(value, list) and any(item is child for item in value)
        ):
            return name
    return None


def _combinations(parts: Sequence[List[Any]]) -> Optional[List[Tuple[Any, ...]]]:
    """
    Args:
        parts: the possible values of each part.

    Returns:
        Every combination of one value from each part, or None when there are more than
        MAX_COMBINATIONS.
    """
    count = 1
    for part in parts:
        count *= len(part)
    if count > MAX_COMBINATIONS:
        return None
    return list(product(*parts))


def _apply(function: Callable[..., Any], *values: Any) -> Any:
    """
    Args:
        function: the operation.
        values: its operands.

    Returns:
        The result, or UNINFERABLE when an operand is UNINFERABLE or the operation fails.
    """
    if any(value is UNINFERABLE for value in values):
        return UNINFERABLE
    try:
        return function(*values)
    except Exception:
        return UNINFERABLE
