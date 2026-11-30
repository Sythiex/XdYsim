"""Shared Advantage/Disadvantage spin box."""

from __future__ import annotations

from PySide6.QtWidgets import QSpinBox


class AdvantageDisadvantageSpinBox(QSpinBox):
    def textFromValue(self, value: int) -> str:  # noqa: N802
        if value > 0:
            return f"+{value} Advantage"
        if value < 0:
            return f"{value} Disadvantage"
        return "0"
