"""Named scene authoring export masks (Art Tools §17), separate from raw M3 bytes."""
import json
from . import animations
from ..core import animations as core_anim,animation_edit

SETS='sc2_m3_animation_sets'
ACTIVE='sc2_m3_active_animation_set'
TIMELINE='sc2_m3_update_timeline'
SORT='sc2_m3_sort_clips_by_time'
DEFAULT='Default'


def groups(arm):return json.loads(arm.get(SETS,'{}'))
def active(arm):return arm.get(ACTIVE,DEFAULT)
def enabled(arm,clip):return clip not in groups(arm).get(active(arm),[])


def select(arm,name):
    if name!=DEFAULT and name not in groups(arm):raise ValueError('动画集合不存在：'+name)
    arm[ACTIVE]=name


def create(arm,name):
    name=name.strip()
    if not name or any(ord(c)<32 for c in name):raise ValueError('集合名称不能为空或包含控制字符')
    values=groups(arm)
    if name==DEFAULT or name in values:raise ValueError('集合名称已存在：'+name)
    values[name]=list(values.get(active(arm),[]))
    arm[SETS]=json.dumps(values,ensure_ascii=False);arm[ACTIVE]=name


def remove(arm,name):
    values=groups(arm)
    if name==DEFAULT:raise ValueError('默认集合不能删除')
    if name not in values:raise ValueError('动画集合不存在：'+name)
    del values[name];arm[SETS]=json.dumps(values,ensure_ascii=False)
    if active(arm)==name:arm[ACTIVE]=DEFAULT


def toggle(arm,clip):
    if clip not in animations.clip_names(arm):raise ValueError('动画片段不存在：'+clip)
    name=active(arm);values=groups(arm)
    if name==DEFAULT:raise ValueError('默认集合始终导出全部片段，请先新建集合')
    disabled=set(values[name])
    if clip in disabled:disabled.remove(clip)
    else:disabled.add(clip)
    values[name]=sorted(disabled);arm[SETS]=json.dumps(values,ensure_ascii=False)


def invert(arm):
    values=groups(arm);name=active(arm)
    if name==DEFAULT:raise ValueError('默认集合不能反选')
    values[name]=[clip for clip in animations.clip_names(arm) if clip not in values[name]]
    arm[SETS]=json.dumps(values,ensure_ascii=False)


def remap(arm,old,new=None,copy=False):
    values=groups(arm)
    for disabled in values.values():
        if old in disabled:
            if not copy:disabled.remove(old)
            if new is not None and new not in disabled:disabled.append(new)
    if values:arm[SETS]=json.dumps(values,ensure_ascii=False)


def ordered(arm,by_time=False):
    names=animations.clip_names(arm)
    def start(name):
        action=animations.action_for_clip(arm,name)
        return int(action.get(animations.CLIP_START_PROP,0)) if action else 0
    return sorted(names,key=lambda name:(start(name) if by_time else 0,name.casefold()))


def adopt_range(scene,arm):
    action=arm.animation_data.action if arm.animation_data else None
    if action is None:raise ValueError('请先选择片段')
    rate=scene.render.fps/scene.render.fps_base
    start=round(scene.frame_start*1000/rate);end=round(scene.frame_end*1000/rate)
    if start<0 or end<=start:raise ValueError('时间轴范围必须为非负且结束晚于开始')
    action[animations.CLIP_START_PROP]=start;action[animations.CLIP_END_PROP]=end


def update_timeline(scene,arm,action):
    if arm.get(TIMELINE,False):
        rate=scene.render.fps/scene.render.fps_base
        scene.frame_start=round(action.get(animations.CLIP_START_PROP,0)*rate/1000)
        scene.frame_end=max(scene.frame_start,round(action.get(animations.CLIP_END_PROP,1000)*rate/1000))


def filter_document(doc, keep_names):
    """Filter a disposable delivery document to retain only sequences in ``keep_names``."""
    keep_set = set(keep_names)
    seq = animation_edit.section(doc, doc.model, 'sequences')
    group = animation_edit.section(doc, doc.model, 'sequence_transformation_groups')
    keep = [i for i, s in enumerate(seq) if core_anim.text_of(doc[s.name]) in keep_set]
    if len(keep) == len(seq):
        return
    seq.content = [seq[i] for i in keep]
    group.content = [group[i] for i in keep if i < len(group)]
    collections = animation_edit.section(doc, doc.model, 'sequence_transformation_collections')
    used = sorted({int(index) for g in group for index in doc[g.stc_indices]})
    mapping = {old: new for new, old in enumerate(used)}
    for g in group:
        animation_edit.replace_section(doc, g, 'stc_indices', content=[mapping[i] for i in doc[g.stc_indices]])
    collections.content = [collections[i] for i in used]
    doc.resolve()
    doc.sync_reference_counts()
    animation_edit.sync_sts(doc)


def apply(doc, arm):
    """Filter only the disposable delivery document, retaining shared STC tracks."""
    disabled = set(groups(arm).get(active(arm), []))
    if not disabled:
        return
    seq = animation_edit.section(doc, doc.model, 'sequences')
    keep_names = [core_anim.text_of(doc[s.name]) for s in seq if core_anim.text_of(doc[s.name]) not in disabled]
    filter_document(doc, keep_names)
