# 顽鹿运动 / 迈金官方接口调查（2026-12-24）

## 结论

**没有找到可用于读取用户运动记录、轨迹或传感器数据的可靠官方开放 API / OAuth 接口。**

因此本次 **不接入顽鹿（迈金）自动同步**，不实现相关按钮，不调用第三方逆向接口，也不增加“手动上传 FIT”作为替代入口。后续只有在顽鹿/迈金发布可核验的官方开放平台文档、OAuth 授权和活动数据接口后，才会评估接入。

## 查到的官方页面

1. 顽鹿官网“技术支持”页：<https://www.onelap.cn/developer.html>
   - 页面内容是骑行台、功率计、心率带、动感单车等 **硬件/FTMS 设备适配**。
   - 说明“若使用标准 FTMS 协议，请查阅可适配设备列表与技术文档；非标准蓝牙协议请联系顽鹿商务合作接入”。
   - 没有账号 OAuth、运动记录列表、活动详情、FIT/轨迹下载等 API 文档。

2. 顽鹿官网“关于我们”：<https://www.onelap.cn/about_us.html>
   - 只有品牌介绍和商务合作邮箱/电话，没有开发者平台入口。

3. 公开可搜索到的“顽鹿 API”项目（如 GitHub 上的 Onelap2Strava 等）均为第三方**逆向/私有接口**实现，使用网页登录 Cookie、JWT 或原厂 MD5 签名，并依赖未公开端点；这些不是顽鹿官方公开 API，也不是官方授权接口。本应用不会使用它们。

4. 对 `open.onelap.cn`、`developer.onelap.cn`、`open.magene.com`、`developer.magene.com`、`open.magene.cn`、`developer.magene.cn` 等域名的探测没有发现可用的官方开放平台；`www.onelap.cn/openapi/` 返回 404。

## 对应用范围的影响

- 不新增顽鹿/迈金连接、状态卡、授权按钮或同步任务。
- 不显示虚假的“已连接/同步成功”提示。
- 不新增手动 FIT 上传入口。
- 如果用户提供顽鹿官方开放平台的**官方文档链接、OAuth 申请结果和授权范围**，可以重新评估接入；需要至少覆盖：
  - 官方 OAuth / 授权机制；
  - 活动列表、活动详情、原始 FIT/轨迹/传感器数据的读取权限；
  - 速率限制、数据保留和第三方使用条款；
  - 是否允许在移动端公共客户端中安全保存 token（不能把长期 Client Secret 放进 APK）。

## 参考

- 顽鹿技术支持：<https://www.onelap.cn/developer.html>
- 顽鹿关于我们：<https://www.onelap.cn/about_us.html>
- 行者（XOSS）官方开发者/MCP 文档（本次实际采用的官方接入）：<https://developer.imxingzhe.com/docs/mcp/mcp-user-guide/>
