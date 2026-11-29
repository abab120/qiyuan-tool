# 柒悁工具箱（1.3.2 重构版）

## 这一版改了什么

### 1. 修掉「点小球一点就未响应」

根因在 `launcher.py` 的 `AimBoard.paintEvent`：圆角裁剪把 `QRect` 直接传给了
`QPainterPath.addRoundedRect()`，而 PyQt5 只接受 `QRectF`，于是每次重绘都抛

```
TypeError: arguments did not match any overloaded call:
  addRoundedRect(self, rect: QRectF, xRadius: float, yRadius: float, ...)
  argument 1 has unexpected type 'QRect'
```

异常从 `paintEvent` 里冒出来，Qt 的绘制流程中断，界面就不再刷新，任务管理器里的
表现就是「未响应」。现在统一走 `QRectF(self.rect()).adjusted(1,1,-1,-1)`，并且
把整段绘制包在 `try/except` 里——即使以后还有绘制异常，也只会打印堆栈，不会卡死窗口。
顺带在 `AimBoard` 上加了 `changed` 信号，命中/失误后状态栏立刻刷新，不用再等下一秒的定时器。

### 2. 拆掉旧的 tool 页面

旧版 `tool.py` 把「自动点击 / 进程管理 / 压缩包工具 / 局域网传输 / EXE 打包」五个
页面硬编码在 `ToolBox.init_ui` 里，连同一堆线程类（`ColorClickThread`、`CrackWorker`、
`SocketServerThread`、`HttpServerThread`、`LanScannerThread`）一起打进包里。
这些功能是废弃代码，本版：

* `src/tool.py` 只保留侧栏外壳（`SidebarTabs` + `ToolBox`，接口与旧版完全一致：
  `addTab / insertTab / setCurrentWidget`），五个旧页面与其线程类不再编译进包。
* 打包时 `tool.raw` 换成一个 900 字节的占位模块，只为满足旧 `main.pyc` 顶层
  `load_raw('tool')` 与 `_install_process_manager()` 的调用约定，里面没有任何功能代码。

### 3. 「软件工具箱」换成 JiYuTrainer

原来的「软件工具箱」是自研的极域对抗页（MythwareToolkit 1.2.1 那套：读卸载密码、
结束/挂起 `StudentMain.exe`、解鼠标/键盘/工具/网络/U盘限制、广播窗口化……）。
本版把它整页删除，换成 **「极域助手」** 页，实际干活的是内置的
[JiYuTrainer 1.7.6](https://github.com/imengyu/JiYuTrainer)：

* 首次点「启动 JiYuTrainer（管理员）」时，把内置的 `JiYuTrainer.exe` 释放到
  `%LOCALAPPDATA%\QiYuanToolbox\`，再走 `ShellExecuteW(runas)` 提权启动。
* 页面同时保留三个轻量功能，方便不进 JiYuTrainer 也能操作：
  极域学生端运行状态（PID/路径）、结束/启动 `StudentMain.exe`、读取极域卸载密码。
* 卸载密码读取实现两条路：极域 4.0 的注册表明文
  `HKLM\SOFTWARE\TopDomain\e-Learning Class Standard\1.00\UninstallPasswd`，
  以及 6.0 之后才有的 `Knock1` 二进制口令（按客户端算法解密：先 XOR
  `0x50434C45`、再 XOR `0x454C4350`，然后从 `Data[0]` 起的 UTF-16 串）。
* JiYuTrainer 本身来自官方 Release，没有改动；它的注入/反控制/广播窗口化能力
  全部由它自己提供，本工具箱只负责释放与启动。
* 「广播窗口化」依赖 `uiAccess` 权限。如果点了没反应，把
  `%LOCALAPPDATA%\QiYuanToolbox` 整个目录挪到 `C:\Program Files` 下再以管理员
  运行即可（页面里的使用说明也写了这一条）。

### 4. 其余页面原样复用

关于页（含更新检查）、AI 助手、反应力测试、嘉豪专区、磁盘清理都没有改写：

| 页面 | 来源 |
| --- | --- |
| AI 助手 | `ai_panel.raw` |
| 反应力测试 | `reaction_test.raw` |
| 嘉豪专区 | `jihao_panel.pyc` |
| 磁盘清理 | 旧 `main.pyc` 的 `ProDiskCleanupPanel` |
| 关于 / 更新检查 | 旧 `main.pyc` 的 `AboutPanel` + `updater.pyc` |

做法是把旧的 `main.pyc` 当成 `legacy_main.pyc` 直接按 code object 装载
（`__name__` 用 `qiyuan_legacy_main`，不会触发它自己的启动流程），
只借它的面板类，再由新入口 `src/main.py` 重新装配侧栏：

```
AI 助手 → 点小球 → 反应力测试 → 极域助手 → 嘉豪专区 → 磁盘清理 → 关于
```

## 界面（1.3.2 第二轮 UI 调整）

旧版页面在 1180×820 的窗口里互相压扁：AI 助手的两张卡片重叠、极域助手按钮被
上方的分组框盖住、磁盘清理底部按钮跑到窗口外。原因不是布局间距，而是
`QStackedWidget` 会把子页强行裁到视口尺寸 —— 页面最小高度比视口大时，Qt 不再
压缩布局，而是让子控件按最小尺寸摆放、直接溢出画布。

这一轮的改法：

- **每个页面套一层 `QScrollArea`**（`main.py` 的 `_wrap_page`），页面保住自己的
  最小高度，放不下时出滚动条，而不是把控件画到窗口外面。
- **`_tune_page`**：`QFormLayout` 改成 `FieldsStayAtSizeHint`（数字框不再横跨
  700px），`QLineEdit` / `QComboBox` 上限 360px，`QSpinBox` 上限 220px。
- **`_fit_pages` / `_verify_pages`**：布局稳定后按当前页的真实内容高度反算，
  依次压缩多行文本框最小高度 → 页内滚动区最小高度 → 页面上下边距；实在压不
  下去才撑高页面出滚动条。只处理当前页（非当前页在 QStackedWidget 里不参与布
  局，量到的视口高是假的）。
- **标题去重**：内容区抬头固定显示「工作区」，页名只出现在侧栏高亮和页内大标题
  里；抬头标签的 objectName 改成 `headerTitle`，不再和旧页的 `contentTitle`
  （22px 大标题）抢同一套样式。
- **数字框箭头**：原生上下箭头会画在圆角输入框外面变成灰块，`up-button` /
  `down-button` 连同箭头一起隐藏，数值用键入或滚轮调整。
- 窗口默认 `1240×980`（加边框 1256×1019，仍在 1920×1040 工作区内），最小
  `1080×720`。

验证方式：`_work\capture_ui.ps1` 逐页截图（`_work\ui\*.png`），关键页面再用
`window.grab()` 直接取控件树渲染结果比对 —— 屏幕截图会带上窗口阴影和桌面
叠影，容易误判成「被裁掉」。

## 源码结构

```
src/
  main.py            新入口：装载 legacy_main.pyc / updater.pyc / jihao_panel.pyc，装配页面
  tool.py            主窗口外壳（SidebarTabs + ToolBox），不再含旧工具页
  launcher.py        点小球（已修复 paintEvent）
  jy_panel.py        极域助手（JiYuTrainer 释放/启动 + 状态 + 快捷操作 + 卸载密码）
  styles_gen.py      从旧包里抽取的 WORKSPACE_STYLE / APP_STYLE（自动生成，勿手改）
  legacy_main.pyc    旧入口（只取 AboutPanel / DiskCleanup* / APP_STYLE 等）
  updater.pyc        更新检查
  jihao_panel.pyc    嘉豪专区
  ai_panel.raw       AI 助手
  reaction_test.raw  反应力测试
  tool.raw           占位模块（无功能代码）
  favicon.ico        图标
  JiYuTrainer.exe    内置的 JiYuTrainer 1.7.6（4.71 MB，官方 Release 原样）
```

`.raw` 是裸 `marshal` 序列化的 code object（没有 pyc 头），用
`marshal.loads(open(path,'rb').read())` 就能 `exec`。

## 构建

```bat
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "柒悁工具箱" --icon "src\favicon.ico" ^
  --add-data "src\legacy_main.pyc;." --add-data "src\updater.pyc;." ^
  --add-data "src\jihao_panel.pyc;." --add-data "src\tool.raw;." ^
  --add-data "src\reaction_test.raw;." --add-data "src\ai_panel.raw;." ^
  --add-data "src\favicon.ico;." --add-data "src\JiYuTrainer.exe;." ^
  --hidden-import psutil --hidden-import requests --hidden-import urllib3 ^
  --hidden-import certifi --hidden-import idna --hidden-import charset_normalizer ^
  "src\main.py"
```

输出在 `dist\柒悁工具箱.exe`（onefile，单个可执行文件，约 48 MB）。

### 打包版特有的坑（已修，别踩回去）

旧模块是运行时 `exec` 的 code object，PyInstaller 的静态分析看不到它们内部的
`import`。第一版打包出来的 exe 就是因为漏了 stdlib `html`，在
`_load_panels` → `load_raw('ai_panel')` 处抛 `ModuleNotFoundError`；而 PyQt5 5.5+
对「槽函数里没人接的异常」直接 `qFatal`，于是整个进程被 Qt5Core.dll 里的
`__fastfail` 干掉（Windows 事件日志：`错误模块 Qt5Core.dll` / `0xc0000409`，
表现就是窗口开几秒后自己消失）。开发态因为 stdlib 齐全，永远不会暴露这个问题。

两道保险：

1. `src/main.py` 顶部显式 import 了 `ai_panel` / `legacy_main` / `updater` 需要的
   全部 stdlib（`html`、`socket`、`urllib.*`、`dataclasses`、`concurrent.futures`、
   `winreg` 等），注释里写明了原因，不要在清 import 时删掉。
2. `_load_panels` 改成逐页 `try/except`，异常写进
   `%LOCALAPPDATA%\QiYuanToolbox\error.log` 并继续装配下一个页面。
   **打包版出问题时先看这个文件**，不要靠猜。

## 开发期直接跑

```bat
set PYTHONPATH=src
python src\main.py
```

`src\` 目录里已经放好了 `.pyc / .raw / favicon.ico / JiYuTrainer.exe`，
`bundle_dir()` 在非打包状态下就是 `src\`，所以不需要额外准备。
