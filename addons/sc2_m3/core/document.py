# -*- coding: utf-8 -*-
"""M3 document: the in-memory representation of a whole .m3 / .m3a file.

An M3 file is a flat table of index entries; each entry points at a run of
identically typed structs.  Structures refer to those runs through
``Reference`` values (an *index* into the table plus an *entry* count).

    Ported from m3studio / m3addon (GPL-2.0). Behaviour kept identical so that
    existing models keep round-tripping; added byte-level load/save and
    M3Error reporting.
"""

import io as _io
from sys import stderr

from .errors import M3Error
from .schema import M3FieldStructure, M3StructureData, M3StructureDescription, structures

INDEX_ENTRY_SIZE = 16
SECTION_PADDING = 0xAA


class M3Section:
    """Container for M3StructureData (or primitive) instances."""

    def __init__(self, desc: M3StructureDescription, index_entry=None,
                 references=None, content=None):
        self.desc = desc
        self.index_entry = index_entry
        self.references = references if references is not None else []
        self.content = content if content is not None else []
        self.raw_bytes = None

    def __str__(self):
        if self.index_entry:
            return f'Section {self.index_entry}'
        if self.desc:
            return f'Section {self.desc.history.name}V{self.desc.version} ({len(self.content)})'
        return 'Section <empty>'

    def __repr__(self):
        return self.__str__()

    def __iter__(self):
        return iter(self.content)

    def __len__(self):
        return len(self.content)

    def __getitem__(self, item):
        return self.content[item]

    def content_add(self, *instances):
        if not instances and not self.desc.history.primitive:
            instance = self.desc.instance()
            self.content.append(instance)
            return instance
        self.content += instances
        return None

    def content_to_string(self):
        return ''.join(chr(c) for c in self.content if c != 0)

    def content_from_string(self, string):
        """Write a name into a CHAR section.

        CHAR holds bytes: characters below 256 go in as one byte, anything else is
        stored as its UTF-8 bytes so a non-ASCII name cannot produce an out of range
        value (which used to break serialising the whole file).
        """
        data = []
        for character in string or '':
            code = ord(character)
            if code < 256:
                data.append(code)
            else:
                data.extend(character.encode('utf-8'))
        self.content = data + [0x00]


class M3Document(list):
    """A whole M3 file: a list of M3Section, index order preserved."""

    def __init__(self):
        list.__init__(self, [])
        self.filepath = None
        self.file = None
        self.model = None
        self.md_version = 34
        self.index_entries = []

    # ------------------------------------------------------------------ read

    @classmethod
    def load(cls, filepath, lazy=False):
        with open(filepath, 'rb') as f:
            data = f.read()
        doc = cls.load_bytes(data, lazy=lazy)
        doc.filepath = filepath
        return doc

    @classmethod
    def load_bytes(cls, data, lazy=False):
        doc = cls()
        doc.file = _io.BytesIO(data)
        doc._read(lazy)
        return doc

    def _read(self, lazy):
        f = self.file
        if len(self.read_at(0, 4)) < 4:
            raise M3Error('file too short to be an M3 model', expected=4, actual=0)

        md_tag = self.read_at(0, 4)[::-1].decode('ascii', 'replace')
        if md_tag not in ('MD34', 'MD33'):
            raise M3Error(f'not an M3 model file (magic is {md_tag!r}, expected MD34/MD33)')
        self.md_version = int(md_tag[2:])

        m3_header = structures[md_tag].get_version(11)
        header = m3_header.instance(self.read_at(0, m3_header.size))

        mdie = structures['MDIndexEntry'].get_version(self.md_version)
        index_buffer = self.read_at(header.index_offset, mdie.size * header.index_size)
        if len(index_buffer) < mdie.size * header.index_size:
            raise M3Error('index table is truncated', section='MDIndexEntry',
                          offset=header.index_offset,
                          expected=mdie.size * header.index_size,
                          actual=len(index_buffer))

        for ii in range(header.index_size):
            index_entry = mdie.instance(index_buffer, ii * mdie.size)
            tag_str = self.tag_of(index_entry)
            desc = structures[tag_str].get_version(index_entry.version, self.md_version) \
                if tag_str in structures else None

            if desc is None:
                stderr.write(f'Unknown section: {tag_str}V{index_entry.version} '
                             f'at offset {index_entry.offset}\n')

            self.index_entries.append(index_entry)
            self.append(None if lazy else self.section_from_index_entry(index_entry))

        if not lazy:
            self.file = None

        self.model = self[self[0][0].model][0]
        return self

    @staticmethod
    def tag_of(index_entry):
        return index_entry.tag.to_bytes(4, 'little').decode('ascii').replace('\x00', '')[::-1]

    def read_at(self, offset, size):
        self.file.seek(offset)
        return self.file.read(size)

    def __getitem__(self, key):
        if type(key) == M3StructureData:
            # A reference: {entries, index}.  Some third-party exporters write an
            # empty CHAR reference as (owning index + 1, 0 entries); tolerate it.
            try:
                item = self[key.index] if key.index else []

                if key.entries != len(item):
                    section = self[key.index]
                    item = M3Section(desc=section.desc, index_entry=None, references=[],
                                     content=section.content[0:min(key.entries, len(section.content))])
            except IndexError:
                item = []
        else:
            item = list.__getitem__(self, key)
            if item is None:
                self[key] = self.section_from_index_entry(self.index_entries[key])
                item = list.__getitem__(self, key)

        return item

    def __setitem__(self, item, val):
        assert type(val.desc) == M3StructureDescription
        return list.__setitem__(self, item, val)

    def section_from_index_entry(self, index_entry):
        tag_str = self.tag_of(index_entry)
        if tag_str not in structures:
            raise M3Error(f'unknown section {tag_str!r}', section=tag_str,
                          offset=index_entry.offset)
        desc = structures[tag_str].get_version(index_entry.version, self.md_version)
        size = index_entry.repetitions * desc.size
        section_buffer = self.read_at(index_entry.offset, size)
        if len(section_buffer) < size:
            raise M3Error('section is truncated', section=tag_str,
                          offset=index_entry.offset, expected=size, actual=len(section_buffer))
        section = M3Section(desc=desc, index_entry=index_entry, references=[],
                            content=desc.instances(buffer=section_buffer,
                                                   count=index_entry.repetitions))
        section.raw_bytes = section_buffer
        return section

    # ----------------------------------------------------------------- write

    @classmethod
    def new(cls, name, version):
        doc = cls()
        section = M3Section(desc=structures['MD34'].get_version(11), index_entry=None,
                            references=[], content=[])
        section.content_add().tag = int.from_bytes(b'43DM', 'little')
        doc.append(section)

        model_section = doc.section_for_reference(doc[0][0], 'model', version=version)
        doc.model = model_section.content_add()

        model_name_section = doc.section_for_reference(doc.model, 'model_name')
        model_name_section.content_from_string(name)
        return doc

    def upgrade_model_version(self, target_version):
        """Upgrade MODL to at least ``target_version`` while keeping every existing reference alive."""
        if self.model is None or self.model.desc.version >= target_version:
            return self.model
        model_ref = self[0][0].model
        model_section = next((s for s in self if any(r is model_ref for r in s.references)), None)
        if model_section is None:
            model_section = self[model_ref]
        old = self.model
        new_desc = structures['MODL'].get_version(target_version, self.md_version)
        new = new_desc.instance()
        for name in new_desc.fields:
            if name in old.desc.fields:
                setattr(new, name, getattr(old, name))
        model_section.desc = new_desc
        model_section.content[0] = new
        self.model = new
        return new

    def section_for_reference(self, structure, field, version=0, pos=-1):
        ref_desc = structures[structure.desc.fields[field].ref_to].get_version(version)
        section = M3Section(desc=ref_desc, index_entry=None,
                            references=[getattr(structure, field)], content=[])
        if type(pos) is int:
            self.insert(pos if pos >= 0 else len(self), section)
        return section

    def to_bytes(self):
        """Serialise the document. Section order is the index order."""
        self.resolve()
        self.sync_reference_counts()

        buffer_offset = 0
        for section in self:
            section.index_entry = structures['MDIndexEntry'].get_version(34).instance()
            section.index_entry.tag = int.from_bytes(
                section.desc.history.name[::-1].encode('ascii'), 'little')
            section.index_entry.offset = buffer_offset
            section.index_entry.repetitions = len(section)
            section.index_entry.version = section.desc.version
            section.raw_bytes = section.desc.instances_to_bytearray(section.content)
            section.raw_bytes.extend(bytes([SECTION_PADDING]) * (-len(section.raw_bytes) % 16))
            buffer_offset += len(section.raw_bytes)

        # the header section now knows the index location, so it must be re-packed
        self[0][0].index_offset = buffer_offset
        self[0][0].index_size = len(self)
        self[0].raw_bytes = self[0].desc.instances_to_bytearray(self[0])
        self[0].raw_bytes.extend(bytes([SECTION_PADDING]) * (-len(self[0].raw_bytes) % 16))

        index_buffer = bytearray(INDEX_ENTRY_SIZE * len(self))
        for ii, section in enumerate(self):
            section.index_entry.to_buffer(index_buffer, INDEX_ENTRY_SIZE * ii)

        out = bytearray()
        for section in self:
            if section.index_entry.offset != len(out):
                raise M3Error('section offset does not match written length',
                              section=section.desc.history.name,
                              expected=section.index_entry.offset, actual=len(out))
            out += section.raw_bytes
        out += index_buffer
        return bytes(out)

    def save(self, filepath=None):
        if filepath is None:
            filepath = self.filepath
        if filepath is None:
            raise M3Error('save() needs a file path')
        data = self.to_bytes()
        with open(filepath, 'wb') as f:
            f.write(data)

    # ------------------------------------------------------------ utilities

    def set_string(self, reference, text):
        """Write ``text`` through a CHAR reference.

        Keeps the existing section when the new string fits (padded with NULs),
        otherwise appends a fresh section and repoints the reference.
        """
        data = [ord(character) for character in text] + [0x00]

        if reference.entries and reference.index < len(self):
            section = self[reference.index]
            if len(section) and len(data) <= len(section) and len(section.references) <= 1:
                section.content = list(data) + [0] * (len(section) - len(data))
                return self
            if reference in section.references:
                section.references.remove(reference)

        section = M3Section(desc=structures['CHAR'].get_version(0),
                            references=[reference], content=list(data))
        self.append(section)
        reference.index = len(self) - 1
        reference.entries = len(data)
        return self

    def sync_reference_counts(self):
        """Make every reference's entry count match the section it points at.

        Loaded files already agree, but rebuilding geometry changes section
        lengths, and a stale count makes the section unreadable on the next load
        (the reader would slice it short).
        """
        def walk(instance):
            for field in instance.desc.fields.values():
                if type(field) is not M3FieldStructure:
                    continue
                value = getattr(instance, field.name, None)
                if value is None:
                    continue
                if field.desc.history.name in ('Reference', 'SmallReference'):
                    # index 0 means "no section" in the format; any other index that
                    # fits points at a real section, and its count must follow the
                    # length even when the section started out empty (a model built
                    # from scratch fills its vertex section later)
                    if 0 < value.index < len(self):
                        value.entries = len(self[value.index])
                else:
                    walk(value)

        for section in self:
            if section.desc.history.primitive:
                continue
            for instance in section.content:
                walk(instance)
        return self

    def prune_unreferenced(self):
        """Remove sections disconnected by a filtered export, remapping all refs."""
        self.resolve()
        self.sync_reference_counts()
        def references(instance):
            for field in instance.desc.fields.values():
                if type(field) is not M3FieldStructure:
                    continue
                value = getattr(instance, field.name)
                if field.desc.history.name in ('Reference', 'SmallReference'):
                    yield value
                else:
                    yield from references(value)
        reachable = {0}
        pending = [0]
        links = []
        while pending:
            section = self[pending.pop()]
            if section.desc.history.primitive:
                continue
            for instance in section:
                for ref in references(instance):
                    if ref.entries and 0 < ref.index < len(self):
                        links.append((ref, ref.index))
                        if ref.index not in reachable:
                            reachable.add(ref.index)
                            pending.append(ref.index)
                    else:
                        ref.entries = ref.index = 0
        ordered = sorted(reachable)
        mapping = {old:new for new,old in enumerate(ordered)}
        sections = [self[index] for index in ordered]
        for section in sections:
            section.references = []
        self.clear()
        self.extend(sections)
        for ref, old in links:
            ref.index = mapping[old]
            self[ref.index].references.append(ref)
        return self

    def share_animation_samples(self):
        """Losslessly share identical time/key arrays after animation resampling."""
        self.prune_unreferenced()
        seen = {}
        duplicates = []
        for index, section in enumerate(self):
            tag = section.desc.history.name
            if tag not in ('I32_', 'U32_', 'REAL', 'VEC2', 'VEC3', 'VEC4', 'QUAT', 'COL'):
                continue
            key = (tag, section.desc.version, bytes(section.desc.instances_to_bytearray(section.content)))
            previous = seen.get(key)
            if previous is None:
                seen[key] = section
            else:
                previous.references.extend(section.references)
                duplicates.append(index)
        for index in reversed(duplicates):
            del self[index]
        self.resolve()
        return self

    def validate(self):
        culled_sections = 0
        for ii in range(len(self)):
            section = self[ii - culled_sections]
            if len(section):
                for instance in section:
                    section.desc.instance_validate(instance, section.desc.history.name)
            else:
                del self[ii - culled_sections]
                culled_sections += 1

    def resolve(self):
        seen = set()
        for ii, section in enumerate(self):
            for reference in section.references:
                if reference in seen:
                    raise M3Error('a reference index is shared by more than one section',
                                  section=section.desc.history.name)
                seen.add(reference)
                reference.index = ii
                reference.entries = len(section)

    def data_eq(self, data, other):
        if type(data) != M3StructureData:
            return data == other

        for field in data.desc.fields.values():
            if type(field) == M3FieldStructure:
                if field.desc.history.name == 'Reference':
                    data_index = getattr(data, field.name).index
                    other_index = getattr(other, field.name).index
                    if data_index == other_index:
                        continue
                    if data_index == 0 ^ other_index == 0:
                        continue
                    if not self.section_eq(self[data_index], self[other_index]):
                        return False
                else:
                    if not self.data_eq(getattr(data, field.name), getattr(other, field.name)):
                        return False
            else:
                if getattr(data, field.name, 'not attr 0') != \
                        getattr(other, field.name, 'not attr 1'):
                    return False
        return True

    def section_eq(self, section, other):
        if type(other) != M3Section:
            return False
        if section.desc != other.desc:
            return False
        if len(section.content) != len(other.content):
            return False
        for ii in range(len(section.content)):
            if not self.data_eq(section.content[ii], other.content[ii]):
                return False
        return True

    def factor_sections(self):
        """Merge byte-identical sections and repoint their references."""
        excluded_sections = []
        if self.model and self.model.desc.version >= 23:
            # sharing a section between these two breaks attachment volumes
            excluded_sections.append(self[self.model.attachment_volumes_addon0])
            excluded_sections.append(self[self.model.attachment_volumes_addon1])

        matched_sections = []
        matched_sections_map = {}
        for ii, section in enumerate(self):
            if section in matched_sections:
                continue
            matched_sections.append(section)
            matched_sections_map[ii] = ii

            if section in excluded_sections:
                continue

            for jj, section_comp in enumerate(self):
                if section_comp in matched_sections:
                    continue
                if self.section_eq(section, section_comp):
                    matched_sections.append(section_comp)
                    matched_sections_map[jj] = ii

        remaining_sections = sorted(k for k, v in matched_sections_map.items() if v == k)
        sections_to_delete = sorted((k for k, v in matched_sections_map.items() if v != k),
                                    reverse=True)
        if not sections_to_delete:
            return

        seen = set()
        for ii, section in enumerate(self):
            for reference in section.references:
                if reference in seen:
                    raise M3Error('a reference index is shared by more than one section',
                                  section=section.desc.history.name)
                seen.add(reference)
                reference.index = remaining_sections.index(matched_sections_map[ii])
                reference.entries = len(section)

        for ii in sections_to_delete:
            del self[ii]
