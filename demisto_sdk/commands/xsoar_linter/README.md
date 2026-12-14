## xsoar-lint

### Overview
Run the xsoar lint on the given paths.

xsoar-lint checks the Python code of integrations and scripts for XSOAR coding conventions. Errors (`E`) fail the run. Warnings (`W`) are only reported.

### What it checks
The rules depend on the support level in the pack. Each level also runs the rules of the levels above it in the table.

| Support level | Rules |
|---|---|
| All (base, community, developer, preview) | `E9002` print, `E9003` sleep over 10 seconds, `E9004` exit, `E9005` quit, `E9006` CommonServerPython import that is not `*`, `E9007` `CommandResults(indicators=...)`, `E9010` yml command not implemented, `E9011` `test-module` not implemented, `E9012` `demisto.log`, `W9013` `http:` URL |
| partner | `W9010` no try/except in `main`, `W9011` `return_error` used more than once, `W9012` no `return_error` in `main` |
| certified partner | `E9001` `sys.exit` with an error code, `W9005` no `main`, `W9008` `demisto.results`, `W9009` `return_outputs`, `W9016` `demisto.params()` outside `main`, `W9017` `demisto.args()` outside `main` |
| xsoar | `W9014` argument without a type annotation, `W9018` `main` does not raise `NotImplementedError`, `W9019` direct access to the args/params dict |

A file that cannot be parsed is reported as `E0001`.

### How it works
1. For each file, it loads the integration or script and reads its settings: the support level, the command names, whether it is a script, whether it is long-running, and the Python version of its Docker image.
2. It parses the `.py` file with Python's `ast` module. The code is never run or imported.
3. It reads the disable comments (see below).
4. It walks the syntax tree once. The checkers for the support level report findings.
5. It prints each finding as `path:line:col: CODE obj: message` and exits with 1 if any error was found. On GitHub Actions, errors are also shown as annotations.

Files are linted in parallel. Only the Python standard library is used (no pylint).

### Options
The python files to run on.

**Examples**
1. `demisto-sdk xsoar-lint Packs/Some_Pack/Integrations/Some_Integration/Some_Integration.py`

2. `demisto-sdk xsoar-lint Packs/Some_Pack/Integrations/Some_Integration/Some_Integration.py Packs/Some_Pack2/Integrations/Some_Integration2/Some_Integration2.py`

### Disable comments
To turn off a rule, add a comment with the `xsoar-lint` prefix. A rule can be named by its code (`E9002`) or its name (`print-exists`).

```python
print("debug")  # xsoar-lint: disable=print-exists

# xsoar-lint: disable-next=E9002
print("debug")
```

- `disable=<rules>`: at the end of a code line, applies to that line, or to the whole block if the line opens one (for example `def`). On its own line, applies until the end of the block it is in, or until `enable=<rules>`.
- `disable-next=<rules>`: applies to the next line only.
- `skip-file`: ignores the whole file. The file must still parse.
- `skip-parse-file`: skips the file before it is parsed, and logs it. Use it only for files that use Python syntax newer than the Python demisto-sdk runs on, which would otherwise fail with `E0001`. It must be on its own line.

Existing `# pylint:` disable comments are still read, the same as `# xsoar-lint:`. There are minor differences from how pylint applied them in some uncommon cases, such as where a comment is placed or how it is written.

### Code structure
| File | Role |
|---|---|
| `xsoar_linter.py` | Entry point: runs the files in parallel, prints the findings and the summary. |
| `checkers/runner.py` | Lints one file: parse, read disable comments, run the checkers. |
| `checkers/registry.py` | Which checkers run for each support level. |
| `checkers/checker.py` | The `Checker` base class, and the single walk that sends each node to the checkers. |
| `checkers/context.py` | Per-file state shared by the checkers, and `report()`. |
| `checkers/models.py` | `Rule`, `Finding`, `LintSettings`, `LintResult`. |
| `checkers/pragmas.py` | Disable comments. |
| `checkers/name_resolver.py` | Finds the string value of a variable used as a command name, for `E9010`/`E9011`. |
| `checkers/base_checker.py`, `partner_checker.py`, `certified_partner_checker.py`, `xsoar_checker.py` | The rules, one checker per support level. |

To add a rule: add a `Rule` to the `RULES` list of the checker for its support level, and report it from a `visit_<NodeType>` method (for example `visit_Call`) with `self.report(code, node)`.
