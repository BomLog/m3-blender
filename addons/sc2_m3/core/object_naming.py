# -*- coding: utf-8 -*-
"""SC2 Art Tools Objects / Cliff / Variation / _xtra naming rules (§16.5 & §53)."""
import re

# Cliff tile: <base>_<4 uppercase corner heights>_<2-digit variation>
# e.g. MarSaraCliff_ACAC_00, MarSaraCliff_ADAD_03
CLIFF_RE = re.compile(r'^(?P<base>.+)_(?P<corners>[A-Z]{4})_(?P<var>\d{2})$')
# Variation: <base>_<2-digit variation>, e.g. Tree_00, Rock_02
VARIANT_RE = re.compile(r'^(?P<base>.+)_(?P<var>\d{2})$')
# Extra wildcard: <base>_xtra..., e.g. Scene_xtras_lights, Hero_xtra_fx
XTRA_RE = re.compile(r'^(?P<base>.+)_xtra(?P<suffix>.*)$', re.IGNORECASE)

VALID_CLIFF_CORNERS = set('ABCD')


def classify(name, base_name=''):
    """Classify an object/group name under Art Tools §16.5 Objects Commit rules.

    Returns a dict:
        {'valid': bool, 'kind': 'cliff'|'variant'|'xtra'|'invalid',
         'base': str, 'detail': str, 'warning': str}
    """
    text = str(name or '').strip()
    expected = str(base_name or '').strip()
    if not text:
        return {'valid': False, 'kind': 'invalid', 'base': '', 'detail': '名称为空', 'warning': ''}

    m = CLIFF_RE.match(text)
    if m:
        base, corners, var = m.group('base'), m.group('corners'), m.group('var')
        if expected and base.casefold() != expected.casefold():
            return {'valid': False, 'kind': 'invalid', 'base': base,
                    'detail': f'悬崖前缀 {base!r} 与场景基础名 {expected!r} 不一致', 'warning': ''}
        warning = ''
        if any(c not in VALID_CLIFF_CORNERS for c in corners):
            warning = f'悬崖角高码 {corners} 包含常规 A/B/C/D 以外的字母'
        return {'valid': True, 'kind': 'cliff', 'base': base,
                'detail': f'悬崖块 {corners} 变体 {var}', 'warning': warning}

    m = XTRA_RE.match(text)
    if m:
        base = m.group('base')
        if expected and base.casefold() != expected.casefold():
            return {'valid': False, 'kind': 'invalid', 'base': base,
                    'detail': f'_xtra 前缀 {base!r} 与场景基础名 {expected!r} 不一致', 'warning': ''}
        return {'valid': True, 'kind': 'xtra', 'base': base,
                'detail': f'附加导出对象 _xtra{m.group("suffix")}', 'warning': ''}

    m = VARIANT_RE.match(text)
    if m:
        base, var = m.group('base'), m.group('var')
        if expected and base.casefold() != expected.casefold():
            return {'valid': False, 'kind': 'invalid', 'base': base,
                    'detail': f'变体前缀 {base!r} 与场景基础名 {expected!r} 不一致', 'warning': ''}
        return {'valid': True, 'kind': 'variant', 'base': base,
                'detail': f'变体编号 {var}', 'warning': ''}

    hint = f'{expected}_00 / {expected}_ACAC_00 / {expected}_xtra*' if expected else '<base>_00 / <base>_ACAC_00 / <base>_xtra*'
    return {'valid': False, 'kind': 'invalid', 'base': '',
            'detail': f'不符合 Objects 提交命名规范（期望 {hint}）', 'warning': ''}


def audit(names, base_name=''):
    """Return list of (name, classification_dict) for every candidate name."""
    return [(name, classify(name, base_name)) for name in names]


def filter_valid(names, base_name=''):
    """Return only names valid for Art Tools Objects Commit."""
    return [name for name in names if classify(name, base_name)['valid']]
