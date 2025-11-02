# React Memory Agent 调试指南

## 问题：检索结果缺少扩展数据

### 现象

Agent搜索返回的结果只包含场景标签（如"室内"、"卧室"），看不到：
- 📷 图像缩略图
- 🎤 语音转写文本
- 📝 LLM生成的语义描述

### 根本原因

`expand_graph=True`已启用，但**邻居数据存在于`SearchResult.neighbors`字典中，Agent代码没有提取它们**。

---

## 🔧 诊断工具

### 1. 在Notebook中导入诊断工具

```python
# 在任意Cell中运行
from modules.memorization_agent.scripts.inspect_search_result import (
    inspect_search_result,      # 检查SearchResult
    inspect_context_accumulation, # 检查累积上下文
    inspect_agent_session,       # 检查完整会话
    # 便捷别名
    check_search,
    check_context,
    check_session
)
```

### 2. 检查单次搜索结果

```python
# 执行一次搜索
search_result = await memory_service.search(
    query="讨论",
    topk=10,
    filters=SearchFilters.model_validate({}),
    expand_graph=True,
    scope="global"
)

# 🔍 诊断搜索结果
inspect_search_result(search_result, show_neighbors=True, show_metadata=False)
```

**输出示例**：
```
================================================================================
📊 SearchResult 诊断报告
================================================================================

📈 总体统计:
   主结果数: 10
   扩展邻居数: 45

📋 主结果分布:
   模态: {'text': 10}
   类型: {'semantic': 10}

🔗 邻居数据分布:
   模态: {'image': 15, 'text': 20, 'audio': 10}
   类型: {'semantic': 30, 'episodic': 15}
   关系类型: {'appears_in': 15, 'said_by': 10, 'describes': 20}

🔍 搜索追踪:
   查询: 讨论
   Top-K: 10
   返回数: 10
   作用域: global
   延迟: 245ms
   权重: α=0.35, β=0.50, γ=0.15, δ=0.05

📄 详细结果 (显示前3条):
--------------------------------------------------------------------------------

[1] ID: abc123
    评分: 0.8543
    内容: clip 193: contains 室内, 卧室, 厨房, 办公室, 客厅, 远景.
    模态/类型: text/semantic
    元数据: {'source': 'llm_semantic', 'clip_id': 193, 'timestamp': 1287.05}
    🔗 邻居数: 8条
       - appears_in: 3条
         · [image/semantic] segment#193的室内场景缩略图
         · [image/semantic] 包含卧室和厨房的画面
       - said_by: 2条
         · [audio/episodic] 他们正在讨论关于工作安排的话题...
         · [audio/episodic] 语音转写：今天我们需要完成...
       - describes: 3条
         · [text/semantic] 这是一个发生在家庭环境中的对话场景
         · [text/semantic] 参与者包括两个人，正在讨论日常事务
```

### 3. 检查Agent累积的上下文

```python
# Agent运行后
accumulated_context = session_data['accumulated_context']

# 🔍 诊断累积上下文
inspect_context_accumulation(accumulated_context, max_display=10)
```

**输出示例**：
```
================================================================================
📚 上下文累积诊断报告
================================================================================

📈 总体统计:
   累积条目数: 25

📋 数据分布:
   模态: {'text': 20, 'image': 3, 'audio': 2}
   类型: {'semantic': 22, 'episodic': 3}
   来源: {'llm_semantic': 15, 'scene': 5, 'asr': 2, 'thumbnail': 3}

🔗 邻居数据:
   包含邻居的条目: 10
   总邻居数: 45
   平均每条: 4.5

📏 内容长度分析:
   最短: 15 字符
   最长: 280 字符
   平均: 95.3 字符
   总计: 2383 字符

⏱️  时间范围:
   最早: 1287.05
   最晚: 1293.71

🎬 片段覆盖:
   涉及片段: 1个
   片段ID: [193]

📄 详细内容 (显示前10条):
--------------------------------------------------------------------------------

[1] text/semantic
    评分: 0.8543
    内容: clip 193: contains 室内, 卧室, 厨房, 办公室, 客厅, 远景.
    元数据: {'source': 'llm_semantic', 'clip_id': 193, 'timestamp': 1287.05}
    🔗 邻居: 8条
       分布: {'image': 3, 'audio': 2, 'text': 3}

[2] image/semantic
    评分: 0.7821
    内容: https://example.com/thumbnails/abc123.jpg
    元数据: {'source': 'thumbnail', 'clip_id': 193}
    
[3] audio/episodic
    评分: 0.7234
    内容: 他们正在讨论关于工作安排的话题，提到了明天的会议时间...
    元数据: {'source': 'asr', 'clip_id': 193, 'timestamp': 1288.5}
```

### 4. 检查完整的Agent会话

```python
# Agent运行后
inspect_agent_session(session_data)
```

**输出示例**：
```
================================================================================
🤖 Agent 会话诊断报告
================================================================================

📝 会话信息:
   问题: 他们在讨论什么话题
   迭代轮次: 2
   累积上下文: 25条
   历史查询: 2个

🔄 迭代详情:

   第1轮:
      查询: 讨论
      结果数: 10
      模态分布: {'text': 10}
      邻居数据: 10条主结果包含45个邻居  ⬅️ 关键：邻居数据存在！

   第2轮:
      查询: 话题
      结果数: 0
      模态分布: {}

🧠 LLM决策记录: 5次
   [1] initial_analysis
       继续搜索: True
       充足度: 0
   [2] search_plan
       继续搜索: True
       充足度: 0
   [3] result_analysis
       继续搜索: True
       充足度: 25
   [4] search_plan
       继续搜索: True
       充足度: 10
   [5] result_analysis
       继续搜索: False
       充足度: 0

📚 累积上下文概览:
   模态分布: {'text': 20, 'image': 3, 'audio': 2}
   总字符数: 2383
   邻居数据: 10条包含45个邻居  ⬅️ 关键：邻居已累积但未展示！
```

---

## ✅ 解决方案

### 修复Agent的`_execute_search()`方法

在您的Notebook中修改Agent代码：

```python
class OpenEndedAgent:
    # ... 其他代码 ...
    
    async def _execute_search(self, query: str) -> List[Dict]:
        """执行记忆搜索 - 🔥 包含扩展的邻居数据"""
        print(f"🔍 执行搜索: '{query}'")
        
        try:
            filters = SearchFilters.model_validate({})
            search_result = await self.memory_service.search(
                query=query,
                topk=10,
                filters=filters,
                expand_graph=True,  # ✅ 已启用
                scope="global"
            )
            
            results = []
            neighbors_data = search_result.neighbors.get("neighbors", {})  # 🔥 获取邻居
            
            for hit in search_result.hits:
                # 主条目
                main_result = {
                    'content': hit.entry.contents[0] if hit.entry.contents else "",
                    'score': hit.score,
                    'id': hit.entry.id,
                    'kind': hit.entry.kind,
                    'modality': hit.entry.modality,  # 🔥 添加
                    'metadata': hit.entry.metadata
                }
                
                # 🔥 扩展邻居数据
                entry_neighbors = neighbors_data.get(hit.entry.id, [])
                if entry_neighbors:
                    main_result['neighbors'] = []
                    for nbr in entry_neighbors[:5]:  # 每个节点最多5个邻居
                        nbr_entry = nbr.get('entry')
                        if nbr_entry:
                            main_result['neighbors'].append({
                                'content': nbr_entry.contents[0] if nbr_entry.contents else "",
                                'rel_type': nbr.get('rel', ''),
                                'modality': nbr_entry.modality,
                                'kind': nbr_entry.kind,
                                'weight': nbr.get('weight', 0.0),
                                'metadata': nbr_entry.metadata
                            })
                
                results.append(main_result)
            
            # 🔥 增强的统计输出
            print(f"   ✅ 找到 {len(results)} 条相关记忆")
            total_neighbors = sum(len(r.get('neighbors', [])) for r in results)
            if total_neighbors > 0:
                print(f"   🔗 扩展了 {total_neighbors} 条邻居数据")
                # 统计邻居类型
                neighbor_types = {}
                for r in results:
                    for nbr in r.get('neighbors', []):
                        key = f"{nbr['modality']}/{nbr['kind']}"
                        neighbor_types[key] = neighbor_types.get(key, 0) + 1
                print(f"   📊 邻居类型: {dict(neighbor_types)}")
            
            return results
            
        except Exception as e:
            print(f"   ❌ 搜索失败: {e}")
            import traceback
            traceback.print_exc()
            return []
```

### 修复上下文累积

```python
class OpenEndedAgent:
    # ... 其他代码 ...
    
    def _accumulate_context(self, session_data: Dict, results: List[Dict]):
        """累积上下文 - 🔥 包含邻居数据"""
        seen_contents = set()
        
        for result in results:
            # 主条目
            content = result.get('content', '')
            if content and content not in seen_contents:
                seen_contents.add(content)
                session_data['accumulated_context'].append(result)
            
            # 🔥 邻居数据（高价值信息优先）
            for nbr in result.get('neighbors', []):
                nbr_content = nbr.get('content', '')
                if nbr_content and nbr_content not in seen_contents:
                    seen_contents.add(nbr_content)
                    # 标记为邻居，便于后续分析
                    nbr_ctx = dict(nbr)
                    nbr_ctx['from_neighbor'] = True
                    nbr_ctx['parent_id'] = result.get('id')
                    session_data['accumulated_context'].append(nbr_ctx)
```

---

## 🎯 验证修复效果

### 步骤1：重新运行Agent

```python
result = await open_agent.process_question("他们在讨论什么话题")
```

### 步骤2：检查结果

```python
# 检查会话数据
inspect_agent_session(result['search_history'][0])

# 检查累积上下文
inspect_context_accumulation(result['accumulated_context'])
```

### 预期改善

**修复前**：
```
🔍 执行搜索: '讨论'
   ✅ 找到 10 条相关记忆

📚 累积上下文概览:
   模态分布: {'text': 10}  ❌ 只有文本标签
```

**修复后**：
```
🔍 执行搜索: '讨论'
   ✅ 找到 10 条相关记忆
   🔗 扩展了 45 条邻居数据  ✅ 邻居已提取
   📊 邻居类型: {'image/semantic': 15, 'text/semantic': 20, 'audio/episodic': 10}

📚 累积上下文概览:
   模态分布: {'text': 30, 'image': 15, 'audio': 10}  ✅ 多模态数据完整
   邻居数据: 10条包含45个邻居
```

**最终回答质量提升**：

修复前：
> "只能判断这是一个室内场景，无法确定讨论的具体话题"

修复后：
> "根据segment#193的语音转写，他们正在讨论关于工作安排的话题，提到了明天的会议时间。场景发生在室内环境，包含卧室、厨房等区域。从缩略图可以看到两个人正在交谈..."

---

## 📚 完整示例Notebook Cell

```python
# ========== Cell 1: 导入诊断工具 ==========
from modules.memorization_agent.scripts.inspect_search_result import (
    inspect_search_result,
    inspect_context_accumulation,
    inspect_agent_session
)

# ========== Cell 2: 测试单次搜索 ==========
test_query = "讨论"
test_result = await memory_service.search(
    query=test_query,
    topk=10,
    filters=SearchFilters.model_validate({}),
    expand_graph=True,
    scope="global"
)

# 诊断搜索结果
inspect_search_result(test_result, show_neighbors=True)

# ========== Cell 3: 运行Agent ==========
result = await open_agent.process_question("他们在讨论什么话题")

# ========== Cell 4: 诊断Agent会话 ==========
# 检查完整会话
if result['success']:
    # 获取第一轮迭代的详细数据
    if result['search_history']:
        first_iteration = result['search_history'][0]
        print("\n🔍 第一轮搜索详情:")
        print(f"查询: {first_iteration['query']}")
        print(f"结果数: {len(first_iteration['results'])}")
        
        # 检查第一个结果
        if first_iteration['results']:
            first_result = first_iteration['results'][0]
            print(f"\n第一个结果:")
            print(f"  内容: {first_result.get('content', '')[:100]}")
            print(f"  邻居数: {len(first_result.get('neighbors', []))}")
            
            if first_result.get('neighbors'):
                print(f"\n  邻居详情:")
                for nbr in first_result['neighbors'][:3]:
                    print(f"    - [{nbr['modality']}/{nbr['kind']}] {nbr['content'][:80]}")
    
    # 检查累积上下文
    print("\n" + "="*80)
    inspect_context_accumulation(result['accumulated_context'])
    
    # 检查完整会话
    print("\n" + "="*80)
    # 注意：需要从result重构session_data格式
    session_reconstructed = {
        'question': result['question'],
        'iterations': result['search_history'],
        'accumulated_context': result['accumulated_context'],
        'previous_queries': [itr['query'] for itr in result['search_history']],
        'llm_decisions': result['llm_decisions']
    }
    inspect_agent_session(session_reconstructed)
```

---

## 🎓 总结

1. **问题本质**：邻居数据存在但未被Agent提取和展示
2. **诊断工具**：使用`inspect_search_result()`快速定位问题
3. **修复方法**：在`_execute_search()`中提取`neighbors`字典
4. **验证效果**：使用诊断工具确认多模态数据完整性

通过这些工具，您可以在开发过程中快速验证数据流的每个环节！