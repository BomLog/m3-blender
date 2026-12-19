# -*- coding: utf-8 -*-
"""Install the add-on into the local Blender user add-ons directory.

    python tools/install_addon.py            # copy
    python tools/install_addon.py --link     # symlink / directory junction (edit in place)
    python tools/install_addon.py --list     # show detected Blender versions
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "addons" / "sc2_m3"
ADDON_NAME = "sc2_m3"


def blender_config_roots():
    roots_to_check = []
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            roots_to_check.append(Path(appdata) / "Blender Foundation" / "Blender")
    elif sys.platform == "darwin":
        roots_to_check.append(
            Path.home() / "Library" / "Application Support" / "Blender"
        )
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else (Path.home() / ".config")
        roots_to_check.append(base / "blender")

    detected = []
    for base in roots_to_check:
        if base.exists():
            detected.extend(entry for entry in base.iterdir() if entry.is_dir())

    def _ver_key(entry):
        parts = []
        for token in entry.name.split("."):
            parts.append((0, int(token)) if token.isdigit() else (1, token))
        return parts

    return sorted(detected, key=_ver_key, reverse=True)


def addons_dir(config_root):
    return config_root / "scripts" / "addons"


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    if hasattr(path, "is_junction"):
        return path.is_junction()
    return False


def install(config_root, link=False):
    target = addons_dir(config_root) / ADDON_NAME
    addons_dir(config_root).mkdir(parents=True, exist_ok=True)

    if target.exists() or target.is_symlink():
        if _is_link(target):
            target.unlink()
        else:
            shutil.rmtree(target)

    if link:
        if sys.platform == "win32":
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(target), str(PACKAGE)],
                check=True,
                capture_output=True,
            )
        else:
            os.symlink(PACKAGE, target, target_is_directory=True)
    else:
        shutil.copytree(
            PACKAGE,
            target,
            ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", "*.pyo", ".DS_Store", "Thumbs.db"
            ),
        )

    print(f"installed -> {target}")
    print("在 Blender 里：编辑 > 偏好设置 > 插件，搜索 “SC2 M3” 并勾选。")


def main():
    parser = argparse.ArgumentParser(description="Install the SC2 M3 add-on")
    parser.add_argument("--link", action="store_true",
                        help="symlink/junction instead of copying")
    parser.add_argument("--list", action="store_true", help="list detected versions")
    parser.add_argument("--version", help="target a specific Blender version, e.g. 5.2")
    args = parser.parse_args()

    roots = blender_config_roots()
    if not roots:
        print("没有找到本机 Blender 用户配置目录")
        return 1

    if args.list:
        for root in roots:
            target = addons_dir(root) / ADDON_NAME
            exists = target.exists() or target.is_symlink()
            print(f"{root.name}: {'installed' if exists else '-'}  ({target})")
        return 0

    if args.version:
        matches = [root for root in roots if root.name == args.version]
        if not matches:
            print(f"没有找到 Blender {args.version}")
            return 1
        roots = matches

    for root in roots[:1]:
        install(root, link=args.link)
    return 0


if __name__ == "__main__":
    sys.exit(main())
