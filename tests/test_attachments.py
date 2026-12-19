# -*- coding: utf-8 -*-
"""Attachment point records read from real models."""

import unittest

from _support import M3Document, core, sample

attachments = core.attachments


class TestAttachmentRead(unittest.TestCase):

    def test_marine_attachments(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        doc = M3Document.load(str(path))
        records = attachments.read_attachments(doc)

        self.assertEqual(len(records), 9)
        names = [record['name'] for record in records]
        self.assertEqual(names[:4], ['Ref_Weapon', 'Ref_Hardpoint 02',
                                     'Ref_Hardpoint 01', 'Ref_Head'])
        for index, record in enumerate(records):
            self.assertEqual(record['index'], index)
            self.assertGreaterEqual(record['bone'], 0)

    def test_attachment_bones_exist(self):
        path = sample('Marine.m3')
        if path is None:
            self.skipTest('Marine.m3 not present')

        doc = M3Document.load(str(path))
        records = attachments.read_attachments(doc)
        bone_count = len(doc[doc.model.bones])
        for record in records:
            self.assertLess(record['bone'], bone_count,
                            f'{record["name"]} points at bone {record["bone"]}')

    def test_zealot_attachments(self):
        path = sample('Zealot.m3')
        if path is None:
            self.skipTest('Zealot.m3 not present')

        doc = M3Document.load(str(path))
        names = [record['name'] for record in attachments.read_attachments(doc)]
        self.assertEqual(len(names), 9)
        self.assertIn('Ref_Weapon Left', names)
        self.assertIn('Ref_Weapon Right', names)


if __name__ == '__main__':
    unittest.main()
