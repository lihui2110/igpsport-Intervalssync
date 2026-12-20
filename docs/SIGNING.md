# Android 签名说明

自动构建工作流 `.github/workflows/android-build-release.yml` 支持两种签名模式：

- **调试签名**：未配置稳定签名 Secrets 时，Flet/Android 使用调试密钥签名。APK 可以安装，适合验证；但调试密钥通常不是长期保存的固定密钥，不建议把它当作可长期升级的正式签名。
- **稳定签名**：在仓库的 **Settings → Secrets and variables → Actions** 中配置以下 Repository secrets 后，构建会自动使用稳定密钥签名。

| Secret 名称 | 内容 |
| --- | --- |
| `KEYSTORE_BASE64` | 刚生成的 Android keystore 文件的 Base64 文本（单行即可） |
| `KEYSTORE_PASSWORD` | keystore 密码 |
| `KEY_ALIAS` | 密钥别名 |
| `KEY_PASSWORD` | 该别名对应的密钥密码 |

工作流只在临时 runner 的 `$RUNNER_TEMP` 中还原 keystore，构建结束即销毁；不会把 keystore 提交到 Git，也不会把 keystore 上传为 Artifact。Release 页面的“构建信息”会明确写出本次是稳定签名还是调试签名，并尽量附带签名证书主体和 SHA256。

## 重要要求

1. 如果以后还要用相同的包名 `app.intervalssync.igpsport` 覆盖升级，**必须始终使用同一份稳定签名密钥**。更换密钥后 Android 会拒绝覆盖安装，只能先卸载旧版本（会丢失应用内配置）。
2. 不要提交 keystore，不要把 Base64 或密码写进工作流、README、Issue 或聊天记录。
3. 请把 keystore 和密码保存在离线安全的位置，并确保至少有一个可恢复的备份。
4. 发布标签应与 `pyproject.toml` 的版本一致，例如版本 `1.1.0` 对应标签 `v1.1.0`。版本标签发布后不要复用同一标签重新发布不同内容。

## 生成密钥示例

只在本地安全环境执行；生成后按上面的 Secret 名称配置到 GitHub。

```bash
keytool -genkeypair \
  -keystore release.jks \
  -alias igpsport-release \
  -keyalg RSA -keysize 2048 -validity 10000

# Base64（Linux）
base64 -w0 release.jks > release.jks.b64
```

`KEYSTORE_BASE64` 填 `release.jks.b64` 的内容，`KEY_ALIAS` 填 `igpsport-release`，两个密码字段分别填 keystore 密码和该别名密钥密码（生成时可设成相同）。配置完成后建议先手动运行一次构建，确认 Release 的签名信息变为稳定签名，再考虑发布正式版本。
