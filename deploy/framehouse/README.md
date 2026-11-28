# Framehouse 团队版

这个分支以 `ypyik0669/open-ai-canvas` 的 `732b7c37100028300be9075cfc1e30c16333e18a` 为基线。原版 React 工作区、Go 后端、Node Agent、协议插件、文档和 Docker 部署入口都保留在原有目录，MIT 许可证与 NOTICE 随源码发布。

## 使用

1. 打开工作室所有者给的七天邀请链接，点击「进入工作台」。每位成员拥有独立的画布账户。共享模型由服务端的工作室账户结算。
2. 在原版无限画布里使用项目、素材、技能、插件或 Agent。系统渠道「Framehouse · 名创 Al」提供接入账户开放的文字模型。
3. 从侧栏打开「长简报导演」，粘贴简报并在同一会话提出修改。点击「把当前版本送入无限画布」即可保存为可编辑的文字节点。相同版本会打开原画布，后续版本创建另一张画布。
4. 「共享模型与积分」可以搜索两家模型、读取模型参数、选择名创文字导演、查询官方技能，或确认后提交 LibTV 规划与媒体任务。使用 LibTV 规划时自动生成媒体关闭。提交记录支持查看状态和继续已完成的 Agent 会话。
5. LibTV 页显示所有者从账户页核对的余额和时间，名创余额来自官方 CLI。原版工作区签到与钱包使用独立站内账本。上游充值、账单及个人权益由账户所有者在官网处理。

## 部署组成

| 进程 | 位置与职责 |
| --- | --- |
| 原版前端 | 在 `web` 以 `VITE_FRAMEHOUSE_WORKSPACE=true bun run build` 构建，Caddy 托管 `dist` |
| 原版后端 | Go 1.25 构建 `backend/cmd/server`，监听 `127.0.0.1:48786`。设置 `CANVAS_REGISTRATION_ENABLED=false`、站点 CORS、私有数据目录与 `CANVAS_PI_RUNTIME_DIR` |
| 原版 Agent | 安装 `backend/agent-runtime/pi/package-lock.json` 的依赖并使用 Node。宿主机部署使用原版嵌入式模式 |
| 导演和账户服务 | `extensions/framehouse/team_server.py` 监听 `127.0.0.1:48781`。`FRAMEHOUSE_DATA` 指向专用团队目录，`FRAMEHOUSE_PROVIDER_DIR` 指向仅宿主账户可读的授权目录 |
| 公网入口 | 本目录 Caddyfile 监听回环 48780，以邀请校验保护页面、API、媒体和静态文件。Cloudflare Tunnel 将工作室域名转到该端口 |

本次部署通过 macOS 用户 LaunchAgent 保持运行。宿主 Mac 需要保持开机、联网及用户登录。新设备使用独立的管理员、OAuth 授权和名创设备接入。首次原版管理员通过回环服务创建，成员通过工作室邀请建立普通账户。所有者可在宿主机使用「团队邀请.command」发新邀请或撤销既有会话。源码包中不包含部署密钥、账号数据库、成员邀请或本机模型权重。
