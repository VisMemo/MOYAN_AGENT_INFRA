# PROCESS — SaaS Gateway

本模块记录网关侧 request 计量相关实现与验证。

## 2025-12-26 P0 request 用量采集组件落地

- 目标
  - 网关侧产生 `request` 事件，提供可复用的 ASGI 中间件与上报器。
- 实现
  - `usage.py`：`UsageRequestMiddleware` 采集 path/method/status/latency/bytes；
  - `HttpUsageEventEmitter`：发送 `POST /internal/usage/events`。
- 测试验证
  - `python -m pytest modules/saas_gateway/tests/unit/test_usage_middleware.py -q`
  - **结果**：2 passed

## 2025-12-27 补齐网关鉴权映射与签名注入工具

- 目标
  - 网关侧规范化 `Authorization → X-API-Token`；
  - 写入请求支持 `X-Signature` 注入工具，配合数据面 `signing.required`。
- 实现
  - `auth.py`：`normalize_auth_headers`；
  - `signing.py`：`build_signature_headers` / `sign_request_payload`；
  - README 增补示例。
- 测试验证
  - `.venv/bin/python -m pytest modules/saas_gateway/tests/unit/test_auth_and_signing.py -q`
  - **结果**：5 passed

## 2025-12-27 SDK → 网关 → 数据面 + 控制面链路联调（本地 ASGI）

- 目标
  - 直连链路（SDK → 数据面）与模拟网关链路（SDK → 网关 → 数据面 → 控制面）均可跑通。
- 实现
  - `tests/integration/test_gateway_chain_e2e.py`：
    - direct：SDK 直连 memory app；
    - gateway：网关转发 + request 计量 + usage_daily 聚合验证。
- 测试验证
  - `.venv/bin/python -m pytest modules/saas_gateway/tests/integration/test_gateway_chain_e2e.py -q`
  - **结果**：2 passed（有 FastAPI on_event 弃用警告，不影响结果）
