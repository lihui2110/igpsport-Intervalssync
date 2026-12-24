# Android 签名说明（现有应用升级专用）

本项目的 Android 包名是 `app.intervalssync.igpsport`。**这是现有应用的无损升级**，不是新应用：新 APK 必须使用与当前已安装应用相同的签名证书，Android 才会允许覆盖安装并保留 iGPSPORT 账号/密码、Intervals.icu API Key、同步历史和设置。

## 当前阻塞状态

**v1.2.0 正式 Release 暂停发布。**

截至本次构建，仓库和本机都没有找到当前已安装应用对应的原始 Keystore、原始证书 SHA-256 或 GitHub 签名 Secrets。没有这些材料，无法保证覆盖安装成功。请先提供：

- 原始 Keystore 文件（Base64 文本）；
- keystore 密码、密钥别名、密钥密码；
- 原始签名证书 SHA-256；
- 当前手机已安装 APK 的版本信息/签名证书（用于核对）。

在拿到这些材料前：

- 不生成新密钥；
- 不使用 debug 证书冒充正式升级包；
- 不要求用户卸载现有应用；
- 不发布 `v1.2.0` 正式 Release。

### 已核查范围

- 本机 `/sdcard/Download`、`/sdcard/Documents`、`/root`、`/tmp`、`/root/.android`、`/root/.flet`：没有找到原始 Keystore；仅发现单元测试生成的临时假 keystore 和签名指纹文本。
- 当前仓库 Git 全部历史（包括旧仓库远端分支）：没有 Keystore 文件。
- 新仓库 GitHub Actions Secrets：没有签名相关 Secret。
- 新仓库 GitHub Actions Artifacts：没有 Keystore/签名材料 Artifact。
- 旧仓库 `lihui2110/intervalssync` 的 Release：只有 `Pre-release` 的 debug/预览 APK，没有正式签名密钥或 Keystore 附件。
- 新仓库已发布的 `v1.1.0` APK：本身是 debug 签名，不能据此恢复正式密钥。

结论：**原始 Keystore 目前不可得**。需要用户提供当前已安装 APK 或原始 Keystore/证书指纹；如果当前安装包也是 debug 签名，必须提供**同一份原始 debug 密钥**，否则无法无损覆盖安装。

### 已确认的 APK 签名证书（均为 debug）

以下证书来自已构建的 APK；它们都**不是可用于长期正式发布的稳定密钥**：

| APK | 签名证书 DN | 证书 SHA-256 |
| --- | --- | --- |
| 新仓库 `v1.1.0` Release APK | `C=US, O=Android, CN=Android Debug` | `b3865bd5d01dcedd3d8e0b8cc6d72a5145d5033e7acf017b3e5804c0c9cec591` |
| 旧仓库 `new-ui-rebrand` build 7 预览 APK | `C=US, O=Android, CN=Android Debug` | `346664a687e675f615e0625cd064ce68c11998a1614b4e82b3367719863c48ce` |
| 1.2.0 手动 CI debug 构建（run 51595647308） | `C=US, O=Android, CN=Android Debug` | `e28f464b5fbc38d24143e50873ffa3ab664e91bb38fba770d8b89a5e9cbc27b5` |
| 1.2.0 手动 CI debug 构建（run 51592990779） | `C=US, O=Android, CN=Android Debug` | `aa4ef257424b536f96fdd9b5ad800b66abf4426be66fa05a20d7ce7b67dd46bb` |

如果当前手机安装的 APK 的签名证书等于上表某一项，仍然需要提供该 APK 对应的**同一份原始 keystore 文件及密码/别名**；不能用新生成的 debug 证书替换。1.2.0 的 CI debug 证书是临时生成的，不能用于后续覆盖升级。

## 签名 Secrets

在仓库的 **Settings → Secrets and variables → Actions** 中配置：

| Secret 名称 | 内容 |
| --- | --- |
| `KEYSTORE_BASE64` | **原始** Android keystore 文件的 Base64 文本（单行） |
| `KEYSTORE_PASSWORD` | keystore 密码 |
| `KEY_ALIAS` | 原始密钥别名 |
| `KEY_PASSWORD` | 该别名对应的密钥密码 |
| `RELEASE_CERT_SHA256` | **原始签名证书**的 SHA-256（小写十六进制，可含冒号，workflow 会规范化） |

工作流只在临时 runner 的 `$RUNNER_TEMP` 中还原 keystore，构建结束即销毁；不会把 keystore、密码或 Base64 提交到 Git，也不会把 keystore 上传为 Artifact。

## 如何取得原始证书 SHA-256

如果手里有当前已安装应用的 APK：

```bash
apksigner verify --print-certs current-app.apk | grep -m1 'SHA-256'
```

如果手里有原始 keystore：

```bash
keytool -list -v -keystore release.jks -alias <原始别名> | grep -m1 'SHA256'
```

两项结果必须是同一份证书的 SHA-256。`RELEASE_CERT_SHA256` 填其中任意一处得到的值即可。不要把 keystore、密码或指纹直接发到 Issue/公共聊天。

## 工作流门禁

`v*` 标签属于正式发布，工作流现在会：

1. 要求 `KEYSTORE_BASE64`、`KEYSTORE_PASSWORD`、`KEY_ALIAS`、`KEY_PASSWORD` 全部存在；
2. 要求 `RELEASE_CERT_SHA256` 存在；
3. 构建后执行 `apksigner verify --print-certs`，把 APK 的实际签名证书 SHA-256 与 `RELEASE_CERT_SHA256` 比较；
4. 两者不一致时构建失败；
5. Release job 再次要求签名模式为 `stable`，否则拒绝发布；
6. 校验 APK 的 `versionName` 与 `versionCode`。

任何一项失败，都不会创建或发布 Release。

## 手动/main 构建

没有签名 Secrets 时，`workflow_dispatch` 和 `main` 推送仍然可以构建 **debug 测试 APK**：

- Artifact 名称带 `-debug`；
- 工作流写入 `signing-mode.txt`，并在步骤摘要中注明“debug test build”；
- 不会创建 GitHub Release；
- 不能作为正式升级包，不能用来覆盖现有应用（除非现有应用本身就是同一 debug 证书签名的预览版）。

即使现有应用是 debug 签名，也必须使用**同一份原始 debug 密钥**；不能用工作流默认生成的新 debug 证书覆盖安装。当前已发布的 `v1.1.0` 本身也是 debug 签名，不能据此推断或生成新的正式密钥。

## 版本和升级顺序

- `versionCode` 由 `pyproject.toml` 版本确定性计算：`major*10000 + minor*100 + patch`；
- `1.2.0` → `10200`，高于已知的 v1.1.0（versionCode 3）和旧预览版（versionCode 7）；
- 每次发布必须保持 `versionCode` 严格递增；
- `versionName`、`pyproject.toml`、`_version.py` 和 Git 标签必须一致。

## 绝对不要做

- 不要提交 keystore、密码、Base64 或 token；
- 不要为同一包名生成新的正式密钥（Android 会拒绝覆盖安装）；
- 不要把 debug APK 发布成正式 Release；
- 不要在 `RELEASE_CERT_SHA256` 校验失败时绕过门禁。

## 如果确实丢失了原始 keystore

那将无法对现有应用进行无损覆盖升级。此时只能：

1. 暂停正式发布；
2. 从备份、旧电脑、原构建环境或 GitHub 旧 Secrets 中恢复原始 keystore；
3. 如果确实无法恢复，明确告知用户升级无法保留现有应用数据，需要用户自行决定是否卸载重装；不能由 CI 自动改为新密钥后发布并声称“无损升级”。
