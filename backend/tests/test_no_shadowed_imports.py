"""A name imported inside a function is local to the whole function, so using it above that import fails with UnboundLocalError (a 500).
This is what broke the company Summary tab: `FS` was imported at the top of the module and again, further down, inside `build`."""
import ast
from pathlib import Path

SERVICES = Path(__file__).resolve().parents[1] / "app" / "services"


def test_no_function_uses_a_name_before_its_own_local_import():
    bad = []
    for path in sorted(SERVICES.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            imported = {}
            for node in ast.walk(fn):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    for alias in node.names:
                        name = alias.asname or alias.name.split(".")[0]
                        imported[name] = min(imported.get(name, node.lineno), node.lineno)
            for node in ast.walk(fn):
                if isinstance(node, ast.Name) and node.id in imported and node.lineno < imported[node.id]:
                    bad.append(f"{path.name}:{node.lineno} {fn.name} uses {node.id} before importing it at line {imported[node.id]}")
                    break
    assert not bad, "\n".join(bad)
