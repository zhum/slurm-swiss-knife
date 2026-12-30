"""pyproject says python ^3.9: `X | None` in annotations fails at import there."""

import ast
import pathlib

SRC = pathlib.Path(__file__).parent.parent / "src"


def test_no_union_operator_in_annotations():
    bad = []
    for f in SRC.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(), feature_version=(3, 9))):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                anns = [
                    a.annotation
                    for a in n.args.posonlyargs + n.args.args + n.args.kwonlyargs
                ] + [n.returns]
            elif isinstance(n, ast.AnnAssign):
                anns = [n.annotation]
            else:
                continue
            for a in filter(None, anns):
                if any(
                    isinstance(x, ast.BinOp) and isinstance(x.op, ast.BitOr)
                    for x in ast.walk(a)
                ):
                    bad.append(f"{f.name}:{n.lineno}")
    assert not bad, bad
