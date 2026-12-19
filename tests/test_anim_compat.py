# -*- coding: utf-8 -*-
"""Tests for the animation compatibility layer (no Blender needed)."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))

from _bootstrap import load_core  # noqa: E402

core = load_core()
anim_compat = core.anim_compat
animations = core.animations


class FakeHeader:
    def __init__(self, anim_id):
        self.id = anim_id


class FakeReference:
    def __init__(self, anim_id, default):
        self.header = FakeHeader(anim_id)
        self.default = default


class FakeClip:
    def __init__(self, name, start_ms, end_ms, tracks):
        self.name = name
        self.start_ms = start_ms
        self.end_ms = end_ms
        self.tracks = tracks


def track(frames, values, interpolation=0):
    return animations.TrackKeys('sdev', frames, values, interpolation)


class TestClipSelection(unittest.TestCase):
    def test_prefers_the_playing_clip_when_it_has_the_track(self):
        reference = FakeReference(11, (0.0, 0.0))
        playing = FakeClip('Stand', 0, 500, {11: track([0, 500], [(0, 0), (1, 0)])})
        other = FakeClip('Death', 0, 500, {})
        self.assertIs(anim_compat.clip_with_track(reference, [playing, other], playing),
                      playing)

    def test_falls_back_to_the_clip_that_has_the_track(self):
        reference = FakeReference(22, (0.0, 0.0))
        playing = FakeClip('Stand', 0, 500, {})
        other = FakeClip('Stand 01', 0, 2000,
                         {22: track([0, 2000], [(0, 0), (-1, 0)])})
        self.assertIs(anim_compat.clip_with_track(reference, [playing, other], playing),
                      other)

    def test_returns_the_preferred_clip_when_nothing_tracks_it(self):
        reference = FakeReference(33, (0.0, 0.0))
        playing = FakeClip('Stand', 0, 500, {})
        self.assertIs(anim_compat.clip_with_track(reference, [playing], playing),
                      playing)

    def test_missing_header_is_survivable(self):
        class Bare:
            pass
        self.assertIsNone(anim_compat.header_id(Bare()))
        self.assertFalse(anim_compat.has_track(Bare(), FakeClip('x', 0, 1, {})))


class TestScroll(unittest.TestCase):
    def test_track_sample_uses_the_fallback_clip(self):
        reference = FakeReference(44, (0.0, 0.0))
        playing = FakeClip('Stand', 0, 500, {})
        other = FakeClip('Stand 01', 0, 2000,
                         {44: track([0, 2000], [(0.0, 0.0), (-1.0, 0.0)])})
        value = anim_compat.sample_vec(reference, [playing, other], 1000.0,
                                       preferred=playing)
        self.assertAlmostEqual(value[0], -0.5, places=3)

    def test_untracked_scroll_is_synthesised_and_moves(self):
        layer = {'uv_offset_ref': FakeReference(55, (0.0, 0.0)),
                 'uv_tiling': (1.0, 1.0)}
        first = anim_compat.uv_offset(layer, [], 0.0)
        later = anim_compat.uv_offset(layer, [], 0.5)
        self.assertNotAlmostEqual(first[0], later[0], places=4)
        self.assertGreaterEqual(later[0], -1.0)
        self.assertLessEqual(later[0], 0.0)

    def test_scroll_wraps_instead_of_growing_forever(self):
        layer = {'uv_offset_ref': FakeReference(66, (0.0, 0.0))}
        for seconds in (0.0, 1.0, 5.0, 30.0):
            value = anim_compat.uv_offset(layer, [], seconds)
            self.assertGreater(value[0], -1.0001)
            self.assertLessEqual(value[0], 0.0001)


class TestFlipbook(unittest.TestCase):
    def test_grid_detection(self):
        self.assertEqual(anim_compat.flipbook_grid({'flipbook_rows': 2,
                                                    'flipbook_cols': 4}), (2, 4))
        self.assertEqual(anim_compat.flipbook_grid({}), (1, 1))
        self.assertEqual(anim_compat.flipbook_grid(None), (1, 1))
        self.assertTrue(anim_compat.is_flipbook({'flipbook_rows': 2}))
        self.assertFalse(anim_compat.is_flipbook({'flipbook_rows': 1,
                                                  'flipbook_cols': 1}))

    def test_untracked_atlas_advances(self):
        layer = {'flipbook_rows': 2, 'flipbook_cols': 4}
        cells = {anim_compat.flipbook_cell(layer, [], seconds)
                 for seconds in (0.0, 0.1, 0.2, 0.3)}
        self.assertGreater(len(cells), 1)
        self.assertTrue(all(0 <= cell < 8 for cell in cells))

    def test_uv_origin_stays_inside_the_atlas(self):
        layer = {'flipbook_rows': 2, 'flipbook_cols': 4}
        for seconds in (0.0, 0.25, 1.0, 3.7):
            u, v = anim_compat.flipbook_uv(layer, [], seconds)
            self.assertGreaterEqual(u, 0.0)
            self.assertLess(u, 1.0)
            self.assertGreaterEqual(v, 0.0)
            self.assertLess(v, 1.0)

    def test_tracked_atlas_uses_the_track(self):
        reference = FakeReference(77, 0.0)
        layer = {'flipbook_rows': 1, 'flipbook_cols': 4,
                 'uv_flipbook_ref': reference}
        clip = FakeClip('Stand', 0, 1000,
                        {77: track([0, 1000], [0.0, 3.0])})
        cell = anim_compat.flipbook_cell(layer, [clip], 0.5, preferred=clip)
        self.assertEqual(cell, 1)


class TestFrames(unittest.TestCase):
    def test_clip_frames_has_a_floor(self):
        self.assertGreaterEqual(anim_compat.clip_frames(None), 2)
        self.assertGreaterEqual(anim_compat.clip_frames(FakeClip('x', 5, 5, {})), 2)
        self.assertEqual(anim_compat.clip_frames(FakeClip('x', 0, 1000, {})), 31)

    def test_repeat_frames_loops(self):
        frames = list(range(0, 17))
        extended = anim_compat.repeat_frames(frames, 1, 2)
        self.assertEqual(extended[0], 0)
        self.assertEqual(len(extended), 34)
        self.assertGreater(extended[-1], frames[-1])

    def test_repeat_frames_of_one_clip_is_unchanged(self):
        self.assertEqual(anim_compat.repeat_frames([5], 1, 3), [5])


class TestLayerUv(unittest.TestCase):
    def test_flipbook_layer(self):
        mode, offset, scale = anim_compat.layer_uv(
            {'flipbook_rows': 2, 'flipbook_cols': 2}, [], 0.0)
        self.assertEqual(mode, anim_compat.FLIPBOOK)
        self.assertAlmostEqual(scale[0], 0.5)
        self.assertAlmostEqual(scale[1], 0.5)

    def test_scroll_layer(self):
        layer = {'uv_offset_ref': FakeReference(88, (0.0, 0.0)),
                 'uv_tiling': (2.0, 3.0)}
        mode, offset, scale = anim_compat.layer_uv(layer, [], 0.4)
        self.assertEqual(mode, anim_compat.SCROLL)
        self.assertAlmostEqual(scale[0], 2.0)
        self.assertAlmostEqual(scale[1], 3.0)

    def test_still_layer(self):
        mode, offset, scale = anim_compat.layer_uv({}, [], 0.0)
        self.assertEqual(mode, anim_compat.STILL)
        self.assertEqual(scale, (1.0, 1.0))


if __name__ == '__main__':
    unittest.main()
