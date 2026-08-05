# AI Token Monitor

Windows 桌面端 AI 用量与额度监测工具（个人本地助手）。常驻系统托盘，悬浮窗实时展示
DeepSeek / SiliconFlow / OpenAI / Anthropic / Qoder 等平台的余额、额度、Token 用量与预算。

## 特性

- **悬浮窗 + 系统托盘**：可拖动、边缘吸附、始终置顶、可锁定位置、紧凑模式。
- **多平台适配**：每个平台独立 Provider，错误统一映射为状态（认证失败 / 限流 / 离线 / 部分可用…）。
- **安全**：API Key 只存系统凭据库（Windows Credential Locker），绝不写入 `settings.json` 或日志（日志自动脱敏）。
- **本地缓存**：刷新失败保留上次有效值，不会因一次网络抖动而清零。
- **使用统计**：每次刷新自动记录各账户的主指标（余额 / 额度 / 用量 / Token），可在「使用统计」窗口按时间段（1 小时 ~ 30 天或自定义）查看数值趋势与每次刷新的区间用量，直观体现任意时间段内每个时间点的使用量。历史本地保存，可一键清除。
- **Qoder**：仅 Teams/Enterprise 官方 OpenAPI 为正式自动数据源；个人账户采用手动录入模式，不抓取网页、不读取 Cookie / 本地存储 / CLI Token。

## 架构

分层（依赖单向向下，严禁反向依赖，严禁在 domain / application 层 import PySide6）：

```
presentation (PySide6 + qasync)  窗口 / 卡片 / 设置 / 托盘 / 主题 / 行为
        │ 调用
application                       refresh / registry / snapshot 服务 + commands
        │ 调用
infrastructure                    http / settings / secret / cache / logging / autostart / providers
        │ 调用
domain                            models / enums / errors / calculations / protocols / config（纯 Python）
```

## 运行（开发）

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m ai_token_monitor          # 普通启动
.\.venv\Scripts\python.exe -m ai_token_monitor --background   # 后台启动（配合开机自启）
```

## 测试

```powershell
.\scripts\test.ps1        # 自动设置 QT_QPA_PLATFORM=offscreen
```

- `tests/unit`：domain / infrastructure / providers（respx 模拟 HTTP）。
- `tests/integration`：刷新编排端到端。
- `tests/ui`：PySide6 冒烟测试（需 `pytest-qt`）。

## 打包（Release）

```powershell
.\scripts\build.ps1       # 类型检查 + lint + 测试 + PyInstaller
```

产物：`dist/AiTokenMonitor/AiTokenMonitor.exe`，再用 `packaging/installer.iss`（Inno Setup）生成安装包。
开机自启由程序在 Release 版本中写入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`。

## 各平台数据源

| 平台 | 数据源 | 说明 |
|------|--------|------|
| DeepSeek | `GET /user/balance` | 真实余额，不折算为 Token |
| SiliconFlow | `GET /v1/user/info` | 多字段容错解析 |
| OpenAI | Usage API + Costs API | 组织用量/花费，需管理密钥 |
| Anthropic | Admin usage_report + cost_report | 需 Admin API Key |
| Qoder (Teams) | `GET /v1/organizations/{org}/members/{member}/quota` | 官方 OpenAPI |
| Qoder (个人) | 手动录入 | 官方个人用量 API 未开放，绝不抓取 |
| Codex | OpenAI Usage/Costs API | 复用 OpenAI 接口；仅从 ~/.codex/config.toml 自动发现非敏感字段，**绝不读取本地 API Key** |
| 自定义 | 用户配置的 HTTPS 接口 | 仅 HTTPS（localhost 除外） |

详见 `AGENTS.md` 与开发规范 `AI-Token-Monitor-Python-Development-Guide-v2.0.md`。
