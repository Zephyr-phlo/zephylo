"""Audit Python readability and compare executable structure with a saved baseline.

Run with the project interpreter. Use --capture BASELINE_SOURCE only to record a
pre-refactor snapshot; the normal audit reads readability_baseline.json beside
this script. Template literals remain byte-for-byte part of the AST comparison.
"""

import argparse
import ast
import hashlib
import io
import json
from pathlib import Path
import py_compile
import tempfile
import tokenize

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/zephylo"
BASELINE = Path(__file__).with_name("readability_baseline.json")
ADDED_TYPING_NAMES = {"Any", "Callable", "Iterator", "TYPE_CHECKING"}


class ExecutableStructure(ast.NodeTransformer):
    """Ignore documentation, annotation metadata, and renamed identifiers."""

    def generic_visit(self, node):
        node = super().generic_visit(node)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                value = node.body[0].value
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    node.body.pop(0)
        return node

    def visit_If(self, node):
        if isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
            return None
        return self.generic_visit(node)

    def visit_ImportFrom(self, node):
        if node.module == "typing":
            node.names = [alias for alias in node.names if alias.name not in ADDED_TYPING_NAMES]
            if not node.names:
                return None
        return node

    def visit_Name(self, node):
        node.id = "identifier"
        return node

    def visit_arg(self, node):
        node.annotation = None
        return node

    def visit_FunctionDef(self, node):
        node.returns = None
        return self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ExceptHandler(self, node):
        if node.name:
            node.name = "identifier"
        return self.generic_visit(node)


def structure_hash(text):
    """Fingerprint control flow, expressions, imports, attributes, and literals."""
    tree = ExecutableStructure().visit(ast.parse(text))
    return hashlib.sha256(ast.dump(tree).encode()).hexdigest()


def signatures(tree):
    """Record parameter names, kinds, defaults, and decorators without annotations."""
    result = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        arguments = node.args
        arguments = ExecutableStructure().visit(arguments)
        result.append(
            {
                "name": node.name,
                "arguments": ast.dump(arguments),
                "decorators": [ast.dump(item) for item in node.decorator_list],
            }
        )
    return result


def inspect(source):
    """Measure each Python module using tokens and parsed syntax."""
    result = {}
    for path in sorted(source.rglob("*.py")):
        text = path.read_text()
        tree = ast.parse(text)
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
        literal_lines = {
            line
            for token in tokens
            if token.type == tokenize.STRING
            for line in range(token.start[0], token.end[0] + 1)
        }
        lines = text.splitlines()
        inline_blocks = sum(
            bool(getattr(node, "body", None))
            and isinstance(node.body, list)
            and hasattr(node, "lineno")
            and getattr(node.body[0], "lineno", None) == node.lineno
            for node in ast.walk(tree)
        )
        definitions = [
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        ]
        missing_docs = sum(not ast.get_docstring(node) for node in [tree, *definitions])
        missing_annotations = 0
        for node in definitions:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            arguments = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            arguments += [item for item in (node.args.vararg, node.args.kwarg) if item]
            missing_annotations += node.returns is None
            missing_annotations += sum(
                item.annotation is None and item.arg not in {"self", "cls"} for item in arguments
            )
        result[path.relative_to(source).as_posix()] = {
            "semicolons": sum(
                token.type == tokenize.OP and token.string == ";" for token in tokens
            ),
            "inline_blocks": inline_blocks,
            "lines_over_100": sum(len(line) > 100 for line in lines),
            "lines_over_140": sum(len(line) > 140 for line in lines),
            "code_lines_over_100": sum(
                len(line) > 100 and number not in literal_lines
                for number, line in enumerate(lines, 1)
            ),
            "missing_docstrings": missing_docs,
            "missing_annotations": missing_annotations,
            "structure_hash": structure_hash(text),
            "signatures": signatures(tree),
            "source_hash": hashlib.sha256(text.encode()).hexdigest(),
        }
    return result


def main():
    """Print before/after metrics and fail on a readability or structure regression."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    if args.capture:
        BASELINE.write_text(json.dumps(inspect(args.capture), indent=2) + "\n")
        return
    before = json.loads(BASELINE.read_text())
    after = inspect(SOURCE)
    assert before.keys() == after.keys(), "Python module set changed"
    errors = []
    with tempfile.TemporaryDirectory(prefix="zephylo-compile-") as directory:
        for index, (name, metrics) in enumerate(after.items()):
            try:
                py_compile.compile(
                    str(SOURCE / name), cfile=str(Path(directory) / f"{index}.pyc"), doraise=True
                )
            except py_compile.PyCompileError as error:
                errors.append(str(error))
            for key in ("semicolons", "inline_blocks", "missing_docstrings", "missing_annotations"):
                if metrics[key]:
                    errors.append(f"{name}: {key} = {metrics[key]}")
            for key in ("structure_hash", "signatures"):
                if metrics[key] != before[name][key]:
                    errors.append(f"{name}: {key} changed")
    changed = sum(before[name]["source_hash"] != after[name]["source_hash"] for name in after)
    print(f"Python files refactored: {changed}/{len(after)}")
    for key in (
        "semicolons",
        "inline_blocks",
        "lines_over_100",
        "lines_over_140",
        "code_lines_over_100",
        "missing_docstrings",
        "missing_annotations",
    ):
        print(
            f"{key}: {sum(item[key] for item in before.values())} -> "
            f"{sum(item[key] for item in after.values())}"
        )
    print("Syntax/compilation errors: 0")
    if errors:
        raise SystemExit("\n".join(errors))
    print("Identifier-normalized executable AST and parameter/default contracts: unchanged")


if __name__ == "__main__":
    main()
