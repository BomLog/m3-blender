# -*- coding: utf-8 -*-
"""Read M3 attachment points.

An attachment point (``ATT_``) carries no transform of its own: it is a name
bound to a bone index, and the game uses that bone's transform.  That is why the
record here is only ``{index, name, bone}``.
"""


def text_of(section):
    if section is None:
        return ''
    return ''.join(chr(c) for c in section if c != 0)


def read_attachments(doc):
    """All attachment points of the model, in file order."""
    model = doc.model
    section = doc[model.attachment_points]
    records = []

    for index, attachment in enumerate(section):
        name_section = doc[attachment.name] if attachment.name.entries else None
        records.append({
            'index': index,
            'name': text_of(name_section),
            'bone': getattr(attachment, 'bone', -1),
        })
    return records
