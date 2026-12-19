"""Convert selected object hierarchies in isolated scenes as one file transaction."""
import re
from pathlib import Path
import bpy
from mathutils import Matrix
from . import archive,conversion,scene_model,exporter
from .export_transaction import ExportTransaction


def groups(roots):
    roots=list(dict.fromkeys(roots));selected=set(roots);result=[];names=set()
    for root in roots:
        parent=root.parent
        while parent is not None and parent not in selected:parent=parent.parent
        if parent is not None:continue
        name=root.name
        if (not name or re.search(r'[<>:"/\\|?*\x00-\x1f]',name) or name.endswith((' ','.'))
                or name.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}):
            raise ValueError('模型组名称不能用作文件名：'+name)
        if name.casefold() in names:raise ValueError('模型组输出名称重复：'+name)
        names.add(name.casefold());objects=[root]+list(root.children_recursive)
        meshes=[o for o in objects if o.type=='MESH'];arms=[o for o in objects if o.type=='ARMATURE']
        if not meshes:raise ValueError(name+'：模型组没有网格')
        if len(arms)>1:raise ValueError(name+'：每组最多包含一个骨架')
        arm=arms[0] if arms else None
        if arm is not None and archive.info(arm):raise ValueError(name+'：已转换的 M3 请使用模型导出功能')
        if any(scene_model.mesh_armature(m) not in (None,arm) for m in meshes):raise ValueError(name+'：网格绑定了组外骨架')
        result.append((root,objects,meshes,arm))
    if not result:raise ValueError('请选中模型组的根对象（空对象、骨架或网格）')
    return result


def convert(context,roots,directory,pivot=True,export_animation=True):
    if context.mode!='OBJECT':raise ValueError('请先切换到物体模式')
    plans=groups(roots);folder=Path(bpy.path.abspath(directory)).resolve()
    if not folder.is_dir():raise ValueError('请选择已存在的输出目录')
    for root,objects,meshes,arm in plans:
        conversion.validate(context,arm,meshes,str(folder/(root.name+'.m3')),export_animation)
        for obj in objects:
            if obj.type not in ('EMPTY','MESH','ARMATURE'):raise ValueError(root.name+'：普通模型组只接受网格、骨架和空对象')
            if obj.type!='ARMATURE' and (obj.animation_data or obj.constraints):
                raise ValueError(obj.name+'：请先把对象动画/约束烘焙到骨架')
    outputs=[]
    with ExportTransaction() as transaction:
        for root,objects,meshes,arm in plans:
            undo_start=len(transaction.undo)
            collections=('objects','meshes','armatures','materials','actions','images','texts','collections')
            before={name:set(getattr(bpy.data,name)) for name in collections}
            temporary=bpy.data.scenes.new('SC2 Batch Conversion')
            try:
                for key,value in context.scene.items():
                    if key.startswith('sc2_m3_'):temporary[key]=value
                temporary.render.fps=context.scene.render.fps;temporary.render.fps_base=context.scene.render.fps_base
                temporary.frame_start=context.scene.frame_start;temporary.frame_end=context.scene.frame_end
                copies={};materials={};actions={};images={}
                for source in objects:
                    obj=source.copy();copies[source]=obj;temporary.collection.objects.link(obj)
                    if source.data is not None:obj.data=source.data.copy()
                    if obj.animation_data:
                        data=obj.animation_data
                        # Active action edits on the disposable model must not touch the source action.
                        if data.action:
                            action=data.action;slot=data.action_slot
                            if action not in actions:actions[action]=action.copy()
                            data.action=actions[action]
                            if slot:data.action_slot=next(s for s in data.action.slots if s.identifier==slot.identifier)
                        if data.nla_tracks:raise ValueError(source.name+'：批量转换前请将 NLA 片段整理为独立动作')
                    if source.type=='MESH':
                        for i,slot in enumerate(source.material_slots):
                            if slot.material:
                                if slot.material not in materials:
                                    material=slot.material.copy();materials[slot.material]=material
                                    if material.node_tree:
                                        for node in material.node_tree.nodes:
                                            if node.type=='TEX_IMAGE' and node.image:
                                                if node.image not in images:images[node.image]=node.image.copy()
                                                node.image=images[node.image]
                                obj.material_slots[i].material=materials[slot.material]
                offset=Matrix.Translation(-root.matrix_world.translation) if pivot else Matrix.Identity(4)
                for source,obj in copies.items():
                    obj.parent=copies.get(source.parent);obj.matrix_world=offset@source.matrix_world
                    for mod in obj.modifiers:
                        if mod.type=='ARMATURE' and mod.object:mod.object=copies[mod.object]
                    for bone in obj.pose.bones if obj.type=='ARMATURE' else ():
                        for constraint in bone.constraints:
                            if hasattr(constraint,'target') and constraint.target:
                                if constraint.target not in copies:raise ValueError(source.name+'：约束目标位于模型组以外')
                                constraint.target=copies[constraint.target]
                with context.temp_override(scene=temporary,view_layer=temporary.view_layers[0]):
                    targets=[copies[m] for m in meshes];owner=copies.get(arm)
                    context.view_layer.update()
                    if owner is None:owner=scene_model.ensure_armature(context,targets,name=root.name)
                    path=folder/(root.name+'.m3')
                    scene_model.prepare_archive(owner,str(path),selected=targets,export_animation=export_animation)
                    document=exporter.prepare_document(context,owner,transaction)
                    exporter.finish_document(context,owner,document,str(path),transaction)
                    outputs.append(str(path))
            finally:
                try:
                    for restore in reversed(transaction.undo[undo_start:]):restore()
                finally:
                    del transaction.undo[undo_start:]
                    bpy.data.scenes.remove(temporary)
                    for name in collections:
                        blocks=getattr(bpy.data,name)
                        for block in set(blocks)-before[name]:blocks.remove(block,do_unlink=True)
    return outputs
