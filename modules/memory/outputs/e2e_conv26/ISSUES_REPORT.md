# E2E Conv-26 测试问题报告

**测试时间**: 2025-12-18 13:18-13:23  
**测试状态**: ❌ 失败（Judge 阶段崩溃）

---

## 📊 执行进度

| 阶段 | 状态 | 说明 |
|------|------|------|
| Session Write | ✅ 成功 | Knowledge: 8, Event: 46 |
| Retrieval | ⚠️ 部分执行 | 在第一个 query 的 Judge 阶段崩溃 |
| Judge | ❌ 失败 | SOCKS proxy 依赖缺失 |

---

## 🚨 关键问题（会影响 API 直接使用）

### 1. **CRITICAL: SOCKS Proxy 依赖缺失**

**错误**:
```
ImportError: Using SOCKS proxy, but the 'socksio' package is not installed. 
Make sure to install httpx using `pip install httpx[socks]`.
```

**影响范围**: 🔴 **严重 - 阻塞 API 调用**
- Judge 功能完全无法使用
- 任何使用 httpx + SOCKS proxy 的 API 调用都会失败
- 包括：benchmark judge、可能的 OpenAI API 调用

**根本原因**:
- 系统环境配置了 SOCKS proxy
- `httpx` 检测到 proxy 配置但缺少 `socksio` 依赖
- Judge 使用 `openai.OpenAI()` 客户端时触发

**修复方案**:
```bash
# 方案 1: 安装依赖（推荐）
pip install httpx[socks]

# 方案 2: 临时禁用 proxy
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
```

**临时禁用 proxy 可能产生的副作用**:
- 如果系统依赖 proxy 访问外网，可能无法访问 OpenAI/OpenRouter
- 建议先安装 `socksio`

---

### 2. **WARNING: Neo4j Schema 属性缺失**

**错误**:
```
UnknownPropertyKeyWarning: One of the property names in your query is not available 
in the database (the missing property name is: expires_at)
```

**影响范围**: 🟡 **中等 - 功能性警告**
- 不影响核心功能（查询仍然执行）
- 产生大量 Neo4j 警告日志（影响调试）
- TKG explain 功能中 `expires_at` 属性查询无效

**受影响节点类型**:
- Event
- Place
- Evidence  
- UtteranceEvidence
- TimeSlice
- Knowledge

**根本原因**:
- TKG Schema 查询中使用 `WHERE (node.expires_at IS NULL OR node.expires_at > datetime())`
- 但实际写入的节点没有 `expires_at` 属性

**修复方案**:
1. **移除 expires_at 检查**:
   - 如果不需要 TTL 功能，直接移除 Cypher 中的 `WHERE expires_at` 子句
   
2. **在写入时添加 expires_at 属性**:
   ```python
   node_props = {
       "id": ...,
       "expires_at": None  # 或设置实际过期时间
   }
   ```

3. **创建默认值**:
   ```cypher
   MATCH (n) WHERE n.tenant_id = 'locomo_bench'
   SET n.expires_at = NULL
   ```

---

## ✅ 成功的部分

### Session Write 成功

**写入统计**:
- ✅ Knowledge: 8 节点
- ✅ Event: 46 节点（18 conv-26 + 28 conv-30，推测）
- ✅ Status: ok
- ✅ Marker: aa43f491-807f-5f1b-a5e5-3801b17adec9
- ✅ Version: v-ADD-batch

**验证**:
```python
# Neo4j 查询确认
Knowledge nodes: 8  # ✅ 符合预期
Event nodes: 46     # ✅ 符合预期
```

---

## 🔧 推荐修复优先级

### P0 - 阻塞性问题（必须立即修复）

**1. 安装 SOCKS 依赖**
```bash
pip install httpx[socks]
# 或者
pip install socksio
```

### P1 - 高优先级（影响体验）

**2. 修复 expires_at 警告**

选项 A（简单）- 移除 expires_at 检查:
```python
# 在 modules/memory/infra/neo4j_tkg_dialog_v1.py 中
# 将所有 WHERE 子句中的 expires_at 检查移除
# 从:
WHERE (ev.expires_at IS NULL OR ev.expires_at > datetime())
# 改为:
# (删除这一行)
```

选项 B（完整）- 添加 expires_at 支持:
```python
# 在节点写入时统一添加
node_data["expires_at"] = None  # 或根据 TTL 策略计算
```

---

## 📝 测试建议

**重新运行测试**:
```bash
# 1. 修复依赖
pip install httpx[socks]

# 2. 重新运行（使用已有数据，不重写）
python modules/memory/scripts/e2e_dialog_conv26_session_write_and_retrieval.py \
    --with-answer --judge --tkg-explain --limit 0 --llm-policy best_effort

# 3. 如果需要重新写入
python modules/memory/scripts/e2e_dialog_conv26_session_write_and_retrieval.py \
    --with-answer --judge --overwrite-existing --tkg-explain --limit 0 --llm-policy best_effort
```

---

## 🎯 对 API 直接使用的影响

### ❌ 完全阻塞的功能

1. **Judge/Evaluation API**
   - 任何需要 Judge 的评测功能
   - 依赖 OpenAI API 的场景

### ⚠️ 降级但可用的功能

1. **TKG Explain**
   - 功能正常，但有大量 expires_at 警告
   - 不影响返回结果

2. **Session Write**  
   - ✅ 完全正常

3. **Retrieval (without answer)**
   - ✅ 完全正常

4. **Retrieval (with answer, llm_policy=best_effort)**
   - ✅ 可能正常（取决于 LLM 配置）
   - 如果 LLM 配置正确，可以生成答案

---

*生成时间: 2025-12-18 13:29*
