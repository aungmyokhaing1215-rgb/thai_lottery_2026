"""Spreadsheet-style helpers shared by the application's table widgets."""

import csv
from pathlib import Path
from typing import Optional, Sequence, Tuple, Union

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
)


SORT_ROLE = int(Qt.ItemDataRole.UserRole) + 1
ALIGN_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
ALIGN_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
ALIGN_CENTER = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
NUMERIC_FONT_FAMILY = "Consolas"


class SortableTableWidgetItem(QTableWidgetItem):
    def __init__(
        self,
        text: str,
        sort_value: Optional[Union[int, float, str]] = None,
        tooltip: Optional[str] = None,
    ) -> None:
        super().__init__(text)
        if sort_value is None:
            sort_value = text.casefold()
        self.setData(SORT_ROLE, sort_value)
        self.setToolTip(text if tooltip is None else tooltip)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        left = self.data(SORT_ROLE)
        right = other.data(SORT_ROLE)
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return float(left) < float(right)
        return str(left).casefold() < str(right).casefold()


def make_item(
    text: str,
    *,
    sort_value: Optional[Union[int, float, str]] = None,
    numeric: bool = False,
    monospace: bool = False,
    tooltip: Optional[str] = None,
    font_size: int = 9,
) -> SortableTableWidgetItem:
    item = SortableTableWidgetItem(str(text), sort_value=sort_value, tooltip=tooltip)
    item.setTextAlignment(ALIGN_RIGHT if numeric else ALIGN_LEFT)
    if numeric or monospace:
        item.setFont(QFont(NUMERIC_FONT_FAMILY, font_size))
    return item


def configure_excel_table(
    table: QTableWidget,
    widths: Sequence[int],
    *,
    content_columns: Sequence[int] = (),
    header_tooltips: Optional[dict] = None,
    min_section_width: int = 90,
) -> None:
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setMinimumSectionSize(min_section_width)
    header.setMinimumHeight(34)
    header.setDefaultAlignment(ALIGN_LEFT)
    header.setHighlightSections(False)
    header.setSectionsClickable(True)
    header_metrics = QFontMetrics(header.font())
    table.setWordWrap(False)
    table.setTextElideMode(Qt.TextElideMode.ElideRight)
    table.setAlternatingRowColors(True)
    table.setShowGrid(True)
    table.setGridStyle(Qt.PenStyle.SolidLine)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    table.setSortingEnabled(True)
    header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    for column in range(table.columnCount()):
        header_item = table.horizontalHeaderItem(column)
        title = header_item.text() if header_item is not None else ""
        if header_item is not None:
            tooltip = (header_tooltips or {}).get(title, title)
            header_item.setToolTip(tooltip)
        width = widths[column] if column < len(widths) else 140
        minimum = max(
            min_section_width,
            header_metrics.horizontalAdvance(title) + 30,
        )
        if column in content_columns:
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents,
            )
        else:
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.Interactive,
            )
            table.setColumnWidth(column, max(width, minimum))


def begin_table_update(table: QTableWidget) -> Tuple[int, Qt.SortOrder]:
    header = table.horizontalHeader()
    sort_state = (
        header.sortIndicatorSection(),
        header.sortIndicatorOrder(),
    )
    table.setSortingEnabled(False)
    return sort_state


def end_table_update(
    table: QTableWidget,
    sort_state: Tuple[int, Qt.SortOrder],
    content_columns: Sequence[int] = (),
) -> None:
    for column in content_columns:
        if 0 <= column < table.columnCount():
            table.resizeColumnToContents(column)
    header = table.horizontalHeader()
    if sort_state[0] >= 0:
        header.setSortIndicator(sort_state[0], sort_state[1])
    else:
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    table.setSortingEnabled(True)


def install_copy_shortcut(table: QTableWidget, callback) -> None:
    shortcut = QShortcut(QKeySequence.StandardKey.Copy, table)
    shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
    shortcut.activated.connect(callback)
    table._copy_shortcut = shortcut


def table_to_tsv(table: QTableWidget) -> str:
    selection_model = table.selectionModel()
    selected = selection_model.selectedIndexes() if selection_model else []
    if selected:
        rows = sorted({index.row() for index in selected})
        columns = sorted({index.column() for index in selected})
        include_header = False
    else:
        rows = list(range(table.rowCount()))
        columns = list(range(table.columnCount()))
        include_header = True
    lines = []
    if include_header:
        headers = []
        for column in columns:
            header_item = table.horizontalHeaderItem(column)
            headers.append(header_item.text() if header_item else "")
        lines.append("\t".join(headers))
    for row in rows:
        cells = []
        for column in columns:
            item = table.item(row, column)
            cells.append(item.text() if item is not None else "")
        lines.append("\t".join(cells))
    return "\n".join(lines)


def copy_table_to_clipboard(table: QTableWidget) -> None:
    QApplication.clipboard().setText(table_to_tsv(table))


def export_table_csv(table: QTableWidget, filepath: Union[str, Path]) -> int:
    headers = [
        table.horizontalHeaderItem(column).text()
        if table.horizontalHeaderItem(column)
        else ""
        for column in range(table.columnCount())
    ]
    with Path(filepath).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        for row in range(table.rowCount()):
            values = []
            for column in range(table.columnCount()):
                item = table.item(row, column)
                values.append(item.text() if item is not None else "")
            writer.writerow(values)
    return table.rowCount()
