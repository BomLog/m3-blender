# -*- coding: utf-8 -*-
"""Comprehensive Blender integration tests for Art Tools completion workstreams 1-5."""

import math
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

import bpy
from mathutils import Matrix, Vector

from blender_support import DATA, import_model, setup
import test_blender_trackset_authoring as base
from sc2_m3.blender import (
    animation_sets,
    animations,
    behaviour_rig,
    camera_target,
    dds_write,
    editor_preview,
    event_edit,
    export_settings,
    exporter,
    m3a_export,
    material_authoring,
    materials as blender_materials,
    native_nodes,
    nodes,
    parameter_animation,
    particle_authoring,
    particle_collisions,
    physics_authoring,
    scene_model,
    special_materials,
    spline_authoring,
    variants,
    volume_authoring,
)
from sc2_m3.core import (
    animations as core_animations,
    behaviors as core_behaviors,
    effects as core_effects,
    materials as core_materials,
    references as core_references,
    vertexfmt,
)
from sc2_m3.core.document import M3Document


def _save_tiny_png(path, rgba=(0.8, 0.3, 0.2, 0.7)):
    img = bpy.data.images.new(Path(path).stem, width=4, height=4, alpha=True)
    img.pixels[:] = list(rgba) * 16
    img.filepath_raw = str(path)
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)
    return str(path)


class TestSpecialMaterialsCompletion(unittest.TestCase):
    setUp = base.TestTracksetAuthoring.setUp
    fresh = base.TestTracksetAuthoring.fresh
    write = base.TestTracksetAuthoring.write

    def test_six_special_materials_roundtrip_and_modl_auto_upgrade(self):
        tex = str((DATA / 'Assets/Textures/marine_diffuse_blood.dds').resolve())

        # 1. Displacement (DIS_)
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        mat = special_materials.create_special(bpy.context, arm, mesh, 'displacement', {
            'priority': 3, 'strength_factor': 2.5, 'norm_path': tex, 'strength_path': tex, 'strength_channel': 4,
        })
        doc = self.write(arm)
        self.assertEqual(doc.model.desc.version, 23)
        recs = [r for r in core_materials.read_materials(doc) if r['type'] == 2]
        self.assertEqual(len(recs), 1)
        self.assertAlmostEqual(recs[0]['strength_factor'], 2.5, places=4)
        self.assertEqual(recs[0]['priority'], 3)
        self.assertEqual(recs[0]['layers']['strength']['channels'], 4)
        # Idempotent re-export
        doc2 = self.write(arm)
        self.assertEqual(len(doc2[doc2.model.materials_displacement]), 1)
        # Re-import roundtrip
        setup()
        arm = import_model(self.path)
        re_mat = scene_model.region_meshes(arm)[0].material_slots[0].material
        self.assertEqual(special_materials.kind_of(re_mat), 'displacement')
        self.assertAlmostEqual(special_materials.get_spec(re_mat)['strength_factor'], 2.5, places=4)

        # 2. Terrain (TER_)
        setup()
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        special_materials.create_special(bpy.context, arm, mesh, 'terrain', {
            'mask_path': tex, 'mask_channel': 3,
        })
        doc = self.write(arm)
        ter = next(r for r in core_materials.read_materials(doc) if r['type'] == 4)
        self.assertEqual(ter['layers']['terrain']['channels'], 3)
        setup()
        arm = import_model(self.path)
        re_mat = scene_model.region_meshes(arm)[0].material_slots[0].material
        self.assertEqual(special_materials.kind_of(re_mat), 'terrain')
        self.assertEqual(special_materials.get_spec(re_mat)['mask_channel'], 3)

        # 3. Volume (VOL_)
        setup()
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        special_materials.create_special(bpy.context, arm, mesh, 'volume', {
            'blend_mode': 1, 'falloff_type': 1, 'density': 3.25, 'alpha_threshold': 64,
            'cast_shadows': False, 'color_constant': True, 'color': [0.2, 0.4, 0.8, 1.0],
        })
        doc = self.write(arm)
        vol = next(r for r in core_materials.read_materials(doc) if r['type'] == 5)
        self.assertEqual(vol['volume_blend_mode'], 1)
        self.assertEqual(vol['volume_falloff_type'], 1)
        self.assertAlmostEqual(vol['density'], 3.25, places=4)
        self.assertEqual(vol['volume_alpha_threshold'], 64)
        self.assertFalse(bool(vol['volume_flags'] & 0x20))

        # 4. Volume Noise (VON_) -> auto upgrades MODL to v25
        setup()
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        special_materials.create_special(bpy.context, arm, mesh, 'volumenoise', {
            'density': 1.75, 'near_plane': 0.5, 'falloff': 2.5,
            'draw_before_transparency': True, 'noise_frequency': 1.2, 'noise_amplitude': 0.9,
            'scroll_rate': [0.1, 0.2, 0.3], 'scale': [2.0, 2.0, 2.0],
        })
        doc = self.write(arm)
        self.assertGreaterEqual(doc.model.desc.version, 25)
        von = next(r for r in core_materials.read_materials(doc) if r['type'] == 8)
        self.assertAlmostEqual(von['density'], 1.75, places=4)
        self.assertAlmostEqual(von['near_plane'], 0.5, places=4)
        self.assertAlmostEqual(von['falloff'], 2.5, places=4)
        self.assertTrue(von['draw_before_transparency'])
        self.assertAlmostEqual(von['scroll_rate'][2], 0.3, places=4)

        # 5. Splat Terrain Bake (STBM) -> auto upgrades MODL to v26
        setup()
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        special_materials.create_special(bpy.context, arm, mesh, 'splatterrainbake', {
            'diff_path': tex, 'norm_path': tex, 'spec_path': tex,
        })
        doc = self.write(arm)
        self.assertGreaterEqual(doc.model.desc.version, 26)
        stbm = next(r for r in core_materials.read_materials(doc) if r['type'] == 9)
        self.assertIn('marine_diffuse_blood.dds', stbm['layers']['diff']['path'])
        self.assertIn('marine_diffuse_blood.dds', stbm['layers']['norm']['path'])
        self.assertIn('marine_diffuse_blood.dds', stbm['layers']['spec']['path'])

        # 6. Composite (CMP_ + CMS_) with sub-materials
        setup()
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        sub_std = bpy.data.materials.new('CompSubStd')
        if sub_std.node_tree is None:
            sub_std.use_nodes = True
        sub_ter = special_materials.create_special(bpy.context, arm, None, 'terrain',
                                                   {'mask_constant': True}, assign=False, name='CompSubTer')
        sub_vol = special_materials.create_special(bpy.context, arm, None, 'volume', {}, assign=False, name='CompBadVol')
        # Volume is forbidden inside Composite
        with self.assertRaises(ValueError):
            special_materials.create_special(bpy.context, arm, mesh, 'composite', {
                'sections': [{'material': sub_vol.name, 'enabled': True, 'opacity': 1.0}],
            })
        comp = special_materials.create_special(bpy.context, arm, mesh, 'composite', {
            'priority': 2,
            'sections': [
                {'material': sub_std.name, 'enabled': True, 'opacity': 0.8},
                {'material': sub_ter.name, 'enabled': True, 'opacity': 0.5},
                {'material': sub_std.name, 'enabled': False, 'opacity': 0.2},
            ],
        })
        doc = self.write(arm)
        recs = core_materials.read_materials(doc)
        cmp_rec = next(r for r in recs if r['type'] == 3)
        self.assertEqual(cmp_rec['priority'], 2)
        self.assertEqual(len(cmp_rec['sections']), 2)
        self.assertAlmostEqual(cmp_rec['sections'][0]['alpha_factor'], 0.8, places=4)
        self.assertAlmostEqual(cmp_rec['sections'][1]['alpha_factor'], 0.5, places=4)
        # Re-import resolves Composite section material names
        setup()
        arm = import_model(self.path)
        re_comp = scene_model.region_meshes(arm)[0].material_slots[0].material
        self.assertEqual(special_materials.kind_of(re_comp), 'composite')
        secs = special_materials.get_spec(re_comp)['sections']
        self.assertEqual(len(secs), 2)
        self.assertTrue(all(s.get('material') for s in secs))

    def test_special_and_standard_material_parameter_animation(self):
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        # Animate VON_.density and VON_.scroll_rate
        mat = special_materials.create_special(bpy.context, arm, mesh, 'volumenoise', {'density': 1.0})
        action = arm.animation_data.action
        prop_d = parameter_animation.bind_material_property(arm, mat, 'density')
        prop_s = parameter_animation.bind_material_property(arm, mat, 'scroll_rate')
        for frame, dval, sval in ((0, 0.5, (0.0, 0.0, 0.0)), (15, 2.5, (1.0, 2.0, 3.0))):
            bpy.context.scene.frame_set(frame)
            arm[prop_d] = dval
            arm.keyframe_insert(f'["{prop_d}"]', frame=frame)
            arm[prop_s] = sval
            arm.keyframe_insert(f'["{prop_s}"]', frame=frame)
        doc = self.write(arm)
        von = doc[doc.model.materials_volumenoise][0]
        clips = core_animations.read_clips(doc)
        tracks = clips[0].tracks
        self.assertIn(von.density.header.id, tracks)
        self.assertIn(von.scroll_rate.header.id, tracks)
        self.assertAlmostEqual(tracks[von.density.header.id].values[-1], 2.5, places=3)


class TestStandardMaterialAndExportFloater(unittest.TestCase):
    setUp = base.TestTracksetAuthoring.setUp
    fresh = base.TestTracksetAuthoring.fresh
    write = base.TestTracksetAuthoring.write

    def test_standard_material_advanced_fields_and_vertex_rgba(self):
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        mat = bpy.data.materials.new('AdvStd')
        if mat.node_tree is None:
            mat.use_nodes = True
        mesh.data.materials.clear()
        mesh.data.materials.append(mat)
        mat[material_authoring.STANDARD_PROP] = {
            'depth_blend_falloff': 1.25,
            'blend_mode_emis2': 3,
            'blend_mode_layer': 1,
            'spec_mode': 1,
            'hdr_envi_const': 1.5,
            'hdr_envi_diff': 0.25,
            'hdr_envi_spec': 0.75,
            'parallax_height': 0.35,
            'export_vertex_rgba': True,
        }
        mat['sc2_m3_layer_diff'] = {
            'path': 'Assets/Textures/custom_vid.ogv',
            'uv_source': 8,
            'uv_triplanar_offset': [0.1, 0.2, 0.3],
            'uv_triplanar_scale': [2.0, 2.0, 2.0],
            'video_channel': 2,
            'video_frame_rate': 24,
            'video_frame_start': 1,
            'video_frame_end': 48,
            'video_mode': 1,
            'video_sync_timing': 1,
            'video_play': 1,
            'video_restart': 1,
            'fresnel_type': 1,
            'fresnel_yaw': 0.5,
            'fresnel_pitch': 0.25,
            'fresnel_translation': [0.1, 0.2, 0.3],
            'fresnel_invert_mask': [1.0, 0.0, 0.0],
        }
        doc = self.write(arm)
        self.assertTrue(bool(doc.model.vertex_flags & vertexfmt.FLAG_COLOR))
        mat_entry = doc[doc.model.materials_standard][-1]
        self.assertAlmostEqual(mat_entry.depth_blend_falloff, 1.25, places=4)
        self.assertTrue(bool(mat_entry.additional_flags & 0x1))
        self.assertEqual(mat_entry.blend_mode_emis2, 3)
        self.assertEqual(mat_entry.blend_mode_layer, 1)
        self.assertEqual(mat_entry.spec_mode, 1)
        self.assertAlmostEqual(mat_entry.parallax_height.default, 0.35, places=4)
        self.assertTrue(bool(mat_entry.rtt_channels_used & (1 << 2)))
        layer = doc[mat_entry.layer_diff][0]
        self.assertEqual(layer.video_channel, 2)
        self.assertEqual(layer.video_frame_rate, 24)
        self.assertEqual(layer.video_mode, 1)
        self.assertAlmostEqual(layer.uv_triplanar_scale.default.x, 2.0, places=4)

    def test_export_model_only_and_multi_m3a(self):
        arm = import_model(DATA / 'Marine.m3')
        folder = Path(self.folder.name)
        model_only = folder / 'marine_model_only.m3'
        exporter.export_model_only(bpy.context, arm, str(model_only))
        doc = M3Document.load(str(model_only))
        self.assertEqual(len(doc[doc.model.sequences]), 0)
        self.assertEqual(len(doc[doc.model.sequence_transformation_collections]), 0)
        self.assertGreater(len(doc[doc[doc.model.divisions][0].regions]), 0)

        multi_dir = folder / 'multi_m3a'
        paths = m3a_export.export_multi_m3a(bpy.context, arm, str(multi_dir), base_name='Marine')
        self.assertGreaterEqual(len(paths), 2)
        for p in paths:
            self.assertTrue(Path(p).is_file())
            adoc = M3Document.load(p)
            self.assertEqual(len(adoc[adoc.model.sequences]), 1)
            self.assertEqual(len(adoc[adoc.model.divisions]), 0)

    def test_subdivide_meshes_and_separate_meshes_merge(self):
        # Create a wide grid spanning 20m in X and 12m in Z
        setup()
        verts = []
        faces = []
        idx = 0
        for gx in range(4):
            for gz in range(2):
                x0, x1 = gx * 5.0, (gx + 1) * 5.0
                z0, z1 = gz * 6.0, (gz + 1) * 6.0
                verts.extend([(x0, 0.0, z0), (x1, 0.0, z0), (x1, 0.0, z1), (x0, 0.0, z1)])
                faces.append((idx, idx + 1, idx + 2, idx + 3))
                idx += 4
        mesh_data = bpy.data.meshes.new('WideTerrain')
        mesh_data.from_pydata(verts, [], faces)
        mesh_data.uv_layers.new(name='UVMap')
        obj = bpy.data.objects.new('WideTerrain', mesh_data)
        bpy.context.scene.collection.objects.link(obj)
        mat = bpy.data.materials.new('SharedMat')
        mesh_data.materials.append(mat)
        arm = scene_model.ensure_armature(bpy.context, [obj], name='TerrainRig')
        out = str(Path(self.folder.name) / 'subdiv.m3')
        scene_model.prepare_archive(arm, out, selected=[obj], export_animation=False)

        # XY subdivision (8m chunks across 20m -> 3 chunks)
        bpy.context.scene[export_settings.SUBDIVIDE_PROP] = True
        bpy.context.scene[export_settings.CHUNK_SIZE_PROP] = 8.0
        bpy.context.scene[export_settings.SUBDIVIDE_HEIGHT_PROP] = False
        doc_xy = exporter.build_document(bpy.context, arm)
        div_xy = doc_xy[doc_xy.model.divisions][0]
        self.assertGreater(len(doc_xy[div_xy.regions]), 1)
        self.assertEqual(len(doc_xy[div_xy.regions]), len(doc_xy[div_xy.batches]))
        self.assertEqual(len(doc_xy[div_xy.regions]), len(doc_xy[div_xy.msec]))

        # XYZ subdivision (also splits Z across 12m -> more chunks than XY)
        bpy.context.scene[export_settings.SUBDIVIDE_HEIGHT_PROP] = True
        doc_xyz = exporter.build_document(bpy.context, arm)
        div_xyz = doc_xyz[doc_xyz.model.divisions][0]
        self.assertGreater(len(doc_xyz[div_xyz.regions]), len(doc_xy[div_xy.regions]))

        # Separate Meshes=False merges two regions sharing the same material
        setup()
        objs = []
        mat = bpy.data.materials.new('MergedMat')
        for i in range(2):
            m = bpy.data.meshes.new(f'Part{i}')
            m.from_pydata([(i * 2.0, 0, 0), (i * 2.0 + 1, 0, 0), (i * 2.0, 1, 0)], [], [(0, 1, 2)])
            m.uv_layers.new(name='UVMap')
            m.materials.append(mat)
            o = bpy.data.objects.new(f'Part{i}', m)
            bpy.context.scene.collection.objects.link(o)
            objs.append(o)
        arm = scene_model.ensure_armature(bpy.context, objs, name='MergeRig')
        scene_model.prepare_archive(arm, out, selected=objs, export_animation=False)
        bpy.context.scene[export_settings.SUBDIVIDE_PROP] = False
        bpy.context.scene[export_settings.SEPARATE_MESHES_PROP] = False
        doc_merged = exporter.build_document(bpy.context, arm)
        div = doc_merged[doc_merged.model.divisions][0]
        self.assertEqual(len(doc_merged[div.regions]), 1)
        self.assertEqual(len(doc_merged[div.batches]), 1)

    def test_dds_cache_mopaq_and_standalone_commit(self):
        arm = self.fresh()
        mesh = scene_model.region_meshes(arm)[0]
        folder = Path(self.folder.name)
        png = _save_tiny_png(folder / 'albedo.png')
        mat = bpy.data.materials.new('CacheMat')
        if mat.node_tree is None:
            mat.use_nodes = True
        mat['sc2_m3_layer_diff'] = {'path': png, 'colorspace': 'sRGB'}
        mesh.data.materials.clear()
        mesh.data.materials.append(mat)

        # Use Mopaq Textures = False preserves local path
        scene = bpy.context.scene
        scene[dds_write.USE_MOPAQ_PROP] = False
        scene[dds_write.MAKE_DDS_PROP] = False
        doc_local = self.write(arm)
        diff_path = core_materials.read_materials(doc_local)[-1]['layers']['diff']['path']
        self.assertFalse(diff_path.startswith('Assets/Textures/'))
        self.assertIn('albedo.png', diff_path)

        # Cache DDS Files skips re-encoding when source PNG unchanged
        scene[dds_write.USE_MOPAQ_PROP] = True
        scene[dds_write.MAKE_DDS_PROP] = True
        scene[dds_write.CACHE_DDS_PROP] = True
        self.write(arm)
        dds_path = folder / 'albedo.dds'
        self.assertTrue(dds_path.is_file())
        mtime1 = dds_path.stat().st_mtime_ns
        # Second export hits cache and keeps existing DDS untouched
        self.write(arm)
        self.assertEqual(dds_path.stat().st_mtime_ns, mtime1)

        # Standalone commit forces Make DDS=True, Use Mopaq=True, Cache=False, Package=True and restores scene flags
        commit_dir = folder / 'commit_out'
        scene[export_settings.COMMIT_PROP] = str(commit_dir)
        scene[dds_write.MAKE_DDS_PROP] = False
        scene[dds_write.CACHE_DDS_PROP] = True
        scene[dds_write.USE_MOPAQ_PROP] = False
        scene[dds_write.PACKAGE_PROP] = False
        bpy.context.view_layer.objects.active = arm
        written = export_settings.commit_models(bpy.context, scope='CURRENT')
        self.assertEqual(len(written), 1)
        self.assertTrue(Path(written[0]).is_file())
        self.assertTrue((commit_dir / 'Assets' / 'Textures' / 'albedo.dds').is_file())
        # Original user scene settings restored
        self.assertFalse(bool(scene[dds_write.MAKE_DDS_PROP]))
        self.assertTrue(bool(scene[dds_write.CACHE_DDS_PROP]))
        self.assertFalse(bool(scene[dds_write.USE_MOPAQ_PROP]))
        self.assertFalse(bool(scene[dds_write.PACKAGE_PROP]))

    def test_preview_add_and_cliff_variants_naming(self):
        folder = Path(self.folder.name)
        arm1 = self.fresh()
        arm1.name = 'MarSaraCliff_ACAC_00'
        bpy.context.view_layer.objects.active = arm1
        first = editor_preview.prepare(bpy.context, scope='CURRENT', directory=str(folder / 'prev'))
        self.assertTrue(Path(first['cutscene']).is_file())

        # Create a second M3 model in the same scene for Preview Add and cliff variant filter
        m = bpy.data.meshes.new('SecondMesh')
        m.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        m.uv_layers.new(name='UVMap')
        o = bpy.data.objects.new('SecondMesh', m)
        bpy.context.scene.collection.objects.link(o)
        arm2 = scene_model.ensure_armature(bpy.context, [o], name='MarSaraCliff_01')
        scene_model.prepare_archive(arm2, str(folder / 'second.m3'), selected=[o], export_animation=False)
        bpy.context.view_layer.objects.active = arm2
        added = editor_preview.prepare_add(bpy.context, scope='CURRENT', directory=str(folder / 'prev'))
        tree = ET.parse(added['cutscene'])
        models_in_cutscene = tree.findall('.//CCutsceneNodeActor')
        self.assertGreaterEqual(len(models_in_cutscene), 2)

        # Export variants with validate_naming=True exports both valid names and skips invalid name
        m3 = bpy.data.meshes.new('BadMesh')
        m3.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        m3.uv_layers.new(name='UVMap')
        o3 = bpy.data.objects.new('BadMesh', m3)
        bpy.context.scene.collection.objects.link(o3)
        arm_bad = scene_model.ensure_armature(bpy.context, [o3], name='UnrelatedModel')
        scene_model.prepare_archive(arm_bad, str(folder / 'bad.m3'), selected=[o3], export_animation=False)

        vdir = folder / 'cliff_out'
        written = variants.export_variants(bpy.context, str(vdir), base='MarSaraCliff', validate_naming=True)
        out_names = {Path(p).name for p, _sz in written}
        self.assertEqual(out_names, {'MarSaraCliff_ACAC_00.m3', 'MarSaraCliff_01.m3'})


class TestAnimPropsBehaviorsAndNodesCompletion(unittest.TestCase):
    setUp = base.TestTracksetAuthoring.setUp
    fresh = base.TestTracksetAuthoring.fresh
    write = base.TestTracksetAuthoring.write

    def test_anim_sets_goto_zero_clip_step_flag_and_default_priority(self):
        arm = self.fresh()
        bpy.context.view_layer.objects.active = arm
        # Create an Attack clip via parameter_clip and verify §50 default STC_.priority == 9
        self.assertEqual(bpy.ops.sc2_m3.parameter_clip(name='Attack', start=0, end=15), {'FINISHED'})
        doc = self.write(arm)
        stcs = doc[doc.model.sequence_transformation_collections]
        attack_stc = next(s for s in stcs if doc[s.name].content_to_string().startswith('Attack'))
        self.assertEqual(attack_stc.priority, 9)

        # Go to time zero
        bpy.context.scene.frame_set(25)
        self.assertEqual(bpy.ops.sc2_m3.goto_time_zero(), {'FINISHED'})
        self.assertEqual(bpy.context.scene.frame_current, 0)

        # Animation set one-click operations execute cleanly
        self.assertEqual(bpy.ops.sc2_m3.animation_set(operation='SORT'), {'FINISHED'})
        self.assertTrue(bool(arm.get(animation_sets.SORT)))
        self.assertEqual(bpy.ops.sc2_m3.animation_set(operation='TIMELINE'), {'FINISHED'})
        self.assertEqual(bpy.ops.sc2_m3.clip_step(direction=1), {'FINISHED'})
        self.assertEqual(bpy.ops.sc2_m3.clip_flag(bit=1), {'FINISHED'})

    def test_turret_presets_axis_helpers_and_joint_alignment(self):
        arm = self.fresh()
        bpy.context.view_layer.objects.active = arm
        bones = [b.name for b in arm.data.bones]
        self.assertGreaterEqual(len(bones), 2)
        b0, b1 = bones[0], bones[1]

        # Test all 5 turret axis helpers + yaw_enabled=False
        target = bpy.data.objects.new('AimTargetTest', None)
        target.location = (0.0, 5.0, 1.0)
        bpy.context.scene.collection.objects.link(target)
        for mode in ('ALIGN_LOCAL', 'ALIGN_WORLD', 'POINT_AT', 'FLIP_FORWARD', 'FLIP_UP'):
            mat16 = behaviour_rig.orient_part_matrix(arm, b0, mode, target_obj=target)
            self.assertEqual(len(mat16), 16)
        preset = dict(behaviour_rig.TURRET_PRESETS['DefaultEyes'])
        preset['yaw_enabled'] = False
        preset['forward'] = behaviour_rig.orient_part_matrix(arm, b0, 'ALIGN_WORLD')
        behaviour_rig.set_part(arm, 'EyeHead', b0, preset)

        # Select behavior bones operator
        self.assertEqual(bpy.ops.sc2_m3.select_behavior_bones(behavior='EyeHead'), {'FINISHED'})

        # Physics bodies + joint with shape_collision_value, break_threshold, and all 7 align_joint ops
        nodes.add(bpy.context, arm, 'physics', b0)
        nodes.add(bpy.context, arm, 'physics', b1)
        joint = nodes.add(bpy.context, arm, 'joint', b0, values={
            'bone1': 0, 'bone2': 1, 'shape_collision_value': 1, 'break_threshold': 42.5,
        })
        physics_authoring.bind_joint(joint, b0, b1)
        for act in ('RESET_AXIS', 'ALIGN_POS_BONE1', 'ALIGN_POS_BONE2',
                    'ALIGN_ROT_BONE1', 'ALIGN_ROT_BONE2', 'ROTATE_FWD_90', 'ROTATE_UP_90'):
            physics_authoring.align_joint(joint, act)

        doc = self.write(arm)
        part = doc[doc.model.turret_parts][0]
        self.assertAlmostEqual(part.yaw_weight, 0.0, places=5)
        self.assertAlmostEqual(part.pitch_weight, 1.0, places=5)
        phyj = doc[doc.model.physics_joints][0]
        self.assertEqual(phyj.shape_collision_value, 1)
        self.assertAlmostEqual(phyj.break_threshold, 42.5, places=4)

    def test_particle_v24_spline_models_auto_max_and_object_collision(self):
        arm = self.fresh()
        b0 = arm.data.bones[0].name
        p = nodes.add(bpy.context, arm, 'particle', b0, values={
            'emit_rate': 25.0, 'lifespan': 2.0, 'emit_count': 10,
            'uv_ss_threshold': 0.25, 'uv_ss_tiling': (2.0, 3.0),
            'phase_shift': 0.5, 'rotation_flags': 0x4, 'distance_limit': 8.0,
        })
        # Auto max particles
        est = particle_authoring.auto_max_particles(p)
        self.assertGreaterEqual(est, 60)

        # Curve -> Spline emitter (SVC3)
        curve_data = bpy.data.curves.new('EmitPath', type='CURVE')
        curve_data.dimensions = '3D'
        sp = curve_data.splines.new('POLY')
        sp.points.add(2)
        sp.points[0].co = (0.0, 0.0, 0.0, 1.0)
        sp.points[1].co = (2.0, 1.0, 0.0, 1.0)
        sp.points[2].co = (4.0, 0.0, 2.0, 1.0)
        curve_obj = bpy.data.objects.new('EmitPath', curve_data)
        bpy.context.scene.collection.objects.link(curve_obj)
        particle_authoring.bind_spline(p, curve_obj)

        # Model particles (SCHR)
        particle_authoring.set_models(p, ['Assets/Effects/Debris01.m3', 'Assets/Effects/Debris02.m3'], swap_yz=True)

        doc = self.write(arm)
        par_sec = doc[doc.model.particle_systems]
        self.assertEqual(par_sec.desc.version, 24)
        par = par_sec[0]
        self.assertEqual(par.emit_shape, 6)
        self.assertGreaterEqual(par.emit_shape_spline.entries, 3)
        self.assertEqual(par.model_paths.entries, 2)
        self.assertTrue(bool(par.flags & 0x400000))
        self.assertTrue(bool(par.flags & 0x800000))
        self.assertAlmostEqual(par.uv_ss_tiling.default.x, 2.0, places=4)
        self.assertAlmostEqual(par.uv_ss_tiling.default.y, 3.0, places=4)
        self.assertEqual(par.rotation_flags, 4)

        # core/effects.read_particles exposes spline & model_paths
        recs = core_effects.read_particles(doc)
        self.assertGreaterEqual(len(recs[0]['emit_shape_spline']), 3)
        self.assertEqual(recs[0]['model_paths'], ['Assets/Effects/Debris01.m3', 'Assets/Effects/Debris02.m3'])

        # Object-only particle collision (flags == 4) enabled in particle_collisions.Surfaces
        col = bpy.data.collections.new('Colliders')
        bpy.context.scene.collection.children.link(col)
        cm = bpy.data.meshes.new('Wall')
        cm.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        co = bpy.data.objects.new('Wall', cm)
        col.objects.link(co)
        arm[particle_collisions.OBJECTS] = col.name
        surfaces = particle_collisions.Surfaces(arm)
        self.assertTrue(surfaces.enabled({'flags': 4, 'ribbon': False}))

    def test_ribbon_noise_shadowbox_spot_target_cam_cylinder_and_multikey_events(self):
        arm = self.fresh()
        b0 = arm.data.bones[0].name
        clip = arm.animation_data.action.get(animations.CLIP_PROP, 'Stand')

        # 1. Ordinary ribbon noise + overlay export
        rib = nodes.add(bpy.context, arm, 'ribbon', b0, values={
            'noise_amplitude': 0.6, 'noise_frequency': 2.0,
            'yaw_var_shape': 1, 'yaw_var_amplitude': 0.5, 'yaw_var_frequency': 3.0,
        })
        spline_authoring.set_settings(rib, {'noise_cohesion': 0.4, 'noise_edge': 0.25})

        # 2. ShadowBox wireframe mesh (excluded from candidate_meshes)
        sbox = nodes.add(bpy.context, arm, 'shadow_box', b0, values={'length': 6.0, 'width': 4.0, 'height': 2.0})
        self.assertEqual(sbox.type, 'MESH')
        self.assertEqual(sbox.display_type, 'WIRE')
        self.assertEqual(len(sbox.data.vertices), 8)
        self.assertNotIn(sbox, scene_model.candidate_meshes(arm))

        # 3. Spot Light & Target Camera
        spot = nodes.add_light(bpy.context, arm, b0, shape='SPOT', intensity=4.0)
        self.assertEqual(spot.data.type, 'SPOT')
        for action, slot in animations.model_actions(arm):
            for curve in scene_model._curves_of(action, slot):
                if curve.data_path.endswith('.scale'):
                    for point in curve.keyframe_points:
                        point.co.y = 1.0
                        point.interpolation = 'LINEAR'
                    curve.update()
        cam_bone = arm.data.bones[1].name if len(arm.data.bones) > 1 else b0
        cam, cam_target = nodes.add_target_camera(bpy.context, arm, cam_bone, fov=55.0)
        self.assertIsNotNone(cam.constraints.get(camera_target.CONSTRAINT))
        self.assertIs(cam.constraints[camera_target.CONSTRAINT].target, cam_target)
        camera_target.bake(bpy.context, cam, clip, 0, 5)

        # 4. Cylinder volume + auto-numbering duplicate Vol_Target
        v1 = volume_authoring.add(bpy.context, arm, 'target', b0, shape=3, size=(1.5, 2.0, 1.0))
        v2 = volume_authoring.add(bpy.context, arm, 'target', b0, shape=1, size=(1.0, 1.0, 1.0))
        self.assertNotEqual(v1.name, v2.name)
        self.assertEqual(v1[volume_authoring.SHAPE], 3)

        # 5. Multi-key Event + type change + navigation
        ev = event_edit.add(bpy.context, arm, clip, 'Sound', b0, payload='Marine_Attack', time_ms=100)
        event_edit.add_key(ev, 400)
        event_edit.add_key(ev, 250)
        self.assertEqual(event_edit.times_of(ev), [100, 250, 400])
        self.assertEqual(event_edit.step_key(ev, 100, 1), 250)
        self.assertEqual(event_edit.step_key(ev, 250, -1), 100)
        event_edit.change_type(ev, 'FootPrintLeft')
        self.assertEqual(ev[event_edit.NAME_PROP], 'FootPrintLeft')

        doc = self.write(arm)
        rib_entry = doc[doc.model.ribbons][0]
        self.assertAlmostEqual(rib_entry.noise_amplitude, 0.6, places=4)
        self.assertAlmostEqual(rib_entry.noise_cohesion, 0.4, places=4)
        self.assertEqual(rib_entry.yaw_var_shape, 1)
        self.assertEqual(doc[doc.model.lights][0].shape, 2)
        self.assertEqual(len(doc[doc.model.cameras]), 1)
        self.assertEqual(doc[doc.model.attachment_volumes][0].shape, 3)
        self.assertEqual(len(doc[doc.model.attachment_volumes]), 2)
        # Verify multi-key sdev block
        stc = doc[doc.model.sequence_transformation_collections][0]
        sdev_frames = [list(doc[b.frames]) for b in doc[stc.sdev]]
        self.assertIn([100, 250, 400], sdev_frames)


if __name__ == '__main__':
    unittest.main()
