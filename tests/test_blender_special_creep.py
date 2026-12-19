"""SC2 Creep material authoring preserves its documented game semantics."""
import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path
import bpy
from blender_support import DATA,import_model,setup
import test_blender_trackset_authoring as base
from sc2_m3.blender import archive,scene_model
from sc2_m3.core import materials as core_materials
from sc2_m3.core.document import M3Document


class TestCreepMaterial(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write

    def test_author_export_reimport_and_reexport_is_idempotent(self):
        from sc2_m3.blender import special_materials
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        source=bpy.data.materials.new('Existing Surface');mesh.data.materials.append(source)
        before=self.write(arm)
        mask=str((DATA/'Assets/Textures/marine_diffuse_blood.dds').resolve())
        creep=special_materials.create(bpy.context,arm,mesh,mask_path=mask,required_low=True,channel=4)
        self.assertIs(mesh.material_slots[0].material,creep)
        first=self.write(arm);reference=first[first.model.material_references][-1]
        self.assertEqual(reference.type,7)
        record=first[first.model.materials_creep][reference.material_index]
        self.assertEqual(first[record.name].content_to_string(),creep.name)
        self.assertEqual(first[record.creepLayer][0].color_channels,4)
        self.assertEqual(first[first[record.creepLayer][0].color_bitmap].content_to_string(),
                         'Assets/Textures/marine_diffuse_blood.dds')
        self.assertEqual(record.unknownda1b4eb3,1)
        count=len(first[first.model.materials_creep])
        second=self.write(arm)
        self.assertEqual(len(second[second.model.materials_creep]),count)
        setup();arm=import_model(self.path);mesh=scene_model.region_meshes(arm)[0]
        material=mesh.material_slots[0].material
        self.assertEqual(material[special_materials.TYPE],'creep')
        self.assertTrue(material[special_materials.LOW])
        self.assertEqual(material[special_materials.CHANNEL],4)
        self.assertEqual(material[special_materials.MASK],'Assets/Textures/marine_diffuse_blood.dds')
        self.assertTrue(material.node_tree.nodes.get(special_materials.PREVIEW_TRANSPARENT))
        third=self.write(arm)
        self.assertEqual(third[third.model.material_references][-1].type,7)
        self.assertEqual(len(third[third.model.materials_creep]),count)
        third_creep=third[third.model.materials_creep][0]
        self.assertEqual(third[third[third_creep.creepLayer][0].color_bitmap].content_to_string(),
                         'Assets/Textures/marine_diffuse_blood.dds')

    def test_native_model_adds_independent_special_reference(self):
        from sc2_m3.blender import special_materials,importer
        arm=import_model(DATA/'Marine.m3');mesh=scene_model.region_meshes(arm)[0]
        before=self.write(arm);old_refs=len(before[before.model.material_references])
        creep=special_materials.create(bpy.context,arm,mesh,required_low=False)
        result=self.write(arm)
        refs=result[result.model.material_references]
        self.assertEqual(len(refs),old_refs+1)
        self.assertEqual((refs[-1].type,refs[-1].material_index),(7,0))
        self.assertEqual(len(result[result.model.materials_creep]),1)
        self.assertEqual(len(result[result.model.bones]),len(before[before.model.bones]))
        repeated=self.write(arm)
        self.assertEqual(len(repeated[repeated.model.material_references]),old_refs+1)
        self.assertEqual(creep.name,result[result[result.model.materials_creep][0].name].content_to_string())

    def test_multiple_native_creep_materials_do_not_overwrite_each_other(self):
        from sc2_m3.blender import special_materials
        arm=import_model(DATA/'Marine.m3');meshes=scene_model.region_meshes(arm)
        first=special_materials.create(bpy.context,arm,meshes[0],required_low=True)
        self.write(arm)
        second=special_materials.create(bpy.context,arm,meshes[1],required_low=False)
        for _ in range(2):
            doc=self.write(arm);records=core_materials.read_materials(doc)
            entries={r['name']:r for r in records if r['type']==7}
            self.assertEqual(set(entries),{first.name,second.name})
            self.assertTrue(entries[first.name]['creep_required_low']);self.assertFalse(entries[second.name]['creep_required_low'])
            batches=doc[doc[doc.model.divisions][0].batches]
            actual={b.region_index:records[b.material_reference_index]['name'] for b in batches}
            self.assertEqual(actual,{meshes[0]['sc2_m3_region']:first.name,meshes[1]['sc2_m3_region']:second.name})

    def test_native_mask_animation_and_unknown_fields_preserved_until_edited(self):
        from sc2_m3.blender import special_materials,exporter
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        mask=str((DATA/'Assets/Textures/marine_diffuse_blood.dds').resolve())
        special_materials.create(bpy.context,arm,mesh,mask_path=mask)
        doc=self.write(arm);entry=doc[doc.model.materials_creep][0]
        entry.unknownda1b4eb3=4
        layer=doc[entry.creepLayer][0];layer.uv_source=9;layer.color_channels=5
        layer.uv_tiling.default.x=7.;layer.color_multiply.header.id=1234567
        layer.color_multiply.default=3.7;layer.flags|=16
        expected=bytes(layer.desc.instances_to_bytearray([layer]))
        Path(self.path).write_bytes(doc.to_bytes());setup();arm=import_model(self.path)
        after=self.write(arm);native=after[after.model.materials_creep][0]
        self.assertEqual(native.unknownda1b4eb3,4)
        actual=after[native.creepLayer][0]
        # References may be renumbered; the unchanged layer content stays intact.
        self.assertEqual(bytes(actual.desc.instances_to_bytearray([actual])),expected)
        mat=scene_model.region_meshes(arm)[0].material_slots[0].material
        mat[special_materials.MASK]='';cleared=self.write(arm)
        reference=next(r for r in cleared[cleared.model.material_references] if r.type==7)
        self.assertEqual(cleared[cleared.model.materials_creep][reference.material_index].creepLayer.entries,0)

    def test_shared_mesh_data_rejected_and_original_material_kept(self):
        from sc2_m3.blender import special_materials
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        old=bpy.data.materials.new('User Original');mesh.data.materials.append(old)
        other=bpy.data.objects.new('Shared',mesh.data);bpy.context.scene.collection.objects.link(other)
        with self.assertRaises(ValueError):special_materials.create(bpy.context,arm,mesh)
        self.assertIs(mesh.material_slots[0].material,old)
        bpy.data.objects.remove(other,do_unlink=True)
        special_materials.create(bpy.context,arm,mesh)
        self.assertTrue(old.use_fake_user)

    def test_invalid_targets_and_missing_mask_are_explicit(self):
        from sc2_m3.blender import special_materials
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        with self.assertRaises(ValueError):special_materials.create(bpy.context,arm,None)
        with self.assertRaises(ValueError):special_materials.create(bpy.context,arm,mesh,mask_path='missing-creep.dds')
        self.assertEqual(list(mesh.data.materials),[])

    def test_mask_source_enters_dds_dependency_pipeline(self):
        from sc2_m3.blender import special_materials,dds_write
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        source=str((DATA/'Assets/Textures/marine_diffuse_blood.dds').resolve())
        special_materials.create(bpy.context,arm,mesh,mask_path=source,channel=2)
        entries=[entry for entry in dds_write.sources(arm) if entry[1]=='creep']
        self.assertEqual(len(entries),1);self.assertEqual(entries[0][2],source)
        self.assertEqual(entries[0][0]['sc2_m3_layer_creep']['colorspace'],'Non-Color')

    def test_relative_mask_path_resolves_from_saved_project(self):
        from sc2_m3.blender import special_materials,dds_write
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        folder=Path(self.folder.name);assets=folder/'Assets'/'Textures';assets.mkdir(parents=True)
        import shutil
        shutil.copy2(DATA/'Assets/Textures/marine_diffuse_blood.dds',assets/'mask.dds')
        blend=folder/'model.blend';bpy.ops.wm.save_as_mainfile(filepath=str(blend))
        special_materials.create(bpy.context,arm,mesh,mask_path='//Assets/Textures/mask.dds')
        bpy.ops.wm.save_as_mainfile(filepath=str(blend));self.assertEqual(bpy.data.filepath,str(blend))
        entry=next(x for x in dds_write.sources(arm) if x[1]=='creep')
        self.assertEqual(Path(entry[2]).resolve(),(assets/'mask.dds').resolve())

    def test_standard_export_does_not_add_empty_creep_record(self):
        arm=self.fresh();self.assertEqual(self.write(arm).model.materials_creep.entries,0)

    def test_documented_preview_is_invisible_without_game_creep(self):
        from sc2_m3.blender import special_materials
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        material=special_materials.create(bpy.context,arm,mesh)
        surface=next(n for n in material.node_tree.nodes if n.bl_idname=='ShaderNodeOutputMaterial')
        shader=material.node_tree.links[0].from_node
        self.assertEqual(shader.name,special_materials.PREVIEW_TRANSPARENT)
        self.assertTrue(any(link.from_node==shader and link.to_socket==surface.inputs['Surface']
                            for link in material.node_tree.links))
        self.assertEqual(material[special_materials.PREVIEW_NOTE_PROP],
                         'Creep surfaces render only when touching game creep; Blender cannot simulate map creep.')

    def test_operator_and_rendered_alpha_match_invisible_contact_material(self):
        from mathutils import Vector
        from sc2_m3.blender import special_materials
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.device='CPU'
        scene.cycles.samples=4
        scene.render.resolution_x=32;scene.render.resolution_y=32;scene.render.resolution_percentage=100
        scene.render.film_transparent=True
        camera_data=bpy.data.cameras.new('Creep Test Camera')
        camera=bpy.data.objects.new('Creep Test Camera',camera_data);scene.collection.objects.link(camera)
        camera.location=(4,-6,4);camera.rotation_euler=(Vector((0,0,0))-camera.location).to_track_quat('-Z','Y').to_euler()
        scene.camera=camera
        scene.render.image_settings.file_format='PNG'
        scene.render.image_settings.color_mode='RGBA'
        with tempfile.TemporaryDirectory(prefix='sc2m3_creep_render_') as folder:
            scene.render.filepath=str(Path(folder)/'creep.png')
            bpy.ops.render.render(write_still=True)
            visible=bpy.data.images.load(scene.render.filepath,check_existing=False)
            self.assertGreater(max(list(visible.pixels)[3::4]),.5)
            bpy.data.images.remove(visible)
            self.assertEqual(bpy.ops.sc2_m3.creep_material(mesh=mesh.name,required_low=True),{'FINISHED'})
            self.assertEqual(mesh.material_slots[0].material.get(special_materials.TYPE),'creep')
            bpy.ops.render.render(write_still=True)
            rendered=bpy.data.images.load(scene.render.filepath,check_existing=False)
            pixels=list(rendered.pixels)
            bpy.data.images.remove(rendered)
        alpha=pixels[3::4]
        self.assertTrue(alpha);self.assertEqual(max(alpha),0.)

    def test_packaged_mask_and_m3a_split_and_save_reopen(self):
        from sc2_m3.blender import special_materials,dds_write,exporter,m3a_export,split_export
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        mask=str((DATA/'Assets/Textures/marine_diffuse_blood.dds').resolve())
        mat=special_materials.create(bpy.context,arm,mesh,mask_path=mask,channel=5)
        bpy.context.scene[dds_write.PACKAGE_PROP]=True
        folder=Path(self.folder.name);expected=Path(mask).read_bytes()
        self.write(arm)
        self.assertEqual((folder/'Assets/Textures/marine_diffuse_blood.dds').read_bytes(),expected)
        mat[special_materials.MASK]='//Assets/Textures/marine_diffuse_blood.dds'
        bpy.ops.wm.save_as_mainfile(filepath=str(folder/'creep.blend'),relative_remap=False)
        bpy.ops.wm.open_mainfile(filepath=str(folder/'creep.blend'))
        arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
        for suffix in ('m3','m3a','split'):
            path=folder/('result.'+suffix)
            if suffix=='m3':exporter.export_m3(bpy.context,arm,str(path))
            elif suffix=='m3a':m3a_export.export_m3a(bpy.context,arm,str(path))
            else:split_export.export_split(bpy.context,arm,'particles',str(path))
            records=core_materials.read_materials(M3Document.load(str(path)))
            creep=next(r for r in records if r['type']==7)
            self.assertEqual(creep['layers']['creep']['channels'],5)
            self.assertEqual(creep['layers']['creep']['path'],'Assets/Textures/marine_diffuse_blood.dds')

    def test_dds_failure_restores_source_properties_and_files(self):
        from sc2_m3.blender import special_materials,dds_write,export_settings
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        folder=Path(self.folder.name);source=folder/'mask.png'
        image=bpy.data.images.new('Mask',width=4,height=4,alpha=True)
        image.pixels[:]=[.2,.4,.6,.8]*16;image.filepath_raw=str(source);image.file_format='PNG';image.save()
        mat=special_materials.create(bpy.context,arm,mesh,mask_path=str(source))
        scene=bpy.context.scene;scene[dds_write.MAKE_DDS_PROP]=True;scene[dds_write.PACKAGE_PROP]=True
        before={p.relative_to(folder):p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        with patch.object(export_settings,'commit',side_effect=RuntimeError('injected commit')):
            with self.assertRaisesRegex(RuntimeError,'injected commit'):self.write(arm)
        self.assertEqual(before,{p.relative_to(folder):p.read_bytes() for p in folder.rglob('*') if p.is_file()})
        self.assertEqual(mat[special_materials.MASK],str(source));self.assertNotIn(dds_write.PROVENANCE,mat)
        result=self.write(arm)
        self.assertTrue((folder/'Assets/Textures/mask.dds').is_file())
        creep=next(r for r in core_materials.read_materials(result) if r['type']==7)
        self.assertEqual(creep['layers']['creep']['path'],'Assets/Textures/mask.dds')

    def test_v0_record_preserved_and_unavailable_low_field_rejected(self):
        from sc2_m3.blender import special_materials
        from sc2_m3.core import animation_edit
        arm=self.fresh();special_materials.create(bpy.context,arm,scene_model.region_meshes(arm)[0])
        doc=self.write(arm);old=doc[doc.model.materials_creep][0]
        new=animation_edit.replace_section(doc,doc.model,'materials_creep',version=0).content_add()
        new.name=old.name.copy();Path(self.path).write_bytes(doc.to_bytes())
        setup();arm=import_model(self.path)
        result=self.write(arm);self.assertEqual(result[result.model.materials_creep].desc.version,0)
        mat=scene_model.region_meshes(arm)[0].material_slots[0].material;mat[special_materials.LOW]=True
        previous=Path(self.path).read_bytes()
        with self.assertRaisesRegex(ValueError,'CREP v0'):self.write(arm)
        self.assertEqual(Path(self.path).read_bytes(),previous)

    def test_live_preview_does_not_convert_creep_to_standard(self):
        from sc2_m3.blender import special_materials,material_preview
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        mat=special_materials.create(bpy.context,arm,mesh)
        before=self.write(arm).to_bytes();material_preview.enable(arm);material_preview.disable(arm)
        self.assertIs(mesh.material_slots[0].material,mat)
        self.assertEqual(self.write(arm).to_bytes(),before)

    def test_copied_imported_creep_edits_detach_shared_mask(self):
        from sc2_m3.blender import special_materials
        arm=import_model(DATA/'Marine.m3');meshes=scene_model.region_meshes(arm)
        mask=str((DATA/'Assets/Textures/marine_diffuse_blood.dds').resolve())
        source=special_materials.create(bpy.context,arm,meshes[0],mask_path=mask,channel=4)
        meshes[1].data.materials.clear();meshes[1].data.materials.append(source)
        self.write(arm);setup();arm=import_model(self.path);meshes=scene_model.region_meshes(arm)
        source=meshes[0].material_slots[0].material
        self.assertIs(meshes[1].material_slots[0].material,source)
        duplicate=source.copy();duplicate.name='Independent Creep';duplicate[special_materials.CHANNEL]=5
        meshes[1].data.materials[0]=duplicate
        doc=self.write(arm);records=core_materials.read_materials(doc)
        batches=doc[doc[doc.model.divisions][0].batches]
        by_region={b.region_index:records[b.material_reference_index] for b in batches}
        self.assertEqual(by_region[meshes[0]['sc2_m3_region']]['layers']['creep']['channels'],4)
        self.assertEqual(by_region[meshes[1]['sc2_m3_region']]['layers']['creep']['channels'],5)

    def test_creation_failure_preserves_user_slots_and_fake_users(self):
        from sc2_m3.blender import special_materials
        arm=self.fresh();mesh=scene_model.region_meshes(arm)[0]
        old=bpy.data.materials.new('Old');mesh.data.materials.append(old)
        before=set(bpy.data.materials)
        with patch.object(special_materials,'_transparent',side_effect=RuntimeError('node failure')):
            with self.assertRaisesRegex(RuntimeError,'node failure'):special_materials.create(bpy.context,arm,mesh)
        self.assertIs(mesh.material_slots[0].material,old)
        self.assertFalse(old.use_fake_user);self.assertEqual(set(bpy.data.materials),before)


if __name__=='__main__':unittest.main()
