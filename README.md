# 命运轮盘 · 安卓版（斗罗大陆）

把桌面版「命运轮盘」（斗罗大陆穿越命运模拟器）做成安卓 App，手机上也能转轮盘。
界面用 **Kivy** 重写（适配手机竖屏），命运逻辑**零改动复用**桌面版的 `fate.py / data.py / character.py`。
转盘渲染复用 `wheel_render.py`（纯 PIL 确定性渲染，和桌面版一模一样）。

> 作者视角：唐家三少（张威）。本目录代码即「命运轮盘」手机版。

---

## 目录里有什么

```
android/
├── main.py            # Kivy 主程序（界面层，手机竖屏布局）
├── wheel_render.py    # 转盘 PIL 渲染（与界面无关，桌面/安卓共用）
├── fate.py            # 命运逻辑引擎（直接复用桌面版，未改动）
├── data.py            # 斗罗大陆数据表（势力/时间线/剧情等）
├── character.py       # 角色/魂环渲染辅助
├── buildozer.spec     # 安卓打包配置
├── .github/workflows/build.yml   # GitHub 云端自动打包 apk
└── README.md          # 本文件
```

---

## 手机上怎么用（给非程序员 Lisa）

你不用装任何编程环境。流程是：**把代码传到 GitHub → 让 GitHub 免费帮你打出 apk → 手机下载安装**。
（本机 Windows 没有 Linux 环境，安卓 apk 必须在 Linux 下打包，所以用 GitHub 云端构建最省事。）

### 第一步：注册 GitHub（已有请跳过）
1. 打开 https://github.com ，点右上角 **Sign up**，用邮箱注册一个免费账号。
2. 登录后，点右上角 **+ → New repository**。
3. 仓库名填 `fate-wheel-android`，**Public**（公开，免费），其他默认，点 **Create repository**。

### 第二步：把 android 目录传上去
最简单的方式（不用学 git 命令）：
1. 在新建的仓库页面，点 **"uploading an existing file"**（或把文件拖进网页）。
2. 把本目录 `android/` 下的**全部文件和子文件夹**（`main.py`、`wheel_render.py`、`fate.py`、`data.py`、`character.py`、`buildozer.spec`、`.github/` 文件夹）拖进去。
3. 拉到底点 **Commit changes**（提交）。

> 更专业的做法是用 git，但拖文件最简单，效果一样。

### 第三步：一键打包 apk
1. 仓库页面顶部点 **Actions** 标签。
2. 左边选 **Build Android APK** 这个工作流，右边点 **Run workflow → Run**。
3. 等 10~25 分钟（首次慢，会显示黄点→绿勾）。
4. 点进那条绿色记录，最底部 **Artifacts** 里下载 `fate_wheel-apk`（里面是 `命运轮盘-1.0-arm64-v8a_armeabi-v7a-debug.apk`）。

### 第四步：手机安装
1. 把 apk 传到安卓手机（微信文件传输/数据线/U盘都行）。
2. 手机打开它，会提示「未知来源」——点**设置 → 允许安装**，继续。
3. 装好桌面就有「命运轮盘」图标，点开即玩。

> iPhone 装不了 apk（苹果要另一种打包且需 Mac + 付费开发者）。安卓手机（华为/小米/OPPO/三星等）都能装。

---

## 本机调试（可选，程序员向）

```bash
# 用隔离 python 环境跑（避免污染系统）
python -m venv venv
venv\Scripts\python -m pip install kivy pillow
venv\Scripts\python main.py        # 电脑上直接看界面（窗口版）
```

---

## 常见问题

**Q：手机上中文显示成方块？**
Kivy 2.2.1 一般能正常渲染中文（用系统字体）。若个别机型方块，把任意中文字体
（如 Windows 的 `C:\Windows\Fonts\msyh.ttc`，或开源的 `NotoSansCJK-Regular.ttc`）
复制到本目录，重命名成 `msyh.ttc` 或 `NotoSansCJK-Regular.ttc` 再打包即可
（`wheel_render.py` 会优先用同目录字体）。

**Q：想改命运逻辑（比如新增剧情选项）？**
直接改 `data.py`（数据表）或 `fate.py`（引擎），和桌面版完全一样——改完重新走第三步打包。

**Q：为什么不直接在电脑上打包？**
安卓 apk 必须在 Linux 环境编译（Windows 原生不支持）。本机没装 WSL/Linux，
所以用 GitHub 云端（免费的 Ubuntu 机器）打包最省事。

**Q：打包要花钱吗？**
GitHub 公共仓库 + Actions 免费额度足够个人用，apk 下载免费。

---

—— 唐家三少 题
