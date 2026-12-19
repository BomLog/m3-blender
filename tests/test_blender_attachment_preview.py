# -*- coding: utf-8 -*-
"""Viewport attachment preview: selection tracking, visibility, layout, and lifecycle."""

import os
import tempfile
import unittest
from types import SimpleNamespace

import bpy
from mathutils import Vector

from blender_support import import_model, sample, setup

from sc2_m3 import ui
from sc2_m3.blender import (animations, attachment_edit, attachment_preview,
                            attachments, volume_authoring)
from sc2_m3.core import attachments as core_attachments
from sc2_m3.core.document import M3Document


class TestAttachmentPreview(unittest.TestCase):

    def setUp(self):
        setup()

    def _import(self, name='Marine.m3'):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')
        return import_model(path)

    def test_register_and_unregister_lifecycle(self):
        self.assertTrue(attachment_preview.is_registered())
        ui.unregister()
        self.assertFalse(attachment_preview.is_registered())
        self.assertFalse(hasattr(bpy.types.Scene, attachment_preview.OVERLAY_PROP))
        ui.register()
        self.assertTrue(attachment_preview.is_registered())
        self.assertTrue(hasattr(bpy.types.Scene, attachment_preview.OVERLAY_PROP))
        self.assertTrue(bpy.context.scene.sc2_m3_show_attachment_overlay)

    def test_selecting_hidden_attachment_via_ui_reveals_and_reports_position(self):
        armature = self._import()
        points = attachments.attachment_objects(armature)
        target = next(p for p in points if p.name == 'Ref_Weapon')

        # Hide all attachments first to confirm selecting one still makes it visible.
        armature.sc2_m3_show_attachments = False
        self.assertTrue(target.hide_viewport)

        result = bpy.ops.sc2_m3.ui_select_object(object_name=target.name)
        self.assertEqual(result, {'FINISHED'})
        self.assertFalse(target.hide_viewport)
        self.assertEqual(bpy.context.active_object, target)
        self.assertTrue(target.select_get())

        samples = attachment_preview.selected_attachments(bpy.context)
        self.assertEqual(len(samples), 1)
        item = samples[0]
        self.assertEqual(item.name, 'Ref_Weapon')
        self.assertTrue(item.is_active)
        pose_bone = armature.pose.bones[target.parent_bone]
        world_head = armature.matrix_world @ pose_bone.head
        self.assertLess((item.position - world_head).length, 1e-4)

        title, subtitle = attachment_preview.format_label_lines(item)
        self.assertEqual(title, 'Ref_Weapon')
        self.assertIn(f'{item.position.x:.3f}', subtitle)
        self.assertIn(f'{item.position.z:.3f}', subtitle)

    def test_select_all_attachments_restores_hidden_and_places_active_last(self):
        armature = self._import()
        armature.sc2_m3_show_attachments = False
        bpy.context.view_layer.objects.active = armature

        result = bpy.ops.sc2_m3.select_attachments()
        self.assertEqual(result, {'FINISHED'})
        self.assertTrue(armature.sc2_m3_show_attachments)

        samples = attachment_preview.selected_attachments(bpy.context)
        self.assertEqual(len(samples), 9)
        self.assertTrue(samples[-1].is_active)
        self.assertFalse(any(item.is_active for item in samples[:-1]))
        self.assertFalse(any(obj.hide_viewport for obj in attachments.attachment_objects(armature)))

    def test_selected_attachment_position_tracks_animation_frames(self):
        armature = self._import()
        animations.assign_action(armature, bpy.data.actions['Walk'])
        target = next(p for p in attachments.attachment_objects(armature)
                      if p.name == 'Ref_Weapon')
        bpy.ops.sc2_m3.ui_select_object(object_name=target.name)

        bpy.context.scene.frame_set(0)
        bpy.context.view_layer.update()
        pos0 = attachment_preview.selected_attachments(bpy.context)[0].position.copy()

        bpy.context.scene.frame_set(10)
        bpy.context.view_layer.update()
        pos10 = attachment_preview.selected_attachments(bpy.context)[0].position.copy()

        self.assertGreater((pos10 - pos0).length, 0.02)
        pose_bone = armature.pose.bones[target.parent_bone]
        self.assertLess((pos10 - (armature.matrix_world @ pose_bone.head)).length, 1e-4)

    def test_pose_mode_bone_selection_resolves_bound_attachment(self):
        armature = self._import()
        bpy.ops.object.select_all(action='DESELECT')
        armature.select_set(True)
        bpy.context.view_layer.objects.active = armature

        # In OBJECT mode, selecting only the armature must not show attachment labels.
        self.assertEqual(attachment_preview.selected_attachments(bpy.context), [])

        bpy.ops.object.mode_set(mode='POSE')
        try:
            for pb in armature.pose.bones:
                pb.select = False
            weapon_bone = armature.pose.bones['Ref_Weapon']
            weapon_bone.select = True
            armature.data.bones.active = weapon_bone.bone

            samples = attachment_preview.selected_attachments(bpy.context)
            self.assertEqual([s.name for s in samples], ['Ref_Weapon'])
            self.assertTrue(samples[0].is_active)
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')

    def test_volume_attachment_formats_export_name(self):
        armature = self._import()
        vol = volume_authoring.add(bpy.context, armature, 'target', armature.data.bones[0].name,
                                   name='Vol_Target')
        bpy.ops.sc2_m3.ui_select_object(object_name=vol.name)
        samples = attachment_preview.selected_attachments(bpy.context)
        self.assertEqual(len(samples), 1)
        title, subtitle = attachment_preview.format_label_lines(samples[0])
        self.assertEqual(title, 'Vol_Target -> Ref_Target')
        self.assertIn(armature.data.bones[0].name, subtitle)

    def test_overlay_toggle_controls_enabled_state(self):
        self.assertTrue(attachment_preview.overlay_enabled(bpy.context))
        bpy.context.scene.sc2_m3_show_attachment_overlay = False
        self.assertFalse(attachment_preview.overlay_enabled(bpy.context))
        bpy.context.scene.sc2_m3_show_attachment_overlay = True
        self.assertTrue(attachment_preview.overlay_enabled(bpy.context))

    def test_layout_labels_avoids_overlap_and_stays_in_viewport(self):
        anchors = [(400.0, 300.0)] * 6
        sizes = [(160.0, 38.0)] * 6
        insets = (20.0, 12.0, 30.0, 64.0)
        rects = attachment_preview.layout_labels(anchors, sizes, 800, 600, ui_scale=1.0, insets=insets)
        self.assertEqual(len(rects), 6)
        for x0, y0, x1, y1 in rects:
            self.assertGreaterEqual(x0, 20.0 - 1e-6)
            self.assertGreaterEqual(y0, 12.0 - 1e-6)
            self.assertLessEqual(x1, 800.0 - 30.0 + 1e-6)
            self.assertLessEqual(y1, 600.0 - 64.0 + 1e-6)
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                self.assertFalse(attachment_preview._rects_overlap(rects[i], rects[j], pad=0.0),
                                 f'labels {i} and {j} overlap: {rects[i]} vs {rects[j]}')

    def test_label_deduplicates_case_insensitive_bone_name(self):
        armature = self._import()
        target = next(p for p in attachments.attachment_objects(armature)
                      if p.name == 'Ref_Hardpoint')
        bpy.ops.sc2_m3.ui_select_object(object_name=target.name)
        sample_item = attachment_preview.selected_attachments(bpy.context)[0]
        title, subtitle = attachment_preview.format_label_lines(sample_item)
        self.assertEqual(title, 'Ref_Hardpoint')
        self.assertNotIn('·', subtitle)

    def test_excluded_and_hidden_collection_is_restored_when_selecting(self):
        armature = self._import()
        target = next(p for p in attachments.attachment_objects(armature)
                      if p.name == 'Ref_Head')
        refs_col = bpy.data.collections.get(f'{armature.name}_refs')
        self.assertIsNotNone(refs_col)
        layer_col = bpy.context.view_layer.layer_collection.children.get(refs_col.name)
        self.assertIsNotNone(layer_col)

        refs_col.hide_viewport = True
        layer_col.hide_viewport = True
        layer_col.exclude = True
        bpy.context.view_layer.update()
        self.assertNotIn(target.name, bpy.context.view_layer.objects)

        result = bpy.ops.sc2_m3.ui_select_object(object_name=target.name)
        self.assertEqual(result, {'FINISHED'})
        self.assertFalse(layer_col.exclude)
        self.assertFalse(layer_col.hide_viewport)
        self.assertFalse(refs_col.hide_viewport)
        self.assertEqual(bpy.context.active_object, target)
        self.assertTrue(target.select_get())

    def test_show_attachments_toggle_also_unhides_refs_layer_collection(self):
        armature = self._import()
        refs_col = bpy.data.collections.get(f'{armature.name}_refs')
        layer_col = bpy.context.view_layer.layer_collection.children.get(refs_col.name)
        layer_col.hide_viewport = True
        bpy.context.view_layer.update()
        self.assertFalse(attachments.attachment_objects(armature)[0].visible_get())

        armature.sc2_m3_show_attachments = True
        bpy.context.view_layer.update()
        self.assertFalse(layer_col.hide_viewport)
        self.assertTrue(attachments.attachment_objects(armature)[0].visible_get())

    def test_transformed_armature_reports_both_world_and_local_positions(self):
        armature = self._import()
        target = next(p for p in attachments.attachment_objects(armature)
                      if p.name == 'Ref_Origin')
        bpy.ops.sc2_m3.ui_select_object(object_name=target.name)
        before = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertFalse(attachment_preview.has_local_offset(before))

        armature.location = (3.5, -2.0, 1.0)
        bpy.context.view_layer.update()
        after = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertTrue(attachment_preview.has_local_offset(after))
        self.assertAlmostEqual(after.position.x - after.local_position.x, 3.5, places=3)
        self.assertAlmostEqual(after.position.y - after.local_position.y, -2.0, places=3)
        self.assertAlmostEqual(after.position.z - after.local_position.z, 1.0, places=3)

        # Panel summary shows both world and local coordinates + focus button.
        labels = []
        ops = []

        class DummyLayout:
            def row(self, **kwargs): return self
            column = box = split = row
            def label(self, **kwargs): labels.append(kwargs.get('text', ''))
            def operator(self, name, **kwargs):
                ops.append((name, kwargs))
                return SimpleNamespace()
            def operator_menu_enum(self, name, prop, **kwargs):
                ops.append((name, kwargs))
            def prop(self, data, prop, **kwargs):
                data.path_resolve(prop)

        ui._draw_rig(DummyLayout(), bpy.context, armature)
        self.assertTrue(any('本地：(' in text for text in labels), labels)
        self.assertTrue(any(name == 'sc2_m3.ui_focus_object' for name, _ in ops))
        self.assertEqual(bpy.ops.sc2_m3.ui_focus_object(object_name=target.name), {'FINISHED'})

    def test_unbound_attachment_flags_missing_bone(self):
        armature = self._import()
        target = next(p for p in attachments.attachment_objects(armature)
                      if p.name == 'Ref_Center')
        target.parent_bone = ''
        target['sc2_m3_bone'] = ''
        bpy.ops.sc2_m3.ui_select_object(object_name=target.name)
        sample_item = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertTrue(sample_item.bone_missing)
        _title, subtitle = attachment_preview.format_label_lines(sample_item)
        self.assertIn('未绑定骨骼', subtitle)

    def test_narrow_viewport_falls_back_to_single_non_overlapping_column(self):
        anchors = [(150.0, 260.0), (155.0, 250.0), (148.0, 240.0), (152.0, 230.0)]
        sizes = [(170.0, 36.0)] * 4
        rects = attachment_preview.layout_labels(anchors, sizes, 320, 500, ui_scale=1.0,
                                                 insets=(10.0, 10.0, 10.0, 50.0))
        self.assertEqual(len(rects), 4)
        for x0, y0, x1, y1 in rects:
            self.assertGreaterEqual(x0, 10.0 - 1e-6)
            self.assertLessEqual(x1, 310.0 + 1e-6)
            self.assertGreaterEqual(y0, 10.0 - 1e-6)
            self.assertLessEqual(y1, 450.0 + 1e-6)
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                self.assertFalse(attachment_preview._rects_overlap(rects[i], rects[j], pad=0.0))

    def test_offscreen_direction_clamps_to_safe_viewport_edge(self):
        from mathutils import Matrix, Vector
        region = SimpleNamespace(width=800, height=600)
        # Identity view matrix: camera looks along -Z, +X is right, +Y is up.
        rv3d = SimpleNamespace(
            view_matrix=Matrix.Identity(4),
            perspective_matrix=Matrix.Identity(4),
        )
        # Point behind the camera on the right side (z > 0 in camera view space).
        orig_proj = attachment_preview.view3d_utils.location_3d_to_region_2d
        try:
            attachment_preview.view3d_utils.location_3d_to_region_2d = lambda r, rv, p: None
            arrow, rect = attachment_preview.offscreen_direction_and_edge(
                Vector((5.0, 0.5, 4.0)), region, rv3d, (16.0, 12.0, 20.0, 64.0), 140.0, 36.0)
            self.assertEqual(arrow, '▶')
            x0, y0, x1, y1 = rect
            self.assertGreaterEqual(x0, 16.0 - 1e-6)
            self.assertLessEqual(x1, 780.0 + 1e-6)
            self.assertGreaterEqual(y0, 12.0 - 1e-6)
            self.assertLessEqual(y1, 536.0 + 1e-6)
        finally:
            attachment_preview.view3d_utils.location_3d_to_region_2d = orig_proj

    def test_rig_panel_highlights_all_selected_attachments(self):
        armature = self._import()
        bpy.context.view_layer.objects.active = armature
        bpy.ops.sc2_m3.select_attachments()

        sel_calls = []

        class DummyLayout:
            def row(self, **kwargs): return self
            column = box = split = row
            def label(self, **kwargs): pass
            def operator(self, name, **kwargs):
                if name == 'sc2_m3.ui_select_object':
                    sel_calls.append(kwargs)
                return SimpleNamespace()
            def operator_menu_enum(self, name, prop, **kwargs): pass
            def prop(self, data, prop, **kwargs):
                data.path_resolve(prop)

        ui._draw_rig(DummyLayout(), bpy.context, armature)
        self.assertGreaterEqual(len(sel_calls), 6)
        self.assertTrue(all(call.get('depress') for call in sel_calls))
        self.assertEqual(sum(1 for call in sel_calls if call.get('icon') == 'RADIOBUT_ON'), 1)

    def test_rebind_operator_works_when_attachment_is_active_object(self):
        armature = self._import()
        target = next(p for p in attachments.attachment_objects(armature)
                      if p.name == 'Ref_Weapon')
        bpy.ops.sc2_m3.ui_select_object(object_name=target.name)
        # In OBJECT mode with an Empty active, context.active_bone is None.
        self.assertIsNone(bpy.context.active_bone)

        # Move empty away first to confirm rebind also clears residual offset.
        target.location = (1.5, 2.0, -0.5)
        bpy.context.view_layer.update()

        result = bpy.ops.sc2_m3.attachment_rebind(bone='BoneHead')
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(target.parent_bone, 'BoneHead')
        self.assertEqual(target['sc2_m3_bone'], 'BoneHead')

        sample_item = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertFalse(sample_item.is_drifted)
        head_world = armature.matrix_world @ armature.pose.bones['BoneHead'].head
        self.assertLess((sample_item.position - head_world).length, 1e-4)

    def test_add_at_cursor_creates_helper_bone_on_animated_frame_and_roundtrips(self):
        armature = self._import()
        animations.assign_action(armature, bpy.data.actions['Walk'])
        bpy.context.scene.frame_set(12)
        bpy.context.view_layer.update()

        cursor_pos = Vector((0.65, -0.45, 1.15))
        bpy.context.scene.cursor.location = cursor_pos
        bpy.context.view_layer.objects.active = armature

        result = bpy.ops.sc2_m3.attachment_add_at_cursor(
            name='Ref_Muzzle',
            parent_bone='BoneSpine01',
        )
        self.assertEqual(result, {'FINISHED'})

        created = bpy.context.active_object
        self.assertIsNotNone(created)
        self.assertEqual(created.name, 'Ref_Muzzle')
        self.assertTrue(created.select_get())
        self.assertIn(created.parent_bone, armature.data.bones)
        self.assertEqual(armature.data.bones[created.parent_bone].parent.name, 'BoneSpine01')

        # Even on an animated frame, the new attachment sits strictly on the cursor position.
        sample_item = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertFalse(sample_item.is_drifted)
        self.assertLess((sample_item.position - cursor_pos).length, 1e-3)

        # Export the native model and confirm the new bone & attachment round-trip cleanly.
        with tempfile.TemporaryDirectory(prefix='sc2m3_cursor_att_') as folder:
            out = os.path.join(folder, 'cursor_att.m3')
            bpy.ops.object.select_all(action='DESELECT')
            armature.select_set(True)
            bpy.context.view_layer.objects.active = armature
            self.assertEqual(bpy.ops.sc2_m3.export(filepath=out), {'FINISHED'})

            doc = M3Document.load(out)
            att_records = core_attachments.read_attachments(doc)
            self.assertIn('Ref_Muzzle', [r['name'] for r in att_records])

            # Reload into a clean scene and verify bone & animated pose round-trip.
            setup()
            reimported = import_model(out)
            re_att = next(p for p in attachments.attachment_objects(reimported)
                          if p.name == 'Ref_Muzzle')
            self.assertEqual(re_att.parent_bone, 'Ref_Muzzle')
            animations.assign_action(reimported, bpy.data.actions['Walk'])
            bpy.context.scene.frame_set(12)
            bpy.context.view_layer.update()
            bpy.ops.sc2_m3.ui_select_object(object_name=re_att.name)
            re_sample = attachment_preview.selected_attachments(bpy.context)[0]
            self.assertFalse(re_sample.is_drifted)
            self.assertLess((re_sample.position - cursor_pos).length, 1e-2)

    def test_drift_detection_snap_to_bone_and_bake_bone_workflow(self):
        armature = self._import()
        target = next(p for p in attachments.attachment_objects(armature)
                      if p.name == 'Ref_Weapon')
        bpy.ops.sc2_m3.ui_select_object(object_name=target.name)

        before = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertFalse(before.is_drifted)

        # Simulate user dragging the empty manually with G.
        target.location.x += 0.35
        target.location.z += 0.20
        bpy.context.view_layer.update()

        drifted = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertTrue(drifted.is_drifted)
        self.assertGreater(drifted.drift_distance, 0.3)
        self.assertIsNotNone(drifted.bone_position)
        _title, subtitle = attachment_preview.format_label_lines(drifted)
        self.assertIn('偏离', subtitle)

        # Rig panel surfaces drift warning and both repair operators.
        ops = []
        labels = []

        class DummyLayout:
            def row(self, **kwargs): return self
            column = box = split = row
            def label(self, **kwargs): labels.append(kwargs.get('text', ''))
            def operator(self, name, **kwargs):
                ops.append(name)
                return SimpleNamespace()
            def operator_menu_enum(self, name, prop, **kwargs): pass
            def prop(self, data, prop, **kwargs):
                data.path_resolve(prop)

        ui._draw_rig(DummyLayout(), bpy.context, armature)
        self.assertIn('sc2_m3.attachment_snap_to_bone', ops)
        self.assertIn('sc2_m3.attachment_bake_bone', ops)
        self.assertTrue(any('偏离骨骼' in text for text in labels), labels)

        # Repair path 1: snap back to original bone head.
        self.assertEqual(bpy.ops.sc2_m3.attachment_snap_to_bone(), {'FINISHED'})
        snapped = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertFalse(snapped.is_drifted)

        # Repair path 2: drag again and bake new helper bone at the dragged position.
        target.location.x += 0.25
        target.location.y -= 0.15
        bpy.context.view_layer.update()
        desired_world = attachment_preview.selected_attachments(bpy.context)[0].position.copy()
        old_bone = target.parent_bone

        self.assertEqual(bpy.ops.sc2_m3.attachment_bake_bone(), {'FINISHED'})
        baked = attachment_preview.selected_attachments(bpy.context)[0]
        self.assertFalse(baked.is_drifted)
        self.assertNotEqual(target.parent_bone, old_bone)
        self.assertEqual(armature.data.bones[target.parent_bone].parent.name, old_bone)
        self.assertLess((baked.position - desired_world).length, 1e-3)

    def test_add_at_cursor_handles_non_ascii_name_and_duplicate_numbering(self):
        armature = self._import()
        bpy.context.scene.cursor.location = Vector((0.2, 0.3, 0.8))
        bpy.context.view_layer.objects.active = armature

        # Non-ASCII attachment name gets a valid ASCII helper bone name.
        self.assertEqual(
            bpy.ops.sc2_m3.attachment_add_at_cursor(name='左翼尾焰', parent_bone='Main'),
            {'FINISHED'},
        )
        obj1 = bpy.context.active_object
        self.assertEqual(obj1.name, '左翼尾焰')
        self.assertTrue(obj1.parent_bone.isascii())

        # Duplicate name auto-numbers using SC2 spacing convention ("Ref_Weapon 01").
        bpy.context.view_layer.objects.active = armature
        self.assertEqual(
            bpy.ops.sc2_m3.attachment_add_at_cursor(name='Ref_Weapon', parent_bone='Main'),
            {'FINISHED'},
        )
        obj2 = bpy.context.active_object
        self.assertEqual(obj2.name, 'Ref_Weapon 01')

    def test_attachment_bone_color_picker_presets_and_object_mode_segments(self):
        armature = self._import()
        bpy.context.view_layer.objects.active = armature
        armature.select_set(True)

        # Default import keeps THEME03 and does not draw custom Object-mode override.
        self.assertFalse(armature.get(attachments.ATTACHMENT_BONE_COLOR_CUSTOM_PROP, False))
        self.assertEqual(attachment_preview.colored_attachment_bone_segments(bpy.context), [])

        # Picking a custom colour updates every attachment bone and enables Object-mode segments.
        armature.sc2_m3_attachment_bone_color = (0.95, 0.25, 0.75)
        self.assertTrue(armature.get(attachments.ATTACHMENT_BONE_COLOR_CUSTOM_PROP, False))
        att_bones = attachments.attachment_bones(armature)
        self.assertGreater(len(att_bones), 0)
        for bone in att_bones:
            self.assertEqual(bone.color.palette, 'CUSTOM')
            self.assertAlmostEqual(bone.color.custom.normal[0], 0.95, places=2)
            self.assertAlmostEqual(bone.color.custom.normal[1], 0.25, places=2)
            self.assertAlmostEqual(bone.color.custom.normal[2], 0.75, places=2)

        batches = attachment_preview.colored_attachment_bone_segments(bpy.context)
        self.assertEqual(len(batches), 1)
        _arm, rgba, segs = batches[0]
        self.assertAlmostEqual(rgba[0], 0.95, places=2)
        self.assertEqual(len(segs), len(att_bones))

        # Hiding the attachment bone collection suppresses custom Object-mode drawing.
        att_col = armature.data.collections.get(attachments.BONE_COLLECTION_ATTACHMENT)
        att_col.is_visible = False
        self.assertEqual(attachment_preview.colored_attachment_bone_segments(bpy.context), [])
        att_col.is_visible = True

        # In Pose mode, native bone.color draws instead of the Object-mode overlay.
        bpy.ops.object.mode_set(mode='POSE')
        try:
            self.assertEqual(attachment_preview.colored_attachment_bone_segments(bpy.context), [])
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')

        # Newly created cursor attachment bone inherits the chosen custom colour.
        bpy.context.scene.cursor.location = Vector((0.3, 0.2, 0.9))
        self.assertEqual(
            bpy.ops.sc2_m3.attachment_add_at_cursor(name='Ref_ColorNew', parent_bone='Main'),
            {'FINISHED'},
        )
        new_bone = armature.data.bones[bpy.context.active_object.parent_bone]
        self.assertEqual(new_bone.color.palette, 'CUSTOM')
        self.assertAlmostEqual(new_bone.color.custom.normal[0], 0.95, places=2)

        # Preset operator applies colour and DEFAULT resets back to THEME03.
        self.assertEqual(bpy.ops.sc2_m3.attachment_bone_color_preset(preset='CYAN'), {'FINISHED'})
        self.assertAlmostEqual(armature.sc2_m3_attachment_bone_color[2], 1.0, places=2)
        self.assertEqual(bpy.ops.sc2_m3.attachment_bone_color_preset(preset='DEFAULT'), {'FINISHED'})
        self.assertFalse(armature.get(attachments.ATTACHMENT_BONE_COLOR_CUSTOM_PROP, False))
        refreshed_bones = attachments.attachment_bones(armature)
        self.assertTrue(all(b.color.palette == attachments.COLOR_ATTACHMENT for b in refreshed_bones))
        self.assertEqual(attachment_preview.colored_attachment_bone_segments(bpy.context), [])

    def test_rig_panel_draws_selected_attachment_summary(self):
        armature = self._import()
        bpy.ops.sc2_m3.ui_select_object(object_name='Ref_Head')

        class DummyLayout:
            def __init__(self, items=None):
                self.items = items if items is not None else []
            def row(self, **kwargs): return DummyLayout(self.items)
            column = box = split = row
            def label(self, **kwargs): self.items.append(('label', kwargs.get('text', '')))
            def operator(self, name, **kwargs):
                self.items.append(('operator', name))
                return SimpleNamespace()
            def operator_menu_enum(self, name, prop, **kwargs):
                self.items.append(('operator', name))
            def prop(self, data, prop, **kwargs):
                data.path_resolve(prop)
                self.items.append(('prop', prop))

        layout = DummyLayout()
        ui._draw_rig(layout, bpy.context, armature)
        labels = [text for kind, text in layout.items if kind == 'label']
        props = [name for kind, name in layout.items if kind == 'prop']
        self.assertIn('sc2_m3_show_attachment_overlay', props)
        self.assertTrue(any('已选：Ref_Head' in text for text in labels), labels)
        self.assertTrue(any('位置：(' in text for text in labels), labels)


if __name__ == '__main__':
    unittest.main()
