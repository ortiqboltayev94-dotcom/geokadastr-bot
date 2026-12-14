import ast
from pathlib import Path

ROOT = Path(__file__).parent

# database.py da aniqlangan nomlar (funksiya, klass, o'zgaruvchi)
db_tree = ast.parse((ROOT / "database.py").read_text(encoding="utf-8"))
defined = set()
for node in db_tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        defined.add(node.name)
    elif isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name):
                defined.add(t.id)
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        for a in node.names:
            defined.add((a.asname or a.name).split(".")[0])

# Boshqa fayllar database dan nimalarni import qiladi
missing = {}
for path in ROOT.rglob("*.py"):
    if path.name in ("database.py", "check_imports.py") or "venv" in path.parts:
        continue
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as e:
        print(f"Sintaksis xato: {path}: {e}")
        continue
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "database":
            for a in node.names:
                if a.name != "*" and a.name not in defined:
                    missing.setdefault(a.name, []).append(f"{path.name}:{node.lineno}")

if missing:
    print("database.py da YETISHMAYOTGAN nomlar:")
    for name, where in sorted(missing.items()):
        print(f"  {name}  <- {', '.join(where)}")
else:
    print("Hammasi joyida.")
