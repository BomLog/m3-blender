# -*- coding: utf-8 -*-
"""Dump the structure of an .m3 file without Blender.

    python tools/inspect_m3.py <file.m3> [--sections] [--regions] [--bones]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import load_core  # noqa: E402

core = load_core()
document = core.document
vertexfmt = core.vertexfmt

def text_of(section):
    """A CHAR run holds one NUL-terminated string."""
    if section is None:
        return ''
    return ''.join(chr(c) for c in section if c != 0)


def inspect(path, show_sections=False, show_regions=False, show_bones=False,
            show_materials=False):
    doc = document.M3Document.load(str(path))
    model = doc.model

    print(f'file            {path}')
    print(f'container       MD{doc.md_version}')
    print(f'index entries   {len(doc)}')
    print(f'model name      {text_of(doc[model.model_name])!r}')
    print(f'model version   {model.desc.version}')
    print(f'file size       {Path(path).stat().st_size}')

    flags = model.vertex_flags
    stride = vertexfmt.vertex_stride(flags)
    vertex_bytes = len(doc[model.vertices])
    vertex_count = vertex_bytes // stride if stride else 0

    divisions = doc[model.divisions]
    faces = doc[divisions[0].faces] if len(divisions) else []
    regions = doc[divisions[0].regions] if len(divisions) else []
    batches = doc[divisions[0].batches] if len(divisions) else []

    print()
    print(f'vertex flags    0x{flags:08X}')
    print(f'vertex stride   {stride}')
    print(f'vertices        {vertex_count}  ({vertex_bytes} bytes)')
    print(f'triangles       {len(faces) // 3}  ({len(faces)} indices)')
    print(f'divisions       {len(divisions)}')
    print(f'regions         {len(regions)}')
    print(f'batches         {len(batches)}')
    print(f'bones           {len(doc[model.bones])}')
    print(f'bone lookups    {len(doc[model.bone_lookup])}')
    print(f'sequences       {len(doc[model.sequences])}')
    print(f'material refs   {len(doc[model.material_references])}')

    if show_regions and len(regions):
        print()
        print('region  first_vert  verts  first_face  faces  first_lookup  lookups  weights')
        for ii, region in enumerate(regions):
            print(f'{ii:>6}  {region.first_vertex_index:>10}  {region.vertex_count:>5}  '
                  f'{region.first_face_index:>10}  {region.face_count:>5}  '
                  f'{region.first_bone_lookup_index:>12}  '
                  f'{region.bone_lookup_count:>7}  '
                  f'{region.vertex_lookups_used:>7}')

    if show_bones:
        print()
        print('bone  parent  name')
        for ii, bone in enumerate(doc[model.bones]):
            print(f'{ii:>4}  {bone.parent:>6}  {text_of(doc[bone.name])}')

    if show_materials:
        print()
        for record in core.materials.read_materials(doc):
            print(f'材料 {record["index"]}: {record["name"]!r} 类型 {record["type"]} '
                  f'混合 {record["blend_mode"]} 双面 {record["two_sided"]} '
                  f'无光照 {record["unshaded"]} AlphaTest {record["alpha_test_threshold"]}')
            for slot, layer in record['layers'].items():
                if layer['constant']:
                    color = tuple(round(channel, 2) for channel in layer['color'])
                    print(f'    {slot:<6} 常量 {color}')
                else:
                    print(f'    {slot:<6} {layer["path"]}')

    if show_sections:
        print()
        print('idx  tag   count  version  bytes')
        for ii, section in enumerate(doc):
            name = section.desc.history.name
            print(f'{ii:>3}  {name:<4}  {len(section):>6}  {section.desc.version:>7}  '
                  f'{len(section) * section.desc.size:>6}')


def main():
    parser = argparse.ArgumentParser(description='Inspect a StarCraft 2 .m3 file')
    parser.add_argument('path', help='path to a .m3 or .m3a file')
    parser.add_argument('--sections', action='store_true', help='print every index entry')
    parser.add_argument('--regions', action='store_true', help='print the region table')
    parser.add_argument('--bones', action='store_true', help='print the bone hierarchy')
    parser.add_argument('--materials', action='store_true', help='print the material graph')
    args = parser.parse_args()

    inspect(args.path, args.sections, args.regions, args.bones, args.materials)


if __name__ == '__main__':
    main()
