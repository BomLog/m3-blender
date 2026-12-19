"""Parameter curves must reach M3 animation references in each assigned clip."""
import tempfile
import unittest
from pathlib import Path
import bpy
from blender_support import setup, import_model
from sc2_m3.blender import exporter, nodes, animations, scene_model, m3a_export
from sc2_m3.core import animations as core_animations
from sc2_m3.core.document import M3Document


class TestParameterAnimation(unittest.TestCase):
    def setUp(self):
        setup()
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path=str(Path(self.folder.name)/'model.m3')
        bpy.context.scene.render.fps=30
        bpy.ops.mesh.primitive_cube_add()
        mesh=bpy.context.object
        self.mat=bpy.data.materials.new('Hull')
        if self.mat.node_tree is None:self.mat.use_nodes=True
        mesh.data.materials.append(self.mat)
        self.arm=scene_model.ensure_armature(bpy.context,[mesh])
        scene_model.prepare_archive(self.arm,self.path,[mesh])
        self.arm.animation_data_create()
        self.node=nodes.add(bpy.context,self.arm,'particle',self.arm.data.bones[0].name)

    def action(self,name):
        action=bpy.data.actions.new(name)
        self.arm.animation_data.action=action
        return action

    def key(self,prop,frame,value):
        self.arm[prop]=value
        self.arm.keyframe_insert(data_path=f'["{prop}"]',frame=frame)
        action=self.arm.animation_data.action
        for curve in scene_model._curves_of(action,self.arm.animation_data.action_slot):
            for point in curve.keyframe_points:point.interpolation='LINEAR'

    def write(self):
        exporter.export_m3(bpy.context,self.arm,self.path)
        return M3Document.load(self.path)

    def test_particle_only_actions_export_scalar_vector_color_and_current_edits(self):
        from sc2_m3.blender import parameter_animation as params
        rate=params.bind_node(self.arm,self.node,'emit_rate')
        size=params.bind_node(self.arm,self.node,'size')
        color=params.bind_node(self.arm,self.node,'color_init')
        self.action('Stand')
        for frame,value in ((0,2.),(30,20.)):self.key(rate,frame,value)
        self.key(size,0,(1.,2.,3.));self.key(size,30,(3.,4.,5.))
        self.key(color,0,(1.,0.,0.,1.));self.key(color,30,(0.,1.,0.,.5))
        for _ in range(2):
            doc=self.write();part=doc[doc.model.particle_systems][0]
            clip=core_animations.read_clips(doc)[0]
            self.assertEqual(clip.name,'Stand')
            self.assertEqual(clip.tracks[part.emit_rate.header.id].values[-1],20.)
            self.assertEqual(clip.tracks[part.size.header.id].values[-1],(3.,4.,5.))
            self.assertEqual(clip.tracks[part.color_init.header.id].values[-1],(0,255,0,128))
            self.assertEqual(part.emit_rate.header.flags,6)
        self.node.name='RenamedEmitter'
        self.key(rate,30,40.)
        doc=self.write();part=doc[doc.model.particle_systems][0]
        self.assertEqual(core_animations.read_clips(doc)[0].tracks[part.emit_rate.header.id].values[-1],40.)

    def test_material_uv_and_alpha_share_channel_ids_across_clips_and_m3a(self):
        from sc2_m3.blender import parameter_animation as params
        uv=params.bind_material(self.arm,self.mat,'diff','uv_offset')
        alpha=params.bind_material(self.arm,self.mat,'diff','color_brightness')
        self.action('Stand');self.key(uv,0,(0.,0.));self.key(uv,30,(1.,2.))
        self.key(alpha,0,1.);self.key(alpha,30,.25)
        self.write()
        self.action('Walk');self.key(uv,0,(0.,0.));self.key(uv,30,(3.,4.))
        doc=self.write();layer=doc[doc[doc.model.materials_standard][0].layer_diff][0]
        clips={c.name:c for c in core_animations.read_clips(doc)}
        self.assertEqual(clips['Stand'].tracks[layer.uv_offset.header.id].values[-1],(1.,2.))
        self.assertEqual(clips['Walk'].tracks[layer.uv_offset.header.id].values[-1],(3.,4.))
        self.assertAlmostEqual(clips['Stand'].tracks[layer.color_brightness.header.id].values[-1],.25)
        out=str(Path(self.folder.name)/'current.m3a')
        m3a_export.export_m3a(bpy.context,self.arm,out)
        clips={c.name:c for c in core_animations.read_clips(M3Document.load(out))}
        self.assertEqual(clips['Walk'].tracks[layer.uv_offset.header.id].values[-1],(3.,4.))

    def test_nonanimated_schema_field_is_rejected(self):
        from sc2_m3.blender import parameter_animation as params
        with self.assertRaisesRegex(ValueError,'动画|字段'):
            params.bind_node(self.arm,self.node,'emit_max')

    def test_reimport_binding_restores_parameter_curves_for_editing(self):
        from sc2_m3.blender import parameter_animation as params
        prop=params.bind_material(self.arm,self.mat,'diff','uv_offset')
        self.action('Stand');self.key(prop,0,(0.,0.));self.key(prop,30,(2.,3.))
        self.write()
        setup();self.arm=import_model(self.path)
        self.mat=next(slot.material for obj in self.arm.children if 'sc2_m3_region' in obj
                      for slot in obj.material_slots if slot.material)
        prop=params.bind_material(self.arm,self.mat,'diff','uv_offset')
        action=self.arm.animation_data.action
        curves=[c for c in scene_model._curves_of(action,self.arm.animation_data.action_slot)
                if c.data_path==f'["{prop}"]']
        self.assertEqual(len(curves),2)
        self.assertEqual(tuple(c.evaluate(30) for c in curves),(2.,3.))
        self.key(prop,30,(4.,5.))
        doc=self.write();layer=doc[doc[doc.model.materials_standard][0].layer_diff][0]
        self.assertEqual(core_animations.read_clips(doc)[0].tracks[layer.uv_offset.header.id].values[-1],(4.,5.))

    def test_ui_global_clip_keys_survive_save_reopen_and_unbind(self):
        bpy.context.view_layer.objects.active=self.node
        self.assertEqual(bpy.ops.sc2_m3.parameter_bind(target='NODE',field='emit_rate'),{'FINISHED'})
        self.assertEqual(bpy.ops.sc2_m3.parameter_clip(name='Glow',start=0,end=30,global_loop=True),{'FINISHED'})
        from sc2_m3.blender import parameter_animation as params
        prop=next(iter(params.bindings(self.arm)))
        for frame,value in ((0,1.),(30,10.)):
            bpy.context.scene.frame_set(frame);self.arm[prop]=value
            self.assertEqual(bpy.ops.sc2_m3.parameter_key(property=prop),{'FINISHED'})
        blend=str(Path(self.folder.name)/'animation.blend')
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)
        self.arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        doc=self.write();clip=core_animations.read_clips(doc)[0]
        self.assertEqual(clip.name,'Glow');self.assertTrue(clip.flags & 2)
        part=doc[doc.model.particle_systems][0]
        self.assertAlmostEqual(clip.tracks[part.emit_rate.header.id].values[-1],10.)
        params.unbind(self.arm,prop)
        self.assertNotIn(prop,self.arm)
        self.write()

    def test_global_material_trackset_can_exclude_default_bone_animation(self):
        from sc2_m3.blender import parameter_animation as params,track_sets
        prop=params.bind_material(self.arm,self.mat,'diff','color_multiply')
        action=self.action('GLStand')
        self.key(prop,0,1.);self.key(prop,30,3.)
        bone=self.arm.pose.bones[0]
        for frame,value in ((0,0.),(30,2.)):
            bone.location.x=value;bone.keyframe_insert('location',frame=frame)
        action[animations.FLAGS_PROP]=2
        track_sets.configure(self.arm,'GLStand','Glow',parameters=(prop,))
        track_sets.set_export_default(self.arm,'GLStand',False)
        for _ in range(2):
            doc=self.write()
            layer=doc[doc[doc.model.materials_standard][0].layer_diff][0]
            clip=core_animations.read_clips(doc)[0]
            self.assertEqual(set(clip.tracks),{layer.color_multiply.header.id})
            self.assertTrue(clip.flags & 2)
            self.assertEqual([s['name'] for s in core_animations.read_track_sets(doc)],['Glow'])

    def test_preview_rebuilds_authored_emitter_and_latest_parameter_animation(self):
        from sc2_m3.blender import parameter_animation as params,particle_preview
        from sc2_m3.core import effects
        prop=params.bind_node(self.arm,self.node,'emit_rate')
        self.action('Stand');self.key(prop,0,5.);self.key(prop,30,25.)
        doc=particle_preview.built_document(self.arm)
        self.assertEqual(len(effects.read_particles(doc)),1)
        part=doc[doc.model.particle_systems][0]
        self.assertEqual(core_animations.read_clips(doc)[0].tracks[part.emit_rate.header.id].values[-1],25.)
        self.key(prop,30,50.)
        doc=particle_preview.built_document(self.arm)
        part=doc[doc.model.particle_systems][0]
        self.assertEqual(core_animations.read_clips(doc)[0].tracks[part.emit_rate.header.id].values[-1],50.)


if __name__=='__main__':unittest.main()
