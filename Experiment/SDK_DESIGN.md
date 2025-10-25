# Memory SDK（简单好用版）

一句话目标：给我一个视频路径，帮我把“记忆”（向量 + 图谱）生成并入库，然后我还能用一句话去搜它。

这份文档只讲两件事：怎么用、遇到问题怎么解决。把专业词少到最低，底层细节都交给后端。

—

**你能做什么**
- 传入视频路径，自动完成：抽帧 → 人脸/物体/场景识别 → 片段节点 → 关系边（时序/描述/共现）→ 写入 Memory API。
- 一句话搜索，自动带图谱扩展（有邻居关系就顺藤摸瓜）。

—

**一页纸用法（最常用）**
```python
from memory_sdk import MemorySDK

sdk = MemorySDK(llm_provider_name='glm-4.6', base_url='')
# 三个标识，实现用户隔离
scope = dict(user_id=['performance_test_user'],memory_domain='system_validation',run_id='run_01')
# 1) 一行跑完整视频，自动记忆入库
report = sdk.run_video('/path/to/video.mp4', scope) # 步骤/时长/写入条数/图边统计/
# 2) 一行实现随时检索
res = sdk.search(query='sofa tv remote', scope, expand_graph=True) # 预览检索（命中数、邻居数）
```
 
—

**开箱即用的默认值**
- 物体识别：开启（YOLO），常见标签已内置（person/couch/tv/cup/phone/…）。
- 场景识别：开启（CLIP），常见室内/公共场景已内置（living room/kitchen/…）。
- 图谱边：默认保留这些关系
  - `appears_in`（实体出现在哪个片段）
  - `describes`（场景/语义描述 → 片段）
  - `temporal_next`（片段时间顺序）
  - `co_occurs`（同一时间窗内一起出现）
  - `equivalence`（等价/同一身份，需确认）
  - `prefer`（偏好/指向，必要时）
- 作用域隔离：默认只看“同用户、同域”的内容，避免串台。

—

**部署前 60 秒准备**
- 需要服务端跑起来：
  - Qdrant（向量）: `docker run -p 6333:6333 qdrant/qdrant`
  - Neo4j（图）: 访问 bolt 端口 `bolt://127.0.0.1:7687`（不是 7474）
  - Memory API: `uvicorn modules.memory.api.server:app --host 0.0.0.0 --port 8000`
- 可选鉴权：设置环境变量
  - `MEMORY_API_AUTH_ENABLED=true`
  - `MEMORY_API_TOKEN=your_token`
  - 客户端会自动带上 `X-API-Token`

—

**更进一步（但依然简单）**
- 修改图谱白名单（决定能扩展哪些边）
```python
sdk.set_graph_whitelist(['appears_in','describes','temporal_next','equivalence','co_occurs'])
```
- 等价边（equivalence）是否自动确认
```python
sdk.set_auto_confirm_equivalence(True)   # Demo 环境建议开；生产建议走人工/策略
```
- 安静模式/日志等级
```python
sdk.set_quiet(True)        # 只打关键数字
sdk.set_log_level('INFO')  # 或 'ERROR' / 'DEBUG'
```

—

**你会看到的结果（示例）**
- 写入：多少条“语义/片段/图像/语音”记忆写进去了；是否冲突；版本号。
- 图谱：节点/边的数量，类型分布（episodic/semantic/img/voice…）。
- 检索：命中数、平均分、邻居数量（说明图里真的连起来了）。

—

**常见问题（两分钟自救）**
- 检索有命中但 neighbors=0？
  - 大多是“图白名单里没开某些边”或“等价边没确认”。试试：
    - `sdk.set_graph_whitelist([... 'describes','equivalence','temporal_next' ...])`
    - `sdk.set_auto_confirm_equivalence(True)`（或在服务端确认）
- Neo4j 连不上？
  - 请用 `bolt://127.0.0.1:7687`（不是 7474），账号 `neo4j`，确保设置了密码。
- Qdrant 报向量维度不匹配？
  - 你的集合之前建过且维度不同。清理集合或换集合名，再跑 `sdk.run_video(...)`。
- 物体/场景标签太少？
  - 先用默认值跑通；再根据需要添加标签。SDK 内置了常见室内场景与物体标签。

—

**可选：更细的控制（保持简单思路）**
- 你仍然只用记住三件事：
  - scope 三个键要一致（user_id / memory_domain / run_id）。
  - 图白名单决定“能不能串起来”。
  - 等价边（equivalence）需要确认才能生效。

—

**API 一览（够用就好）**
- `MemorySDK(base_url='http://127.0.0.1:8000', quiet=True)`
- `run_video(video_path, scope, query='living room', expand_graph=True) -> report`
- `search(query, scope, expand_graph=True, threshold=None) -> result`
- `write(entries) -> version`
- `link(src_id, dst_id, rel_type, confirm=False) -> ok`
- `set_graph_whitelist(list[str])`
- `set_auto_confirm_equivalence(bool)`
- `set_quiet(bool)` / `set_log_level(str)`

—

**安装与依赖**
- 安装本项目：`pip install -e .`
- 需要 `ultralytics`（YOLO）、`open_clip_torch`（CLIP）、`moviepy`、`pydub` 等（pyproject 已声明）。
- 首次跑 CLIP 可能会下载权重，若网络受限请预放到本地缓存目录（SDK 会复用）。

—

**Roadmap（不影响当前使用）**
- 提供更轻的“纯 HTTP 客户端”包（只依赖 requests）。
- 增加批量视频目录处理与断点续跑。
- 增加“结果回放”小工具（时间轴 + 片段缩略图）。

—

小结：你只需要给一个视频路径，和三件事（user、domain、run）。其余都不用操心，SDK 会把向量和图帮你生成、写入、检索并串起来。

## 12. Roadmap（可选）
- CLI 封装：`moyan-sdk run --video … --scope … --mode http`；
- 自动种子选择：检索命中为文本时，若无邻居则回溯到 DESCRIBES 的 episodic 作为 seed；
- Neo4j UNWIND 批量写边（性能）；
- 更丰富的 Hook（timeline JSON 导出、节点采样策略、召回阈值自动调优）。

---

## 13. 固化“最佳参数”的建议
- Graph whitelist：`['appears_in','describes','temporal_next','prefer','equivalence','co_occurs']`
- restrict_to_user/domain：True（生产默认）；
- auto_confirm_equivalence：True（测试/演示）；生产按策略控制；
- 作用域三键：调用方必须传同一 scope，SDK 内在写/连/查各处复用同一 scope；
- 日志：默认 quiet=True，仅 INFO；失败时打印 `/health` 与 `[GRAPH DEBUG]` 一行。

以上方案确保：
- 用例 A：一行跑通，Report 显示 neighbors>0；
- 用例 B：只写入或只检索；
- 用例 C：替换 step/策略，英文输出、调试最小化，Memory API 与本地模式统一调用体验。
