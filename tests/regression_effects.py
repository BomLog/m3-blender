# -*- coding: utf-8 -*-
"""Random effect models regression: import, bake and report.

    python tests/regression_effects.py --count 20
    python tests/regression_effects.py --count 5 --seed 7 --keep

Pulls effect ``.m3`` files straight out of the local StarCraft II archive, runs
the importer and the particle bake in a background Blender session, and writes a
markdown report to ``docs/regression_effects.md``.  Files land in a temporary
folder unless ``--keep`` is passed.
"""

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIEWER = Path(os.environ.get("SC2M3_VIEWER_PATH", "")) if os.environ.get("SC2M3_VIEWER_PATH") else None
BLENDER = Path(os.environ.get("BLENDER_BIN") or shutil.which("blender") or "blender")

INNER = r'''
import bpy, json, os, sys, time, traceback

items = json.loads(os.environ["SC2M3_REGRESSION_FILES"])
results = []
for item in items:
    name = item["name"]
    path = item["path"]
    record = {"name": name, "import": False, "bake": False, "cards": 0,
              "frames": 0, "error": "", "seconds": 0.0}
    started = time.perf_counter()
    try:
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete()
        getattr(bpy.ops.sc2_m3, "import")(filepath=path)
        record["import"] = True

        arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
        if arm is None:
            raise RuntimeError("no armature")
        bpy.context.view_layer.objects.active = arm
        bpy.ops.sc2_m3.bake_particles(step=2)
        from sc2_m3.blender import particle_bake
        cards = [o for o in particle_bake.baked_objects(arm)
                 if not o.name.startswith("FX_Ribbon")]
        record["bake"] = True
        record["cards"] = len(cards)

        from sc2_m3.blender import particle_preview
        from sc2_m3.core import effects as core_effects
        doc = particle_preview.built_document(arm)
        if doc is not None:
            record["emitters"] = len(core_effects.read_particles(doc))
        if record["emitters"] and not cards:
            record["warn"] = "有粒子但没有烘出卡片"
        record["frames"] = int(bpy.context.scene.frame_end
                              - bpy.context.scene.frame_start) + 1
    except Exception as error:
        record["error"] = str(error)
    record["seconds"] = round(time.perf_counter() - started, 2)
    results.append(record)
    print("REG", json.dumps(record))

print("REGRESSION_JSON " + json.dumps(results))
'''


def archive_paths(count, seed):
    if VIEWER is None or not (VIEWER / "casc_reader.py").exists():
        raise RuntimeError("请先通过环境变量 SC2M3_VIEWER_PATH 指定包含 casc_reader.py 的目录")
    sys.path.insert(0, str(VIEWER))
    import casc_reader

    archive = casc_reader.Casc()
    archive.open(casc_reader.find_game_dir())
    archive.build_index()
    paths = [path for path in archive.list_paths(('.m3',))
             if 'effects' in path.lower()]
    random.Random(seed).shuffle(paths)
    return archive, paths[:count]


def extract(archive, path, folder):
    data = archive.read(path)
    if data is None:
        return None
    target = Path(folder) / (Path(path.replace('\\', '/')).stem + '.m3')
    target.write_bytes(data)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, default=20)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--keep', action='store_true')
    parser.add_argument('--out', default=str(ROOT / 'docs' / 'regression_effects.md'))
    args = parser.parse_args(argv)

    archive, paths = archive_paths(args.count, args.seed)
    folder = Path(tempfile.mkdtemp(prefix='sc2m3_regression_'))
    print('EXTRACTED to', folder)

    items = []
    for path in paths:
        target = extract(archive, path, folder)
        if target is not None:
            items.append({'name': target.name, 'path': str(target), 'source': path})
    print('MODELS', len(items))

    script = Path(folder) / 'run.py'
    script.write_text(INNER, encoding='utf-8')
    environment = dict(os.environ)
    environment['SC2M3_REGRESSION_FILES'] = json.dumps(items)

    completed = subprocess.run(
        [str(BLENDER), '--background', '--python', str(script)],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        env=environment)
    output = completed.stdout + completed.stderr

    results = []
    for line in output.splitlines():
        if line.startswith('REGRESSION_JSON '):
            results = json.loads(line[len('REGRESSION_JSON '):])

    import_ok = sum(1 for row in results if row['import'])
    bake_ok = sum(1 for row in results if row['bake'])
    lines = ['# 特效批量回归', '',
             f'- 模型数: {len(results)}',
             f'- 导入成功: {import_ok}',
             f'- 烘焙成功: {bake_ok}',
             f'- 随机种子: {args.seed}', '',
             '| 模型 | 导入 | 烘焙 | 发射器 | 卡片组 | 帧数 | 耗时(s) | 备注 |',
             '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in results:
        note = row.get('warn') or row['error'][:40]
        lines.append('| {} | {} | {} | {} | {} | {} | {} | {} |'.format(
            row['name'],
            'OK' if row['import'] else 'FAIL',
            'OK' if row['bake'] else 'FAIL',
            row.get('emitters', 0),
            row['cards'], row['frames'], row['seconds'], note))
    Path(args.out).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('REPORT', args.out)
    warnings = [row for row in results if row.get('warn')]
    print('SUMMARY import %d/%d bake %d/%d warnings %d'
          % (import_ok, len(results), bake_ok, len(results), len(warnings)))

    if not args.keep:
        for item in items:
            try:
                Path(item['path']).unlink()
            except OSError:
                pass
    return 0 if results and bake_ok == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
