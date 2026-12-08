<div align="center">

<img src="assets/musedesk.png" width="96" height="96" alt="Muse Desk" />

# Muse Desk

**Windows 多账号 Muse 桌面工作台**

独立 WebView2 配置隔离 · 代理池与 Clash Verge 节点路由 · 自动额度巡检 · Skill 社区与本地仓库 · 加密备份

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D4?style=flat-square&logo=windows)](https://github.com/hcy21i/MuseDesk/releases/latest)
[![Release](https://img.shields.io/badge/Release-v0.1.0-10B981?style=flat-square)](https://github.com/hcy21i/MuseDesk/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B?style=flat-square)](LICENSE)
[![Stack](https://img.shields.io/badge/Stack-Python%203.12%20%7C%20React%2019%20%7C%20WebView2-1B4BE4?style=flat-square)](#项目结构)
[![CI](https://github.com/hcy21i/MuseDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/hcy21i/MuseDesk/actions/workflows/ci.yml)

[界面预览](#界面预览) · [快速开始](#快速开始) · [核心功能](#核心功能一览) · [快捷键](#快捷键一览) · [使用指南](#使用指南) · [安全与隐私](#安全与隐私) · [源码与打包](#源码开发测试与打包) · [常见问题](#常见问题faq)

</div>

---

Muse Desk 将多个 Muse 网页会话收口到同一个 Windows 桌面窗口中管理。每个账号拥有独立的 WebView2 / 浏览器配置目录与独立的代理线路，登录后的数据与配置全部保存在本地 `MuseDeskData/`，所有登录、审批和创作都在 Muse 官网完成。

> [!NOTE]
> 版本变更记录请查看 [CHANGELOG.md](CHANGELOG.md)，本地加密与隐私边界说明请查看 [SECURITY.md](SECURITY.md)。

Muse Desk 源码采用 [MIT 许可证](LICENSE)。第三方依赖适用各自的许可证。

---

## 界面预览

<table>
  <tr>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/workbench-dark.png">
        <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/workbench-light.png">
        <img alt="Muse Desk 账号工作台" src="docs/screenshots/workbench-light.png" />
      </picture>
      <br />
      <sub><strong>账号工作台</strong> · 多账号隔离、额度汇总与自动适配深浅主题</sub>
    </td>
    <td width="50%" align="center">
      <img alt="Muse Desk Skill 社区" src="docs/screenshots/skills.png" />
      <br />
      <sub><strong>Skill 社区</strong> · 精选技能、GitHub 仓库发现与一键填入草稿</sub>
    </td>
  </tr>
</table>

*注：以上界面截图均使用演示数据生成，不含真实账号或代理信息；点击图片可查看原图。*

---

## 快速开始

### 方式一：直接下载 Windows 便携版（推荐）

无需安装 Python 或 Node.js，仅需系统自带或安装 **Microsoft Edge WebView2 Runtime**（Windows 11 默认内置）。

1. 前往 [Releases 最新版本页](https://github.com/hcy21i/MuseDesk/releases/latest) 下载 **`MuseDesk-Windows.zip`**。
2. 将压缩包**完整解压**到本地目录（请勿直接在压缩包预览窗口内双击运行）。
3. 打开解压后的 **`MuseDesk`** 文件夹，双击 **`MuseDesk.exe`** 启动。首次运行会自动在程序同级创建 `MuseDeskData/` 本地数据目录。

### 方式二：从源码运行（开发者）

前置要求：**Windows 10 / 11**、**Python 3.12**、**Node.js 20.19+ 或 22.12+**、**pnpm**、**Microsoft Edge WebView2 Runtime**，以及 **Chrome 或 Edge**（用于外部浏览器兜底打开）。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend build
```

完成后可直接双击根目录的 **`启动 Muse Desk.cmd`** 启动；如需在终端观察运行输出或排查启动错误，请运行：

```powershell
.\.venv\Scripts\python.exe app_main.py
```

---

## 核心功能一览

工作台左侧包含四个主页面：**账号工作台**、**Skill 社区**、**IP 与代理池**、**浏览器设置**。

### 1. 账号工作台（多账号隔离 + 额度巡检与提醒）

- **单窗口多标签切号**：点击「打开 Muse」即可进入内嵌工作区，通过顶部标签快速切换不同账号；同时保留单个外部 Chrome / Edge 打开入口，防止部分登录验证受限于内嵌环境。
- **高效组织与视图切换**：支持账号**分组**与**置顶**、**卡片 / 紧凑列表**双视图、按状态筛选（全部 / 运行中 / 已关闭 / 需关注）、按名称或 IP 搜索，以及按默认 / 运行中优先 / 剩余额度优先排序。
- **自动额度巡检与复查提醒**：点击右上角 **「更新全部额度」** 或账号卡片/列表行内刷新图标，Muse Desk 会按顺序通过各账号独立的 WebView2 与绑定代理打开 Muse 设置页，自动提取**周额度、套餐名称、额外额度/代币与重置时间**（登录失效自动标记为「需要登录」，离线账号查完即释放，支持随时点「停止」）；顶部汇总条实时展示平均剩余额度、分布与最近重置时间。支持为账号设置**本机时间复查提醒**（提前 6 小时及到达提醒时间主动提示）。
- **语言与界面主题**：支持按账号独立配置浏览器语言（跟随系统 / `en-US` / `en-GB` / `ja-JP` / `zh-CN` / `zh-TW` / `de-DE`）；左下角支持**浅色 / 深色 / 自动（跟随 Windows）** 主题，并同步设置原生 Windows 深色标题栏与弹窗标题栏。
- **内存回收与草稿保护**：默认保留当前活动页与最多一个后台页，后台闲置约 **30 秒休眠**、约 **90 秒回收**；在顶部工具栏可手动点击「休眠其他账号」或「释放其他后台」，也可以在「浏览器设置」开启**省内存模式**。未发送的对话草稿、正在生成回复或正在检测额度的页面会自动保护不被回收。
- **上下文接力与环境重置**：在内嵌页选中文本后点击顶部扩展工具栏的「导出上下文」，可在弹窗内编辑 Markdown 并另存为 `context.md` 或直接存入 Skill 仓库，切到下一个账号上传附件即可接续对话；关闭账号全部窗口后可在「编辑账号」执行「重置环境」，将旧配置文件归档至 `MuseDeskData/profile-backups/`。

### 2. IP 与代理池（手动代理 + Clash Verge 多订阅集成）

- **手动代理支持**：支持 `http://用户名:密码@主机:端口`、`socks5://用户名:密码@主机:端口`、`主机:端口:用户名:密码`（HTTP）及 `127.0.0.1:7890` 等本机代理；支持 IPv6 带方括号地址。
- **Clash Verge 多订阅导入与同步**：可直接按名称选择 Clash Verge 已下载的订阅，或手动导入本地 Clash YAML。支持同时导入多份订阅并存（例如「住宅」+「机场」），每份订阅可分别配置包含/排除关键词，自动过滤「剩余流量」等提示条目，对配置不同的重名节点附加区分后缀。订阅更新后点「同步 / 全部同步」即可刷新：配置未变时保留历史测速记录，节点变更则清理旧测速并标记已删节点为不可用。
- **批量出口测速与一键治理**：点「检测全部出口」向 `api.ipify.org` 并发测算出口 IP、HTTPS 耗时与具体失败原因；支持按订阅来源、连通状态（全部 / 已连通 / 同出口 IP / 未绑定 / 检测失败）筛选，支持 **「出口 IP 去重」**、**「清理失败项」** 和 **「清理未绑定」**。编辑账号时可自动分配已测速、未绑定且出口未占用的最快节点。
- **独享出口核对与共享切换**：默认启用严格独享策略——打开窗口或查询额度前会核对当前线路实测出口 IP，若出口变动需确认、检测失败或与其他账号出口冲突则暂停打开（首次启动会先检查到 Muse 的 HTTPS 连通性）；若使用多节点共用出口的机场，可在代理池工具栏切换开启 **「允许共用出口 IP」**。
- **Mihomo 共享实例与 TUN 防回环**：相同内核与出站网络配置的内嵌账号共享一个 Mihomo 进程（各自监听独立本地端口并隔离前置策略组），全部账号关闭后共享实例自动退出。检测到系统开启 Mihomo TUN 时，会自动绑定 Windows 当前物理默认路由网卡，并使用 `223.5.5.5` / `119.29.29.29` 解析节点域名以防止流量回环。

### 3. Skill 社区（发现、导入与草稿填入）

- **社区发现**：按用途分类（开发设计 / 文档办公 / 工具）浏览精选 Skill，或搜索带 `agent-skills` 主题的公开 GitHub 仓库，一键在默认浏览器打开原文。
- **一键填入 Muse 对话草稿**：在「社区发现」或「我的仓库」点击 **「在 Muse 中使用」**，可直接打开所选账号并把 Skill 正文填入空白对话输入框；若输入框已有草稿，会自动保留原草稿并在通知栏提供一键复制按钮。
- **我的仓库与 GitHub 导入**：支持新建/编辑本地 Markdown Skill、导入本地单个文件或整个技能包文件夹、粘贴公开 GitHub 仓库 / `tree` 目录 / `blob` Markdown 链接一键导入（自动查找 `SKILL.md` 并保留配套文件，重复导入同来源会保留本地已有副本）。支持按标签筛选、复制正文或路径、在资源管理器定位文件以及导出 Markdown。

### 4. 浏览器设置、加密备份与系统托盘

- **环境与路径配置**：自动检测或手动指定 Chrome / Edge 与 Mihomo 内核（`verge-mihomo.exe`、`verge-mihomo-alpha.exe`、`mihomo.exe`）路径，查看当前出站网卡与 TUN 适配状态，一键打开 `MuseDeskData/` 数据目录。
- **工作区加密备份**：支持导出与恢复 `.musedesk` 加密备份文件（包含账号配置、代理设置与凭据、额度与提醒记录）。恢复前会自动将当前设置备份至 `MuseDeskData/backups/`。
- **系统托盘驻留**：左侧点击「收起到托盘」可将主窗口隐藏到系统托盘，随时通过托盘菜单唤回或退出。退出工作台主体后，已打开的外部浏览器及其代理中继进程会继续运行。

---

## 快捷键一览

| 快捷键 | 适用范围 | 作用 |
| :--- | :--- | :--- |
| `Ctrl + 1` ~ `Ctrl + 9` | 全局（主界面与内嵌页） | 按列表顺序打开或切换到前 9 个账号（置顶账号优先） |
| `Ctrl + K` | 全局（主界面与内嵌页） | 打开 / 关闭快速切号搜索面板 |
| `Ctrl + B` | 内嵌账号工作区 | 展开或收起顶部扩展工具栏 |
| `Enter` / `Esc` | 快速切号搜索面板 | 回车切换到第一个匹配账号 / Esc 关闭搜索 |

---

## 使用指南

### 代理格式与凭据编码

手动添加代理时支持以下格式（若用户名或密码包含 `@`、`:`、空格等特殊字符，请在 URL 中使用百分号编码）：

- `http://用户名:密码@主机:端口`
- `socks5://用户名:密码@主机:端口`（按 `socks5h` 远端解析域名转发）
- `主机:端口:用户名:密码`（按 HTTP 代理识别）
- `127.0.0.1:7890`（无认证本机 HTTP 代理）

> 代理中继仅用于 Muse 的 HTTPS / WSS 流量；上游连接或认证失败时会返回 HTTP `502`。代理是否能长期保持同一个出口 IP 取决于代理服务商本身。

### Clash Verge 订阅与代理集合说明

- 支持 YAML 节点列表、`inline` / `file` 类型的 `proxy-providers`，以及 Clash Verge 已下载到本地的 HTTP 代理集合 YAML 缓存。
- 若遇到未缓存的 HTTP `proxy-providers`，请先在 Clash Verge 中更新一次订阅后再于 Muse Desk 中同步。
- 启动 Mihomo 时生成的临时配置文件会在本地监听端口就绪后立即删除，节点凭据始终留在原订阅文件或内存配置中。

### 账号与环境隔离机制

- 每个账号的 **WebView2**、**Chrome**、**Edge** 均使用独立的配置目录，切换浏览器类型前请先关闭该账号所有运行中的窗口；首次切换浏览器类型需要重新登录。
- 移除账号时会自动清理其本地浏览器配置、登录数据及环境重置存档，并释放所绑定的代理。

---

## 安全与隐私

- **纯本地存储**：所有账号清单、代理记录、浏览器配置与本地 Skill 默认保存在 `MuseDeskData/`，不上传至任何第三方服务器。
- **Windows DPAPI 加密**：手动代理账密与导出的 `.musedesk` 备份文件均调用 Windows `CryptProtectData`（DPAPI）加密，**绑定当前 Windows 登录用户**，其他系统用户或设备无法解密。
- **发布包与源码仓纯净**：本仓库 `.gitignore` 已隔离 `MuseDeskData/`、`*.musedesk`、`context.md`、构建产物与本地缓存；GitHub Releases 发布的 `MuseDesk-Windows.zip` 仅包含程序运行环境，不包含任何账号、代理凭据或浏览记录。

更多技术细节与安全反馈渠道请参阅 [SECURITY.md](SECURITY.md)。

---

## 项目结构

```text
MuseDesk/
├── app_main.py                 # 桌面端主入口、单实例互斥锁、pywebview 窗口与文件对话框桥接
├── 启动 Muse Desk.cmd           # Windows 一键后台启动脚本（使用 .venv\Scripts\pythonw.exe）
├── build-windows.ps1           # Windows 便携版打包脚本（前端构建 + PyInstaller + ZIP 归档）
├── requirements.txt            # Python 依赖清单
├── assets/                     # 应用图标（SVG / PNG / ICO）
├── docs/
│   └── screenshots/            # README 界面预览截图（演示数据生成）
├── scripts/
│   └── build_icons.py          # 基于 Pillow 生成多分辨率 .ico / .png 与 favicon
├── backend/
│   ├── workspace.py            # 核心命令调度、账号/代理管理、出口核对与额度巡检协调
│   ├── account_views.py        # 内嵌 WebView2 多标签会话宿主、休眠/回收策略与快捷键转发
│   ├── browser.py              # 外部 Chrome / Edge 探测、独立配置启动与工作进程管理
│   ├── proxy.py                # 本地 HTTP CONNECT / SOCKS5h 代理中继与出口/HTTPS 测速
│   ├── clash.py                # Clash YAML 解析、多订阅合并、SharedMihomo 进程与路由管理
│   ├── windows_network.py      # Windows WMI 物理默认路由探测与 Mihomo TUN 防回环适配
│   ├── quota_parser.py         # Muse 设置页额度与重置时间中英文 DOM 探针与解析器
│   ├── skills.py               # 本地 Skill 文件与多文件技能包的增删改查及安全路径校验
│   ├── github_skills.py        # GitHub 仓库搜索与公开 Skill 下载导入（严格域名白名单）
│   ├── store.py                # JSON 原子写入、配置迁移、代理 URL 解析与 DPAPI 加解密
│   ├── backup.py               # .musedesk 加密工作区备份导出与还原
│   ├── window_theme.py         # Windows 个性化深浅主题读取与 DWM 原生深色标题栏适配
│   └── tray.py                 # 系统托盘图标与右键菜单
├── frontend/
│   ├── index.html              # 前端挂载入口
│   ├── package.json            # 前端依赖与脚本（React 19 + TypeScript + Vite 7）
│   └── src/
│       ├── main.tsx            # 主界面（账号工作台、Skill 本地库、代理池、浏览器设置）
│       ├── skill-community.tsx # Skill 社区发现与 GitHub 仓库搜索视图
│       └── styles.css          # 浅色 / 深色双主题样式表
└── tests/
    └── test_workspace.py       # 52 项后端与集成单元测试
```

---

## 源码开发、测试与打包

### 日常开发与检查

```powershell
# 启动前端开发服务器（仅界面调试）
pnpm --dir frontend dev

# 前端类型检查与生产构建
pnpm --dir frontend build

# 运行全量后端单元测试（52 项）
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 重新生成应用图标

```powershell
.\.venv\Scripts\python.exe scripts/build_icons.py
```

### 构建 Windows 便携包

确保工作区中已关闭正在运行的便携版 `MuseDesk.exe` 及其浏览器子进程后运行：

```powershell
.\.venv\Scripts\python.exe -m pip install 'pyinstaller>=6.20,<7'
.\build-windows.ps1
```

构建完成后会在 `release/MuseDesk-Windows.zip` 生成便携包，并同步更新 `release/MuseDesk/` 解压目录。

---

## 常见问题（FAQ）

<details>
<summary><strong>1. 启动提示缺少 WebView2 Runtime 或无法打开窗口怎么办？</strong></summary>

Muse Desk 依赖系统的 **Microsoft Edge WebView2 Runtime**。Windows 11 默认已预装；若 Windows 10 精简版缺失，请前往微软官网下载安装「Evergreen Bootstrapper（常青引导程序）」后重新运行即可。

</details>

<details>
<summary><strong>2. 内嵌窗口提示浏览器环境受限或无法完成第三方登录怎么办？</strong></summary>

在账号卡片或内嵌工作区顶部扩展工具栏点击 **「外部浏览器」**（使用本机已安装的 Chrome 或 Edge 启动），完成登录后即可在外部浏览器继续使用。注意：WebView2、Chrome 和 Edge 各自独立保存登录状态，切换打开方式时可能需要重新登录。

</details>

<details>
<summary><strong>3. 导入 Clash 订阅提示未找到 Mihomo 内核，或 HTTP 代理集合无法加载？</strong></summary>

- 前往 **「浏览器设置」→「Mihomo 与出站网络」→「浏览内核…」**，手动选择本机的 `verge-mihomo.exe`、`verge-mihomo-alpha.exe` 或 `mihomo.exe`。
- 若订阅中使用了远程 HTTP `proxy-providers` 且尚未缓存到本地，请先在 Clash Verge 客户端中手动更新一次订阅，再回 Muse Desk 点击「同步」。

</details>

<details>
<summary><strong>4. 开启了 Clash Verge 系统 TUN 模式会和 Muse Desk 冲突吗？</strong></summary>

不会。Muse Desk 会自动检测当前系统的 Mihomo TUN 虚拟网卡，并在启动内置 Mihomo 时自动绑定 Windows 的物理默认路由网卡（`interface-name`）且指定 `223.5.5.5` / `119.29.29.29` 解析节点域名，从而绕开系统 TUN 避免流量回环。对于**直连（未绑定代理）**的账号，则仍遵循当前 Windows 默认路由（包括已开启的系统 TUN）。

</details>

<details>
<summary><strong>5. 导出的 <code>.musedesk</code> 加密备份可以在另一台电脑或另一个 Windows 账户下恢复吗？</strong></summary>

不可以。`.musedesk` 备份使用当前 Windows 用户的 DPAPI（`CryptProtectData`）密钥加密，只能在**同一台机器的同一个 Windows 用户**下解密恢复；且备份仅包含账号元数据、代理配置/凭据和额度记录，各账号体积较大的浏览器配置目录（Cookies / 缓存）仍保留在 `MuseDeskData/` 中，不会随 `.musedesk` 打包。

</details>
