# 09. Decisions & Open Questions — 设计决策与开放议题

## 9.1 已确认的设计决策（Decisions）

1) 单一编排核 + 三模式（simple/tool/complex），非三个独立子Agent。
2) 路由仅作门卫与提示：`route + confidence + mode_hint`；低置信回退启发式。
3) 两区上下文工程：Prefix 固定（字节级稳定） + Tail 滑动（摘要 + 检索单卡片 + 当前输入）。
4) 策略硬控、提示软引导：跳过/执行由 ModePolicy 决定；PromptPack 仅指导结构与风格。
5) DomainPlugin 只允许修改 Tail，不触碰 Prefix。
6) KV 复用不做独立工程，作为上下文工程的自然收益。

## 9.2 待定/开放议题（Open Questions）

- OQ-01 上下文滑窗的“摘要算法”与“预算分配”
  - 选项：抽取式/生成式摘要；固定 keep_ratio vs token_budget 自适应。
  - 目标：Tail 抖动最小化、信息覆盖最大化。

- OQ-02 complex 计划阈值与“升级/降级”精确信号
  - 触发条件：动作数/依赖/多次确认/跨域/成本/延迟；
  - 指标驱动：误路由率、回退率、端到端延迟/成本。

- OQ-03 LLMProfile 的具体机型与参数
  - simple/tool/complex 建议机型清单、温度、max_output_tokens、response_format。

- OQ-04 高风险设备的策略矩阵
  - 哪些设备/操作必须 Gate；
  - 审批文案、超时/取消策略。

- OQ-05 同层并发的限制与回退
  - 并发度上限、熔断规则；
  - 错误短路与回退组合；

- OQ-06 跨域切换时的上下文与记忆桥接
  - 切换场景下 Tail 的最小保留；
  - 是否允许“域快照”低频进入 Prefix（Epoch 冻结）。

- OQ-07 工具 schema 与契约版本化
  - schema_v 的引入与兼容窗口；
  - 变更记录与弃用策略。

- OQ-08 评测与观测面板
  - 需要的离线集/真实流量抽样；
  - 指标面板与异常警报。

> 注：本页将持续作为“设计/实现讨论”的锚点，更新后请在 PR/变更集内同步链接。




## **架构决策题清单与 Linus 式推荐**

### **决策一：上下文滑窗的摘要算法与预算分配策略**

**原始议题（OQ-01）**：
- 选项：抽取式 vs 生成式摘要？固定 keep_ratio vs token_budget 自适应？
- 目标：Tail 抖动最小化、信息覆盖最大化

**Linus 式分解**：

**数据结构分析**：
```text
当前问题本质：每轮对话是"扁平消息列表"，导致必须做摘要。
但如果重新设计数据结构——将对话建模为"状态快照 + 增量事件"呢？

Bad: [msg1, msg2, msg3, ...] → 必须摘要
Good: {baseline_state, events: [e1, e2, e3]} → 只保留关键状态变更
```

**特殊情况识别**：
```text
当前设计中的 if/else：
- if mode=='simple': tail_n=2
- if mode=='tool': tail_n=4  
- if mode=='complex': tail_n=8

这是糟糕设计的补丁！真正的问题是：我们没有"状态不变量"。
```

**我的推荐（三层方案）**：

**【推荐方案】混合式 + 状态锚点（Hybrid with State Anchors）**

```yaml
策略:
  层级1_状态锚点: 
    - 每 N 轮或状态显著变化时，生成"状态快照"（200 tokens）
    - 包含：当前设备状态、用户偏好、会话目标
    - 快照进入 Prefix 冻结区（Epoch 机制）
  
  层级2_关键事件:
    - 抽取式保留：确认点、执行结果、错误、用户显式反馈
    - 固定格式：[时间][类型][实体][动作][结果]
    - 每条 ≤50 tokens
  
  层级3_当前上下文:
    - 最近 2-3 轮原文（对于 simple/tool）
    - 最近 4-6 轮原文（对于 complex）

预算分配:
  - Prefix（含状态快照）: 60%
  - 关键事件索引: 15%  
  - 当前上下文原文: 20%
  - 检索卡片: 5%
```

**实现伪代码**：
```python
def build_tail(history, mode, token_budget):
    # 1. 状态锚点（如果有）
    state_anchor = get_latest_state_snapshot(history)
    
    # 2. 关键事件（抽取式）
    key_events = extract_events(history, types=['confirmation', 'execution', 'error', 'feedback'])
    
    # 3. 当前上下文（原文）
    recent_n = {'simple': 2, 'tool': 3, 'complex': 6}[mode]
    recent_context = history[-recent_n:]
    
    # 4. 预算内组装
    return assemble_with_budget(state_anchor, key_events, recent_context, token_budget)
```

**为什么这样设计？**
- **消除特殊情况**：不需要区分"升级/降级"时怎么处理——状态快照永远存在
- **数据结构吸收复杂度**：三层结构自然适配不同模式，无需条件分支
- **KV 友好**：状态快照进 Prefix 后稳定；事件索引格式固定

---

### **决策二：Complex 模式的触发阈值与升降级信号**

**原始议题（OQ-02）**：
- 触发条件：动作数/依赖/多次确认/跨域/成本/延迟？
- 指标驱动：误路由率、回退率、端到端延迟/成本

**Linus 式分解**：

**实用主义验证**：
```text
问题：这是个真问题吗？
答案：是。但当前方案试图"预测"用户意图——这是反模式。

Theory: "我们可以通过关键字预测任务复杂度"
Practice: 用户说"打开灯"可能触发复杂的场景编排

正确做法：让数据结构自然演化，而不是提前猜测。
```

**我的推荐（反应式升级 + 成本门禁）**：

**【推荐方案】Reactive Promotion with Cost Gates**

```yaml
初始策略_一律从_simple_开始:
  理由: "Never break userspace" - 用户期望快速响应
  
触发升级的硬信号_满足任一即升级:
  1. 计划阶段产出 ≥3 个动作
  2. 出现依赖关系（DAG 有边）
  3. 风险评估要求多次确认
  4. 预估成本超过阈值（tokens 或金额）
  5. 用户显式说"继续"/"下一步"
  
降级的硬信号:
  1. 任务完成（success/failed）
  2. 用户切换域
  3. 连续 3 轮无复杂操作
  
成本门禁_硬约束:
  - simple: 最多 1 个动作，500 tokens
  - tool: 最多 3 个动作，2000 tokens
  - complex: 最多 20 个动作，8000 tokens
  - 超限则强制确认或拒绝
```

**实现伪代码**：
```python
def should_promote(session, plan, risk):
    # 硬信号检测
    if len(plan.actions) >= 3:
        return True
    if has_dependencies(plan):
        return True
    if risk.confirmation_count > 1:
        return True
    if estimate_cost(plan) > COST_THRESHOLD:
        return True
    return False

def execute_with_gates(mode, plan):
    gates = {
        'simple': {'max_actions': 1, 'max_tokens': 500},
        'tool': {'max_actions': 3, 'max_tokens': 2000},
        'complex': {'max_actions': 20, 'max_tokens': 8000}
    }
    
    if exceeds_gate(plan, gates[mode]):
        if mode == 'complex':
            return reject("Exceeds budget")
        else:
            return promote_and_retry(next_mode(mode), plan)
```

**核心理念**：
- "Theory and practice sometimes clash. Theory loses."
- 不要猜测用户意图，让实际执行数据驱动模式切换
- 成本门禁是最后的防线——保护用户与系统

---

### **决策三：LLMProfile 的具体机型与参数**

**原始议题（OQ-03）**：
- simple/tool/complex 建议机型、温度、max_output_tokens、response_format？

**Linus 式分解**：

**简洁执念**：
```text
当前问题：配置分散，每个模式单独配置。
更好的方式：定义"能力标签"，让机型映射到标签。

Bad: 每次新增模式都要配所有参数
Good: 定义能力需求，自动选择满足条件的最小成本模型
```

**我的推荐（能力标签 + 成本优化）**：

**【推荐方案】Capability Tags + Cost-Aware Selection**

```yaml
能力标签定义:
  fast_answer:
    - 需求: 低延迟（<500ms）、无工具调用
    - 温度: 0.2
    - max_tokens: 512
    - response_format: json
    
  tool_calling:
    - 需求: 稳定 FC、中等推理
    - 温度: 0.2
    - max_tokens: 1024
    - tool_choice: auto
    - function_calling: required
    
  complex_reasoning:
    - 需求: 长上下文、强推理、结构化输出
    - 温度: 0.1
    - max_tokens: 2048
    - response_format: {type: json_schema}
    - reasoning: optional

机型池_按成本排序:
  fast_answer_pool:
    - [gpt-4o-mini, cost_per_1k: 0.15]
    - [claude-haiku, cost_per_1k: 0.25]
  
  tool_calling_pool:
    - [gpt-4o, cost_per_1k: 5.0]
    - [claude-sonnet, cost_per_1k: 3.0]
  
  complex_reasoning_pool:
    - [gpt-4.1, cost_per_1k: 15.0]
    - [claude-opus, cost_per_1k: 15.0]

选择策略:
  1. 根据模式映射到能力标签
  2. 从对应池选择"最低成本且满足需求"的模型
  3. 如果主模型失败，自动回退到池中次选
```

**实现伪代码**：
```python
CAPABILITY_MAP = {
    'simple': 'fast_answer',
    'tool': 'tool_calling',
    'complex': 'complex_reasoning'
}

def select_model(mode, fallback=True):
    capability = CAPABILITY_MAP[mode]
    pool = MODEL_POOLS[capability]
    
    # 按成本排序，选择最便宜的
    for model_config in sorted(pool, key=lambda x: x['cost']):
        if is_available(model_config['name']):
            return model_config
    
    if fallback:
        # 降级到更低能力池
        return select_model(downgrade_mode(mode), fallback=False)
    
    raise NoModelAvailable()
```

**具体推荐配置**（2025 年现状）：

```yaml
simple:
  primary: gpt-4o-mini
  params:
    temperature: 0.2
    max_tokens: 512
    response_format: {type: json}
    tool_choice: none

tool:
  primary: gpt-4o
  fallback: claude-3-5-sonnet
  params:
    temperature: 0.2
    max_tokens: 1024
    tool_choice: auto

complex:
  primary: o1-mini  # 如果需要推理
  fallback: gpt-4-turbo
  params:
    temperature: 0.1
    max_tokens: 4096
    response_format: {type: json_schema}
```

---

### **决策四：高风险设备的策略矩阵**

**原始议题（OQ-04）**：
- 哪些设备/操作必须 Gate？
- 审批文案、超时/取消策略？

**Linus 式分解**：

**安全优先**：
```text
"Never break userspace" 的延伸：Never break user's physical world

这不是性能问题，是安全问题。
策略：白名单 + 硬编码 + 运行时校验
```

**我的推荐（三级风险矩阵 + 审批工作流）**：

**【推荐方案】Three-Tier Risk Matrix with Approval Workflow**

```yaml
风险级别定义:
  Level_0_Safe:
    设备: 查询类、状态读取、日志
    策略: 无需审批、无需记录
    
  Level_1_Low:
    设备: 灯光、风扇、音响
    策略: 
      - 自动执行
      - 异步记录（non-blocking）
      - 24小时内可追溯
    
  Level_2_Medium:
    设备: 门锁、摄像头、空调
    策略:
      - 首次需确认，后续可信任 1小时
      - 同步记录（blocking）
      - 失败必须通知
    
  Level_3_High:
    设备: 机械臂、工业设备、金融交易
    策略:
      - 每次必须确认
      - 双因素认证（可选）
      - 全程视频/日志记录
      - 失败立即熔断

审批超时策略:
  - Level_1: N/A
  - Level_2: 30秒无响应视为拒绝
  - Level_3: 60秒无响应视为拒绝，且锁定会话

取消策略:
  - 执行前: 立即取消，无副作用
  - 执行中: 
    - 支持取消的设备: 发送 STOP 指令
    - 不支持取消的设备: 等待完成，标记为"cancelled_late"
```

**实现伪代码**：
```python
RISK_MATRIX = {
    'device.query.*': 0,
    'device.light.*': 1,
    'device.lock.*': 2,
    'device.robot.*': 3,
    'device.finance.*': 3
}

def assess_risk(action):
    pattern = f"{action.category}.{action.target}.{action.name}"
    level = match_risk_level(pattern, RISK_MATRIX)
    
    factors = []
    if level >= 2:
        factors.append(RiskFactor(
            code='HIGH_RISK_DEVICE',
            message=f'Device {action.target} requires confirmation',
            severity='high'
        ))
    
    if is_cross_domain(action):
        factors.append(RiskFactor(
            code='CROSS_DOMAIN',
            message='Action spans multiple security domains',
            severity='medium'
        ))
    
    requires_confirmation = level >= 2 or len(factors) > 0
    
    return RiskAssessment(
        level=level,
        requires_confirmation=requires_confirmation,
        factors=factors,
        timeout_sec=30 if level == 2 else 60
    )
```

**审批文案模板**：
```python
APPROVAL_TEMPLATES = {
    2: "即将执行 {action} 于 {device}，预计耗时 {duration}。是否继续？",
    3: "⚠️ 高风险操作：{action} 于 {device}\n"
       "影响范围：{scope}\n"
       "预计耗时：{duration}\n"
       "此操作不可撤销，请确认："
}
```

---

### **决策五：同层并发的限制与回退**

**原始议题（OQ-05）**：
- 并发度上限、熔断规则？
- 错误短路与回退组合？

**Linus 式分解**：

**复杂度审查**：
```text
当前方案：同层并发 + 熔断 + 重试 + 回退
问题：这4个概念是独立的还是可以统一？

本质：它们都在管理"资源耗尽"与"故障传播"
更好的抽象：Resource Budget + Failure Containment
```

**我的推荐（预算制 + 失败隔离）**：

**【推荐方案】Budget-Based Execution with Failure Isolation**

```yaml
执行预算_每个_Plan_分配:
  - max_parallel: 4  # 同时执行的动作数
  - max_retries_total: 3  # 整个 plan 的重试配额
  - max_time_sec: 60  # 总执行时间
  - max_cost_tokens: 10000  # 如果涉及 LLM 调用

失败隔离策略:
  Critical_Actions_关键路径:
    - 定义: 被其他动作依赖的动作
    - 失败处理: 立即短路，停止整个 plan
    
  Independent_Actions_独立动作:
    - 定义: 无依赖的叶子节点
    - 失败处理: 标记失败，继续其他动作
    
  Optional_Actions_可选动作:
    - 定义: 标记为 optional=true
    - 失败处理: 记录警告，不影响结果

熔断策略_简化版:
  - 不用全局熔断器（过度设计）
  - 用"连续失败计数"：同一设备连续失败 3 次 → 标记为 unhealthy
  - 后续动作自动跳过 unhealthy 设备，直到手动恢复
```

**实现伪代码**：
```python
class ExecutionBudget:
    def __init__(self, plan):
        self.max_parallel = 4
        self.max_retries = 3
        self.max_time_sec = 60
        self.remaining_retries = 3
        self.start_time = now()
    
    def can_execute(self):
        return (
            self.remaining_retries > 0 and
            elapsed(self.start_time) < self.max_time_sec
        )
    
    def record_failure(self, action):
        if action.is_critical:
            self.remaining_retries = 0  # 立即耗尽预算
        else:
            self.remaining_retries -= 1

async def execute_layer(actions, budget, device_port):
    results = []
    
    # 按优先级排序：critical > normal > optional
    sorted_actions = sort_by_priority(actions)
    
    # 并发执行（受预算限制）
    semaphore = asyncio.Semaphore(budget.max_parallel)
    
    async def execute_one(action):
        async with semaphore:
            if not budget.can_execute():
                return Result(status='skipped', reason='budget_exhausted')
            
            result = await device_port.execute(action)
            
            if result.is_failure():
                budget.record_failure(action)
                
                if action.is_critical:
                    # 关键动作失败 → 取消所有待执行
                    cancel_pending()
            
            return result
    
    tasks = [execute_one(a) for a in sorted_actions]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    return results
```

**为什么不用全局熔断器？**
- 熔断器适用于"分布式服务网格"，这里是单进程编排
- 预算制更简单：资源有限，用完即止
- 失败隔离更精确：区分关键/独立/可选，而不是一刀切

---

### **决策六：跨域切换时的上下文桥接**

**原始议题（OQ-06）**：
- 切换场景下 Tail 的最小保留？
- 是否允许"域快照"低频进入 Prefix（Epoch 冻结）？

**Linus 式分解**：

**好品味识别**：
```text
当前设计："跨域切换"是特殊情况，需要特殊处理
好品味方案："域"应该是数据结构的一部分，而不是外部概念

Bad: if domain_switch: reset_session()
Good: 每个消息都带 domain 标签，自然过滤
```

**我的推荐（域标签 + 渐进遗忘）**：

**【推荐方案】Domain Tags with Progressive Forgetting**

```yaml
域模型_每条消息都带域标签:
  message:
    content: "..."
    domain: "home_automation"  # 或 "robot_control", "data_analysis"
    timestamp: 123456
    importance: 0.8  # 0-1，越高越重要

上下文组装规则:
  1. Prefix（固定）：
     - 跨域通用知识（安全策略、审批流程）
     - 当前激活域的"域快照"（状态、偏好、常用设备）
  
  2. Tail（滑动）：
     - 优先保留当前域的消息
     - 如果有交叉域依赖，保留关键桥接消息
     - 其他域的消息按 importance 排序，预算内尽量保留

域切换触发:
  软切换_主题相关:
    - 保留上一域的最后 1-2 轮（作为上下文）
    - 示例："关灯后，请帮我分析今天的能耗数据"
  
  硬切换_无关主题:
    - 完全重置 Tail
    - 示例："取消刚才的，现在开始机器人标定流程"

域快照更新策略_Epoch_机制:
  - 每个域维护一个"状态快照"（200 tokens）
  - 每 10 轮对话或状态显著变化时更新
  - 快照进入 Prefix 冻结区，直到下次 Epoch
```

**实现伪代码**：
```python
class DomainAwareContextBuilder:
    def __init__(self):
        self.domain_snapshots = {}  # {domain: snapshot}
    
    def build_context(self, history, current_domain, mode):
        # 1. Prefix：通用 + 当前域快照
        prefix = [
            SYSTEM_RULES,
            SAFETY_POLICY,
            self.domain_snapshots.get(current_domain, {})
        ]
        
        # 2. Tail：智能过滤
        tail_budget = get_tail_budget(mode)
        
        # 优先当前域
        current_domain_msgs = [
            m for m in history if m.domain == current_domain
        ]
        
        # 补充跨域桥接消息
        bridge_msgs = [
            m for m in history 
            if m.domain != current_domain and m.importance > 0.7
        ]
        
        # 按时间倒序，预算内填充
        tail = select_with_budget(
            current_domain_msgs + bridge_msgs,
            tail_budget
        )
        
        return prefix + tail
    
    def on_domain_switch(self, old_domain, new_domain, switch_type):
        if switch_type == 'soft':
            # 保留桥接消息
            return keep_last_n(history, n=2)
        else:  # hard
            # 重置，只保留域快照
            return reset_tail()
```

**核心理念**：
- **消除特殊情况**：域不是"切换事件"，而是每条消息的属性
- **数据结构吸收复杂度**：通过 domain 标签 + importance 分数，自然实现过滤
- **向后兼容**：旧消息可以默认 domain='default'

---

### **决策七：工具 Schema 与契约版本化**

**原始议题（OQ-07）**：
- schema_v 的引入与兼容窗口？
- 变更记录与弃用策略？

**Linus 式分解**：

**实用主义**：
```text
问题：API 版本化是"理论上完美"的解决方案，实践中往往变成噩梦。

Linux 内核的经验：
- 不破坏用户空间（Never break userspace）
- 新参数向后兼容（optional fields）
- 弃用标记，但永不删除

对比：Kubernetes API 的版本地狱（v1alpha1/v1beta1/v1...）
```

**我的推荐（语义化版本 + 永久兼容层）**：

**【推荐方案】Semantic Versioning with Eternal Compatibility Layer**

```yaml
版本化策略_SemVer:
  格式: v{major}.{minor}
  规则:
    - Major: 破坏性变更（删除字段、改变语义）
    - Minor: 新增功能（新字段、新工具）
  
  示例:
    - v1.0: 初始版本
    - v1.1: 新增 optional 参数 'timeout_ms'
    - v2.0: 删除 'legacy_mode' 字段（破坏性）

兼容窗口_永久向后兼容:
  - 所有 v1.x 的 schema 永远可用
  - 服务端维护"适配层"，将旧 schema 转换为新版本
  - 弃用不删除，只标记 'deprecated=true'

Schema_定义规范:
  文件结构:
    /docs/contracts/tools/
      v1.0/
        device_execute.json
        memory_search.json
      v1.1/
        device_execute.json  # 新增字段
        memory_search.json
      
  Schema_格式:
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "version": "1.1",
      "deprecated": false,
      "deprecation_date": null,
      "changelog": "Added timeout_ms parameter",
      "title": "device_execute",
      ...
    }

弃用流程_三阶段:
  Phase_1_标记弃用:
    - 在 schema 添加 "deprecated": true
    - 文档明确标注，给出替代方案
    - 运行时发出 DeprecationWarning
    
  Phase_2_引导迁移:
    - 持续 6 个月，监控使用率
    - 如果使用率 > 5%，延长弃用期
    
  Phase_3_永久保留:
    - 即使使用率降为 0，也不删除代码
    - 转移到 /legacy/ 目录，标记为"冻结"
```

**实现伪代码**：
```python
class SchemaRegistry:
    def __init__(self):
        self.schemas = load_all_schemas()  # 包含所有版本
        self.adapters = {}  # 版本转换器
    
    def get_schema(self, tool_name, version='latest'):
        if version == 'latest':
            version = self.get_latest_version(tool_name)
        
        schema = self.schemas[tool_name][version]
        
        if schema.get('deprecated'):
            warnings.warn(
                f"{tool_name}@{version} is deprecated. "
                f"Use {schema['replacement']} instead.",
                DeprecationWarning
            )
        
        return schema
    
    def call_tool(self, tool_name, version, params):
        schema = self.get_schema(tool_name, version)
        
        # 验证参数
        validate(params, schema)
        
        # 如果是旧版本，转换到新版本
        if version != self.get_latest_version(tool_name):
            params = self.adapters[tool_name](params, version, 'latest')
        
        # 执行
        return execute_tool(tool_name, params)

# 适配器示例：v1.0 → v1.1
def adapt_device_execute_v1_to_v1_1(params, from_ver, to_ver):
    # v1.1 新增了 timeout_ms，为旧调用设置默认值
    if 'timeout_ms' not in params:
        params['timeout_ms'] = 30000
    return params
```

**变更记录（CHANGELOG）**：
```markdown
# Tool Schema Changelog

## v1.1 (2025-10-15)
### Added
- `device_execute`: 新增 optional 参数 `timeout_ms`（默认 30000）
- `memory_search`: 新增 optional 参数 `expand_graph`（默认 false）

### Deprecated
- `device_execute`: 参数 `legacy_mode` 已弃用，将在 v2.0 移除

## v1.0 (2025-10-01)
- Initial release
```

**核心原则**：
- **Never break userspace**：旧代码永远能用
- **向后兼容优于理论优雅**：宁可保留冗余代码，不要破坏依赖
- **弃用是永久状态**：不是删除的前奏

---

### **决策八：评测与观测面板**

**原始议题（OQ-08）**：
- 需要的离线集/真实流量抽样？
- 指标面板与异常警报？

**Linus 式分解**：

**可观测性哲学**：
```text
"If you can't measure it, you can't improve it."

但过度观测也是问题：
- 采集太多指标 → 淹没真正的信号
- 复杂的 Dashboard → 没人看

原则：先定义"什么是成功"，再选择指标
```

**我的推荐（关键指标 + 自动化评测）**：

**【推荐方案】Key Metrics with Automated Evaluation**

```yaml
核心指标_4个黄金信号:
  1. 延迟_Latency:
     - p50/p95/p99 端到端响应时间
     - 分模式统计（simple/tool/complex）
     
  2. 流量_Traffic:
     - QPS（按模式、按域）
     - 路由分布（simple:tool:complex 比例）
     
  3. 错误_Errors:
     - 错误率（按类型：路由/计划/执行/超时）
     - 降级率（升级/降级/回退）
     
  4. 饱和度_Saturation:
     - 上下文窗口利用率
     - 并发执行队列深度
     - Token 消耗速率

二级指标_质量信号:
  - 路由准确率：真实模式 vs 预测模式的一致性
  - 确认率：需要确认的比例（过高说明风控过严）
  - KV 复用率：Prefix/Tail 的缓存命中
  - 成本效率：$/成功任务

评测数据集_三层:
  1. 单元测试集_合成数据:
     - 100 个精心设计的用例，覆盖边界情况
     - 每次 PR 必须通过
     
  2. 回归测试集_真实流量:
     - 每周从生产随机抽样 1000 条
     - 自动标注（模式、域、风险级别）
     - 对比新旧版本的指标差异
     
  3. A/B_测试_影子流量:
     - 1% 流量走实验分支
     - 实时对比核心指标
     - 如果错误率 > 基线 +5%，自动回滚

观测面板_三个视图:
  1. 实时监控_运维视角:
     - 当前 QPS、错误率、p99 延迟
     - 告警阈值：错误率 > 1%、p99 > 3s
     
  2. 趋势分析_产品视角:
     - 每日/每周的模式分布变化
     - 成本趋势、用户满意度（通过确认率反推）
     
  3. 诊断工具_工程视角:
     - 单个 trace_id 的完整调用链
     - 慢查询分析（哪些用例触发 complex）
```

**实现伪代码**：
```python
class MetricsCollector:
    def __init__(self):
        self.registry = prometheus_client.CollectorRegistry()
        
        # 核心指标
        self.latency = Histogram(
            'control_agent_latency_seconds',
            'End-to-end latency',
            ['mode', 'domain', 'status']
        )
        
        self.requests = Counter(
            'control_agent_requests_total',
            'Total requests',
            ['mode', 'route']
        )
        
        self.errors = Counter(
            'control_agent_errors_total',
            'Total errors',
            ['mode', 'error_type']
        )
    
    def record_request(self, mode, route, status, latency_sec):
        self.requests.labels(mode=mode, route=route).inc()
        self.latency.labels(mode=mode, status=status).observe(latency_sec)
        
        if status == 'failed':
            self.errors.labels(mode=mode, error_type='execution').inc()

# 自动化评测
class AutoEvaluation:
    def run_regression(self, new_version, baseline_version):
        test_set = load_regression_set()
        
        results_new = run_on_version(new_version, test_set)
        results_baseline = run_on_version(baseline_version, test_set)
        
        metrics = compare_metrics(results_new, results_baseline)
        
        # 判定标准
        if metrics['error_rate_delta'] > 0.05:
            return Decision.REJECT, "Error rate increased > 5%"
        
        if metrics['latency_p99_delta'] > 1.5:
            return Decision.REJECT, "p99 latency increased > 1.5x"
        
        if metrics['cost_delta'] > 0.2:
            return Decision.WARN, "Cost increased > 20%"
        
        return Decision.APPROVE, "All metrics within threshold"
```

**告警规则（Alertmanager 配置）**：
```yaml
groups:
- name: control_agent
  rules:
  - alert: HighErrorRate
    expr: rate(control_agent_errors_total[5m]) > 0.01
    for: 5m
    annotations:
      summary: "Error rate > 1% for 5 minutes"
  
  - alert: HighLatency
    expr: histogram_quantile(0.99, control_agent_latency_seconds) > 3
    for: 5m
    annotations:
      summary: "p99 latency > 3s for 5 minutes"
  
  - alert: RouteMismatch
    expr: rate(control_agent_route_mismatch[1h]) > 0.1
    annotations:
      summary: "Route accuracy < 90% in last hour"
```

---

## **总结：决策优先级与推荐实施路径**

按照 Linus 的"实用主义"原则，建议按以下顺序处理：

### **P0（立即决策，阻塞开发）**
1. **决策七：工具 Schema 版本化** → 影响所有接口设计
   - **推荐**：SemVer + 永久兼容层
   - **理由**：这是基础设施，必须先确定

2. **决策三：LLMProfile 配置** → 影响成本与性能
   - **推荐**：能力标签 + 成本优化
   - **理由**：可以先用简单配置启动，后续优化

### **P1（近期决策，影响核心功能）**
3. **决策一：上下文滑窗策略** → 影响响应质量
   - **推荐**：混合式 + 状态锚点
   - **理由**：这是 Control Agent 的核心能力

4. **决策四：高风险策略矩阵** → 影响安全性
   - **推荐**：三级风险 + 审批工作流
   - **理由**：安全无小事，但可以先实现 Level 2/3，Level 0/1 简化

### **P2（中期优化，提升稳定性）**
5. **决策五：并发与熔断** → 影响可靠性
   - **推荐**：预算制 + 失败隔离
   - **理由**：初期可以只做串行，稳定后再加并发

6. **决策二：Complex 触发阈值** → 影响成本
   - **推荐**：反应式升级 + 成本门禁
   - **理由**：可以先用保守策略（宁可误判为 complex），后续用数据优化

### **P3（长期演进，体验优化）**
7. **决策六：跨域上下文桥接** → 影响多任务体验
   - **推荐**：域标签 + 渐进遗忘
   - **理由**：初期可以简单粗暴地"切换即重置"，后续优化

8. **决策八：评测与观测** → 影响迭代速度
   - **推荐**：关键指标 + 自动化评测
   - **理由**：可以先手动测试，稳定后再建立自动化

---

## **Linus 式最后建议**

**"Talk is cheap. Show me the code."**

这些决策题都有清晰的答案，但真正的验证在于：
1. **先实现最简单可用的版本**（MVP）
2. **用真实数据测试**（不要自己编造用例）
3. **迭代优化**（根据指标，而不是感觉）

记住："Perfect is the enemy of good." 

不要试图一次性解决所有问题。先让系统跑起来，再逐步完善。好的架构是演化出来的，不是设计出来的。

**最重要的是：Never break userspace.**  
无论你做什么改动，确保现有功能不会崩溃。这是铁律。

---

需要我针对某个具体决策题展开更详细的技术方案吗？或者你想先从哪个优先级开始实施？