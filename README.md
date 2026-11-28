# Framehouse 创作工作室

Framehouse 是团队共用的 AI 创作工作台。把客户的长简报贴给导演 Agent，就可以在同一段对话里改片长、换画幅、调整题材。打开会话工作单可以查看当前要求、修改来源和自动搭配的技能，确认后可把内容送入画布继续编辑。[进入工作台](https://studio.psycioxyxs.my/create)

## 在 Windows 上继续工作

1. 首次在新浏览器登录时，由工作室所有者在 Mac 上运行「团队邀请.command」，用你原来的成员名称签发新邀请。
2. 在 Windows 的 Edge 或 Chrome 打开邀请链接，点「进入工作台」。邀请只用一次，之后可直接打开工作台网址。
3. 进入最近画布，或在导演的历史会话中打开已提交的简报。换设备前先发送修改，未提交的草稿保存在当前浏览器。

## 模型和积分

创作首页可以按图片、视频、文字选择共享模型。LibTV 显示带核对时间的官网余额快照，名创 AI 显示接口返回的可用额度。任务由所选服务商账户结算。账户明细、模型参数和提交记录可在[共享模型与积分](https://studio.psycioxyxs.my/shared-models)查看。

## 从另一台设备更新平台

日常使用只需浏览器。开发者可在 Windows 用 GitHub Desktop 克隆本仓库，拉取最新 main，提交修改并推送。Mac mini 每分钟检查 main，构建通过后发布。公网服务依赖 Mac 保持开机、联网和登录。

GitHub 保存源码、技能和部署脚本。项目数据、团队会话、素材及服务商授权由 Mac 托管。有关 PowerShell 命令、发布验证和存储维护，请见[跨设备维护](deploy/framehouse/跨设备维护.md)和[部署说明](deploy/framehouse/README.md)。

## 项目来源

Framehouse 基于[影策 Open AI Canvas](https://github.com/ddcat-ai/open-ai-canvas)开发，保留其画布、原生 Agent 和创作组件，并扩展了长简报导演、共享账户和跨设备工作流。许可和原作者声明见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
