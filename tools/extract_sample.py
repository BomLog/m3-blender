# -*- coding: utf-8 -*-
"""Pull sample models out of the local StarCraft II install for testing.

    python tools/extract_sample.py Marine.m3 Zealot.m3
    python tools/extract_sample.py Marine.m3 --textures
    python tools/extract_sample.py --asset "Assets\\Units\\Terran\\Marine\\Marine.m3"

Uses the add-on's built-in CascLib wrapper (`addons/sc2_m3/core/casc.py`), with
an optional fallback to an external `casc_reader` directory via `--viewer`.
Extracted files are Blizzard game assets: they land in `tests/data/` which is
git-ignored, so they remain strictly local and must never be committed.
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "tests" / "data"

# short name -> asset path inside the CASC
KNOWN = {
    "Marine.m3": r"Assets\Units\Terran\Marine\Marine.m3",
    "Zealot.m3": r"Assets\Units\Protoss\Zealot\Zealot.m3",
    "Zergling.m3": r"Assets\Units\Zerg\Zergling\Zergling.m3",
    "Marine_RequiredAnims.m3a": r"Assets\Units\Terran\Marine\Marine_RequiredAnims.m3a",
}


def _collect_texture_paths(core, model_bytes):
    doc = core.document.M3Document.load_bytes(model_bytes)
    return sorted({
        layer['path']
        for record in core.materials.read_materials(doc)
        for layer in record['layers'].values()
        if layer['path']
    })


def _extract_with_builtin_casc(core, requests, out_dir, game_dir, casc_dll, with_textures):
    casc_mod = core.casc
    dll = casc_mod.locate_dll(casc_dll)
    game = casc_mod.locate_game(game_dir)
    with casc_mod.CascStorage(game, dll) as storage:
        for name, asset in requests:
            hit = storage.find(asset)
            if not hit:
                print(f"未找到：{asset}")
                continue
            data = storage.read(hit)
            if not data:
                print(f"读取失败：{hit}")
                continue
            target = out_dir / name
            target.write_bytes(data)
            print(f"{target}  ({len(data)} bytes)  <- {hit}")
            if with_textures:
                paths = _collect_texture_paths(core, data)
                if not paths:
                    print(f"  {name}: 没有贴图依赖")
                    continue
                for relative in paths:
                    tex_hit = storage.find(relative)
                    if not tex_hit:
                        print(f"  贴图缺失：{relative}")
                        continue
                    tex_bytes = storage.read(tex_hit)
                    if not tex_bytes:
                        print(f"  贴图读取失败：{relative}")
                        continue
                    tex_target = out_dir / relative.replace("\\", "/")
                    tex_target.parent.mkdir(parents=True, exist_ok=True)
                    tex_target.write_bytes(tex_bytes)
                    print(f"  + {relative}")
    return 0


def _extract_with_viewer(core, viewer_dir, requests, out_dir, game_dir, with_textures):
    viewer = Path(viewer_dir)
    if not (viewer / "casc_reader.py").exists():
        print(f"找不到 casc_reader.py：{viewer}")
        return 1
    sys.path.insert(0, str(viewer))
    from casc_reader import Casc, find_game_dir  # noqa: E402

    resolved_game = game_dir or find_game_dir()
    if not resolved_game:
        print("没有检测到星际争霸 2 安装目录")
        return 1
    casc = Casc()
    try:
        casc.open(resolved_game)
        casc.build_index()
        for name, asset in requests:
            hits = casc.resolve(asset)
            if not hits:
                print(f"未找到：{asset}")
                continue
            data = casc.read(hits[0])
            target = out_dir / name
            target.write_bytes(data)
            print(f"{target}  ({len(data)} bytes)  <- {hits[0]}")
            if with_textures:
                paths = _collect_texture_paths(core, data)
                if not paths:
                    print(f"  {name}: 没有贴图依赖")
                    continue
                for relative in paths:
                    tex_hits = casc.resolve(relative)
                    if not tex_hits:
                        print(f"  贴图缺失：{relative}")
                        continue
                    tex_target = out_dir / relative.replace("\\", "/")
                    tex_target.parent.mkdir(parents=True, exist_ok=True)
                    tex_target.write_bytes(casc.read(tex_hits[0]))
                    print(f"  + {relative}")
    finally:
        casc.close()
    return 0


def main():
    parser = argparse.ArgumentParser(description="Extract SC2 sample models for local testing")
    parser.add_argument("names", nargs="*", help="names from the known list, or use --asset")
    parser.add_argument("--asset", action="append", default=[],
                        help=r"explicit asset path, e.g. Assets\Units\...\Foo.m3")
    parser.add_argument("--game-dir", default=os.environ.get("SC2M3_GAME_DIR", ""),
                        help="StarCraft II installation directory (or set SC2M3_GAME_DIR)")
    parser.add_argument("--casc-dll", default=os.environ.get("SC2M3_CASCLIB", ""),
                        help="path to CascLib shared library (or set SC2M3_CASCLIB)")
    parser.add_argument("--viewer", default=os.environ.get("SC2M3_VIEWER_PATH", ""),
                        help="optional fallback directory containing casc_reader.py")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--textures", action="store_true",
                        help="also extract every texture the models reference")
    args = parser.parse_args()

    requests = []
    for name in args.names:
        if name not in KNOWN:
            print(f"未知名称 {name}，可选：{', '.join(KNOWN)}")
            return 1
        requests.append((name, KNOWN[name]))
    for asset in args.asset:
        requests.append((Path(asset).name, asset))

    if not requests:
        print("没有指定要提取的模型")
        return 1

    sys.path.insert(0, str(ROOT / "tools"))
    from _bootstrap import load_core  # noqa: E402
    core = load_core()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        return _extract_with_builtin_casc(
            core, requests, out_dir, args.game_dir, args.casc_dll, args.textures
        )
    except core.casc.CascError as error:
        if args.viewer:
            return _extract_with_viewer(
                core, args.viewer, requests, out_dir, args.game_dir, args.textures
            )
        print(f"CASC 提取失败：{error}")
        print("提示：请通过 --casc-dll（或环境变量 SC2M3_CASCLIB）指定 CascLib 动态库，")
        print("      并通过 --game-dir（或环境变量 SC2M3_GAME_DIR）指定星际争霸 2 安装目录。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
