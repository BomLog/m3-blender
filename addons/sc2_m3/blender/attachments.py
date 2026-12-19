# -*- coding: utf-8 -*-
"""Attachment point helpers and bone display styling.

Each M3 attachment point becomes an empty parented to its bone, so it follows
the animation like it does in game.  Blender places bone-parented children at
the bone *tail*, so the empty is offset by the bone length to sit on the head,
which is the bone origin the game attaches to.
"""

import bpy

from ..core import attachments as core_attachments

ATTACHMENT_INDEX_PROP = 'sc2_m3_attachment'
SHOW_ATTACHMENTS_PROP = 'sc2_m3_show_attachments'
ATTACHMENT_BONE_COLOR_PROP = 'sc2_m3_attachment_bone_color'
ATTACHMENT_BONE_COLOR_CUSTOM_PROP = 'sc2_m3_attachment_bone_color_custom'
DEFAULT_ATTACHMENT_BONE_COLOR = (0.12, 0.78, 0.16)

#: bone colour palettes (theme slots) used for the different bone roles
COLOR_SKINNED = 'THEME01'
COLOR_HELPER = 'THEME04'
COLOR_ATTACHMENT = 'THEME03'


def _display_size(armature):
    longest = 0.0
    for bone in armature.data.bones:
        longest = max(longest, bone.length)
    return max(0.02, min(0.25, longest * 0.35))


def _collection(context, armature):
    name = f'{armature.name}_refs'
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
        context.scene.collection.children.link(collection)
    return collection


def create_attachments(context, doc, armature, bone_names):
    """Create one empty per attachment point. Returns the empties."""
    records = core_attachments.read_attachments(doc)
    if not records:
        return []

    collection = _collection(context, armature)
    size = _display_size(armature)
    created = []

    for record in records:
        bone_index = record['bone']
        if not 0 <= bone_index < len(bone_names):
            continue
        bone_name = bone_names[bone_index]
        bone = armature.data.bones.get(bone_name)
        if bone is None:
            continue

        empty = bpy.data.objects.new(record['name'] or f'Attachment_{record["index"]}', None)
        empty.empty_display_type = 'ARROWS'
        empty.empty_display_size = size
        empty.show_name = True
        empty.show_in_front = True
        empty[ATTACHMENT_INDEX_PROP] = record['index']
        empty['sc2_m3_bone'] = bone_name

        collection.objects.link(empty)
        empty.parent = armature
        empty.parent_type = 'BONE'
        empty.parent_bone = bone_name
        # bone parenting anchors at the tail; move onto the head
        empty.location = (0.0, -bone.length, 0.0)

        created.append(empty)

    if hasattr(armature, SHOW_ATTACHMENTS_PROP):
        setattr(armature, SHOW_ATTACHMENTS_PROP, True)
    return created


def attachment_objects(armature):
    """Every attachment empty belonging to ``armature``, in file order."""
    objects = [obj for obj in bpy.data.objects
               if obj.parent == armature and ATTACHMENT_INDEX_PROP in obj]
    objects.sort(key=lambda obj: obj[ATTACHMENT_INDEX_PROP])
    return objects


def set_visible(armature, visible):
    view_layer = getattr(bpy.context, 'view_layer', None)
    for obj in attachment_objects(armature):
        if visible:
            ensure_visible(obj, view_layer=view_layer)
            obj.hide_render = False
        else:
            obj.hide_viewport = True
            obj.hide_render = True
            try:
                obj.hide_set(True, view_layer=view_layer)
            except RuntimeError:
                pass
    from . import attachment_preview
    attachment_preview.tag_redraw_view3d()


def update_visibility(armature, context=None):
    """Callback body for the armature's show-attachments toggle."""
    visible = bool(getattr(armature, SHOW_ATTACHMENTS_PROP, True))
    view_layer = getattr(context, 'view_layer', None) if context is not None else None
    if view_layer is None:
        view_layer = getattr(bpy.context, 'view_layer', None)
    for obj in attachment_objects(armature):
        if visible:
            ensure_visible(obj, view_layer=view_layer)
            obj.hide_render = False
        else:
            obj.hide_viewport = True
            obj.hide_render = True
            try:
                if view_layer is not None:
                    obj.hide_set(True, view_layer=view_layer)
                else:
                    obj.hide_set(True)
            except RuntimeError:
                pass  # object is not in the current view layer
    from . import attachment_preview
    attachment_preview.tag_redraw_view3d(context)


# ------------------------------------------------------------- bone display

BONE_COLLECTION_SKINNED = '蒙皮骨骼'
BONE_COLLECTION_ATTACHMENT = '附加点骨骼'
BONE_COLLECTION_HELPER = '辅助骨骼'
BONE_COLLECTION_ORDER = (BONE_COLLECTION_SKINNED, BONE_COLLECTION_ATTACHMENT,
                         BONE_COLLECTION_HELPER)


def group_bones(armature, doc, bone_names):
    """Split the bones into collections by role.

    M3 has no separate "helper object" type: attachment points, lights, hit test
    volumes and particle emitters are all anchored to a bone index, so a model
    carries bones that exist only as anchors and never deform anything.  Putting
    them in their own collections keeps the deform skeleton readable.
    """
    data = armature.data
    collections = {}
    for name in BONE_COLLECTION_ORDER:
        collections[name] = data.collections.get(name) or data.collections.new(name)

    m3_bones = doc[doc.model.bones]
    attachment_bones = {record['bone']
                        for record in core_attachments.read_attachments(doc)}

    for index, m3_bone in enumerate(m3_bones):
        if index >= len(bone_names):
            break
        bone = data.bones.get(bone_names[index])
        if bone is None:
            continue

        try:
            skinned = m3_bone.bit_get('flags', 'skinned')
        except (KeyError, AttributeError):
            skinned = False

        if index in attachment_bones:
            target = BONE_COLLECTION_ATTACHMENT
        elif skinned:
            target = BONE_COLLECTION_SKINNED
        else:
            target = BONE_COLLECTION_HELPER

        collections[target].assign(bone)

    return collections


def set_collection_visible(armature, name, visible):
    collection = armature.data.collections.get(name)
    if collection is None:
        return False
    try:
        collection.is_visible = visible
    except (AttributeError, TypeError):
        return False
    return True


def _shape_mesh(kind):
    """A unit custom shape for the bone display options."""
    name = f'SC2M3_{kind}'
    existing = bpy.data.meshes.get(name)
    if existing is not None:
        return existing
    if kind == 'BOX':
        verts = [(x, y, z) for x in (-0.5, 0.5) for y in (-0.5, 0.5)
                 for z in (-0.5, 0.5)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6),
                 (0, 2, 6, 4), (1, 5, 7, 3)]
    elif kind == 'PYRAMID':
        verts = [(-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.5, 0.5, 0.0),
                 (-0.5, 0.5, 0.0), (0.0, 0.0, 1.0)]
        faces = [(0, 1, 2, 3), (0, 4, 1), (1, 4, 2), (2, 4, 3), (3, 4, 0)]
    else:  # DUMMY: a small octahedron
        verts = [(0.5, 0.0, 0.0), (-0.5, 0.0, 0.0), (0.0, 0.5, 0.0),
                 (0.0, -0.5, 0.0), (0.0, 0.0, 0.5), (0.0, 0.0, -0.5)]
        faces = [(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
                 (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def _shape_object(kind):
    name = f'SC2M3_{kind}'
    existing = bpy.data.objects.get(name)
    if existing is not None:
        return existing
    obj = bpy.data.objects.new(name, _shape_mesh(kind))
    collection = bpy.data.collections.get('SC2M3_骨骼形状')
    if collection is None:
        collection = bpy.data.collections.new('SC2M3_骨骼形状')
        bpy.context.scene.collection.children.link(collection)
    collection.objects.link(obj)
    collection.hide_viewport = True
    collection.hide_render = True
    obj.hide_viewport = True
    obj.hide_render = True
    return obj


BONE_DISPLAYS = (
    ('OCTAHEDRAL', '标准骨骼', 'Blender 默认的八面体'),
    ('STICK', '无实体', '细线，和原版「无实体」接近'),
    ('BOX', '长方体', '用长方体作为自定义骨骼形状'),
    ('PYRAMID', '四棱锥', '用四棱锥作为自定义骨骼形状'),
    ('DUMMY', '辅助体', '用八面体辅助体作为骨骼形状'),
)


def style_bones(armature, doc, bone_names, display='OCTAHEDRAL'):
    """Colour bones by role and turn on the through-the-mesh display."""
    armature.show_in_front = True
    if display in ('BOX', 'PYRAMID', 'DUMMY'):
        shape = _shape_object(display)
        for pose_bone in armature.pose.bones:
            pose_bone.custom_shape = shape
        armature.data.display_type = 'STICK'
    else:
        armature.data.display_type = display if display in (
            'OCTAHEDRAL', 'STICK', 'BBONE', 'ENVELOPE', 'WIRE') else 'OCTAHEDRAL'

    m3_bones = doc[doc.model.bones]
    attachment_bones = {record['bone']
                        for record in core_attachments.read_attachments(doc)}

    for index, m3_bone in enumerate(m3_bones):
        if index >= len(bone_names):
            break
        bone = armature.data.bones.get(bone_names[index])
        if bone is None:
            continue

        try:
            skinned = m3_bone.bit_get('flags', 'skinned')
            real = m3_bone.bit_get('flags', 'real')
        except (KeyError, AttributeError):
            skinned = real = False

        if index in attachment_bones:
            palette = COLOR_ATTACHMENT
        elif real and not skinned:
            palette = COLOR_HELPER
        elif skinned:
            palette = COLOR_SKINNED
        else:
            palette = 'DEFAULT'

        try:
            bone.color.palette = palette
        except (AttributeError, TypeError):
            pass


def attachment_bones(armature):
    """All bones in the attachment bone collection or bound by an attachment object."""
    if armature is None or armature.type != 'ARMATURE' or not armature.data:
        return []
    found = {}
    col = armature.data.collections.get(BONE_COLLECTION_ATTACHMENT)
    if col is not None:
        for bone in col.bones:
            found[bone.name] = bone
    for obj in attachment_objects(armature):
        bone_name = obj.parent_bone or str(obj.get('sc2_m3_bone', '') or '')
        bone = armature.data.bones.get(bone_name)
        if bone is not None:
            found[bone.name] = bone
    return list(found.values())


def _tint_rgb(rgb, mix_white):
    r, g, b = (max(0.0, min(1.0, float(c))) for c in rgb[:3])
    t = max(0.0, min(1.0, float(mix_white)))
    return (
        r + (1.0 - r) * t,
        g + (1.0 - g) * t,
        b + (1.0 - b) * t,
    )


def apply_attachment_bone_color(armature, rgb=None, custom=True):
    """Apply a custom RGB color (or reset to theme palette) on all attachment bones."""
    if armature is None or armature.type != 'ARMATURE' or not armature.data:
        return 0

    bones = attachment_bones(armature)
    if not custom:
        armature[ATTACHMENT_BONE_COLOR_CUSTOM_PROP] = False
        for bone in bones:
            try:
                bone.color.palette = COLOR_ATTACHMENT
            except (AttributeError, TypeError):
                pass
            pose_bone = armature.pose.bones.get(bone.name) if armature.pose else None
            if pose_bone is not None:
                try:
                    pose_bone.color.palette = 'DEFAULT'
                except (AttributeError, TypeError):
                    pass
        from . import attachment_preview
        attachment_preview.tag_redraw_view3d()
        return len(bones)

    if rgb is None:
        rgb = tuple(getattr(armature, ATTACHMENT_BONE_COLOR_PROP, DEFAULT_ATTACHMENT_BONE_COLOR))
    normal = _tint_rgb(rgb, 0.0)
    select = _tint_rgb(normal, 0.35)
    active = _tint_rgb(normal, 0.65)

    armature[ATTACHMENT_BONE_COLOR_CUSTOM_PROP] = True
    if hasattr(armature.data, 'show_bone_colors'):
        armature.data.show_bone_colors = True

    for bone in bones:
        try:
            bone.color.palette = 'CUSTOM'
            bone.color.custom.normal = normal
            bone.color.custom.select = select
            bone.color.custom.active = active
        except (AttributeError, TypeError):
            pass
        pose_bone = armature.pose.bones.get(bone.name) if armature.pose else None
        if pose_bone is not None:
            try:
                # Keep pose override at DEFAULT so it cleanly inherits edit/data bone color.
                pose_bone.color.palette = 'DEFAULT'
            except (AttributeError, TypeError):
                pass

    from . import attachment_preview
    attachment_preview.tag_redraw_view3d()
    return len(bones)


def style_single_attachment_bone(armature, bone_name):
    """Style one newly created attachment helper bone matching the armature's current colour."""
    if armature is None or armature.type != 'ARMATURE' or not armature.data:
        return
    bone = armature.data.bones.get(bone_name)
    if bone is None:
        return
    col = armature.data.collections.get(BONE_COLLECTION_ATTACHMENT)
    if col is not None:
        try:
            col.assign(bone)
        except (AttributeError, RuntimeError):
            pass
    if armature.get(ATTACHMENT_BONE_COLOR_CUSTOM_PROP, False):
        rgb = tuple(getattr(armature, ATTACHMENT_BONE_COLOR_PROP, DEFAULT_ATTACHMENT_BONE_COLOR))
        normal = _tint_rgb(rgb, 0.0)
        try:
            bone.color.palette = 'CUSTOM'
            bone.color.custom.normal = normal
            bone.color.custom.select = _tint_rgb(normal, 0.35)
            bone.color.custom.active = _tint_rgb(normal, 0.65)
        except (AttributeError, TypeError):
            pass
    else:
        try:
            bone.color.palette = COLOR_ATTACHMENT
        except (AttributeError, TypeError):
            pass


def _reveal_object_collections(obj, layer_collection):
    """Unhide/include the collection chain containing ``obj`` in a view layer."""
    found = False
    changed = False
    if obj.name in layer_collection.collection.objects:
        found = True
    for child in layer_collection.children:
        child_found, child_changed = _reveal_object_collections(obj, child)
        if child_found:
            found = True
        if child_changed:
            changed = True
    if found:
        if getattr(layer_collection, 'exclude', False):
            layer_collection.exclude = False
            changed = True
        if getattr(layer_collection, 'hide_viewport', False):
            layer_collection.hide_viewport = False
            changed = True
        if getattr(layer_collection.collection, 'hide_viewport', False):
            layer_collection.collection.hide_viewport = False
            changed = True
    return found, changed


def ensure_visible(obj, view_layer=None):
    """Make an attachment object (and its collection chain) visible and selectable."""
    if obj is None:
        return
    if view_layer is None:
        view_layer = getattr(bpy.context, 'view_layer', None)
    if view_layer is not None and getattr(view_layer, 'layer_collection', None) is not None:
        _found, changed = _reveal_object_collections(obj, view_layer.layer_collection)
        if changed:
            view_layer.update()
    obj.hide_viewport = False
    obj.show_name = True
    obj.show_in_front = True
    try:
        if view_layer is not None:
            obj.hide_set(False, view_layer=view_layer)
        else:
            obj.hide_set(False)
    except RuntimeError:
        pass


def select_attachments(armature):
    """Select every attachment empty of ``armature``."""
    objects = attachment_objects(armature)
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    if objects and hasattr(armature, SHOW_ATTACHMENTS_PROP) and not getattr(armature, SHOW_ATTACHMENTS_PROP, True):
        setattr(armature, SHOW_ATTACHMENTS_PROP, True)
    for obj in objects:
        ensure_visible(obj, view_layer=bpy.context.view_layer)
        try:
            obj.select_set(True)
        except RuntimeError:
            pass
    if objects:
        bpy.context.view_layer.objects.active = objects[0]
    from . import attachment_preview
    attachment_preview.tag_redraw_view3d()
    return objects
