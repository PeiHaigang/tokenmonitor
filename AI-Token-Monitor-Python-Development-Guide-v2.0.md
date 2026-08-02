# AI Token Monitor（Windows）Python 开发实施说明

> 文档用途：供人工开发或任意 AI 编程工具执行，作为项目初始化、编码、测试和验收依据。  
> 文档版本：2.0  
> 编制日期：2026-07-31  
> 目标平台：Windows 10 / Windows 11  
> 默认技术栈：Python 3.12、PySide6、asyncio、HTTPX

---

## 1. 任务目标

开发一个 Windows 桌面悬浮小工具，暂定名称为 **AI Token Monitor**，用于统一查看多个 AI API 提供商的：

- 当前账户余额；
- 本月 Token 用量；
- 套餐 Credits 用量及剩余额度；
- 套餐窗口重置时间；
- 本月费用；
- 按用户配置预算计算出的剩余额度；
- 最近一次刷新时间；
- 接口连接状态和错误状态。

软件应保持轻量、简洁、美观，可在桌面自由拖动，也可吸附并固定在屏幕边缘或角落。软件常驻系统托盘，支持开机启动、置顶、自动刷新和手动刷新。

本项目的重点不是调用模型，而是**读取用量、余额和费用数据并进行统一展示**。

---

## 2. 必须遵守的产品原则

### 2.1 不伪造“剩余 Token”

不同平台提供的查询能力并不一致，界面必须根据真实数据来源进行区分：

1. 平台提供真实余额接口时，显示“账户余额”。
2. 平台只提供 Usage 或 Costs 接口时，显示“本月用量”“本月费用”。
3. 用户设置月度预算后，可显示：
   - 预算；
   - 已使用；
   - 预算剩余；
   - 使用比例。
4. 只有在模型和计价方式明确时，才允许显示“预计可用 Token”。
5. 所有估算结果必须带有“预计”标识。
6. 不得将套餐、订阅或 CLI 的使用限制伪装成 API Token 余额。
7. 无法查询时显示“平台暂未提供可用查询接口”，不要显示 0。

### 2.2 第一版优先稳定，不追求平台数量

第一版必须完成：

- DeepSeek；
- SiliconFlow；
- OpenAI；
- Anthropic；
- Qoder Credits（Teams/Enterprise 官方 OpenAPI）；
- 自定义 OpenAI 兼容平台；
- 手动预算；
- 系统托盘；
- 悬浮窗；
- 设置页；
- 安全保存密钥。

Codex CLI、Claude Code、GitHub Copilot 等本地工具的套餐剩余额度，不作为第一版正式功能。Qoder 仅将 Teams/Enterprise 官方 OpenAPI 作为正式自动接入；个人账户只能提供 Usage 页面快捷入口和手动记录，除非后续官方发布个人用量 API 或稳定的机器可读 CLI 输出。

---

> **重要纠正**：Qoder Credits 与阿里云百炼千问 Token Plan 是两个独立产品。本项目的 Qoder 接入必须使用 Qoder 官方能力，不能使用阿里云 RAM、Model Studio OpenAPI 或 `sk-sp-` Key 代替。

## 3. 平台数据能力定义

### 3.1 DeepSeek

数据能力：

- 可通过官方余额接口读取账户可用状态和余额；
- 默认显示人民币或接口返回的原始币种；
- 不直接把余额换算成 Token；
- 后续可根据用户选定的单一模型和当前价格计算预计 Token。

接口：

```text
GET https://api.deepseek.com/user/balance
Authorization: Bearer {API_KEY}
```

需要解析：

```text
is_available
balance_infos[].currency
balance_infos[].total_balance
balance_infos[].granted_balance
balance_infos[].topped_up_balance
```

卡片主要显示：

```text
DeepSeek
可用余额：¥xx.xx
充值余额：¥xx.xx
赠送余额：¥xx.xx
状态：可用
```

### 3.2 SiliconFlow

数据能力：

- 通过用户信息接口读取账户余额；
- API 返回字段未来可能变化，解析器必须允许字段缺失；
- 不能因 name、email、image 等非关键字段为空而判断接口失败。

建议接口：

```text
GET https://api.siliconflow.cn/v1/user/info
Authorization: Bearer {API_KEY}
```

实现要求：

- 使用 `JsonDocument` 或自定义宽松 DTO；
- 兼容余额字段位于根节点或 `data` 节点；
- 依次尝试识别：
  - `balance`
  - `totalBalance`
  - `total_balance`
  - `chargeBalance`
  - `charge_balance`
- 无法识别余额时，保留原始响应摘要到调试日志，但不得记录 API Key；
- 设置页提供“测试连接”按钮；
- 测试成功但余额字段未知时，显示“已连接，暂无法解析余额”。

### 3.3 OpenAI

数据能力：

- 使用官方 Organization Usage API 查询 Token 用量；
- 使用 Costs API 查询费用；
- 组织级查询通常需要具有相应权限的管理密钥；
- 普通项目密钥无权限时，应给出明确提示；
- 不把 Usage API 结果描述为充值余额。

主要接口方向：

```text
GET https://api.openai.com/v1/organization/usage/completions
GET https://api.openai.com/v1/organization/costs
```

查询参数至少包含：

```text
start_time
end_time
bucket_width
```

卡片主要显示：

```text
OpenAI
本月输入：x.xx M
本月输出：x.xx M
本月费用：$xx.xx
预算剩余：$xx.xx
```

如果只配置普通 API Key，且返回 401 或 403：

```text
状态：当前密钥无 Usage/Costs 查询权限
```

不得反复重试。

### 3.4 Anthropic

数据能力：

- 使用 Admin API 获取 Usage 和 Cost 报告；
- 需要具有组织管理权限的 Admin API Key；
- 普通 Claude API Key 无法查询时，显示权限说明；
- 不把月度费用换算成官方“剩余 Token”。

主要接口方向：

```text
GET https://api.anthropic.com/v1/organizations/usage_report/messages
GET https://api.anthropic.com/v1/organizations/cost_report
```

请求头按官方要求配置：

```text
x-api-key: {ADMIN_API_KEY}
anthropic-version: {配置值}
```

卡片主要显示：

```text
Anthropic
本月输入：x.xx M
本月输出：x.xx M
本月费用：$xx.xx
预算剩余：$xx.xx
```

### 3.5 Qoder Credits

#### 3.5.1 产品和计量方式

用户提供的地址：

```text
https://qoder.com.cn/account/usage
```

是 **Qoder 登录后的个人 Usage 页面**，不是可直接调用的 API 地址。未登录访问时会跳转到登录页。

必须明确区分：

```text
Qoder Credits
├─ Qoder 自有套餐和资源计量体系
├─ 可用于 Qoder IDE、CLI、JetBrains Plugin、Web 等
└─ 单位为 Credits

阿里云百炼千问 Token Plan
├─ 阿里云 Model Studio 的独立订阅产品
└─ 与 Qoder Credits 不是同一个账户、套餐或查询接口
```

即使 Qoder 内部可选择千问模型，Qoder 的套餐额度仍属于 **Qoder Credits**，不得将其描述成“阿里云百炼千问 Token Plan”。

Qoder Credits 的消耗与以下因素有关：

- 使用的 Qoder 功能；
- 模型档位或具体模型；
- 输入与输出 Token；
- 上下文长度；
- Agent、Experts 等任务产生的多次模型调用；
- 服务端当前 Credits 倍率。

因此：

- 主单位必须显示 `Credits`；
- 不得把 Credits 直接称为 Token；
- 不得按固定比例换算剩余 Token；
- 不得硬编码某种任务固定消耗；
- 实际扣减以 Qoder 返回的实时数据为准。

#### 3.5.2 个人账户能力

Qoder 个人账户包括 Free、Pro、Pro+、Ultra 等方案。个人 Usage 页面可显示：

- 当前 Plan；
- Plan Credits；
- Add-on Credits；
- 当前订阅周期的已用和可用额度；
- Credits 获取与消耗记录；
- 到期或重置信息。

当前官方文档给出的查看方式是：

```text
Qoder 网站：Settings > Usage
Qoder IDE：右下角 Credits 用量入口
Qoder CLI：/usage
```

第一版必须按以下原则处理个人账户：

1. 不抓取 `https://qoder.com.cn/account/usage` 的 HTML。
2. 不读取或复制浏览器 Cookie、LocalStorage、SessionStorage。
3. 不复刻网页中未公开的内部请求。
4. 不自动操作登录页。
5. 不把 Qoder 客户端的私有凭据当作 API Key。
6. 不解析未经官方承诺稳定的本地缓存或数据库。
7. 不通过制造模型请求来推算剩余额度。

由于目前公开文档没有提供个人账户用量 OpenAPI，个人账户自动读取状态应标记为：

```text
官方个人用量 API 暂未开放
```

个人账户第一版可提供：

- “打开 Qoder Usage 页面”按钮；
- Plan 类型手动选择；
- 当前 Credits 手动记录；
- 手动更新时间；
- 可选的到期提醒；
- 后续官方 API 可用时平滑迁移。

Qoder CLI 虽提供 `/usage` 命令，但当前文档没有承诺 JSON、非交互或稳定输出格式，因此第一版不得通过模拟键盘、截取 TUI 文本等方式作为正式数据源。可预留 `IQoderLocalUsageReader` 实验接口，默认禁用。

#### 3.5.3 Teams/Enterprise 官方 OpenAPI

Qoder 为 Teams/Enterprise 组织提供正式 OpenAPI，可查询成员额度、用量事件、汇总和共享资源包。

官方基础地址：

```text
https://api.qoder.com
```

认证方式：

```http
Authorization: Bearer {QODER_TEAMS_API_KEY}
```

所需配置：

- Organization ID；
- Member ID；
- Teams OpenAPI Key；
- 可选显示名称。

API Key 必须由组织管理员在 Qoder 组织设置中创建：

```text
Organization Settings
→ Settings
→ Advanced
→ API keys
```

该 Key：

- 与指定组织绑定；
- 权限大致继承创建者在产品权限模型中的能力；
- 只显示一次；
- 应按最小权限和最短合理有效期创建；
- 不得写入仓库或普通配置文件；
- 必须通过 SecretStore 加密保存。

不得使用：

- Qoder 登录密码；
- 浏览器会话；
- Qoder 模型 BYOK Key；
- 阿里云 RAM AccessKey；
- 阿里云百炼 `sk-sp-` Key。

#### 3.5.4 额度查询接口

优先使用成员额度接口作为悬浮卡片的数据源：

```text
GET /v1/organizations/{organization_id}/members/{member_id}/quota
```

响应可包含：

```text
planQuota
resourcePackageQuota
totalQuota
sharedQuota
lastResetAt
nextResetAt
status
```

各额度对象中的摘要字段：

```text
quotaSummary.usedValue
quotaSummary.limitValue
quotaSummary.unit
```

计算规则：

```text
remainingValue = max(limitValue - usedValue, 0)
usagePercent = usedValue / limitValue
```

注意：

- `totalQuota` 表示 Plan Credits 与个人资源包的合计；
- `sharedQuota` 是组织共享资源包，应单独展示；
- `resourcePackageQuota` 可能不存在；
- `sharedQuota` 可能不存在；
- `status = restricted` 表示当前额度限制已经达到；
- 使用官方返回的 `nextResetAt`，不要自己按自然月猜测；
- `unit` 应验证为 `credits`，遇到未知单位进入 `Partial` 状态。

建议接口封装：

```python
from datetime import datetime
from typing import Protocol


class QoderTeamsClient(Protocol):
    async def get_member_quota(
        self,
        organization_id: str,
        member_id: str,
    ) -> "QoderMemberQuota": ...

    async def get_usage_events(
        self,
        organization_id: str,
        member_id: str,
        start: datetime | None,
        end: datetime | None,
    ) -> list["QoderUsageEvent"]: ...

    async def get_usage_summary(
        self,
        organization_id: str,
        member_id: str,
        start: datetime,
        end: datetime,
        group_by: str,
    ) -> "QoderUsageSummary": ...
```

`QoderCreditsProvider` 只依赖 `QoderTeamsClient` 协议，避免把 HTTP、分页和响应解析写入界面层。

#### 3.5.5 用量事件和汇总

成员用量事件：

```text
GET /v1/organizations/{organization_id}/members/{member_id}/usage-events
```

支持按以下维度筛选：

- 时间；
- 来源；
- 操作；
- 模型档位。

官方数据源值可能包括：

```text
IDE
CLI
JetBrains Plugin
Web
QoderWork
```

用量事件可包含：

```text
timestamp
userId
userEmail
source
operation
modelTier
credits
cost
```

解析要求：

- `userEmail` 和 `modelTier` 允许缺失；
- `credits` 使用 `decimal`；
- 允许出现退款或冲正形成的负值；
- 分页直到 `nextToken` 为空；
- 不假设存在全局 `totalCount`；
- UI 默认只显示汇总，详情页再加载事件。

成员用量汇总：

```text
GET /v1/organizations/{organization_id}/members/{member_id}/usage-summary
```

可按：

```text
source
operation
```

分组。该接口单次查询区间不得超过 7 天。需要展示更长趋势时，应拆分成不超过 7 天的区间，或通过用量事件分页后在本地聚合。

#### 3.5.6 个人和团队展示

Teams/Enterprise 自动接入卡片示例：

```text
Qoder · Pro+
3,420 / 6,000 Credits
██████░░░░ 57%
8 月 12 日重置

Add-on 剩余 1,120
共享额度剩余 2,800
```

详情页可显示：

- Plan 名称；
- Plan Credits 已用、总量和剩余；
- 个人 Add-on Credits；
- 总个人额度；
- 组织 Shared Credits；
- 当前状态；
- 上次重置时间；
- 下次重置时间；
- IDE、CLI、Web 等来源占比；
- Ask、Agent、Quest 等操作占比；
- 最近用量事件。

个人账户降级卡片示例：

```text
Qoder · 个人账户
官方个人用量 API 暂未开放
[打开 Usage 页面]
```

如果用户手动录入数据：

```text
Qoder · Pro+
剩余 3,420 Credits
手动更新 · 19:30
```

手动数据必须明确显示“手动更新”，不能伪装成实时查询。

#### 3.5.7 数据状态和降级

Provider 必须支持：

```text
未配置
个人账户仅支持手动模式
已连接
部分可用
无组织权限
Organization ID 无效
Member ID 无效
API Key 无效或过期
额度受限
请求过于频繁
网络不可达
响应格式变化
```

遇到部分能力缺失时：

- 保留已读取到的额度或重置时间；
- 将状态设为 `Partial`；
- 明确指出缺失字段；
- 不将缺失的资源包字段当作 0；
- 不自动切换到网页抓取模式。

### 3.6 自定义 OpenAI 兼容平台

很多 OpenAI 兼容平台只兼容模型调用接口，并不兼容账户余额接口，因此实现一个可配置的通用适配器。

用户可配置：

- 名称；
- 图标或缩写；
- Base URL；
- HTTP 方法；
- Usage/Balance 请求路径；
- Authorization 头名称；
- Authorization 前缀；
- JSONPath 风格字段路径；
- 币种；
- 月度预算。

第一版不必引入完整 JSONPath 库，可支持简单点路径：

```text
data.balance
balance
data.total_balance
usage.total_tokens
```

安全限制：

- 只允许 HTTPS；
- `localhost` 和 `127.0.0.1` 可允许 HTTP；
- 禁止自动读取浏览器 Cookie；
- 禁止自动扫描其他软件的密钥；
- 用户必须主动添加数据源。

---

## 4. 技术路线

### 4.1 总体选型

采用以下技术栈：

```text
Python 3.12
PySide6
qasync
HTTPX
Pydantic
platformdirs
keyring
pytest
pytest-qt
pytest-asyncio
respx
PyInstaller
```

各组件职责：

| 组件 | 用途 |
|---|---|
| Python 3.12 | 稳定的运行基线，支持类型标注和 `asyncio.TaskGroup` |
| PySide6 | Windows 桌面界面、系统托盘、窗口和多屏管理 |
| qasync | 将 Qt 事件循环与 `asyncio` 集成 |
| HTTPX | 异步 HTTP 请求、连接池、超时和代理支持 |
| Pydantic | 配置文件及第三方接口响应校验 |
| platformdirs | 获取 Windows 用户配置、缓存和日志目录 |
| keyring | 将 API Key 保存到 Windows Credential Locker |
| pytest | 单元测试 |
| pytest-qt | Qt 控件和信号测试 |
| pytest-asyncio | 异步逻辑测试 |
| respx | 模拟 HTTPX 请求和响应 |
| PyInstaller | 打包 Windows 可执行程序 |

不采用：

- Electron；
- 本地 Web 服务；
- 浏览器套壳；
- Tkinter；
- .NET/WPF；
- 在主线程中使用 `requests`；
- 用 Selenium、Playwright 或 Cookie 抓取账户网页。

选择 PySide6 的原因：

- Qt 官方 Python 绑定；
- Windows 原生窗口和系统托盘能力完整；
- 支持无边框窗口、透明度、多显示器和 DPI；
- QSS 可实现简洁美观的桌面界面；
- 后续需要时可扩展到 macOS 或 Linux。

### 4.2 Python 版本

基线：

```text
Python 3.12 x64
```

要求：

- 开发机和打包机都使用 64 位 Python；
- 不依赖系统全局 Python 环境；
- 项目使用虚拟环境；
- `pyproject.toml` 声明 `requires-python = ">=3.12,<3.14"`；
- 依赖版本通过锁文件固定；
- 升级 Python 或 PySide6 前必须重新执行完整 UI 和打包测试。

---

## 5. 项目结构

```text
ai-token-monitor/
│
├─ pyproject.toml
├─ README.md
├─ AGENTS.md
├─ .gitignore
├─ resources/
│  ├─ icons/
│  └─ providers/
│
├─ src/
│  └─ ai_token_monitor/
│     ├─ __init__.py
│     ├─ __main__.py
│     ├─ bootstrap.py
│     │
│     ├─ domain/
│     │  ├─ models.py
│     │  ├─ enums.py
│     │  ├─ errors.py
│     │  ├─ calculations.py
│     │  └─ protocols.py
│     │
│     ├─ application/
│     │  ├─ refresh_service.py
│     │  ├─ provider_registry.py
│     │  ├─ snapshot_service.py
│     │  └─ commands.py
│     │
│     ├─ infrastructure/
│     │  ├─ http_client.py
│     │  ├─ settings_store.py
│     │  ├─ secret_store.py
│     │  ├─ cache_store.py
│     │  ├─ logging_setup.py
│     │  ├─ autostart.py
│     │  └─ providers/
│     │     ├─ base.py
│     │     ├─ deepseek.py
│     │     ├─ siliconflow.py
│     │     ├─ openai.py
│     │     ├─ anthropic.py
│     │     ├─ qoder.py
│     │     └─ custom_http.py
│     │
│     └─ presentation/
│        ├─ app.py
│        ├─ viewmodels/
│        ├─ windows/
│        ├─ widgets/
│        ├─ dialogs/
│        ├─ tray/
│        ├─ themes/
│        └─ behaviors/
│
├─ tests/
│  ├─ unit/
│  ├─ integration/
│  ├─ ui/
│  └─ fixtures/
│
├─ scripts/
│  ├─ build.ps1
│  ├─ test.ps1
│  └─ package.ps1
│
└─ packaging/
   ├─ ai_token_monitor.spec
   └─ installer.iss
```

### 5.1 分层职责

#### domain

只能放置：

- 数据模型；
- 枚举；
- 计算规则；
- Provider 协议；
- 领域错误。

不得依赖：

- PySide6；
- HTTPX；
- Windows API；
- 文件系统；
- 具体第三方 SDK。

#### application

负责：

- 自动刷新编排；
- Provider 注册；
- 快照聚合；
- 缓存策略；
- 业务命令；
- 错误状态转换。

#### infrastructure

负责：

- 第三方平台 API；
- HTTP 请求；
- 配置读写；
- 密钥保存；
- 日志；
- Windows 开机启动；
- 本地缓存。

#### presentation

负责：

- PySide6 窗口和控件；
- ViewModel；
- Qt 信号；
- 主题；
- 托盘；
- 拖动、吸附和固定位置。

界面层不得直接发 HTTP 请求或读取 API Key。

---

## 6. 核心数据模型

核心快照使用不可变 `dataclass`。配置使用 Pydantic 模型。

### 6.1 ProviderSnapshot

```python
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class ProviderState(StrEnum):
    NOT_CONFIGURED = "not_configured"
    LOADING = "loading"
    AVAILABLE = "available"
    PARTIAL = "partial"
    UNAUTHORIZED = "unauthorized"
    RATE_LIMITED = "rate_limited"
    OFFLINE = "offline"
    ERROR = "error"


class MetricKind(StrEnum):
    BALANCE = "balance"
    CREDITS = "credits"
    USAGE = "usage"
    COST = "cost"
    BUDGET = "budget"
    MIXED = "mixed"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class QuotaWindow:
    window_id: str
    display_name: str
    limit: Decimal | None = None
    used: Decimal | None = None
    remaining: Decimal | None = None
    usage_percent: float | None = None
    reset_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ProviderSnapshot:
    provider_id: str
    display_name: str
    state: ProviderState
    metric_kind: MetricKind

    balance: Decimal | None = None
    currency: str | None = None

    credits_limit: Decimal | None = None
    credits_used: Decimal | None = None
    credits_remaining: Decimal | None = None
    quota_windows: tuple[QuotaWindow, ...] = field(default_factory=tuple)

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None

    period_cost: Decimal | None = None
    budget: Decimal | None = None
    remaining_budget: Decimal | None = None
    usage_percent: float | None = None

    plan_name: str | None = None
    reset_at: datetime | None = None
    updated_at: datetime | None = None
    is_estimated: bool = False

    summary: str | None = None
    error_message: str | None = None
```

规则：

- 金额和 Credits 使用 `Decimal`；
- Token 数量使用 `int`；
- 百分比可使用 `float`；
- 时间必须带时区；
- 未返回的值用 `None`，不能自动填 0；
- Provider 不得把原始 JSON 直接传给界面。

### 6.2 Provider 配置

```python
from typing import Any, Literal
from pydantic import BaseModel, Field, HttpUrl


class ProviderConfig(BaseModel):
    id: str
    provider_type: str
    display_name: str
    enabled: bool = True

    base_url: HttpUrl | None = None
    organization_id: str | None = None
    member_id: str | None = None

    monthly_budget: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None

    options: dict[str, Any] = Field(default_factory=dict)
    secret_reference: str | None = None


class AppSettings(BaseModel):
    refresh_interval_minutes: int = Field(default=5, ge=1, le=60)
    theme: Literal["system", "light", "dark"] = "system"
    compact_mode: bool = False
    always_on_top: bool = True
    lock_position: bool = False
    dock_position: Literal[
        "free", "top_left", "top_right", "bottom_left", "bottom_right"
    ] = "free"
    opacity: float = Field(default=0.96, ge=0.70, le=1.0)
    start_with_windows: bool = False
    providers: list[ProviderConfig] = Field(default_factory=list)
```

---

## 7. Provider 协议设计

```python
from datetime import datetime
from typing import Protocol


class UsageProvider(Protocol):
    provider_type: str

    async def test_connection(
        self,
        config: ProviderConfig,
    ) -> "ConnectionResult":
        ...

    async def get_snapshot(
        self,
        config: ProviderConfig,
        period_start: datetime,
        period_end: datetime,
    ) -> ProviderSnapshot:
        ...
```

Provider 实现：

```text
DeepSeekProvider
SiliconFlowProvider
OpenAIProvider
AnthropicProvider
QoderCreditsProvider
CustomHttpProvider
```

Provider 注册表：

```python
class ProviderRegistry:
    def __init__(self, providers: list[UsageProvider]) -> None:
        self._providers = {
            provider.provider_type: provider
            for provider in providers
        }

    def get(self, provider_type: str) -> UsageProvider:
        try:
            return self._providers[provider_type]
        except KeyError as exc:
            raise ValueError(f"Unknown provider: {provider_type}") from exc
```

要求：

- Provider 不引用 PySide6；
- Provider 不弹窗；
- Provider 返回统一快照或领域错误；
- 原始接口错误必须映射为明确状态；
- 每个平台的响应 DTO 单独定义；
- 不使用一个万能字典承载所有平台数据。

---

## 8. 异步和 HTTP 设计

### 8.1 Qt 与 asyncio

使用 `qasync` 将 Qt 事件循环和 `asyncio` 合并。

启动入口示例：

```python
import asyncio
import sys

from PySide6.QtWidgets import QApplication
from qasync import QEventLoop

from ai_token_monitor.bootstrap import create_application


def main() -> int:
    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)

    event_loop = QEventLoop(qt_app)
    asyncio.set_event_loop(event_loop)

    application = create_application(qt_app)

    with event_loop:
        event_loop.create_task(application.start())
        event_loop.run_forever()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

禁止：

- 在 Qt 主线程中调用 `asyncio.run()`；
- 在按钮事件中使用阻塞网络请求；
- 为每个请求创建新的事件循环；
- 使用 `time.sleep()`；
- 在 Provider 内启动不可管理的后台线程。

### 8.2 HTTPX Client

整个程序共享一个 `httpx.AsyncClient`。

建议配置：

```python
import httpx

client = httpx.AsyncClient(
    timeout=httpx.Timeout(15.0, connect=8.0),
    follow_redirects=False,
    trust_env=True,
    limits=httpx.Limits(
        max_connections=20,
        max_keepalive_connections=10,
    ),
    headers={
        "User-Agent": "AiTokenMonitor/0.1.0",
        "Accept": "application/json",
    },
)
```

要求：

- 程序退出时执行 `await client.aclose()`；
- 支持系统代理；
- 不关闭 TLS 验证；
- 默认不跟随重定向，平台明确需要时单独开启；
- API Key 只放请求头；
- 响应体设大小上限；
- 不记录完整 Authorization；
- 不在重试中重复提交非幂等请求。

### 8.3 并发刷新

使用 `asyncio.TaskGroup` 并行刷新多个 Provider。

```python
async def refresh_all(configs: list[ProviderConfig]) -> None:
    async with asyncio.TaskGroup() as group:
        for config in configs:
            if config.enabled:
                group.create_task(refresh_one(config))
```

刷新规则：

1. 启动后先显示缓存，1 秒后首次刷新；
2. 默认每 5 分钟刷新；
3. 同一 Provider 不允许重复并发；
4. 手动刷新可取消旧任务后立即执行；
5. 401/403 后暂停该 Provider 自动刷新，直到配置变化；
6. 429 根据 `Retry-After` 或指数退避处理；
7. 网络故障保留上次成功快照；
8. 关闭程序时取消所有未完成任务；
9. Provider 失败不得取消其他 Provider 的正常结果；
10. 所有取消都要正确处理 `asyncio.CancelledError`。

建议为每个 Provider 保存一个 `asyncio.Lock`。

---

## 9. 配置、缓存和密钥

### 9.1 目录

通过 `platformdirs` 获取路径，不手工拼接 `%APPDATA%`。

建议：

```python
from platformdirs import PlatformDirs

dirs = PlatformDirs(
    appname="AiTokenMonitor",
    appauthor="Haiyue",
    roaming=False,
    ensure_exists=True,
)
```

用途：

```text
config_dir/settings.json
cache_dir/snapshots.json
log_dir/ai-token-monitor.log
data_dir/其他持久数据
```

### 9.2 普通配置

配置文件使用 UTF-8 JSON。

要求：

- Pydantic 校验；
- 原子写入；
- 先写临时文件再 `replace()`；
- 配置损坏时自动备份；
- 使用默认配置继续启动；
- 不因配置错误阻止打开设置页；
- 配置文件中不得出现任何密钥。

### 9.3 密钥存储

通过 `keyring` 访问 Windows Credential Locker。

```python
import keyring


SERVICE_NAME = "AiTokenMonitor"


def set_secret(reference: str, value: str) -> None:
    keyring.set_password(SERVICE_NAME, reference, value)


def get_secret(reference: str) -> str | None:
    return keyring.get_password(SERVICE_NAME, reference)


def delete_secret(reference: str) -> None:
    try:
        keyring.delete_password(SERVICE_NAME, reference)
    except keyring.errors.PasswordDeleteError:
        pass
```

安全要求：

- 不在 `settings.json` 保存密钥；
- 设置页只显示掩码；
- 不提供“显示完整密钥”按钮；
- 日志不得出现密钥；
- 异常文本不得包含请求头；
- 删除 Provider 时询问是否同时删除凭据；
- 如果系统 Keyring 不可用，禁止静默改用明文文件；
- 可提示用户“当前系统无法安全保存密钥，只允许本次会话使用”。

### 9.4 本地缓存

缓存最近一次成功快照：

```text
snapshots.json
```

不得缓存：

- API Key；
- Cookie；
- Authorization；
- 邮箱；
- 组织内部敏感标识；
- 完整原始响应。

缓存应包含：

- Provider ID；
- 统一快照；
- 成功时间；
- 缓存版本。

---

## 10. 界面设计规范

### 10.1 视觉目标

界面应像一个正式 Windows 桌面小工具，而不是后台管理页面。

推荐参数：

```text
主窗口宽度：300～320 px
紧凑模式高度：90～190 px
展开模式最大高度：540 px
圆角：14 px
内容边距：12 px
卡片间距：8 px
默认透明度：0.96
动画时长：120～180 ms
```

字体：

```text
Microsoft YaHei UI
Segoe UI Variable
```

禁止：

- 高饱和大渐变；
- 复杂玻璃特效；
- 过多边框；
- 闪烁；
- 过密表格；
- 每张卡片使用不同风格；
- 大量 Emoji 充当正式图标。

### 10.2 PySide6 实现

主窗口使用：

```python
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

window.setWindowFlags(
    Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.Tool
    | Qt.WindowType.WindowStaysOnTopHint
)
window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
```

注意：

- 圆角通过内部容器和 QSS 实现；
- 阴影使用轻量 `QGraphicsDropShadowEffect`；
- 不在大量子控件上添加阴影；
- UI 资源集中在 QSS 和主题变量中；
- 不在 Python 代码中散落颜色常量。

主题变量至少包括：

```text
windowBackground
cardBackground
cardHover
primaryText
secondaryText
accent
success
warning
danger
divider
progressTrack
```

### 10.3 主窗口

```text
┌────────────────────────────┐
│ AI Usage             ●  ↻  │
│ 所有平台正常 · 14:30       │
├────────────────────────────┤
│ DeepSeek                   │
│ ¥86.42              可用   │
│ 充值 ¥80.00 · 赠送 ¥6.42  │
├────────────────────────────┤
│ Qoder · Pro+               │
│ 3,420 / 6,000 Credits      │
│ ██████░░░░ 57%             │
│ 8 月 12 日重置             │
├────────────────────────────┤
│ OpenAI                     │
│ $12.63 / $50.00            │
│ █████░░░░░ 25%             │
│ 2.43M tokens               │
├────────────────────────────┤
│ 设置     紧凑模式     隐藏 │
└────────────────────────────┘
```

每张 Provider 卡片只突出一个主指标：

1. 真实余额；
2. Credits 剩余；
3. 预算剩余；
4. 本月费用；
5. Token 用量；
6. 连接状态。

辅助信息最多两行，更多信息放详情弹层。

### 10.4 紧凑模式

```text
DeepSeek  ¥86.42
Qoder     57%
OpenAI    25%
Silicon   ¥32.18
```

要求：

- 双击标题切换；
- 设置持久化；
- 保持可拖动；
- 悬停后显示刷新和设置按钮；
- 状态异常时显示小圆点和简短提示；
- 不因数字位数变化频繁改变窗口宽度。

### 10.5 状态体验

空状态：

```text
尚未添加数据源
添加一个提供商开始监控
[添加提供商]
```

刷新已有数据时：

- 保留旧数值；
- 刷新按钮轻微旋转；
- 显示“正在更新”；
- 不清空卡片；
- 不弹出阻塞对话框。

---

## 11. 窗口行为

### 11.1 拖动

只允许标题空白区拖动。

实现方式：

- `mousePressEvent` 记录全局坐标；
- `mouseMoveEvent` 更新窗口位置；
- `mouseReleaseEvent` 执行吸附；
- 按钮和输入控件区域不得触发拖动。

### 11.2 边缘吸附

释放鼠标时，窗口距离当前屏幕可用工作区边缘小于 20 px 自动吸附。

通过：

```python
screen = QGuiApplication.screenAt(cursor_position)
geometry = screen.availableGeometry()
```

必须支持：

- 多显示器；
- 副屏负坐标；
- 任务栏位于任意边；
- DPI 缩放；
- 分辨率改变；
- 显示器拔插。

### 11.3 固定和锁定

位置模式：

```text
自由位置
左上角
右上角
左下角
右下角
```

要求：

- 固定边距默认 16 px；
- 锁定后禁止拖动；
- 托盘菜单可解除锁定；
- 显示器变化后将窗口修正回可见区域；
- 保存屏幕名称、相对位置和绝对位置作为恢复参考。

### 11.4 系统托盘

使用 `QSystemTrayIcon`。

菜单：

```text
显示/隐藏
立即刷新
紧凑模式
始终置顶
锁定位置
开机启动
设置
退出
```

关闭按钮默认隐藏到托盘，不退出进程。

只有以下操作真正退出：

- 托盘“退出”；
- 设置页“退出程序”。

退出流程：

1. 停止刷新计时器；
2. 取消异步任务；
3. 关闭 HTTPX Client；
4. 保存窗口状态；
5. 隐藏托盘；
6. 退出 Qt 应用。

### 11.5 开机启动

Windows 使用当前用户注册表：

```text
HKCU\Software\Microsoft\Windows\CurrentVersion\Run
```

使用标准库 `winreg` 实现，不需要管理员权限。

要求：

- 仅 Release 打包程序开放该选项；
- 开发环境不自动写注册表；
- 路径包含空格时正确加引号；
- 程序位置变化后自动更新；
- 卸载时清理；
- 启动参数使用 `--background`，避免开机后强制弹窗。

---

## 12. 设置页

设置页使用独立标准窗口，左侧导航：

```text
常规
提供商
显示
安全
关于
```

### 12.1 常规

- 自动刷新间隔；
- 开机启动；
- 启动后隐藏；
- 网络超时；
- 系统代理；
- 失败通知；
- 语言预留；
- 打开日志目录。

刷新间隔：

```text
最小 1 分钟
默认 5 分钟
最大 60 分钟
```

### 12.2 提供商

支持：

- 新增；
- 编辑；
- 启用和停用；
- 排序；
- 删除；
- 测试连接；
- 设置预算；
- 选择主显示指标。

测试连接结果：

```text
连接成功
认证失败
权限不足
额度不足
请求过于频繁
网络不可达
响应格式无法识别
平台未提供自动查询能力
```

Qoder 需提供两种模式：

```text
Teams/Enterprise 自动模式
个人账户手动模式
```

个人模式仅保存用户手动输入的 Credits 和重置时间，并提供打开 Usage 页按钮。

### 12.3 显示

- 深色；
- 浅色；
- 跟随系统；
- 紧凑模式；
- 窗口透明度；
- 固定位置；
- 始终置顶；
- 最后更新时间；
- 金额小数位；
- Provider 排序。

### 12.4 安全

- 删除单个 Provider 凭据；
- 清除全部凭据；
- 清除缓存；
- 打开数据目录；
- 启用脱敏调试日志；
- 查看安全说明。

---

## 13. 预算和用量计算

```python
from decimal import Decimal


def calculate_remaining_budget(
    budget: Decimal | None,
    cost: Decimal | None,
) -> tuple[Decimal | None, float | None]:
    if budget is None or cost is None or budget <= 0:
        return None, None

    remaining = max(budget - cost, Decimal("0"))
    percent = float(cost / budget * Decimal("100"))
    return remaining, percent
```

规则：

- 金额使用 `Decimal`；
- 未设置预算不显示预算剩余；
- 超预算时单独显示超出金额；
- 月度周期按本地时区；
- 平台返回重置时间时，以平台时间为准；
- Token 总量仅在官方定义允许时相加；
- Credits 不换算为 Token；
- 估算值必须带“预计”；
- 缺失数据不得按 0 处理。

---

## 14. 错误处理和日志

### 14.1 领域错误

定义明确异常：

```python
class ProviderError(Exception):
    pass


class UnauthorizedError(ProviderError):
    pass


class PermissionDeniedError(ProviderError):
    pass


class RateLimitedError(ProviderError):
    retry_after_seconds: float | None = None


class ResponseFormatError(ProviderError):
    pass


class NetworkUnavailableError(ProviderError):
    pass
```

界面只显示简短信息：

```text
认证失败
权限不足
网络不可达
请求过于频繁
数据格式已变化
```

详情页可以显示：

- HTTP 状态码；
- 时间；
- 建议处理；
- 重试按钮；
- 脱敏后的错误编号。

不得向普通用户展示堆栈。

### 14.2 日志

使用 Python 标准库 `logging` 和 `RotatingFileHandler`。

规则：

```text
单文件最大 2 MB
最多保留 7 个文件
Release 默认 INFO
调试响应需主动开启
```

必须脱敏：

- Authorization；
- API Key；
- Cookie；
- Access Token；
- 邮箱；
- Organization ID；
- Member ID；
- 查询参数中的敏感值。

日志过滤器应在写文件前执行，而不是写入后再处理。

---

## 15. Presentation Model 约束

Python 版本不强制照搬 WPF MVVM，采用：

```text
View
ViewModel / Presentation Model
Application Service
Domain
Infrastructure
```

ViewModel 可继承 `QObject`，通过 Signal 通知界面。

```python
from PySide6.QtCore import QObject, Signal


class ProviderCardViewModel(QObject):
    changed = Signal()
    refresh_started = Signal()
    refresh_finished = Signal()

    def __init__(self, provider_id: str) -> None:
        super().__init__()
        self.provider_id = provider_id
        self.snapshot: ProviderSnapshot | None = None

    def apply_snapshot(self, snapshot: ProviderSnapshot) -> None:
        self.snapshot = snapshot
        self.changed.emit()
```

主要 ViewModel：

```text
MainWindowViewModel
ProviderCardViewModel
SettingsViewModel
ProviderEditorViewModel
AboutViewModel
```

禁止：

- Widget 直接调用 Provider；
- ViewModel 直接打开配置文件；
- 全局可变单例；
- 在 Signal 回调里阻塞；
- `except Exception: pass`；
- 未跟踪的 `asyncio.create_task()`；
- 在业务层依赖 Qt 控件。

可在窗口 Behavior 中保留：

- 拖动；
- DPI；
- 托盘；
- 屏幕吸附；
- 系统主题检测。

---

## 16. 测试要求

### 16.1 单元测试

至少覆盖：

- DeepSeek 正常余额；
- DeepSeek 多币种；
- SiliconFlow 宽松字段；
- OpenAI Usage/Costs 聚合；
- Anthropic Usage/Costs 聚合；
- Qoder Plan、Add-on、Total 和 Shared Credits；
- Qoder `restricted` 状态；
- Qoder 用量事件分页；
- Qoder 负 Credits 冲正；
- 自定义字段路径；
- 401、403、404、429；
- 超时；
- 无效 JSON；
- 响应过大；
- 预算计算；
- 月份边界；
- 配置损坏恢复；
- Keyring 不可用；
- 缓存版本迁移；
- 日志脱敏。

HTTP 测试使用 `respx`，禁止访问真实外网。

### 16.2 UI 测试

使用 `pytest-qt`：

- 主窗口创建；
- 紧凑模式切换；
- Provider 卡片状态；
- 空状态；
- 刷新状态；
- 设置保存；
- Signal 更新；
- 关闭窗口隐藏到托盘；
- 锁定位置后不可拖动；
- 错误提示不泄露密钥。

`pytest.ini`：

```ini
[pytest]
qt_api = pyside6
asyncio_mode = auto
```

### 16.3 手工测试

必须验证：

- Windows 10；
- Windows 11；
- 100%、125%、150%、200% DPI；
- 双显示器；
- 副屏位于主屏左侧；
- 任务栏位于顶部或侧面；
- 休眠恢复；
- 网络断开和恢复；
- 系统代理；
- API Key 失效；
- Keyring 不可用；
- 分辨率变化；
- 深浅主题；
- 开机启动；
- 安装和卸载；
- 免 Python 环境运行。

---

## 17. 性能要求

- 空闲内存目标低于 180 MB；
- 空闲 CPU 接近 0；
- 默认每 5 分钟刷新；
- 不进行秒级轮询；
- 主线程不得执行网络或磁盘重任务；
- 启动后 1 秒内显示窗口或缓存；
- 托盘隐藏后停止无意义动画；
- Provider 并发刷新数量受控；
- 退出后不得残留 Python 进程；
- 不运行浏览器内核；
- 不启动本地服务器。

Python 版本打包后体积可能明显大于 .NET 单文件，这是可接受的，但必须优先保证启动稳定和安全。

---

## 18. 开发环境和依赖

### 18.1 pyproject.toml

示例：

```toml
[build-system]
requires = ["setuptools>=75", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "ai-token-monitor"
version = "0.1.0"
description = "Windows desktop AI usage and credits monitor"
requires-python = ">=3.12,<3.14"
dependencies = [
    "PySide6",
    "qasync",
    "httpx",
    "pydantic>=2",
    "platformdirs",
    "keyring",
]

[project.optional-dependencies]
dev = [
    "pytest",
    "pytest-qt",
    "pytest-asyncio",
    "pytest-cov",
    "respx",
    "ruff",
    "mypy",
    "types-keyring",
    "pyinstaller",
]

[project.scripts]
ai-token-monitor = "ai_token_monitor.__main__:main"

[tool.pytest.ini_options]
qt_api = "pyside6"
asyncio_mode = "auto"
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.mypy]
python_version = "3.12"
strict = true
```

具体版本由开发时生成的锁文件固定，不在任务文档里长期硬编码。

### 18.2 初始化命令

PowerShell：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy src
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ai_token_monitor
```

也可使用 `uv`、Poetry 或其他环境工具，但仓库必须保留标准 `pyproject.toml`，不能只依赖某个 AI 开发工具的私有运行环境。

---

## 19. 打包与发布

使用 PyInstaller。

第一版优先：

```text
--onedir
--windowed
```

理由：

- 启动速度更稳定；
- 排查缺失资源更容易；
- PySide6 插件收集更可靠；
- 杀毒软件误报通常少于 onefile；
- 程序更新更容易处理。

稳定后可额外提供 `--onefile` 版本。

示例命令：

```powershell
.\.venv\Scripts\pyinstaller.exe `
  --noconfirm `
  --clean `
  --windowed `
  --onedir `
  --name AiTokenMonitor `
  --icon resources\icons\app.ico `
  --add-data "resources;resources" `
  src\ai_token_monitor\__main__.py
```

正式构建使用 `.spec` 文件。

发布物：

```text
AiTokenMonitor-portable.zip
AiTokenMonitor-setup.exe
SHA256SUMS.txt
README.md
```

安装器可使用 Inno Setup。

要求：

- 打包必须在 Windows 上执行；
- 程序无需预装 Python；
- 图标、QSS 和 Provider 资源必须包含；
- 不包含测试文件和开发日志；
- 安装和免安装版不得共用冲突配置；
- 卸载时询问是否保留设置和 Credential Locker 凭据。

---

## 20. 分阶段实施计划

### 阶段一：项目骨架和模拟界面

完成：

- Python 项目；
- PySide6 启动；
- qasync；
- 主窗口；
- 主题；
- 三张模拟卡片；
- 紧凑模式；
- 托盘；
- 设置页空壳；
- pytest 基础。

本阶段不接真实 API。

### 阶段二：核心模型和配置

完成：

- 数据模型；
- Provider 协议；
- ProviderRegistry；
- Pydantic 配置；
- platformdirs；
- keyring；
- 缓存；
- 日志脱敏。

### 阶段三：Provider

顺序：

1. DeepSeek；
2. Qoder Credits；
3. SiliconFlow；
4. OpenAI；
5. Anthropic；
6. Custom HTTP。

每个 Provider 同时完成：

- 正常响应；
- 权限错误；
- 限流；
- 无效 JSON；
- 缺失字段；
- UI 状态；
- 单元测试。

### 阶段四：窗口体验

完成：

- 拖动；
- 吸附；
- 固定角落；
- 锁定；
- 多屏；
- DPI；
- 开机启动；
- 深浅主题；
- 动画；
- 右键菜单。

### 阶段五：打包和发布

完成：

- PyInstaller；
- ZIP；
- 安装器；
- README；
- 截图；
- 版本信息；
- Release 测试；
- 无 Python 环境验证。

---

## 21. 第一版验收标准

- [ ] Windows 10/11 可运行；
- [ ] 使用 Python 3.12 和 PySide6；
- [ ] 用户电脑无需安装 Python；
- [ ] 界面美观简洁；
- [ ] 可拖动、吸附和固定四角；
- [ ] 可锁定位置；
- [ ] 可始终置顶；
- [ ] 支持紧凑模式；
- [ ] 支持系统托盘；
- [ ] 支持开机启动；
- [ ] 支持深色、浅色和跟随系统；
- [ ] 支持 DeepSeek；
- [ ] 支持 SiliconFlow；
- [ ] 支持 OpenAI Usage/Costs；
- [ ] 支持 Anthropic Usage/Costs；
- [ ] 支持 Qoder Teams/Enterprise 官方 OpenAPI；
- [ ] Qoder 个人账户提供准确的手动模式；
- [ ] 支持自定义 HTTP Provider；
- [ ] 密钥保存到 Windows Credential Locker；
- [ ] 配置文件无明文密钥；
- [ ] 日志完成脱敏；
- [ ] 网络失败时保留旧数据；
- [ ] 不抓取账户网页；
- [ ] 不伪造 Token 或 Credits；
- [ ] pytest 全部通过；
- [ ] Ruff 和 mypy 通过；
- [ ] PyInstaller Release 包可独立运行。

---

## 22. 开发执行要求

本文档可交给任意人工开发者或 AI 编程工具执行，包括但不限于 Qoder、Codex、Claude Code、GitHub Copilot 或其他代码 Agent。不得依赖某个工具的私有能力。

执行规则：

1. 先建立项目骨架，再写真实 Provider。
2. 先用模拟数据把 UI 做完整。
3. 每次只完成一个可验证阶段。
4. 不一次性生成大量未经运行的代码。
5. 不把密钥写入代码、测试或仓库。
6. 不猜测第三方接口字段。
7. 不抓取登录网页、Cookie 或客户端内部令牌。
8. 所有网络请求异步执行并支持取消。
9. Provider 与 PySide6 解耦。
10. 所有外部响应使用测试夹具覆盖。
11. 所有错误转换为明确状态。
12. 所有新代码通过 Ruff、mypy 和 pytest。
13. 每次变更更新 `README.md` 和进度记录。
14. 不为了“看起来完成”而用固定假数据替代真实功能。
15. 无官方接口时必须准确降级。

每个阶段完成后执行：

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy src
.\.venv\Scripts\python.exe -m pytest
```

发布前执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\package.ps1
```

---

## 23. 建议的首个开发任务指令

下面的任务可交给任意 AI 编程工具：

```text
请根据仓库中的《AI Token Monitor（Windows）Python 开发实施说明》实施第一阶段。

本次仅完成：
1. 创建 Python 3.12 项目和 pyproject.toml；
2. 使用 src 布局建立 domain、application、infrastructure、presentation；
3. 安装并配置 PySide6、qasync、HTTPX、Pydantic、platformdirs；
4. 创建无边框、圆角、可拖动的主悬浮窗；
5. 创建深色和浅色 QSS 主题；
6. 创建系统托盘及“显示/隐藏、设置、退出”菜单；
7. 创建独立设置窗口空壳；
8. 使用模拟 ProviderSnapshot 显示 DeepSeek、Qoder、OpenAI 三张卡片；
9. 支持展开模式和紧凑模式；
10. 创建 pytest、pytest-qt 和 pytest-asyncio 测试框架；
11. 创建 AGENTS.md，记录架构边界、执行命令和禁止事项。

本阶段不要连接真实 API，不要实现密钥保存，不要实现开机启动，不要打包。
完成后执行：
- python -m ruff check .
- python -m mypy src
- python -m pytest

报告：
- 新增文件；
- 架构说明；
- UI 实现；
- 检查结果；
- 测试结果；
- 下一阶段建议。
```

### 23.1 建议的 Qoder Credits Provider 任务指令

这里的“Qoder”是被监控的数据提供商，不限制使用哪种开发工具。

```text
请实现 Qoder Credits Provider。

正式自动接入范围仅限 Qoder Teams/Enterprise 官方 OpenAPI。

范围：
1. 新增 QoderCreditsProvider；
2. 新增 QoderTeamsClient；
3. 使用 https://api.qoder.com；
4. 使用 Authorization: Bearer <api_key>；
5. 配置 Organization ID、Member ID 和 Teams OpenAPI Key；
6. 实现成员 quota 接口；
7. 解析 planQuota、resourcePackageQuota、totalQuota、sharedQuota；
8. 解析 lastResetAt、nextResetAt 和 status；
9. 实现 usage-events 分页；
10. 实现 usage-summary；
11. 正确处理缺失字段和负 Credits；
12. API Key 通过 SecretStore 保存；
13. 日志完整脱敏；
14. 增加个人账户手动模式和打开 Usage 页按钮；
15. 不抓取网页，不读取 Cookie 或客户端令牌；
16. 使用 respx 添加完整测试。

完成后执行 Ruff、mypy 和 pytest，并报告公开 API、权限要求、支持字段和个人账户限制。
```

---

## 24. 当前已知限制

1. 各 API 服务商没有统一余额接口。
2. OpenAI 和 Anthropic 的组织用量接口可能需要管理权限。
3. API 余额、订阅套餐和桌面客户端额度不是同一概念。
4. 多模型账户不能准确换算统一剩余 Token。
5. 平台价格和 Credits 倍率可能调整。
6. Qoder 个人账户目前没有公开的自动用量 API。
7. Qoder Usage 地址是登录网页，不是 API Endpoint。
8. Qoder CLI `/usage` 未公开承诺机器可读格式。
9. 自定义 Provider 只能兼容用户明确配置的字段。
10. SiliconFlow 返回结构可能变化。
11. PyInstaller 构建必须在目标 Windows 平台测试。
12. 杀毒软件可能对未签名的新 EXE 产生误报。
13. Python 打包体积会大于纯原生小工具。
14. 程序只读取用户主动配置的数据源。
15. 无法查询的平台必须明确显示限制，不能伪造数值。

---

## 25. 官方资料参考

### Python 和桌面技术

- Python asyncio：  
  https://docs.python.org/3/library/asyncio.html

- Qt for Python / PySide6：  
  https://doc.qt.io/qtforpython-6/

- PySide6 系统托盘示例：  
  https://doc.qt.io/qtforpython-6/examples/example_widgets_desktop_systray.html

- qasync：  
  https://pypi.org/project/qasync/

- HTTPX 异步客户端：  
  https://www.python-httpx.org/async/

- keyring：  
  https://keyring.readthedocs.io/

- platformdirs：  
  https://platformdirs.readthedocs.io/

- pytest-qt：  
  https://pytest-qt.readthedocs.io/

- PyInstaller：  
  https://pyinstaller.org/

### Provider

- OpenAI Usage API：  
  https://platform.openai.com/docs/api-reference/usage

- OpenAI Costs API：  
  https://platform.openai.com/docs/api-reference/usage/costs

- Anthropic Admin Usage and Cost API：  
  https://docs.anthropic.com/en/api/admin-api/usage-cost/get-messages-usage-report

- DeepSeek 查询余额：  
  https://api-docs.deepseek.com/zh-cn/api/get-user-balance/

- SiliconFlow 文档：  
  https://docs.siliconflow.cn/cn/

- Qoder Credits：  
  https://docs.qoder.com/zh/Credits

- Qoder Teams OpenAPI：  
  https://docs.qoder.com/account/teams/openapi

- Qoder 个人 Usage 页面：  
  https://qoder.com.cn/account/usage

---

**最终产品定位：一个可信、轻量、漂亮的 Windows AI 用量悬浮仪表盘。开发过程不绑定任何 AI 编程工具；对没有官方查询能力的平台，宁可明确降级，也不展示看似精确但实际错误的额度。**
