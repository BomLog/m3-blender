# -*- coding: utf-8 -*-
"""3D Viewport overlay that highlights selected attachment points on the model.

Draws through-the-mesh 3D local axes (POST_VIEW) plus a crisp 2D locator
reticle, X/Y/Z axis tips, leader line, attachment name, world position, and
bound bone label (POST_PIXEL). When a selected attachment lies outside the
current viewport frustum (or behind the camera), renders a directional edge
indicator pointing toward it. Creates no scene objects or meshes, so exports
and renders stay completely untouched.
"""

from dataclasses import dataclass
import math

import blf
import bpy
import gpu
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

from . import attachment_edit
from . import attachments as blender_attachments

OVERLAY_PROP = 'sc2_m3_show_attachment_overlay'

# Accent colours: active attachment is warm amber, additional selections cyan,
# drifted / unbound warnings coral red.
_ACTIVE_COLOR = (1.0, 0.72, 0.16, 1.0)
_SELECTED_COLOR = (0.24, 0.84, 1.0, 0.95)
_WARN_COLOR = (1.0, 0.38, 0.26, 1.0)
_BG_COLOR = (0.07, 0.08, 0.11, 0.88)
_SHADOW_DARK = (0.02, 0.02, 0.04, 0.92)
_TEXT_PRIMARY_ACTIVE = (1.0, 0.96, 0.84, 1.0)
_TEXT_PRIMARY_SELECTED = (0.92, 0.97, 1.0, 1.0)
_TEXT_SECONDARY = (0.76, 0.81, 0.88, 0.95)

_AXIS_LABELS = ('X', 'Y', 'Z')
_AXIS_COLORS = (
    (0.98, 0.28, 0.28, 0.95),  # X
    (0.32, 0.92, 0.36, 0.95),  # Y
    (0.30, 0.62, 1.00, 0.95),  # Z
)

_HANDLERS = {
    'view': None,
    'pixel': None,
}

_LAST_ERROR = ''


@dataclass(frozen=True)
class AttachmentSample:
    """Resolved runtime state of one selected attachment point."""

    obj: object
    name: str
    export_name: str
    bone_name: str
    position: Vector
    local_position: Vector
    matrix_world: Matrix
    is_active: bool
    bone_missing: bool = False
    bone_position: object = None
    drift_distance: float = 0.0

    @property
    def is_drifted(self):
        return self.drift_distance > attachment_edit.DRIFT_EPSILON


def is_attachment(obj):
    """True when ``obj`` is an M3 attachment point (empty or attachment volume)."""
    if obj is None:
        return False
    try:
        return blender_attachments.ATTACHMENT_INDEX_PROP in obj
    except (ReferenceError, TypeError):
        return False


def overlay_enabled(context):
    """Whether viewport highlighting for selected attachments is enabled."""
    scene = getattr(context, 'scene', None)
    if scene is None:
        return True
    return bool(getattr(scene, OVERLAY_PROP, True))


def _export_name(obj):
    if 'sc2_m3_volume_kind' in obj:
        from . import volume_authoring
        return volume_authoring.attachment_name(obj)
    return obj.name


def _evaluated_matrix(obj, depsgraph=None):
    if depsgraph is not None:
        try:
            evaluated = obj.evaluated_get(depsgraph)
            if evaluated is not None:
                return evaluated.matrix_world.copy()
        except (AttributeError, ReferenceError, RuntimeError):
            pass
    return obj.matrix_world.copy()


def _local_position(obj, world_pos, depsgraph=None):
    """Position in the parent armature's local space (or world space if unparented)."""
    parent = getattr(obj, 'parent', None)
    if parent is None:
        return world_pos.copy()
    parent_matrix = _evaluated_matrix(parent, depsgraph)
    try:
        return parent_matrix.inverted() @ world_pos
    except ValueError:
        return world_pos.copy()


def _bone_is_missing(obj, bone_name):
    parent = getattr(obj, 'parent', None)
    if parent is None or parent.type != 'ARMATURE' or not parent.data:
        return False
    if not bone_name:
        return True
    return bone_name not in parent.data.bones


def _pose_or_edit_attachments(context):
    """Attachment points bound to bones selected in Pose or Edit Armature mode."""
    mode = getattr(context, 'mode', '')
    armature = getattr(context, 'active_object', None)
    if armature is None or armature.type != 'ARMATURE':
        return []

    selected_names = set()
    active_bone_name = ''
    edit_bone_positions = {}

    if mode == 'POSE':
        for pose_bone in getattr(context, 'selected_pose_bones', None) or ():
            selected_names.add(pose_bone.name)
        active_pose = getattr(context, 'active_pose_bone', None)
        if active_pose is not None:
            active_bone_name = active_pose.name
            selected_names.add(active_pose.name)
    elif mode == 'EDIT_ARMATURE':
        for edit_bone in getattr(context, 'selected_editable_bones', None) or ():
            selected_names.add(edit_bone.name)
            edit_bone_positions[edit_bone.name] = armature.matrix_world @ edit_bone.head.copy()
        active_edit = getattr(context, 'active_bone', None)
        if active_edit is not None:
            active_bone_name = active_edit.name
            selected_names.add(active_edit.name)
            if hasattr(active_edit, 'head'):
                edit_bone_positions[active_edit.name] = armature.matrix_world @ active_edit.head.copy()
    else:
        return []

    if not selected_names:
        return []

    depsgraph = None
    try:
        depsgraph = context.evaluated_depsgraph_get()
    except (AttributeError, RuntimeError):
        depsgraph = None

    results = []
    for obj in blender_attachments.attachment_objects(armature):
        bone_name = obj.parent_bone or str(obj.get('sc2_m3_bone', '') or '')
        if bone_name not in selected_names:
            continue
        matrix = _evaluated_matrix(obj, depsgraph)
        if bone_name in edit_bone_positions:
            matrix = matrix.copy()
            matrix.translation = edit_bone_positions[bone_name]
        world_pos = matrix.translation.copy()
        local_pos = _local_position(obj, world_pos, depsgraph)
        if bone_name in edit_bone_positions:
            bone_pos, drift = world_pos.copy(), 0.0
        else:
            bone_pos, drift = attachment_edit.drift_info(obj, armature, depsgraph)
        results.append(AttachmentSample(
            obj=obj,
            name=obj.name,
            export_name=_export_name(obj),
            bone_name=bone_name,
            position=world_pos,
            local_position=local_pos,
            matrix_world=matrix,
            is_active=(bone_name == active_bone_name),
            bone_missing=False,
            bone_position=bone_pos,
            drift_distance=drift,
        ))
    return results


def selected_attachments(context):
    """Collect currently selected attachment points in draw order (active last)."""
    if context is None:
        return []

    mode = getattr(context, 'mode', 'OBJECT')
    if mode in ('POSE', 'EDIT_ARMATURE'):
        samples = _pose_or_edit_attachments(context)
        samples.sort(key=lambda item: (item.is_active, item.name))
        return samples

    active = getattr(context, 'active_object', None)
    selected = list(getattr(context, 'selected_objects', None) or ())

    # Include active_object even if a script set active without select_set(True).
    candidates = []
    seen = set()
    for obj in selected:
        if is_attachment(obj) and id(obj) not in seen:
            seen.add(id(obj))
            candidates.append(obj)
    if is_attachment(active) and id(active) not in seen:
        seen.add(id(active))
        candidates.append(active)

    if not candidates:
        return []

    depsgraph = None
    try:
        depsgraph = context.evaluated_depsgraph_get()
    except (AttributeError, RuntimeError):
        depsgraph = None

    samples = []
    for obj in candidates:
        try:
            matrix = _evaluated_matrix(obj, depsgraph)
            bone_name = obj.parent_bone or str(obj.get('sc2_m3_bone', '') or '')
            world_pos = matrix.translation.copy()
            local_pos = _local_position(obj, world_pos, depsgraph)
            parent = getattr(obj, 'parent', None)
            bone_pos, drift = attachment_edit.drift_info(obj, parent, depsgraph)
            samples.append(AttachmentSample(
                obj=obj,
                name=obj.name,
                export_name=_export_name(obj),
                bone_name=bone_name,
                position=world_pos,
                local_position=local_pos,
                matrix_world=matrix,
                is_active=(obj == active),
                bone_missing=_bone_is_missing(obj, bone_name),
                bone_position=bone_pos,
                drift_distance=drift,
            ))
        except ReferenceError:
            continue

    # Draw inactive selections first so the active attachment stays on top.
    samples.sort(key=lambda item: (item.is_active, item.name))
    return samples


def format_position(position):
    """Format a 3D coordinate vector compactly for viewport and panel display."""
    return f'({position.x:.3f}, {position.y:.3f}, {position.z:.3f})'


def has_local_offset(sample, epsilon=1e-4):
    """True when the model armature is transformed so world != local coordinates."""
    return (sample.position - sample.local_position).length > epsilon


def format_label_lines(sample):
    """Build primary (name) and secondary (position + bone / warning) label lines."""
    title = sample.name
    if sample.export_name and sample.export_name != sample.name:
        title = f'{sample.name} -> {sample.export_name}'
    coords = format_position(sample.position)
    if sample.bone_missing:
        suffix = f'未绑定({sample.bone_name})' if sample.bone_name else '未绑定骨骼'
        subtitle = f'{coords}  ·  {suffix}'
    elif sample.is_drifted:
        target = sample.bone_name or '骨骼'
        subtitle = f'{coords}  ·  偏离 {target} {sample.drift_distance:.3f}m'
    elif sample.bone_name and sample.bone_name.casefold() != sample.name.casefold():
        subtitle = f'{coords}  ·  {sample.bone_name}'
    else:
        subtitle = coords
    return title, subtitle


def _rects_overlap(a, b, pad=4.0):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return not (ax1 + pad <= bx0 or bx1 + pad <= ax0 or ay1 + pad <= by0 or by1 + pad <= ay0)


def _safe_insets(context, ui_scale=1.0):
    """Return ``(left, bottom, right, top)`` safe margins avoiding overlapping regions."""
    left = 10.0 * ui_scale
    bottom = 10.0 * ui_scale
    right = 10.0 * ui_scale
    top = 12.0 * ui_scale

    area = getattr(context, 'area', None)
    if area is None:
        return left, bottom, right, top

    overlap = True
    try:
        overlap = bool(context.preferences.system.use_region_overlap)
    except AttributeError:
        overlap = True
    if not overlap:
        return left, bottom, right, top

    header_top = 0.0
    left_bar = 0.0
    right_bar = 0.0
    for region in getattr(area, 'regions', ()):
        rtype = getattr(region, 'type', '')
        if rtype in ('HEADER', 'TOOL_HEADER'):
            header_top += float(getattr(region, 'height', 0))
        elif rtype == 'TOOLS' and getattr(region, 'width', 0) > 1:
            left_bar = max(left_bar, float(region.width))
        elif rtype == 'UI' and getattr(region, 'width', 0) > 1:
            right_bar = max(right_bar, float(region.width))

    return (
        max(left, left_bar + 10.0 * ui_scale),
        bottom,
        max(right, right_bar + 10.0 * ui_scale),
        max(top, header_top + 10.0 * ui_scale),
    )


def _pack_column(indices, anchors, box_sizes, target_x_fn, min_x, max_x, min_y, max_y, gap):
    """Stack a column of labels cleanly top-to-bottom within vertical bounds."""
    if not indices:
        return {}
    # Sort top-to-bottom by anchor Y so leader lines rarely cross.
    ordered = sorted(indices, key=lambda idx: (-anchors[idx][1], anchors[idx][0]))
    placed = {}

    prev_bottom = max_y + gap
    ys = []
    for idx in ordered:
        _w, h = box_sizes[idx]
        desired_y0 = anchors[idx][1] - h * 0.5
        y0 = min(desired_y0, prev_bottom - gap - h)
        y0 = min(y0, max_y - h)
        ys.append(y0)
        prev_bottom = y0

    if ys and ys[-1] < min_y:
        shift = min_y - ys[-1]
        ys[-1] += shift
        for i in range(len(ys) - 2, -1, -1):
            min_allowed = ys[i + 1] + box_sizes[ordered[i + 1]][1] + gap
            if ys[i] < min_allowed:
                ys[i] = min_allowed
        if ys[0] + box_sizes[ordered[0]][1] > max_y:
            top_overflow = (ys[0] + box_sizes[ordered[0]][1]) - max_y
            ys = [max(min_y, y - top_overflow) for y in ys]

    for idx, y0 in zip(ordered, ys):
        w, h = box_sizes[idx]
        x0 = target_x_fn(idx, w)
        x0 = max(min_x, min(x0, max(min_x, max_x - w)))
        y0 = max(min_y, min(y0, max(min_y, max_y - h)))
        placed[idx] = (x0, y0, x0 + w, y0 + h)
    return placed


def layout_labels(anchors, box_sizes, region_width, region_height, ui_scale=1.0, insets=None):
    """Place 2D label cards near projected anchors without overlapping each other.

    Args:
        anchors: sequence of ``(sx, sy)`` projected screen points.
        box_sizes: sequence of ``(width, height)`` card sizes in pixels.
        region_width: 3D viewport width in pixels.
        region_height: 3D viewport height in pixels.
        ui_scale: Blender UI scale factor.
        insets: optional ``(left, bottom, right, top)`` safe margins in pixels.

    Returns:
        List of ``(x0, y0, x1, y1)`` rectangles matching ``anchors`` order.
    """
    if not anchors:
        return []

    if insets is None:
        m = 10.0 * ui_scale
        min_x, min_y = m, m
        max_x = max(min_x + 1.0, float(region_width) - m)
        max_y = max(min_y + 1.0, float(region_height) - m)
    else:
        left, bottom, right, top = insets
        min_x = float(left)
        min_y = float(bottom)
        max_x = max(min_x + 1.0, float(region_width) - float(right))
        max_y = max(min_y + 1.0, float(region_height) - float(top))

    lead_x = 28.0 * ui_scale
    lead_y = 18.0 * ui_scale
    gap = 6.0 * ui_scale

    # When 3+ attachments are selected, fan labels into neat left/right columns
    # outside the anchor cluster unless the viewport is too narrow for 2 columns.
    if len(anchors) >= 3:
        xs = [p[0] for p in anchors]
        cluster_min_x = min(xs)
        cluster_max_x = max(xs)
        center_x = 0.5 * (cluster_min_x + cluster_max_x)
        wing = 28.0 * ui_scale

        left_ids, right_ids = [], []
        for idx, (sx, _sy) in enumerate(anchors):
            if sx < center_x - 1.0:
                left_ids.append(idx)
            elif sx > center_x + 1.0:
                right_ids.append(idx)
            elif len(right_ids) <= len(left_ids):
                right_ids.append(idx)
            else:
                left_ids.append(idx)

        while len(right_ids) > len(left_ids) + 2:
            left_ids.append(right_ids.pop())
        while len(left_ids) > len(right_ids) + 2:
            right_ids.append(left_ids.pop())

        max_left_w = max((box_sizes[i][0] for i in left_ids), default=0.0)
        max_right_w = max((box_sizes[i][0] for i in right_ids), default=0.0)
        avail_w = max_x - min_x

        if max_left_w + max_right_w + gap * 2.0 <= avail_w:
            left_edge = cluster_min_x - wing
            right_edge = cluster_max_x + wing

            # Ensure columns do not collide when squeezed into a tight viewport.
            left_x_right = max(min_x + max_left_w, min(left_edge, max_x - max_right_w - gap))
            right_x_left = max(left_x_right + gap, min(right_edge, max_x - max_right_w))

            placed = {}
            placed.update(_pack_column(
                left_ids, anchors, box_sizes,
                lambda _idx, w: left_x_right - w,
                min_x, max_x, min_y, max_y, gap,
            ))
            placed.update(_pack_column(
                right_ids, anchors, box_sizes,
                lambda _idx, _w: right_x_left,
                min_x, max_x, min_y, max_y, gap,
            ))
            return [placed[i] for i in range(len(anchors))]

        # Narrow viewport fallback: single clean column on the roomier side.
        all_ids = list(range(len(anchors)))
        target_right = (max_x - center_x) >= (center_x - min_x)
        placed = _pack_column(
            all_ids, anchors, box_sizes,
            (lambda _idx, w: max_x - w) if target_right else (lambda _idx, _w: min_x),
            min_x, max_x, min_y, max_y, gap,
        )
        return [placed[i] for i in range(len(anchors))]

    order = sorted(range(len(anchors)), key=lambda idx: (-anchors[idx][1], anchors[idx][0]))
    placed = {}
    occupied = []

    for idx in order:
        sx, sy = anchors[idx]
        w, h = box_sizes[idx]

        # Prefer right-above the anchor; flip left when too close to right edge.
        x0 = sx + lead_x
        if x0 + w > max_x:
            x0 = sx - lead_x - w
        x0 = max(min_x, min(x0, max(min_x, max_x - w)))

        base_y0 = sy + lead_y
        if base_y0 + h > max_y:
            base_y0 = sy - lead_y - h
        base_y0 = max(min_y, min(base_y0, max(min_y, max_y - h)))

        step = h + gap
        chosen = (x0, base_y0, x0 + w, base_y0 + h)

        if any(_rects_overlap(chosen, other, pad=gap * 0.5) for other in occupied):
            found = None
            for k in range(1, max(12, len(anchors) * 2 + 2)):
                for sign in (1.0, -1.0):
                    cand_y = base_y0 + sign * k * step
                    if cand_y < min_y or cand_y + h > max_y:
                        continue
                    cand = (x0, cand_y, x0 + w, cand_y + h)
                    if not any(_rects_overlap(cand, other, pad=gap * 0.5) for other in occupied):
                        found = cand
                        break
                if found is not None:
                    break
            if found is not None:
                chosen = found

        placed[idx] = chosen
        occupied.append(chosen)

    return [placed[i] for i in range(len(anchors))]


def offscreen_direction_and_edge(position, region, rv3d, insets, box_w, box_h):
    """Compute a viewport edge position and arrow for an off-screen attachment.

    Args:
        position: 3D world-space Vector of the attachment.
        region: 3D viewport WINDOW region (with ``width``, ``height``).
        rv3d: RegionView3D (with ``view_matrix``).
        insets: ``(left, bottom, right, top)`` safe margins in pixels.
        box_w: indicator box width in pixels.
        box_h: indicator box height in pixels.

    Returns:
        ``(arrow_char, (x0, y0, x1, y1))`` clamped inside safe viewport bounds.
    """
    left, bottom, right, top = insets
    min_x = float(left)
    min_y = float(bottom)
    max_x = max(min_x + 1.0, float(region.width) - float(right))
    max_y = max(min_y + 1.0, float(region.height) - float(top))
    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)

    projected = view3d_utils.location_3d_to_region_2d(region, rv3d, position)
    if projected is not None:
        dx = float(projected.x) - cx
        dy = float(projected.y) - cy
    else:
        # Behind the camera: derive screen-plane direction from camera view space.
        view_pos = rv3d.view_matrix @ position
        dx = float(view_pos.x)
        dy = float(view_pos.y)
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            dy = -1.0  # straight behind -> point downward

    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        dx = 1.0

    half_w = max(1.0, 0.5 * (max_x - min_x) - 0.5 * box_w)
    half_h = max(1.0, 0.5 * (max_y - min_y) - 0.5 * box_h)
    tx = half_w / abs(dx) if abs(dx) > 1e-6 else float('inf')
    ty = half_h / abs(dy) if abs(dy) > 1e-6 else float('inf')
    t = min(tx, ty)

    center_x = cx + dx * t
    center_y = cy + dy * t
    x0 = max(min_x, min(center_x - 0.5 * box_w, max(min_x, max_x - box_w)))
    y0 = max(min_y, min(center_y - 0.5 * box_h, max(min_y, max_y - box_h)))

    if abs(dx) >= abs(dy):
        arrow = '▶' if dx > 0 else '◀'
    else:
        arrow = '▲' if dy > 0 else '▼'
    return arrow, (x0, y0, x0 + box_w, y0 + box_h)


def _ui_scale(context):
    try:
        raw = float(context.preferences.system.ui_scale)
        if raw > 0.0:
            return max(0.75, raw)
    except (AttributeError, TypeError, ValueError):
        pass
    return 1.0


def _shader(name, fallback=None):
    try:
        return gpu.shader.from_builtin(name)
    except (ValueError, RuntimeError):
        if fallback is None:
            raise
        return gpu.shader.from_builtin(fallback)


def _world_axis_length(region, rv3d, position, target_pixels):
    """Convert a desired screen pixel length to world units at ``position``."""
    p0 = view3d_utils.location_3d_to_region_2d(region, rv3d, position)
    if p0 is None:
        return 0.15
    right = rv3d.view_rotation @ Vector((1.0, 0.0, 0.0))
    step = 0.1
    p1 = view3d_utils.location_3d_to_region_2d(region, rv3d, position + right * step)
    if p1 is None:
        p1 = view3d_utils.location_3d_to_region_2d(region, rv3d, position - right * step)
    if p1 is None:
        return 0.15
    px_per_unit = (p1 - p0).length / step
    if px_per_unit < 1e-4:
        return 0.15
    return max(0.015, min(5.0, target_pixels / px_per_unit))


def _axis_directions(matrix_world):
    """Normalized local X/Y/Z axis directions in world space."""
    rot = matrix_world.to_3x3()
    dirs = []
    for axis_index in range(3):
        direction = rot.col[axis_index]
        if direction.length_squared < 1e-10:
            direction = Vector((1.0 if axis_index == 0 else 0.0,
                                1.0 if axis_index == 1 else 0.0,
                                1.0 if axis_index == 2 else 0.0))
        else:
            direction = direction.normalized()
        dirs.append(direction)
    return dirs


def _draw_polyline(shader, coords, colors, region, line_width, smooth=True):
    if not coords:
        return
    shader.bind()
    try:
        shader.uniform_float('viewportSize', (float(region.width), float(region.height)))
        shader.uniform_float('lineWidth', float(line_width))
    except (ValueError, TypeError):
        gpu.state.line_width_set(float(line_width))
    if smooth:
        batch = batch_for_shader(shader, 'LINES', {'pos': coords, 'color': colors})
    else:
        shader.uniform_float('color', colors)
        batch = batch_for_shader(shader, 'LINES', {'pos': coords})
    batch.draw(shader)


def _bone_is_visible(bone):
    if getattr(bone, 'hide', False):
        return False
    collections = getattr(bone, 'collections', None)
    if collections:
        try:
            if len(collections) > 0 and not any(col.is_visible for col in collections):
                return False
        except TypeError:
            pass
    return True


def colored_attachment_bone_segments(context):
    """Return ``[(armature, rgba, [(head_world, tail_world), ...]), ...]`` for OBJECT mode.

    Blender only draws native ``bone.color`` in Pose/Edit mode. When an armature
    uses a custom attachment bone colour in Object mode, we collect the visible
    attachment bone segments here so ``POST_VIEW`` renders the chosen colour live.
    """
    if context is None:
        return []
    space = getattr(context, 'space_data', None)
    if space is not None and getattr(space, 'type', '') == 'VIEW_3D':
        overlay = getattr(space, 'overlay', None)
        if overlay is not None:
            if not getattr(overlay, 'show_overlays', True) or not getattr(overlay, 'show_bones', True):
                return []

    view_layer = getattr(context, 'view_layer', None)
    if view_layer is None:
        return []

    depsgraph = None
    try:
        depsgraph = context.evaluated_depsgraph_get()
    except (AttributeError, RuntimeError):
        depsgraph = None

    active_obj = getattr(context, 'active_object', None)
    mode = getattr(context, 'mode', 'OBJECT')

    batches = []
    for arm in view_layer.objects:
        if arm.type != 'ARMATURE' or not arm.data:
            continue
        # Native Blender already draws bone.color in Pose / Edit Armature mode.
        if arm == active_obj and mode in ('POSE', 'EDIT_ARMATURE'):
            continue
        if not arm.get(blender_attachments.ATTACHMENT_BONE_COLOR_CUSTOM_PROP, False):
            continue
        try:
            if not arm.visible_get():
                continue
        except RuntimeError:
            continue

        bones = [b for b in blender_attachments.attachment_bones(arm) if _bone_is_visible(b)]
        if not bones:
            continue

        eval_arm = arm
        if depsgraph is not None:
            try:
                eval_arm = arm.evaluated_get(depsgraph) or arm
            except (AttributeError, ReferenceError, RuntimeError):
                eval_arm = arm

        mat = eval_arm.matrix_world
        segs = []
        for bone in bones:
            pose_bone = eval_arm.pose.bones.get(bone.name) if eval_arm.pose else None
            if pose_bone is not None:
                head = mat @ pose_bone.head
                tail = mat @ pose_bone.tail
            else:
                head = mat @ bone.head_local
                tail = mat @ bone.tail_local
            segs.append((tuple(head), tuple(tail)))

        if segs:
            rgb = tuple(getattr(arm, blender_attachments.ATTACHMENT_BONE_COLOR_PROP,
                                blender_attachments.DEFAULT_ATTACHMENT_BONE_COLOR))
            rgba = (max(0.0, min(1.0, float(rgb[0]))),
                    max(0.0, min(1.0, float(rgb[1]))),
                    max(0.0, min(1.0, float(rgb[2]))),
                    0.96)
            batches.append((arm, rgba, segs))
    return batches


def _draw_attachment_bones_3d(context, region, scale):
    """Draw custom-coloured attachment bones in Object mode where Blender draws them grey/black."""
    batches = colored_attachment_bone_segments(context)
    if not batches:
        return

    line_shader = _shader('POLYLINE_UNIFORM_COLOR', fallback='UNIFORM_COLOR')
    point_shader = _shader('UNIFORM_COLOR')
    prev_depth = gpu.state.depth_test_get()
    prev_blend = gpu.state.blend_get()
    try:
        gpu.state.blend_set('ALPHA')
        for arm, rgba, segs in batches:
            gpu.state.depth_test_set('NONE' if getattr(arm, 'show_in_front', False) else 'LESS_EQUAL')
            line_coords = []
            point_coords = []
            for head, tail in segs:
                line_coords.append(head)
                line_coords.append(tail)
                point_coords.append(head)
                point_coords.append(tail)

            # Subtle dark outline + crisp coloured bone shaft so it reads on both bright and dark meshes.
            _draw_polyline(line_shader, line_coords, _SHADOW_DARK, region, 4.6 * scale, smooth=False)
            _draw_polyline(line_shader, line_coords, rgba, region, 2.8 * scale, smooth=False)

            gpu.state.point_size_set(max(4.0, 5.5 * scale))
            point_shader.bind()
            point_shader.uniform_float('color', rgba)
            batch_for_shader(point_shader, 'POINTS', {'pos': point_coords}).draw(point_shader)
    finally:
        gpu.state.point_size_set(1.0)
        gpu.state.depth_test_set(prev_depth)
        gpu.state.blend_set(prev_blend)


def _draw_view_3d():
    """POST_VIEW handler: draw custom attachment bone colours & selected attachment 3D axes."""
    global _LAST_ERROR
    context = bpy.context
    region = getattr(context, 'region', None)
    rv3d = getattr(context, 'region_data', None)
    if region is None or rv3d is None or region.width <= 0 or region.height <= 0:
        return

    scale = _ui_scale(context)
    try:
        _draw_attachment_bones_3d(context, region, scale)
    except Exception as exc:  # noqa: BLE001 - never break Blender viewport redraw
        _LAST_ERROR = f'bones: {exc!r}'

    if not overlay_enabled(context):
        return

    samples = selected_attachments(context)
    if not samples:
        return
    active_coords, active_colors = [], []
    other_coords, other_colors = [], []

    for sample in samples:
        origin = sample.position
        target_px = (36.0 if sample.is_active else 24.0) * scale
        axis_len = _world_axis_length(region, rv3d, origin, target_px)
        alpha = 0.98 if sample.is_active else 0.72
        coords_bucket = active_coords if sample.is_active else other_coords
        colors_bucket = active_colors if sample.is_active else other_colors

        for direction, base_color in zip(_axis_directions(sample.matrix_world), _AXIS_COLORS):
            tip = origin + direction * axis_len
            color = (base_color[0], base_color[1], base_color[2], alpha)
            coords_bucket.append(tuple(origin))
            coords_bucket.append(tuple(tip))
            colors_bucket.append(color)
            colors_bucket.append(color)

    prev_depth = gpu.state.depth_test_get()
    prev_blend = gpu.state.blend_get()
    try:
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('ALPHA')
        line_shader = _shader('POLYLINE_SMOOTH_COLOR', fallback='SMOOTH_COLOR')
        if other_coords:
            _draw_polyline(line_shader, other_coords, other_colors, region, 1.8 * scale, smooth=True)
        if active_coords:
            _draw_polyline(line_shader, active_coords, active_colors, region, 2.8 * scale, smooth=True)
    except Exception as exc:  # noqa: BLE001 - never break Blender viewport redraw
        _LAST_ERROR = f'view: {exc!r}'
    finally:
        gpu.state.depth_test_set(prev_depth)
        gpu.state.blend_set(prev_blend)


def _circle_segments(cx, cy, radius, steps=24):
    verts = []
    for i in range(steps):
        a0 = (2.0 * math.pi * i) / steps
        a1 = (2.0 * math.pi * (i + 1)) / steps
        verts.append((cx + math.cos(a0) * radius, cy + math.sin(a0) * radius))
        verts.append((cx + math.cos(a1) * radius, cy + math.sin(a1) * radius))
    return verts


def _disc_triangles(cx, cy, radius, steps=16):
    verts = []
    center = (cx, cy)
    for i in range(steps):
        a0 = (2.0 * math.pi * i) / steps
        a1 = (2.0 * math.pi * (i + 1)) / steps
        verts.append(center)
        verts.append((cx + math.cos(a0) * radius, cy + math.sin(a0) * radius))
        verts.append((cx + math.cos(a1) * radius, cy + math.sin(a1) * radius))
    return verts


def _rect_triangles(x0, y0, x1, y1):
    return [
        (x0, y0), (x1, y0), (x1, y1),
        (x0, y0), (x1, y1), (x0, y1),
    ]


def _rect_border_segments(x0, y0, x1, y1):
    return [
        (x0, y0), (x1, y0),
        (x1, y0), (x1, y1),
        (x1, y1), (x0, y1),
        (x0, y1), (x0, y0),
    ]


def _dashed_segments_2d(p0, p1, dash_len, gap_len):
    x0, y0 = p0
    x1, y1 = p1
    total = math.hypot(x1 - x0, y1 - y0)
    if total < 1e-4:
        return []
    dx = (x1 - x0) / total
    dy = (y1 - y0) / total
    verts = []
    pos = 0.0
    step = max(2.0, dash_len + gap_len)
    while pos < total:
        end = min(total, pos + dash_len)
        verts.append((x0 + dx * pos, y0 + dy * pos))
        verts.append((x0 + dx * end, y0 + dy * end))
        pos += step
    return verts


def _diamond_segments_2d(cx, cy, radius):
    return [
        (cx, cy + radius), (cx + radius, cy),
        (cx + radius, cy), (cx, cy - radius),
        (cx, cy - radius), (cx - radius, cy),
        (cx - radius, cy), (cx, cy + radius),
    ]


def _sample_accent(sample):
    if sample.bone_missing or sample.is_drifted:
        return _WARN_COLOR
    return _ACTIVE_COLOR if sample.is_active else _SELECTED_COLOR


def _draw_triangles_2d(shader, verts, color):
    if not verts:
        return
    shader.bind()
    shader.uniform_float('color', color)
    batch = batch_for_shader(shader, 'TRIS', {'pos': verts})
    batch.draw(shader)


def _draw_axis_tip_labels(sample, region, rv3d, scale, font_id):
    """Draw tiny X/Y/Z glyphs at the 3D axis tips of the active attachment."""
    origin = sample.position
    axis_len = _world_axis_length(region, rv3d, origin, 36.0 * scale)
    tip_size = max(8, int(round(8.5 * scale)))
    blf.size(font_id, tip_size)
    blf.enable(font_id, blf.SHADOW)
    blf.shadow(font_id, 3, 0.0, 0.0, 0.0, 0.9)
    blf.shadow_offset(font_id, 1, -1)
    try:
        origin_2d = view3d_utils.location_3d_to_region_2d(region, rv3d, origin)
        if origin_2d is None:
            return
        for axis_char, direction, color in zip(_AXIS_LABELS, _axis_directions(sample.matrix_world), _AXIS_COLORS):
            tip_2d = view3d_utils.location_3d_to_region_2d(region, rv3d, origin + direction * axis_len)
            if tip_2d is None:
                continue
            vec = tip_2d - origin_2d
            if vec.length < 8.0 * scale:
                continue
            pos_2d = tip_2d + vec.normalized() * (6.0 * scale)
            gw, gh = blf.dimensions(font_id, axis_char)
            blf.color(font_id, color[0], color[1], color[2], 0.98)
            blf.position(font_id, pos_2d.x - 0.5 * gw, pos_2d.y - 0.4 * gh, 0.0)
            blf.draw(font_id, axis_char)
    finally:
        blf.disable(font_id, blf.SHADOW)


def _draw_pixel_2d():
    """POST_PIXEL handler: draw crisp 2D locator rings, leader lines, and name/position labels."""
    context = bpy.context
    if not overlay_enabled(context):
        return
    region = getattr(context, 'region', None)
    rv3d = getattr(context, 'region_data', None)
    if region is None or rv3d is None or region.width <= 0 or region.height <= 0:
        return

    samples = selected_attachments(context)
    if not samples:
        return

    scale = _ui_scale(context)
    font_id = 0
    compact = len(samples) >= 4
    title_size = int(round((10.5 if compact else 11.5) * scale))
    sub_size = int(round((9.0 if compact else 9.5) * scale))
    pad_x = (6.5 if compact else 8.0) * scale
    pad_y = (4.0 if compact else 5.0) * scale
    bar_w = 3.0 * scale
    line_gap = 2.5 * scale

    insets = _safe_insets(context, ui_scale=scale)
    left_m, bottom_m, right_m, top_m = insets

    visible_entries = []
    anchors = []
    box_sizes = []
    offscreen_samples = []

    for sample in samples:
        projected = view3d_utils.location_3d_to_region_2d(region, rv3d, sample.position)
        in_view = (
            projected is not None
            and -12.0 <= projected.x <= region.width + 12.0
            and -12.0 <= projected.y <= region.height + 12.0
        )
        if not in_view:
            offscreen_samples.append(sample)
            continue

        sx, sy = float(projected.x), float(projected.y)
        title, subtitle = format_label_lines(sample)
        blf.size(font_id, title_size)
        tw, th = blf.dimensions(font_id, title)
        blf.size(font_id, sub_size)
        sw, sh = blf.dimensions(font_id, subtitle)

        th = max(th, float(title_size))
        sh = max(sh, float(sub_size))
        box_w = bar_w + pad_x * 2.0 + max(tw, sw)
        box_h = pad_y * 2.0 + th + line_gap + sh + 3.0 * scale

        visible_entries.append((sample, sx, sy, title, subtitle, th, sh))
        anchors.append((sx, sy))
        box_sizes.append((box_w, box_h))

    if not visible_entries and not offscreen_samples:
        return

    rects = layout_labels(anchors, box_sizes, region.width, region.height,
                          ui_scale=scale, insets=insets) if visible_entries else []

    prev_depth = gpu.state.depth_test_get()
    prev_blend = gpu.state.blend_get()
    try:
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('ALPHA')

        fill_shader = _shader('UNIFORM_COLOR')
        line_shader = _shader('POLYLINE_UNIFORM_COLOR', fallback='UNIFORM_COLOR')

        # Pass 1: leader lines, drift links, locator reticles, and active X/Y/Z axis tips.
        for (sample, sx, sy, _title, _subtitle, _th, _sh), (x0, y0, x1, y1) in zip(visible_entries, rects):
            accent = _sample_accent(sample)
            ring_r = (8.5 if sample.is_active else 6.5) * scale
            dot_r = (3.2 if sample.is_active else 2.6) * scale

            if sample.is_drifted and sample.bone_position is not None:
                bone_2d = view3d_utils.location_3d_to_region_2d(region, rv3d, sample.bone_position)
                if bone_2d is not None:
                    bx, by = float(bone_2d.x), float(bone_2d.y)
                    dashed = _dashed_segments_2d((sx, sy), (bx, by), 6.0 * scale, 4.0 * scale)
                    if dashed:
                        _draw_polyline(line_shader, dashed, _SHADOW_DARK, region, 3.2 * scale, smooth=False)
                        _draw_polyline(line_shader, dashed, _WARN_COLOR, region, 1.6 * scale, smooth=False)
                    diamond = _diamond_segments_2d(bx, by, 5.5 * scale)
                    _draw_polyline(line_shader, diamond, _SHADOW_DARK, region, 3.4 * scale, smooth=False)
                    _draw_polyline(line_shader, diamond, _WARN_COLOR, region, 1.6 * scale, smooth=False)

            anchor_x = x0 if sx <= (x0 + x1) * 0.5 else x1
            anchor_y = max(y0 + 6.0 * scale, min(y1 - 6.0 * scale, (y0 + y1) * 0.5))
            dx = anchor_x - sx
            dy = anchor_y - sy
            dist = math.hypot(dx, dy)
            if dist > ring_r + 2.0:
                start_x = sx + (dx / dist) * ring_r
                start_y = sy + (dy / dist) * ring_r
                elbow_x = anchor_x + (-8.0 * scale if anchor_x == x0 else 8.0 * scale)
                leader = [(start_x, start_y), (elbow_x, anchor_y), (elbow_x, anchor_y), (anchor_x, anchor_y)]
                _draw_polyline(line_shader, leader, _SHADOW_DARK, region, 3.2 * scale, smooth=False)
                _draw_polyline(line_shader, leader, accent, region, 1.5 * scale, smooth=False)

            ring_segs = _circle_segments(sx, sy, ring_r)
            _draw_polyline(line_shader, ring_segs, _SHADOW_DARK, region, 3.8 * scale, smooth=False)
            _draw_polyline(line_shader, ring_segs, accent, region, 1.8 * scale, smooth=False)

            if sample.is_active:
                tick_in = ring_r + 1.5 * scale
                tick_out = ring_r + 6.0 * scale
                cross = [
                    (sx - tick_out, sy), (sx - tick_in, sy),
                    (sx + tick_in, sy), (sx + tick_out, sy),
                    (sx, sy - tick_out), (sx, sy - tick_in),
                    (sx, sy + tick_in), (sx, sy + tick_out),
                ]
                _draw_polyline(line_shader, cross, _SHADOW_DARK, region, 3.4 * scale, smooth=False)
                _draw_polyline(line_shader, cross, accent, region, 1.6 * scale, smooth=False)

            _draw_triangles_2d(fill_shader, _disc_triangles(sx, sy, dot_r + 1.2 * scale), _SHADOW_DARK)
            _draw_triangles_2d(fill_shader, _disc_triangles(sx, sy, dot_r), (1.0, 1.0, 1.0, 1.0))

            if sample.is_active:
                _draw_axis_tip_labels(sample, region, rv3d, scale, font_id)

        # Pass 2: on-screen label cards & text (active drawn last so it stays on top).
        for (sample, _sx, _sy, title, subtitle, _th, sh), (x0, y0, x1, y1) in zip(visible_entries, rects):
            accent = _sample_accent(sample)

            _draw_triangles_2d(fill_shader, _rect_triangles(x0, y0, x1, y1), _BG_COLOR)
            _draw_triangles_2d(fill_shader, _rect_triangles(x0, y0, x0 + bar_w, y1), accent)
            border_color = (accent[0], accent[1], accent[2], 0.85 if sample.is_active else 0.55)
            _draw_polyline(line_shader, _rect_border_segments(x0, y0, x1, y1),
                           border_color, region, 1.2 * scale, smooth=False)

            text_x = x0 + bar_w + pad_x
            sub_y = y0 + pad_y + 2.5 * scale
            title_y = sub_y + sh + line_gap

            blf.enable(font_id, blf.SHADOW)
            blf.shadow(font_id, 3, 0.0, 0.0, 0.0, 0.85)
            blf.shadow_offset(font_id, 1, -1)

            blf.size(font_id, title_size)
            blf.color(font_id, *(_TEXT_PRIMARY_ACTIVE if sample.is_active else _TEXT_PRIMARY_SELECTED))
            blf.position(font_id, text_x, title_y, 0.0)
            blf.draw(font_id, title)

            blf.size(font_id, sub_size)
            blf.color(font_id, *_TEXT_SECONDARY)
            blf.position(font_id, text_x, sub_y, 0.0)
            blf.draw(font_id, subtitle)

            blf.disable(font_id, blf.SHADOW)

        # Pass 3: directional edge badges for selected attachments outside the current view.
        occupied_edge = list(rects)
        for sample in offscreen_samples:
            accent = _sample_accent(sample)
            title, subtitle = format_label_lines(sample)
            # Measure with a placeholder arrow prefix first, then format exact arrow.
            blf.size(font_id, title_size)
            tw, th = blf.dimensions(font_id, f'▶ {title}')
            blf.size(font_id, sub_size)
            sw, sh = blf.dimensions(font_id, subtitle)
            th = max(th, float(title_size))
            sh = max(sh, float(sub_size))
            bw = bar_w + pad_x * 2.0 + max(tw, sw)
            bh = pad_y * 2.0 + th + line_gap + sh + 3.0 * scale

            arrow, rect = offscreen_direction_and_edge(sample.position, region, rv3d, insets, bw, bh)
            x0, y0, x1, y1 = rect
            # Avoid stacking multiple off-screen badges directly on top of each other.
            if any(_rects_overlap(rect, other, pad=4.0 * scale) for other in occupied_edge):
                step = bh + 5.0 * scale
                min_y = float(bottom_m)
                max_y = max(min_y + bh, float(region.height) - float(top_m))
                for k in range(1, 16):
                    for sign in (-1.0, 1.0):
                        cy0 = y0 + sign * k * step
                        if cy0 < min_y or cy0 + bh > max_y:
                            continue
                        cand = (x0, cy0, x0 + bw, cy0 + bh)
                        if not any(_rects_overlap(cand, other, pad=4.0 * scale) for other in occupied_edge):
                            x0, y0, x1, y1 = cand
                            rect = cand
                            break
                    else:
                        continue
                    break
            occupied_edge.append(rect)

            label_text = f'{title} {arrow}' if arrow == '▶' else f'{arrow} {title}'
            _draw_triangles_2d(fill_shader, _rect_triangles(x0, y0, x1, y1), _BG_COLOR)
            bar_x0 = x1 - bar_w if arrow == '▶' else x0
            _draw_triangles_2d(fill_shader, _rect_triangles(bar_x0, y0, bar_x0 + bar_w, y1), accent)
            _draw_polyline(line_shader, _rect_border_segments(x0, y0, x1, y1),
                           (accent[0], accent[1], accent[2], 0.9 if sample.is_active else 0.6),
                           region, 1.4 * scale, smooth=False)

            text_x = (x0 + pad_x) if arrow == '▶' else (x0 + bar_w + pad_x)
            sub_y = y0 + pad_y + 2.5 * scale
            title_y = sub_y + sh + line_gap

            blf.enable(font_id, blf.SHADOW)
            blf.shadow(font_id, 3, 0.0, 0.0, 0.0, 0.85)
            blf.shadow_offset(font_id, 1, -1)

            blf.size(font_id, title_size)
            blf.color(font_id, *(_TEXT_PRIMARY_ACTIVE if sample.is_active else _TEXT_PRIMARY_SELECTED))
            blf.position(font_id, text_x, title_y, 0.0)
            blf.draw(font_id, label_text)

            blf.size(font_id, sub_size)
            blf.color(font_id, *_TEXT_SECONDARY)
            blf.position(font_id, text_x, sub_y, 0.0)
            blf.draw(font_id, subtitle)

            blf.disable(font_id, blf.SHADOW)
    except Exception as exc:  # noqa: BLE001 - never break Blender viewport redraw
        global _LAST_ERROR
        _LAST_ERROR = f'pixel: {exc!r}'
    finally:
        gpu.state.depth_test_set(prev_depth)
        gpu.state.blend_set(prev_blend)


def tag_redraw_view3d(context=None):
    """Trigger redraw on every open 3D Viewport so overlay updates immediately."""
    wm = getattr(context, 'window_manager', None) if context is not None else None
    if wm is None:
        wm = getattr(bpy.context, 'window_manager', None)
    if wm is None:
        return
    for window in wm.windows:
        screen = getattr(window, 'screen', None)
        if screen is None:
            continue
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def is_registered():
    return _HANDLERS['view'] is not None and _HANDLERS['pixel'] is not None


def register():
    """Install SpaceView3D draw handlers (idempotent)."""
    if _HANDLERS['view'] is None:
        _HANDLERS['view'] = bpy.types.SpaceView3D.draw_handler_add(
            _draw_view_3d, (), 'WINDOW', 'POST_VIEW')
    if _HANDLERS['pixel'] is None:
        _HANDLERS['pixel'] = bpy.types.SpaceView3D.draw_handler_add(
            _draw_pixel_2d, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    """Remove SpaceView3D draw handlers."""
    for key in ('view', 'pixel'):
        handler = _HANDLERS[key]
        if handler is not None:
            try:
                bpy.types.SpaceView3D.draw_handler_remove(handler, 'WINDOW')
            except (ValueError, RuntimeError):
                pass
            _HANDLERS[key] = None
