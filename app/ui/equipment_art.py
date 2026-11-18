"""Inventory artwork shared by the equipment browser and named-weapon filters."""
from functools import cache

from PySide6.QtGui import QIcon

from core.equipment_catalog import load_equipment_icons
from core.paths import resource_path
from .design_tokens import COLOR
from .theme import icon


@cache
def artwork():
    return load_equipment_icons()['items']


@cache
def item_icon(source, fallback='book'):
    filename = artwork().get(source, {}).get('small')
    if filename:
        return QIcon(str(resource_path('assets/equipment/' + filename)))
    return icon(fallback, COLOR['brass'], 40)
