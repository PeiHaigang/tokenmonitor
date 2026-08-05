# AGENTS.md — AI Token Monitor

给 AI 编码助手与贡献者的项目约定。**任何改动都必须遵守以下规则。**

## 1. 架构铁律（不可违反）

- 依赖方向严格自上而下：`presentation → application → infrastructure → domain`。
- **domain 层**：纯 Python，禁止 import PySide6 / HTTPX / platform / 文件系统 / 任何 I/O。只放 models、enums、errors、calculations、protocols、config。
- **application 层**：编排业务逻辑，允许 asyncio，但**不得 import PySide6**；通过回调/监听器向 UI 通知（不要直接持有 Qt 对象）。
- **infrastructure 层**：HTTP、设置、密钥、缓存、日志、开机自启、providers。
- **presentation 层**：所有 PySide6 / qasync 代码。ViewModel 把领域模型转成显示字符串，UI 不解析 JSON。

## 2. 安全红线

- API Key / Cookie / Authorization / 邮箱 / Org ID / Member ID **只存系统凭据库**（keyring / Windows Credential Locker），**绝不**写入 `settings.json`、缓存或日志。
- 日志必须走 `RedactionFilter`（已内置），新增日志若拼接敏感值会先被脱敏。
- **Qoder 个人账户**：仅支持手动录入 Credits，**禁止**任何形式的网页抓取、Cookie / 本地存储 / CLI Token 读取。
- 自定义 HTTP Provider 仅允许 HTTPS（localhost/127.0.0.1 例外）。

## 3. 错误与状态映射（spec §3.5.7）

Provider 抛领域错误（`UnauthorizedError` / `RateLimitedError` / `NetworkUnavailableError` / `ResponseFormatError` / `QuotaExhaustedError` / `PermissionDeniedError` 等），由 `BaseProvider._error_to_state` 统一映射为 `ProviderState`。
UI 只认 `ProviderSnapshot.state`，**不要把原始异常直接显示给用户**。

## 4. 数值与单位

- 金额一律用 `Decimal`，UI 由 `presentation/formatting.py` 格式化。
- **不要把余额折算成 Token**；不要把花费说成“剩余 Token”。各平台主指标不同（余额 / 额度 / 预算 / 用量）。
- 缺失值用 `None`，**不要用 0 填充**；缓存只存 `{provider_id: ProviderSnapshot}`。

## 5. 新增一个 Provider 的步骤

1. 在 `domain/enums.py` 的 `ProviderType` 增加枚举值（若为新平台）。
2. 在 `infrastructure/providers/` 新增 `<name>.py`，继承 `BaseProvider`，实现 `provider_type`、`test_connection`、`get_snapshot`，返回 `ProviderSnapshot`。
3. 在 `infrastructure/providers/__init__.py` 的工厂表注册。
4. 在 `tests/unit/test_providers.py` 用 `respx` 增加单测（成功 + 错误码映射）。
5. 更新 `README.md` 数据源表。

## 6. 测试

- 运行前设 `PYTHONPATH=src` 与 `QT_QPA_PLATFORM=offscreen`。
- Provider 测试用 `respx.mock` 拦截 HTTPX； secrets 用 `InMemorySecretStore`。
- UI 冒烟测试放 `tests/ui/`，依赖 `pytest-qt`。
- 提交前确保 `pytest` 全绿、`ruff check src`、`mypy src`(允许少量豁免)。

## 7. 打包

- `scripts/build.ps1`：venv → pip → mypy → ruff → pytest → PyInstaller（`packaging/ai_token_monitor.spec`）。
- 安装包用 Inno Setup 编译 `packaging/installer.iss`。
- Release 版本才写开机自启注册表（dev 环境不写）。

## 8. 关键文件索引

- 入口：`src/ai_token_monitor/__main__.py`、`bootstrap.py`
- 编排：`application/refresh_service.py`、`provider_registry.py`、`snapshot_service.py`、`commands.py`
- 适配：`infrastructure/providers/*.py`、`infrastructure/http_client.py`
- 配置/密钥/缓存：`infrastructure/settings_store.py`、`secret_store.py`、`cache_store.py`、`usage_history_store.py`
- 统计：`domain/models.py`（`UsageSample`）、`domain/calculations.py`（`build_usage_sample`/`interval_usage`/`period_usage`）、`infrastructure/usage_history_store.py`、`presentation/windows/stats_window.py`、`presentation/widgets/usage_chart.py`、`presentation/viewmodels/stats_vm.py`
- UI：`presentation/windows/main_window.py`、`windows/settings_window.py`、`widgets/provider_card.py`、`viewmodels/*`、`tray/tray_icon.py`、`themes/theme.py`
