"""Preview consumes current authored settings without changing exported data."""
import unittest
import bpy
import test_blender_parameter_animation as base
from sc2_m3.blender import material_preview,parameter_animation as params,material_authoring
from sc2_m3.core import materials as core_materials


class TestLiveMaterials(unittest.TestCase):
    setUp=base.TestParameterAnimation.setUp
    action=base.TestParameterAnimation.action
    key=base.TestParameterAnimation.key
    write=base.TestParameterAnimation.write

    def test_animation_preview_survives_save_reopen_and_restores_graph(self):
        from pathlib import Path
        from sc2_m3.blender import scene_model
        prop=params.bind_material(self.arm,self.mat,'diff','color_value')
        self.mat['sc2_m3_layer_diff']={'constant':True,'color':(1.,0.,0.,1.),'channels':0}
        self.action('Stand');self.key(prop,0,(1.,0.,0.,1.));self.key(prop,30,(0.,0.,1.,1.))
        before=self.write().to_bytes();material_preview.enable(self.arm)
        path=str(Path(self.folder.name)/'live.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path);bpy.ops.wm.open_mainfile(filepath=path)
        self.arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        self.mat=scene_model._materials_of(scene_model.candidate_meshes(self.arm))[0]
        states=[]
        for frame in (0,30):
            bpy.context.scene.frame_set(frame);material_preview.refresh(self.arm,force=True)
            self.assertEqual(self.arm.get('sc2_m3_material_preview_error'),'')
            states.append([(n.bl_idname,[(s.name,repr(s.default_value[:]) if hasattr(s.default_value,'__len__') else s.default_value)
                for s in n.inputs if hasattr(s,'default_value') and not s.is_linked]) for n in self.mat.node_tree.nodes])
        self.assertNotEqual(states[0],states[1])
        bpy.context.scene.frame_set(1)
        self.assertEqual(self.write().to_bytes(),before)
        name=self.mat.name;material_preview.disable(self.arm)
        self.assertTrue(any(n.type=='BSDF_PRINCIPLED' for n in bpy.data.materials[name].node_tree.nodes))

    def test_current_constant_layers_animation_and_export_stability(self):
        self.mat['sc2_m3_layer_diff']={'constant':True,'color':(1.,0.,0.,1.),'channels':0}
        self.mat['sc2_m3_layer_alpha1']={'constant':True,'color':(.5,.5,.5,.5),'channels':2}
        prop=params.bind_material(self.arm,self.mat,'diff','color_value')
        self.action('Stand');self.key(prop,0,(1.,0.,0.,1.));self.key(prop,30,(0.,0.,1.,1.))
        before=self.write()
        material_preview.enable(self.arm)
        self.addCleanup(material_preview.unregister)
        self.assertTrue(self.mat.get(material_preview.BASE))
        self.assertTrue(any(n.type=='MIX_SHADER' for n in self.mat.node_tree.nodes))
        bpy.context.scene.frame_set(15)
        self.assertEqual(self.arm['sc2_m3_material_preview_error'],'')
        after=self.write()
        self.assertEqual(core_materials.read_materials(before)[0]['layers']['diff']['color'],
                         core_materials.read_materials(after)[0]['layers']['diff']['color'])
        self.mat[material_authoring.STANDARD_PROP]={'hdr_emis':4.,'hdr_spec':3.,'specularity':64.}
        self.assertTrue(material_preview.refresh(self.arm))
        doc=self.write();record=core_materials.read_materials(doc)[0]
        self.assertEqual((record['hdr_emis'],record['hdr_spec'],record['specularity']),(4.,3.,64.))
        name=self.mat.name
        material_preview.disable(self.arm)
        self.mat=bpy.data.materials[name]
        self.assertEqual(params.find_target(self.arm,params.bindings(self.arm)[prop]),self.mat)
        self.assertTrue(any(n.type=='BSDF_PRINCIPLED' for n in self.mat.node_tree.nodes))
        self.assertEqual(core_materials.read_materials(self.write())[0]['name'],name)
        material_preview.enable(self.arm)
        self.assertEqual(self.arm['sc2_m3_material_preview_error'],'')

    def test_particle_inputs_refresh_and_recover_from_invalid_edit(self):
        from sc2_m3.blender import particle_preview,nodes,effect_transforms
        self.node[nodes.VALUE_PROP]['emit_rate']=10.
        original=particle_preview.prepare(self.arm,[b.name for b in self.arm.data.bones])
        self.addCleanup(particle_preview.stop)
        particle_preview.refresh_inputs();old=particle_preview.STATE['simulator']
        self.node[nodes.VALUE_PROP]['emit_rate']=40.
        self.assertTrue(particle_preview.refresh_inputs())
        self.assertIsNot(particle_preview.STATE['simulator'],old)
        valid=particle_preview.STATE['simulator']
        effect_transforms.enable(self.node);self.node.scale.x=0.
        self.assertFalse(particle_preview.refresh_inputs())
        self.assertIs(particle_preview.STATE['simulator'],valid)
        self.assertTrue(particle_preview.STATE['error'])
        self.node.scale.x=1.
        self.assertTrue(particle_preview.refresh_inputs())
