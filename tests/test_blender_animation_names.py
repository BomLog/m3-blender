"""Advisory naming checks are scoped to the rig and preserve native exports."""
import unittest
from unittest.mock import patch
import bpy
import test_blender_trackset_authoring as base
from sc2_m3.blender import animations,clip_edit,clip_lifecycle
from sc2_m3.core import animation_names


class TestAnimationNameUI(unittest.TestCase):
    setUp=base.TestTracksetAuthoring.setUp
    fresh=base.TestTracksetAuthoring.fresh
    write=base.TestTracksetAuthoring.write

    def test_check_is_local_readonly_and_does_not_block_custom_names(self):
        arm=self.fresh()
        clip_edit.rename(arm,'Stand','Stand Wrok')
        before=self.write(arm).to_bytes()
        unrelated=bpy.data.actions.new('Other Unknown')
        unrelated[animations.CLIP_PROP]='Other Unknown'
        seen=[];real=animation_names.audit
        def audit(names):
            names=list(names);seen.extend(names);return real(names)
        with patch.object(animation_names,'audit',side_effect=audit):
            self.assertEqual(bpy.ops.sc2_m3.animation_name_check(),{'FINISHED'})
        self.assertEqual(set(seen),{'Stand Wrok','Walk'})
        self.assertEqual(self.write(arm).to_bytes(),before)

    def test_create_and_duplicate_keep_names_and_live_diagnostics(self):
        arm=self.fresh()
        self.assertEqual(bpy.ops.sc2_m3.parameter_clip(name='Stand First',start=0,end=30),{'FINISHED'})
        clip_lifecycle.duplicate(arm,'Stand','Stand 00')
        findings=animation_names.audit(animations.clip_names(arm))
        self.assertTrue(any(i.code=='forbidden' for i in findings['Stand First']))
        self.assertTrue(any(i.code=='variant_alias' for issues in findings.values() for i in issues))
        clip_edit.rename(arm,'Stand First','Stand Work')
        self.assertNotIn('Stand Work',animation_names.audit(animations.clip_names(arm)))
        self.write(arm)


if __name__=='__main__':unittest.main()
