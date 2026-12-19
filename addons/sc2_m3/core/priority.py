# -*- coding: utf-8 -*-
"""Animation priority: the regex table from the Art Tools appendix (§50).

When two animations play at once every track shows the one with the higher priority.
The base value comes from the animation name; a track set can override it in the file
(``STC_.priority``).
"""

import re

#: (pattern, priority), first match wins, straight from the manual's appendix
PRIORITY_TABLE = [
    (r'^Attack.*', 9),
    (r'^Birth.*', 7),
    (r'^Build.*', 8),
    (r'^Burrow.*', 8),
    (r'^Unburrow.*', 8),
    (r'^Click.*', 3),
    (r'^Cover.*', 4),
    (r'^Death.*', 11),
    (r'^Dead.*', 11),
    (r'.*Fidget.*', 7),
    (r'^Flail.*', 8),
    (r'^Gather.*', 8),
    (r'^GL.*', 12),
    (r'^Highlight.*', 11),
    (r'^Hover.*', 6),
    (r'^Jump.*', 8),
    (r'^Kill.*', 8),
    (r'^Lighting.*', 11),
    (r'^Land.*', 8),
    (r'^Morph.*', 8),
    (r'^Pickup.*', 4),
    (r'^Ready.*', 5),
    (r'^Reload.*', 8),
    (r'^Run.*', 6),
    (r'^Silentkill.*', 8),
    (r'^Spell.*', 9),
    (r'^Stand Victory', 7),
    (r'^Stand Dance', 7),
    (r'^Stand Channel Start', 8),
    (r'^Stand Channel End', 8),
    (r'^Stand Channel', 6),
    (r'^Stand Cover Ready Talk', 6),
    (r'^Stand Attached Start', 6),
    (r'^Stand Attached End', 6),
    (r'^Stand Burrow Start', 8),
    (r'^Stand Burrow End', 8),
    (r'^Stand Burrow', 6),
    (r'^Stand Listen.*', 4),
    (r'^Stand Morph', 6),
    (r'^Stand Start', 4),
    (r'^Stand Unpowered Start', 10),
    (r'^Stand Unpowered End', 10),
    (r'^Stand Unpowered', 8),
    (r'^Stand Work Start', 8),
    (r'^Stand Work End', 8),
    (r'^Stand Work', 6),
    (r'^Stand.*', 3),
    (r'^Thrown.*', 11),
    (r'^Walk Start', 6),
    (r'^Walk Start Left', 6),
    (r'^Walk Start Right', 6),
    (r'^Walk End', 6),
    (r'^Walk.*', 5),
    (r'^Talk.*', 4),
    (r'^Corrupted.*', 6),
    (r'^Work.*', 6),
    (r'^Fly Start', 6),
    (r'^Fly End', 6),
    (r'^Fly', 5),
    (r'^Dialog.*', 10),
    (r'^AngryEyes', 12),
    (r'^ClosedEyes', 13),
    (r'^FearEyes', 12),
    (r'^HappyEyes', 12),
    (r'^NeutralEyes', 12),
    (r'^SadEyes', 12),
    (r'^SeriousEyes', 12),
    (r'^SurpriseEyes', 12),
    (r'^Eye Glow', 11),
    (r'^Eye Detect.*', 12),
    (r'^Eye Blink', 12),
    (r'.*', 5),
]

_COMPILED = [(re.compile(pattern), value) for pattern, value in PRIORITY_TABLE]


def default_priority(name):
    """Priority the game assigns to an animation name."""
    for pattern, value in _COMPILED:
        if pattern.match(name or ''):
            return value
    return 5


def explain(name):
    """The pattern that decided this name's priority, for the panel."""
    for index, (compiled, value) in enumerate(_COMPILED):
        if compiled.match(name or ''):
            return value, PRIORITY_TABLE[index][0]
    return 5, '.*'
