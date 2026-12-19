"""Native node records remain independently editable after duplication/removal."""
import unittest
import bpy
import test_blender_parameter_animation as base
from blender_support import setup,import_model
from sc2_m3.blender import nodes,native_nodes,animations,parameter_animation as params
from sc2_m3.core import animations as core_anim


class TestNativeNodes(unittest.TestCase):
    setUp=base.TestParameterAnimation.setUp
    action=base.TestParameterAnimation.action
    key=base.TestParameterAnimation.key
    write=base.TestParameterAnimation.write

    def native(self):
        prop=params.bind_node(self.arm,self.node,'emit_rate')
        self.action('Stand');self.key(prop,0,2.);self.key(prop,30,20.)
        self.write();setup();self.arm=import_model(self.path)
        self.node=next(o for o in self.arm.children if 'sc2_m3_particle' in o)

    def test_static_edit_and_copy_preserve_animation_and_delete_record(self):
        self.native()
        native_nodes.set_values(self.node,{'emit_max':321,'lifespan':2.5})
        copy=native_nodes.duplicate(self.node)
        native_nodes.set_values(copy,{'emit_max':123})
        for _ in range(2):
            doc=self.write();entries=doc[doc.model.particle_systems]
            self.assertEqual([p.emit_max for p in entries],[321,123])
            self.assertEqual([p.lifespan.default for p in entries],[2.5,2.5])
            ids=[p.emit_rate.header.id for p in entries]
            self.assertNotEqual(*ids)
            clip=core_anim.read_clips(doc)[0]
            self.assertEqual(clip.tracks[ids[0]].values,clip.tracks[ids[1]].values)
        native_nodes.remove(self.node)
        doc=self.write();self.assertEqual(len(doc[doc.model.particle_systems]),1)

    def test_native_ui_edits_and_copy_parameter_binding_is_independent(self):
        self.native();bpy.context.view_layer.objects.active=self.node
        self.assertEqual(bpy.ops.sc2_m3.node_settings(bone=self.node.parent_bone,particle_emit_max=432),{'FINISHED'})
        doc=self.write();self.assertEqual(doc[doc.model.particle_systems][0].emit_max,432)
        copy=native_nodes.duplicate(self.node)
        prop=params.bind_node(self.arm,copy,'emit_rate')
        self.key(prop,30,99.)
        doc=self.write();entries=doc[doc.model.particle_systems];clip=core_anim.read_clips(doc)[0]
        self.assertEqual(clip.tracks[entries[0].emit_rate.header.id].values[-1],20.)
        self.assertEqual(clip.tracks[entries[1].emit_rate.header.id].values[-1],99.)

    def test_copy_includes_edited_parameter_curves_and_keeps_them_independent(self):
        self.native()
        prop=params.bind_node(self.arm,self.node,'emit_rate')
        self.key(prop,30,42.)
        copy=native_nodes.duplicate(self.node)
        copied=next(p for p,s in params.bindings(self.arm).items() if params.find_target(self.arm,s)==copy)
        self.key(prop,30,17.)
        doc=self.write();entries=doc[doc.model.particle_systems];clip=core_anim.read_clips(doc)[0]
        self.assertNotEqual(copied,prop)
        self.assertEqual(clip.tracks[entries[0].emit_rate.header.id].values[-1],17.)
        self.assertEqual(clip.tracks[entries[1].emit_rate.header.id].values[-1],42.)

    def test_deleting_imported_display_object_removes_record(self):
        self.native()
        bpy.data.objects.remove(self.node,do_unlink=True)
        doc=self.write()
        self.assertEqual(len(doc[doc.model.particle_systems]),0)
