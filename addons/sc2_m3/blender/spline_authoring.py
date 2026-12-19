"""Ordered SRIB endpoints, preserving imported records and their animation refs."""
import json
import math
import uuid

from . import archive, nodes
from ..core.document import M3Document
from ..core import animation_edit, animations

CONTROLS = 'sc2_m3_spline_controls'
SETTINGS = 'sc2_m3_spline_settings'
SIMULATION_FIELDS = ('noise_amplitude','noise_frequency','noise_cohesion','noise_edge',
                     'gravity','local_forces','world_forces','scale_anim_mid',
                     'color_anim_mid','alpha_anim_mid')
SCALARS = ('velocity', 'velocity_base_fac', 'velocity_end_fac', 'yaw', 'pitch')
VAR_SCALARS = (
    'yaw_var_shape', 'yaw_var_amplitude', 'yaw_var_frequency',
    'pitch_var_shape', 'pitch_var_amplitude', 'pitch_var_frequency',
    'velocity_var_shape', 'velocity_var_amplitude', 'velocity_var_frequency',
)
ALL_SCALARS = SCALARS + VAR_SCALARS
POINT_TOKEN = 'animation_token'


def supported(obj):
    return obj is not None and (obj.get(nodes.NODE_PROP) == 'spline_ribbon' or
                               'sc2_m3_ribbon' in obj)


def supports_settings(obj):
    return supported(obj) or (obj is not None and obj.get(nodes.NODE_PROP) == 'ribbon')


def defaults(velocity=4.):
    base = dict(source=-1, bone='', offset=[0., 0., 0.], direction=[0., 0., 1.],
                velocity=velocity, velocity_base_fac=1., velocity_end_fac=1., yaw=0., pitch=0.)
    for field in VAR_SCALARS:
        base[field] = 0 if field.endswith('_shape') else 0.0
    return base


def settings(obj):
    if not supports_settings(obj):
        raise ValueError('请选择丝带或样条丝带节点')
    if nodes.NODE_PROP in obj:
        values = obj.get(nodes.VALUE_PROP) or {}
        result = {key: values.get(key, .5 if key.endswith('_mid') else 0.)
                  for key in SIMULATION_FIELDS}
    else:
        doc = M3Document.load_bytes(archive.load(obj.parent))
        ribbon = doc[doc.model.ribbons][obj['sc2_m3_ribbon']]
        result = {key:getattr(ribbon,key) for key in SIMULATION_FIELDS}
    result.update(dict(obj.get(SETTINGS) or {}))
    for key in ('local_forces','world_forces'):
        result[key] = int(result[key])
    return result


def set_settings(obj, values):
    if not supports_settings(obj) or set(values) - set(SIMULATION_FIELDS):
        raise ValueError('无效的丝带模拟参数')
    if not all(math.isfinite(v) for v in values.values()):
        raise ValueError('样条模拟参数必须是有限数值')
    for key,value in values.items():
        if key in ('local_forces','world_forces') and (int(value)!=value or not 0<=value<=65535):
            raise ValueError('力场通道掩码必须在 0–65535 之间')
        if (key.endswith('_mid') or key=='noise_edge') and not 0<=value<=1:
            raise ValueError('中点与边缘比例必须在 0–1 之间')
        if key in ('noise_amplitude','noise_frequency') and value<0:
            raise ValueError('噪波振幅与频率不能为负')
    current = dict(obj.get(SETTINGS) or {})
    current.update(values)
    obj[SETTINGS] = current


def source_points(obj, doc):
    if nodes.NODE_PROP in obj:
        return []
    index = obj.get('sc2_m3_ribbon', -1)
    ribbons = doc[doc.model.ribbons]
    if not 0 <= index < len(ribbons):
        raise ValueError(f'{obj.name}: 找不到原始丝带')
    return list(doc[ribbons[index].spline])


def controls(obj):
    if not supported(obj) or obj.parent is None or obj.parent.type != 'ARMATURE':
        raise ValueError('请选择样条丝带节点')
    if CONTROLS in obj:
        return json.loads(obj[CONTROLS])
    if nodes.NODE_PROP in obj:
        return [defaults(float((obj.get(nodes.VALUE_PROP) or {}).get('velocity', 4.)))]
    doc = M3Document.load_bytes(archive.load(obj.parent))
    bones = doc[doc.model.bones]
    result = []
    for index, point in enumerate(source_points(obj, doc)):
        item = defaults()
        item.update(source=index, bone=animations.text_of(doc[bones[point.bone].name]),
                    offset=[getattr(point.emission_offset, axis) for axis in 'xyz'],
                    direction=[getattr(point.emission_vector, axis) for axis in 'xyz'])
        item.update({field: getattr(point, field).default for field in SCALARS})
        for field in VAR_SCALARS:
            raw = getattr(point, field, 0)
            item[field] = int(raw) if field.endswith('_shape') else float(getattr(raw, 'default', raw))
        result.append(item)
    return result


def validate(obj, item):
    if item['bone'] and item['bone'] not in obj.parent.data.bones:
        raise ValueError('控制点绑定骨骼不存在：' + item['bone'])
    values = [*item['offset'], *item['direction'], *(item.get(field, 0.) for field in ALL_SCALARS)]
    if len(item['offset']) != 3 or len(item['direction']) != 3 or not all(math.isfinite(v) for v in values):
        raise ValueError('控制点参数必须是有限数值，偏移和方向需要三个分量')
    if sum(v*v for v in item['direction']) < 1e-12:
        raise ValueError('控制点方向不能为零向量')


def save(obj, items):
    if not items:
        raise ValueError('样条丝带至少保留一个控制点')
    obj[CONTROLS] = json.dumps(items, ensure_ascii=False, allow_nan=False)


def add(obj, **values):
    check_fields(values)
    items = controls(obj)
    item = defaults()
    item.update(values)
    validate(obj, item)
    items.append(item)
    save(obj, items)
    return len(items)-1


def update(obj, index, **values):
    check_fields(values)
    items = controls(obj)
    check_index(items, index)
    items[index].update(values)
    validate(obj, items[index])
    save(obj, items)


def check_fields(values):
    if set(values) - {'bone', 'offset', 'direction', *ALL_SCALARS}:
        raise ValueError('控制点包含不支持的编辑字段')


def check_index(items, index):
    if not 0 <= index < len(items):
        raise ValueError('控制点已删除或索引无效，请重新打开编辑器')


def point_token(obj, index):
    """Persist identity only when animation is bound; list order is not identity."""
    items = controls(obj)
    check_index(items, index)
    if POINT_TOKEN not in items[index]:
        items[index][POINT_TOKEN] = uuid.uuid4().hex
        save(obj, items)
    return items[index][POINT_TOKEN]


def point_index(obj, token, source=False):
    matches = [(i,item) for i,item in enumerate(controls(obj)) if item.get(POINT_TOKEN)==token]
    if len(matches)!=1:
        raise ValueError('动画绑定的样条控制点已删除或身份重复')
    index,item = matches[0]
    return item.get('source',-1) if source else index


def remove(obj, index):
    items = controls(obj)
    check_index(items, index)
    if len(items)==1:
        raise ValueError('样条丝带至少保留一个控制点')
    removed = items.pop(index)
    save(obj, items)
    token = removed.get(POINT_TOKEN)
    if token:
        from . import parameter_animation as params
        for prop,spec in list(params.bindings(obj.parent).items()):
            if spec.get('point')==token and params.find_target(obj.parent,spec)==obj:
                params.unbind(obj.parent,prop)


def move(obj, index, direction):
    items = controls(obj)
    check_index(items, index)
    check_index(items, index+direction)
    item = items.pop(index)
    items.insert(index+direction, item)
    save(obj, items)


def apply(doc, armature, node_entries):
    bones = {animations.text_of(doc[bone.name]): index for index, bone in enumerate(doc[doc.model.bones])}
    for obj in armature.children:
        if not supports_settings(obj) or (CONTROLS not in obj and SETTINGS not in obj):
            continue
        target = node_entries.get(obj.name)
        if target is None:
            target = doc[doc.model.ribbons][obj['sc2_m3_ribbon']]
        if SETTINGS in obj:
            nodes.write_values(target, dict(obj[SETTINGS]))
        if CONTROLS not in obj or not supported(obj):
            continue
        items = controls(obj)
        if not items:
            raise ValueError('样条丝带至少保留一个控制点')
        # Native copies already own detached spline references and track IDs.
        # Re-reading the source index would re-share their parameter animation.
        original = list(doc[target.spline]) if obj.get('sc2_m3_native_copy') else source_points(obj, doc)
        section = animation_edit.replace_section(doc, target, 'spline')
        for item in items:
            source = item.get('source', -1)
            if source >= 0:
                if source >= len(original):
                    raise ValueError('原始控制点不存在，请重新导入模型')
                previous = original[source]
                point = section.desc.instance(section.desc.instances_to_bytearray([previous]))
                section.content.append(point)
            else:
                validate(obj, item)
                point = section.content_add()
            # A native zero vector or unusual original value is preserved. Only
            # edited/new values are validated by the editing API above.
            if item['bone'] and item['bone'] not in bones:
                raise ValueError('控制点绑定骨骼不存在：' + item['bone'])
            point.bone = bones[item['bone']] if item['bone'] else target.bone
            for field, key in (('emission_offset', 'offset'), ('emission_vector', 'direction')):
                for axis, value in zip('xyz', item[key]):
                    setattr(getattr(point, field), axis, value)
            nodes.write_values(point, {field: item[field] for field in ALL_SCALARS if field in item})
    doc.resolve()
    doc.sync_reference_counts()
