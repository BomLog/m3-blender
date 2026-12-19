"""Rendered SC2 channels and highlights must follow the DDS viewer equations."""
import math
import tempfile
import unittest
from pathlib import Path
import bpy
from blender_support import setup, import_model, ROOT
from sc2_m3.blender import viewer_materials

class TestViewerMaterials(unittest.TestCase):
    def setUp(self):
        setup()

    def layer(self, path, channels):
        return dict(path=str(path),constant=False,color=(1,1,1,1),channels=channels,
                    uv_source=0,uv_offset=(0,0),uv_tiling=(1,1),invert=False,
                    multiply=False,add=False,rgb_multiply=1,rgb_add=0,flags=0)

    def image(self, folder, name, rgba):
        image=bpy.data.images.new(name,width=4,height=4,alpha=True)
        image.colorspace_settings.name='Non-Color';image.alpha_mode='CHANNEL_PACKED'
        image.pixels=list(rgba)*16
        image.filepath_raw=str(Path(folder)/(name+'.png'));image.file_format='PNG';image.save()
        return image.filepath_raw

    def record(self, layers):
        return dict(name='ViewerTest',index=0,type=1,blend_mode=0,flags=0,priority=0,
                    alpha_test_threshold=0,material_class=0,unshaded=False,two_sided=False,
                    specularity=4,hdr_spec=1.5,hdr_emis=1.5,layers=layers)

    def render_pixel(self, record, folder):
        mat=viewer_materials.build(record,folder)
        bpy.ops.mesh.primitive_plane_add(size=2)
        obj=bpy.context.object;obj.data.uv_layers[0].name='uv0';obj.data.materials.append(mat)
        bpy.ops.object.camera_add(location=(0,0,3))
        scene=bpy.context.scene;scene.camera=bpy.context.object
        scene.camera.data.type='ORTHO';scene.camera.data.ortho_scale=3
        scene.render.engine='BLENDER_EEVEE';scene.view_settings.view_transform='Raw'
        scene.render.resolution_x=32;scene.render.resolution_y=32;scene.render.resolution_percentage=100
        scene.render.filepath=str(Path(folder)/'result.png')
        bpy.ops.render.render(write_still=True)
        image=bpy.data.images.load(scene.render.filepath,check_existing=False)
        image.colorspace_settings.name='Non-Color'
        return list(image.pixels)[(16*32+16)*4:(16*32+16)*4+3]

    def test_diffuse_alpha_is_team_mask_not_transparency(self):
        with tempfile.TemporaryDirectory() as folder:
            path=self.image(folder,'diffuse',(.2,.4,.6,.25))
            record=self.record({'diff':self.layer(path,1)});record['unshaded']=True
            actual=self.render_pixel(record,folder)
            expected=[a*.75+b*.25 for a,b in zip(viewer_materials.TEAM_COLOR,(.2,.4,.6))]
            for a,b in zip(actual,expected):self.assertAlmostEqual(a,b,delta=.015)

    def test_specular_uses_alpha_and_dxn_normal_uses_alpha_green(self):
        with tempfile.TemporaryDirectory() as folder:
            spec=self.image(folder,'spec',(.01,.02,.03,.4))
            normal=self.image(folder,'normal',(.95,.5,0,.5))
            record=self.record({'spec':self.layer(spec,2),'norm':self.layer(normal,0)})
            actual=self.render_pixel(record,folder)
            direction=(-.45,.65,.62);length=math.sqrt(sum(x*x for x in direction))
            light=tuple(x/length for x in direction)
            halfway=tuple(x+y for x,y in zip(light,(0,0,1)))
            hz=halfway[2]/math.sqrt(sum(x*x for x in halfway))
            expected=.4*1.5*hz**4
            for a in actual:self.assertAlmostEqual(a,expected,delta=.03)

    def test_lightmap_replaces_lighting_and_fresnel_inverted_keeps_facing_surface(self):
        with tempfile.TemporaryDirectory() as folder:
            diffuse=self.layer('',0);diffuse.update(constant=True,color=(.4,.3,.2,1.))
            light=self.layer('',0);light.update(constant=True,color=(.5,.5,.5,1.))
            diffuse.update(fresnel_type=2,fresnel_exponent=4.,fresnel_min=0.,fresnel_max_offset=1.)
            actual=self.render_pixel(self.record({'diff':diffuse,'light':light}),folder)
            for a,b in zip(actual,(.4,.3,.2)):self.assertAlmostEqual(a,b,delta=.015)

    def test_ao_affects_only_ambient_not_directional_diffuse(self):
        with tempfile.TemporaryDirectory() as folder:
            diffuse=self.layer('',0);diffuse.update(constant=True,color=(.3,.3,.3,1.))
            ao=self.layer('',2);ao.update(constant=True,color=(0.,0.,0.,0.))
            actual=self.render_pixel(self.record({'diff':diffuse,'ao':ao}),folder)
            ndl=.62/math.sqrt(.45**2+.65**2+.62**2)
            # Third camera-relative light also faces the plane.
            fill=.2/math.sqrt(.8**2+.2**2)
            expected=[.3*(ndl*c+fill*f) for c,f in zip((1.02,.98,.92),(.1,.1,.12))]
            for a,b in zip(actual,expected):self.assertAlmostEqual(a,b,delta=.02)

    def test_apply_is_model_scoped_and_keeps_names_and_previous_graph(self):
        path=ROOT/'docs/hyperion/hyperion.m3'
        if not path.exists():self.skipTest('Hyperion required')
        arm=import_model(path)
        other=import_model(path)
        old=next(o for o in arm.children if 'sc2_m3_region' in o).data.materials[0]
        other_materials=[slot.material for o in other.children for slot in o.material_slots]
        name=old.name
        self.assertEqual(viewer_materials.apply(arm),1)
        new=next(o for o in arm.children if 'sc2_m3_region' in o).data.materials[0]
        self.assertEqual(new.name,name)
        self.assertIn('before DDS',old.name)
        self.assertTrue(old.use_fake_user)
        self.assertEqual(viewer_materials.apply(arm),0)
        self.assertEqual(other_materials,[slot.material for o in other.children for slot in o.material_slots])
