# SaaS Gateway（request 用量采集）

本模块提供**网关侧 request 用量采集**的最小可用组件，输出 `request` 事件并上报到控制面。

## 公共 API

- `UsageRequestMiddleware`: ASGI 中间件，采集 `path/method/status/latency/bytes`。
- `HttpUsageEventEmitter`: 通过 `POST /internal/usage/events` 上报事件。
- `normalize_auth_headers`: 将 `Authorization: Bearer` 映射到 `X-API-Token`（网关→数据面）。
- `build_signature_headers`: 生成 `X-Signature/X-Signature-Ts`（写入签名注入）。
- `prepare_forward_headers`: 统一注入 `X-API-Token/X-Request-ID/X-Tenant-ID` 与可选签名。

## 最小使用示例

```python
from fastapi import FastAPI
from modules.saas_gateway import UsageRequestMiddleware, HttpUsageEventEmitter

app = FastAPI()
emitter = HttpUsageEventEmitter(sink_url="http://control-plane/internal/usage/events", internal_key="secret")
app.add_middleware(UsageRequestMiddleware, emit=emitter)
```

## 转发头注入（网关→数据面）

```python
from modules.saas_gateway import prepare_forward_headers

headers = prepare_forward_headers(
    headers={"Authorization": "Bearer public_token"},
    internal_jwt="internal.jwt.token",
    tenant_id="tenant_a",
    request_id="req_123",
    api_key_id="api_key_id",
    signing_secret="sigsecret",  # 可选
    path="/ingest/dialog/v1",
    body=b'{"session_id":"s1"}',
)
```

## 写入签名注入（可选）

```python
from modules.saas_gateway import build_signature_headers

headers = build_signature_headers(
    secret="sigsecret",
    path="/ingest/dialog/v1",
    body=b'{"session_id":"s1"}',
)
```

## 边界

- 事件幂等 key：`hash(tenant_id + api_key_id + request_id)`（由网关生成）。
- 若未提供 `tenant_id/request_id`，中间件会跳过上报（避免脏账）。
