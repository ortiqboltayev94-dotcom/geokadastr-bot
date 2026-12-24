import ast
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parent
DATABASE_FILE = ROOT / "database.py"


def get_defined_names(tree: ast.AST) -> set[str]:
    names = set()

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)

        elif isinstance(node, ast.Assign):
            for target in node.targets:
                names.update(
                    name.id for name in ast.walk(target) if isinstance(name, ast.Name)
                )

        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)

        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])

    return names


if not DATABASE_FILE.exists():
    print(f"database.py topilmadi: {DATABASE_FILE}")
    raise SystemExit(1)

try:
    database_tree = ast.parse(
        DATABASE_FILE.read_text(encoding="utf-8"),
        filename=str(DATABASE_FILE),
    )
except SyntaxError as error:
    print(f"Sintaksis xato: {DATABASE_FILE}:{error.lineno}: {error.msg}")
    raise SystemExit(1)

defined = get_defined_names(database_tree)
missing: dict[str, list[str]] = defaultdict(list)

for path in ROOT.rglob("*.py"):
    if path == DATABASE_FILE:
        continue
    if "venv" in path.parts or ".venv" in path.parts:
        continue
    if "__pycache__" in path.parts:
        continue

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError as error:
        print(f"Sintaksis xato: {path}:{error.lineno}: {error.msg}")
        raise SystemExit(1)
    except UnicodeDecodeError as error:
        print(f"O'qish xatosi: {path}: {error}")
        raise SystemExit(1)

    relative_path = path.relative_to(ROOT)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue

        if node.module not in ("database", "database.py"):
            continue

        for alias in node.names:
            if alias.name == "*":
                continue
            if alias.name not in defined:
                missing[alias.name].append(
                    f"{relative_path}:{node.lineno}"
                )

if missing:
    print("database.py da yetishmayotgan nomlar:")
    for name, locations in sorted(missing.items()):
        print(f"  {name}")
        for location in sorted(set(locations)):
            print(f"    <- {location}")
    raise SystemExit(1)

print("Hammasi joyida.")
