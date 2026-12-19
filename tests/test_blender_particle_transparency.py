"""Black particle texels must transmit the backdrop in both render engines."""
import tempfile
import unittest
from pathlib import Path
import bpy
from blender_support import setup
from sc2_m3.blender import reference_bake

class TestParticleTransparency(unittest.TestCase):
    def test_black_border_transmits_background_and_overlaps_add_light(self):
        setup()
        with tempfile.TemporaryDirectory() as folder:
            image=bpy.data.images.new('Sprite',width=8,height=8,alpha=True)
            image.colorspace_settings.name='Non-Color'
            image.pixels=[v for y in range(8) for x in range(8)
                          for v in ((.2,0,0,1) if 2<=x<6 and 2<=y<6 else (0,0,0,1))]
            image.filepath_raw=str(Path(folder)/'sprite.png');image.file_format='PNG';image.save()
            mesh=bpy.data.meshes.new('Card')
            mesh.from_pydata([(-1,-1,0),(1,-1,0),(1,1,0),(-1,-1,0),(1,1,0),(-1,1,0)],[],[(0,1,2),(3,4,5)])
            uv=mesh.uv_layers.new(name='UVMap')
            uv.data.foreach_set('uv',[0,0,1,0,1,1,0,0,1,1,0,1])
            group={'texture':image.filepath_raw,'material':{'name':'Glow','blend':'ADD'},
                   'frames':{0:[(0,0,0,0,1,(1,1,1,1))]}}
            mat=reference_bake.material(group,mesh,1,[0],folder,1)
            # Repair can be safely invoked repeatedly without stacking outputs.
            count=len(mat.node_tree.nodes);reference_bake.enable_material_preview(mat)
            self.assertEqual(len(mat.node_tree.nodes),count)
            mesh.materials.append(mat)
            for z in (0,.1):
                obj=bpy.data.objects.new('Card',mesh);bpy.context.scene.collection.objects.link(obj);obj.location.z=z
            bpy.ops.object.camera_add(location=(0,0,3))
            scene=bpy.context.scene;scene.camera=bpy.context.object
            scene.camera.data.type='ORTHO';scene.camera.data.ortho_scale=3
            scene.world=bpy.data.worlds.new('Backdrop')
            if scene.world.node_tree is None:scene.world.use_nodes=True
            scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.2,.2,.2,1)
            scene.render.resolution_x=64;scene.render.resolution_y=64;scene.render.resolution_percentage=100
            scene.view_settings.view_transform='Raw';scene.frame_set(0)
            scene.cycles.samples=16
            for engine in ('BLENDER_EEVEE','CYCLES'):
                with self.subTest(engine=engine):
                    scene.render.engine=engine
                    scene.render.filepath=str(Path(folder)/(engine+'.png'))
                    bpy.ops.render.render(write_still=True)
                    result=bpy.data.images.load(scene.render.filepath,check_existing=False)
                    result.colorspace_settings.name='Non-Color'
                    data=list(result.pixels)
                    def pixel(x,y):return data[(y*64+x)*4:(y*64+x)*4+3]
                    for value in pixel(14,14):self.assertAlmostEqual(value,.2,delta=.025)
                    center=pixel(32,32)
                    self.assertAlmostEqual(center[0],.6,delta=.04)
                    self.assertAlmostEqual(center[1],.2,delta=.025)
