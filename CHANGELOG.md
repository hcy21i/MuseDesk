# 更新日志（Changelog）

本文档记录 **Muse Desk** 的重要版本变更与仓库改进。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [Unreleased]

- 仓库正式公开并添加 [MIT 许可证](LICENSE)（版权署名 `2026 hcy21i`）。
- 为 `README.md` 补充账号工作台与 Skill 社区界面预览截图，并更新 `SECURITY.md` 为公开开源仓库表述。
- 重构并完善 `README.md`，新增架构说明、快捷键总览、项目目录结构与常见问题（FAQ）。
- 新增 [CHANGELOG.md](CHANGELOG.md) 与 [SECURITY.md](SECURITY.md) 安全与隐私说明文档。
- 补充 `.gitattributes`、`.editorconfig` 并强化 `.gitignore` 规则，隔离本地运行数据与构建产物。
- 新增 GitHub Actions Windows CI 工作流（前端 TypeScript/Vite 构建 + 后端 52 项单元测试）及中文 Issue / PR 模板。

## [0.1.0] - 2026-12-08

Muse Desk 首个 Windows 便携版本发布。

### 核心功能

- **多账号隔离工作台**：基于独立 WebView2 配置目录的单窗口多标签切号，支持账号分组、置顶、卡片/列表双视图、状态筛选、排序、账号级浏览器语言及浅色/深色/自动主题。
- **自动额度巡检与复查提醒**：自动通过各账号独立环境读取 Muse 设置页周额度、套餐、额外额度/代币与重置时间，支持顶部汇总展示与账号级复查提醒。
- **内存与会话保护**：支持后台闲置自动休眠（30s）/ 回收（90s）、手动释放后台与「省内存模式」，自动保护未发送草稿、生成中与额度检测中的页面；提供「外部浏览器」与「重置环境」入口。
- **上下文导出接力**：支持在内嵌网页选中文本后编辑并导出为 `context.md` 或保存至 Skill 仓库，跨号上传接续对话。
- **IP 与代理池**：支持手动 HTTP / SOCKS5 代理、Clash Verge 订阅与本地 YAML 多来源并存导入/同步、批量出口 IP 与 HTTPS 耗时检测、自动分配最快独享节点、出口 IP 去重与批量清理；默认防串号出口核对并支持切换「允许共用出口 IP」；内嵌账号共享 Mihomo 实例并自动适配 Windows 系统 TUN 物理出站路由。
- **Skill 社区与本地仓库**：支持浏览精选 Skill、搜索公开 GitHub 仓库、从公开 GitHub 链接一键导入技能及配套文件、本地 Markdown 编辑与导入导出，并支持「在 Muse 中使用」自动填入空白对话草稿。
- **加密备份与系统托盘**：支持导出/恢复基于 Windows DPAPI 加密的 `.musedesk` 工作区备份、系统托盘收起与唤醒，以及 `MuseDesk-Windows.zip` 免安装便携打包。

[Unreleased]: https://github.com/hcy21i/MuseDesk/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/hcy21i/MuseDesk/releases/tag/v0.1.0
