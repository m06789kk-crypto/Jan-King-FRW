# DSH Control Hub 使用教程与操作思路

> 版本：v0.1.0 ｜ 适用：Windows 10/11 ｜ 配套 DSH（DeepSeek Harness）+ Electron 桌面端
> 源码位置：`D:\king\dsh-control-hub`

---

## 目录

1. [这个平台到底是什么](#1-这个平台到底是什么)
2. [核心设计思路（为什么这样设计）](#2-核心设计思路为什么这样设计)
3. [架构与数据流向](#3-架构与数据流向)
4. [安装与启动](#4-安装与启动)
5. [第一次配置：把 DSH 接进来](#5-第一次配置把-dsh-接进来)
6. [白名单与权限模型](#6-白名单与权限模型)
7. [11 个 MCP 工具速查](#7-11-个-mcp-工具速查)
8. [四个内置驱动的用法](#8-四个内置驱动的用法)
9. [典型操作思路（手把手）](#9-典型操作思路手把手)
10. [安全机制与急停](#10-安全机制与急停)
11. [审计日志](#11-审计日志)
12. [操作规范（必须遵守）](#12-操作规范必须遵守)
13. [常见问题排查](#13-常见问题排查)

---

## 1. 这个平台到底是什么

**一句话**：DSH Control Hub 是一个跑在你本机的「局部受控软件自动化网关」。它让 DSH（AI 助手）能够**只操作你在白名单里明确授权的软件**，并且**只能在这些软件允许的目录范围内**读写文件。

它解决的核心矛盾是：

| 没有它 | 有了它 |
| --- | --- |
| AI 想让 Blender 建模，得靠人肉复制脚本 | AI 直接调 `hub_blender_run` 跑 bpy 脚本 |
| AI 想剪视频，得手动开剪映 | AI 直接生成剪映草稿工程 |
| AI 能碰你整台电脑，风险不可控 | **白名单 + 目录边界 + 权限分级 + 全局急停** 四重锁 |
| 操作无记录，出错查不到 | 每一次调用都进审计日志 |

**它不是**：不是远程桌面、不是按键精灵、不是绕过任何软件限制的破解工具。它只做一件事——**把「已授权的操作」安全地转发给「已授权的软件」**。

---

## 2. 核心设计思路（为什么这样设计）

整个平台围绕四个字：**白 · 界 · 级 · 停**。

### 2.1 白（白名单准入）

只有写进 `data/hub-config.json` 的 `apps[]` 里的软件才存在。不在名单里的进程，平台**根本看不见**：

- `hub_list_windows` 只枚举白名单进程（`match_allowed_app` 按 exe 路径匹配）。
- 任何 `appId` 不在名单里，直接抛错：`未在白名单中找到软件 ID`。
- 窗口句柄（HWND）会被二次校验（`verify_hwnd_allowed`），防止 AI 拿一个别的程序的句柄来操作。

### 2.2 界（目录边界 allowedDirs）

每个软件都有自己的 `allowedDirs` 数组。所有文件路径都要过 `assertPathAllowed()`：

```
规范化路径 → 判断是否等于某个 allowedDir 或以其开头（含分隔符）
  → 通过：返回 resolved 绝对路径
  → 不通过：抛「路径越界拦截」
```

这样即使 AI 想读 `C:\Users\00\.ssh\id_rsa`，只要该目录不在白名单软件的 `allowedDirs` 里，就会被拦下。

### 2.3 级（权限分级 PermissionLevel）

四级权限，从低到高：

| 级别 | 含义 | 能做什么 |
| --- | --- | --- |
| `disabled` | 已禁用 | 完全不参与，`hub_list_apps` 默认不显示 |
| `readonly` | 只读 | 只能看窗口、截图、读文件 |
| `script_cli` | 脚本/CLI | 可执行脚本、命令行渲染（如 Office 引擎） |
| `full_scoped` | 完全受控 | 上述全部 + 启动/关闭进程 + 窗口交互（点击/输入/热键） |

每次工具调用都会 `requireApp(cfg, appId, minPermission)` 校验，权限不够直接拒绝。

### 2.4 停（全局急停 Emergency Stop）

- 界面顶部有「全局急停」开关，快捷键默认 `Ctrl+Shift+F12`。
- 一旦触发：`emergencyPaused = true`，并 `tracker.killAll()` **杀掉所有由平台启动的子进程**。
- 之后任何 AI 调用都会被 `assertNotPaused()` 拦截，直到人工点「立即恢复」。

### 2.5 为什么用 MCP（而不是自定义协议）

平台内置一个 **Streamable HTTP MCP Server**（默认 `http://127.0.0.1:18765/mcp`），用 Bearer Token 鉴权。DSH 通过 cordis patch 插入一条 `@deepseek-ai/dsh-mcp-client` 配置即可直连。好处：

- 工具定义标准化，AI 天然知道怎么调。
- 断线自动重连（`initialDelayMs 500 → maxDelayMs 15000`，最多 20 次）。
- 与 DSH 解耦，换客户端也能用。

---

## 3. 架构与数据流向

```
┌─────────────────────────────────────────────────────────┐
│  DSH (AI 助手)                                          │
│    └─ cordis.patch.yml 插入 mcp-dsh-control-hub          │
└───────────────────────┬─────────────────────────────────┘
                        │ Streamable HTTP + Bearer Token
                        ▼
┌─────────────────────────────────────────────────────────┐
│  DSH Control Hub (Electron 主进程)                       │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────┐  │
│  │ MCP Server   │→ │ security.ts  │→ │ drivers/*     │  │
│  │ 11 个工具    │  │ 白/界/级/停  │  │ 剪映/Blender/ │  │
│  └──────────────┘  └──────────────┘  │ AE/Office     │  │
│         │                            └───────┬───────┘  │
│         ▼                                    ▼          │
│  ┌──────────────┐                   ┌────────────────┐  │
│  │ audit.ts     │                   │ python-bridge  │  │
│  │ 审计日志     │                   │ win_control.py │  │
│  └──────────────┘                   │ office_worker.py│ │
│                                     └────────────────┘  │
│  ┌──────────────────────────────────────────────────┐   │
│  │ store.ts → data/hub-config.json (唯一配置源)     │   │
│  └──────────────────────────────────────────────────┘   │
└───────────────────────┬─────────────────────────────────┘
                        │ 启动子进程 / Win32 API / UIA
                        ▼
┌─────────────────────────────────────────────────────────┐
│  目标软件：剪映专业版 / Blender 5.2 / AE 2026 / Office   │
└─────────────────────────────────────────────────────────┘
```

**关键设计：所有配置只有一个源** —— `data/hub-config.json`。界面改配置 → 写文件 → 广播 `configChanged` → 主进程与 MCP 都用最新值。没有第二份状态，避免不一致。

---

## 4. 安装与启动

### 4.1 环境要求

- Windows 10/11
- Node.js（平台自带运行时：`C:\Users\00\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node`）
- Python 3（平台自带：`...\dependencies\python\python.exe`）
- 目标软件已安装（剪映 / Blender / AE / Office）

### 4.2 首次启动

双击 `start.bat`，它会：

1. 设置 `NODE_BIN` / `PNPM_MJS` 到 DSH 自带运行时。
2. 若 `dist-main\main\index.js` 不存在，先 `pnpm run build`（tsc + vite）。
3. 用 `node_modules\electron\dist\electron.exe --no-sandbox --user-data-dir=...\data\userdata .` 启动。

### 4.3 手动构建

```bash
cd D:\king\dsh-control-hub
pnpm install
pnpm run build        # tsc -p tsconfig.main.json && vite build
pnpm run start:fast   # 跳过构建直接 electron .
```

### 4.4 界面五个区

| 区域 | 作用 |
| --- | --- |
| 顶部状态条 | MCP 地址、Token、急停开关、已启用软件数 |
| 白名单软件与权限边界 | 增删改软件、exe 路径、allowedDirs、权限级别 |
| 受控软件窗口监控 | 实时列出白名单进程窗口，可局部截图预览 |
| DSH AI 实时操作审计日志 | 每次工具调用的时间/工具/状态/耗时/摘要 |
| DSH 一键接入配置 | 显示 MCP URL、Token、patch 路径，一键写入 DSH |

---

## 5. 第一次配置：把 DSH 接进来

### 步骤

1. **确认白名单**：在「白名单软件与权限边界」里检查每个软件的 `exePath` 是否正确（`hub_list_apps` 里 `exeExists: true` 才算 OK）。
2. **确认 allowedDirs**：把要读写的目录加进去（如 `D:\king`）。**不要**把整个 `C:\` 加进去。
3. **确认 patch 路径**：默认 `C:\Users\00\.dsh\profiles\desktop\cordis.patch.yml`。
4. **点「一键接入」**（对应 IPC `hub:installToDsh`）：会往 patch 文件插入：

```yaml
- insert:
    - id: mcp-dsh-control-hub
      name: "@deepseek-ai/dsh-mcp-client"
      config:
        serverName: control_hub
        transport: streamable-http
        url: http://127.0.0.1:18765/mcp
        headers:
          Authorization: Bearer <authToken>
        toolCallTimeoutMs: 180000
        reconnect:
          enabled: true
          initialDelayMs: 500
          maxDelayMs: 15000
          maxAttempts: 20
```

5. **重启 DSH**，让它加载新 patch。
6. 在 DSH 里问一句「列出你能控制的软件」，若能返回 `hub_list_apps` 的结果即接通。

### 验证连通

- 平台状态栏 `mcpRunning: true`、`dshConnectedInPatch: true`。
- DSH 侧能看到 `control_hub` 的 11 个工具。

---

## 6. 白名单与权限模型

### 6.1 每个软件的字段

| 字段 | 说明 |
| --- | --- |
| `id` | 唯一英文 ID（如 `blender`），AI 用它调用 |
| `name` | 显示名 |
| `driver` | 驱动类型：`jianying` / `blender` / `after_effects` / `office` / `generic` |
| `exePath` | 主程序绝对路径 |
| `secondaryExePath` | 辅助 CLI（如 AE 的 `aerender.exe`） |
| `workingDir` | 工作目录 |
| `allowedDirs` | **允许访问的目录白名单**（核心安全边界） |
| `extraConfig` | 驱动专属配置（如剪映 `draftsDir`） |
| `permission` | `disabled` / `readonly` / `script_cli` / `full_scoped` |
| `notes` | 备注，**会展示给 AI**，帮助它理解用途 |

### 6.2 权限怎么给

- 只让 AI 看，不给改 → `readonly`
- 让 AI 跑脚本/渲染，但不给点界面 → `script_cli`
- 全流程自动化（含点击输入）→ `full_scoped`
- 暂时不用 → `disabled`（`hub_list_apps` 默认不返回）

### 6.3 添加自定义软件

用 `driver: generic` + `full_scoped`，填 exe 路径和 allowedDirs，即可通过 `hub_launch_app` / `hub_list_windows` / `hub_capture_window` / `hub_window_interact` 做通用窗口自动化。

---

## 7. 11 个 MCP 工具速查

| # | 工具 | 最低权限 | 作用 |
| --- | --- | --- | --- |
| 1 | `hub_list_apps` | 无 | 列出白名单软件、路径、权限、允许目录、运行状态 |
| 2 | `hub_launch_app` | full_scoped | 启动白名单软件（可带文件/参数） |
| 3 | `hub_close_app` | full_scoped | 关闭白名单软件（可强制） |
| 4 | `hub_list_windows` | readonly | 列出白名单进程可见窗口（HWND/标题/坐标） |
| 5 | `hub_capture_window` | readonly | 局部截图指定窗口（不截全屏） |
| 6 | `hub_inspect_ui` | readonly | 读取窗口内 UIA 控件树（按钮/输入框/坐标） |
| 7 | `hub_window_interact` | full_scoped | 在窗口内点击/双击/右键/输入/热键/滚动/按控件名点击 |
| 8 | `hub_blender_run` | script_cli | 跑 bpy 脚本（建模/材质/渲染，前台或 headless） |
| 9 | `hub_ae_run` | script_cli | aerender 渲染 或 ExtendScript(.jsx) 自动化 |
| 10 | `hub_jianying_draft` | script_cli | 列出/查看/创建剪映草稿工程 |
| 11 | `hub_office_doc` | script_cli | 读/生成/更新 Word/Excel/PPT |

> 所有工具都受 `allowedDirs` 约束；所有调用都进审计日志。

---

## 8. 四个内置驱动的用法

### 8.1 Blender 驱动（`hub_blender_run`）

参数：

| 参数 | 说明 |
| --- | --- |
| `appId` | 固定 `blender` |
| `blendFile` | 可选，打开的 .blend（受 allowedDirs 约束） |
| `pythonCode` | 直接执行的 bpy 代码 |
| `scriptPath` | 或指定本地 .py（受约束） |
| `background` | 默认 `true`（headless 更稳） |
| `outputDir` | 输出目录（受约束，自动创建） |
| `renderFrame` | 渲染指定帧 |
| `timeoutMs` | 默认 120000 |

要点：`pythonCode` 会写到临时目录 `dsh-control-hub-blender/blender_task_<ts>.py` 再执行；`scriptPath` 与 `outputDir` 都要过路径校验。

### 8.2 After Effects 驱动（`hub_ae_run`）

两种模式：

- `aerender`：命令行渲染，需 `projectPath` + `compName` + `outputPath`，可加 `startFrame`/`endFrame`。
- `extendscript`：提交 `.jsx`（`jsxCode` 或 `jsxPath`）做合成/图层自动化。

### 8.3 剪映驱动（`hub_jianying_draft`）

三个动作：

- `list_drafts`：列本地草稿。
- `inspect_draft`：看草稿结构（注意：剪映 6.x/11.x 加密草稿无法直接解析 JSON，会提示改用窗口操作或新建明文草稿）。
- `create_draft`：按 `mediaFiles`（video/photo/audio）+ `subtitles`（text/startSec/durationSec）+ 画布 `width/height/fps` 生成新草稿，写完剪映直接可见。

### 8.4 Office 驱动（`hub_office_doc`）

五个动作：`inspect` / `create_docx` / `append_docx` / `write_xlsx` / `create_pptx`，全部在 `allowedDirs` 内读写。

---

## 9. 典型操作思路（手把手）

### 思路 A：让 AI 在 Blender 里建一个模型并渲染

1. `hub_list_apps` 确认 `blender` 存在且 `exeExists: true`。
2. `hub_blender_run`，`background: true`，`outputDir: "D:\\king"`，`pythonCode` 里写建模脚本（保存 .blend + 渲染 PNG）。
3. 读 stdout 确认 `SAVED_BLEND` / `RENDERED` 打印。
4. 需要看效果时 `hub_list_windows` → `hub_capture_window` 截图核对。

### 思路 B：让 AI 自动剪一条视频

1. `hub_jianying_draft` + `create_draft`，传入素材与字幕时间轴。
2. `hub_launch_app` 启动剪映并打开该草稿。
3. `hub_inspect_ui` 读控件树定位「导出」按钮。
4. `hub_window_interact` 点击导出、按控件名点击、必要时 `type_text` 填文件名。

### 思路 C：批量把文档转成 PPT

1. `hub_office_doc` + `inspect` 读源文档。
2. `hub_office_doc` + `create_pptx` 按 `slides[]` 生成。
3. 全程不离开 `allowedDirs`，超限即被拦。

### 通用五步法（记住这个就够用）

```
① hub_list_apps        → 确认目标软件在不在、权限够不够
② hub_launch_app       → 需要界面时先启动
③ hub_list_windows     → 拿 HWND
④ hub_inspect_ui / hub_capture_window → 看清界面状态
⑤ hub_window_interact  → 执行点击/输入/热键
```

---

## 10. 安全机制与急停

| 机制 | 触发 | 效果 |
| --- | --- | --- |
| 白名单 | appId 不在 apps[] | 直接报错「未在白名单中找到」 |
| 目录边界 | 路径不在 allowedDirs | 「路径越界拦截」 |
| 权限分级 | 权限 < 所需级别 | 「权限不足」 |
| HWND 校验 | 句柄不属于白名单进程 | 拒绝操作 |
| 全局急停 | 界面按钮 / `Ctrl+Shift+F12` | 杀全部子进程 + 拦截所有 AI 调用 |
| 审计日志 | 每次调用 | 记录工具/状态/耗时/摘要 |

**急停后恢复**：界面点「立即恢复」再按一次热键，二者等价（都调 `toggleEmergencyPause`）。

---

## 11. 审计日志

- 内存中保留最近 **300 条**（`AuditLogger.maxEntries`）。
- 每条含：`id`、`timestamp`、`toolName`、`appId`、`status(ok/blocked/error)`、`durationMs`、`summary`、`argsPreview`。
- 界面实时推送（`hub:auditEntry` 事件）。
- 可一键清空（`hub:clearAuditLogs`）。
- 急停、恢复也会作为 `system:emergency_switch` 记录。

---

## 12. 操作规范（必须遵守）

### 12.1 配置规范

- `allowedDirs` **最小化**：只给真正要读写的目录，禁止 `C:\` 这种整盘。
- `permission` 按需给：能用 `script_cli` 就别给 `full_scoped`。
- `notes` 写清楚用途，AI 靠它判断该不该调。
- 改完配置点保存，确认 `hub_list_apps` 里 `exeExists: true`。

### 12.2 调用规范（给 AI 的约束）

1. **先 list 再动**：任何操作前先 `hub_list_apps`。
2. **路径先校验**：所有文件操作必须在 `allowedDirs` 内。
3. **可逆优先**：先备份/另存，再改原文件。
4. **单步验证**：每步做完看返回/截图，不要连发一串。
5. **失败即停**：报错先读 `errorMessage`，不要盲目重试。

### 12.3 安全红线

- **禁止**把 Token、密码写进脚本或提交到仓库。
- **禁止**用平台操作与白名单无关的进程（句柄校验会拦，但不要尝试）。
- **禁止**在未告知用户的情况下执行删除、覆盖、批量导出。
- 出现异常批量操作，立即按急停。

### 12.4 变更管理

- 改 `hub-config.json` 前先备份。
- 升级平台前先 `pnpm run build` 验证。
- patch 文件改动前确认 `dshPatchPath` 正确，避免写错 profile。

---

## 13. 常见问题排查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| DSH 看不到 control_hub 工具 | patch 未写入或未重启 DSH | 重新「一键接入」并重启 DSH |
| `未在白名单中找到软件 ID` | appId 拼错或未启用 | `hub_list_apps` 核对 |
| `路径越界拦截` | 目标不在 allowedDirs | 加目录或换路径 |
| `权限不足` | 级别不够 | 提升 permission |
| 截图黑屏 | 窗口最小化/被遮挡 | `bringToFront: true` 或先 focus |
| Blender 脚本没输出 | 脚本未 print 或路径越界 | 检查 stdout/stderr |
| 剪映草稿解析失败 | 加密草稿 | 改用窗口操作或 `create_draft` |
| 急停后无法操作 | `emergencyPaused=true` | 点「立即恢复」 |
| Python worker 超时 | 默认 30s 太短 | 调大 `timeoutMs` |

---

## 附：一句话总结

> **白名单决定「能碰什么」，allowedDirs 决定「能读写哪」，permission 决定「能做什么」，急停决定「随时能停」。** 把这四件事配好，DSH 就能安全地替你操作剪映、AE、Blender 和 Office。