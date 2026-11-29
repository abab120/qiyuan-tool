"""主窗口骨架：侧栏导航 + 内容区。

1.3 重构说明：
  * 旧版 tool 模块把「自动点击 / 进程管理 / 压缩包工具 / 局域网传输 / EXE 打包」
    五个页面硬编码在 ToolBox.init_ui 里，那些页面是废弃功能，已整体删除。
  * 现在 ToolBox 只提供外壳（侧栏 + 头部 + QStackedWidget），所有页面由
    main._load_panels() 动态挂载，因此新增/下线功能不再需要改窗口代码。
  * SidebarTabs 的 addTab / insertTab / setCurrentWidget 接口保持原样，
    上层调用方式完全不变。
"""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from styles_gen import WORKSPACE_STYLE

__all__ = ["WORKSPACE_STYLE", "SidebarTabs", "ToolBox"]


class SidebarTabs(QWidget):
    """Left navigation and stacked content, preserving the old tab API."""

    def __init__(self, parent=None, version_text="v1.3 · 64 位"):
        super().__init__(parent)

        self.pages = QStackedWidget()

        self.navigation = QListWidget()
        self.navigation.setObjectName("sidebarNav")
        self.navigation.setFocusPolicy(Qt.NoFocus)
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)

        sidebar = QFrame()
        sidebar.setObjectName("sidebarFrame")
        sidebar.setFixedWidth(184)

        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 18, 12, 14)
        side_layout.setSpacing(3)

        brand = QLabel("柒悁工具箱")
        brand.setObjectName("brand")
        brand_sub = QLabel("AI · 工具 · 管理")
        brand_sub.setObjectName("brandSub")
        section = QLabel("工作区")
        section.setObjectName("sectionLabel")
        version = QLabel(version_text)
        version.setObjectName("brandSub")
        self.version_label = version

        side_layout.addWidget(brand)
        side_layout.addWidget(brand_sub)
        side_layout.addSpacing(14)
        side_layout.addWidget(section)
        side_layout.addWidget(self.navigation, 1)
        side_layout.addWidget(version)

        content = QFrame()
        content.setObjectName("contentFrame")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("contentHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 14, 24, 14)

        self.title_label = QLabel("工作区")
        self.title_label.setObjectName("headerTitle")
        self.status_label = QLabel("就绪")
        self.status_label.setObjectName("contentStatus")

        header_layout.addWidget(self.title_label)
        header_layout.addStretch(1)
        header_layout.addWidget(self.status_label)

        content_layout.addWidget(header)
        content_layout.addWidget(self.pages, 1)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(sidebar)
        root.addWidget(content, 1)

        self.pages.currentChanged.connect(self._sync_title)

    # ---------- 页签 API ----------
    def _after_change(self):
        if self.navigation.currentRow() < 0 and self.navigation.count():
            self.navigation.setCurrentRow(0)
        self._sync_title(self.pages.currentIndex())

    def _sync_title(self, index):
        # 头部只做「分区 + 状态」提示，页面名交由每个页面自己的大标题承担，
        # 否则头部和页面里会出现两个一模一样的标题（1.3.1 的观感问题之一）。
        self.title_label.setText("工作区")
        if 0 <= index < self.navigation.count():
            self.status_label.setToolTip("当前页面：" + self.navigation.item(index).text())

    def set_status(self, text):
        self.status_label.setText(str(text))

    def _panel_of(self, widget):
        """页面可能被包在滚动容器里，返回真正的面板控件。"""
        if isinstance(widget, QScrollArea):
            inner = widget.widget()
            if inner is not None:
                return inner
        return widget

    def addTab(self, page: QWidget, label: str) -> int:
        index = self.pages.addWidget(page)
        self.navigation.addItem(QListWidgetItem(label))
        self._after_change()
        return index

    def insertTab(self, index: int, page: QWidget, label: str) -> int:
        self.pages.insertWidget(index, page)
        self.navigation.insertItem(index, QListWidgetItem(label))
        self._after_change()
        return index

    def setCurrentWidget(self, page: QWidget) -> None:
        index = self.pages.indexOf(page)
        if index < 0:
            for i in range(self.pages.count()):
                if self._panel_of(self.pages.widget(i)) is page:
                    index = i
                    break
        if index >= 0:
            self.navigation.setCurrentRow(index)

    def setCurrentIndex(self, index: int) -> None:
        if 0 <= index < self.pages.count():
            self.navigation.setCurrentRow(index)

    def count(self) -> int:
        return self.pages.count()

    def currentWidget(self):
        return self._panel_of(self.pages.currentWidget())

    def widget(self, index: int):
        return self._panel_of(self.pages.widget(index))

    # 兼容旧代码里把 tab_widget 当 QTabWidget 用的地方
    def removeTab(self, index: int) -> None:
        if not (0 <= index < self.pages.count()):
            return
        page = self.pages.widget(index)
        self.pages.removeWidget(page)
        item = self.navigation.takeItem(index)
        del item
        page.deleteLater()
        self._after_change()


class ToolBox(QMainWindow):
    """工具箱主窗口：只负责外壳，页面由 main._load_panels() 装配。"""

    def __init__(self, version_text="v1.3 · 64 位"):
        super().__init__()
        self.setWindowTitle("柒悁工具箱")
        self.setGeometry(100, 40, 1240, 980)
        self.setMinimumSize(1080, 720)
        self.setStyleSheet(WORKSPACE_STYLE)
        self.tab_widget = None
        self._build_ui(version_text)

    def _build_ui(self, version_text="v1.3 · 64 位"):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.tab_widget = SidebarTabs(version_text=version_text)
        main_layout.addWidget(self.tab_widget)

    def apply_icons(self):
        return None

    def closeEvent(self, event):
        for name in ("color_thread", "crack_thread", "socket_thread", "http_thread"):
            worker = getattr(self, name, None)
            if worker is not None and hasattr(worker, "stop"):
                try:
                    worker.stop()
                except Exception:
                    pass
        process = getattr(self, "pack_process", None)
        if process is not None and hasattr(process, "terminate"):
            try:
                process.terminate()
            except Exception:
                pass
        event.accept()
