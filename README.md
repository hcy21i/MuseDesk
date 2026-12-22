<div align="center">

<img src="assets/musedesk.png" width="96" height="96" alt="Muse Desk" />

# Muse Desk

在 Windows 上切换多个 Muse 账号，管理代理线路和查看剩余额度。

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D4?style=flat-square&logo=windows)](https://github.com/hcy21i/MuseDesk/releases/latest)
[![Release](https://img.shields.io/badge/Release-v1.2.5-10B981?style=flat-square)](https://github.com/hcy21i/MuseDesk/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B?style=flat-square)](LICENSE)
[![Stack](https://img.shields.io/badge/Stack-Python%203.12%20%7C%20React%2019%20%7C%20WebView2-1B4BE4?style=flat-square)](#项目结构)
[![CI](https://github.com/hcy21i/MuseDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/hcy21i/MuseDesk/actions/workflows/ci.yml)

[下载 Windows x64 安装版](https://github.com/hcy21i/MuseDesk/releases/latest/download/MuseDesk-Setup-x64.exe) · [便携版](https://github.com/hcy21i/MuseDesk/releases/latest/download/MuseDesk-Windows.zip) · [更新日志](CHANGELOG.md) · [安全说明](SECURITY.md)

</div>

## 快速开始

1. 在 Windows 10/11 x64 上运行 `MuseDesk-Setup-x64.exe`，选择安装目录。缺少 WebView2 时会自动离线安装。便携版请完整解压后运行 `MuseDesk.exe`。
2. 在「账号工作台」添加账号。如需代理，先到「IP 与代理池」检测出口并绑定线路。
3. 点击「打开 Muse」登录。按 Ctrl+1、Ctrl+2 切换账号，在「额度中心」查看剩余额度。

账号使用独立的浏览器配置。升级前请退出工作台，备份并保留 `MuseDeskData`。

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

## 快捷键一览

| 快捷键 | 适用范围 | 作用 |
| :--- | :--- | :--- |
| `Ctrl + 1` ~ `Ctrl + 9` | 全局（主界面与内嵌页） | 按列表顺序打开或切换到前 9 个账号（置顶账号优先） |
| `Ctrl + K` | 主界面与内嵌页 | 搜索账号、本地 Skill 和命令，用方向键选择、回车执行 |
| `Ctrl + Alt + K` | Windows | 唤起命令面板，快捷键被占用时可改用托盘 |
| Ctrl + 反引号 | 主界面与内嵌页 | 返回本次启动中上一个使用过的账号 |
| `Ctrl + B` | 内嵌账号工作区 | 展开或收起顶部扩展工具栏 |
| `Enter` / `Esc` | 快速切号搜索面板 | 回车切换到第一个匹配账号 / Esc 关闭搜索 |

---

<details>
<summary>代理配置、安全与开发说明</summary>

## 使用指南

### 代理格式与凭据编码

手动添加代理时支持以下格式（若用户名或密码包含 `@`、`:`、空格等特殊字符，请在 URL 中使用百分号编码）：

- `http://用户名:密码@主机:端口`
- `socks5://用户名:密码@主机:端口`（新增时默认自动解析）
- `主机:端口:用户名:密码`（默认 HTTP，SOCKS5 线路请在「无协议前缀时使用」中选择 SOCKS5）
- `127.0.0.1:7890`（无认证本机 HTTP 代理）

点「深度检测」查看每一步及失败原因。检测不改绑定或历史状态。点「测出口」和「测 Muse」可分别更新出口 IP 和官网 HTTPS 检测记录。

新增 SOCKS5 线路默认先由代理解析，代理报告地址类型不支持、网络或主机不可达时改用本机 DNS，流量仍走同一代理。旧线路保持原设置，可在「编辑代理」中选择「自动」，地址留空即可保留凭据。如需避免本机查询目标域名，选择「仅由代理解析」。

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

## 从源码运行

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
│   ├── workspace.py            # 桌面命令入口、窗口操作与跨服务协调
│   ├── account_runtime.py      # 账号运行状态、线路占用与写入校验
│   ├── account_service.py      # 账号设置、代理分配与出口核对
│   ├── proxy_service.py        # 代理池管理、Clash 订阅合并与批量检测
│   ├── quota_service.py        # 额度巡检、下次调度时间、暂停与复查记录
│   ├── snapshot.py             # 配置缓存、运行状态采集、增量同步与代理敏感字段过滤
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
│       ├── main.tsx            # React 挂载入口与工作台锁
│       ├── App.tsx             # 导航、快捷键与页面组合
│       ├── *Page.tsx           # 账号、代理池、Skill 与设置页面
│       ├── EditorDialog.tsx    # 编辑、确认与导出对话框
│       ├── useWorkspace.ts     # 命令调用与操作进度
│       ├── workspaceSync.ts    # 首次加载、增量合并与旧响应过滤
│       ├── useAutoQuota.ts     # 可见性、空闲等待与自动巡检唤醒
│       ├── accountModel.ts     # 账号状态、额度时效与线路分配判断
│       ├── types.ts            # 前端共享数据类型
│       ├── skill-community.tsx # Skill 社区发现与 GitHub 仓库搜索视图
│       └── styles.css          # 浅色 / 深色双主题样式表
└── tests/
    ├── test_workspace.py       # 工作台集成测试
    ├── test_consistency.py     # 并发与恢复回归测试
    ├── test_services.py        # 服务边界与状态隔离测试
    └── test_runtime_sync.py    # 增量同步、缓存更新与巡检调度测试
```

---

## 源码开发、测试与打包

### 工作区刷新

首次加载和显式请求 `snapshot` 时返回完整数据。随后 `runtimeState` 按客户端的 `syncRevision` 返回变化的字段、账号记录和窗口状态。账号增删或排序后替换账号列表。普通页面每 8 秒检查一次，内嵌页面每 30 秒检查一次，页面隐藏时暂停轮询。工作台内的 Skill 写入会立即更新列表。外部修改的 Skill 文件在下一次周期复查时更新，复查间隔为 60 秒，到期后随下一次刷新执行。

### 日常开发与检查

```powershell
# 启动前端开发服务器（仅界面调试）
pnpm --dir frontend dev

# 前端测试、类型检查与生产构建
pnpm --dir frontend test
pnpm --dir frontend build

# 运行全量后端单元测试
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 重新生成应用图标

```powershell
.\.venv\Scripts\python.exe scripts/build_icons.py
```

### 构建 Windows 便携包和安装程序

生成便携包后，运行 `./build-installer.ps1` 生成 Windows x64 安装程序。首次构建会下载并验证微软 WebView2 离线安装程序。

确保工作区中已关闭正在运行的便携版 `MuseDesk.exe` 及其浏览器子进程后运行：

```powershell
.\.venv\Scripts\python.exe -m pip install 'pyinstaller>=6.20,<7'
.\build-windows.ps1
```

构建完成后会在 `release/MuseDesk-Windows.zip` 生成便携包，并同步更新 `release/current/MuseDesk/` 解压目录。只生成发布包时使用 `./build-windows.ps1 -PackageOnly`，可保留运行中的旧版。

发布前同步更新 `backend/updates.py`、`frontend/package.json` 和 CHANGELOG。推送对应的 `v主版本.次版本.修订号` 标签会触发 Windows 测试、构建、更新器解包验证和 GitHub Release 草稿创建。核对发行说明、ZIP 与同名 .sha256 文件后手动发布。客户端只检查已发布的稳定版本。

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

</details>
