# INKing Studio

和 AI 对话剪片的 Windows 软件：Agent 剪，你在软件里边看边指挥。圈出画面、指定片段、随时暂停，把改动要求准确交给 AI，不用等成片出来再返工。

装好后把首页的接入提示词发给你的 AI 助手就能接入。AI 助手需要能在本机运行命令，比如 Cindy、Claude Code、Codex、Cursor。

Agent 每改一步，你在「剪辑」页看到这一步的预览，可以点中要改的片段、在画面上画框和箭头、选出一段时间，写清怎么改、哪些不要动，直接发给它。已经做好的成片也能导入进来逐帧审片，导出带图的修改单。软件免费，按 GPL-3.0 开源，不用登录，也不联网，对原片只读不改。

![剪辑页：选中画中画，画个箭头，写清怎么改、哪些不要动](docs/images/cut.jpg)

## 下载和安装

到 [Releases](https://github.com/INKingStudio/INKing-Studio/releases/latest) 下载最新的安装包，双击运行，选好位置就能装。支持 64 位的 Windows 10 和 Windows 11，需要 Chrome 或 Edge。安装包没有数字签名，Windows 会提示发布者未知。

用法见[使用说明](docs/使用说明.md)，软件里的「设置 → 使用说明」是同一份。

## 文档

- [使用说明](docs/使用说明.md)：给使用者看，随安装包一起分发。
- [接入示例](docs/接入示例.md)：`studio.json` 清单的格式，随安装包一起分发。
- [Agent 剪辑指南](docs/Agent剪辑指南.md)：给 Agent 读的剪辑规则，包括工程格式、剪辑命令和转场，随安装包一起分发。
- [交接说明](交接说明.md)：给开发者看，包括目录结构、功能和文件的对应关系、测试命令、已知问题。
- [朋友试用卡](docs/朋友试用卡.md)：请人试用时发的一页说明。

## 从源码打包

需要 64 位 Windows、Python 3.12 到 3.14，以及系统自带的 .NET Framework 4 编译器。打包只用 Python 标准库，不用装别的包。

```powershell
python -I -B -X utf8 packaging/runtime.py    # 下载固定版本的依赖并核对 SHA-256，只需运行一次
python -I -B -X utf8 packaging/release.py    # 静态检查，通过后在 dist/ 生成安装包
```

不能联网时，把准备好的 `runtime`、`tools`、`notices` 三个目录放进 `build/deps`，直接运行第二条。自己反复试装时加 `--local`，打出来的包文件名带 `-local`，可以盖掉同号的已装版本，不要拿去发布。从源码直接运行的方法见[交接说明第三节](交接说明.md#三如何从源码运行测试与制作安装包)。

## 开发约定

**版本号**

- 只写在 `app/VERSION`。服务端、界面、安装包文件名、exe 属性和测试都从这里读，其他代码和文档不要再写具体版本号。
- 从 1.0.1 重新开始，格式为 `x.y.z`，测试版可以写成 `x.y.z-beta.N`。更早的编号不再使用。
- 每次更新推送只加最小的一位，例如 1.0.3 之后是 1.0.4，`-beta.1` 之后是 `-beta.2`。前两位只在项目负责人明确要求时才改。安装器会拒绝用较低的版本，或号码相同但内容不同的包覆盖安装。

**命名**

- 产品名、程序文件夹和快捷方式都叫 INKing Studio，大小写固定，不加「社区版」「Community」。资料放在程序文件夹里的「资料」。1.0.3 及以前资料在 `%LOCALAPPDATA%`（1.0.2 及以前叫 INK Studio），新版装好后由 `packaging/Installer.cs` 的 `Adopt()` 搬进来；还装着旧名字版本时由 `FormerInstall()` 拦下。
- 环境变量以 `INK_` 开头：`INK_INSTALL` 指定程序目录，`INK_HOME` 指定资料目录（不设时用程序目录里的「资料」），`INK_TEST_*` 只在测试构建里有效。`INK_TEST=1` 由界面测试设置，服务端这时不打开资源管理器，只返回文件夹的位置。旧的 `INK4_*` 已经不认，照旧设置会写进正式资料库。
- 文件、接口、数据表、数据字段和样式类名都按功能起名，不用 `v3`、`v31` 这类代号。同一块功能前后端同名，例如 `app/delivery.py`、`/api/delivery/`、`app/web/delivery.js`。各模块对照见[交接说明第二节](交接说明.md#二目录结构)。
- 换行符由 `.gitattributes` 统一为 CRLF，编辑器不要自行改动。

**通用与特化**

- 默认界面只放通用功能。只服务某一类制作的功能做成特化功能，默认关闭，在 `app/web/features.js` 登记，做法见该文件开头的说明。
- 代码、文案和示例里不放个人作品、个人路径或某个人自己的工作习惯。

**文件与打包**

- 依赖、安装包和媒体工具不提交：`build/`、`dist/`、`tools/` 已在 `.gitignore` 里。FFmpeg 由 `packaging/runtime.py` 下载。
- `app/` 里增减或改名文件时，同步更新 `tests/audit_package.py` 的 `APP_FILES`，否则打包会被拦下。
- 换第三方组件的版本时，改 `packaging/runtime.py` 里的地址、校验值和许可说明，再把静态检查输出的新指纹填进 `tests/audit_package.py` 的 `PIN_COMPONENTS`。换 FFmpeg 时，源码地址也要换成对应版本。
- 安装时写到程序文件夹以外的东西（快捷方式、应用列表记录等），卸载时都要清掉，并在 `packaging/test_setup.py` 里加检查。程序文件夹里的「资料」默认留着，只有用户在卸载窗口取消勾选「保留我的资料」才删。
- GitHub Releases 的说明只写文字，不放截图。截图只在本文件开头放一份。

**改完要跑的检查**

| 改了什么 | 要跑的检查 |
| --- | --- |
| 任何会进安装包的内容 | `packaging/release.py`，含静态检查 |
| 安装、升级、卸载 | `packaging/test_setup.py` 和 `tests/install_real.py` |
| 界面或接口 | `tests/workflow.cjs`、`tests/timeline.cjs`、`tests/notes.cjs` 和 `tests/panes.cjs` |
| 启动、退出、Agent 怎么连 | `tests/exit.cjs` |

推送到 `main` 或提交 PR 后，GitHub Actions 会从空目录下载依赖、打包，再把上面几项全跑一遍，结果在仓库的 Actions 页面。

## 反馈

到 [Issues](https://github.com/INKingStudio/INKing-Studio/issues) 提。也可以在软件的「设置」里点「提建议」，写好后发给你接入的 Agent，由它代你提。使用建议请说明场景、希望怎么改、想保留什么。故障请附版本、操作步骤，以及预期和实际的区别。Issues 是公开的，不要放密钥、原片、本机路径或账号。安全问题请到仓库的 Security 页面点「Report a vulnerability」私下提交。

想改代码可以直接提 PR，请先看上面的开发约定。提交的内容按 GPL-3.0 和 [NOTICE.md](NOTICE.md) 里的附加条款授权。

## 许可

INKing Studio 按 [GPL-3.0](LICENSE)（仅第 3 版）开源，另附三条附加条款，见 [NOTICE.md](NOTICE.md)：修改版要在界面上保留「基于 INKing Studio」和项目链接，写明改过，并换用自己的名字和图标。安装包里的第三方组件各有许可，其中 FFmpeg 是 GPL v3，清单和 FFmpeg 源码地址由 `packaging/runtime.py` 写进 `notices/THIRD-PARTY.md`，在软件的「设置」里也能看到。
