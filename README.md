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
  <img src="https://img.shields.io/badge/version-1.2.0-FF4D00.svg" alt="版本 1.2.0" />
</p>

> **非官方第三方工具**：本项目与 iGPSPORT、Intervals.icu、行者（XOSS）及其所属公司没有隶属、赞助或官方合作关系。产品名称和商标归各自权利人所有。

登录一次，点击一次，即可在 iGPSPORT、行者（XOSS）和 Intervals.icu 之间同步骑行活动与计划训练课程。项目使用 Python 和 [Flet](https://flet.dev) 构建，Android 端只保留完成同步需要的界面和设置。

## 版本与发布状态（重要）

- 代码版本：`1.2.0`
- Android 包名：`app.intervalssync.igpsport`（保持不变）
- Android versionName：`1.2.0`
- Android versionCode：`10200`（确定性计算：`major*10000 + minor*100 + patch`）
- 计划发布 APK：`igpsport-Intervalssync-1.2.0-arm64.apk`

**v1.2.0 正式 Release 目前暂停发布。** 原因是本机与 GitHub 上都没有找到当前已安装应用对应的原始 Keystore、原始证书指纹和签名 Secrets。没有这些材料就无法保证覆盖安装后保留 iGPSPORT 账号/密码、Intervals.icu API Key、同步历史和设置。

在提供以下材料前，工作流不会允许 `v*` 标签发布正式版：

- 原始 Keystore（`KEYSTORE_BASE64`）及其 `KEYSTORE_PASSWORD`、`KEY_ALIAS`、`KEY_PASSWORD`；
- 原始签名证书的 SHA-256（`RELEASE_CERT_SHA256`）；
- 当前手机已安装 APK 的版本信息和签名证书，用于确认 versionCode 与证书一致。

找不到原始 Keystore 时，本项目**不会**用 debug 证书或新生成的密钥冒充正式升级包，也不会要求用户卸载现有应用。手动/main 构建只能生成明确标注为 **debug 测试** 的 Artifact，不能创建 Release。

## 界面预览

以下截图由本地 Flet Web 手机视口使用模拟数据生成，用于展示界面布局和浅色/深色主题；**不是 Android 真机截图**。真机安装与运行验证状态以仓库交付说明为准。

| 浅色 · 同步页 | 深色 · 同步页 |
| --- | --- |
| ![浅色同步页](docs/screenshots/sync-light.png) | ![深色同步页](docs/screenshots/sync-dark.png) |

| 浅色 · 设置页 | 深色 · 设置页 |
| --- | --- |
| ![浅色设置页](docs/screenshots/settings-light.png) | ![深色设置页](docs/screenshots/settings-dark.png) |

小屏验证（360×640 手机视口，Flet Web，非 Android 真机）：上方内容可滚动，三个同步按钮和底部 Dock 始终完整可见。

![360×640 小屏主界面](docs/screenshots/sync-small.png)

## 图标

![图标预览：不同遮罩、Adaptive 安全区、单色层和多尺寸](docs/screenshots/icon-preview.png)

图标使用可编辑的矢量源 `assets/icon.svg`：橙红 `#FF4D00` 背景和白色两条方向相反的循环箭头，采用斜向构图。Android 端同时提供各密度启动图标、Adaptive Icon 前景/背景、圆形/圆角方形/方形遮罩适配，以及 Android 13+ 单色层。前景实测最大直径约 65dp，位于 66dp 自适应安全区内。

## 功能

- **固定三区主界面**：
  - 上方可滚动内容：标题、平台连接状态、同步日志、同步结果摘要；
  - 中间固定操作区：三个同步按钮始终可见，不随内容滚走；
  - 底部固定 Dock：同步/设置入口固定在安全区域底部。
- **紧凑平台状态**：iGPSPORT、Intervals.icu、行者三项状态并排显示，点击可进入设置。
- **紧凑同步结果**：成功/失败/跳过三个统计值同排显示，最近同步时间单独一行；训练课程上传成功时显示一行提示；有失败时显示错误摘要，详细信息看同步日志。
- **一键同步**：按已授权平台依次同步 iGPSPORT 活动、行者活动，再推送 Intervals.icu 计划训练课程到 iGPSPORT；某个平台失败不会中断其他平台。
- **两个单项操作**：只同步 iGPSPORT 骑行活动，或只推送训练课程。
- **行者（XOSS）官方 OAuth**：
  - 使用行者官方 MCP OAuth 公共客户端流程：动态客户端注册、PKCE S256、loopback 回调；
  - **不保存行者账号密码**，**不在 APK 中硬编码 Client Secret**；
  - access/refresh token 保存到系统安全凭据库，支持自动刷新和解除授权；
  - 通过官方 MCP 读取活动列表、详情和轨迹点；优先使用官方返回的原始 FIT/TCX/GPX 文件，没有原始文件时只用官方轨迹点生成 TCX；
  - 官方 MCP 当前不提供功率 / VO₂max / 训练负荷；缺失值不会写成 0，没有可用轨迹点的活动会跳过，不会造数据。
- **统一去重**：行者活动使用原始活动 ID / `external_id`，并额外按同日活动时间窗与 Intervals.icu 现有活动比较；iGPSPORT 活动先同步，行者再同步，避免同一骑行重复上传。
- **不重复上传**：保留 iGPSPORT 活动关联与训练课程映射；原有 iGPSPORT 和 Intervals.icu 同步功能、账号配置、API Key、去重逻辑保留。
- **安全保存凭据**：iGPSPORT 账号/密码、Intervals.icu API Key 和行者 OAuth token 保存在系统安全凭据库中，不写入配置文件或日志。
- **固定高度同步日志**：日志区域固定高度，界面只渲染最近 200 条；最新日志固定在底部；支持收起/展开；完整会话历史保存在独立后台日志存储中。
- **浅色/深色主题**：自动跟随 Android 系统，切换时立即更新。
- **Android 极简设置页**：iGPSPORT 账号/密码/区服、Intervals.icu API Key、活动同步数量、训练课程同步时间范围、测试连接、保存设置，以及行者 OAuth 连接/解除授权。
- **独立 Android 包名**：`app.intervalssync.igpsport`，与旧包 `com.lihui2110.intervalssync` 是不同应用；当前应用自己的升级必须保持同一包名和同一签名证书。
- **命令行工具**：源码中仍保留无界面的活动同步、训练课程推送和凭据检查命令。

> 训练课程上传到 iGPSPORT 云端后，还需要打开 **iGPSPORT 手机 App** 同步到码表。本应用不会直接写入码表。

## 下载与安装

当前可下载的正式 Release 是 `v1.1.0`（调试签名，仅用于验证）。`v1.2.0` 的正式 APK 将在原始签名材料补齐后发布。

1. 在 [Releases](https://github.com/lihui2110/igpsport-Intervalssync/releases) 查看已发布版本；`v1.2.0` 尚未发布时不要使用自动生成的 debug Artifact 覆盖现有应用。
2. 校验文件（以计划发布的 v1.2.0 文件名为例）：

```bash
sha256sum -c igpsport-Intervalssync-1.2.0-arm64.apk.sha256
```

3. 在 Android 手机上打开 APK，按系统提示允许“安装未知应用”。
4. 首次启动后进入“设置”，填写：
   - iGPSPORT 账号、密码和区服；
   - Intervals.icu API Key：登录 Intervals.icu，在“设置 → Developer”中获取；
   - 可选：在“行者 XOSS”卡片中连接行者账号。
5. 点击“测试连接”确认配置，再点击“保存设置”。
6. 回到“同步”页，点击“一键双向同步”。

- 应用显示名称：`iGPSPORT同步助手`
- Android 包名：`app.intervalssync.igpsport`
- 构建产物 APK 文件名：`iGPSPORT同步助手.apk`
- 计划发布 APK：`igpsport-Intervalssync-1.2.0-arm64.apk`

> **关于升级**：v1.2.0 是现有 `app.intervalssync.igpsport` 应用的无损升级，不会更改包名，也不会清空账号、API Key、同步历史或设置。Android 只有在签名证书一致时才允许覆盖安装。如果当前安装的是旧预览版（debug 签名），必须使用**同一份**旧调试密钥签名；不能使用新生成的 debug 密钥。找不到原密钥时必须暂停正式发布。

> **关于签名**：正式 Release 必须使用稳定签名，并在工作流中校验 `RELEASE_CERT_SHA256`。手动/main 构建如果没有签名 Secrets，只能生成明确标注的 debug 测试 Artifact，不能创建 Release。详见 [docs/SIGNING.md](docs/SIGNING.md)。

## 同步顺序与界面结构

一键双向同步固定按以下顺序执行：

1. **iGPSPORT → Intervals.icu**（如果已配置 iGPSPORT）：同步骑行活动；
2. **行者 → Intervals.icu**（如果已连接行者）：读取行者活动、去重并上传；
3. **Intervals.icu → iGPSPORT**（如果已配置 iGPSPORT，且 iGPSPORT 活动阶段没有失败）：推送计划训练课程。

主界面从上到下依次为：

1. 上方可滚动内容：应用标题、平台连接状态、固定高度同步日志、紧凑同步结果；
2. 中间固定操作区：橙色“一键双向同步”主按钮、两个中文单项按钮“仅同步骑行活动”“仅推送训练课程”；
3. 底部固定 Dock（同步/设置）。

同步期间按钮会禁用并防止重复点击；iGPSPORT 活动阶段失败会跳过训练课程推送，但不会阻止行者阶段继续运行。行者阶段失败也不会阻止 iGPSPORT 活动和训练课程推送。

## 日志行为与限制

- 界面固定显示最近 200 条日志，超过 200 条时移除最旧的界面行；后台会话历史不会因为界面截断而丢失。
- 日志固定高度、固定内部滚动区域；新增日志只会在日志框内滚动，不会让日志框或整个页面越来越高。
- 日志按时间顺序显示，最新日志固定在日志框底部；用户手动向上滚动后可查看较早日志，回到底部后继续看到最新日志。
- “清空日志”会同时清空界面和当前会话后台历史。
- 日志列表采用 reversed 列表 + 新日志插入头部，避免页面内容较短时 Flet `auto_scroll` 不跟随的问题；不依赖外部脚本。

## 数据与隐私

- iGPSPORT 账号、密码、Intervals.icu API Key 和行者 OAuth access/refresh token 保存到系统安全凭据库；非敏感配置（区服、同步数量、时间范围、活动/训练课程映射）保存在本机配置文件中。
- 行者 OAuth 使用动态客户端注册、PKCE 和 loopback 回调；**不保存行者账号密码，不硬编码 Client Secret**。
- 凭据不会写入日志，也不会发送到本项目自己的服务器。
- 应用只与 iGPSPORT、行者官方 MCP/OAuth 和 Intervals.icu 的服务通信，用于登录、拉取活动、上传活动和推送训练课程。
- 本项目没有广告、统计埋点、用户行为分析或第三方追踪。
- 日志是当前会话的内存数据，不随应用重启持久化；界面截断不影响后台会话历史，但关闭应用后会话历史会丢失。

## 行者（XOSS）接入说明

- 官方文档：<https://developer.imxingzhe.com/docs/mcp/mcp-user-guide/>
- 本机真实端点验证记录：[docs/XOSS_API_VERIFICATION.md](docs/XOSS_API_VERIFICATION.md)（已确认官方 MCP 401/OAuth 元数据/动态注册/授权页/token 端点；真实账号授权仍待完成）
- 使用官方 MCP 地址 `https://www.imxingzhe.com/mcp/v1/` 和官方 OAuth 元数据：
  - `https://www.imxingzhe.com/.well-known/oauth-protected-resource/mcp/v1/`
  - `https://www.imxingzhe.com/.well-known/oauth-authorization-server/mcp/oauth`
- 授权范围：`mcp:read`；不申请写入权限。授权时请在行者页面保留「运动记录 / 详情 / 轨迹」读取工具。
- 活动同步：读取最近活动列表、活动详情和轨迹点；优先使用官方返回的原始活动文件；没有原始文件时，仅用官方返回的轨迹点/传感器字段生成 TCX。
- 缺失字段保持缺失，不写成 0；官方 MCP 当前不提供功率 / VO₂max / 训练负荷。
- 解除授权会调用官方撤销端点并删除本地 token；远程撤销失败时仍会删除本地 token，并提示用户在行者账号中检查。
- 官方 REST OAuth 的 `client_secret` 没有放入 APK；本应用采用官方 MCP OAuth 公共客户端流程。如果未来需要使用需要 Client Secret 的 REST 接口，必须另行提供安全的服务端凭据代理，不能把长期密钥打包进应用。
- **真实账号授权/真实活动同步仍待完成**：已实际探测官方 MCP 401、OAuth 元数据、动态注册、授权页和 token 端点，但尚未用用户行者账号完成登录授权和真实活动同步；详见 [docs/XOSS_API_VERIFICATION.md](docs/XOSS_API_VERIFICATION.md)。

## 顽鹿运动（迈金）调查结论

**没有找到可用于读取用户运动记录、轨迹或传感器数据的可靠官方开放 API / OAuth 接口。**

- 顽鹿官网“技术支持”页只提供骑行台、功率计、心率带等硬件的 FTMS 设备适配说明，没有账号 OAuth、活动列表、活动详情或 FIT 下载 API。
- 顽鹿官网“关于我们”只有品牌介绍和商务合作联系方式。
- 公开可搜索到的“顽鹿 API”项目均为第三方逆向/私有接口实现，依赖网页 Cookie、JWT 或原厂 MD5 签名，不是官方公开 API，也不是官方授权接口。
- 因此本次不接入顽鹿/迈金，不显示虚假的连接或同步成功状态，不增加手动 FIT 上传入口。

详细调查记录见 [docs/ONELAP_API_INVESTIGATION.md](docs/ONELAP_API_INVESTIGATION.md)。

## 常见问题

**这是官方 App 吗？**  
不是。这是非官方第三方工具，与 iGPSPORT、Intervals.icu、行者（XOSS）无隶属或官方合作关系。

**为什么安装后需要重新填写账号？**  
旧包 `com.lihui2110.intervalssync` 与当前包 `app.intervalssync.igpsport` 是独立应用，不会互相读取应用数据。当前应用自己的升级不会要求重新填写，前提是使用同一签名证书覆盖安装。

**点了一键同步，为什么码表上还没有训练课程？**  
训练课程先上传到 iGPSPORT 云端，还需要打开 iGPSPORT 手机 App 同步到码表。本应用不会直接连接或写入码表。

**Intervals.icu API Key 在哪里获取？**  
登录 Intervals.icu，在“设置 → Developer”中获取；不要把 API Key 发到 Issue 或公共聊天中。

**行者账号密码会被保存吗？**<br>
不会。行者授权在行者官方页面完成，应用只保存 OAuth token，不接触或保存行者账号密码，也不包含 Client Secret。

**行者为什么有的活动没有同步？**<br>
官方 MCP 没有返回可用轨迹点/传感器数据的活动会被跳过，而不是上传一个编造的活动；官方 MCP 当前不提供功率 / VO₂max / 训练负荷。需要完整 FIT 文件时，应以行者官方后续提供的接口为准。

**为什么日志自动滚动有时会失效？**<br>
本版本改用 reversed 列表并在头部插入新日志，最新日志固定在底部，避免页面内容较短时 Flet `auto_scroll` 不跟随。用户手动向上滚动仍可查看较早日志。

**是否提供 iOS、Windows、macOS 安装包？**  
本次发布以 Android ARM64 APK 为主，不提供 iOS/Windows/macOS 的自动发布包，也不提供 AAB。源码仍可在其他 Flet 支持的平台上运行。

**Android 版本有什么要求？**  
此次发布只包含 `arm64-v8a` 原生库，适用于 64 位 ARM Android 设备；不支持 32 位 ARM、x86 或 x86_64 设备。

**签名换了怎么办？**  
正式升级必须使用与当前已安装应用相同的签名证书。更换密钥后 Android 会拒绝覆盖安装，需要先卸载旧版本（应用内配置会丢失）。当前 v1.2.0 正式发布已因缺少原始 Keystore 暂停；请先提供原始密钥和证书指纹。

## Android 构建与发布

独立工作流：[`.github/workflows/android-build-release.yml`](.github/workflows/android-build-release.yml)

- **手动触发**：`workflow_dispatch`，只构建、验证并上传 Artifact；如果没有稳定签名 Secrets，产物是明确标注的 debug 测试包，不创建 Release；
- **推送到 main**：运行离线测试并构建验证 APK；同样只生成测试 Artifact，不创建 Release；
- **推送 `v*` 标签**：必须提供 `KEYSTORE_BASE64`、`KEYSTORE_PASSWORD`、`KEY_ALIAS`、`KEY_PASSWORD` 和 `RELEASE_CERT_SHA256`；缺少任一材料时构建 job 失败，不发布 Release；
- **发布前校验**：运行完整离线测试 → 构建 APK → 校验包名、`versionName`、`versionCode`、应用名、图标资源、ABI、APK 内部文件和权限 → 校验 APK 签名证书 SHA-256 与 `RELEASE_CERT_SHA256` 一致 → 生成 SHA256 → 准备 Release → 上传 APK 与校验文件 → 发布 GitHub Release；
- **标签与版本必须一致**：例如 `pyproject.toml` 版本为 `1.2.0` 时只接受 `v1.2.0` 标签；
- **已发布 Release 保护**：如果同一标签已经发布过 Release，工作流会拒绝覆盖既有资产；
- **可恢复的草稿流程**：先创建草稿，上传 APK 与 SHA256 后再正式发布；上传失败时不会留下未完成的正式 Release。

构建和校验使用：

- Flet `0.86.1`、Flet Build Action v1、Flutter/Android 构建链；
- Python 3.13；
- `.github/flet-build-template-legacy-0861` 模板；
- ARM64 `arm64-v8a`、Legacy Packaging（原生库压缩）；
- `.github/scripts/apk_probe.py` 检查 ABI、`.so` 压缩方式、内置字体资源以及不包含 `.venv/.git/.github/tests/docs`；
- `aapt` 检查包名、`versionName`、`versionCode`、应用显示名、图标资源和禁用存储权限；
- `apksigner` 检查签名证书 SHA-256 与 `RELEASE_CERT_SHA256`。

签名 Secrets 为 `KEYSTORE_BASE64`、`KEYSTORE_PASSWORD`、`KEY_ALIAS`、`KEY_PASSWORD` 和 `RELEASE_CERT_SHA256`，详见 [docs/SIGNING.md](docs/SIGNING.md)。当前原始 Keystore 和证书指纹缺失，因此 `v1.2.0` 正式 Release 暂停；不会用调试签名或新密钥冒充正式升级包。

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
    sync_view.py      # 主同步页（滚动内容 + 固定操作区）
    sync_log.py       # 后台会话日志存储
    settings_view.py  # 设置页（含行者 OAuth 卡片）
    xoss_auth.py      # 行者 OAuth loopback 流程和 token 安全存储
    sync_tasks.py     # 多平台同步阶段控制器
    theme.py          # 浅色/深色主题与内置字体
  igpsport/           # iGPSPORT 活动与训练课程
  xoss/               # 行者官方 MCP OAuth、客户端、活动解析、TCX 和同步
  intervals_icu.py    # Intervals.icu API
  versioning.py       # 确定性 Android versionCode
tests/                # 离线测试
docs/                 # 说明、截图、Release Notes、签名说明
assets/icon.svg       # 图标矢量源
assets/fonts/         # 本地拉丁字体与内置中文回退字体
```

## 测试与质量检查

```bash
uv run pytest -q
```

测试离线运行，不访问网络。覆盖同步顺序、防重复、成功/失败/跳过统计、配置兼容、设置页、主题、固定 Dock、固定三区布局、紧凑状态/结果、日志固定高度/最新日志置底/200 条展示上限/后台历史保留、行者 OAuth/PKCE/token 刷新与解除授权、行者 MCP 协议、行者活动解析与 TCX、统一去重、单平台失败隔离、图标资源与构建身份检查。

## 许可证与归属

本项目采用 [MIT License](LICENSE)。原项目版权声明保留如下：

```text
MIT License

Copyright (c) 2026 Jorge Silva
```
