"""Deleting unused bones must preserve every surviving index and rest matrix."""
import importlib
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from _bootstrap import load_core
load_core()
from m3core.document import M3Document
from m3core import model_builder
bones=importlib.import_module('m3core.bone_structure')


def fixture():
    specs=[]
    for i in range(5):
        matrix=[[float(r==c) for c in range(4)] for r in range(4)]
        matrix[3][0]=float(i)
        specs.append(dict(name='Bone'+str(i),parent=-1,matrix=matrix))
    doc=model_builder.build('Bones',specs,[],[])
    doc.resolve();doc.sync_reference_counts()
    doc[doc.model.bone_lookup].content=[0,4]
    doc.sync_reference_counts()
    return doc


class TestBoneStructure(unittest.TestCase):
    def test_reference_catalog_covers_schema_bone_fields(self):
        # Catch newly added schemas and omissions such as EVNT, not just the
        # entries already listed by the implementation under test.
        from m3core.schema import structures
        names={'bone','bone0','bone1','bone2','bone_base','bone_target','bone_end','root_bone'}
        for tag,history in structures.items():
            for version in history.version_to_size:
                desc=history.get_version(version)
                fields=names.intersection(desc.fields)
                if fields and tag not in bones.UNRESOLVED:
                    self.assertTrue(fields<=set(bones.DIRECT.get(tag,())),(tag,version,fields))

    def test_middle_deletion_preserves_rest_and_lookup_positions(self):
        doc=fixture();doc.model.skin_bone_count=5
        self.assertEqual(bones.remove_unused(doc,[1,2,3]),3)
        doc=M3Document.load_bytes(doc.to_bytes())
        self.assertEqual([doc[b.name].content_to_string() for b in doc[doc.model.bones]],['Bone0','Bone4'])
        self.assertEqual([r.matrix.w.x for r in doc[doc.model.bone_rests]],[0.,4.])
        self.assertEqual(list(doc[doc.model.bone_lookup]),[0,1])
        self.assertEqual(doc.model.skin_bone_count,2)

    def test_all_known_direct_references_remap_and_protect_targets(self):
        for tag,fields in bones.DIRECT.items():
            if tag=='BONE':continue
            from m3core.schema import structures
            history=structures[tag]
            for version in history.version_to_size:
                desc=history.get_version(version)
                for field in fields:
                    if field not in desc.fields:continue
                    with self.subTest(tag=tag,version=version,field=field):
                        doc=fixture()
                        # Unconnected records are deliberately conservative users too.
                        from m3core.document import M3Section
                        entry=desc.instance();setattr(entry,field,4)
                        doc.append(M3Section(desc=desc,content=[entry]))
                        self.assertNotIn(4,bones.unused(doc))
                        bones.remove_unused(doc,[1,2,3])
                        self.assertEqual(getattr(entry,field),1)

    def test_inline_hit_test_and_ik_dependents(self):
        doc=fixture();doc.model.hittest_tight.bone=3
        ik=doc.section_for_reference(doc.model,'ik_joints').content_add()
        ik.bone_base=0;ik.bone_target=4
        dep=doc.section_for_reference(ik,'dependents');dep.content=[3,4]
        doc.resolve();doc.sync_reference_counts()
        self.assertEqual(bones.unused(doc),[1,2])
        bones.remove_unused(doc,[1,2])
        self.assertEqual(doc.model.hittest_tight.bone,1)
        self.assertEqual((ik.bone_base,ik.bone_target),(0,2))
        self.assertEqual(list(doc[ik.dependents]),[1,2])

    def test_shared_lookup_does_not_modify_other_integer_payload(self):
        doc=fixture()
        doc.model.attachment_points_addon.index=doc.model.bone_lookup.index
        doc.model.attachment_points_addon.entries=doc.model.bone_lookup.entries
        bones.remove_unused(doc,[1,2,3])
        self.assertEqual(list(doc[doc.model.bone_lookup]),[0,1])
        self.assertEqual(list(doc[doc.model.attachment_points_addon]),[0,4])

    def test_referenced_animated_and_invalid_deletions_are_atomic(self):
        doc=fixture();doc[doc.model.bones][2].parent=1
        doc[doc.model.bones][3].location.header.id=123
        before=doc.to_bytes()
        for indices in ([0],[1],[3],[4],[9],[-1],[2,2]):
            with self.subTest(indices=indices):
                with self.assertRaises(ValueError):bones.remove_unused(doc,indices)
                self.assertEqual(doc.to_bytes(),before)

    def test_ambiguous_native_records_are_not_silently_rewritten(self):
        doc=fixture()
        doc.section_for_reference(doc.model,'view_volumes').content_add().node_index=4
        doc.resolve();doc.sync_reference_counts();before=doc.to_bytes()
        with self.assertRaisesRegex(ValueError,'VVOL'):bones.remove_unused(doc,[1])
        self.assertEqual(doc.to_bytes(),before)
        self.assertEqual(bones.unused(doc),[])


if __name__=='__main__':unittest.main()
