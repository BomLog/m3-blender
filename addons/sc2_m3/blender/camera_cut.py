"""Extra samples immediately before and at Art Tools CameraCut events (§28)."""
from ..core import animations


def points(doc,clip,bone):
    result=set()
    for track in clip.tracks.values():
        if track.kind!='sdev':continue
        for time,event in zip(track.frames,track.values):
            name=animations.text_of(doc[event.name])
            if name not in ('CameraCut','Evt_CameraCut'):continue
            if event.bone>=0 and event.bone!=bone:continue
            for sample in (time-1,time):
                if clip.start_ms<=sample<=clip.end_ms:result.add(int(sample))
    return result
