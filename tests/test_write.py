# -*- coding: utf-8 -*-
"""Writing an M3 back out must not change what the file means."""

import unittest

from _support import M3Document, counts, sample

try:
    from test_crossvalidate import REFERENCE
except Exception:  # pragma: no cover - reference parser is optional
    REFERENCE = None


def section_signature(doc):
    return [(s.desc.history.name, len(s), s.desc.version) for s in doc]


class TestWrite(unittest.TestCase):

    def test_writer_aligns_every_section_and_index_table(self):
        for length in range(1, 17):
            with self.subTest(length=length):
                doc = M3Document.new('x' * length, 23)
                data = doc.to_bytes()
                boundaries = [entry.index_entry.offset for entry in doc] + [doc[0][0].index_offset]
                for section, start, end in zip(doc, boundaries, boundaries[1:]):
                    payload_end = start + section.desc.size * len(section)
                    self.assertEqual(end % 16, 0)
                    self.assertEqual(data[payload_end:end], b'\xaa' * (-payload_end % 16))

    def _roundtrip(self, name):
        path = sample(name)
        if path is None:
            self.skipTest(f'{name} not present')

        original = M3Document.load(str(path))
        data = original.to_bytes()
        rewritten = M3Document.load_bytes(data)

        self.assertEqual(section_signature(original), section_signature(rewritten),
                         'section list changed')
        self.assertEqual(counts(original), counts(rewritten), 'geometry counts changed')
        return data, original

    def test_roundtrip_marine(self):
        self._roundtrip('Marine.m3')

    def test_roundtrip_zealot(self):
        self._roundtrip('Zealot.m3')

    def test_reference_parser_accepts_output(self):
        """The independent parser must read our output the same way."""
        if REFERENCE is None:
            self.skipTest('reference parser not available')

        for name in ('Marine.m3', 'Zealot.m3'):
            path = sample(name)
            if path is None:
                self.skipTest(f'{name} not present')

            data, original = self._roundtrip(name)
            theirs_original = REFERENCE.parse_m3(path.read_bytes())
            theirs_new = REFERENCE.parse_m3(data)

            self.assertEqual(len(theirs_new.vertices), len(theirs_original.vertices))
            self.assertEqual(len(theirs_new.triangles), len(theirs_original.triangles))
            self.assertEqual(len(theirs_new.bones), len(theirs_original.bones))
            self.assertEqual([b.name for b in theirs_new.bones],
                             [b.name for b in theirs_original.bones])
            self.assertEqual(theirs_new.texture_paths(), theirs_original.texture_paths())
            self.assertEqual(len(theirs_new.animations), len(theirs_original.animations))

    def test_new_document_roundtrips(self):
        """A document built from nothing must still serialise and reload."""
        doc = M3Document.new('TestModel', 23)
        data = doc.to_bytes()
        reloaded = M3Document.load_bytes(data)
        self.assertEqual(len(reloaded), len(doc))
        self.assertEqual(reloaded.model.desc.version, 23)


if __name__ == '__main__':
    unittest.main()
