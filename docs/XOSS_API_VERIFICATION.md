# 行者（XOSS）官方 OAuth/MCP 接口验证记录

日期：2026-12-24  
环境：本机 proot 环境；**未使用任何行者账号、密码、验证码或用户 token**。

## 已验证内容

### 1. 官方 MCP 端点要求 OAuth

未带 token 向官方 MCP 端点发送 `tools/list`：

```text
POST https://www.imxingzhe.com/mcp/v1/
```

返回：

```text
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer resource_metadata="https://www.imxingzhe.com/.well-known/oauth-protected-resource/mcp/v1/"
{"detail":"Authentication credentials were not provided."}
```

这确认了：

- MCP 地址是 `https://www.imxingzhe.com/mcp/v1/`（注意末尾 `/`）；
- 未授权时服务端要求 OAuth Bearer，并指出 official protected-resource metadata 地址；
- 应用在未授权时不会调用 MCP 业务工具。

### 2. 官方 OAuth 元数据

已读取：

- `https://www.imxingzhe.com/.well-known/oauth-protected-resource/mcp/v1/`
  - resource：`https://www.imxingzhe.com/mcp/v1/`
  - scopes：`mcp:read`、`mcp:write`
- `https://www.imxingzhe.com/.well-known/oauth-authorization-server/mcp/oauth`
  - registration endpoint：`https://www.imxingzhe.com/mcp/oauth/register/`
  - authorization endpoint：`https://www.imxingzhe.com/mcp/oauth/authorize/`
  - token endpoint：`https://www.imxingzhe.com/mcp/oauth/token/`
  - revocation endpoint：`https://www.imxingzhe.com/mcp/oauth/revoke/`
  - `token_endpoint_auth_methods_supported`: `["none"]`
  - `code_challenge_methods_supported`: `["S256"]`
  - `grant_types_supported`: `["authorization_code", "refresh_token"]`

这确认了应用采用的原生公共客户端方案（动态注册 + PKCE + loopback，无 Client Secret）与官方元数据一致。

### 3. 动态客户端注册

使用 loopback redirect URI `http://127.0.0.1:8765/callback` 和 `token_endpoint_auth_method: "none"` 注册成功，返回了 `client_id`，**没有 `client_secret`**。

### 4. 官方授权页

用动态注册的 `client_id`、`redirect_uri`、`scope=mcp:read`、`state`、`code_challenge`、`code_challenge_method=S256`、`resource` 构造授权 URL 并访问。官方服务端跳转到：

```text
https://www.imxingzhe.com/oauth2/v2/login/?next=...
```

页面标题：

```text
使用行者账号授权登录
```

页面提供“扫码登录”和“账号密码登录”。本次验证**没有扫码、没有输入账号密码、没有完成登录授权**。

### 5. Token 端点

使用同一个公共客户端，用无效的授权码调用 token 端点；官方返回：

```text
invalid_grant
```

这确认了 token 端点可访问、接受该公共客户端的表单请求，并且应用会把 OAuth 错误以可读信息报告。本次没有获得任何有效 token。

## 尚未完成的部分

要完成真正的端到端验证，还需要用户在行者官方页面登录并授权一次，以便：

1. 获得真实的授权码并交换 access/refresh token；
2. 调用 `tools/list` 确认官方工具输入 schema；
3. 调用 `list_my_workouts`、`get_my_workout`、`get_my_workout_stream` 确认真实字段名和单位；
4. 用真实活动做一次“行者 → Intervals.icu”同步和去重验证。

在此之前，应用的 OAuth/MCP 同步逻辑已通过离线测试；真实行者字段/单位仍以用户授权后的验证结果为准。不会把“接口可访问”冒充成“真实账号同步成功”。

## 安全说明

- 未保存、提交或打印任何行者账号密码、验证码或 token；
- 动态注册的 `client_id` 是公开客户端标识，不包含 Client Secret；
- 应用只申请 `mcp:read` 只读权限；
- 应用不保存行者账号密码，也不把 OAuth token 写入配置文件或日志。
