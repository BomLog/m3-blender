"""Advisory animation-name checks from SC2 Art Tools §§47, 48 and 50.

The appendix predates some game assets. Unknown tokens are diagnostics, never a
reason to discard animation or silently rename an imported sequence.
"""
from dataclasses import dataclass
from difflib import get_close_matches
import string

# §48: all explicitly listed tokens; §50 also uses Dialog/ClosedEyes/NeutralEyes.
TOKENS=frozenset('''
Attack Birth Blink Block Build Burrow Channel Cloak Corrupted Creep Dance Death
Detect Dialogue Fidget Flail Fling Freeze Gather Jump Kill Land Listen Load Morph
NearImpact Penetrate Pickup Placement Pose Reload Restart Run Shield Spell Stand
Standup Talk Taunt Turn Unburrow Unload Victory Walk Work
Attached Cover Dead Fly Thrown Ready Unpowered Wounded
Blast Disintegrate Eat Electrocute Eviscerate Fire Silentkill Squish
Forward Back Left Right Inferior Equal Superior
Angry Dominant Happy Scared AngryEyes FearEyes HappyEyes SadEyes SeriousEyes SurpriseEyes
Arm Chest Eye Leg Adjutant Dehaka Evomaster Horner Kerrigan Lasarra Raynor Stukov Valerian Zagara
Click Highlight Hover Close Far Double Alternate Complex Simple Small Medium Large Slow
Fast Turbo Enemy Lighting Glow Portrait Custom GLBirth GLStand GLDeath GLDead
IGNORE Default Protoss Terran Zerg Start End Zero One Two Three Four Five Six Seven Eight Nine
Alternateex Berserk Bone Chain Complete Critical Decay Defend Drain EatTree Entangle Fill
Flesh Gold Hit Light Looping Lumber Moderate Off Puke Severe Slam Spiked Spin StageFirst
StageSecond StageThird StageFourth StageFifth Swim Throw Upgrade
Dialog ClosedEyes NeutralEyes
'''.split()) | frozenset(string.ascii_uppercase)
FORBIDDEN=frozenset(('unknown','first','last','count'))
CANONICAL={token.casefold():token for token in TOKENS}
# The global-loop tutorial (§10) explicitly uses this spelling.
ALIASES={'GL_'+word:'GL'+word for word in ('Birth','Stand','Death','Dead')}


@dataclass(frozen=True)
class Issue:
    code: str
    message: str


def check(name):
    """Return diagnostics without modifying a name or asserting engine acceptance."""
    if not isinstance(name,str) or not name.strip() or not name.isascii() or any(ord(c)<32 or ord(c)==127 for c in name):
        return [Issue('syntax','名称需为非空 ASCII 动画标记，且不能包含控制字符')]
    issues=[];seen=set();variants=[]
    for token in name.split():
        canonical=ALIASES.get(token,token)
        lower=canonical.casefold()
        if lower in seen:issues.append(Issue('duplicate',f'重复标记：{token}'))
        seen.add(lower)
        if lower in FORBIDDEN:
            issues.append(Issue('forbidden',f'文档明确禁止的动画标记：{token}'))
        elif canonical.isdecimal() and len(canonical)==2:
            variants.append(canonical)
            if canonical=='00':issues.append(Issue('zero_variant','变体 00 等同于无编号，可能与基础片段冲突'))
        elif lower in CANONICAL:
            if canonical!=CANONICAL[lower]:
                issues.append(Issue('case',f'文档拼写为 {CANONICAL[lower]}；大小写可能影响优先级规则'))
            if lower=='ignore':issues.append(Issue('ignore','IGNORE 会使动画查询返回空结果，通常无法调用'))
        else:
            nearby=get_close_matches(lower,sorted(CANONICAL),n=1,cutoff=.7)
            hint=f'；是否为 {CANONICAL[nearby[0]]}' if nearby else ''
            issues.append(Issue('unknown',f'文档未列出的标记：{token}{hint}'))
    if len(variants)>1:issues.append(Issue('multiple_variants','一个名称包含多个隐式变体编号，请核对'))
    return issues


def audit(names):
    """Check model-local names, including explicit 00 vs unnumbered aliases."""
    names=list(names);findings={};bases={}
    for name in names:
        issues=check(name)
        if isinstance(name,str):
            tokens=tuple(name.split())
            key=tuple(t for t in tokens if t!='00')
            if key in bases and bases[key]!=name:
                issues.append(Issue('variant_alias',f'去除 00 后与 {bases[key]} 重合'))
            bases.setdefault(key,name)
        if issues:findings[name]=issues
    return findings
