# -*- coding: utf-8 -*-
"""Read the non-geometry scene objects of an M3 model.

Four kinds, all plain records so this module stays free of ``bpy``:

* hit test volumes (``MODL.hittest_tight`` + ``MODL.hittests``): the tight volume
  used for drag-select bounds and the fuzzy volumes used for click tests
* attachment volumes (``ATVL``): areas a shield/target attachment covers
* lights (``LITE``)
* cameras (``CAM_``)

Volumes carry an optional explicit mesh (``vertices`` + ``face_data``); when that
is empty the shape is a primitive described by ``shape`` and ``size0..2``.
"""

VOLUME_SHAPES = ('CUBE', 'SPHERE', 'CAPSULE', 'CYLINDER', 'MESH')

LIGHT_SHAPES = ('DIRECTIONAL', 'POINT', 'SPOT')

#: shape ids used by LITE
LIGHT_SHAPE_IDS = {0: 'DIRECTIONAL', 1: 'POINT', 2: 'SPOT'}


def text_of(section):
    if section is None:
        return ''
    return ''.join(chr(c) for c in section if c != 0)


def _shape_name(index):
    if 0 <= index < len(VOLUME_SHAPES):
        return VOLUME_SHAPES[index]
    return 'CUBE'


def _matrix_floats(matrix):
    """16 floats, M3 row-major order (translation in the last row)."""
    if matrix is None:
        return None
    return [
        matrix.x.x, matrix.x.y, matrix.x.z, matrix.x.w,
        matrix.y.x, matrix.y.y, matrix.y.z, matrix.y.w,
        matrix.z.x, matrix.z.y, matrix.z.z, matrix.z.w,
        matrix.w.x, matrix.w.y, matrix.w.z, matrix.w.w,
    ]


def _volume_mesh(doc, reference_vertices, reference_faces):
    vertices = []
    if reference_vertices is not None and reference_vertices.entries:
        vertices = [(v.x, v.y, v.z) for v in doc[reference_vertices]]

    faces = []
    if reference_faces is not None and reference_faces.entries:
        indices = list(doc[reference_faces])
        for start in range(0, len(indices) - 2, 3):
            faces.append((indices[start], indices[start + 1], indices[start + 2]))

    return vertices, faces


def _volume_record(doc, volume, name, bones):
    sizes = (getattr(volume, 'size0', 0.0), getattr(volume, 'size1', 0.0),
             getattr(volume, 'size2', 0.0))
    vertices, faces = _volume_mesh(doc, volume.vertices, volume.face_data)
    return {
        'name': name,
        'bone': max(-1, int(bones[0])),
        'bones': bones,
        'shape': _shape_name(int(getattr(volume, 'shape', 0))),
        'sizes': sizes,
        'matrix': _matrix_floats(getattr(volume, 'matrix', None)),
        'vertices': vertices,
        'faces': faces,
    }


def read_hittests(doc):
    """The tight volume first (when present), then every fuzzy volume."""
    model = doc.model
    records = []

    tight = getattr(model, 'hittest_tight', None)
    if tight is not None and int(getattr(tight, 'bone', -1)) >= 0:
        records.append(_volume_record(doc, tight, 'HitTestTight',
                                      (int(tight.bone), -1, -1)))

    for index, volume in enumerate(doc[model.hittests]):
        bone = int(getattr(volume, 'bone', -1))
        name = f'HitTestFuzzy{index:02d}' if index else 'HitTestFuzzy'
        records.append(_volume_record(doc, volume, name, (bone, -1, -1)))

    return records


def read_attachment_volumes(doc):
    model = doc.model
    records = []
    for index, volume in enumerate(doc[model.attachment_volumes]):
        bones = (int(getattr(volume, 'bone0', -1)), int(getattr(volume, 'bone1', -1)),
                 int(getattr(volume, 'bone2', -1)))
        records.append(_volume_record(doc, volume, f'AttachmentVolume{index:02d}', bones))
    return records


def read_lights(doc):
    model = doc.model
    records = []

    for index, light in enumerate(doc[model.lights]):
        color = getattr(light, 'color', None)
        color_default = color.default if color is not None else None
        records.append({
            'index': index,
            'name': f'Light{index:02d}',
            'shape': LIGHT_SHAPE_IDS.get(int(getattr(light, 'shape', 1)), 'POINT'),
            'bone': int(getattr(light, 'bone', -1)),
            'color': (color_default.x, color_default.y, color_default.z)
            if color_default is not None else (1.0, 1.0, 1.0),
            'intensity': getattr(light.intensity, 'default', 1.0)
            if hasattr(light, 'intensity') else 1.0,
            'attenuation_far': getattr(light.attenuation_far, 'default', 0.0)
            if hasattr(light, 'attenuation_far') else 0.0,
            'attenuation_near': getattr(light.attenuation_near, 'default', 0.0)
            if hasattr(light, 'attenuation_near') else 0.0,
            'hotspot': getattr(light.hotspot, 'default', 0.0)
            if hasattr(light, 'hotspot') else 0.0,
            'falloff': getattr(light.falloff, 'default', 0.0)
            if hasattr(light, 'falloff') else 0.0,
        })
    return records


def read_cameras(doc):
    model = doc.model
    records = []

    for index, camera in enumerate(doc[model.cameras]):
        name = text_of(doc[camera.name]) if camera.name.entries else ''
        records.append({
            'index': index,
            'name': name or f'Camera{index:02d}',
            'bone': int(getattr(camera, 'bone', -1)),
            'field_of_view': getattr(camera.field_of_view, 'default', 0.0)
            if hasattr(camera, 'field_of_view') else 0.0,
            'near_clip': getattr(camera.near_clip, 'default', 0.1)
            if hasattr(camera, 'near_clip') else 0.1,
            'far_clip': getattr(camera.far_clip, 'default', 100.0)
            if hasattr(camera, 'far_clip') else 100.0,
        })
    return records
