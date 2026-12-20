<p align="center">
  <img src="assets/icon.png" width="112" alt="iGPSPORT同步助手图标">
</p>

<h1 align="center">iGPSPORT同步助手</h1>

<p align="center">
  <strong>iGPSPORT ↔ Intervals.icu 双向同步助手</strong>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT 许可证" /></a>
  <img src="https://img.shields.io/badge/Android-arm64--v8a-3DDC84.svg" alt="Android arm64-v8a" />
  <img src="https://img.shields.io/badge/version-1.1.0-FF4D00.svg" alt="版本 1.1.0" />
</p>

> **非官方第三方工具**：本项目与 iGPSPORT、Intervals.icu 及其所属公司没有隶属、赞助或官方合作关系。产品名称和商标归各自权利人所有。

登录一次，点击一次，即可在 iGPSPORT 和 Intervals.icu 之间同步骑行活动与计划训练课程。项目使用 Python 和 [Flet](https://flet.dev) 构建，Android 端只保留完成同步需要的界面和设置。

## 界面预览

以下截图由本地 Flet Web 手机视口使用模拟数据生成，用于展示界面布局和浅色/深色主题；**不是 Android 真机截图**。真机安装与运行验证状态以仓库交付说明为准。

| 浅色 · 同步页 | 深色 · 同步页 |
| --- | --- |
| ![浅色同步页](docs/screenshots/sync-light.png) | ![深色同步页](docs/screenshots/sync-dark.png) |

| 浅色 · 设置页 | 深色 · 设置页 |
| --- | --- |
| ![浅色设置页](docs/screenshots/settings-light.png) | ![深色设置页](docs/screenshots/settings-dark.png) |

## 图标

![图标预览：不同遮罩、Adaptive 安全区、单色层和多尺寸](docs/screenshots/icon-preview.png)

图标使用可编辑的矢量源 `assets/icon.svg`：橙红 `#FF4D00` 背景和白色两条方向相反的循环箭头，采用斜向构图。Android 端同时提供各密度启动图标、Adaptive Icon 前景/背景、圆形/圆角方形/方形遮罩适配，以及 Android 13+ 单色层。前景实测最大直径约 65dp，位于 66dp 自适应安全区内。

## 功能

- **一键双向同步**：先同步 iGPSPORT 活动到 Intervals.icu，再推送 Intervals.icu 计划训练课程到 iGPSPORT。
- **单项操作**：也可以只同步骑行活动，或只推送训练课程。
- **不重复上传**：自动检测 Intervals.icu 上已有的活动，并保留活动关联与训练课程映射。
- **安全保存凭据**：账号、密码和 API Key 保存在系统安全凭据库中，不写入配置文件或日志。
- **实时进度与结果**：显示当前同步阶段、成功/失败/跳过数量、最近同步时间，并保留真实错误信息。
- **固定高度同步日志**：
  - 日志区域固定高度，界面只渲染最近 200 条；
  - 新日志按时间顺序追加，内部滚动条自动跟随到底部；
  - 向上滚动查看较早日志时自动跟随会暂停，回到底部后恢复；
  - 完整会话历史保存在独立后台日志存储中，限制的只是界面展示数量；
  - 支持手动收起/展开，展开后高度仍然固定；
  - 进度条位于固定高度区域，同步开始/结束不会推动页面布局。
- **最终主界面层级**：应用标题 → iGPSPORT / Intervals.icu 连接状态 → 同步日志 → 同步结果统计 → 橙色“一键双向同步”主按钮 → 两个单项按钮 → 固定底部 Dock。
- **固定底部 Dock**：同步/设置两个入口固定在安全区域底部，不随主页面滚动，适配手势导航。
- **浅色/深色主题**：自动跟随 Android 系统，切换时立即更新。
- **Android 极简设置页**：iGPSPORT 账号/密码/区服、Intervals.icu API Key、活动同步数量、训练课程同步时间范围、测试连接和保存设置。
- **独立 Android 包名**：`app.intervalssync.igpsport`，可与旧包 `com.lihui2110.intervalssync` 共存。
- **命令行工具**：源码中仍保留无界面的活动同步、训练课程推送和凭据检查命令。

> 训练课程上传到 iGPSPORT 云端后，还需要打开 **iGPSPORT 手机 App** 同步到码表。本应用不会直接写入码表。

## 下载与安装

1. 在 [Releases](https://github.com/lihui2110/igpsport-Intervalssync/releases) 下载 APK 和对应的 `.sha256` 文件，或者从 GitHub Actions 的 **Android Build and Release** 工作流下载手动构建的 Artifact。
2. 将 APK 和 `.sha256` 放在同一目录，校验文件：

```bash
sha256sum -c igpsport-Intervalssync-1.1.0-arm64.apk.sha256
```

3. 在 Android 手机上打开 APK，按系统提示允许“安装未知应用”。
4. 首次启动后进入“设置”，填写：
   - iGPSPORT 账号、密码和区服；
   - Intervals.icu API Key：登录 Intervals.icu，在“设置 → Developer”中获取。
5. 点击“测试连接”确认配置，再点击“保存设置”。
6. 回到“同步”页，点击“一键双向同步”。

当前版本：`1.1.0`

- 应用显示名称：`iGPSPORT同步助手`
- Android 包名：`app.intervalssync.igpsport`
- 发布 APK：`igpsport-Intervalssync-1.1.0-arm64.apk`
- 构建产物 APK 文件名：`iGPSPORT同步助手.apk`

> **关于旧包和升级**：新包名会作为独立应用安装，不会覆盖旧包，也不会删除旧应用数据；新应用需要重新填写账号、密码和 API Key。请先确认旧应用和本机数据仍然可用，再安装新应用。本应用不会清除旧应用数据。

> **关于签名**：Release 页面会明确写出本次是稳定签名还是调试签名。若显示为调试签名，该 APK 适合验证功能，但不要把它当作可长期升级的正式签名版本。配置稳定签名的方法见 [docs/SIGNING.md](docs/SIGNING.md)。

## 同步顺序与界面结构

一键双向同步固定按以下顺序执行：

1. **iGPSPORT → Intervals.icu**：同步骑行活动；
2. **Intervals.icu → iGPSPORT**：推送计划训练课程。

主界面从上到下依次为：

1. 应用标题；
2. iGPSPORT / Intervals.icu 连接状态；
3. 固定高度同步日志；
4. 同步结果统计；
5. 橙色“一键双向同步”主按钮；
6. “仅同步骑行活动”和“仅推送训练课程”两个单项按钮；
7. 固定底部 Dock（同步/设置）。

同步期间按钮会禁用并防止重复点击；阶段异常会停止后续阶段，并保留已经完成的统计和错误信息。

## 日志行为与限制

- 界面固定显示最近 200 条日志，超过 200 条时移除最旧的界面行；后台会话历史不会因为界面截断而丢失。
- 日志固定高度、固定内部滚动区域；新增日志只会在日志框内滚动，不会让日志框或整个页面越来越高。
- 日志按时间顺序排列，新日志进入时自动滚到底部；用户手动向上滚动后可查看较早日志，回到日志末尾后恢复自动跟随。
- “清空日志”会同时清空界面和当前会话后台历史。
- 自动滚动由 Flet 0.86.1 的 `ListView.auto_scroll` 提供，并在页面更新时生效；不依赖外部脚本。

## 数据与隐私

- iGPSPORT 账号、密码和 Intervals.icu API Key 保存到系统安全凭据库；非敏感配置（区服、同步数量、时间范围、活动/训练课程映射）保存在本机配置文件中。
- 凭据不会写入日志，也不会发送到本项目自己的服务器。
- 应用只与 iGPSPORT 和 Intervals.icu 的服务通信，用于登录、拉取活动、上传活动和推送训练课程。
- 本项目没有广告、统计埋点、用户行为分析或第三方追踪。
- 日志是当前会话的内存数据，不随应用重启持久化；界面截断不影响后台会话历史，但关闭应用后会话历史会丢失。

## 常见问题

**这是官方 App 吗？**  
不是。这是非官方第三方工具，与 iGPSPORT、Intervals.icu 无隶属或官方合作关系。

**为什么安装后需要重新填写账号？**  
新包名 `app.intervalssync.igpsport` 是独立应用，不会读取旧包 `com.lihui2110.intervalssync` 的应用数据。

**点了一键同步，为什么码表上还没有训练课程？**  
训练课程先上传到 iGPSPORT 云端，还需要打开 iGPSPORT 手机 App 同步到码表。本应用不会直接连接或写入码表。

**Intervals.icu API Key 在哪里获取？**  
登录 Intervals.icu，在“设置 → Developer”中获取；不要把 API Key 发到 Issue 或公共聊天中。

**日志会不会因为同步内容太多把页面撑高？**  
不会。日志列表高度固定为 190dp，界面最多渲染 200 条；完整历史保存在后台会话存储中，自动滚到底部的行为只在日志框内部发生。

**向上滚动后为什么不再自动跟随？**  
Flet 0.86.1 的自动滚动在用户滚离末尾时会暂停，滚回末尾后恢复；这样用户可以在同步进行中回看较早的日志。

**是否提供 iOS、Windows、macOS 安装包？**  
本次发布以 Android ARM64 APK 为主，不提供 iOS/Windows/macOS 的自动发布包，也不提供 AAB。源码仍可在其他 Flet 支持的平台上运行。

**Android 版本有什么要求？**  
此次发布只包含 `arm64-v8a` 原生库，适用于 64 位 ARM Android 设备；不支持 32 位 ARM、x86 或 x86_64 设备。

**签名换了怎么办？**  
如果启用了稳定签名，后续必须使用同一份 keystore；更换密钥后 Android 会拒绝覆盖安装，需要先卸载旧版本（应用内配置会丢失）。调试签名和稳定签名之间切换时也一样。

## Android 构建与发布

独立工作流：[`.github/workflows/android-build-release.yml`](.github/workflows/android-build-release.yml)

- **手动触发**：`workflow_dispatch`，只构建、验证并上传 Artifact，不创建 Release；
- **推送到 main**：运行离线测试并构建验证 APK；
- **推送 `v*` 标签**：运行完整离线测试 → 构建 APK → 验证包名、版本、应用名、图标资源、ABI、APK 内部文件和权限 → 生成 SHA256 → 准备 Release → 上传 APK 与校验文件 → 发布 GitHub Release；
- **测试失败不会发布**：Release job 依赖构建 job，测试失败时不会创建 Release；
- **标签与版本必须一致**：例如 `pyproject.toml` 版本为 `1.1.0` 时只接受 `v1.1.0` 标签；
- **已发布 Release 保护**：如果同一标签已经发布过 Release，工作流会拒绝覆盖既有资产；
- **可恢复的草稿流程**：先创建草稿，上传 APK 与 SHA256 后再正式发布；上传失败时不会留下未完成的正式 Release。

构建和校验使用：

- Flet `0.86.1`、Flet Build Action v1、Flutter/Android 构建链；
- Python 3.13；
- `.github/flet-build-template-legacy-0861` 模板；
- ARM64 `arm64-v8a`、Legacy Packaging（原生库压缩）；
- `.github/scripts/apk_probe.py` 检查 ABI、`.so` 压缩方式以及不包含 `.venv/.git/.github/tests/docs`；
- `aapt` 检查包名、`versionName`、应用显示名、图标资源和禁用存储权限。

签名 Secrets 为 `KEYSTORE_BASE64`、`KEYSTORE_PASSWORD`、`KEY_ALIAS`、`KEY_PASSWORD`，详见 [docs/SIGNING.md](docs/SIGNING.md)。首次迁移构建时如果尚未配置这些 Secrets，Release 会如实在“构建信息”中标明调试签名，不会把它冒充为稳定签名。

## 从源码运行

需要先安装 [uv](https://docs.astral.sh/uv/) 和 Python 3.13。

```bash
uv sync
uv run intervalssync-gui
```

命令行凭据写在 `.env` 中，格式参考 [`.env.example`](.env.example)。图形界面不使用 `.env`，而是在设置页填写，由系统安全凭据库保存。

```bash
uv run intervalssync --version
uv run intervalssync check --env-file .env
uv run intervalssync sync --env-file .env --json
uv run intervalssync upload-workouts --env-file .env --json
```

命令行工具详见 [docs/AGENT.md](docs/AGENT.md)。

## 项目结构

```text
src/intervalssync/
  cli/                # 无界面命令行
  gui/                # Flet 图形界面
    app.py            # 标题、页面路由、固定底部 Dock
    sync_view.py      # 主同步页
    sync_log.py       # 后台会话日志存储
    settings_view.py  # 设置页
    sync_tasks.py     # 同步阶段控制器
    theme.py          # 浅色/深色主题
  igpsport/           # iGPSPORT 活动与训练课程
  intervals_icu.py    # Intervals.icu API
tests/                # 离线测试
docs/                 # 说明、截图、Release Notes、签名说明
assets/icon.svg       # 图标矢量源
```

## 测试与质量检查

```bash
uv run pytest -q
```

测试离线运行，不访问网络。覆盖同步顺序、防重复、成功/失败/跳过统计、配置兼容、设置页、主题、固定 Dock、日志固定高度/自动滚动/200 条展示上限/后台历史保留、图标资源与构建身份检查。

## 许可证与归属

本项目采用 [MIT License](LICENSE)。原项目版权声明保留如下：

```text
MIT License

Copyright (c) 2026 Jorge Silva
```

本项目基于 [jorge-huxley/intervalssync](https://github.com/jorge-huxley/intervalssync) 的研究与实现继续开发，并参考了以下项目：

- [kamikadzem22/igpsport-unoffical-api](https://github.com/kamikadzem22/igpsport-unoffical-api)
- [simple4wan/ride-sync](https://github.com/simple4wan/ride-sync)

更完整的归属和第三方依赖说明见 [NOTICE](NOTICE)。本项目与 iGPSPORT、Intervals.icu 及上述项目均无隶属或官方合作关系。
