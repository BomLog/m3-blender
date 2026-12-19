"""Stable authoring fingerprints; evaluated timeline values are not edits."""
import hashlib
import bpy
from . import animations,scene_model,parameter_animation


def signature(arm):
    def plain(value):
        if hasattr(value,'to_dict'):return value.to_dict()
        if hasattr(value,'to_list'):return value.to_list()
        return value
    def properties(obj):
        return [(k,plain(obj[k])) for k in sorted(obj.keys())
                if k.startswith('sc2_m3_') and not k.startswith(parameter_animation.PREFIX)
                and k not in ('sc2_m3_source','sc2_m3_actions','sc2_m3_action_ids',
                    'sc2_m3_material_preview_error','sc2_m3_node_preview_error','sc2_m3_spline_preview_error','sc2_m3_viewer_appearance')]
    objects=[]
    for obj in [arm]+sorted(arm.children,key=lambda o:o.name):
        actions=[]
        for action,slot in animations.model_actions(obj):
            curves=[(c.data_path,c.array_index,c.mute,c.extrapolation,
                [(tuple(p.co),tuple(p.handle_left),tuple(p.handle_right),p.interpolation,p.easing,p.amplitude,p.back,p.period) for p in c.keyframe_points],
                [[(p.identifier,repr(getattr(m,p.identifier))) for p in m.bl_rna.properties
                  if p.type not in ('POINTER','COLLECTION')] for m in c.modifiers])
                for c in scene_model._curves_of(action,slot)]
            actions.append((action.name,properties(action),curves))
        active=obj.animation_data.action if obj.animation_data else None
        basis=tuple(v for row in obj.matrix_basis for v in row) if not actions else None
        uv_names=tuple(layer.name for layer in obj.data.uv_layers) if obj.type=='MESH' else ()
        objects.append((obj.name,properties(obj),actions,active.name if active else None,basis,uv_names))
    materials=[]
    for mat in scene_model._materials_of(scene_model.candidate_meshes(arm)):
        images=[(n.name,n.image.filepath,n.image.is_dirty) for n in mat.node_tree.nodes
                if n.type=='TEX_IMAGE' and n.image] if mat.node_tree else []
        scalars=[(n.name,[(s.name,tuple(s.default_value) if hasattr(s.default_value,'__len__') else s.default_value)
                  for s in n.inputs if not s.is_linked and hasattr(s,'default_value')])
                  for n in mat.node_tree.nodes if n.type in ('BSDF_PRINCIPLED','MAPPING','VALUE','RGB')] if mat.node_tree else []
        materials.append((mat.name,properties(mat),[] if mat.get('sc2_m3_material_preview_base') else (images,scalars)))
    scene=bpy.context.scene
    return hashlib.sha256(repr((objects,materials,scene.render.fps,scene.render.fps_base)).encode()).hexdigest()
