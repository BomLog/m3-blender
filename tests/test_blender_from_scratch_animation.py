# -*- coding: utf-8 -*-
"""Animation on a model that never was an .m3."""

import math
import os
import tempfile
import unittest

import bpy
from mathutils import Euler

from blender_support import setup

from sc2_m3.blender import animations
from sc2_m3.core import animations as core_animations
from sc2_m3.core.document import M3Document


def clear_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)


class TestFromScratchAnimation(unittest.TestCase):

    def setUp(self):
        setup()
        clear_scene()

    def test_a_blender_action_becomes_a_clip(self):
        bpy.context.scene.render.fps = 30
        bpy.context.scene.render.fps_base = 1.0
        bpy.ops.mesh.primitive_cube_add(size=2.0)
        cube = bpy.context.active_object
        cube.data.uv_layers.new(name='uv0')

        bpy.ops.object.armature_add()
        armature = bpy.context.active_object
        armature.name = 'Rig'
        bpy.ops.object.mode_set(mode='EDIT')
        main = armature.data.edit_bones[0]
        main.name = 'Main'
        child = armature.data.edit_bones.new('BoneSpine01')
        child.head = (0.0, 0.0, 1.0)
        child.tail = (0.0, 0.0, 2.0)
        child.parent = main
        bpy.ops.object.mode_set(mode='OBJECT')

        cube.parent = armature
        group = cube.vertex_groups.new(name='Main')
        group.add([vertex.index for vertex in cube.data.vertices], 1.0, 'REPLACE')
        modifier = cube.modifiers.new('Armature', 'ARMATURE')
        modifier.object = armature

        action = bpy.data.actions.new('Spin')
        armature.animation_data_create()
        armature.animation_data.action = action
        bone = armature.pose.bones['BoneSpine01']
        bone.rotation_mode = 'QUATERNION'
        for frame, angle in ((1, 0.0), (30, math.radians(90))):
            bpy.context.scene.frame_set(frame)
            bone.rotation_quaternion = Euler((0.0, 0.0, angle),
                                             'XYZ').to_quaternion()
            bone.keyframe_insert('rotation_quaternion', frame=frame)
        bpy.context.scene.frame_set(1)

        folder = tempfile.mkdtemp(prefix='sc2m3_anim_')
        out = os.path.join(folder, 'animated.m3')
        bpy.context.view_layer.objects.active = armature
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        self.assertEqual(bpy.ops.sc2_m3.convert_to_m3(filepath=out),
                         {'FINISHED'})

        doc = M3Document.load(out)
        clips = core_animations.read_clips(doc)
        self.assertEqual([clip.name for clip in clips], ['Spin'],
                         'Blender 动作应当变成一个片段')
        self.assertEqual(clips[0].start_ms, 33)
        self.assertEqual(clips[0].end_ms, 1000)
        self.assertEqual(len(clips[0].tracks), 1, '旋转应当有一条轨道')
        track = next(iter(clips[0].tracks.values()))
        self.assertEqual(track.kind, 'sd4q')
        self.assertGreater(len(track.frames), 20, '轨道应当是逐帧采样')

        clear_scene()
        getattr(bpy.ops.sc2_m3, 'import')(filepath=out)
        armature = next(obj for obj in bpy.data.objects
                        if obj.type == 'ARMATURE')
        imported = next(action for action in bpy.data.actions
                        if action.get(animations.CLIP_PROP) == 'Spin')
        animations.assign_action(armature, imported)
        bpy.context.scene.frame_set(15)
        quaternion = armature.pose.bones['BoneSpine01'].matrix_basis.to_quaternion()
        angle = math.degrees(2 * math.acos(min(1.0, abs(quaternion.w))))
        self.assertGreater(angle, 20.0, f'第 15 帧应当已经转了一定角度，实际 {angle:.1f}')
        self.assertLess(angle, 70.0)


if __name__ == '__main__':
    unittest.main()
