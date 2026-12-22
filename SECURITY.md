# 安全与隐私说明

Muse Desk 是一款面向 Windows 本地的桌面工作台工具。本文件说明程序的数据存储边界、加密方式及安全漏洞反馈渠道。

## 本地数据与隐私边界

- **本地目录隔离**：所有账号清单、代理配置、浏览器独立配置文件（WebView2 / Chrome / Edge）、环境变量归档、本地 Skill 与额度记录均保存在程序同级的 `MuseDeskData/` 目录中，**不会向开发者或任何第三方服务上传个人数据**。
- **Git 仓库与发布包隔离**：`.gitignore` 已屏蔽 `MuseDeskData/`、`*.musedesk`、`context.md`、构建目录与缓存目录；[Releases](https://github.com/hcy21i/MuseDesk/releases) 分发的便携包仅包含应用运行环境，不包含任何账号、代理凭据或登录态。

## 凭据与备份加密机制

- **Windows DPAPI 保护**：手动添加的代理用户名与密码（`backend/store.py`），以及导出的 `.musedesk` 工作区备份文件（`backend/backup.py`），均调用 Windows 原生 `CryptProtectData`（DPAPI）加密。
- **用户绑定特性**：加密数据与**当前 Windows 登录用户及本机凭据**强绑定，无法在其他计算机或不同 Windows 账户下直接解密读取。
- **Clash / Mihomo 配置生命周期**：导入 Clash 订阅时，节点定义与凭据保留在原 YAML 或当前会话内存中；`SharedMihomo` 启动时在临时目录生成的配置文件会在本地监听端口就绪后立即删除（`backend/clash.py`）。

## 外部网络请求范围

除用户在浏览器窗口内主动访问 `muse.ai` 及登录服务外，工作台本身仅在用户显式触发时执行以下外联请求：

1. **代理/出口检测**：优先向 `api.ipify.org` 查询出口 IP，检测服务不可用时通过同一线路尝试 `checkip.amazonaws.com`。可单独验证到 `muse.ai` 的 HTTPS 连通性。新增 SOCKS5 线路默认自动模式。自动回退时或选择本机解析时，目标域名会发给本机 DNS 服务。选择仅由代理解析可禁止该回退。深度检测仅使用已保存的线路和上述固定目标，不登录账号。
2. **Skill 社区发现与导入**：通过 `api.github.com`、`github.com` 与 `codeload.github.com`（严格 HTTPS + 域名白名单校验，见 `backend/github_skills.py`）检索公开仓库或下载公开技能文件。本地 Skill 写入均校验标识与规范路径，防止目录穿越与 Windows 保留设备名冲突（见 `backend/skills.py`）。

## 安全问题反馈

Muse Desk 源码已以 [MIT 许可证](LICENSE) 公开开源。如在代码中发现潜在安全风险或凭据处理缺陷：

- **切勿在公开 Issue、PR、评论或截图中贴出真实的代理账号密码、节点订阅链接、Cookies 或 `.musedesk` 备份文件。**
- 如涉及敏感安全漏洞或可被直接利用的凭据风险，请勿先在公开页面披露攻击细节，建议通过仓库维护者私下联系或 GitHub Security Advisories 提交详情。
- 非敏感的安全加固建议或路径/校验改进，欢迎在脱敏后通过 GitHub Issue 反馈。

## 工作台锁

设置密码后，启动或手动锁定时需验证密码才能访问工作台。密码以带随机盐的 PBKDF2-HMAC-SHA256 摘要保存在数据目录的 lock.json，独立于配置备份。手动锁定会隐藏内嵌页面、分离窗口和登录弹窗。已启动的外部浏览器不受控制。工作台锁不加密本地文件，也无法阻止有目录写权限的人修改锁配置。离开计算机时请使用 Windows 锁屏。
