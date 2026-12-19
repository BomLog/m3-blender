# -*- coding: utf-8 -*-
"""Build and validate a distributable Blender add-on/extension ZIP archive.

    python tools/build_addon.py
    python tools/build_addon.py --out dist/sc2_m3-custom.zip
"""

import argparse
import ast
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = ROOT / "addons" / "sc2_m3"
ALLOWED_SUFFIXES = {".py", ".xml", ".toml", ".md", ".txt"}
FORBIDDEN_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db"}


def read_bl_info_version() -> str:
    init_py = PACKAGE_DIR / "__init__.py"
    tree = ast.parse(init_py.read_text(encoding="utf-8"), filename=str(init_py))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "bl_info":
                    info = ast.literal_eval(node.value)
                    return ".".join(str(part) for part in info["version"])
    raise RuntimeError("bl_info not found in addons/sc2_m3/__init__.py")


def read_manifest_version() -> str:
    manifest = PACKAGE_DIR / "blender_manifest.toml"
    if not manifest.is_file():
        raise RuntimeError("addons/sc2_m3/blender_manifest.toml is missing")
    for raw in manifest.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("version") and "=" in line:
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            return value
    raise RuntimeError("version field not found in blender_manifest.toml")


def collect_package_files():
    files = []
    for path in sorted(PACKAGE_DIR.rglob("*")):
        if any(part in FORBIDDEN_NAMES for part in path.parts):
            continue
        if path.is_dir():
            continue
        if path.suffix.lower() in {".pyc", ".pyo", ".m3", ".m3a", ".dds", ".dll"}:
            raise RuntimeError(f"Refusing to bundle binary/cache file: {path}")
        if path.suffix.lower() not in ALLOWED_SUFFIXES:
            raise RuntimeError(f"Unexpected file type in add-on directory: {path}")
        if path.suffix == ".py":
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        rel = path.relative_to(PACKAGE_DIR).as_posix()
        files.append((path, f"sc2_m3/{rel}"))
    return files


def build_zip(output_path: Path) -> tuple[int, str]:
    version = read_bl_info_version()
    manifest_version = read_manifest_version()
    if version != manifest_version:
        raise RuntimeError(
            f"Version mismatch: bl_info={version} vs blender_manifest.toml={manifest_version}"
        )

    entries = collect_package_files()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arcname in entries:
            zf.write(src, arcname)
        for legal_name in ("LICENSE", "NOTICE"):
            legal_file = ROOT / legal_name
            if legal_file.is_file():
                zf.write(legal_file, f"sc2_m3/{legal_name}")

    with zipfile.ZipFile(output_path, "r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            raise RuntimeError(f"Corrupted ZIP member: {bad_member}")
        names = zf.namelist()
        if not all(name.startswith("sc2_m3/") for name in names):
            raise RuntimeError("All ZIP entries must reside under top-level 'sc2_m3/'")
        total_members = len(names)

    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    return total_members, digest


def main():
    version = read_bl_info_version()
    parser = argparse.ArgumentParser(description="Build SC2 M3 Blender release ZIP")
    parser.add_argument(
        "--out",
        default=str(ROOT / "dist" / f"sc2_m3-{version}.zip"),
        help="output zip path",
    )
    args = parser.parse_args()
    out = Path(args.out)
    count, digest = build_zip(out)
    print(f"Built:   {out}")
    print(f"Version: {version}")
    print(f"Files:   {count}")
    print(f"SHA256:  {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
