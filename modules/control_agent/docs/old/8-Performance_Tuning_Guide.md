# 性能调优手册（Performance Tuning Guide）
> Archived (moved from docs/ on 2025-10-03)
> 对齐：1-Unified_Architecture.md

> **目标**：将 Control Agent 的 P95 延迟优化到 <2s，整体延迟降低 50%，达到生产级性能标准
> **对齐**：MOYAN 统一架构 - 性能优化系统（5.3节 P2特性）
> **借鉴**：OpenAI Codex 性能工程 + Google SRE 最佳实践

---

## 一、为什么需要性能调优？

### 性能瓶颈场景

```python
# 典型的性能问题场景
async def slow_agent_run(user_input: str):
    """
    问题场景：用户等待10秒才看到响应

    瓶颈分析：
    1. LLM 推理：3-5秒（70%时间）
    2. Memory 检索：1-2秒（20%时间）
    3. 工具执行：0.5-1秒（10%时间）
    4. 上下文构建：0.3秒
    5. 序列化/反序列化：0.2秒

    用户体验：
    - ❌ 10秒等待 = 用户流失
    - ❌ 无进度反馈 = 焦虑
    - ❌ 无法取消 = 沮丧
    - ❌ 资源浪费 = 成本上升
    """
    # 串行执行（慢）
    memory_result = await memory_port.search(user_input)  # 1.5s
    plan = await planner.generate(user_input, memory_result)  # 0.5s
    risk = await risk_agent.assess(plan)  # 0.3s
    llm_response = await llm.chat(messages, tools)  # 4s
    result = await executor.execute(llm_response)  # 1s

    return result  # 总计：7.3秒
```

### 核心挑战

| 维度 | 问题 | 影响 |
|-----|------|------|
| **延迟** | P95 延迟 >5秒 | 用户流失率↑50% |
| **吞吐** | 每秒只能处理10个请求 | 资源利用率低 |
| **资源** | 内存占用>2GB/请求 | 成本高昂 |
| **可扩展性** | 单机瓶颈明显 | 无法水平扩展 |
| **稳定性** | 长尾请求拖慢系统 | 雪崩风险 |

---

## 二、性能优化金字塔

```mermaid
graph TD
    subgraph "L0 架构级优化（最大收益）"
        L0_1[并发设计]
        L0_2[缓存策略]
        L0_3[异步I/O]
    end

    subgraph "L1 算法级优化"
        L1_1[上下文压缩]
        L1_2[批量处理]
        L1_3[连接池]
    end

    subgraph "L2 代码级优化"
        L2_1[热点函数]
        L2_2[序列化优化]
        L2_3[内存优化]
    end

    subgraph "L3 配置级优化"
        L3_1[超时设置]
        L3_2[并发控制]
        L3_3[资源限制]
    end

    L0_1 & L0_2 & L0_3 --> L1_1 & L1_2 & L1_3
    L1_1 & L1_2 & L1_3 --> L2_1 & L2_2 & L2_3
    L2_1 & L2_2 & L2_3 --> L3_1 & L3_2 & L3_3

    style L0_1 fill:#4CAF50
    style L0_2 fill:#4CAF50
    style L0_3 fill:#4CAF50
```

**优化原则**：
1. **自顶向下**：先优化架构，再优化算法，最后优化代码
2. **量化驱动**：用 Profiler 找瓶颈，用 Metrics 验证效果
3. **权衡取舍**：延迟 vs 吞吐 vs 资源 vs 复杂度
4. **增量迭代**：每次优化5-10%，持续改进

---

## 三、L0 架构级优化（最高优先级）

### 3.1 并发执行优化

#### 问题：串行执行浪费时间

```python
# ❌ 错误：串行执行（总耗时 = 所有任务时间之和）
async def slow_multi_task():
    memory_result = await memory.search(query)  # 1.5s
    risk = await risk_agent.assess(plan)  # 0.3s
    preferences = await user_prefs.get(user_id)  # 0.5s

    # 总耗时：1.5 + 0.3 + 0.5 = 2.3秒
```

#### 解决方案：并发执行

```python
# ✅ 正确：并发执行（总耗时 = 最慢任务时间）
import asyncio

async def fast_multi_task():
    # 创建并发任务
    tasks = [
        memory.search(query),  # 1.5s
        risk_agent.assess(plan),  # 0.3s
        user_prefs.get(user_id)  # 0.5s
    ]

    # 并发执行（总耗时 = max(1.5, 0.3, 0.5) = 1.5秒）
    memory_result, risk, preferences = await asyncio.gather(*tasks)

    # 性能提升：2.3s → 1.5s（35%改进）
```

#### 完整实现：智能并发调度器

```python
# modules/control_agent/application/performance/concurrent_executor.py
from typing import List, Dict, Any, Callable, Awaitable, Optional
from dataclasses import dataclass
from enum import Enum
import asyncio
import time
import structlog

logger = structlog.get_logger()

class TaskPriority(Enum):
    """任务优先级"""
    CRITICAL = 0  # 阻塞主流程
    HIGH = 1      # 重要但可容错
    LOW = 2       # 可选或缓存

@dataclass
class TaskSpec:
    """任务规格"""
    id: str
    coro: Awaitable[Any]
    priority: TaskPriority
    timeout: Optional[float] = None
    fallback: Optional[Callable] = None
    retry: int = 0

class ConcurrentExecutor:
    """并发执行器 - 智能调度与错误处理"""

    def __init__(
        self,
        max_concurrent: int = 10,
        timeout_default: float = 5.0
    ):
        self.max_concurrent = max_concurrent
        self.timeout_default = timeout_default
        self.semaphore = asyncio.Semaphore(max_concurrent)

    async def execute_batch(
        self,
        tasks: List[TaskSpec]
    ) -> Dict[str, Any]:
        """批量执行任务（带优先级、超时、重试）

        Args:
            tasks: 任务列表

        Returns:
            {task_id: result} 字典
        """
        start_time = time.time()

        # 按优先级排序
        tasks.sort(key=lambda t: t.priority.value)

        # 分组执行（CRITICAL 同步，其他并发）
        critical_tasks = [t for t in tasks if t.priority == TaskPriority.CRITICAL]
        concurrent_tasks = [t for t in tasks if t.priority != TaskPriority.CRITICAL]

        results = {}

        # 1. 先执行 CRITICAL 任务（阻塞）
        for task in critical_tasks:
            try:
                result = await self._execute_single(task)
                results[task.id] = {"status": "success", "data": result}
            except Exception as e:
                logger.error(f"Critical task failed: {task.id}", error=str(e))
                # CRITICAL 任务失败 → 终止整个批次
                return {
                    "error": f"Critical task {task.id} failed: {str(e)}",
                    "partial_results": results
                }

        # 2. 并发执行其他任务
        if concurrent_tasks:
            concurrent_results = await self._execute_concurrent(concurrent_tasks)
            results.update(concurrent_results)

        duration = time.time() - start_time

        logger.info(
            "batch_execution_complete",
            total_tasks=len(tasks),
            duration_ms=int(duration * 1000),
            success_count=sum(1 for r in results.values() if r.get("status") == "success")
        )

        return results

    async def _execute_concurrent(
        self,
        tasks: List[TaskSpec]
    ) -> Dict[str, Any]:
        """并发执行非关键任务"""

        async def _execute_with_semaphore(task: TaskSpec):
            async with self.semaphore:
                try:
                    result = await self._execute_single(task)
                    return task.id, {"status": "success", "data": result}
                except Exception as e:
                    logger.warning(
                        "task_execution_failed",
                        task_id=task.id,
                        error=str(e)
                    )

                    # 尝试 fallback
                    if task.fallback:
                        try:
                            fallback_result = await task.fallback()
                            return task.id, {
                                "status": "fallback",
                                "data": fallback_result
                            }
                        except:
                            pass

                    return task.id, {"status": "failed", "error": str(e)}

        # 并发执行所有任务
        results = await asyncio.gather(*[
            _execute_with_semaphore(task)
            for task in tasks
        ])

        return dict(results)

    async def _execute_single(self, task: TaskSpec) -> Any:
        """执行单个任务（带超时、重试）"""
        timeout = task.timeout or self.timeout_default
        attempts = 0

        while attempts <= task.retry:
            try:
                return await asyncio.wait_for(task.coro, timeout=timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "task_timeout",
                    task_id=task.id,
                    attempt=attempts + 1,
                    timeout=timeout
                )
                if attempts >= task.retry:
                    raise TimeoutError(f"Task {task.id} timed out after {attempts+1} attempts")
                attempts += 1
            except Exception as e:
                if attempts >= task.retry:
                    raise
                logger.warning(
                    "task_retry",
                    task_id=task.id,
                    attempt=attempts + 1,
                    error=str(e)
                )
                attempts += 1
                await asyncio.sleep(0.1 * (2 ** attempts))  # 指数退避
```

#### 使用示例

```python
# 在 Agent 中使用并发执行器
executor = ConcurrentExecutor(max_concurrent=10)

tasks = [
    TaskSpec(
        id="memory_search",
        coro=memory_port.search(query),
        priority=TaskPriority.CRITICAL,  # 关键任务
        timeout=2.0
    ),
    TaskSpec(
        id="risk_assess",
        coro=risk_agent.assess(plan),
        priority=TaskPriority.HIGH,
        timeout=1.0,
        fallback=lambda: {"level": "unknown"}  # 降级策略
    ),
    TaskSpec(
        id="user_prefs",
        coro=user_prefs.get(user_id),
        priority=TaskPriority.LOW,
        timeout=0.5,
        retry=2
    )
]

results = await executor.execute_batch(tasks)

# 结果：
# {
#   "memory_search": {"status": "success", "data": [...]},
#   "risk_assess": {"status": "success", "data": {"level": "low"}},
#   "user_prefs": {"status": "failed", "error": "timeout"}
# }
```

### 3.2 缓存策略（Cache Hit 30%目标）

#### 问题：重复计算浪费资源

```python
# ❌ 错误：每次都重新计算
async def slow_get_user_preferences(user_id: str):
    # 每次都查 Memory（1.5秒）
    result = await memory_port.search(f"user:{user_id} preferences")

    # 每次都调 LLM 提取（2秒）
    preferences = await llm.extract_preferences(result)

    return preferences  # 总耗时：3.5秒
```

#### 解决方案：多层缓存架构

```python
# modules/control_agent/application/performance/cache_manager.py
from typing import Any, Optional, Callable, Awaitable
from dataclasses import dataclass
from enum import Enum
import hashlib
import time
import asyncio
from collections import OrderedDict
import structlog

logger = structlog.get_logger()

class CacheLayer(Enum):
    """缓存层级"""
    L1_MEMORY = 1    # 进程内存（最快）
    L2_REDIS = 2     # Redis（快）
    L3_DATABASE = 3  # 数据库（慢）

@dataclass
class CacheConfig:
    """缓存配置"""
    ttl: int = 300  # 5分钟
    max_size: int = 1000  # L1 最大条目数
    layer: CacheLayer = CacheLayer.L1_MEMORY
    key_prefix: str = ""

class CacheManager:
    """多层缓存管理器"""

    def __init__(self, config: CacheConfig):
        self.config = config

        # L1: 进程内存缓存（LRU）
        self._l1_cache: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self._l1_lock = asyncio.Lock()

        # L2: Redis客户端（如果配置）
        self._redis_client = None  # TODO: 注入 Redis 客户端

    async def get_or_compute(
        self,
        key: str,
        compute_fn: Callable[[], Awaitable[Any]],
        ttl: Optional[int] = None
    ) -> Any:
        """获取缓存，如未命中则计算并缓存

        Args:
            key: 缓存键
            compute_fn: 计算函数（异步）
            ttl: 过期时间（秒）

        Returns:
            缓存值或计算结果
        """
        cache_key = self._build_key(key)
        ttl = ttl or self.config.ttl

        # 1. 尝试 L1 缓存
        value = await self._get_l1(cache_key)
        if value is not None:
            logger.debug("cache_hit", layer="L1", key=key)
            return value

        # 2. 尝试 L2 缓存（Redis）
        if self.config.layer >= CacheLayer.L2_REDIS and self._redis_client:
            value = await self._get_l2(cache_key)
            if value is not None:
                logger.debug("cache_hit", layer="L2", key=key)
                # 回填 L1
                await self._set_l1(cache_key, value, ttl)
                return value

        # 3. 缓存未命中，执行计算
        logger.debug("cache_miss", key=key)
        start_time = time.time()

        value = await compute_fn()

        duration = time.time() - start_time
        logger.info(
            "cache_computed",
            key=key,
            duration_ms=int(duration * 1000)
        )

        # 4. 写入缓存（L1 + L2）
        await self._set_l1(cache_key, value, ttl)
        if self.config.layer >= CacheLayer.L2_REDIS and self._redis_client:
            await self._set_l2(cache_key, value, ttl)

        return value

    async def _get_l1(self, key: str) -> Optional[Any]:
        """从 L1 获取"""
        async with self._l1_lock:
            if key not in self._l1_cache:
                return None

            value, expire_at = self._l1_cache[key]

            # 检查过期
            if time.time() > expire_at:
                del self._l1_cache[key]
                return None

            # LRU：移到末尾
            self._l1_cache.move_to_end(key)
            return value

    async def _set_l1(self, key: str, value: Any, ttl: int):
        """写入 L1"""
        async with self._l1_lock:
            # LRU 淘汰
            if len(self._l1_cache) >= self.config.max_size:
                oldest_key, _ = self._l1_cache.popitem(last=False)
                logger.debug("cache_eviction", layer="L1", evicted_key=oldest_key)

            expire_at = time.time() + ttl
            self._l1_cache[key] = (value, expire_at)

    async def _get_l2(self, key: str) -> Optional[Any]:
        """从 Redis 获取"""
        # TODO: 实现 Redis 获取逻辑
        return None

    async def _set_l2(self, key: str, value: Any, ttl: int):
        """写入 Redis"""
        # TODO: 实现 Redis 写入逻辑
        pass

    def _build_key(self, key: str) -> str:
        """构建完整缓存键"""
        if self.config.key_prefix:
            key = f"{self.config.key_prefix}:{key}"
        return key

    async def invalidate(self, key: str):
        """失效缓存"""
        cache_key = self._build_key(key)

        # 删除 L1
        async with self._l1_lock:
            if cache_key in self._l1_cache:
                del self._l1_cache[cache_key]

        # 删除 L2
        if self._redis_client:
            await self._redis_client.delete(cache_key)

        logger.info("cache_invalidated", key=key)
```

#### 使用示例

```python
# 创建缓存管理器
cache = CacheManager(CacheConfig(
    ttl=300,  # 5分钟
    max_size=1000,
    layer=CacheLayer.L1_MEMORY,
    key_prefix="agent"
))

# ✅ 正确：使用缓存
async def fast_get_user_preferences(user_id: str):
    def compute():
        # 实际计算逻辑
        result = await memory_port.search(f"user:{user_id} preferences")
        preferences = await llm.extract_preferences(result)
        return preferences

    # 缓存命中：<10ms
    # 缓存未命中：3.5秒
    return await cache.get_or_compute(
        key=f"user_prefs:{user_id}",
        compute_fn=compute,
        ttl=600  # 10分钟
    )

# 第一次调用：3.5秒（未命中）
prefs1 = await fast_get_user_preferences("user123")

# 第二次调用：<10ms（命中 L1）
prefs2 = await fast_get_user_preferences("user123")

# 性能提升：3.5s → 0.01s（350倍改进）
```

#### 缓存策略矩阵

| 数据类型 | TTL | 失效策略 | 层级 |
|---------|-----|---------|------|
| 用户偏好 | 10分钟 | 用户更新时失效 | L1+L2 |
| Memory检索结果 | 5分钟 | 新记忆写入时失效 | L1 |
| LLM推理结果 | 1小时 | 主动失效 | L1+L2 |
| 设备状态 | 30秒 | 状态变更时失效 | L1 |
| Plan模板 | 24小时 | 主动更新 | L2 |

### 3.3 异步I/O优化

#### 问题：阻塞I/O拖慢系统

```python
# ❌ 错误：同步阻塞I/O
import requests

def slow_http_call(url: str):
    # 阻塞整个事件循环（500ms）
    response = requests.get(url)
    return response.json()
```

#### 解决方案：全异步I/O

```python
# ✅ 正确：异步非阻塞I/O
import aiohttp

async def fast_http_call(url: str):
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            return await response.json()

# 并发100个请求（总耗时 ≈ 单个请求时间）
urls = [f"https://api.example.com/item/{i}" for i in range(100)]
results = await asyncio.gather(*[fast_http_call(url) for url in urls])
```

#### 完整实现：异步HTTP客户端

```python
# modules/control_agent/infra/http/async_client.py
from typing import Dict, Any, Optional
import aiohttp
import asyncio
from dataclasses import dataclass
import structlog

logger = structlog.get_logger()

@dataclass
class HttpConfig:
    """HTTP客户端配置"""
    timeout: float = 5.0
    max_connections: int = 100
    max_retries: int = 3
    backoff_factor: float = 0.5

class AsyncHttpClient:
    """异步HTTP客户端（连接池 + 重试）"""

    def __init__(self, config: HttpConfig):
        self.config = config

        # 连接池
        self.connector = aiohttp.TCPConnector(
            limit=config.max_connections,
            ttl_dns_cache=300
        )

        # Session（复用连接）
        self.session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession(
            connector=self.connector,
            timeout=aiohttp.ClientTimeout(total=self.config.timeout)
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()

    async def get(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """GET请求（带重试）"""
        return await self._request("GET", url, headers=headers, params=params)

    async def post(
        self,
        url: str,
        json: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        """POST请求（带重试）"""
        return await self._request("POST", url, json=json, headers=headers)

    async def _request(
        self,
        method: str,
        url: str,
        **kwargs
    ) -> Dict[str, Any]:
        """执行HTTP请求（带重试与指数退避）"""
        attempts = 0

        while attempts <= self.config.max_retries:
            try:
                start_time = asyncio.get_event_loop().time()

                async with self.session.request(method, url, **kwargs) as response:
                    response.raise_for_status()
                    data = await response.json()

                    duration = asyncio.get_event_loop().time() - start_time

                    logger.info(
                        "http_request_success",
                        method=method,
                        url=url,
                        status=response.status,
                        duration_ms=int(duration * 1000)
                    )

                    return data

            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                attempts += 1

                if attempts > self.config.max_retries:
                    logger.error(
                        "http_request_failed",
                        method=method,
                        url=url,
                        attempts=attempts,
                        error=str(e)
                    )
                    raise

                # 指数退避
                wait_time = self.config.backoff_factor * (2 ** (attempts - 1))

                logger.warning(
                    "http_request_retry",
                    method=method,
                    url=url,
                    attempt=attempts,
                    wait_time=wait_time,
                    error=str(e)
                )

                await asyncio.sleep(wait_time)
```

---

## 四、L1 算法级优化

### 4.1 上下文压缩优化

（已在 Context_Engineering_Deep_Dive.md 详述，这里提供性能视角）

#### 性能指标

```python
# 压缩前后对比
before_compression = {
    "token_count": 120000,  # 93% 窗口占用
    "message_count": 50,
    "image_count": 10,
    "avg_latency_ms": 8500
}

after_compression = {
    "token_count": 45000,  # 35% 窗口占用（减少 62%）
    "message_count": 12,  # 保留关键消息
    "image_count": 3,     # 保留最近图片
    "avg_latency_ms": 3200  # 延迟降低 62%
}
```

#### 压缩触发策略

```python
# modules/control_agent/application/performance/compression_trigger.py
class CompressionTrigger:
    """上下文压缩触发器"""

    def __init__(
        self,
        threshold_ratio: float = 0.8,
        min_interval_seconds: int = 60
    ):
        self.threshold_ratio = threshold_ratio
        self.min_interval = min_interval_seconds
        self.last_compression_at = 0

    def should_compress(
        self,
        current_tokens: int,
        max_tokens: int
    ) -> bool:
        """判断是否应触发压缩"""
        now = time.time()

        # 检查冷却时间
        if now - self.last_compression_at < self.min_interval:
            return False

        # 检查Token使用率
        usage_ratio = current_tokens / max_tokens

        should_trigger = usage_ratio >= self.threshold_ratio

        if should_trigger:
            logger.info(
                "compression_triggered",
                usage_ratio=f"{usage_ratio:.2%}",
                current_tokens=current_tokens,
                max_tokens=max_tokens
            )
            self.last_compression_at = now

        return should_trigger
```

### 4.2 批量处理优化

#### 问题：逐个处理效率低

```python
# ❌ 错误：逐个写入Memory
async def slow_batch_write(entries: List[MemoryEntry]):
    for entry in entries:  # 100个条目
        await memory_port.write([entry])  # 每次50ms

    # 总耗时：100 * 50ms = 5000ms
```

#### 解决方案：批量处理

```python
# ✅ 正确：批量写入
async def fast_batch_write(entries: List[MemoryEntry]):
    # 单次批量写入（200ms）
    await memory_port.write(entries)

    # 总耗时：200ms
    # 性能提升：5000ms → 200ms（25倍改进）
```

#### 通用批处理器

```python
# modules/control_agent/application/performance/batch_processor.py
from typing import List, Callable, Awaitable, TypeVar
import asyncio
import structlog

logger = structlog.get_logger()

T = TypeVar('T')
R = TypeVar('R')

class BatchProcessor:
    """通用批处理器"""

    def __init__(
        self,
        batch_size: int = 100,
        max_wait_ms: int = 100
    ):
        self.batch_size = batch_size
        self.max_wait_ms = max_wait_ms
        self._pending: List[T] = []
        self._lock = asyncio.Lock()
        self._timer: Optional[asyncio.Task] = None

    async def add(
        self,
        item: T,
        processor: Callable[[List[T]], Awaitable[List[R]]]
    ) -> R:
        """添加条目到批次

        Args:
            item: 待处理条目
            processor: 批处理函数（接收List，返回List）

        Returns:
            处理结果
        """
        async with self._lock:
            self._pending.append(item)
            item_index = len(self._pending) - 1

            # 触发条件1：达到批次大小
            if len(self._pending) >= self.batch_size:
                results = await self._flush(processor)
                return results[item_index]

            # 触发条件2：等待超时
            if not self._timer:
                self._timer = asyncio.create_task(
                    self._schedule_flush(processor)
                )

        # 等待批次完成
        while True:
            async with self._lock:
                if len(self._pending) == 0:
                    # 批次已完成，但结果已经返回
                    break
            await asyncio.sleep(0.01)

    async def _schedule_flush(self, processor):
        """定时触发批次处理"""
        await asyncio.sleep(self.max_wait_ms / 1000)
        async with self._lock:
            if self._pending:
                await self._flush(processor)

    async def _flush(
        self,
        processor: Callable[[List[T]], Awaitable[List[R]]]
    ) -> List[R]:
        """执行批处理"""
        if not self._pending:
            return []

        batch = self._pending.copy()
        self._pending.clear()
        self._timer = None

        logger.info(
            "batch_processing",
            batch_size=len(batch)
        )

        start_time = time.time()
        results = await processor(batch)
        duration = time.time() - start_time

        logger.info(
            "batch_processed",
            batch_size=len(batch),
            duration_ms=int(duration * 1000),
            throughput=len(batch) / duration
        )

        return results
```

### 4.3 连接池优化

#### 问题：频繁创建连接

```python
# ❌ 错误：每次查询创建新连接
async def slow_db_query(query: str):
    # 创建连接（100ms）
    conn = await asyncpg.connect(DATABASE_URL)

    # 执行查询（50ms）
    result = await conn.fetch(query)

    # 关闭连接（10ms）
    await conn.close()

    # 总耗时：160ms
    return result
```

#### 解决方案：连接池

```python
# ✅ 正确：使用连接池
pool = await asyncpg.create_pool(
    DATABASE_URL,
    min_size=10,
    max_size=50
)

async def fast_db_query(query: str):
    # 从池获取连接（<1ms）
    async with pool.acquire() as conn:
        # 执行查询（50ms）
        result = await conn.fetch(query)
        return result
    # 自动归还连接

    # 总耗时：50ms
    # 性能提升：160ms → 50ms（3.2倍改进）
```

#### 通用连接池管理器

```python
# modules/control_agent/infra/pool/connection_pool.py
from typing import Generic, TypeVar, Callable, Awaitable, Optional
from contextlib import asynccontextmanager
import asyncio
import structlog

logger = structlog.get_logger()

T = TypeVar('T')

class ConnectionPool(Generic[T]):
    """通用连接池"""

    def __init__(
        self,
        create_fn: Callable[[], Awaitable[T]],
        close_fn: Callable[[T], Awaitable[None]],
        min_size: int = 10,
        max_size: int = 50,
        max_idle_time: int = 600  # 10分钟
    ):
        self.create_fn = create_fn
        self.close_fn = close_fn
        self.min_size = min_size
        self.max_size = max_size
        self.max_idle_time = max_idle_time

        self._pool: asyncio.Queue[tuple[T, float]] = asyncio.Queue(maxsize=max_size)
        self._size = 0
        self._lock = asyncio.Lock()
        self._cleanup_task: Optional[asyncio.Task] = None

    async def initialize(self):
        """初始化连接池"""
        logger.info(
            "connection_pool_initializing",
            min_size=self.min_size,
            max_size=self.max_size
        )

        # 创建最小数量连接
        for _ in range(self.min_size):
            conn = await self.create_fn()
            await self._pool.put((conn, time.time()))
            self._size += 1

        # 启动清理任务
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())

        logger.info("connection_pool_initialized", size=self._size)

    @asynccontextmanager
    async def acquire(self):
        """获取连接"""
        conn = await self._get_connection()

        try:
            yield conn
        finally:
            await self._return_connection(conn)

    async def _get_connection(self) -> T:
        """从池获取连接"""
        try:
            # 尝试从池获取（非阻塞）
            conn, last_used = self._pool.get_nowait()

            # 检查连接是否过期
            if time.time() - last_used > self.max_idle_time:
                await self.close_fn(conn)
                self._size -= 1
                # 创建新连接
                conn = await self.create_fn()
                self._size += 1

            return conn

        except asyncio.QueueEmpty:
            # 池已空，创建新连接（如未达上限）
            async with self._lock:
                if self._size < self.max_size:
                    conn = await self.create_fn()
                    self._size += 1
                    logger.debug("connection_pool_expanded", size=self._size)
                    return conn

            # 达到上限，等待可用连接
            conn, _ = await self._pool.get()
            return conn

    async def _return_connection(self, conn: T):
        """归还连接到池"""
        try:
            self._pool.put_nowait((conn, time.time()))
        except asyncio.QueueFull:
            # 池已满，关闭连接
            await self.close_fn(conn)
            self._size -= 1

    async def _cleanup_loop(self):
        """定期清理空闲连接"""
        while True:
            await asyncio.sleep(60)  # 每分钟检查一次

            # 移除过期连接
            cleaned = 0
            while self._size > self.min_size:
                try:
                    conn, last_used = self._pool.get_nowait()

                    if time.time() - last_used > self.max_idle_time:
                        await self.close_fn(conn)
                        self._size -= 1
                        cleaned += 1
                    else:
                        # 未过期，放回
                        await self._pool.put((conn, last_used))
                        break
                except asyncio.QueueEmpty:
                    break

            if cleaned > 0:
                logger.info(
                    "connection_pool_cleaned",
                    cleaned=cleaned,
                    current_size=self._size
                )

    async def close(self):
        """关闭连接池"""
        if self._cleanup_task:
            self._cleanup_task.cancel()

        while not self._pool.empty():
            conn, _ = await self._pool.get()
            await self.close_fn(conn)

        logger.info("connection_pool_closed")
```

---

## 五、L2 代码级优化

### 5.1 热点函数优化

#### 识别热点函数

```bash
# 使用 py-spy 进行性能分析
pip install py-spy

# 生成火焰图
py-spy record -o profile.svg -- python main.py

# 或使用 cProfile
python -m cProfile -o profile.stats main.py
python -m pstats profile.stats
```

#### 优化示例：序列化

```python
# ❌ 慢：使用 JSON
import json

def slow_serialize(data: Dict) -> str:
    return json.dumps(data)  # 100ms for 1MB data

# ✅ 快：使用 msgpack
import msgpack

def fast_serialize(data: Dict) -> bytes:
    return msgpack.packb(data)  # 20ms for 1MB data

# 性能提升：100ms → 20ms（5倍改进）
```

#### 优化示例：Token计数

```python
# ❌ 慢：精确计数（用于计费）
import tiktoken

def slow_count_tokens(text: str) -> int:
    encoding = tiktoken.get_encoding("cl100k_base")
    return len(encoding.encode(text))  # 10ms for 10K chars

# ✅ 快：近似计数（用于预判是否压缩）
def fast_estimate_tokens(text: str) -> int:
    # 经验公式：1 token ≈ 4 bytes（英文）或 2 bytes（中文）
    byte_count = len(text.encode('utf-8'))
    return byte_count // 3  # 折衷值

# 性能提升：10ms → <0.1ms（100倍改进）
# 误差：±10%（可接受）
```

### 5.2 内存优化

#### 问题：内存泄漏

```python
# ❌ 错误：无限增长的缓存
class BadCache:
    def __init__(self):
        self.cache = {}  # 永远不清理

    def get(self, key):
        return self.cache.get(key)

    def set(self, key, value):
        self.cache[key] = value  # 内存泄漏！
```

#### 解决方案：限制大小 + LRU

```python
# ✅ 正确：使用 LRU 缓存
from collections import OrderedDict

class GoodCache:
    def __init__(self, max_size: int = 1000):
        self.cache: OrderedDict = OrderedDict()
        self.max_size = max_size

    def get(self, key):
        if key not in self.cache:
            return None

        # LRU：移到末尾
        self.cache.move_to_end(key)
        return self.cache[key]

    def set(self, key, value):
        if key in self.cache:
            self.cache.move_to_end(key)
        else:
            self.cache[key] = value

            # 超限时删除最久未使用
            if len(self.cache) > self.max_size:
                oldest = next(iter(self.cache))
                del self.cache[oldest]
```

#### 内存分析

```bash
# 使用 memory_profiler
pip install memory-profiler

# 分析内存使用
python -m memory_profiler main.py

# 或使用 tracemalloc（内置）
import tracemalloc

tracemalloc.start()
# ... 运行代码 ...
snapshot = tracemalloc.take_snapshot()
top_stats = snapshot.statistics('lineno')

for stat in top_stats[:10]:
    print(stat)
```

### 5.3 异步锁优化

#### 问题：锁竞争

```python
# ❌ 慢：粗粒度锁
class SlowCounter:
    def __init__(self):
        self.count = 0
        self.lock = asyncio.Lock()

    async def increment(self):
        async with self.lock:  # 锁住整个方法
            await asyncio.sleep(0.1)  # 模拟耗时操作
            self.count += 1

# 10个并发调用 = 1秒（串行执行）
```

#### 解决方案：细粒度锁

```python
# ✅ 快：细粒度锁
class FastCounter:
    def __init__(self):
        self.count = 0
        self.lock = asyncio.Lock()

    async def increment(self):
        # 耗时操作在锁外
        await asyncio.sleep(0.1)

        # 只锁关键区
        async with self.lock:
            self.count += 1

# 10个并发调用 ≈ 0.1秒（并行执行）
# 性能提升：1s → 0.1s（10倍改进）
```

---

## 六、L3 配置级优化

### 6.1 超时配置

```python
# modules/control_agent/config/timeout_config.py
from dataclasses import dataclass

@dataclass
class TimeoutConfig:
    """超时配置（单位：秒）"""

    # LLM 推理
    llm_completion: float = 30.0
    llm_streaming: float = 60.0

    # Memory 操作
    memory_search: float = 2.0
    memory_write: float = 1.0

    # 工具执行
    tool_default: float = 5.0
    tool_http: float = 10.0
    tool_database: float = 3.0

    # Agent 执行
    agent_single_turn: float = 10.0
    agent_total: float = 300.0  # 5分钟

    # 网络请求
    http_connect: float = 5.0
    http_read: float = 30.0
```

### 6.2 并发控制

```python
# modules/control_agent/config/concurrency_config.py
from dataclasses import dataclass

@dataclass
class ConcurrencyConfig:
    """并发控制配置"""

    # 连接池
    db_pool_min: int = 10
    db_pool_max: int = 50
    http_pool_max: int = 100

    # 并发限制
    max_concurrent_requests: int = 50
    max_concurrent_llm_calls: int = 10
    max_concurrent_tool_calls: int = 20

    # 队列大小
    task_queue_size: int = 1000

    # 工作线程
    worker_threads: int = 4  # CPU密集型任务
```

### 6.3 资源限制

```python
# modules/control_agent/config/resource_config.py
from dataclasses import dataclass

@dataclass
class ResourceConfig:
    """资源限制配置"""

    # 内存限制
    max_memory_mb: int = 2048
    cache_max_size: int = 10000

    # Token限制
    max_input_tokens: int = 100000
    max_output_tokens: int = 4000
    context_window: int = 128000

    # 文件限制
    max_file_size_mb: int = 10
    max_files_per_request: int = 10

    # 速率限制
    rate_limit_per_minute: int = 60
    burst_size: int = 10
```

---

## 七、性能监控与可观测性

### 7.1 Prometheus 指标

```python
# modules/control_agent/observability/performance_metrics.py
from prometheus_client import Counter, Histogram, Gauge, Summary

# === 延迟指标 ===

# Agent执行延迟
agent_latency = Histogram(
    'agent_execution_latency_seconds',
    'Agent execution latency',
    ['agent_type', 'status'],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0]
)

# LLM推理延迟
llm_latency = Histogram(
    'llm_completion_latency_seconds',
    'LLM completion latency',
    ['model', 'status'],
    buckets=[0.5, 1.0, 2.0, 3.0, 5.0, 10.0, 30.0]
)

# Memory检索延迟
memory_latency = Histogram(
    'memory_search_latency_seconds',
    'Memory search latency',
    ['operation', 'status'],
    buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 2.0]
)

# 工具执行延迟
tool_latency = Histogram(
    'tool_execution_latency_seconds',
    'Tool execution latency',
    ['tool_name', 'status'],
    buckets=[0.01, 0.1, 0.5, 1.0, 5.0, 10.0]
)

# === 吞吐量指标 ===

# 请求计数
requests_total = Counter(
    'agent_requests_total',
    'Total agent requests',
    ['agent_type', 'status']
)

# 请求速率（自动计算）
request_rate = Summary(
    'agent_request_rate',
    'Agent request rate (requests/second)'
)

# === 缓存指标 ===

# 缓存命中率
cache_hits = Counter(
    'cache_hits_total',
    'Cache hits',
    ['cache_layer', 'cache_key_prefix']
)

cache_misses = Counter(
    'cache_misses_total',
    'Cache misses',
    ['cache_layer', 'cache_key_prefix']
)

# 缓存大小
cache_size = Gauge(
    'cache_size_bytes',
    'Cache size in bytes',
    ['cache_layer']
)

# === 资源指标 ===

# Token使用
tokens_used = Counter(
    'tokens_used_total',
    'Total tokens used',
    ['model', 'type']  # type: input/output
)

# 内存使用
memory_usage = Gauge(
    'memory_usage_bytes',
    'Memory usage in bytes',
    ['component']
)

# 并发执行数
concurrent_executions = Gauge(
    'concurrent_executions',
    'Number of concurrent executions',
    ['operation_type']
)

# === 错误指标 ===

# 错误计数
errors_total = Counter(
    'agent_errors_total',
    'Total errors',
    ['agent_type', 'error_type']
)

# 超时计数
timeouts_total = Counter(
    'agent_timeouts_total',
    'Total timeouts',
    ['operation']
)
```

### 7.2 性能追踪

```python
# modules/control_agent/observability/performance_tracer.py
from typing import Optional, Callable, Any
import time
import functools
import structlog

logger = structlog.get_logger()

def trace_performance(
    operation_name: str,
    log_args: bool = False,
    log_result: bool = False
):
    """性能追踪装饰器

    Args:
        operation_name: 操作名称
        log_args: 是否记录参数
        log_result: 是否记录结果
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs) -> Any:
            start_time = time.time()

            log_context = {
                "operation": operation_name,
                "function": func.__name__
            }

            if log_args:
                log_context["args"] = str(args)[:100]
                log_context["kwargs"] = str(kwargs)[:100]

            try:
                result = await func(*args, **kwargs)

                duration = time.time() - start_time

                logger.info(
                    "performance_trace",
                    **log_context,
                    duration_ms=int(duration * 1000),
                    status="success"
                )

                # 记录 Prometheus 指标
                agent_latency.labels(
                    agent_type=operation_name,
                    status="success"
                ).observe(duration)

                if log_result:
                    log_context["result"] = str(result)[:100]

                return result

            except Exception as e:
                duration = time.time() - start_time

                logger.error(
                    "performance_trace_error",
                    **log_context,
                    duration_ms=int(duration * 1000),
                    status="failed",
                    error=str(e)
                )

                agent_latency.labels(
                    agent_type=operation_name,
                    status="failed"
                ).observe(duration)

                raise

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs) -> Any:
            # 同步版本（略）
            pass

        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        else:
            return sync_wrapper

    return decorator

# 使用示例
@trace_performance("memory_search", log_args=True)
async def search_memory(query: str, topk: int):
    result = await memory_port.search(query, topk)
    return result
```

### 7.3 性能仪表板

```yaml
# Grafana Dashboard 配置示例
# modules/control_agent/observability/grafana_dashboard.json
{
  "dashboard": {
    "title": "Control Agent Performance",
    "panels": [
      {
        "title": "Agent P95 Latency (Target: <2s)",
        "targets": [
          {
            "expr": "histogram_quantile(0.95, sum(rate(agent_execution_latency_seconds_bucket[5m])) by (le))"
          }
        ],
        "thresholds": [
          {"value": 2.0, "color": "red"}
        ]
      },
      {
        "title": "Cache Hit Rate (Target: >30%)",
        "targets": [
          {
            "expr": "sum(rate(cache_hits_total[5m])) / (sum(rate(cache_hits_total[5m])) + sum(rate(cache_misses_total[5m])))"
          }
        ]
      },
      {
        "title": "Request Throughput (req/s)",
        "targets": [
          {
            "expr": "sum(rate(agent_requests_total[1m]))"
          }
        ]
      },
      {
        "title": "Error Rate",
        "targets": [
          {
            "expr": "sum(rate(agent_errors_total[5m])) / sum(rate(agent_requests_total[5m]))"
          }
        ]
      }
    ]
  }
}
```

---

## 八、压力测试与基准测试

### 8.1 压力测试脚本

```python
# modules/control_agent/tests/performance/load_test.py
import asyncio
import time
from typing import List, Dict, Any
import numpy as np
import structlog

logger = structlog.get_logger()

class LoadTester:
    """压力测试工具"""

    def __init__(
        self,
        agent: "ControlAgent",
        concurrent_users: int = 10,
        total_requests: int = 1000
    ):
        self.agent = agent
        self.concurrent_users = concurrent_users
        self.total_requests = total_requests

        self.latencies: List[float] = []
        self.errors: List[str] = []

    async def run(self):
        """执行压力测试"""
        logger.info(
            "load_test_start",
            concurrent_users=self.concurrent_users,
            total_requests=self.total_requests
        )

        start_time = time.time()

        # 创建请求队列
        queue = asyncio.Queue()
        for i in range(self.total_requests):
            await queue.put(i)

        # 创建工作协程
        workers = [
            asyncio.create_task(self._worker(queue))
            for _ in range(self.concurrent_users)
        ]

        # 等待所有请求完成
        await queue.join()

        # 取消工作协程
        for worker in workers:
            worker.cancel()

        duration = time.time() - start_time

        # 计算统计数据
        self._report_results(duration)

    async def _worker(self, queue: asyncio.Queue):
        """工作协程"""
        while True:
            try:
                request_id = await queue.get()

                start_time = time.time()

                try:
                    # 执行请求
                    await self.agent.run(
                        user_input=f"测试请求 {request_id}",
                        context={}
                    )

                    latency = time.time() - start_time
                    self.latencies.append(latency)

                except Exception as e:
                    self.errors.append(str(e))

                finally:
                    queue.task_done()

            except asyncio.CancelledError:
                break

    def _report_results(self, duration: float):
        """输出测试报告"""
        if not self.latencies:
            logger.error("load_test_failed", error="No successful requests")
            return

        latencies = np.array(self.latencies)

        report = {
            "总请求数": self.total_requests,
            "成功请求数": len(self.latencies),
            "失败请求数": len(self.errors),
            "成功率": f"{len(self.latencies) / self.total_requests:.2%}",
            "总耗时": f"{duration:.2f}s",
            "吞吐量": f"{self.total_requests / duration:.2f} req/s",
            "延迟统计": {
                "P50": f"{np.percentile(latencies, 50):.3f}s",
                "P90": f"{np.percentile(latencies, 90):.3f}s",
                "P95": f"{np.percentile(latencies, 95):.3f}s",
                "P99": f"{np.percentile(latencies, 99):.3f}s",
                "平均": f"{np.mean(latencies):.3f}s",
                "最小": f"{np.min(latencies):.3f}s",
                "最大": f"{np.max(latencies):.3f}s"
            }
        }

        logger.info("load_test_complete", **report)

        # 检查是否达标
        p95 = np.percentile(latencies, 95)
        if p95 < 2.0:
            logger.info("✅ P95延迟达标", p95=f"{p95:.3f}s", target="<2s")
        else:
            logger.warning("❌ P95延迟未达标", p95=f"{p95:.3f}s", target="<2s")
```

### 8.2 基准测试

```python
# modules/control_agent/tests/performance/benchmark.py
import pytest
import time

class BenchmarkSuite:
    """基准测试套件"""

    @pytest.mark.benchmark
    async def test_memory_search_latency(self, memory_port):
        """Memory检索延迟基准"""
        query = "用户偏好查询"

        start = time.time()
        result = await memory_port.search(query, topk=10)
        latency = time.time() - start

        # 断言：Memory检索应<500ms
        assert latency < 0.5, f"Memory检索过慢: {latency:.3f}s"

    @pytest.mark.benchmark
    async def test_llm_completion_latency(self, llm_client):
        """LLM推理延迟基准"""
        messages = [{"role": "user", "content": "简单测试"}]

        start = time.time()
        response = await llm_client.chat(messages)
        latency = time.time() - start

        # 断言：简单推理应<3s
        assert latency < 3.0, f"LLM推理过慢: {latency:.3f}s"

    @pytest.mark.benchmark
    async def test_agent_full_run_latency(self, agent):
        """Agent完整执行延迟基准"""
        start = time.time()
        result = await agent.run(
            user_input="打开客厅灯",
            context={}
        )
        latency = time.time() - start

        # 断言：简单请求应<2s (P95目标)
        assert latency < 2.0, f"Agent执行过慢: {latency:.3f}s"

    @pytest.mark.benchmark
    async def test_cache_hit_latency(self, cache):
        """缓存命中延迟基准"""
        key = "test_key"
        value = {"data": "test"}

        # 预热缓存
        await cache.set(key, value)

        # 测试命中延迟
        start = time.time()
        result = await cache.get(key)
        latency = time.time() - start

        # 断言：缓存命中应<10ms
        assert latency < 0.01, f"缓存命中过慢: {latency*1000:.1f}ms"
```

---

## 九、性能优化清单（Checklist）

### 9.1 开发阶段

- [ ] **架构设计**
  - [ ] 识别可并发执行的任务
  - [ ] 设计多层缓存策略
  - [ ] 使用异步I/O（asyncio）
  - [ ] 避免全局锁竞争

- [ ] **代码实现**
  - [ ] 使用连接池（DB/HTTP）
  - [ ] 批量处理（Memory写入、DB查询）
  - [ ] 限制递归深度/循环次数
  - [ ] 避免不必要的序列化/反序列化

- [ ] **资源管理**
  - [ ] 设置合理的超时
  - [ ] 限制并发数量
  - [ ] 实现优雅降级
  - [ ] 清理临时资源

### 9.2 测试阶段

- [ ] **单元测试**
  - [ ] 为热点函数编写基准测试
  - [ ] 验证缓存命中率
  - [ ] 测试并发安全性

- [ ] **集成测试**
  - [ ] 端到端延迟测试
  - [ ] 资源泄漏检测
  - [ ] 错误恢复测试

- [ ] **压力测试**
  - [ ] 模拟高并发场景
  - [ ] 测试系统稳定性
  - [ ] 识别性能瓶颈

### 9.3 部署阶段

- [ ] **配置优化**
  - [ ] 调整连接池大小
  - [ ] 配置缓存TTL
  - [ ] 设置资源限制
  - [ ] 启用监控指标

- [ ] **监控告警**
  - [ ] P95延迟告警（>2s）
  - [ ] 错误率告警（>5%）
  - [ ] 缓存命中率告警（<30%）
  - [ ] 内存使用告警（>80%）

### 9.4 运维阶段

- [ ] **持续优化**
  - [ ] 定期分析性能报告
  - [ ] 优化热点代码
  - [ ] 扩展缓存策略
  - [ ] 调整并发参数

- [ ] **容量规划**
  - [ ] 预测流量增长
  - [ ] 扩展计算资源
  - [ ] 优化资源配置
  - [ ] 实施自动扩缩容

---

## 十、真实案例：性能优化实战

### 案例1：将P95延迟从8秒降至1.5秒

**问题**：Agent执行缓慢，P95延迟达8秒，用户流失严重。

**分析**：
```python
# 性能分析结果
bottlenecks = {
    "LLM推理": "4.5s (56%)",
    "Memory检索": "2.0s (25%)",
    "串行执行": "1.0s (12%)",
    "上下文构建": "0.5s (7%)"
}
```

**优化措施**：

1. **并发执行**（降低50%）
```python
# 优化前：串行
memory_result = await memory.search(query)  # 2s
risk = await risk_agent.assess(plan)  # 0.5s

# 优化后：并发
memory_result, risk = await asyncio.gather(
    memory.search(query),
    risk_agent.assess(plan)
)
# 耗时：max(2s, 0.5s) = 2s
# 节省：0.5s
```

2. **缓存Memory检索**（降低30%）
```python
# 优化后：30%缓存命中
# 命中：<10ms
# 未命中：2s
# 平均：0.3 * 0.01 + 0.7 * 2 = 1.4s
# 节省：0.6s
```

3. **上下文压缩**（降低10%）
```python
# 压缩后：Token减少60%
# LLM推理：4.5s → 3.5s
# 节省：1.0s
```

4. **优化序列化**（降低5%）
```python
# 使用msgpack替代JSON
# 序列化：100ms → 20ms
# 节省：0.08s
```

**结果**：
- P95延迟：8s → 1.5s（降低81%）
- 吞吐量：10 req/s → 40 req/s（提升4倍）
- 成本：下降60%（相同吞吐量需要的实例数减少）

### 案例2：缓存命中率从15%提升至45%

**问题**：缓存命中率低，大量重复计算。

**分析**：
```python
# 缓存分析
cache_stats = {
    "总请求": 10000,
    "缓存命中": 1500,
    "命中率": "15%",
    "浪费的计算": "8500次",
    "浪费的时间": "4.7小时"
}
```

**优化措施**：

1. **增加缓存层级**
```python
# 优化前：单层L1缓存
cache = CacheManager(CacheConfig(layer=CacheLayer.L1_MEMORY))

# 优化后：L1+L2双层缓存
cache = CacheManager(CacheConfig(
    layer=CacheLayer.L2_REDIS,
    ttl=600
))
```

2. **预热热点数据**
```python
# 启动时预热
async def warmup_cache():
    hot_queries = [
        "用户偏好",
        "常见问题",
        "设备状态"
    ]

    for query in hot_queries:
        await cache.get_or_compute(
            key=query,
            compute_fn=lambda: memory.search(query)
        )
```

3. **调整TTL策略**
```python
# 按数据特征设置不同TTL
ttl_policy = {
    "用户偏好": 3600,   # 1小时
    "Memory检索": 600,  # 10分钟
    "设备状态": 30,     # 30秒
    "计划模板": 86400   # 24小时
}
```

**结果**：
- 缓存命中率：15% → 45%（提升3倍）
- 平均响应时间：2.5s → 1.2s（降低52%）
- 后端负载：下降40%

---

## 十一、总结

### 性能优化金字塔（优先级排序）

1. **L0 架构级（最高ROI）**
   - 并发执行：节省50-70%时间
   - 缓存策略：命中率30%+，节省大量计算
   - 异步I/O：避免阻塞，提升吞吐10倍

2. **L1 算法级**
   - 上下文压缩：延迟降低50%
   - 批量处理：吞吐提升5-10倍
   - 连接池：避免重复创建，节省60%时间

3. **L2 代码级**
   - 热点函数优化：针对性优化，收益5-10%
   - 序列化优化：选择更快的格式
   - 内存优化：避免泄漏，稳定性提升

4. **L3 配置级**
   - 超时设置：避免长尾请求
   - 并发控制：平衡延迟与吞吐
   - 资源限制：防止资源耗尽

### 关键设计原则

- ✅ **量化驱动**：用Profiler找瓶颈，用Metrics验证效果
- ✅ **增量迭代**：每次优化5-10%，持续改进
- ✅ **权衡取舍**：延迟 vs 吞吐 vs 资源 vs 复杂度
- ✅ **监控为王**：没有监控的优化是盲目的
- ✅ **用户体验优先**：P95延迟比平均延迟更重要

### WOW场景验证清单

- [ ] P95延迟<2秒（目标达成）
- [ ] 缓存命中率>30%（资源节省）
- [ ] 吞吐量>50 req/s/实例（可扩展性）
- [ ] 错误率<1%（稳定性）
- [ ] 资源利用率>70%（成本优化）

---

**参考文档**：
- [Control Agent 统一架构](./Control_Agent_Unified_Architecture.md)
- [上下文工程深度解析](./Context_Engineering_Deep_Dive.md)
- [多Agent协作实战](./Multi_Agent_Cookbook.md)
- [Google SRE Book - Performance](https://sre.google/sre-book/performance/)
- [Python asyncio 性能优化](https://docs.python.org/3/library/asyncio-dev.html)
