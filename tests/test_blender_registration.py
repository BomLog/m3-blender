# -*- coding: utf-8 -*-
"""The addon registers everything it advertises."""

import unittest

import bpy

from blender_support import setup

EXPECTED_OPERATORS = (
    'import', 'export', 'export_m3a', 'export_variants', 'export_split',
    'export_options', 'live_update', 'bake_particles', 'make_editable',
    'delete_model', 'particle_preview', 'attachment_add', 'attachment_rebind',
    'attachment_remove', 'add_preset_bone', 'add_humanoid_rig',
    'add_attachment_preset', 'add_all_attachments', 'add_node', 'add_light',
    'add_camera', 'add_event', 'events_from_file', 'event_rename',
    'event_delete', 'event_combine', 'setup_turret', 'setup_lookat',
    'trackset_rename', 'trackset_concurrent', 'trackset_priority',
    'material_blend', 'material_flag', 'clip_step',
    'toggle_reduction', 'events_from_file', 'add_event', 'make_editable',
)

EXPECTED_CLASSES = (
    'SC2M3_PT_sidebar', 'SC2M3_PT_model', 'SC2M3_UL_clips',
    'SC2M3_PT_overview', 'SC2M3_PT_animation', 'SC2M3_PT_materials',
    'SC2M3_PT_rig', 'SC2M3_PT_nodes_panel', 'SC2M3_PT_effects',
    'SC2M3_PT_export',
)


class TestRegistration(unittest.TestCase):

    def setUp(self):
        setup()

    def test_operators_are_registered(self):
        missing = []
        for name in EXPECTED_OPERATORS:
            try:
                getattr(bpy.ops.sc2_m3, name).get_rna_type()
            except (AttributeError, KeyError):
                missing.append(name)
        self.assertEqual(missing, [], f'缺少操作符：{missing}')

    def test_panels_are_registered(self):
        missing = [name for name in EXPECTED_CLASSES
                   if not hasattr(bpy.types, name)]
        self.assertEqual(missing, [], f'缺少面板：{missing}')

    def test_render_engine_is_not_installed(self):
        # the addon must not hijack rendering: it works inside Blender's engines
        engines = [item.identifier for item in
                   bpy.context.scene.render.bl_rna.properties['engine'].enum_items]
        self.assertNotIn('SC2M3_REFERENCE', engines)

    def test_unregister_and_reregister_cleans_up_live_update_and_handlers(self):
        import sc2_m3
        from sc2_m3.blender import live_update, particle_preview

        arm_data = bpy.data.armatures.new('Rig')
        arm_obj = bpy.data.objects.new('Rig', arm_data)
        bpy.context.scene.collection.objects.link(arm_obj)
        live_update.start(arm_obj, path='dummy.m3')
        self.assertTrue(live_update.is_running())

        sc2_m3.unregister()
        try:
            self.assertFalse(live_update.is_running())
            self.assertNotIn(live_update._mark_dirty, bpy.app.handlers.depsgraph_update_post)
        finally:
            sc2_m3.register()

        # Verify removed StructRNA objects never raise ReferenceError in preview/live ticks
        live_update.start(arm_obj, path='dummy.m3')
        live_update.STATE['dirty'] = True
        particle_preview.STATE['hidden_gizmos'] = [arm_obj]
        bpy.data.objects.remove(arm_obj, do_unlink=True)

        self.assertIsNone(live_update._tick())
        self.assertFalse(live_update.is_running())
        particle_preview.stop()
        self.assertEqual(particle_preview.STATE['hidden_gizmos'], [])

    def test_addon_preferences_resolves_extension_package_names(self):
        import types
        import sc2_m3

        fake_prefs = types.SimpleNamespace(push_nla=False)
        fake_entry = types.SimpleNamespace(preferences=fake_prefs)
        fake_ctx = types.SimpleNamespace(
            preferences=types.SimpleNamespace(
                addons={'bl_ext.user_default.sc2_m3': fake_entry}
            )
        )
        old_pkg = sc2_m3.ADDON_PACKAGE
        try:
            sc2_m3.ADDON_PACKAGE = 'bl_ext.user_default.sc2_m3'
            self.assertIs(sc2_m3.addon_preferences(fake_ctx), fake_prefs)
        finally:
            sc2_m3.ADDON_PACKAGE = old_pkg


if __name__ == '__main__':
    unittest.main()
