"""PARC instances share emitter settings while retaining independent rates/bones."""
import unittest
import bpy
import test_blender_parameter_animation as base
from sc2_m3.blender import particle_authoring as authored,particle_preview,nodes,native_nodes,exporter


class TestParticleCopies(unittest.TestCase):
    setUp=base.TestParameterAnimation.setUp
    write=base.TestParameterAnimation.write

    def test_reference_backend_instances_share_settings_with_separate_emission(self):
        from sc2_m3.blender import reference_sim
        if not reference_sim.available():self.skipTest('本机参考查看器不可用')
        copy=authored.add_copy(bpy.context,self.node,self.arm.data.bones[0].name)
        native_nodes.set_values(copy,{'emit_rate':60.})
        doc=self.write();sim=reference_sim.ReferenceSimulator(self.arm,doc.to_bytes())
        self.assertEqual(len(sim.emitters),2)
        sim.advance(.1)
        self.assertGreater(len(sim.emitters[1].particles),0)
        self.assertEqual(sim.emitters[1].spawn_rate,60.)

    def test_native_instance_duplicate_keeps_source_link_and_remaps_deleted_index(self):
        from blender_support import setup,import_model
        authored.add_copy(bpy.context,self.node,self.arm.data.bones[0].name)
        self.write();setup();self.arm=import_model(self.path)
        source=next(o for o in self.arm.children if 'sc2_m3_particle' in o)
        instance=next(o for o in self.arm.children if 'sc2_m3_particle_copy' in o)
        clone=native_nodes.duplicate(instance);native_nodes.set_values(clone,{'emit_rate':77.})
        doc=self.write()
        self.assertEqual(list(doc[doc[doc.model.particle_systems][0].copy_indices]),[0,1])
        native_nodes.remove(instance);doc=self.write()
        self.assertEqual(list(doc[doc[doc.model.particle_systems][0].copy_indices]),[0])
        self.assertEqual(doc[doc.model.particle_copies][0].emit_rate.default,77.)

    def test_copy_export_simulation_reimport_and_delete(self):
        copy=authored.add_copy(bpy.context,self.node,self.arm.data.bones[-1].name)
        native_nodes.set_values(copy,{'emit_rate':60.,'emit_count':0})
        doc=self.write()
        self.assertEqual(len(doc[doc.model.particle_systems]),1)
        self.assertEqual(list(doc[doc[doc.model.particle_systems][0].copy_indices]),[0])
        self.assertEqual(doc[doc.model.particle_copies][0].emit_rate.default,60.)
        sim=particle_preview.prepare(self.arm,[b.name for b in self.arm.data.bones]);sim.advance(.1)
        self.addCleanup(particle_preview.stop)
        self.assertEqual(len(sim.emitters),2)
        self.assertEqual(len(sim.emitters[1].particles),6)
        self.assertEqual(sim.emitters[1].bone,len(self.arm.data.bones)-1)
        self.assertEqual(exporter.build_document(bpy.context,self.arm).to_bytes(),doc.to_bytes())
        from blender_support import setup,import_model
        setup();self.arm=import_model(self.path)
        copy=next(o for o in self.arm.children if 'sc2_m3_particle_copy' in o)
        native_nodes.set_values(copy,{'emit_rate':45.})
        doc=self.write();self.assertEqual(doc[doc.model.particle_copies][0].emit_rate.default,45.)
        native_nodes.remove(copy)
        doc=self.write()
        self.assertFalse(doc[doc.model.particle_copies])
        self.assertFalse(doc[doc[doc.model.particle_systems][0].copy_indices])
