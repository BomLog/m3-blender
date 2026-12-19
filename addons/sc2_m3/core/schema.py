# -*- coding: utf-8 -*-
"""M3 structure schema.

Reads ``structures.xml`` and turns it into versioned structure descriptions
that can read and write their own binary representation.

    Ported from m3studio / m3addon (GPL-2.0). Original author credits are in
    structures.xml. The vertex layout is not described by the XML; see
    ``vertexfmt.py``.
"""

import copy
import struct
from os import path
from sys import stderr
from xml.etree import ElementTree as ET

from .errors import M3Error

primitive_field_info = {
    'uint8': {'format': 'B', 'min': 0, 'max': (1 << 8) - 1},
    'int16': {'format': 'h', 'min': -1 << 15, 'max': (1 << 15) - 1},
    'uint16': {'format': 'H', 'min': 0, 'max': (1 << 16) - 1},
    'int32': {'format': 'i', 'min': -1 << 31, 'max': (1 << 31) - 1},
    'uint32': {'format': 'I', 'min': 0, 'max': (1 << 32) - 1},
    'uint64': {'format': 'Q', 'min': 0, 'max': (1 << 64) - 1},
    'float': {'format': 'f'},
}


def structures_from_tree(xml_path=None):
    """Parse structures.xml into ``{name: M3StructureHistory}``."""

    def parse_hex_str(hex_string):
        return bytes([int(hex_string[x + 2:x + 4], 16)
                      for x in range(0, len(hex_string) - 2, 2)]) if hex_string else None

    histories = {}
    root = ET.parse(xml_path).getroot()
    for xml_structure in root.findall('structure'):
        xml_structure_name = xml_structure.get('name')
        xml_versions = xml_structure.findall('versions')[0].findall('version')
        version_max = max(set([int(xml_version.get('number')) for xml_version in xml_versions]))
        version_to_size = {int(xml_version.get('number')): int(xml_version.get('size'))
                           for xml_version in xml_versions}

        all_field_versions = []
        for xml_field in xml_structure.findall('fields')[0].findall('field'):
            str_name = xml_field.get('name')
            str_type = xml_field.get('type')
            str_ref_to = xml_field.get('ref_to')
            str_size = xml_field.get('size')
            str_since_version = xml_field.get('since_version', None)
            str_till_version = xml_field.get('till_version', None)
            str_default_val = xml_field.get('default_value', None)
            str_expected_val = xml_field.get('expected_value', None)
            since_version = int(str_since_version) if str_since_version is not None else None
            till_version = int(str_till_version) if str_till_version is not None else None

            if str_type in primitive_field_info and 'int' in str_type:
                default_val = int(str_default_val, 0) if str_default_val else None
                expected_val = int(str_expected_val, 0) if str_expected_val else None
                bitmasks = {}
                xml_bits = xml_field.findall('bits')
                if len(xml_bits):
                    bitmasks = {xml_bit.get('name'): int(xml_bit.get('mask'), 0)
                                for xml_bit in xml_bits[0].findall('bit')}
                field = M3FieldInt(str_name, str_type, default_val or expected_val or 0,
                                   expected_val, bitmasks)

            elif str_type == 'float':
                default_val = float(str_default_val) if str_default_val else None
                expected_val = float(str_expected_val) if str_expected_val else None
                field = M3FieldFloat(str_name, str_type, default_val or expected_val or 0.0,
                                     expected_val)

            elif str_type is None:
                size = int(str_size)
                default_val = parse_hex_str(str_default_val)
                expected_val = parse_hex_str(str_expected_val)
                field = M3FieldBytes(str_name, size, default_val or expected_val or bytes(size),
                                     expected_val)
            else:
                v_pos = str_type.rfind('V')
                if v_pos != -1:
                    field_name = str_type[:v_pos]
                    field_version = int(str_type[v_pos + 1:])
                else:
                    field_name = str_type
                    field_version = 0
                field_struct_history = histories.get(field_name)
                if field_struct_history is None:
                    raise M3Error(f'{field_name} must be defined before {xml_structure_name}')
                field_desc = field_struct_history.get_version(field_version)
                field = M3FieldStructure(str_name, field_desc, str_ref_to)

            all_field_versions.append({ii: field for ii in range(
                since_version or 0,
                (till_version if till_version is not None else version_max) + 1)})

        histories[xml_structure_name] = M3StructureHistory(
            xml_structure_name, version_to_size, all_field_versions)

    return histories


class M3StructureHistory:
    """Container for information generally related to an M3 structure."""

    def __init__(self, name, version_to_size, field_versions):
        self.name = name
        self.primitive = self.name in {'U8__', 'I16_', 'U16_', 'I32_', 'U32_', 'I64_', 'U64_',
                                       'FLAG', 'REAL', 'CHAR'}
        self.field_versions = field_versions
        self.version_to_size = version_to_size
        self.version_to_description = {}
        # build every version once so size mismatches surface immediately
        for version in version_to_size:
            self.get_version(version)

    def get_version(self, version, md_version=34):
        desc_id = f'MD{md_version}_{version}'

        if (desc := self.version_to_description.get(desc_id)) is None:
            fields = {field.name: field for field_versions in self.field_versions
                      if (field := field_versions.get(version))}
            if md_version == 33:
                for field in fields.values():
                    if type(field) == M3FieldStructure:
                        new_field_desc_name = ('SmallReference'
                                               if field.desc.history.name == 'Reference'
                                               else field.desc.history.name)
                        new_field_desc = structures[new_field_desc_name].get_version(
                            field.desc.version, md_version)
                        fields[field.name] = M3FieldStructure(field.name, new_field_desc,
                                                              field.ref_to)

            calc_size = sum(field.size for field in fields.values())
            spec_size = self.version_to_size.get(version)
            if calc_size != spec_size and md_version == 34:
                offset = 0
                stderr.write(f'Offsets of {self.name} in version {version}:\n')
                for field in fields:
                    stderr.write(f'{offset}: {fields[field].name}\n')
                    offset += fields[field].size
                raise M3Error(f'Size mismatch: {self.name}V{version} '
                              f'specified={spec_size} calculated={calc_size}')
            self.version_to_description[desc_id] = (
                desc := M3StructureDescription(self, version, fields, calc_size))

        return desc


class M3StructureDescription:
    """Container for information relating to a specific version of a structure."""

    def __init__(self, history: M3StructureHistory, version, fields, size):
        self.history = history
        self.version = version
        self.fields = fields
        self.size = size

    def __str__(self):
        return f'{self.history.name}V{self.version}: {{{self.fields}}}'

    def instance(self, buffer=None, offset=0):
        return M3StructureData(self, buffer, offset)

    def instances(self, buffer, count):
        if self.history.primitive:
            return struct.unpack(f'<{count}' + self.fields['value'].struct_format.format[1:],
                                 buffer)
        vals = []
        instance_offset = 0
        for _ in range(count):
            vals.append(self.instance(buffer=buffer, offset=instance_offset))
            instance_offset += self.size
        return vals

    def instance_validate(self, instance, instance_name):
        if self.history.primitive:
            self.fields['value'].content_validate(instance, instance_name + '.value')
            return

        if not self == instance.desc:
            raise M3Error(f'M3 description of {instance_name} {instance} {instance.desc} '
                          f'does not match {self}')

        for field in self.fields.values():
            field.content_validate(getattr(instance, field.name),
                                   instance_name + '.' + field.name)

    def instances_to_bytearray(self, instances):
        raw_bytes = bytearray(self.size * len(instances))
        if self.history.primitive:
            struct.pack_into(f'<{len(instances)}' + self.fields['value'].struct_format.format[1:],
                             raw_bytes, 0, *instances)
        else:
            offset = 0
            for value in instances:
                value.to_buffer(raw_bytes, offset)
                offset += self.size
        return raw_bytes


class M3StructureData:
    """Container for M3 structure property values."""

    def __init__(self, desc: M3StructureDescription, buffer=None, offset=0):
        self.desc = desc

        if buffer is not None:
            self.from_buffer(buffer, offset)
        else:
            for field in self.desc.fields.values():
                field.default_set(self)

    def __str__(self):
        field_strings = list(f'{field_name}: {getattr(self, field_name)}'
                             for field_name in self.desc.fields)
        return f'{self.desc.history.name}V{self.desc.version} fields: {field_strings}'

    def __repr__(self):
        return f'{self.desc.history.name}V{self.desc.version}'

    def copy(self):
        data = copy.copy(self)
        for field in self.desc.fields.values():
            if type(field) == M3FieldStructure:
                setattr(data, field.name, getattr(self, field.name).copy())
        return data

    def from_buffer(self, buffer, offset):
        field_offset = offset
        for field in self.desc.fields.values():
            field.from_buffer(self, buffer, field_offset)
            field_offset += field.size

    def to_buffer(self, buffer, offset):
        field_offset = offset
        for field in self.desc.fields.values():
            field.to_buffer(self, buffer, field_offset)
            field_offset += field.size

    def bit_get(self, field_name, bit_name):
        field = self.desc.fields[field_name]
        mask = field.bit_mask_map[bit_name]
        return getattr(self, field_name) & mask != 0

    def bit_set(self, field_name, bit_name, value):
        field = self.desc.fields[field_name]
        mask = field.bit_mask_map[bit_name]
        int_val = getattr(self, field_name)
        if value is True:
            setattr(self, field_name, int_val | mask)
        elif int_val & mask != 0:
            setattr(self, field_name, int_val ^ mask)


class M3Field:
    """Container for information relating to a specific field."""

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.__class__.__name__

    def default_set(self, data: M3StructureData):
        setattr(data, self.name, getattr(self, 'default_value', ''))


class M3FieldStructure(M3Field):

    def __init__(self, name, desc: M3StructureDescription, ref_to=''):
        M3Field.__init__(self, name)
        self.desc = desc
        self.size = desc.size
        self.ref_to = ref_to

    def __repr__(self):
        if self.ref_to:
            return self.__class__.__name__ + '_' + str(self.desc) + '->' + self.ref_to
        return self.__class__.__name__ + '_' + str(self.desc)

    def from_buffer(self, data: M3StructureData, buffer, offset):
        setattr(data, self.name, self.desc.instance(buffer, offset))

    def to_buffer(self, data: M3StructureData, buffer, offset):
        instance = getattr(data, self.name)
        instance_offset = offset
        for field in instance.desc.fields.values():
            field.to_buffer(instance, buffer, instance_offset)
            instance_offset += field.size

    def default_set(self, data: M3StructureData):
        setattr(data, self.name, self.desc.instance())

    def content_validate(self, field_content, field_path):
        self.desc.instance_validate(field_content, field_path)


class M3FieldPrimitive(M3Field):
    """Base class for M3FieldBytes, M3FieldInt, M3FieldFloat."""

    def __init__(self, name, type_str, default_value=0, expected_value=None):
        M3Field.__init__(self, name)
        self.struct_format = struct.Struct('<' + primitive_field_info[type_str]['format'])
        self.size = self.struct_format.size
        self.default_value = default_value
        self.expected_value = expected_value

    def from_buffer(self, data: M3StructureData, buffer, offset):
        value = self.struct_format.unpack_from(buffer, offset)[0]
        if self.expected_value is not None and value != self.expected_value:
            raise M3Error(f'{data.desc.history.name}V{data.desc.version}.{self.name} '
                          f'expected to be {self.expected_value}, but it was {value}')
        setattr(data, self.name, value)

    def to_buffer(self, data: M3StructureData, buffer, offset):
        self.struct_format.pack_into(buffer, offset, getattr(data, self.name))


class M3FieldBytes(M3FieldPrimitive):
    """Inherits methods from M3FieldPrimitive, but is initialized as an M3Field."""

    def __init__(self, name, size, default_value, expected_value=None):
        M3Field.__init__(self, name)
        self.size = size
        self.struct_format = struct.Struct(f'<{size}s')
        self.default_value = default_value
        self.expected_value = expected_value

    def content_validate(self, field_content, field_path):
        if type(field_content) != bytes or len(field_content) != self.size:
            raise M3Error(f'{field_path} is not a bytes object of size {self.size}')


class M3FieldInt(M3FieldPrimitive):

    def __init__(self, name, type_str, default_value=0, expected_value=None, bit_mask_map=None):
        M3FieldPrimitive.__init__(self, name, type_str, default_value, expected_value)
        self.min_val = primitive_field_info[type_str]['min']
        self.max_val = primitive_field_info[type_str]['max']
        self.bit_mask_map = bit_mask_map

    def content_validate(self, field_content, field_path):
        if type(field_content) != int:
            raise M3Error(f'{field_path} {field_content} type is {type(field_content)}, not int')
        if field_content < self.min_val or field_content > self.max_val:
            raise M3Error(f'{field_path} {field_content} '
                          f'not in range({self.min_val}, {self.max_val})')


class M3FieldFloat(M3FieldPrimitive):

    def __init__(self, name, type_str, default_value=0.0, expected_value=None):
        M3FieldPrimitive.__init__(self, name, type_str, default_value, expected_value)

    def content_validate(self, field_content, field_path):
        if type(field_content) != float:
            raise M3Error(f'{field_path} {field_content} type is {type(field_content)}, not float')


structures = structures_from_tree(path.join(path.dirname(__file__), 'structures.xml'))
