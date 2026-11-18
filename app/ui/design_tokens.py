"""Shared desktop theme values in Qt logical pixels and relative type sizes."""
import json
import re

from core.paths import resource_path


TOKENS = json.loads(resource_path('assets/desktop-tokens.json').read_text(encoding='utf-8'))
COLOR = TOKENS['color']
SPACE = TOKENS['space']
SIZE = TOKENS['size']
_STYLE = resource_path('assets/desktop.qss').read_text(encoding='utf-8')
_REFERENCE = re.compile(r'\{(\w+)\.(\w+)\}')


def desktop_stylesheet(body_points, body_family, brand_family):
    values = {
        **TOKENS,
        'font': {role: f'{max(body_points - 2, body_points * scale):.2f}pt'
                 for role, scale in TOKENS['typeScale'].items()},
        'family': {'body': body_family, 'brand': brand_family},
        'assets': {'path': resource_path('assets').as_posix()},
    }
    return _REFERENCE.sub(lambda ref: str(values[ref[1]][ref[2]]), _STYLE)
