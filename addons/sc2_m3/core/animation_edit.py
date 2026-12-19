"""Reference-safe helpers for creating and rearranging animation collections."""
from .animations import TRACK_SECTIONS, text_of


def replace_section(doc, owner, field, version=0, content=()):
    reference = getattr(owner, field)
    for section in doc:
        section.references[:] = [ref for ref in section.references if ref is not reference]
    section = doc.section_for_reference(owner, field, version=version)
    section.content = list(content)
    reference.index = len(doc) - 1
    reference.entries = len(section)
    return section


def section(doc, owner, field, version=0):
    reference = getattr(owner, field)
    if reference.index:
        return doc[reference.index]
    return replace_section(doc, owner, field, version)


def clip_groups(doc):
    groups = doc[doc.model.sequence_transformation_groups]
    return {text_of(doc[sequence.name]): groups[i]
            for i, sequence in enumerate(doc[doc.model.sequences]) if i < len(groups)}


def tracks(doc, collection):
    result = {}
    for identifier, ref in zip(doc[collection.anim_ids], doc[collection.anim_refs]):
        kind, index = int(ref) >> 16, int(ref) & 0xffff
        if kind >= len(TRACK_SECTIONS):
            raise ValueError(f'未知动画轨道类型 {kind}')
        field = TRACK_SECTIONS[kind]
        blocks = doc[getattr(collection, field)]
        if index >= len(blocks):
            raise ValueError(f'{field}: 动画轨道索引越界')
        result[int(identifier)] = (field, blocks[index])
    return result


def write_tracks(doc, collection, values):
    """Re-index blocks without changing frames or key values."""
    blocks = {field: [] for field in TRACK_SECTIONS}
    ids, refs = [], []
    for identifier, (field, block) in sorted(values.items()):
        ids.append(identifier)
        refs.append((TRACK_SECTIONS.index(field) << 16) | len(blocks[field]))
        blocks[field].append(block)
    replace_section(doc, collection, 'anim_ids', content=ids)
    replace_section(doc, collection, 'anim_refs', content=refs)
    for field, content in blocks.items():
        replace_section(doc, collection, field, content=content)


def sync_sts(doc):
    """Reuse existing STS memberships; add records only for changed track sets."""
    collections = doc[doc.model.sequence_transformation_collections]
    if len(collections) > 65535:
        raise ValueError('动画轨道集数量超过 M3 限制')
    if not collections:
        return
    table = section(doc, doc.model, 'sts')
    memberships = [tuple(sorted(set(doc[record.anim_ids]))) for record in table]
    indices = {members: i for i, members in enumerate(memberships)}
    for collection in collections:
        members = tuple(sorted(set(doc[collection.anim_ids])))
        index = collection.sts_index
        if not (0 <= index < len(memberships) and memberships[index] == members):
            index = indices.get(members)
            if index is None:
                if len(table) >= 65536:
                    raise ValueError('动画成员索引表超过 M3 限制')
                index = len(table)
                record = table.content_add()
                replace_section(doc, record, 'anim_ids', content=members)
                memberships.append(members)
                indices[members] = index
        collection.sts_index = collection.sts_index_fb = index
