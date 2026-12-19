"""Menus use real registered operators, correct targets and honest prerequisites."""
import unittest
from types import SimpleNamespace
import bpy
from blender_support import setup,import_model,DATA
from sc2_m3 import ui


class Layout:
    def __init__(self,items=None,enabled=True):
        self.items=items if items is not None else [];self.enabled=enabled
    def row(self,**kwargs):return Layout(self.items,self.enabled)
    column=box=split=row
    def label(self,**kwargs):self.items.append(('label',kwargs,self.enabled))
    def separator(self,**kwargs):pass
    def menu(self,name,**kwargs):self.items.append(('menu',name,self.enabled))
    def operator(self,name,**kwargs):
        rna=getattr(getattr(bpy.ops,name.split('.')[0]),name.split('.')[1]).get_rna_type()
        props=SimpleNamespace();self.items.append(('operator',name,self.enabled,props,kwargs));return props
    def operator_menu_enum(self,name,prop,**kwargs):
        self.operator(name,**kwargs)
    def prop(self,data,property,**kwargs):
        data.path_resolve(property);self.items.append(('prop',property,self.enabled))
    def context_pointer_set(self,name,value):self.items.append(('pointer',name,value))
    def template_list(self,*args,**kwargs):pass


class TestMenuWorkflow(unittest.TestCase):
    def setUp(self):setup()

    def test_material_controls_act_on_the_displayed_material(self):
        bpy.ops.mesh.primitive_cube_add();mesh=bpy.context.object
        first=bpy.data.materials.new('First');second=bpy.data.materials.new('Second')
        mesh.data.materials.append(first);mesh.data.materials.append(second)
        first['sc2_m3_flags']=0;second['sc2_m3_flags']=0
        self.assertEqual(bpy.ops.sc2_m3.material_flag(material=second.name,flag=8),{'FINISHED'})
        self.assertEqual(first['sc2_m3_flags'],0);self.assertEqual(second['sc2_m3_flags'],8)
        with bpy.context.temp_override(sc2_m3_material=second):
            bpy.ops.sc2_m3.material_blend(mode='2')
        self.assertNotIn('sc2_m3_blend_mode',first)
        self.assertEqual(second['sc2_m3_blend_mode'],2)

    def test_root_menu_available_without_model_and_export_disabled(self):
        from sc2_m3 import menus
        layout=Layout();menus.draw_category(layout,bpy.context,'export')
        controls={i[1]:i[2] for i in layout.items if i[0]=='operator'}
        self.assertFalse(controls['sc2_m3.export']);self.assertTrue(controls['sc2_m3.import'])
        layout=Layout();menus.SC2M3_MT_root.draw(SimpleNamespace(layout=layout),bpy.context)
        self.assertGreaterEqual(len([i for i in layout.items if i[0]=='menu']),10)

    def test_recovery_remains_available_without_selection(self):
        from sc2_m3 import menus,workflow_ui
        self.assertTrue(workflow_ui.SC2M3_PT_tools.poll(bpy.context))
        layout=Layout();menus.draw_category(layout,bpy.context,'utilities')
        self.assertTrue(any(i[0]=='operator' and i[1]=='sc2_m3.recover_export' and i[2] for i in layout.items))

    def test_fresh_rig_animation_creation_once_and_no_missing_properties(self):
        from sc2_m3 import animation_authoring_ui
        bpy.ops.object.armature_add();arm=bpy.context.object
        layout=Layout();ui._draw_animation(layout,bpy.context,arm);animation_authoring_ui.draw(layout,bpy.context,arm)
        ids=[i[1] for i in layout.items if i[0]=='operator']
        self.assertEqual(ids.count('sc2_m3.parameter_clip'),1)

    def test_plain_material_panel_and_named_targets(self):
        bpy.ops.mesh.primitive_cube_add();mesh=bpy.context.object
        for name in ('A','B'):
            mat=bpy.data.materials.new(name)
            if mat.node_tree is None:mat.use_nodes=True
            mesh.data.materials.append(mat)
        layout=Layout();ui._draw_materials(layout,bpy.context,None)
        pointers=[i[2].name for i in layout.items if i[0]=='pointer' and i[1]=='sc2_m3_material']
        self.assertEqual(pointers,['A','B'])
        flags=[i[3].material for i in layout.items if i[0]=='operator' and i[1]=='sc2_m3.material_flag']
        self.assertEqual(flags,['A']*3+['B']*3)

    def test_all_menu_items_reference_registered_operators_and_valid_properties(self):
        from sc2_m3 import menus,workflow_ui
        arm=import_model(DATA/'Marine.m3')
        for key,_ in menus.GROUPS:
            cls=bpy.types.Menu.bl_rna_get_subclass_py('SC2M3_MT_'+key)
            self.assertIsNotNone(cls,key)
            layout=Layout();cls.draw(SimpleNamespace(layout=layout,category=key),bpy.context)
            for item in layout.items:
                if item[0]!='operator':continue
                _,identifier,_,values,_=item
                rna=getattr(getattr(bpy.ops,identifier.split('.')[0]),identifier.split('.')[1]).get_rna_type()
                for property,value in vars(values).items():
                    self.assertIn(property,rna.properties,(identifier,property))
                    if rna.properties[property].type=='ENUM':
                        self.assertIn(value,rna.properties[property].enum_items.keys())
                if identifier in ('wm.call_panel','sc2_m3.open_panel'):
                    self.assertIsNotNone(bpy.types.Panel.bl_rna_get_subclass_py(values.name),values.name)
        for cls in workflow_ui.CLASSES:
            layout=Layout();cls.draw(SimpleNamespace(layout=layout),bpy.context)

    def test_animation_controls_do_not_duplicate_with_active_clip(self):
        from sc2_m3 import animation_authoring_ui
        arm=import_model(DATA/'Marine.m3')
        layout=Layout();ui._draw_animation(layout,bpy.context,arm);animation_authoring_ui.draw(layout,bpy.context,arm)
        ids=[i[1] for i in layout.items if i[0]=='operator']
        for identifier in ('sc2_m3.parameter_clip','sc2_m3.clip_manage','sc2_m3.clip_rename'):
            self.assertEqual(ids.count(identifier),1,identifier)

    def test_empty_effect_model_still_exposes_creation_menu(self):
        arm=import_model(DATA/'Marine.m3');layout=Layout();ui._draw_effects(layout,bpy.context,arm)
        self.assertTrue(any(i[0]=='menu' and i[1]=='SC2M3_MT_particles' for i in layout.items))

    def test_registration_cycle_does_not_duplicate_header_menu(self):
        from sc2_m3 import menus
        self.assertEqual(bpy.types.VIEW3D_MT_editor_menus.draw._draw_funcs.count(menus.draw_header),1)
        ui.unregister()
        self.assertNotIn(menus.draw_header,bpy.types.VIEW3D_MT_editor_menus.draw._draw_funcs)
        ui.register()
        self.assertEqual(bpy.types.VIEW3D_MT_editor_menus.draw._draw_funcs.count(menus.draw_header),1)

    def test_nested_helpers_and_modifier_only_mesh_resolve_the_model(self):
        bpy.ops.object.armature_add();arm=bpy.context.object
        parent=bpy.data.objects.new('Parent',None);bpy.context.scene.collection.objects.link(parent);parent.parent=arm
        child=bpy.data.objects.new('Child',None);bpy.context.scene.collection.objects.link(child);child.parent=parent
        bpy.context.view_layer.objects.active=child;self.assertIs(ui._model_object(bpy.context),arm)
        bpy.ops.mesh.primitive_cube_add();mesh=bpy.context.object
        mesh.modifiers.new('Skin','ARMATURE').object=arm
        self.assertIs(ui._model_object(bpy.context),arm)

    def test_node_inspector_has_only_selected_node_operations(self):
        from sc2_m3.blender import nodes
        arm=import_model(DATA/'Marine.m3');node=nodes.add(bpy.context,arm,'particle',arm.data.bones[0].name)
        bpy.context.view_layer.objects.active=node
        layout=Layout();ui._draw_nodes(layout,bpy.context,arm)
        ids=[i[1] for i in layout.items if i[0]=='operator']
        self.assertIn('sc2_m3.node_settings',ids);self.assertIn('sc2_m3.particle_mesh',ids)
        self.assertNotIn('sc2_m3.physics_preview',ids);self.assertNotIn('sc2_m3.turret_preview',ids)

    def test_commit_requires_directory_and_edit_mode_disables_export(self):
        from sc2_m3 import menus
        arm=import_model(DATA/'Marine.m3')
        for directory,enabled in (('',False),('E:/ExampleMod',True)):
            bpy.context.scene['sc2_m3_commit_path']=directory
            layout=Layout();menus.draw_category(layout,bpy.context,'commit')
            entry=next(i for i in layout.items if i[0]=='operator' and i[1]=='sc2_m3.export')
            self.assertEqual(entry[2],enabled)
        bpy.context.view_layer.objects.active=arm;bpy.ops.object.mode_set(mode='EDIT')
        try:
            layout=Layout();menus.draw_category(layout,bpy.context,'export')
            self.assertFalse(next(i[2] for i in layout.items if i[0]=='operator' and i[1]=='sc2_m3.export'))
        finally:bpy.ops.object.mode_set(mode='OBJECT')

    def test_workspace_tabs_and_contextual_node_inspector(self):
        from sc2_m3 import workflow_ui, editor_preview_ui
        from sc2_m3.blender import nodes
        arm=import_model(DATA/'Marine.m3')
        sidebar_ctx=SimpleNamespace(
            region=SimpleNamespace(type='UI'),
            scene=bpy.context.scene,
            active_object=arm,
            object=arm,
            mode='OBJECT',
            selected_objects=[arm],
            preferences=bpy.context.preferences,
        )
        panels={
            'overview':ui.SC2M3_PT_overview,
            'rig':ui.SC2M3_PT_rig,
            'helpers':workflow_ui.SC2M3_PT_helpers,
            'materials':ui.SC2M3_PT_materials,
            'textures':ui.SC2M3_PT_textures,
            'animation':ui.SC2M3_PT_animation,
            'effects':ui.SC2M3_PT_effects,
            'physics':workflow_ui.SC2M3_PT_physics,
            'behaviors':workflow_ui.SC2M3_PT_behaviors,
            'cameras':workflow_ui.SC2M3_PT_cameras,
            'export':ui.SC2M3_PT_export,
            'preview':editor_preview_ui.SC2M3_PT_editor_preview,
            'tools':workflow_ui.SC2M3_PT_tools,
        }
        expected={
            'MODEL':{'overview','rig','helpers'},
            'MATERIAL':{'materials','textures'},
            'ANIMATION':{'animation'},
            'NODES':{'effects','physics','behaviors','cameras'},
            'EXPORT':{'export','preview','tools'},
        }
        for tab,want in expected.items():
            bpy.context.scene.sc2_m3_ui_tab=tab
            shown={k for k,cls in panels.items() if cls.poll(sidebar_ctx)}
            self.assertEqual(shown,want,tab)
            self.assertFalse(ui.SC2M3_PT_nodes_panel.poll(sidebar_ctx))

        node=nodes.add(bpy.context,arm,'particle',arm.data.bones[0].name)
        bpy.context.view_layer.objects.active=node
        node_ctx=SimpleNamespace(
            region=SimpleNamespace(type='UI'),
            scene=bpy.context.scene,
            active_object=node,
            object=node,
            mode='OBJECT',
            selected_objects=[node],
            preferences=bpy.context.preferences,
        )
        bpy.context.scene.sc2_m3_ui_tab='MODEL'
        self.assertTrue(ui.SC2M3_PT_nodes_panel.poll(node_ctx))

        self.assertEqual(bpy.ops.sc2_m3.open_panel(name='SC2M3_PT_textures'),{'FINISHED'})
        self.assertEqual(bpy.context.scene.sc2_m3_ui_tab,'MATERIAL')

    def test_multi_material_selector_focuses_single_material_and_sidebar_draws(self):
        bpy.ops.mesh.primitive_cube_add();mesh=bpy.context.object
        for name in ('M1','M2','M3'):
            mat=bpy.data.materials.new(name);mesh.data.materials.append(mat)
        layout=Layout();ui._draw_materials(layout,bpy.context,None)
        pointers=[i[2].name for i in layout.items if i[0]=='pointer' and i[1]=='sc2_m3_material']
        self.assertEqual(len(pointers),1)
        self.assertEqual(bpy.ops.sc2_m3.ui_select_material(material='M3'),{'FINISHED'})
        layout=Layout();ui._draw_materials(layout,bpy.context,None)
        pointers=[i[2].name for i in layout.items if i[0]=='pointer' and i[1]=='sc2_m3_material']
        self.assertEqual(pointers,['M3'])
        bpy.context.scene.sc2_m3_material_show_all=True
        layout=Layout();ui._draw_materials(layout,bpy.context,None)
        pointers=[i[2].name for i in layout.items if i[0]=='pointer' and i[1]=='sc2_m3_material']
        self.assertEqual(pointers,['M1','M2','M3'])

        # Sidebar, textures, and preferences draw cleanly across states
        layout=Layout();ui.SC2M3_PT_sidebar.draw(SimpleNamespace(layout=layout),bpy.context)
        import_model(DATA/'Marine.m3')
        for cls in (ui.SC2M3_PT_sidebar,ui.SC2M3_PT_overview,ui.SC2M3_PT_rig,
                    ui.SC2M3_PT_materials,ui.SC2M3_PT_textures,ui.SC2M3_PT_animation,
                    ui.SC2M3_PT_effects,ui.SC2M3_PT_export):
            layout=Layout();cls.draw(SimpleNamespace(layout=layout),bpy.context)


if __name__=='__main__':unittest.main()
