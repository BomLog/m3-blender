"""SRIB geometry, endpoint dynamics and persistent RGBA animation baking."""
import math
import os
import hashlib
import json
import bpy
from mathutils import Matrix, Vector
from ..core import anim_sampling as sampling, animations, effects, materials
from . import archive, particle_preview, particle_bake, spline_dynamics as dynamics

GENERATED = 'sc2_m3_spline_geometry'
PREVIEW = 'sc2_m3_spline_preview'
_previews = []
_watchers = {}
_refreshing = False


def value(entry, field, clip, ms):
    return sampling.reference_value(getattr(entry, field), clip, ms)


def rgba(color):
    # Both COL structs and sdcc track tuples carry byte channels, including
    # values interpolated between two keys. Do not infer units from brightness.
    if hasattr(color, 'r'):
        return tuple(getattr(color, c)/255. for c in 'rgba')
    return tuple(float(channel)/255. for channel in color)


def handle(entry, matrix, clip, ms, field, direction=(0., 0., 1.)):
    yaw = float(value(entry, 'yaw', clip, ms))
    pitch = float(value(entry, 'pitch', clip, ms))
    direction = Vector(direction)
    if direction.length < 1e-8:direction = Vector((0., 0., 1.))
    direction.normalize()
    rotation = Matrix.Rotation(pitch, 3, 'Y') @ Matrix.Rotation(yaw, 3, 'X')
    return matrix.to_3x3() @ (rotation @ direction) * float(value(entry, field, clip, ms))


def centerline(doc, ribbon, matrices, clip, ms, segments=16, up=(0.,0.,1.), external=()):
    if not 2 <= segments <= 128:raise ValueError('每段采样数需要在 2–128 之间')
    def matrix(index):
        if index not in matrices:raise ValueError(f'样条控制点缺少骨骼矩阵：{index}')
        return Matrix(matrices[index])
    base = matrix(ribbon.bone)
    anchors = [(base.translation, handle(ribbon, base, clip, ms, 'speed'))]
    controls = list(doc[ribbon.spline])
    for point in controls:
        transform = matrix(point.bone)
        offset = Vector(tuple(getattr(point.emission_offset, axis) for axis in 'xyz'))
        direction = tuple(getattr(point.emission_vector, axis) for axis in 'xyz')
        anchors.append((transform @ offset, handle(point, transform, clip, ms, 'velocity', direction)))
    offsets = dynamics.endpoint_offsets(doc,ribbon,matrices,clip,ms,up,external)
    anchors = [(position+offset, direction) for (position,direction),offset in zip(anchors,offsets)]
    points = []
    for index, ((a, ah), (b, bh)) in enumerate(zip(anchors, anchors[1:])):
        # SRIB stores the speed multipliers for the two ends of this segment.
        # The Max importer also reconstructs endpoint speed as velocity * end_fac.
        point = controls[index]
        ah = ah * float(value(point, 'velocity_base_fac', clip, ms))
        bh = bh * float(value(point, 'velocity_end_fac', clip, ms))
        for step in range(segments+1):
            if index and step == 0:continue
            t = step/segments; s = 1.-t
            points.append(a*s**3 + (a+ah)*(3*s*s*t) + (b-bh)*(3*s*t*t) + b*t**3)
    if not all(math.isfinite(v) for point in points for v in point):
        raise ValueError('样条参数产生了非有限坐标')
    return points


def surface(doc, ribbon, matrices, clip, ms, segments=16, viewer=None, up=(0.,0.,1.), external=(), space=None):
    points = centerline(doc, ribbon, matrices, clip, ms, segments, up, external)
    factors = dynamics.length_factors(points)
    kind = int(ribbon.ribbon_type)
    if kind not in (0, 1, 2, 3):raise ValueError('暂不支持该样条截面类型')
    sides = max(3, min(32, int(ribbon.sides) or 6))
    ring = 2 if kind < 2 else sides*(2 if kind == 3 else 1)
    widths = sampling.as_vec(value(ribbon, 'scale', clip, ms))
    colors = [rgba(value(ribbon, field, clip, ms))
              for field in ('color_base', 'color_mid', 'color_tip')]
    elapsed=max(0.,(ms-getattr(clip,'start_ms',0))/1000)
    expired=int(ribbon.cull_method)==0 and elapsed>=max(0.,float(value(ribbon,'lifespan',clip,ms)))
    if expired:
        points=[points[0].copy() for _ in points];widths=(0.,0.,0.)
        colors=[(c[0],c[1],c[2],0.) for c in colors]
    vertices, faces, uvs, vertex_colors, ring_colors = [], [], [], [], []
    previous_side = Vector((1., 0., 0.))
    noise_space = Matrix.Identity(4) if space is None else space
    noise_inverse = noise_space.inverted()
    for i, point in enumerate(points):
        tangent = points[min(i+1,len(points)-1)] - points[max(0,i-1)]
        if tangent.length < 1e-8:tangent = Vector((0., 0., 1.))
        tangent.normalize()
        if kind == 0 and viewer is not None:
            side = (Vector(viewer)-point).cross(tangent)
        else:
            side = previous_side - tangent*previous_side.dot(tangent)
        if side.length < 1e-8:
            axis = min((Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1))), key=lambda a:abs(a.dot(tangent)))
            side = axis.cross(tangent)
        side.normalize();previous_side = side
        up = tangent.cross(side).normalized()
        factor = factors[i]
        width = abs(dynamics.ramp(widths, factor, ribbon.scale_anim_mid))
        color = tuple(dynamics.ramp([c[channel] for c in colors], factor,
                      ribbon.alpha_anim_mid if channel == 3 else ribbon.color_anim_mid)
                      for channel in range(4))
        ring_colors.append(color)
        # The manual applies displacement after the tangent frame is generated.
        seconds = max(0., (ms-getattr(clip, 'start_ms', 0.))/1000.)
        displaced = point + noise_space.to_3x3() @ dynamics.noise_offset(
            ribbon, noise_inverse @ point, factor, seconds)
        for j in range(ring):
            if kind < 2:offset = side * (width if j else -width)
            else:
                angle=2*math.pi*j/ring
                radius=width*(max(0.,min(1.,ribbon.star_ratio)) if kind==3 and j%2 else 1.)
                offset=(side*math.cos(angle)+up*math.sin(angle))*radius
            vertices.append(tuple(displaced+offset));vertex_colors.append(color)
        if i:
            for j in range(1 if kind<2 else ring):
                k=(j+1)%ring
                faces.append(((i-1)*ring+j,(i-1)*ring+k,i*ring+k,i*ring+j))
                u0=j/(ring if kind>=2 else 1);u1=(j+1)/(ring if kind>=2 else 1)
                uvs.extend(((u0,factors[i-1]),(u1,factors[i-1]),
                            (u1,factor),(u0,factor)))
    return dict(vertices=vertices, faces=faces, uvs=uvs,
                colors=[vertex_colors[index] for face in faces for index in face],
                ring_colors=ring_colors, ring_size=ring)


def context_data(armature):
    doc=particle_preview.built_document(armature)
    if doc is None:raise ValueError('请先转换或导入 M3')
    ribbons=[(i,r) for i,r in enumerate(doc[doc.model.ribbons]) if r.spline.entries]
    if not ribbons:raise ValueError('模型没有样条丝带控制点')
    return doc,ribbons,[animations.text_of(doc[b.name]) for b in doc[doc.model.bones]]


def material_uv_frame(obj,doc,ribbon,clip,ms,frame=None):
    """Sample scroll/rotation/flipbook; baked node keys persist after reopening."""
    records=materials.read_materials(doc)
    record=next((r for r in records if r['index']==ribbon.material_reference_index and r['type']==1),None)
    if record is None or not obj.data.materials:return
    graph=obj.data.materials[0].node_tree
    for slot,layer in record['layers'].items():
        node=graph.nodes.get('SC2_UV_'+slot)
        if node is None:continue
        entry=doc[layer['reference_index']][0]
        offset=sampling.as_vec(value(entry,'uv_offset',clip,ms),2)
        tiling=sampling.as_vec(value(entry,'uv_tiling',clip,ms),2)
        angle=sampling.as_vec(value(entry,'uv_angle',clip,ms),3)
        cols=max(1,int(layer.get('flipbook_cols',1)));rows=max(1,int(layer.get('flipbook_rows',1)))
        cell=int(value(entry,'uv_flipbook_frame',clip,ms))%(cols*rows)
        for key,values in (('Location',(offset[0]+cell%cols/cols,offset[1]+cell//cols/rows,0)),
                           ('Scale',(tiling[0]/cols,tiling[1]/rows,1)),('Rotation',angle)):
            node.inputs[key].default_value=values
            if frame is not None:node.inputs[key].keyframe_insert('default_value',frame=frame)


def sample(doc, ribbon, armature, names, segments, viewer):
    clip=particle_preview.current_clip(doc,armature)
    ms=bpy.context.scene.frame_current_final/particle_bake.scene_fps()*1000.
    matrices=particle_preview._update_matrices(armature,names)
    up = armature.matrix_world.to_3x3() @ Vector((0.,0.,1.))
    external = []
    if ribbon.world_forces:
        for other in bpy.context.scene.objects:
            if other == armature or other.type != 'ARMATURE' or not archive.info(other):
                continue
            source = particle_preview.built_document(other)
            if source is None or not source.model.forces.entries:
                continue
            other_names = [animations.text_of(source[b.name]) for b in source[source.model.bones]]
            external.append((source,particle_preview.current_clip(source,other),
                             particle_preview._update_matrices(other,other_names)))
    result=surface(doc,ribbon,matrices,clip,ms,segments,viewer,up,external,armature.matrix_world)
    # Store armature-local vertices, so later object transforms are applied once.
    inverse=armature.matrix_world.inverted()
    result['vertices']=[tuple(inverse @ Vector(p)) for p in result['vertices']]
    return result


def geometry_material(record, model_dir):
    """Simple textured RGBA material, deliberately separate from game shading."""
    layers = record.get('layers') or []
    texture = layers[0].get('texture', '') if layers else ''
    identity = json.dumps([record.get('name'), texture, model_dir], ensure_ascii=True)
    name = 'SplineGeometry_' + hashlib.sha256(identity.encode()).hexdigest()[:16]
    material = bpy.data.materials.get(name)
    if material is not None:
        return material
    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    material.surface_render_method = 'BLENDED'
    graph = material.node_tree
    graph.nodes.clear()
    output = graph.nodes.new('ShaderNodeOutputMaterial')
    emission = graph.nodes.new('ShaderNodeEmission')
    transparent = graph.nodes.new('ShaderNodeBsdfTransparent')
    mix = graph.nodes.new('ShaderNodeMixShader')
    color = graph.nodes.new('ShaderNodeVertexColor')
    color.layer_name = 'Col'
    rgb, alpha = color.outputs['Color'], color.outputs['Alpha']
    resolved = materials.resolve_texture(texture, model_dir) if texture else None
    if resolved:
        try:
            image = bpy.data.images.load(str(resolved), check_existing=True)
        except (RuntimeError, ValueError):
            image = None
        if image:
            tex = graph.nodes.new('ShaderNodeTexImage')
            tex.image = image
            tint = graph.nodes.new('ShaderNodeMixRGB')
            tint.blend_type = 'MULTIPLY'
            tint.inputs[0].default_value = 1.
            graph.links.new(rgb, tint.inputs[1])
            graph.links.new(tex.outputs['Color'], tint.inputs[2])
            coverage = graph.nodes.new('ShaderNodeMath')
            coverage.operation = 'MULTIPLY'
            graph.links.new(alpha, coverage.inputs[0])
            graph.links.new(tex.outputs['Alpha'], coverage.inputs[1])
            rgb, alpha = tint.outputs[0], coverage.outputs[0]
    graph.links.new(rgb, emission.inputs['Color'])
    graph.links.new(alpha, mix.inputs[0])
    graph.links.new(transparent.outputs[0], mix.inputs[1])
    graph.links.new(emission.outputs[0], mix.inputs[2])
    graph.links.new(mix.outputs[0], output.inputs['Surface'])
    return material


def make_object(context,armature,doc,index,result,preview):
    mesh=bpy.data.meshes.new(f'Spline_{index:02d}')
    mesh.from_pydata(result['vertices'],[],result['faces']);mesh.update()
    mesh.uv_layers.new(name='UVMap').data.foreach_set('uv',[v for uv in result['uvs'] for v in uv])
    mesh.color_attributes.new(name='Col',type='FLOAT_COLOR',domain='CORNER').data.foreach_set(
        'color',[v for color in result['colors'] for v in color])
    material_index=doc[doc.model.ribbons][index].material_reference_index
    material=effects.effect_material_info(doc).get(material_index,{})
    info=archive.info(armature) or {}
    records=materials.read_materials(doc)
    record=next((r for r in records if r['index']==material_index and r['type']==1),None)
    if record:
        from . import viewer_materials
        record=dict(record);record.update(vertex_color=True,vertex_alpha=True)
        if record['blend_mode']==0:record['blend_mode']=1
        mat=bpy.data.materials.new('Spline '+record['name'])
        try:viewer_materials.build(record,os.path.dirname(info.get('path','')),target=mat)
        except viewer_materials.MissingTextureError as error:
            # Geometry editing remains possible before dependencies are extracted.
            # Keep the missing-resource warning on the visible preview material.
            bpy.data.materials.remove(mat)
            mat=geometry_material(material,os.path.dirname(info.get('path','')))
            mat['sc2_m3_missing_texture']=str(error)
            print('SC2 M3 样条临时材质：'+str(error))
        mesh.materials.append(mat)
        mesh.uv_layers.new(name='uv0').data.foreach_set('uv',[v for uv in result['uvs'] for v in uv])
    else:mesh.materials.append(geometry_material(material, os.path.dirname(info.get('path',''))))
    obj=bpy.data.objects.new(mesh.name,mesh);context.collection.objects.link(obj)
    obj.parent=armature;obj[GENERATED]=True
    obj[PREVIEW]=preview;obj.hide_render=preview
    return obj


def bake_colors(obj, poses, frames):
    """Packed RGBA atlas + stepped material keys; no runtime handler required."""
    # Keep a separate material per object/bake: two ribbons may share a texture
    # but have different animation, ring counts, or sampling ranges.
    material = obj.data.materials[0].copy()
    obj.data.materials[0] = material
    width, height = len(poses[0]['ring_colors']), len(frames)
    data = bpy.data.images.new(obj.name+'_RGBA', width=width, height=height,
                               alpha=True, float_buffer=True)
    data.colorspace_settings.name = 'Non-Color'
    data.alpha_mode = 'CHANNEL_PACKED'
    data.pixels.foreach_set([v for pose in poses for color in pose['ring_colors'] for v in color])
    data.pack()
    graph = material.node_tree
    texture = graph.nodes.new('ShaderNodeTexImage')
    texture.name = 'SplineColours'
    texture.image = data
    texture.interpolation = 'Linear'
    texture.extension = 'EXTEND'
    uv = obj.data.uv_layers.new(name='SplineColourPosition')
    ring = poses[0]['ring_size']
    uv.data.foreach_set('uv', [v for loop in obj.data.loops
                              for v in ((loop.vertex_index//ring+.5)/width, 0.)])
    obj.data.uv_layers.active = obj.data.uv_layers['UVMap']
    coords = graph.nodes.new('ShaderNodeUVMap')
    coords.uv_map = uv.name
    separate = graph.nodes.new('ShaderNodeSeparateXYZ')
    combine = graph.nodes.new('ShaderNodeCombineXYZ')
    combine.name = 'SplineColourFrame'
    graph.links.new(coords.outputs['UV'], separate.inputs[0])
    graph.links.new(separate.outputs['X'], combine.inputs['X'])
    graph.links.new(combine.outputs[0], texture.inputs['Vector'])
    for row, frame in enumerate(frames):
        combine.inputs['Y'].default_value = (row+.5)/height
        combine.inputs['Y'].keyframe_insert('default_value', frame=frame)
    animation = graph.animation_data
    bag = animation.action.layers[0].strips[0].channelbag(animation.action_slot)
    for curve in bag.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = 'CONSTANT'
    color = next(n for n in graph.nodes if n.bl_idname == 'ShaderNodeVertexColor')
    for link in list(graph.links):
        if link.from_node == color:
            graph.links.new(texture.outputs[link.from_socket.name], link.to_socket)
    graph.nodes.remove(color)


def clear_preview(armature=None):
    for obj in list(bpy.data.objects):
        if obj.get(PREVIEW) and (armature is None or obj.parent==armature):
            mesh=obj.data;bpy.data.objects.remove(obj,do_unlink=True)
            if mesh.users==0:bpy.data.meshes.remove(mesh)
    _previews[:]=[item for item in _previews if armature is not None and item[0]!=armature]
    for key,state in list(_watchers.items()):
        if armature is None or state[0]==armature:del _watchers[key]
    if not _watchers and not _refreshing and bpy.app.timers.is_registered(refresh_previews):
        bpy.app.timers.unregister(refresh_previews)


def preview_signature(armature):
    """Authoring inputs only: evaluated frame values must not trigger exports."""
    from . import animations as blender_anim, scene_model, nodes, spline_authoring, parameter_animation
    def plain(value):
        if hasattr(value,'to_dict'):return value.to_dict()
        if hasattr(value,'to_list'):return value.to_list()
        return value
    objects=[]
    for obj in armature.children:
        if spline_authoring.supported(obj) or obj.get(nodes.NODE_PROP)=='force' or 'sc2_m3_force' in obj:
            objects.append((obj.name,[(key,plain(obj[key])) for key in sorted(obj.keys())
                                     if key.startswith('sc2_m3_')]))
    actions=[]
    for action,slot in blender_anim.model_actions(armature):
        curves=[]
        for curve in scene_model._curves_of(action,slot):
            if not curve.data_path.startswith('["'+parameter_animation.PREFIX):continue
            keys=[(tuple(p.co),tuple(p.handle_left),tuple(p.handle_right),p.interpolation,
                   p.easing,p.amplitude,p.back,p.period) for p in curve.keyframe_points]
            curves.append((curve.data_path,curve.array_index,curve.mute,curve.extrapolation,keys))
        actions.append((action.name,[(key,plain(action[key])) for key in sorted(action.keys())
                                    if key.startswith('sc2_m3_')],curves))
    scene=bpy.context.scene
    data=(sorted(objects),actions,armature.get(parameter_animation.BINDINGS),
          scene.render.fps,scene.render.fps_base)
    return hashlib.sha256(repr(data).encode()).hexdigest()


def preview(context,armature,segments=16):
    doc,ribbons,names=context_data(armature)
    viewer=particle_bake._view_point(context)
    return _replace_preview(context,armature,doc,ribbons,names,segments,viewer)


def _replace_preview(context,armature,doc,ribbons,names,segments,viewer):
    results=[sample(doc,r,armature,names,segments,viewer) for _,r in ribbons]
    clear_preview(armature)
    objects=[]
    for (index,ribbon),result in zip(ribbons,results):
        obj=make_object(context,armature,doc,index,result,True);objects.append(obj)
        _previews.append((armature,obj,doc,ribbon,names,segments,viewer))
    if update_preview not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(update_preview)
    if reset_preview_cache not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(reset_preview_cache)
    _watchers[armature.as_pointer()]=(armature,preview_signature(armature),segments,viewer)
    if not bpy.app.timers.is_registered(refresh_previews):
        bpy.app.timers.register(refresh_previews,first_interval=.35)
    return objects


def refresh_previews():
    """Debounced UI refresh, including edits made while the timeline is stopped."""
    global _refreshing
    if _refreshing:return .35
    _refreshing=True
    try:
        for key,state in list(_watchers.items()):
            armature,previous,segments,viewer=state
            try:
                if armature.name not in bpy.data.objects:
                    _watchers.pop(key,None);continue
                signature=preview_signature(armature)
                if signature==previous:continue
                # Retain the last valid geometry on failure; retry on the next edit.
                _watchers[key]=(armature,signature,segments,viewer)
                doc=particle_preview.built_document(armature)
                ribbons=[(i,r) for i,r in enumerate(doc[doc.model.ribbons]) if r.spline.entries] if doc else []
                if not ribbons:
                    clear_preview(armature);continue
                names=[animations.text_of(doc[b.name]) for b in doc[doc.model.bones]]
                _replace_preview(bpy.context,armature,doc,ribbons,names,segments,viewer)
                if 'sc2_m3_spline_preview_error' in armature:del armature['sc2_m3_spline_preview_error']
            except ReferenceError:
                _watchers.pop(key,None)
            except (ValueError,RuntimeError,KeyError) as error:
                armature['sc2_m3_spline_preview_error']=str(error)
    finally:
        _refreshing=False
    update_preview(bpy.context.scene)
    return .35 if _watchers else None


@bpy.app.handlers.persistent
def reset_preview_cache(_unused):
    _previews.clear()
    _watchers.clear()


@bpy.app.handlers.persistent
def update_preview(scene, depsgraph=None):
    if _refreshing:return
    for item in list(_previews):
        armature,obj,doc,ribbon,names,segments,viewer=item
        try:
            if armature.get('sc2_m3_spline_preview_error'):continue
            if obj.name not in bpy.data.objects or armature.name not in bpy.data.objects:
                _previews.remove(item);continue
            current_viewer=particle_bake._view_point(bpy.context)
            if current_viewer is None and not bpy.app.background:
                for window in bpy.context.window_manager.windows:
                    for area in window.screen.areas:
                        if area.type=='VIEW_3D':current_viewer=area.spaces.active.region_3d.view_matrix.inverted().translation
            result=sample(doc,ribbon,armature,names,segments,current_viewer if current_viewer is not None else viewer)
            material_uv_frame(obj,doc,ribbon,particle_preview.current_clip(doc,armature),scene.frame_current_final/particle_bake.scene_fps()*1000)
            obj.data.vertices.foreach_set('co',[v for p in result['vertices'] for v in p])
            obj.data.color_attributes['Col'].data.foreach_set('color',[v for c in result['colors'] for v in c])
            obj.data.update()
        except ReferenceError:
            _previews.remove(item)
        except (ValueError, RuntimeError) as error:
            obj['sc2_m3_spline_preview_error'] = str(error)
            print(f'SC2 M3 spline preview stopped: {error}')
            _previews.remove(item)


def bake(context,armature,start=None,end=None,step=1,segments=16):
    if start is None or end is None:start,end=particle_bake._clip_frames(armature)
    if end<start or step<1 or not 2<=segments<=128:raise ValueError('烘焙帧范围、步长或采样数无效')
    frame_count = (end-start)//step + 1 + bool((end-start)%step)
    doc,ribbons,names=context_data(armature)
    # Bound allocation before sampling; topology is fixed for shape-key animation.
    estimate=sum((len(doc[r.spline])*segments+1)*(2 if r.ribbon_type<2 else
                 max(3,min(32,int(r.sides) or 6))*(2 if r.ribbon_type==3 else 1)) for _,r in ribbons)*frame_count
    if estimate>5_000_000:raise ValueError('烘焙网格过大，请增加步长或减少采样数/帧数')
    if frame_count>16384 or any(len(doc[r.spline])*segments+1>16384 for _,r in ribbons):
        raise ValueError('颜色动画图集过大，请增加步长或减少采样数/控制点')
    frames=list(range(start,end+1,step))
    if frames[-1]!=end:frames.append(end)
    viewer=particle_bake._view_point(context)
    original=(context.scene.frame_current,context.scene.frame_subframe)
    samples=[[] for _ in ribbons]
    try:
        for frame in frames:
            context.scene.frame_set(frame);context.view_layer.update()
            for output,(_,ribbon) in zip(samples,ribbons):
                output.append(sample(doc,ribbon,armature,names,segments,viewer))
    finally:
        context.scene.frame_set(original[0],subframe=original[1])
    result=[]
    for (index,_ribbon),poses in zip(ribbons,samples):
        obj=make_object(context,armature,doc,index,poses[0],False)
        obj.shape_key_add(name='Basis',from_mix=False)
        for frame,pose in zip(frames,poses):
            key=obj.shape_key_add(name=f'f{frame}',from_mix=False)
            key.data.foreach_set('co',[v for p in pose['vertices'] for v in p]);key.value=0.
        particle_bake._animate_shape_keys(obj,frames)
        bake_colors(obj, poses, frames)
        clip=particle_preview.current_clip(doc,armature)
        for frame in frames:material_uv_frame(obj,doc,_ribbon,clip,frame/particle_bake.scene_fps()*1000,frame)
        result.append(obj)
    context.scene.frame_set(original[0],subframe=original[1])
    return result


def unregister():
    if update_preview in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(update_preview)
    if reset_preview_cache in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(reset_preview_cache)
    _previews.clear()
    _watchers.clear()
    if bpy.app.timers.is_registered(refresh_previews):
        bpy.app.timers.unregister(refresh_previews)
