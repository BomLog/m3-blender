"""Art Tools appendix name diagnostics, without rewriting imported names."""
import importlib
import re
import string
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from _bootstrap import load_core
load_core()
names=importlib.import_module('m3core.animation_names')


class TestAnimationNames(unittest.TestCase):
    def codes(self,name):return {issue.code for issue in names.check(name)}

    def test_documented_names_and_variants(self):
        for name in ('Stand','Stand Work Start','Death Fire','Spell A','GLStand End Z',
                     'GL_Stand','Stand 01','Stand 99','Stand Zero','StageFifth',
                     'Dialog','ClosedEyes','NeutralEyes'):
            self.assertEqual(names.check(name),[],name)
        for token in string.ascii_uppercase:self.assertEqual(names.check('Spell '+token),[])

    def test_appendix_tokens_are_covered(self):
        doc=(Path(__file__).resolve().parents[1]/'SC2ArtTools_中文文档.md').read_text(encoding='utf-8')
        section=doc.split('### 48. ')[1].split('### 49. ')[0]
        tokens=re.findall(r'^- \*\*([A-Za-z]+)\*\*',section,re.M)
        self.assertGreater(len(tokens),150)
        for token in tokens:
            if token in ('Unknown','First','Last','Count'):
                self.assertIn('forbidden',self.codes(token))
            else:self.assertNotIn('unknown',self.codes(token),token)

    def test_invalid_reserved_and_unknown_tokens(self):
        for name in ('Unknown','Stand First','Last','Attack Count','stand unknown'):
            self.assertIn('forbidden',self.codes(name))
        self.assertIn('unknown',self.codes('Stand Wrok'))
        self.assertIn('Work',names.check('Stand Wrok')[0].message)
        self.assertIn('ignore',self.codes('IGNORE'))
        for name in ('','  ','Stand\nWork','Stand\x00Work','站立'):
            self.assertIn('syntax',self.codes(name))

    def test_variation_cautions_and_case_suggestions(self):
        self.assertIn('zero_variant',self.codes('Stand 00'))
        self.assertIn('multiple_variants',self.codes('Stand 01 02'))
        self.assertIn('unknown',self.codes('Stand 1'))
        self.assertIn('unknown',self.codes('Stand 100'))
        self.assertIn('duplicate',self.codes('Stand Stand'))
        self.assertIn('case',self.codes('stand'))
        self.assertIn('unknown',self.codes('Stand_Work'))

    def test_audit_keeps_names_and_detects_zero_alias(self):
        original=['Stand','Stand 00','Stand 01','MyCustomClip']
        findings=names.audit(original)
        self.assertTrue(any(i.code=='variant_alias' for i in findings['Stand 00']))
        self.assertNotIn('Stand 01',findings)
        self.assertEqual(original,['Stand','Stand 00','Stand 01','MyCustomClip'])


if __name__=='__main__':unittest.main()
