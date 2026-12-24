"""MOD 表格：QAbstractTableModel、勾选、拖拽排序、锁定标记与自绘委托。"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from PySide6.QtCore import (
    QAbstractTableModel,
    QByteArray,
    QEvent,
    QMimeData,
    QModelIndex,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableView,
    QWidget,
)

from core.models import ModInfo, SortResult


MIME_TYPE = "application/x-pz-mod-uid"

COL_ENABLED = 0
COL_ORDER = 1
COL_MOD = 2
COL_LAYER = 3
COL_FILES = 4
COL_LOCK = 5
COLUMN_COUNT = 6
HEADERS = ("启用", "顺序", "模组", "分层", "文件", "锁定")

_USER_ROLE = int(Qt.ItemDataRole.UserRole)
UID_ROLE = _USER_ROLE + 1
MOD_ID_ROLE = _USER_ROLE + 2
SELECTABLE_ROLE = _USER_ROLE + 3
ENABLED_ROLE = _USER_ROLE + 4
LOCKED_ROLE = _USER_ROLE + 5
ROW_DATA_ROLE = _USER_ROLE + 6
ORDER_INDEX_ROLE = _USER_ROLE + 7
LAYER_ID_ROLE = _USER_ROLE + 8
LAYER_NAME_ROLE = _USER_ROLE + 9
PRIORITY_ROLE = _USER_ROLE + 10
REASON_ROLE = _USER_ROLE + 11

_ACCENT = QColor("#1F6F78")
_TEXT = QColor("#1C2A35")
_MUTED = QColor("#748293")
_FAINT = QColor("#A8B3BE")
_SEPARATOR = QColor("#EEF1F4")
_SELECTED = QColor("#E8F2F2")
_HOVER = QColor("#F6F9FA")
_DISABLED_BG = QColor("#FAFBFC")
_WHITE = QColor("#FFFFFF")
_LOCKED_BG = QColor("#FFFCF5")
_TEXT_DISABLED = QColor("#5F6E7E")
_SUB_ERROR = QColor("#A35C60")
_GRIP = QColor("#B6C2CD")
_ORDER_TEXT = QColor("#3D5265")
_LAYER_TEXT = QColor("#334655")
_LAYER_DISABLED = QColor("#9BA8B5")
_LAYER_FALLBACK = QColor("#6D7C8B")
_DOT_WORKSHOP = QColor("#2E86AB")
_DOT_LOCAL = QColor("#C58A3A")
_DOT_ERROR = QColor("#C06969")
_CHECK_DISABLED_BORDER = QColor("#D7DFE6")
_CHECK_DISABLED_BG = QColor("#EDF1F4")
_CHECK_DISABLED_FG = QColor("#9BA8B5")
_CHECK_OFF_BORDER = QColor("#B8C3CD")
_CHECK_ON_PEN = QColor("#FFFFFF")
_LOCK_PILL_BG = QColor("#FFF1D3")
_LOCK_PILL_BORDER = QColor("#EACB91")
_LOCK_PILL_TEXT = QColor("#85550A")
_LOCK_IDLE_BORDER = QColor("#D9E0E7")
_LOCK_IDLE_TEXT = QColor("#718091")

_ROW_HEIGHT = 64

# 勾选对勾使用单位路径 + 平移绘制，避免每格创建 QPainterPath/QPolygonF。
_CHECK_PATH = QPainterPath()
_CHECK_PATH.moveTo(4.5, 9.2)
_CHECK_PATH.lineTo(7.8, 12.0)
_CHECK_PATH.lineTo(13.8, 6.2)

_FONT_CACHE: dict[tuple[str, float, QFont.Weight], QFont] = {}
_METRICS_CACHE: dict[str, QFontMetrics] = {}


def _cached_base_font(option: QStyleOptionViewItem, size: float, weight: QFont.Weight) -> QFont:
    key = (option.font.key(), float(size), weight)
    font = _FONT_CACHE.get(key)
    if font is None:
        font = QFont(option.font)
        font.setFamily("Microsoft YaHei UI")
        font.setPointSizeF(size)
        font.setWeight(weight)
        if len(_FONT_CACHE) >= 128:
            _FONT_CACHE.clear()
        _FONT_CACHE[key] = font
    return font


def _cached_metrics(font: QFont) -> QFontMetrics:
    key = font.key()
    metrics = _METRICS_CACHE.get(key)
    if metrics is None:
        metrics = QFontMetrics(font)
        if len(_METRICS_CACHE) >= 128:
            _METRICS_CACHE.clear()
        _METRICS_CACHE[key] = metrics
    return metrics

_LAYER_COLORS = {
    "framework": QColor("#26856B"),
    "compatibility_tools": QColor("#3479A8"),
    "mechanics": QColor("#C27A24"),
    "content": QColor("#B45768"),
    "maps": QColor("#7760B3"),
    "patches_and_translations": QColor("#16818A"),
}


class ModTableModel(QAbstractTableModel):
    enabledChanged = Signal(str, bool)
    lockChanged = Signal(str, bool)
    orderChanged = Signal(list)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._mods_by_uid: dict[str, ModInfo] = {}
        self._mods_order: list[str] = []
        self._enabled_order: list[str] = []
        self._disabled_order: list[str] = []
        self._enabled_set: set[str] = set()
        self._locked_uids: set[str] = set()
        self._layer_id_by_mod: dict[str, str] = {}
        self._priority_by_mod: dict[str, int] = {}
        self._reason_by_mod: dict[str, str] = {}
        self._layer_names: dict[str, str] = {}

    # ------------------------------------------------------------------ 数据装载
    def set_mods(
        self,
        mods: Sequence[ModInfo],
        enabled_uids: Iterable[str] = (),
        order_uids: Iterable[str] | None = None,
        locked_uids: Iterable[str] | None = None,
        sort_result: SortResult | None = None,
        layer_names: dict[str, str] | None = None,
        *,
        disabled_uids: Iterable[str] = (),
    ) -> None:
        mods_list = list(mods)
        self.beginResetModel()
        self._mods_by_uid = {mod.uid: mod for mod in mods_list}
        self._mods_order = [mod.uid for mod in mods_list]
        self._enabled_set = {
            uid
            for uid in enabled_uids
            if uid in self._mods_by_uid and self._mods_by_uid[uid].selectable
        }
        raw_order = list(order_uids) if order_uids is not None else []
        self._enabled_order = []
        for uid in raw_order:
            if uid in self._enabled_set and uid not in self._enabled_order:
                self._enabled_order.append(uid)
        for uid in self._mods_order:
            if uid in self._enabled_set and uid not in self._enabled_order:
                self._enabled_order.append(uid)
        self._rebuild_disabled_order(preferred=disabled_uids)
        self._locked_uids = {
            uid
            for uid in (locked_uids or [])
            if uid in self._enabled_set
        }
        self._apply_sort_metadata(sort_result, layer_names)
        self.endResetModel()

    def apply_analysis(
        self,
        enabled_uids: Iterable[str],
        order_uids: Iterable[str],
        locked_uids: Iterable[str],
        sort_result: SortResult,
        layer_names: dict[str, str] | None = None,
        *,
        disabled_uids: Iterable[str] = (),
    ) -> None:
        previous_disabled = list(self._disabled_order)
        self.beginResetModel()
        self._enabled_set = {
            uid
            for uid in enabled_uids
            if uid in self._mods_by_uid and self._mods_by_uid[uid].selectable
        }
        self._enabled_order = []
        for uid in order_uids:
            if uid in self._enabled_set and uid not in self._enabled_order:
                self._enabled_order.append(uid)
        for uid in self._mods_order:
            if uid in self._enabled_set and uid not in self._enabled_order:
                self._enabled_order.append(uid)
        self._rebuild_disabled_order(
            preferred=disabled_uids, previous=previous_disabled
        )
        self._locked_uids = {
            uid for uid in locked_uids if uid in self._enabled_set
        }
        self._apply_sort_metadata(sort_result, layer_names)
        self.endResetModel()

    def _rebuild_disabled_order(
        self,
        preferred: Iterable[str] = (),
        previous: Iterable[str] = (),
    ) -> None:
        """恢复/保留禁用区相对顺序；新禁用的 MOD 追加到底部。"""
        ordered: list[str] = []

        def add(uid: str) -> None:
            if (
                uid in self._mods_by_uid
                and uid not in self._enabled_set
                and uid not in ordered
            ):
                ordered.append(uid)

        for uid in preferred:
            add(uid)
        for uid in previous:
            add(uid)
        for uid in self._mods_order:
            add(uid)
        self._disabled_order = ordered

    def _apply_sort_metadata(
        self, sort_result: SortResult | None, layer_names: dict[str, str] | None
    ) -> None:
        if sort_result is None:
            return
        self._layer_id_by_mod = dict(sort_result.layer_by_mod)
        self._priority_by_mod = dict(sort_result.priority_by_mod)
        self._reason_by_mod = dict(sort_result.reasons)
        if layer_names:
            self._layer_names = dict(layer_names)

    def set_layer_names(self, layer_names: dict[str, str]) -> None:
        self._layer_names = dict(layer_names)
        if self.rowCount():
            self.dataChanged.emit(
                self.index(0, COL_LAYER),
                self.index(self.rowCount() - 1, COL_LAYER),
                [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole],
            )

    # ------------------------------------------------------------------ Qt 模型接口
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._enabled_order) + sum(
            1 for uid in self._disabled_order
        )

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return COLUMN_COUNT

    def _uid_at_row(self, row: int) -> str | None:
        if row < 0:
            return None
        if row < len(self._enabled_order):
            return self._enabled_order[row]
        index = row - len(self._enabled_order)
        return (
            self._disabled_order[index]
            if index < len(self._disabled_order)
            else None
        )

    def _row_of_uid(self, uid: str) -> int:
        if uid in self._enabled_set:
            try:
                return self._enabled_order.index(uid)
            except ValueError:
                return -1
        try:
            return len(self._enabled_order) + self._disabled_order.index(uid)
        except ValueError:
            return -1

    def uid_at(self, row: int) -> str:
        return self._uid_at_row(row) or ""

    def mod_at(self, row: int) -> ModInfo | None:
        uid = self._uid_at_row(row)
        return self._mods_by_uid.get(uid) if uid else None

    def mod_by_uid(self, uid: str) -> ModInfo | None:
        return self._mods_by_uid.get(uid)

    def row_of_uid(self, uid: str) -> int:
        return self._row_of_uid(uid)

    def all_mods(self) -> list[ModInfo]:
        return [self._mods_by_uid[uid] for uid in self._mods_order if uid in self._mods_by_uid]

    def enabled_uids_in_order(self) -> list[str]:
        return list(self._enabled_order)

    def disabled_uids_in_order(self) -> list[str]:
        return list(self._disabled_order)

    def is_enabled(self, uid: str) -> bool:
        return uid in self._enabled_set

    def is_locked(self, uid: str) -> bool:
        return uid in self._locked_uids

    def locked_uids_in_order(self) -> list[str]:
        return [uid for uid in self._enabled_order if uid in self._locked_uids]

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        uid = self._uid_at_row(index.row())
        if uid is None:
            return None
        mod = self._mods_by_uid[uid]
        column = index.column()
        enabled = uid in self._enabled_set
        selectable = mod.selectable
        layer_id = self._layer_id_by_mod.get(mod.mod_id, "")
        layer_name = self._layer_names.get(layer_id, layer_id or "未分层")
        priority = self._priority_by_mod.get(mod.mod_id)
        reason = self._reason_by_mod.get(mod.mod_id, "")

        if role == Qt.ItemDataRole.DisplayRole:
            if column == COL_ENABLED:
                return ""
            if column == COL_ORDER:
                if enabled:
                    return f"{self._enabled_order.index(uid) + 1:02d}"
                return "—"
            if column == COL_MOD:
                return mod.display_name
            if column == COL_LAYER:
                return f"{layer_name}\n优先级 {priority if priority is not None else '—'}"
            if column == COL_FILES:
                return str(len(mod.files))
            if column == COL_LOCK:
                return "已锁定" if uid in self._locked_uids else ("未锁" if enabled else "—")
        elif role == Qt.ItemDataRole.ToolTipRole:
            if column == COL_ENABLED:
                if not mod.available:
                    return f"不可启用：{mod.unavailable_reason}"
                if not mod.mod_id:
                    return "不可启用：mod.info 缺少 id"
                return "点击勾选 / 取消启用；仅有可用模组可勾选。"
            if column == COL_ORDER:
                return "行号即当前启用顺序。按住任意启用行上下拖动可调整顺序；调整后会重新验证硬约束。"
            if column == COL_MOD:
                lines = [
                    f"{mod.display_name}",
                    f"ID：{mod.mod_id or '（缺失）'}",
                    f"来源：{mod.source_label} · v{mod.version or '未知'}",
                    f"路径：{mod.mod_root}",
                ]
                if mod.description:
                    lines.append(mod.description)
                if not mod.available:
                    lines.append("不适用于目标版本：" + (mod.unavailable_reason or "版本层不可用"))
                return "\n".join(lines)
            if column == COL_LAYER:
                return (
                    f"{layer_name} · 优先级 {priority if priority is not None else '—'}\n"
                    f"{reason or '尚未分级'}"
                )
            if column == COL_FILES:
                return (
                    f"参与冲突检查：{len(mod.files)} 个文件\n"
                    f"原始文件：{mod.total_file_count}；被忽略 / 不参与检查：{mod.ignored_file_count}\n"
                    "翻译目录、音频与 UI 贴图等由 rules.json 排除。"
                )
            if column == COL_LOCK:
                return (
                    "点击切换锁定。点击后当前不会立即重排；下次“智能排序”时才固定"
                    "当前下标。硬约束仍优先，无法保持时会明确报错而不是悄悄移动。"
                )
        elif role == Qt.ItemDataRole.CheckStateRole and column == COL_ENABLED:
            if not selectable:
                return None
            return Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            if column in (COL_ENABLED, COL_ORDER, COL_FILES, COL_LOCK):
                return int(Qt.AlignmentFlag.AlignCenter)
            return int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        elif role == Qt.ItemDataRole.ForegroundRole:
            if column == COL_MOD:
                return _TEXT if enabled else _MUTED
        elif role == Qt.ItemDataRole.SizeHintRole:
            return QSize(80, 64)
        elif role == UID_ROLE:
            return uid
        elif role == MOD_ID_ROLE:
            return mod.mod_id
        elif role == SELECTABLE_ROLE:
            return selectable
        elif role == ENABLED_ROLE:
            return enabled
        elif role == LOCKED_ROLE:
            return uid in self._locked_uids
        elif role == ROW_DATA_ROLE:
            return mod
        elif role == ORDER_INDEX_ROLE:
            return self._enabled_order.index(uid) + 1 if enabled else 0
        elif role == LAYER_ID_ROLE:
            return layer_id
        elif role == LAYER_NAME_ROLE:
            return layer_name
        elif role == PRIORITY_ROLE:
            return priority
        elif role == REASON_ROLE:
            return reason
        elif role == Qt.ItemDataRole.BackgroundRole:
            if uid in self._locked_uids:
                return QColor("#FFFAEF")
        return None

    def setData(self, index: QModelIndex, value: Any, role: int = Qt.ItemDataRole.EditRole) -> bool:  # noqa: N802
        if not index.isValid():
            return False
        uid = self._uid_at_row(index.row())
        if uid is None:
            return False
        mod = self._mods_by_uid[uid]
        if role == Qt.ItemDataRole.CheckStateRole and index.column() == COL_ENABLED:
            if not mod.selectable:
                return False
            enabled = value in (
                Qt.CheckState.Checked,
                Qt.CheckState.Checked.value,
                True,
                2,
            )
            if enabled == (uid in self._enabled_set):
                return True
            self._set_enabled_internal(uid, enabled)
            self.enabledChanged.emit(uid, enabled)
            return True
        if role in (LOCKED_ROLE, Qt.ItemDataRole.EditRole) and index.column() == COL_LOCK:
            # 只接受明确的布尔值；Qt 在拖拽收尾时可能用空 QVariant 清理编辑器，不能被当成切换锁定。
            if uid not in self._enabled_set or not isinstance(value, (bool, int)):
                return False
            self.toggle_lock(uid)
            return True
        return False

    def _set_enabled_internal(self, uid: str, enabled: bool) -> None:
        self.beginResetModel()
        mod = self._mods_by_uid.get(uid)
        if mod is None or not mod.selectable:
            self.endResetModel()
            return
        if enabled:
            self._enabled_set.add(uid)
            self._disabled_order = [
                item for item in self._disabled_order if item != uid
            ]
            if uid not in self._enabled_order:
                self._enabled_order.append(uid)
        else:
            self._enabled_set.discard(uid)
            self._enabled_order = [item for item in self._enabled_order if item != uid]
            # 用户主动禁用的 MOD 追加到禁用区底部。
            self._disabled_order = [
                item for item in self._disabled_order if item != uid
            ]
            self._disabled_order.append(uid)
            self._locked_uids.discard(uid)
        self.endResetModel()

    def toggle_lock(self, uid: str) -> None:
        row = self._row_of_uid(uid)
        if row < 0 or uid not in self._enabled_set or uid not in self._mods_by_uid:
            return
        locked = uid not in self._locked_uids
        if locked:
            self._locked_uids.add(uid)
        else:
            self._locked_uids.discard(uid)
        index = self.index(row, COL_LOCK)
        self.dataChanged.emit(index, index, [])
        self.lockChanged.emit(uid, locked)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled
        uid = self._uid_at_row(index.row())
        if uid is None:
            return Qt.ItemFlag.NoItemFlags
        mod = self._mods_by_uid[uid]
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() == COL_ENABLED and mod.selectable:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        if uid in self._enabled_set:
            flags |= Qt.ItemFlag.ItemIsDragEnabled
        # 所有行都接受 drop，这样可以把行拖到列表末尾或已停用行上方。
        flags |= Qt.ItemFlag.ItemIsDropEnabled
        return flags

    def headerData(  # noqa: N802
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation != Qt.Orientation.Horizontal:
            return None
        if not 0 <= section < COLUMN_COUNT:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return HEADERS[section]
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if section in (COL_MOD, COL_LAYER):
                return int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.ToolTipRole and section == COL_ORDER:
            return "按住启用行拖动以手动排序"
        return None

    # ------------------------------------------------------------------ 拖拽排序
    def mimeTypes(self) -> list[str]:  # noqa: N802
        return [MIME_TYPE]

    def supportedDragActions(self) -> Qt.DropAction:  # noqa: N802
        return Qt.DropAction.MoveAction

    def supportedDropActions(self) -> Qt.DropAction:  # noqa: N802
        return Qt.DropAction.MoveAction

    def mimeData(self, indexes: Iterable[QModelIndex]) -> QMimeData | None:  # noqa: N802
        mime = QMimeData()
        for index in indexes:
            if not index.isValid() or index.column() != COL_MOD:
                continue
            uid = self._uid_at_row(index.row())
            if uid and uid in self._enabled_set:
                mime.setData(MIME_TYPE, QByteArray(uid.encode("utf-8")))
                mime.setText(self._mods_by_uid[uid].display_name)
                return mime
        return None

    def canDropMimeData(  # noqa: N802
        self,
        data: QMimeData,
        action: Qt.DropAction,
        row: int,
        column: int,
        parent: QModelIndex,
    ) -> bool:
        if not data.hasFormat(MIME_TYPE):
            return False
        if action not in (Qt.DropAction.MoveAction, Qt.DropAction.CopyAction):
            return False
        uid = bytes(data.data(MIME_TYPE)).decode("utf-8", errors="ignore")
        return uid in self._enabled_set

    def dropMimeData(  # noqa: N802
        self,
        data: QMimeData,
        action: Qt.DropAction,
        row: int,
        column: int,
        parent: QModelIndex,
    ) -> bool:
        if not self.canDropMimeData(data, action, row, column, parent):
            return False
        raw = bytes(data.data(MIME_TYPE))
        try:
            uid = raw.decode("utf-8")
        except UnicodeDecodeError:
            return False
        if uid not in self._enabled_set or uid not in self._enabled_order:
            return False
        old_order = list(self._enabled_order)
        source_index = old_order.index(uid)
        enabled_count = len(old_order)
        if parent.isValid():
            row = parent.row()
        if row < 0:
            target = enabled_count
        else:
            target = max(0, min(row, enabled_count))
        remaining = old_order[:source_index] + old_order[source_index + 1 :]
        if source_index < target:
            target -= 1
        target = max(0, min(target, len(remaining)))
        new_order = remaining[:target] + [uid] + remaining[target:]
        if new_order == old_order:
            return False
        self.beginResetModel()
        self._enabled_order = new_order
        self.endResetModel()
        self.orderChanged.emit(list(new_order))
        return True

    def removeRows(  # noqa: N802
        self, row: int, count: int, parent: QModelIndex = QModelIndex()
    ) -> bool:
        # InternalMove 的“移除”由 dropMimeData 完整处理；这里拒绝视图再次删除行。
        return False


class ModTableDelegate(QStyledItemDelegate):
    """自绘圆角勾选、排序手柄、双行模组信息、层徽标与锁定胶囊。"""

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        return QSize(100, _ROW_HEIGHT)

    def editorEvent(  # noqa: N802
        self,
        event: Any,
        model: Any,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> bool:
        """禁用基类委托的勾选/编辑处理，避免与 MainWindow 的 clicked 处理双触发。

        COL_ENABLED 的鼠标切换统一由 ``MainWindow._on_table_clicked`` → ``setData`` 完成一次；
        COL_LOCK 的鼠标切换由同一路径调用 ``toggle_lock`` 完成。键盘 Space/Enter 已在
        ``ModTableView.keyPressEvent`` 中显式处理并提前返回，不经过本方法。
        """
        _ = (event, model, option, index)
        return False

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = option.rect
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        mod = index.data(ROW_DATA_ROLE)
        enabled = bool(index.data(ENABLED_ROLE))
        locked = bool(index.data(LOCKED_ROLE))
        selectable = bool(index.data(SELECTABLE_ROLE))
        if not isinstance(mod, ModInfo):
            painter.restore()
            return

        if selected:
            background = _SELECTED
        elif hover:
            background = _HOVER
        elif not enabled:
            background = _DISABLED_BG
        elif locked:
            background = _LOCKED_BG
        else:
            background = _WHITE
        painter.fillRect(rect, background)
        if selected:
            painter.fillRect(QRect(rect.left(), rect.top(), 3, rect.height()), _ACCENT)
        painter.setPen(QPen(_SEPARATOR, 1))
        painter.drawLine(rect.left() + 12, rect.bottom(), rect.right() - 12, rect.bottom())

        column = index.column()
        if column == COL_ENABLED:
            self._paint_check(painter, rect, enabled, selectable, mod.available)
        elif column == COL_ORDER:
            self._paint_order(painter, option, rect, index, enabled)
        elif column == COL_MOD:
            self._paint_mod(painter, option, rect, mod, enabled, selectable)
        elif column == COL_LAYER:
            self._paint_layer(painter, option, rect, index, enabled)
        elif column == COL_FILES:
            self._paint_files(painter, option, rect, mod, enabled)
        elif column == COL_LOCK:
            self._paint_lock(painter, option, rect, enabled, locked)
        painter.restore()

    @staticmethod
    def _base_font(option: QStyleOptionViewItem, size: float, weight: QFont.Weight) -> QFont:
        return _cached_base_font(option, size, weight)

    @staticmethod
    def _paint_check(
        painter: QPainter, rect: QRect, enabled: bool, selectable: bool, available: bool
    ) -> None:
        size = 18.0
        box = QRectF(rect.center().x() - size / 2, rect.center().y() - size / 2, size, size)
        if not selectable:
            painter.setPen(QPen(_CHECK_DISABLED_BORDER, 1.2))
            painter.setBrush(_CHECK_DISABLED_BG)
            painter.drawRoundedRect(box, 5, 5)
            painter.setPen(QPen(_CHECK_DISABLED_FG, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(
                int(box.left() + 7), int(box.center().y()), int(box.right() - 7), int(box.center().y())
            )
            return
        if enabled:
            painter.setPen(QPen(_ACCENT.darker(112), 1.0))
            painter.setBrush(_ACCENT)
        else:
            painter.setPen(QPen(_CHECK_OFF_BORDER, 1.4))
            painter.setBrush(_WHITE)
        painter.drawRoundedRect(box, 5, 5)
        if enabled:
            painter.save()
            painter.translate(box.left(), box.top())
            painter.setPen(
                QPen(_CHECK_ON_PEN, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(_CHECK_PATH)
            painter.restore()

    @staticmethod
    def _paint_order(
        painter: QPainter,
        option: QStyleOptionViewItem,
        rect: QRect,
        index: QModelIndex,
        enabled: bool,
    ) -> None:
        if not enabled:
            painter.setPen(_FAINT)
            painter.setFont(ModTableDelegate._base_font(option, 10.0, QFont.Weight.Normal))
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), "—")
            return
        grip_x = rect.left() + 13
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_GRIP)
        for row in range(3):
            for col in range(2):
                painter.drawEllipse(QRectF(grip_x + col * 5.0, rect.center().y() - 7.0 + row * 6.0, 2.4, 2.4))
        position = int(index.data(ORDER_INDEX_ROLE) or index.row() + 1)
        painter.setPen(_ORDER_TEXT)
        painter.setFont(ModTableDelegate._base_font(option, 10.0, QFont.Weight.DemiBold))
        text_rect = QRect(rect.left() + 26, rect.top(), rect.width() - 30, rect.height())
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), f"{position:02d}")

    @staticmethod
    def _paint_mod(
        painter: QPainter,
        option: QStyleOptionViewItem,
        rect: QRect,
        mod: ModInfo,
        enabled: bool,
        selectable: bool,
    ) -> None:
        left = rect.left() + 12
        width = max(40, rect.width() - 24)
        name_color = _TEXT if enabled else _TEXT_DISABLED
        name_font = ModTableDelegate._base_font(option, 10.0, QFont.Weight.DemiBold)
        painter.setFont(name_font)
        painter.setPen(name_color)
        name = _cached_metrics(name_font).elidedText(
            mod.display_name, Qt.TextElideMode.ElideRight, width
        )
        painter.drawText(
            QRect(left, rect.top() + 9, width, 25),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            name,
        )
        small_font = ModTableDelegate._base_font(option, 8.4, QFont.Weight.Normal)
        painter.setFont(small_font)
        sub_parts = [mod.mod_id or "缺少 ID", mod.source_label]
        if mod.version:
            sub_parts.append("v" + mod.version)
        if not mod.available:
            sub_parts.append("不适用于目标版本")
        sub_color = _SUB_ERROR if not mod.available else _MUTED
        painter.setPen(sub_color)
        sub_text = _cached_metrics(small_font).elidedText(
            "  ·  ".join(sub_parts), Qt.TextElideMode.ElideRight, width - 12
        )
        dot_color = _DOT_WORKSHOP if mod.source == "workshop" else _DOT_LOCAL
        if not mod.available:
            dot_color = _DOT_ERROR
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(dot_color)
        painter.drawEllipse(QRectF(left, rect.top() + 42.0, 5.0, 5.0))
        painter.setPen(sub_color)
        painter.drawText(
            QRect(left + 10, rect.top() + 32, width - 10, 23),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            sub_text,
        )
    @staticmethod
    def _paint_layer(
        painter: QPainter,
        option: QStyleOptionViewItem,
        rect: QRect,
        index: QModelIndex,
        enabled: bool,
    ) -> None:
        layer_id = str(index.data(LAYER_ID_ROLE) or "")
        layer_name = str(index.data(LAYER_NAME_ROLE) or "未分层")
        priority = index.data(PRIORITY_ROLE)
        color = _LAYER_COLORS.get(layer_id, _LAYER_FALLBACK)
        if not enabled:
            color = _LAYER_DISABLED
        left = rect.left() + 10
        width = max(30, rect.width() - 18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(left, rect.top() + 24.0, 6.0, 6.0))
        font = ModTableDelegate._base_font(option, 9.2, QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(_LAYER_TEXT if enabled else _MUTED)
        text = _cached_metrics(font).elidedText(layer_name, Qt.TextElideMode.ElideRight, width - 12)
        painter.drawText(
            QRect(left + 12, rect.top() + 10, width - 12, 25),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            text,
        )
        painter.setFont(ModTableDelegate._base_font(option, 8.4, QFont.Weight.Normal))
        painter.setPen(_MUTED)
        weight_text = f"优先级 {priority}" if priority is not None else "尚未分级"
        painter.drawText(
            QRect(left + 12, rect.top() + 33, width - 12, 22),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            weight_text,
        )

    @staticmethod
    def _paint_files(
        painter: QPainter,
        option: QStyleOptionViewItem,
        rect: QRect,
        mod: ModInfo,
        enabled: bool,
    ) -> None:
        painter.setFont(ModTableDelegate._base_font(option, 10.0, QFont.Weight.DemiBold))
        painter.setPen(_TEXT if enabled else _MUTED)
        painter.drawText(
            QRect(rect.left(), rect.top() + 8, rect.width(), 25),
            int(Qt.AlignmentFlag.AlignCenter),
            str(len(mod.files)),
        )
        painter.setFont(ModTableDelegate._base_font(option, 8.1, QFont.Weight.Normal))
        painter.setPen(_FAINT)
        painter.drawText(
            QRect(rect.left(), rect.top() + 33, rect.width(), 21),
            int(Qt.AlignmentFlag.AlignCenter),
            "待检文件",
        )

    @staticmethod
    def _paint_lock(
        painter: QPainter,
        option: QStyleOptionViewItem,
        rect: QRect,
        enabled: bool,
        locked: bool,
    ) -> None:
        if not enabled:
            painter.setFont(ModTableDelegate._base_font(option, 10.0, QFont.Weight.Normal))
            painter.setPen(_FAINT)
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), "—")
            return
        pill_w, pill_h = 52.0, 24.0
        pill = QRectF(rect.center().x() - pill_w / 2, rect.center().y() - pill_h / 2, pill_w, pill_h)
        if locked:
            painter.setBrush(_LOCK_PILL_BG)
            painter.setPen(QPen(_LOCK_PILL_BORDER, 1.0))
            text_color = _LOCK_PILL_TEXT
        else:
            painter.setBrush(_WHITE)
            painter.setPen(QPen(_LOCK_IDLE_BORDER, 1.0))
            text_color = _LOCK_IDLE_TEXT
        painter.drawRoundedRect(pill, 12, 12)
        painter.setPen(text_color)
        painter.setFont(ModTableDelegate._base_font(option, 8.4, QFont.Weight.DemiBold))
        painter.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), "已锁定" if locked else "未锁")


class ModTableView(QTableView):
    """配置好拖拽与列宽的自绘表格。"""

    def __init__(self, model: ModTableModel, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("modTable")
        self.setModel(model)
        self.setItemDelegate(ModTableDelegate(self))
        self.setShowGrid(False)
        self.setAlternatingRowColors(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDragDropOverwriteMode(False)
        self.setMouseTracking(True)
        self.setWordWrap(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setTabKeyNavigation(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setUniformRowHeights(True)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionsClickable(False)
        header.setMinimumSectionSize(48)
        header.setFixedHeight(44)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_MOD, QHeaderView.ResizeMode.Stretch)
        self.setColumnWidth(COL_ENABLED, 56)
        self.setColumnWidth(COL_ORDER, 70)
        self.setColumnWidth(COL_LAYER, 176)
        self.setColumnWidth(COL_FILES, 76)
        self.setColumnWidth(COL_LOCK, 82)
        self.setMinimumWidth(640)
        self._last_hover_row = -1

    def setUniformRowHeights(self, uniform: bool) -> None:  # noqa: N802
        """开启/关闭等行高显示。

        Qt 的 ``QTableView`` 没有 ``QTreeView`` 的 ``setUniformRowHeights``；
        本类用固定高度的垂直 section 实现等价效果（自绘行高恒为 64px）。
        """
        self._uniform_row_heights = bool(uniform)
        header = self.verticalHeader()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
            header.setDefaultSectionSize(_ROW_HEIGHT)

    def uniformRowHeights(self) -> bool:  # noqa: N802
        return bool(getattr(self, "_uniform_row_heights", False))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        model = self.model()
        index = self.currentIndex()
        if isinstance(model, ModTableModel) and index.isValid() and event.key() in (
            Qt.Key.Key_Space,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):
            uid = model.uid_at(index.row())
            if index.column() == COL_ENABLED and model.mod_by_uid(uid) and model.mod_by_uid(uid).selectable:  # type: ignore[union-attr]
                model.setData(
                    index,
                    Qt.CheckState.Unchecked if model.is_enabled(uid) else Qt.CheckState.Checked,
                    Qt.ItemDataRole.CheckStateRole,
                )
                event.accept()
                return
            if index.column() == COL_LOCK and model.is_enabled(uid):
                model.toggle_lock(uid)
                event.accept()
                return
        super().keyPressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        index = self.indexAt(event.position().toPoint())
        if index.isValid() and index.column() in (COL_ENABLED, COL_LOCK):
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)
