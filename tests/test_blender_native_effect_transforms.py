"""Native effect gizmos can move independently without changing shared bones."""
import math
import unittest
from pathlib import Path
import bpy
from mathutils import Matrix
from blender_support import setup,import_model,DATA
import test_blender_effect_transforms as base
from sc2_m3.blender import (effect_transforms as transforms,nodes,exporter,
    parameter_animation as params,particle_preview,animations,scene_model,m3a_export,split_export)
from sc2_m3.blender.convert import rot_fix_matrix_transpose,to_bl_matrix
from sc2_m3.core import animations as core_anim
from sc2_m3.core.document import M3Document


class TestNativeEffectTransforms(unittest.TestCase):
    setUp=base.TestEffectTransforms.setUp
    write=base.TestEffectTransforms.write
    matrix_equal=base.TestEffectTransforms.matrix_equal
    clip=base.TestEffectTransforms.clip

    def native(self):
        for kind in ('ribbon','light','camera','force','projection'):
            nodes.add(bpy.context,self.arm,kind,'Main')
        self.clip('Stand');self.clip('Walk')
        self.write();setup();self.arm=import_model(self.path)
        self.node=next(o for o in self.arm.children if 'sc2_m3_particle' in o)
        return M3Document.load(self.path)

    def test_enable_native_types_has_identity_offset_and_preserves_records(self):
        source=self.native();count=len(source[source.model.bones])
        targets=[o for o in self.arm.children if params.node_kind(o)]
        self.assertEqual(len(targets),6)
        for obj in targets:
            transforms.enable(obj)
            self.matrix_equal(transforms.local_matrix(obj,obj.matrix_basis),Matrix.Identity(4))
        for _ in range(2):
            doc=self.write()
            self.assertEqual(len(doc[doc.model.bones]),count+6)
            for obj in targets:
                kind=params.node_kind(obj);field=nodes.SECTION_FIELD[kind]
                before=source[getattr(source.model,field)][0];after=doc[getattr(doc.model,field)][0]
                helper=after.bone
                self.assertGreaterEqual(helper,count)
                self.assertEqual(doc[doc.model.bones][helper].parent,before.bone)
                self.matrix_equal(to_bl_matrix(doc[doc.model.bone_rests][helper].matrix),
                                  to_bl_matrix(source[source.model.bone_rests][before.bone].matrix))
                after.bone=before.bone
                # Native sections with nested references have different section
                # indexes after serialization; scalar payload comparison excludes refs.
                for key in before.desc.fields:
                    a,b=getattr(before,key),getattr(after,key)
                    if hasattr(a,'entries'):continue
                    if hasattr(a,'desc'):
                        self.assertEqual(bytes(a.desc.instances_to_bytearray([a])),bytes(b.desc.instances_to_bytearray([b])))
                    else:self.assertEqual(a,b,key)

    def test_static_transform_matches_preview_and_does_not_move_shared_bone(self):
        source=self.native();before=len(source[source.model.bones])
        transforms.enable(self.node)
        self.node.location.x+=3.;self.node.rotation_euler.z+=.4;self.node.scale=(1.2,1.2,1.2)
        bpy.context.view_layer.update()
        aim=Matrix.Rotation(math.pi/2,4,'X')
        expected=self.arm.matrix_world.inverted()@self.node.matrix_world@aim@rot_fix_matrix_transpose
        doc=self.write();index=doc[doc.model.particle_systems][0].bone
        self.matrix_equal(to_bl_matrix(doc[doc.model.bone_rests][index].matrix).inverted(),expected)
        self.assertEqual(doc[doc.model.ribbons][0].bone,source[source.model.ribbons][0].bone)
        self.assertEqual(len(self.arm.data.bones),before)
        cached=particle_preview.built_document(self.arm)
        self.assertEqual(len(cached[cached.model.bones]),before+1)
        names=[core_anim.text_of(doc[b.name]) for b in doc[doc.model.bones]]
        self.matrix_equal(Matrix(particle_preview._update_matrices(self.arm,names)[index]),expected)
        self.node[transforms.ENABLED]=False
        reverted=self.write()
        self.assertEqual(len(reverted[reverted.model.bones]),before)

    def test_native_object_actions_save_m3a_split_and_reimport(self):
        self.native();bpy.context.view_layer.objects.active=self.node
        self.assertEqual(bpy.ops.sc2_m3.effect_transform(operation='ENABLE'),{'FINISHED'})
        for clip,distance in (('Stand',2.),('Walk',5.)):
            transforms.bind_action(self.node,self.arm,clip)
            for frame,value in ((0,0.),(30,distance)):
                self.node.location.x=value;self.node.keyframe_insert('location',frame=frame)
        doc=self.write();index=doc[doc.model.particle_systems][0].bone
        identifier=doc[doc.model.bones][index].location.header.id
        expected={c.name:c.tracks[identifier].values for c in core_anim.read_clips(doc)}
        self.assertAlmostEqual(expected['Stand'][-1][1],-2.)
        self.assertAlmostEqual(expected['Walk'][-1][1],-5.)
        blend=str(Path(self.folder.name)/'native.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend);bpy.ops.wm.open_mainfile(filepath=blend)
        self.arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        for extension in ('m3a','split.m3'):
            path=str(Path(self.folder.name)/extension)
            if extension=='m3a':m3a_export.export_m3a(bpy.context,self.arm,path)
            else:split_export.export_split(bpy.context,self.arm,'particles',path)
            result=M3Document.load(path)
            self.assertEqual({c.name:c.tracks[identifier].values for c in core_anim.read_clips(result)},expected)
        self.write();setup();self.arm=import_model(self.path)
        reopened=self.write()
        self.assertEqual(len(reopened[reopened.model.bones]),len(doc[doc.model.bones]))

    def test_unsupported_or_duplicated_native_target_is_rejected(self):
        self.native()
        with self.assertRaises(ValueError):transforms.enable(self.arm)
        with self.assertRaises(ValueError):transforms.bind_action(self.node,self.arm,'Missing')
        self.assertFalse(self.node.get(transforms.ENABLED))
        copy=self.node.copy();bpy.context.collection.objects.link(copy)
        with self.assertRaisesRegex(ValueError,'重复|复制'):transforms.enable(self.node)
        self.assertFalse(self.node.get(transforms.ENABLED))

    def test_real_spinecrawler_keeps_endpoint_bindings_and_original_tracks(self):
        from sc2_m3.blender import spline_authoring as spline,spline_geometry
        setup();self.arm=import_model(DATA/'SpineCrawler.m3')
        self.node=next(o for o in self.arm.children if 'sc2_m3_ribbon' in o and spline.controls(o))
        original=self.write();index=self.node['sc2_m3_ribbon']
        initial=original[original.model.ribbons][index]
        control_bytes=[bytes(p.desc.instances_to_bytearray([p])) for p in original[initial.spline]]
        transforms.enable(self.node);self.node.location.x+=1.
        self.node.name='MovedNativeSpline'
        doc=self.write();ribbon=doc[doc.model.ribbons][index]
        self.assertNotEqual(ribbon.bone,initial.bone)
        self.assertEqual([bytes(p.desc.instances_to_bytearray([p])) for p in doc[ribbon.spline]],control_bytes)
        from test_blender_trackset_authoring import TestTracksetAuthoring
        payloads=TestTracksetAuthoring().payloads
        for clip in core_anim.read_clips(original):
            self.assertEqual(payloads(doc,clip.name),payloads(original,clip.name),clip.name)
        preview=spline_geometry.preview(bpy.context,self.arm,8)
        self.assertTrue(preview)
        # An explicitly native-bound endpoint remains on its old bone. Clearing
        # its binding opts it into following the moved emitter's helper.
        spline.update(self.node,0,bone='')
        doc=self.write();ribbon=doc[doc.model.ribbons][index]
        self.assertEqual(doc[ribbon.spline][0].bone,ribbon.bone)

    def test_native_bake_uses_offset_and_invalid_scale_preserves_existing_file(self):
        from sc2_m3.blender import particle_bake
        values=dict(self.node[nodes.VALUE_PROP]);values.update(emit_rate=30.,emit_speed=0.,size=(.1,.1,.1))
        self.node[nodes.VALUE_PROP]=values
        self.native();transforms.enable(self.node);self.node.location.x+=7.
        self.write();before=Path(self.path).read_bytes()
        self.node.scale.x=0.
        with self.assertRaisesRegex(ValueError,'缩放'):self.write()
        self.assertEqual(Path(self.path).read_bytes(),before)
        self.node.scale.x=1.
        result=particle_bake.bake_armature(bpy.context,self.arm,duration=.3,hide_source=False,bake_ribbons=False)
        self.assertTrue(result)
        bpy.context.scene.frame_set(4)
        vertices=[]
        for obj in result:
            evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get());mesh=evaluated.to_mesh()
            vertices.extend(mesh.vertices[i].co.x for p in mesh.polygons if p.area>1e-8 for i in p.vertices)
            evaluated.to_mesh_clear()
        self.assertTrue(vertices)
        self.assertGreater(min(vertices),6.)
        self.assertLess(max(vertices),8.)

if __name__=='__main__':unittest.main()
