import ast
import importlib
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
TARGET_FILES = ["database.py", "geokadastr_bot.py"]


def collect_local_modules(root: Path) -> set[str]:
    """Loyihadagi lokal .py fayllar va paketlar nomlarini yig'adi."""
    local_names = set()
    for py_file in root.glob("*.py"):
        local_names.add(py_file.stem)
    for item in root.iterdir():
        if item.is_dir() and (item / "__init__.py").exists():
            local_names.add(item.name)
    return local_names


def extract_imported_top_modules(py_path: Path) -> list[str]:
    """Fayldagi barcha import qilingan yuqori darajadagi modullarni ajratadi."""
    source = py_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_path))
    modules: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            # Nisbiy importlarni (level > 0) alohida tekshirish mumkin
            if node.level == 0 and node.module:
                modules.append(node.module.split(".")[0])
    return modules


def check_from_imports_against_local(py_path: Path, local_modules: set[str]) -> list[str]:
    """Lokal modullardan `from mod import attr` qilingan nomlar haqiqatdan borligini tekshiradi."""
    errors: list[str] = []
    source = py_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_path))

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            top_mod = node.module.split(".")[0]
            if top_mod in local_modules:
                try:
                    mod_obj = importlib.import_module(node.module)
                except Exception as exc:
                    errors.append(f"{py_path.name}: '{node.module}' import qilinmadi -> {exc}")
                    continue

                for alias in node.names:
                    attr_name = alias.name
                    if attr_name != "*" and not hasattr(mod_obj, attr_name):
                        errors.append(
                            f"{py_path.name}: '{node.module}' modulida '{attr_name}' topilmadi"
                        )
    return errors


def main() -> int:
    if str(ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(ROOT_DIR))

    # Import paytida tashqi servislarga haqiqiy ulanish urinishlarini kamaytirish uchun dummy env
    os.environ.setdefault("BOT_TOKEN", "123456789:TEST_TOKEN_FOR_IMPORT_CHECK")
    os.environ.setdefault("WEBHOOK_URL", "https://example.com/webhook")

    local_modules = collect_local_modules(ROOT_DIR)
    all_errors: list[str] = []
    checked_top_modules: set[str] = set()

    print(f"Loyiha katalogi: {ROOT_DIR}")
    print(f"Python versiyasi: {sys.version.split()[0]}")
    print("-" * 50)

    for filename in TARGET_FILES:
        file_path = ROOT_DIR / filename
        if not file_path.exists():
            all_errors.append(f"Fayl topilmadi: {filename}")
            continue

        try:
            top_mods = extract_imported_top_modules(file_path)
        except SyntaxError as exc:
            all_errors.append(f"{filename}: Sintaksis xatosi -> {exc}")
            continue

        for mod_name in top_mods:
            if mod_name in checked_top_modules:
                continue
            checked_top_modules.add(mod_name)
            try:
                importlib.import_module(mod_name)
                print(f"[OK] {mod_name}")
            except Exception as exc:
                all_errors.append(f"{filename} -> '{mod_name}' import xatosi: {exc}")
                print(f"[ERR] {mod_name} ({exc})")

        attr_errors = check_from_imports_against_local(file_path, local_modules)
        all_errors.extend(attr_errors)

    print("-" * 50)
    if all_errors:
        print("XATOLAR TOPILDI:")
        for err in all_errors:
            print(f"  - {err}")
        return 1

    print("Barcha import tekshiruvlari muvaffaqiyatli o'tdi!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
