# PROCESS — Memory & TKG Graph 演进记录

本文件作为 Memory 模块的“工程日志”，记录从 v0.1 到 v1.0 的演进历程。每项记录需包含：**日期、变更范围（文件级）、技术决策（Why）、验证手段（Test）**。

# PROCESS 鈥?Memory & TKG Graph 婕旇繘璁板綍

鏈枃浠朵綔涓?Memory 妯″潡鐨勨€滃伐绋嬫棩蹇椻€濓紝璁板綍浠?v0.1 鍒?v1.0 鐨勬紨杩涘巻绋嬨€傛瘡椤硅褰曢渶鍖呭惈锛?*鏃ユ湡銆佸彉鏇磋寖鍥达紙鏂囦欢绾э級銆佹妧鏈喅绛栵紙Why锛夈€侀獙璇佹墜娈碉紙Test锛?*銆?

---

## 2026-01-29

### 目标
- Phase 1 起步：打通 Event 结构化字段 → Qdrant filter → SearchFilters 传递链路。

### 变更
- `modules/memory/contracts/graph_models.py`：Event 新增 `topic_path/tags/keywords/time_bucket/tags_vocab_version` 字段。
- `modules/memory/contracts/memory_models.py`：SearchFilters 新增 `topic_path/tags/keywords/time_bucket/tags_vocab_version` 过滤字段。
- `modules/memory/application/graph_service.py`：TKG Event 向量 payload 写入 topic/tags/keywords/time_bucket/tags_vocab_version。
- `modules/memory/infra/qdrant_store.py`：Qdrant filter 支持 topic_path/tags/keywords/time_bucket/tags_vocab_version。
- `modules/memory/infra/neo4j_store.py`：新增索引 `state_subject_property` / `event_topic_id` / `event_topic_path`。
- `modules/memory/application/dialog_tkg_unified_extractor_v1.py`：事件归一化补充 topic_path/tags/keywords/time_bucket。
- `modules/memory/application/event_extractor_dialog_tkg_v1.py`：事件归一化补充 topic_path/tags/keywords/time_bucket。
- `modules/memory/application/prompts/dialog_tkg_unified_extractor_system_prompt_v1.txt`：补充 topic_path/tags/keywords 输出字段。
- `modules/memory/application/prompts/dialog_tkg_event_extractor_system_prompt_v1.txt`：补充输出契约与 topic/tags/keywords 字段。
- `modules/memory/domain/dialog_tkg_graph_v1.py`：Event 写入 topic_path/tags/keywords/time_bucket/tags_vocab_version，并自动推导 time_bucket。
- `modules/memory/application/topic_normalizer.py`：新增规则优先的 topic 归一化模块（规则/同义词/兜底）。
- `modules/memory/application/dialog_tkg_unified_extractor_v1.py`：抽取后接入 topic_normalizer 归一化。
- `modules/memory/application/event_extractor_dialog_tkg_v1.py`：抽取后接入 topic_normalizer 归一化。
- `modules/memory/application/topic_normalizer.py`：新增异步降级模式（_uncategorized 事件写入待归一化队列）。
- `modules/memory/infra/qdrant_store.py`：topic/tag/keyword/time_bucket 列表过滤改为 match any（硬过滤）。
- `modules/memory/domain/dialog_tkg_graph_v1.py`：异步模式下将 _uncategorized 事件写入队列（含 event_id/tenant_id）。
- `modules/memory/scripts/topic_coverage_report.py`：新增覆盖率统计脚本（topic_path_coverage/_uncategorized_ratio）。
- `modules/memory/scripts/normalization_queue_backfill.py`：新增回洗脚本（队列 → 归一化 → 可选写回 Neo4j/Qdrant）。
- `modules/memory/infra/qdrant_store.py`：新增 payload 更新方法（set_payload_by_filter/set_payload_by_node）。
- 新增单测：`modules/memory/tests/unit/test_qdrant_filter_topic_fields.py`。
- 新增单测：`modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py::test_normalize_event_topic_fields`。
- 新增单测：`modules/memory/tests/unit/test_dialog_tkg_event_extractor_basics.py::test_normalize_event_topic_fields`。
- 新增单测：`modules/memory/tests/unit/test_topic_normalizer.py`。
- 新增单测：`modules/memory/tests/unit/test_qdrant_set_payload_by_node.py`。
- 新增单测：`modules/memory/tests/unit/test_dialog_tkg_graph_v1.py::test_dialog_graph_upsert_v1_derives_time_bucket`。
- 新增单测：`modules/memory/tests/unit/test_topic_coverage_report.py`。
- 新增单测：`modules/memory/tests/unit/test_normalization_queue_backfill.py`。
- 新增单测：`modules/memory/tests/unit/test_topic_normalizer.py::test_normalizer_priority_conflict`。
- 新增单测：`modules/memory/tests/unit/test_topic_normalizer.py::test_normalizer_existing_topic_path_passthrough`。
- 新增单测：`modules/memory/tests/unit/test_topic_normalizer.py::test_normalizer_empty_event_defaults`。
- 新增单测：`modules/memory/tests/unit/test_normalization_rules_no_conflict.py`。

### 测试
- `python -m pytest modules/memory/tests/unit/test_qdrant_filter_topic_fields.py -q`
- 结果：1 passed
- `python -m pytest modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py modules/memory/tests/unit/test_dialog_tkg_event_extractor_basics.py -q`
- 结果：14 passed
- `python -m pytest modules/memory/tests/unit/test_topic_normalizer.py -q`
- 结果：4 passed
- `python -m pytest modules/memory/tests/unit/test_qdrant_set_payload_by_node.py -q`
- 结果：1 passed
- `python -m pytest modules/memory/tests/unit/test_dialog_tkg_graph_v1.py -q`
- 结果：6 passed
- `python -m pytest modules/memory/tests/unit/test_topic_coverage_report.py modules/memory/tests/unit/test_normalization_queue_backfill.py -q`
- 结果：3 passed
- `python -m pytest modules/memory/tests/unit/test_topic_normalizer.py modules/memory/tests/unit/test_normalization_rules_no_conflict.py -q`
- 结果：8 passed
- `python modules/memory/scripts/backup_qdrant.py --host 127.0.0.1 --port 6333 --collection memory_text --out modules/memory/outputs/topic_coverage_qdrant_text.jsonl --batch 256`
- 结果：导出 9453 points（用于覆盖率统计样本）
- `python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/topic_coverage_qdrant_text.jsonl --output modules/memory/outputs/topic_coverage_report.json`
- 结果：coverage=0（当前样本未包含 topic_path/tags/keywords/time_bucket 字段）
- `PYTHONPATH=MOYAN_AGENT_INFRA python modules/memory/scripts/normalization_queue_backfill.py --input modules/memory/outputs/topic_normalization_queue.jsonl --output modules/memory/outputs/topic_normalization_backfill_updates.jsonl`
- 结果：backfill_updates=0（队列为空）

### 备注
- API/SDK 文档同步更新了 SearchFilters 新字段（见仓库根目录文档）。

## 0. 鍘嗗彶鑳屾櫙锛坢emory_scope / timeline_summary锛?
- **鐩爣**锛氬湪涓嶇牬鍧?Notebook/鏃ц皟鐢ㄧ殑鍓嶆彁涓嬶紝寮曞叆鏇寸粏绮掑害鐨勯殧绂婚敭 `memory_scope`锛堝缓璁瘡瑙嗛绋冲畾鍝堝笇锛夛紝骞舵柊澧炴椂闂寸嚎鎽樿鑳藉姏銆?
- **SearchFilters**锛歚user_id`, `memory_domain`, `run_id`, `memory_scope`锛堜负绌鸿涓烘湭鍚敤锛汚ND 鏀剁獎锛夈€?
- **瀹炵幇缁嗚妭**锛?
  - `modules/memory/infra/qdrant_store.py`: `_build_filter()` 澧炲姞 `metadata.memory_scope` 绮剧‘鍖归厤銆?
  - `modules/memory/infra/neo4j_store.py`: 鍐欒妭鐐硅惤搴?`memory_scope`锛沗expand_neighbors()` 鏀寔 `restrict_to_scope`锛堥粯璁?True锛夈€?
  - `modules/memory/application/service.py`: 灏?`filters.memory_scope` 浼犲叆鍥炬墿灞曪紝鍙厤缃?`restrict_to_scope/allow_cross_scope`銆?
- **鏂版帴鍙?*锛?
  - `MemoryService.timeline_summary`: 鎸?timestamp 鑱氬悎浜嬩欢锛屽彲闄勫姞鍥鹃偦灞呫€?
  - `POST /timeline_summary`: HTTP 绔偣鏆撮湶銆?
- **楠岃瘉**锛歚tests/unit/test_timeline_summary.py` 楠岃瘉浜嬩欢杈撳嚭涓庨偦灞呴檮鍔犮€?

---

## 1. 宸插畬鎴愰噷绋嬬

### P1: Semantic API resolution fixes (2026-01-29)
- **Scope**: `modules/memory/api/server.py`, `modules/memory/application/graph_service.py`, `modules/memory/infra/neo4j_store.py`, `modules/memory/tests/unit/test_semantic_api_endpoints.py`, `service_鏂癮pi/local_semantic_api_test.ps1`.
- **Why**: complex_search returned logical_event_id without mapping; entity resolution failed in local tests; repeated ingest reused session_id.
- **What/How**: map logical_event_id to graph event_id; add unit test for mapping; test script auto-rotates session_id and falls back to explain-derived entity id for relations/quotes/entity-profile.
- **Test**: `pytest modules/memory/tests/unit/test_semantic_api_endpoints.py -q` (not run locally).

### P1锛歋ession Marker 'completed_no_llm' 鐘舵€佷慨澶嶏紙2026-01-11锛?
- **鑼冨洿**锛?
  - `modules/memory/session_write.py`锛氬綋 LLM 閰嶇疆缂哄け鏃惰缃?marker status 涓?`completed_no_llm` 鑰岄潪 `completed`銆?
  - `modules/memory/tests/unit/test_session_write_llm_missing_marker.py`锛氭柊澧?3 涓崟娴嬮獙璇佹柊 marker 鐘舵€佽涓恒€?
  - `scripts/reset_session_markers.py`锛氭柊澧炵鐞嗚剼鏈敤浜庨噸缃棫 marker銆?
- **鍐崇瓥锛圵hy锛?*锛?
  - 鍦?BYOK 鏇存柊鍓嶅啓鍏ョ殑 session锛堟棤 LLM 閰嶇疆锛夎鏍囪涓?`completed`锛屽鑷村悗缁噸鏂板啓鍏ヨ璺宠繃锛坢arker check 鍙烦杩?`status='completed'`锛夈€?
  - Entity 鎶藉彇姘歌繙鏃犳硶鍦ㄨ繖浜?session 涓婃墽琛岋紝鍗充娇鍚庢潵閰嶇疆浜?LLM銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - 褰?`facts_skipped_reason == 'llm_missing'` 鏃讹紝灏?marker status 璁句负 `completed_no_llm`銆?
  - Marker check锛坙ine 439锛夊彧璺宠繃 `status='completed'`锛屽洜姝?`completed_no_llm` 鍙互閫氳繃骞惰Е鍙戦噸鏂板鐞嗐€?
  - 绠＄悊鑴氭湰鏀寔鎵归噺閲嶇疆鏃?marker锛堥粯璁ゅ悓鏃堕噸缃?`completed` 鍜?`completed_no_llm` 鐘舵€佺殑 marker锛夈€?
- **楠岃瘉锛圱est锛?*锛?
  - `pytest modules/memory/tests/unit/test_session_write_llm_missing_marker.py -v`锛? passed锛?
  - `pytest modules/memory/tests/unit/test_session_write_llm_required.py modules/memory/tests/unit/test_session_write_api.py -v`锛? passed锛屾棤鍥炲綊锛?
- **PR**锛歨ttps://github.com/VisMemo/MOYAN_AGENT_INFRA/pull/33

### P1锛氳姹傜骇 BYOK 璺敱锛坈lient_meta LLM 閰嶇疆锛夛紙2026-01-07锛?
- **鑼冨洿**锛?
  - `modules/memory/api/server.py`锛氭柊澧?`client_meta` 瑙ｆ瀽涓?LLM 璺敱锛汼tage2/Stage3/with_answer 鎺ュ叆 BYOK adapter锛泆sage 浜嬩欢琛ュ厖 byok_route/resolver_status銆?
  - `modules/memory/application/turn_mark_extractor_dialog_v1.py`锛氬厑璁镐紶鍏ュ閮?adapter锛堢敤浜?BYOK锛夈€?
  - `modules/memory/tests/unit/test_client_meta_byok_routing.py`锛氭柊澧?client_meta 璺敱娴嬭瘯銆?
  - `modules/memory/tests/unit/test_ingest_retrieval_endpoints.py`锛氭柊澧?retrieval with_answer 浣跨敤 client_meta adapter 鐨勬祴璇曘€?
- **鍐崇瓥锛圵hy锛?*锛?
  - SaaS 璇锋眰鍙兘鐩存帴鎼哄甫 LLM 閰嶇疆锛涘彧瑕佸彲瑙ｆ瀽鍗充紭鍏堣蛋 BYOK锛宍llm_mode` 浠呬綔涓烘潵婧愭爣璁般€?
  - 鏃犳湁鏁?LLM 閰嶇疆鏃跺洖钀藉钩鍙伴粯璁ら厤缃紝閬垮厤鍙敤鎬у洖閫€銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - `_resolve_llm_adapter_from_client_meta` 缁熶竴瑙ｆ瀽 `llm_provider/llm_model/llm_api_key/llm_base_url`銆?
  - ingest Stage2/Stage3 閫氳繃 adapter 閫夋嫨 LLM锛況etrieval `with_answer` 浼犲叆 `qa_generate`銆?
  - usage 浜嬩欢璁板綍 `byok_route/resolver_status` 渚夸簬璁￠噺涓庡璁°€?
- **楠岃瘉锛圱est锛?*锛?
  - `pytest modules/memory/tests/unit/test_client_meta_byok_routing.py -q`
  - `pytest modules/memory/tests/unit/test_ingest_retrieval_endpoints.py -q`

### P1锛歩ngest 骞傜瓑閿姞鍏ョ鎴烽殧绂伙紙2026-01-10锛?
- **鑼冨洿**锛歚modules/memory/infra/async_ingest_job_store.py` 鏂板绉熸埛缁村害鐨?`ingest_commit_index_v2`锛屾煡鎵?鎻掑叆/娓呯悊鍏ㄩ儴甯︿笂 `tenant_id`锛屽苟瀵?legacy index 鍋氫竴娆℃€у洖濉€?
- **鍐崇瓥锛圵hy锛?*锛氶伩鍏嶄笉鍚岀鎴峰湪鐩稿悓 `session_id+commit_id` 涓嬭璇垽涓洪噸澶嶅啓鍏ワ紝瀵艰嚧璺ㄧ鎴锋暟鎹薄鏌撴垨绌烘暟鎹绱€?
- **瀹炵幇锛圵hat/How锛?*锛氬紩鍏?`(tenant_id, session_id, commit_id)` 涓婚敭琛紝legacy 鍏ュ彛鍥為€€鏃跺己鍒?tenant 鍖归厤锛涙竻鐞嗚矾寰勫悓姝ュ垹闄?v1/v2 绱㈠紩銆?
- **楠岃瘉锛圱est锛?*锛歚pytest modules/memory/tests/unit/test_ingest_job_store_tenant_dedup.py -q`

### P1锛欼ngest 闃熷垪骞跺彂榛樿鍊艰皟浼橈紙2026-01-10锛?
- **鑼冨洿**锛歚modules/memory/application/config.py` 榛樿鍊硷紱`modules/memory/config/memory.config.yaml`銆乣modules/memory/config/hydra/memory.yaml`銆?
- **鍐崇瓥锛圵hy锛?*锛氶粯璁ゅ苟鍙戣繃浣庯紙global=2, per_tenant=1, worker=2锛夛紝鎵归噺鍐欏叆鏃跺悶鍚愬彈闄愩€?
- **瀹炵幇锛圵hat/How锛?*锛氶粯璁ゆ彁鍗囦负 `worker_count=10`銆乣global_concurrency=10`銆乣per_tenant_concurrency=3`锛岄槦鍒椾粛鏃犻檺锛涢厤缃枃浠跺悓姝ユ洿鏂颁负鍩哄噯鍊硷紝鍙湪閮ㄧ讲鏃惰鐩栥€?
- **楠岃瘉锛圱est锛?*锛氭湭棰濆娣诲姞锛涗緷璧栫幇鏈?ingest executor 鍗曟祴锛堣鏉＄洰 72锛夈€?

### P1锛歅G ingest job 璇诲彇 JSON 鍏煎淇锛?026-01-14锛?
- **鑼冨洿**锛歚modules/memory/infra/pg_ingest_job_store.py`锛宍modules/memory/tests/unit/test_pg_ingest_job_store_json_decode.py`銆?
- **鍐崇瓥锛圵hy锛?*锛歛syncpg 杩斿洖 JSONB 涓哄瓧绗︿覆鏃讹紝_row_to_record 浼氬皢 turns/attempts/last_error 绛夊瓧娈垫竻绌猴紝瀵艰嚧 Stage3 鍒ゅ畾 turns 涓虹┖鐩存帴澶辫触涓旈敊璇俊鎭涪澶便€?
- **瀹炵幇锛圵hat/How锛?*锛歘safe_list/_safe_dict 鍦ㄩ亣鍒?str 鏃跺皾璇?json.loads锛屼繚鎸?list/dict锛涙柊澧炲崟娴嬭鐩?str JSON 瑙ｆ瀽銆?
- **楠岃瘉锛圱est锛?*锛歚pytest modules/memory/tests/unit/test_pg_ingest_job_store_json_decode.py -q`

### P1锛歍KG 鍚戦噺缁熶竴瀛樺偍涓?Face Evidence 鍏宠仈淇锛?025-12-30锛?
- **鑼冨洿**锛?
  - `modules/memory/application/graph_service.py`锛氭柊澧?`_upsert_tkg_vectors` 鏂规硶锛屽皢 TKG 鑺傜偣鍚戦噺鍐欏叆 Qdrant銆?
  - `modules/memorization_agent/application/pipeline_steps.py`锛氫慨澶?`clusters` 寰幆涓?Entity 鍒涘缓涓?embeddings 浼犻€掋€?
  - `modules/memory/contracts/graph_models.py`锛欵ntity 鏂板 `face_embedding`/`voice_embedding` 涓存椂瀛楁銆?
- **鍐崇瓥锛圵hy锛?*锛?
  - 鍘熸湁鏋舵瀯瀛樺湪涓や釜骞惰鏁版嵁绯荤粺锛圡emoryNode 鐢ㄤ簬 /search锛孴KG 鐢ㄤ簬缁撴瀯鍖栨煡璇級锛屽鑷村悜閲忔悳绱㈡棤娉曡繑鍥?TKG 鑺傜偣銆?
  - Face evidence 涓?Entity 涔嬮棿鐨?`BELONGS_TO_ENTITY` 杈规湭姝ｇ‘鍒涘缓锛屽鑷村墠绔棤娉曟樉绀轰汉鑴告牱鏈€?
- **瀹炵幇锛圵hat/How锛?*锛?
  - **TKG 鍚戦噺鍐欏叆**锛氬湪 `GraphService.upsert` 涓皟鐢?`_upsert_tkg_vectors`锛屽皢 Event/Entity 鐨勬枃鏈?face/voice 鍚戦噺鍐欏叆鐜版湁 Qdrant collections锛宲ayload 涓坊鍔?`node_type`/`node_id` 浠ュ尯鍒?TKG 鑺傜偣銆?
  - **Embeddings 浼犻€掍慨澶?*锛氬湪 `clusters` 寰幆涔嬪墠鑾峰彇 `person_tag_to_info`锛屼粠涓彁鍙?face/voice embeddings 骞朵紶閫掔粰 Entity銆?
  - **MemoryEntry.kind 淇**锛氬皢 `kind="identity"` 鏀逛负 `kind="semantic"`锛岀鍚?Pydantic 楠岃瘉銆?
  - **杈瑰垱寤轰慨澶?*锛氱‘淇?`_add_graph_edge` 鍦?`clusters` 寰幆涓纭垱寤?`BELONGS_TO_ENTITY` 杈广€?
- **楠岃瘉锛圱est锛?*锛?
  - Neo4j 鏌ヨ纭 face evidence 姝ｇ‘鍏宠仈鍒?Entity锛?4/39/22/18/15 涓?evidence 鍒嗗埆鍏宠仈鍒颁笉鍚?Person锛夈€?
  - Qdrant 鍚戦噺鍐欏叆鎴愬姛锛?0 entries锛?2 events + 13 face + 5 voice锛夈€?
  - 鍓嶇浜鸿劯鏍锋湰姝ｅ父鏄剧ず銆?

### P0锛氫慨澶嶆湇鍔″惎鍔ㄦ閿侊紙2025-12-26锛?
- **鑼冨洿**锛歚modules/memory/api/server.py`銆?
- **鍐崇瓥锛圵hy锛?*锛氫慨澶嶅湪瀛樺湪 pending ingest jobs 鏃舵湇鍔℃棤娉曞惎鍔紙hang 鍦?"Waiting for application startup"锛夌殑涓ラ噸 bug銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - **闂鏍瑰洜**锛歚lifespan` 鍚姩鏈熼棿鍚屾璋冪敤 `_schedule_ingest_job`锛岃鍑芥暟鍐呴儴瑙﹀彂 `_run_ingest_job` 骞跺皾璇曡闂?lazy service proxies (`svc`/`graph_svc`)銆傛鏃?event loop 灏氭湭瀹屽叏杩愯涓?lazy proxy 鍒濆鍖栧彲鑳藉寘鍚樆濉炴搷浣滐紙濡?Neo4j/Qdrant 寤鸿仈锛夛紝瀵艰嚧姝婚攣銆?
  - **淇鏂规**锛氬皢 pending jobs 鐨勮皟搴﹀寘瑁呭湪 `asyncio.create_task` 涓紝骞跺鍔?`await asyncio.sleep(0.1)` 寤惰繜锛岀‘淇濆湪 `lifespan` 涓婁笅鏂囬€€鍑恒€佹湇鍔″畬鍏ㄥ惎鍔ㄥ悗鍐嶆墽琛屼换鍔¤皟搴︺€?
- **楠岃瘉锛圱est锛?*锛?
  - 鎵嬪姩楠岃瘉锛氫娇鐢ㄥ寘鍚?17 涓?pending jobs 鐨勬暟鎹簱鍚姩鏈嶅姟锛岄獙璇佷慨澶嶅墠 hang 浣忥紝淇鍚庢甯稿惎鍔ㄤ笖 jobs 琚粠鍚庡彴璋冨害鎵ц銆?

### P0锛歀LM 鐢ㄩ噺璁￠噺钀藉湴锛圫tage2/Stage3/retrieval_qa锛夛紙2025-12-26锛?
- **鑼冨洿**锛?
  - `modules/memory/application/llm_adapter.py`锛氭柊澧?LLM usage hook/context锛屾娊鍙?usage 骞朵笂鎶ワ紙鍚?tokens_missing锛夈€?
  - `modules/memory/api/server.py`锛氭敞鍏?usage hook锛孲tage2/Stage3/retrieval_qa 璁剧疆涓婁笅鏂囧苟鍐欏叆 WAL銆?
  - `modules/memory/tests/unit/test_llm_usage_hook.py`锛氭柊澧?usage hook 涓庝簨浠惰惤搴撳崟娴嬨€?
- **鍐崇瓥锛圵hy锛?*锛?
  - SaaS 璁¤垂闂幆蹇呴』绮剧‘璁板綍 LLM tokens锛屼笖 tokens 缂哄け涓嶈兘瀵艰嚧婕忚处锛?
  - request 鐢ㄩ噺鐢辩綉鍏宠礋璐ｏ紝鏁版嵁闈㈠彧璁板綍 llm/write锛岄伩鍏嶅弻璁°€?
- **瀹炵幇锛圵hat/How锛?*锛?
  - LLMAdapter 鍦ㄦ垚鍔熷搷搴斿悗鎻愬彇 `usage/usage_metadata` 骞惰Е鍙?hook锛?
  - Server 渚т互 `tenant_id + api_key_id + job_id/request_id + stage + call_index` 鐢熸垚骞傜瓑 `event_id`锛屽啓鍏?Usage WAL锛?
  - `with_answer=true` 鏃剁粺涓€璁颁负 `retrieval_qa`锛屼粎鍦?QA 瑙﹀彂鏃惰閲忋€?
- **楠岃瘉锛圱est锛?*锛?
  - `python -m pytest modules/memory/tests/unit/test_llm_usage_hook.py modules/memory/tests/unit/test_ingest_retrieval_endpoints.py -q`
  - **缁撴灉**锛? passed, 2 skipped锛坒astapi 鏈畨瑁呭鑷?HTTP 绔偣鐩稿叧鐢ㄤ緥璺宠繃锛?

### P0锛歋aaS Phase2 閫傞厤锛圫cope/X-Request-ID/Usage WAL锛夛紙2025-12-25锛?
- **鑼冨洿**锛?
  - `modules/memory/api/server.py`锛氭柊澧?scope 瑙ｆ瀽/鏍￠獙銆乆-Request-ID 閫忎紶銆乽sage WAL 鍚仠涓庡啓鍏ヤ簨浠惰惤鍦般€?
  - `modules/memory/infra/usage_wal.py`锛氭柊澧?SQLite WAL 涓庡紓姝?flush銆?
  - `modules/memory/infra/ingest_job_store.py`锛氭柊澧?`api_key_id`/`request_id` 瀛楁涓?schema 鎵╁睍銆?
  - `modules/memory/scripts/e2e_ingest_contracts.py`锛氶€傞厤鏂扮殑 create_job 鍏ュ弬銆?
  - `modules/memory/tests/unit/test_api_auth_security.py`锛氭柊澧?JWT scope 绾︽潫鐢ㄤ緥銆?
- **鍐崇瓥锛圵hy锛?*锛?
  - SaaS 鎺у埗闈㈤渶瑕佸彲闈犵敤閲忚閲忥紙at-least-once锛夛紝涓嶈兘 best-effort锛?
  - 浣滅敤鍩熷繀椤荤敱鏈嶅姟绔粺涓€瑁佸喅锛岄伩鍏?SDK 浼€犳潈闄愶紱
  - X-Request-ID 璐┛缃戝叧涓庢暟鎹潰锛屼究浜庨摼璺拷韪€?
- **瀹炵幇锛圵hat/How锛?*锛?
  - JWT claims 涓В鏋?`scopes`/`scope` 骞跺湪璺敱绾у仛鏈€灏忔潈闄愭牎楠岋紙legacy token 鍏煎锛夛紱
  - 涓棿浠剁敓鎴?閫忎紶 `X-Request-ID`锛?
  - Stage3 瀹屾垚鏃跺啓鍏?usage WAL锛屽悗鍙版壒閲?flush 鑷虫帶鍒堕潰銆?
- **楠岃瘉锛圱est锛?*锛?
  - `.venv/bin/python -m pytest modules/memory/tests/unit/test_omem_sdk_http.py modules/memory/tests/unit/test_api_auth_security.py modules/memory/tests/unit/test_api_scope_coverage.py -q`
  - **缁撴灉**锛氶€氳繃锛?9 passed锛夈€?

### P0锛歎sage WAL 涓婃姤閴存潈澶磋ˉ榻愶紙2025-12-29锛?
- **鑼冨洿**锛?
  - `modules/memory/infra/usage_wal.py`锛歠lush 璇锋眰鏀寔 `X-Internal-Key`/`Authorization`锛堥伩鍏嶆帶鍒堕潰寮€鍚壌鏉冨悗 WAL 姘镐箙 403 鍫嗙Н锛夈€?
  - `modules/memory/tests/unit/test_usage_wal_sink_auth.py`锛氭柊澧炲崟娴嬭鐩?internal key 涓?authorization 涓ょ璺緞銆?
- **鍐崇瓥锛圵hy锛?*锛?
  - SaaS 璁¤垂鏁版嵁鈥滀涪澶扁€濇槸涓嶅彲鎺ュ彈鐨?Bug锛涙帶鍒堕潰鍚敤 internal key 鍚庯紝鏁版嵁闈㈠繀椤昏兘甯﹂壌鏉冨ご瀹屾垚 at-least-once 鎶曢€掞紱
  - 涓嶈兘鎶婅繖绉嶉闄╀氦缁欒繍缁粹€滈潬閰嶇疆纰拌繍姘斺€濓紝蹇呴』鍦ㄤ唬鐮侀噷鍐欐鍙敤璺緞銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - `UsageWALSettings` 澧炲姞 sink 閴存潈閰嶇疆锛?
    - `MEMORY_USAGE_SINK_INTERNAL_KEY`锛堜紭鍏堬級/`MEMORY_INTERNAL_KEY`/`MEMA_INTERNAL_KEY`锛坒allback锛?
    - `MEMORY_USAGE_SINK_INTERNAL_HEADER`锛堥粯璁?`X-Internal-Key`锛?
    - `MEMORY_USAGE_SINK_AUTHORIZATION`锛堝彲閫夛紝鐩存帴閫忎紶鍒?`Authorization`锛?
  - flush 鏃剁粺涓€鎼哄甫 `Content-Type: application/json`锛屽苟鎸夐厤缃敞鍏ラ壌鏉冨ご銆?
- **楠岃瘉锛圱est锛?*锛?
  - `.venv/bin/python -m pytest modules/memory/tests/unit/test_usage_wal_sink_auth.py -q`
  - **缁撴灉**锛氶€氳繃锛? passed锛夈€?

### P0锛氬妯℃€?LLM 妯″瀷瀵归綈锛?025-12-24锛?
- **鑼冨洿**锛歚modules/memory/config/memory.config.yaml`锛坢ultimodal 妯″瀷鏇存柊锛夈€?
- **鍐崇瓥锛圵hy锛?*锛氱粺涓€ demo 涓?pipeline 鎺ㄨ崘妯″瀷锛屽噺灏戔€滆窇鍑烘潵涓嶄竴鑷粹€濈殑澶嶇幇鎴愭湰銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - `llm.multimodal.model` 鍒囨崲涓?OpenRouter `qwen/qwen3-vl-8b-instruct`銆?
- **楠岃瘉锛圱est锛?*锛氭湭杩愯锛堥厤缃彉鏇达級銆?

### P1锛歏LM 瑙嗛璇箟瀵归綈涓庨厤缃慨姝ｏ紙2025-12-26锛?
- **鑼冨洿**锛歚modules/memory/config/memory.config.yaml`銆乣modules/memorization_agent/api/server.py`銆?
- **鍐崇瓥锛圵hy锛?*锛?
  - Text Embedding Latency锛氬師閰嶇疆浣跨敤 OpenRouter 瀵艰嚧鍗曟 embedding 鑰楁椂杩囬暱锛?600ms锛夛紝涓ラ噸鎷栨參 pipeline锛涘垏鎹负鏈湴 `jina-embeddings-v2-base-zh`銆?
  - VLM 0ms 寮傚父锛氬彂鐜?`MEMA_CONFIG` 鐜鍙橀噺鏈缃鑷?server 鍔犺浇榛樿閰嶇疆锛坄llm_semantic.enable=False`锛夛紝鑷翠娇 VLM 姝ラ琚烦杩囥€?
- **瀹炵幇锛圵hat/How锛?*锛?
  - **Embedding 鏈湴鍖?*锛歚memory.config.yaml` 涓?`text_embedding` 鍒囨崲涓?`local/jina`锛岄噸鏂板垱寤哄搴旂殑 Qdrant collection锛?68 dim锛夈€?
  - **鐜閰嶇疆**锛氭槑纭惎鍔?Memorization Server 鏃跺繀椤绘寚瀹?`MEMA_CONFIG` 鎸囧悜鐢ㄦ埛閰嶇疆鏂囦欢銆?
  - **Neo4j 闄嶅櫔**锛氳皟鏁?`neo4j.notifications` 鏃ュ織绾у埆鑷?ERROR锛屾姂鍒堕潪鍏抽敭璀﹀憡銆?
- **楠岃瘉锛圫tatus锛?*锛?
  - Embedding 鍒囨崲宸查獙璇佹湁鏁堬紙latency 闄嶄綆锛夈€?
  - VLM 鍚敤鍙楅樆浜?Server 鍚姩绫诲瀷閿欒锛堢敤鎴疯杩愯 Chat Memory Server 鑰岄潪 Video Memorization Server锛夛紝宸插湪 `task.md` 涓爣璁?BLOCKER銆?

### P2锛氬疄楠岃緭鍑鸿鑼冨寲涓庢牳蹇冩礊瀵熸枃妗ｅ寲锛?025-12-21锛?
- **鑼冨洿**锛歚modules/memory/outputs/readme.md`锛堜紭鍖栵紝浠庨殢鎵嬬瑪璁板崌绾т负瀹為獙鍐崇瓥鎸囧崡锛夈€?
- **鍐崇瓥锛圵hy锛?*锛?
  - 瀹為獙杈撳嚭涓嶄粎鏄€滃垎鏁扮殑鍫嗙爩鈥濓紝鏇存槸鈥滃喅绛栫殑搴曞骇鈥濄€傞殢鎵嬭褰曠殑绗旇闅句互琚柊鍔犲叆鐨勫紑鍙戣€咃紙鎴?AI Agent锛夐珮鏁堟紨缁庯紱
  - 蹇呴』鏄庣‘鈥淨A 妯″瀷鈥濅笌鈥淭op-K鈥濊繖涓ゅぇ鏍稿績鍙橀噺鐨?Trade-off锛屽皢鍏舵矇娣€涓哄伐绋嬪叡璇嗭紝鑰岄潪闅愯棌鍦ㄤ唬鐮佹敞閲婃垨涓汉澶磋剳涓€?
- **瀹炵幇锛圵hat/How锛?*锛?
  - **鏉冭　浣撶郴鍖?*锛氬皢 QA 妯″瀷锛坬wen-flash vs grok-fast锛夌殑璐ㄩ噺涓庡欢鏃舵潈琛★紝浠ュ強 Top-K锛?0 vs 15锛夌殑绮惧害涓?Token 鏁堢巼鏉冭　姝ｅ紡鏂囨。鍖栵紱
  - **瑙勮寖钀藉湴**锛氬畾涔変簡 `e2e_[dataset]_[model]_[config]_[version]` 鐨勭洰褰曞懡鍚嶈鑼冿紝闃叉杈撳嚭鐩綍娌︿负娣蜂贡鐨勫瀮鍦惧満锛?
  - **浜у嚭鏍囧噯鍖?*锛氭槑纭簡姣忎釜瀹為獙蹇呴』鍖呭惈 `results_*.jsonl`锛圱race锛夈€乣aggregate_*.json`锛圡etrics锛夊拰 `report_*.md`锛圓nalysis锛夈€?
- **楠岃瘉锛圱est锛?*锛?
  - 妫€鏌?`modules/memory/outputs/` 涓嬬幇鏈夋枃浠跺す鐨勫懡鍚嶅鍚堝害锛?
  - 纭繚 README 鍐呭鍑嗙‘鍙嶆槧浜嗚繎鏈?`conv26` 鏁版嵁闆嗙殑瀹為獙缁撹銆?

---

### P0锛歞ialog_v2 骞惰鍙洖涓庡浘渚ц兘鍔涙墿灞曪紙2025-12-20锛?
- **鑼冨洿**锛?
  - `modules/memory/retrieval.py`锛氭柊澧?`dialog_v2`锛圗vent-first + 涓夎矾骞惰 + 鍔ㄦ€佽ˉ浣?+ 鏈夌晫 explain锛夈€?
  - `modules/memory/contracts/graph_models.py`锛歚Entity.name` 瀛楁琛ラ綈銆?
  - `modules/memory/domain/dialog_tkg_graph_v1.py`锛欵ntity 鍐欏叆琛ラ綈 `name`锛堜笌 speaker label 瀵归綈锛夈€?
  - `modules/memory/infra/neo4j_store.py`锛氭柊澧?Entity name fulltext 绱㈠紩涓?`query_entities_by_name` / `query_time_slices_by_range`銆?
  - `modules/memory/application/graph_service.py` / `modules/memory/application/service.py`锛氭柊澧炲疄浣撹В鏋愩€佹椂闂寸墖鑼冨洿涓?graph-first 鏌ヨ鍏ュ彛銆?
  - `modules/memory/api/server.py`锛氭柊澧?`/graph/v0/entities/resolve` 涓?`/graph/v0/timeslices/range`銆?
  - `modules/memory/adapters/http_memory_port.py` / `modules/memory/ports/memory_port.py`锛氭墿灞曞璇濇绱㈡墍闇€鍥?API銆?
  - 娴嬭瘯锛歚modules/memory/tests/unit/test_retrieval_dialog_v2.py`銆?
- **鍐崇瓥锛圵hy锛?*锛?
  - 浠呴潬鍚戦噺鈥滃崟璺紡鏂椻€濇棤娉曡〃杈?Event/Entity/TimeSlice 鐨勭粨鏋勫亸濂斤紱蹇呴』骞惰鍙洖骞跺湪 Event 缁村害缁熶竴鍊欓€夋睜锛?
  - Neo4j graph-first 渚濊禆 fulltext锛堝瓧闈㈤敋鐐瑰己锛夎€岄潪鍚戦噺璇箟锛屽洜姝ら渶瑕佷笌 utterance 鍚戦噺绱㈠紩骞惰浜掕ˉ锛?
  - TimeSlice 缁濆鏃堕棿鍦ㄥ璇濇暟鎹腑鍙兘缂哄け锛屽繀椤诲厑璁?Route_T 鑷€傚簲闄嶇骇锛岄伩鍏嶆壂搴撲笌璇尮閰嶃€?
- **瀹炵幇锛圵hat/How锛?*锛?
  - `dialog_v2`锛欵_event_vec锛?search source=tkg_dialog_event_index_v1锛夌‖淇濈暀 + E_vec锛坲tterance index锛夊姩鎬佽ˉ浣嶏紝涓夎矾骞惰姹囪仛 Event 鍊欓€夋睜锛圞=50锛夛紝鍘婚噸鍚?topN seeds 鍋?explain锛?
  - Entity 璺細浼樺厛璧?`entities/resolve` fulltext锛涙棤缁撴灉鏃剁敤 deterministic ID 鍏滃簳锛?
  - Time 璺細浠呭綋鏈夊彲闈犵粷瀵规椂闂寸獥鍙ｆ墠瑙﹀彂 `/graph/v0/timeslices/range`锛屽惁鍒欑洿鎺ラ檷绾т负绌猴紱
  - 杈撳嚭淇濇寔 benchmark 鍏煎缁撴瀯锛坋vidence/evidence_details/debug锛夛紝涓嶇牬鍧?dialog_v1銆?
- **楠岃瘉锛圱est锛?*锛?
  - `python -m pytest -q modules/memory/tests/unit/test_retrieval_dialog_v2.py`
  - `python -m pytest -q modules/memory/tests/unit/test_dialog_tkg_graph_v1.py modules/memory/tests/unit/test_retrieval_dialog_v1.py`

### P0锛氭绱?API 涓庘€淨drant鈫擭eo4j 鑺傜偣鏄犲皠鈥濇枃妗ｅ寲锛?025-12-19锛?
- **鑼冨洿**锛歚modules/memory/docs/RETRIEVAL_API_AND_WORKFLOW.md`锛堟柊澧烇紝缁熶竴姊崇悊 API 娓呭崟 + 瀛樺偍褰㈡€?+ 绔埌绔祦绋嬶級銆?
- **鍐崇瓥锛圵hy锛?*锛氬伐绋嬫帹杩涚殑鐡堕涓嶆槸鈥滅己浠ｇ爜鈥濓紝鑰屾槸鈥滅己鍙紨缁庣殑浜嬪疄鎻忚堪鈥濄€傚繀椤绘妸 Qdrant 鐐广€丯eo4j 涓ゅ紶鍥俱€佸敮涓€ ID 鏄犲皠銆佷互鍙?`/search` 涓?`/graph/v1/search` 鐨勭湡瀹炲伐浣滄柟寮忎竴娆¤娓呮锛岄伩鍏嶅洟闃熷湪鍙ｅご鍏辫瘑閲屽弽澶嶅彂鏄庝笉鍚岀増鏈殑绯荤粺銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - 鏄庣‘鈥淨drant=鍚戦噺鍙洖绉嶅瓙锛汵eo4j=:MemoryNode 閭诲煙鎵╁睍锛泃yped TKG Graph=璇佹嵁閾剧湡鐩告簮鈥濈殑鑱岃矗鍒囧垎锛?
  - 鐢ㄤ唬鐮侀敋鐐归€愭潯鍒楀嚭 HTTP 璺敱銆侀壌鏉?绛惧悕鍓嶆彁銆丳ython 鍏叡鍑哄彛涓庢渶灏?MemoryPort 鍗忚锛?
  - 鎶娾€滃悜閲忓懡涓?鈫?id 鏄犲皠 鈫?鍥炬墿灞?鈫?閲嶆帓 鈫?杈撳嚭鈥濇祦绋嬮檷缁存垚鍙鐜扮殑璇█鎻忚堪涓庢椂搴忓浘銆?
- **楠岃瘉锛圱est锛?*锛氭湰鍙樻洿涓虹函鏂囨。锛屼笉鏀瑰彉琛屼负锛涘洖褰掑缓璁繍琛?`python -m pytest -q modules/memory/tests/unit/test_graph_search_v1.py modules/memory/tests/unit/test_neo4j_expand_neighbors.py`銆?

### P0锛氫袱濂楀浘鏍囩闅旂锛?025-12-16锛?
- **鑼冨洿**锛歚modules/memory/infra/neo4j_store.py`锛圡emoryEntry 鍥惧啓鍏?璺緞鏌ヨ锛夈€乣modules/memory/tests/unit/test_neo4j_batch_and_paths.py`锛堝洖褰掞級銆?
- **鍐崇瓥锛圵hy锛?*锛歵yped TKG Graph锛坄/graph/v0/*`锛変笌 MemoryEntry 鎶曞奖鍥撅紙`/search` 鐨勯偦鍩熸墿灞曪級鍦ㄥ悓涓€涓?Neo4j 瀹炰緥鍐呭叡瀛樻椂锛岃嫢鍏辩敤 `:Entity` 鏍囩浼氫笌 Graph v0 鐨?node-key 绾︽潫 `(tenant_id,id)` 鍐茬獊锛屽苟閫犳垚璇箟涓庢不鐞嗚竟鐣屾贩涔憋紱蹇呴』鍏堟妸鈥滅湡鐩稿浘鈥濆拰鈥滅储寮曟姇褰卞浘鈥濆垎寮€銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - 寮曞叆 `:MemoryNode` 浣滀负 MemoryEntry 鎶曞奖鍥剧殑鍩虹被鏍囩锛宍merge_nodes_edges* / merge_rel* / find_paths / repair_node_labels / EQUIVALENCE` 鍏ㄩ儴鏀圭敤璇ユ爣绛撅紱
  - 鍦?`ensure_schema_v0()` 寮€澶村姞鍏?best-effort 杩佺Щ锛氭妸鍘嗗彶涓婅鍐欐垚 `:Entity` 涓旂己澶?`tenant_id` 鐨?Memory 鑺傜偣杩佺Щ涓?`:MemoryNode`锛屽啀鍒涘缓 Graph v0.x 绾︽潫锛岄伩鍏嶁€滃厛鍐欒剰鏁版嵁 鈫?绾︽潫姘歌繙寤轰笉涓娾€濈殑姝诲眬锛?
  - 涓?`:MemoryNode(id)` 澧炲姞鍞竴绾︽潫锛坆est-effort锛夈€?
- **楠岃瘉锛圱est锛?*锛歚PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_neo4j_batch_and_paths.py -q`
- **澶囨敞**锛氭矙绠辩幆澧冪姝㈢粦瀹氭湰鍦扮鍙ｏ紝`tests/unit/test_api_auth_security.py` 涓殑 JWKS 鏈湴 HTTPServer 鐢ㄤ緥浼氳Е鍙?`PermissionError`锛屼笌鏈彉鏇存棤鍏炽€?

### P0锛歍KG Graph-first 鎼滅储锛?graph/v1/search锛夛紙2025-12-16锛?
- **鑼冨洿**锛?
  - `modules/memory/infra/neo4j_store.py`锛氭柊澧?`search_event_candidates` + best-effort fulltext 绱㈠紩鍒涘缓锛?
  - `modules/memory/application/graph_service.py`锛氭柊澧?`search_events_v1`锛堝€欓€変簨浠?鈫?璇佹嵁閾撅級锛?
  - `modules/memory/api/server.py`锛氭柊澧?`POST /graph/v1/search`锛堝甫鐔旀柇+瓒呮椂锛夛紱娉ㄥ唽 `graph_search` breaker锛?
  - `modules/memory/docs/GRAPH_v1.md`锛氳ˉ鍏?Graph-first 妫€绱㈣鏄庯紱
  - 鍗曟祴锛歚modules/memory/tests/unit/test_graph_search_v1.py`銆乣modules/memory/tests/unit/test_neo4j_search_event_candidates.py`銆?
- **鍐崇瓥锛圵hy锛?*锛?
  - L1鈥揕5 闂瓟闇€瑕佸彲杩芥函璇佹嵁閾撅紙Utterance/Evidence/Segment锛夛紝鍥犳妫€绱㈠簲浼樺厛钀藉湪 typed TKG Graph锛堢湡鐩告簮锛夎€屼笉鏄?MemoryEntry 鎶曞奖鍥撅紱
  - 鍏佽 fulltext 缂哄け鏃堕檷绾э紙CONTAINS锛夛紝淇濊瘉寮€鍙?灏忕幆澧冨彲鐢紱鍚屾椂缁欑敓浜у噯澶囧ソ绱㈠紩浠ヤ繚璇佹€ц兘銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - Neo4j 灞傦細鎸?`Event.summary` + `UtteranceEvidence.raw_text` + `Evidence.text` 鍋氬€欓€夊彫鍥烇紝缁撴灉鍘婚噸骞舵寜 `score/recency` 鎺掑簭锛?
  - Service 灞傦細瀵瑰€欓€?Event 璋冪敤 `explain_event_evidence` 鎷艰缁撴瀯鍖栬瘉鎹寘锛堝鐢?explain LRU 缂撳瓨锛夛紱
  - API 灞傦細`POST /graph/v1/search` 杩斿洖 `items[]`锛堟瘡椤瑰寘鍚?`event_id/score` + `event/entities/places/timeslices/evidences/utterances`锛夈€?
- **楠岃瘉锛圱est锛?*锛?
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_graph_search_v1.py modules/memory/tests/unit/test_neo4j_search_event_candidates.py -q`

### 瀹夊叏涓庤竟鐣岄槻鎶わ紙2025-12-05锛?
- **鑼冨洿**锛歚api/server.py` 澧炲姞璇锋眰浣撳ぇ灏忛檺鍒朵笌鎸夌鎴蜂护鐗屾《闄愭祦涓棿浠讹紱`config/memory.config.production.yaml` 鎻愪緵鐢熶骇濮挎€侊紱`config/ingress/nginx.production.conf` 鎻愪緵甯?TLS/CORS/閫熺巼闄愬埗鐨勮竟鐣屾ā鏉匡紱`tests/unit/test_api_limits.py` 楠岃瘉闃叉姢閫昏緫锛沗application/config.py` 鏀寔 `MEMORY_CONFIG_PROFILE` 閫夋嫨閰嶇疆鏂囦欢銆?
- **鍐崇瓥锛圵hy锛?*锛氳惤瀹?Week 1 鈥滈粯璁ゅ畨鍏ㄥЭ鎬佲€?浜や粯椤癸紝鍦ㄥ簲鐢ㄥ眰闃绘柇瓒呭ぇ payload 涓庢互鐢ㄧ獊鍙戞祦閲忥紝涓哄绉熸埛閮ㄧ讲鍑嗗榛樿鍚敤鐨勯壌鏉?鑺傛祦閰嶇疆銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - 鏂板璇锋眰浣撳ぇ灏忔鏌ワ紙Content-Length 浼樺厛锛岀己澶卞垯璇诲彇涓€娆?body锛変互鍙婄獊鍙?鎸佺画閫熺巼鐨勪护鐗屾《闄愭祦锛屽鍐?鍒?杩炶竟/鍥?admin 绛夋晱鎰熺鐐圭敓鏁堬紱
  - 寮曞叆 `MEMORY_CONFIG_PROFILE=production`锛岄粯璁ゆ墦寮€ token 閴存潈銆侀€熺巼闄愬埗涓?10MB 璇锋眰涓婇檺锛?
  - 鎻愪緵 Nginx ingress 绀轰緥锛屾兜鐩?TLS銆丆ORS 鐧藉悕鍗曘€乸er-token 閫熺巼+杩炴帴闄愬埗鍙婄粨鏋勫寲璁块棶鏃ュ織锛?
  - 鍗曟祴瑕嗙洊瓒呴檺 413 涓庨檺娴?429 琛屼负銆?
- **楠岃瘉锛圱est锛?*锛歚python -m pytest modules/memory/tests/unit/test_api_limits.py -q`

### JWT/璇锋眰绛惧悕/鐔旀柇寮哄寲锛?025-12-06锛?
- **鑼冨洿**锛歚api/server.py` 鎺ュ叆 JWKS/JWT 鏍￠獙銆佺鍚嶆牎楠屻€佹寜绉熸埛閫熺巼閰嶇疆銆佹悳绱?鏃堕棿绾跨啍鏂?瓒呮椂锛沗config/memory.config*.yaml`/`config/hydra/memory.yaml` 澧炲姞 jwt/signing/high_cost_timeout 閰嶇疆锛涙柊澧炲畨鍏ㄥ崟娴?`tests/unit/test_api_auth_security.py`锛沗docs/memory_improvement_priorities.md` 琛ュ厖 Week2-3 浜や粯鐘舵€併€?
- **鍐崇瓥锛圵hy锛?*锛氬畬鎴愮‖鍖栬鍒掔殑 Week2-Week3 浠诲姟锛氶粯璁ら獙璇?OIDC 浠ょ墝涓庣鎴峰０鏄庯紝鎵€鏈夊彉鏇寸被璇锋眰蹇呴』绛惧悕锛岀儹鐐硅矾寰勫叿澶囪秴鏃?鐔旀柇淇濇姢锛屾墍鏈夌鐞嗙鐐瑰己鍒惰璇佺鍚嶃€?
- **瀹炵幇锛圵hat/How锛?*锛?
  - `_enforce_security` 缁熶竴璁よ瘉涓婁笅鏂囷紝鏀寔 JWKS 鏍￠獙 issuer/audience/tenant_claim锛岃褰曞畨鍏ㄥ璁℃棩蹇楀苟杈撳嚭 auth/signature/throttle/oversize 鎸囨爣锛?
  - 鍙樻洿/鍥?admin/閰嶇疆绔偣榛樿瑕佹眰绛惧悕锛圚MAC-SHA256 ts.path.body锛夛紝鏀寔姣忕鎴风嫭绔嬪瘑閽ヤ笌鏃堕挓鍋忓樊闃叉姢锛?
  - 鎼滅储/鏃堕棿绾垮姞鍏ュ彲閰嶇疆瓒呮椂涓庣畝鍗曠啍鏂櫒锛岃繛缁秴鏃跺悗鐩存帴 503锛屽噺灏戠儹鐐硅矾鐢辨嫋鍨湇鍔￠闄╋紱
  - 閰嶇疆/绠＄悊绔偣缁熶竴瑕佹眰璁よ瘉锛圙ET锛変笌绛惧悕锛圥OST锛夛紝闃叉鏈巿鏉冧慨鏀硅繍琛屾椂鍙傛暟銆?
- **楠岃瘉锛圱est锛?*锛歚python -m pytest modules/memory/tests/unit/test_api_auth_security.py -q`

### 瀹夊叏闆嗘垚鍥炲綊琛ュ己锛?025-12-08锛?
- **鑼冨洿**锛氬湪闆嗘垚娴嬭瘯灞傞獙璇?HTTP 灞傚畨鍏ㄦ姢鏍忕殑缁勫悎琛屼负锛氭柊澧?`tests/integration/test_api_security_integration.py`锛岃鐩栧甫鐢熶骇閰嶇疆鐨勯壌鏉冦€佺鍚嶆牎楠屼笌鎸囨爣缁熻锛涚淮鎸佸崟娴嬪悓绛夌殑 stub service 閬垮厤鐪熷疄鍚庣渚濊禆銆?
- **鍐崇瓥锛圵hy锛?*锛氳ˉ榻?Week4 璁″垝涓殑鈥滃畨鍏ㄥ洖褰掆€濋獙鏀讹紝鐢ㄧ鍒扮鏂瑰紡楠岃瘉 FastAPI 璺敱 + 鐜閰嶇疆 + metrics 杈撳嚭鐨勭湡瀹炵粍鍚堟晥鏋滐紝闄嶄綆閰嶇疆鍥炲綊涓庢湭鎺堟潈鍐欏叆椋庨櫓銆?
- **瀹炵幇锛圵hat/How锛?*锛?
  - 浣跨敤 `MEMORY_CONFIG_PROFILE=production` + env 瑕嗙洊鍚姩搴旂敤锛岄獙璇?search 鍦ㄥ紑鍚壌鏉冨悗鎷掔粷鏃?token 璇锋眰銆佹斁琛屽悎娉?token锛?
  - 瀵?write 璺敱鎵ц涓€娆＄己澶辩鍚嶈姹傦紝纭 signature_failures_total 璁℃暟澧為暱涓旇繑鍥?401锛屽啀鍙戦€佹纭?HMAC 鐨勮姹傞獙璇?200 鍝嶅簲锛?
  - 閫氳繃 TestClient 灏佽淇濇寔 HTTP 琛屼负涓€鑷达紝浣跨敤 stubbed MemoryService 闃绘澶栭儴瀛樺偍杩炴帴銆?
- **楠岃瘉锛圱est锛?*锛歚python -m pytest modules/memory/tests/integration/test_api_security_integration.py -q`

### 閰嶇疆鍔犺浇 Hydra 鍖栵紙2025-12-xx锛?
- **鑼冨洿**锛歚application/config.py`锛涙柊澧炲崟娴?`tests/unit/test_config_hydra_loader.py`锛涙枃妗?`README.md` 琛ュ厖浣跨敤璇存槑锛涙柊澧?Hydra 閰嶇疆鐩綍 `config/hydra/{defaults.yaml,memory.yaml}`銆?
- **鍐崇瓥锛圵hy锛?*锛氶噰鐢?Hydra(OmegaConf) 浠ユ敮鎸佺粨鏋勫寲瑕嗙洊涓?CLI dotlist override锛屼繚鎸佸鐜版湁 YAML/env 鐨勫悜鍚庡吋瀹癸紙Never break userspace锛夈€?
- **瀹炵幇锛圵hat/How锛?*锛?
  - 寮曞叆 `USE_HYDRA_CONFIG` 寮€鍏充笌 `load_memory_config(use_hydra=True, overrides=[...])`锛涚幆澧冨彉閲忎粛鐢?`os.path.expandvars` 灞曞紑锛岄伩鍏嶇幇鏈?`${VAR}` 璇硶澶辨晥銆?
  - 浣跨敤 OmegaConf merge 鏀寔 dotlist 瑕嗙洊锛岃繑鍥?plain dict 浠ュ睆钄借皟鐢ㄦ柟宸紓銆?
  - 澧炲姞渚濊禆 `hydra-core>=1.3.2`銆?
- **楠岃瘉锛圱est锛?*锛歚python -m pytest modules/memory/tests/unit/test_config_hydra_loader.py -q` 瑕嗙洊 env 灞曞紑銆佸紑鍏抽粯璁よ涓恒€佷复鏃舵枃浠惰鐩栥€?

### v0.1 鍩虹鍥捐氨钀藉湴锛?025-11锛?
- **鏍稿績濂戠害**锛?
  - `contracts/graph_models.py`: 瀹氫箟 `MediaSegment`, `Evidence`, `Entity`, `Event`, `Place` 鍙?`GraphEdge`, `GraphUpsertRequest`銆?
- **瀛樺偍灞?(Neo4jStore)**锛?
  - `ensure_schema_v0`: 寤虹珛鍩虹鍞竴绾︽潫 `(tenant_id, id)`銆?
  - `upsert_graph_v0`: 鎵归噺 MERGE 鑺傜偣涓庤竟锛屽己鍒舵敞鍏?`tenant_id`銆?
  - 鏌ヨ鏂规硶: `query_segments_by_time`, `query_entity_timeline`銆?
- **API 灞?*锛?
  - `/graph/v0/upsert`: 鎺ユ敹鍥炬暟鎹紝鏈嶅姟绔己鍒舵敞鍏ョ鎴?ID锛堥槻瓒婃潈锛夈€?
  - `/graph/v0/segments`, `/graph/v0/entities/{id}/timeline`: 鍩虹鏌ヨ绔偣銆?
- **绔埌绔獙璇?(2025-11-28)**锛?
  - 淇 `INVOLVES` 鍏崇郴鏂瑰悜 (`Event -> Entity`)銆?
  - 浣跨敤 Docker Neo4j 璺戦€氬叏閾捐矾璇诲啓銆?

### v0.2 鎵╁睍涓庡寮猴紙2025-11-29锛?
- **Schema 鎵╁睍**锛?
  - `contracts/graph_models.py`: 鏂板 `TimeSlice` 妯″瀷锛涜竟灞炴€у鍔?`layer`, `kind`, `source`, `status`銆?
  - 鍏崇郴鎵╁睍: `NEXT_EVENT`, `CO_OCCURS_WITH`, `CAUSES`, `SUPPORTED_BY`, `COVERS_SEGMENT`, `COVERS_EVENT`銆?
- **鍔熻兘澧炲己**锛?
  - **TimeSlice**: `Neo4jStore.build_time_slices_from_segments` 鏀寔鎸?`media_window` (榛樿 3600s), `day`, `hour` 鍒嗘《銆?
  - **Co-occurrence**: `Neo4jStore.build_cooccurs_from_timeslices` 鍩轰簬 TimeSlice 瑕嗙洊璁＄畻瀹炰綋鍏辩幇鏉冮噸锛堥娆★級銆?
  - **Event Chains**: `Neo4jStore.build_event_relations` 鍩轰簬鏃堕棿鎺掑簭鐢熸垚 `NEXT_EVENT`锛屽熀浜庡湴鐐圭敓鎴?`CAUSES` (candidate)銆?
- **API 澧炲己**锛?
  - `/graph/v0/timeslices`: 鏀寔澶氱淮杩囨护銆?
  - `/graph/v0/admin/*`: 鏂板 `build_event_relations`, `build_timeslices`, `build_cooccurs` 绠＄悊绔偣銆?
- **鎶€鏈喅绛?*锛?
  - **Pydantic 搴忓垪鍖?*: 淇 `model_dump` 榛樿灏?datetime 杞?string 瀵艰嚧 Neo4j 鎺掑簭澶辨晥鐨勯棶棰橈紝鏀逛负 `model_dump(mode='python')`銆?
  - **Cypher 鑱氬悎**: 淇 `CO_OCCURS` 璁＄畻鏃剁殑鑱氬悎閫昏緫閿欒锛岀‘淇濊法 TimeSlice 姝ｇ‘绱姞鏉冮噸銆?
  - **MERGE 绾︽潫**: 淇 `MERGE` 瀵艰嚧杩濆弽鍞竴绾︽潫鐨勯棶棰橈紝鏀逛负 `MATCH` 鐜版湁鑺傜偣 + `MERGE` 鍏崇郴銆?
  - **Auth**: 淇 `_require_auth` 閫昏緫锛屾敮鎸?Token 鏄犲皠锛岀‘淇濆绉熸埛闅旂銆?
- **楠岃瘉璁板綍**锛?
  - `scripts/test_neo4j_integration.py`: 鍩虹璇诲啓鍥炲綊 鉁呫€?
  - `scripts/test_neo4j_event_relations.py`: 浜嬩欢閾剧敓鎴愰獙璇?鉁呫€?
  - `scripts/test_neo4j_timeslice_cooccurs.py`: TimeSlice 涓庡叡鐜伴獙璇?鉁呫€?
  - `modules/memory/tests/unit/test_graph_api_endpoints.py`: API 鏍￠獙涓?Auth 楠岃瘉 鉁呫€?
### v0.3 Schema 瀹氫箟 (2025-11-29)
- **Schema 鎵╁睍**: `contracts/graph_models.py` 寮曞叆 `Provenanced` 鍩虹被锛堢粺涓€ `provenance`, `time_origin`, `ttl`, `importance` 绛夊璁″瓧娈碉級锛屾柊澧?`UtteranceEvidence`, `SpatioTemporalRegion`, `State`, `Knowledge` 鑺傜偣銆?
- **API 閫傞厤**: `GraphUpsertRequest` 鎵╁睍鏀寔鏂拌妭鐐瑰垪琛紝鍖呭叆鍙ｅ鍑烘柊妯″瀷銆?
- **瀛樺偍/鏈嶅姟鎵╁睍**: `infra/neo4j_store.py` 绾︽潫鎵╁睍鍒?`UtteranceEvidence/SpatioTemporalRegion/State/Knowledge`锛岃妭鐐?MERGE 缁熶竴 `SET n += map`锛寀psert 鏀寔 v0.3 鍏崇郴锛圫POKEN_BY/TEMPORALLY_CONTAINS/SPATIALLY_CONTAINS/HAS_STATE/DERIVED_FROM/EQUIV锛夛紝鍏崇郴鍐欏叆 provenance/time_origin/ttl/importance锛沗GraphService` upsert/tenant 鏍￠獙瑕嗙洊鏂拌妭鐐瑰垪琛ㄣ€?
- **楠岃瘉**:
  - 鍗曟祴锛歚test_graph_models_v03.py` (7/7) + `test_graph_v0_upsert.py` (4/4) 100% 閫氳繃锛堝懡浠わ細`PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_graph_models_v03.py modules/memory/tests/unit/test_graph_v0_upsert.py -q --disable-warnings`锛?.05s锛夛紝瑕嗙洊 v0.3 鏂拌妭鐐?鍏崇郴 MERGE銆?
  - 闆嗘垚锛歚scripts/test_neo4j_v03_schema.py` 鍦ㄧ湡瀹?Neo4j 鐜 100% 閫氳繃锛?.05s锛孉LL TESTS PASSED锛夛紝瑕嗙洊 Utterance/Region/State/Knowledge 鑺傜偣涓?v0.3 鍏崇郴锛圫POKEN_BY, TEMPORALLY_CONTAINS, SPATIALLY_CONTAINS, HAS_STATE, DERIVED_FROM, EQUIV锛夛紝楠岃瘉鍏冨瓧娈靛啓鍏ワ紱v0.3 楠屾敹瀹屾垚銆?
  - 鍏ㄩ噺 unit suite锛?10/158 閫氳繃锛涗綑涓?48 澶辫触闆嗕腑鍦ㄩ厤缃?鏃х瓥鐣ュ亸宸紝鏈湪鏈懆鏈熷鐞嗐€?
  - 琛ュ厖锛坴0.4 鍑嗗锛夛細鏂板 `PendingEquiv` 妯″瀷鍙婄害鏉燂紝GraphUpsertRequest 鏀寔 pending_equivs锛涘崟娴?`test_graph_equiv_pending.py`/`test_graph_v0_upsert.py` 100% 閫氳繃锛堝懡浠わ細`PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_graph_equiv_pending.py modules/memory/tests/unit/test_graph_v0_upsert.py -q --disable-warnings`锛?.05s锛夛紱鏂板 `infra/equiv_store.py` + GraphService 鎸傝浇锛孉PI 澧炶ˉ `/graph/v0/admin/equiv/pending|approve|reject|list`锛涙柊澧?EquivStore 鍗曟祴瑕嗙洊 list/upsert/approve/reject锛堟矙绠变緷鏃?segfault锛岀敤鎴风幆澧?6/6 閫氳繃锛夈€?
  - 琛ュ厖锛坴0.4 鍑嗗锛夛細鏂板 `PendingEquiv` 妯″瀷鍙婄害鏉燂紝GraphUpsertRequest 鏀寔 pending_equivs锛涘崟娴?`test_graph_equiv_pending.py`/`test_graph_v0_upsert.py` 100% 閫氳繃锛堝懡浠わ細`PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_graph_equiv_pending.py modules/memory/tests/unit/test_graph_v0_upsert.py -q --disable-warnings`锛?.05s锛夛紱鏂板 `infra/equiv_store.py` + GraphService 鎸傝浇锛孉PI 澧炶ˉ `/graph/v0/admin/equiv/pending|approve|reject|list`锛涙柊澧?EquivStore/API 鍗曟祴 `test_graph_equiv_api.py`锛堣鐩?pending/list/approve/reject 娴佺▼锛夛紝鐢ㄦ埛鐜 100% 閫氳繃锛屾矙绠变粛鏈?segfault銆?
  - 闆嗘垚鎵╁睍锛歚scripts/test_neo4j_equiv_pending.py` 鍦ㄧ湡瀹?Neo4j 閫氳繃锛圓LL TESTS PASSED锛夛紝楠岃瘉 PendingEquiv鈫抋pprove鈫扙QUIV 钀藉湴锛寁0.4 韬唤娌荤悊鍒濇楠屾敹瀹屾垚銆?

### v0.4 韬唤娌荤悊锛?025-11-29锛?
- **妯″瀷/绾︽潫**锛歚PendingEquiv` 鑺傜偣绾冲叆 GraphUpsertRequest锛汵eo4j 鍞竴绾︽潫 `(tenant_id,id)`銆?
- **瀛樺偍/鏈嶅姟**锛歚infra/equiv_store.py` 鎻愪緵 list/upsert/approve/reject锛沗GraphService` 鎸傝浇 EquivStore 骞跺湪 upsert 鏃跺啓鍏?pending_equivs銆?
- **API**锛氭柊澧?`/graph/v0/admin/equiv/pending` (POST/GET)銆乣/graph/v0/admin/equiv/approve`銆乣/graph/v0/admin/equiv/reject`锛岀粺涓€绉熸埛娉ㄥ叆涓?auth銆?
- **楠岃瘉**锛?
  - 鍗曟祴锛歚test_graph_equiv_pending.py`銆乣test_graph_equiv_api.py`銆乣test_graph_v0_upsert.py` 鎵╁睍鐢ㄤ緥 100% 閫氳繃銆?
  - 闆嗘垚锛歚scripts/test_neo4j_equiv_pending.py` 閫氳繃锛堢湡瀹?Neo4j锛夛紝纭 pending鈫抋pprove鈫扙QUIV 钀藉湴銆?

### v0.5 鐗╁寲闂ㄦ帶/TTL/瀵煎嚭锛堝畬鎴愶級
- **闂ㄦ帶**锛歟nv 閰嶇疆缃俊/閲嶈搴﹂槇鍊间笌鍏崇郴 top-K锛屼綆缃俊/浣庨噸瑕佸害浜嬩欢/鍏崇郴杩囨护锛沗test_graph_gating.py` 閫氳繃銆?
- **杞?TTL/琛板噺**锛氶粯璁?TTL 濉厖锛孨eo4j/Qdrant 杞繃婊わ紱琛板噺鎺掑簭鏀寔鍗婅“鏈?env锛坄GRAPH_DECAY_HALF_LIFE_DAYS`锛夊拰 `memory_strength` 鏀惧ぇ銆?
- **瑙﹁揪寤跺**锛氭悳绱㈠懡涓Е鍙戣Е杈撅紝鑺傛祦/鎵归噺涓婇檺/鍙€夊欢瀵匡紙`GRAPH_TOUCH_*`锛夛紝闇€閰嶇疆瑙﹁揪绉熸埛銆?
- **娓呯悊/瀵煎嚭**锛歍TL cleanup 鏀寔 dry_run/buffer/limit锛?s,r,o,t) 瀵煎嚭鏀寔 rel/min_conf 杩囨护銆?
- **楠岃瘉**锛歚test_graph_ttl_export_api.py`銆乣test_memory_touch_reinforce.py`銆乣test_graph_decay.py` 绛夊崟娴嬪叏缁裤€?


---

## 2. 闃舵鎬ч獙鏀舵竻鍗曪紙v0.2 宸查€氳繃锛?

| 楠屾敹椤?                            | 鐘舵€? | 瀹屾垚鏃堕棿    | 鍏抽敭浜у嚭/淇                                                                                                                                                                                                                                                                                                                                                               |
| :--------------------------------- | :---: | :---------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1) 鐪熷疄 Neo4j 闆嗘垚鍥炲綊**         |   鉁?  | 11-29 14:32 | 淇 `datetime` 搴忓垪鍖栵紱`test_neo4j_integration.py` 鍏ㄧ豢                                                                                                                                                                                                                                                                                                                    |
| **2) 浜嬩欢閾?鍥犳灉鐢熸垚**             |   鉁?  | 11-29 14:42 | 瀹炵幇 `build_event_relations`锛沗test_neo4j_event_relations.py` 鍏ㄧ豢                                                                                                                                                                                                                                                                                                          |
| **3) TimeSlice 涓庡叡鐜?*            |   鉁?  | 11-29 14:48 | 瀹炵幇澶氱矑搴﹀垎妗朵笌鍏辩幇鑱氬悎锛涗慨澶?Cypher 閫昏緫锛沗test_neo4j_timeslice_cooccurs.py` 鍏ㄧ豢                                                                                                                                                                                                                                                                                         |
| **4) OpenAPI/鏍￠獙涓€鑷存€?*          |   鉁?  | 11-29 15:15 | 寮曞叆 `GraphUpsertBody`锛汚PI 鍗曟祴瑕嗙洊绉熸埛娉ㄥ叆涓?Auth                                                                                                                                                                                                                                                                                                                         |
| **5) 鐢熶骇椋庢帶涓庤繍琛屾寚鍗?*          |   鉁?  | 11-29 15:15 | 鏄庣‘ Auth 閰嶇疆锛涢泦鎴愭祴璇曡剼鏈綔涓轰笂绾挎鏌ヨ〃                                                                                                                                                                                                                                                                                                                                  |
| **6) v0.3 Schema 瀹氫箟**            |   鉁?  | 11-29 16:15 | `test_graph_models_v03.py` 鍏ㄧ豢锛涙ā鍨嬪绾﹀凡閿佸畾                                                                                                                                                                                                                                                                                                                             |
| **7) v0.4 韬唤娌荤悊鍒濋獙**           |   鉁?  | 11-29 17:20 | PendingEquiv 妯″瀷/绾︽潫/Store/Service/API锛沗test_graph_equiv_*` 鍗曟祴鍏ㄧ豢锛沗scripts/test_neo4j_equiv_pending.py` 闆嗘垚閫氳繃锛宎pprove鈫扙QUIV 钀藉湴                                                                                                                                                                                                                                 |
| **8) v0.5 鐗╁寲闂ㄦ帶/TTL/琛板噺 鏀跺熬** |   鉁?  | 11-30 13:10 | 闂ㄦ帶棰勮繃婊わ紙confidence/importance/topK锛夛紱Soft TTL 榛樿濉厖 + Neo4j/Qdrant 杩囨护锛涜“鍑忔帓搴忓彲閰嶇疆鍗婅“鏈燂紙`GRAPH_DECAY_HALF_LIFE_DAYS`锛宍memory_strength` 鏀惧ぇ锛夛紱鎼滅储瑙﹁揪鑺傛祦/鎵归噺涓婇檺/鍙€夊欢瀵匡紙`GRAPH_TOUCH_*`锛夛紱TTL 娓呯悊鏀寔 dry_run锛?s,r,o,t) 瀵煎嚭淇濇寔 rel/conf 杩囨护锛涘崟娴?`test_graph_ttl_export_api.py`銆乣test_memory_touch_reinforce.py`銆乣test_graph_decay.py` 鍏ㄧ豢 |

---

## 3. 杩愯/娴嬭瘯璁板綍锛堢幇鏈夎剼鏈笌鍗曟祴锛?

### 鍗曞厓娴嬭瘯 (Unit Tests)
| 娴嬭瘯鏂囦欢                                                   |  閫氳繃鏁?  | 瑕嗙洊鍔熻兘鐐?                                                                                                                                                                                                                         |
| :--------------------------------------------------------- | :-------: | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `modules/memory/tests/unit/test_graph_api_endpoints.py`    | **13/13** | - **Auth**: 绉熸埛娉ㄥ叆 (`_inject_tenant`)銆乀oken 鏄犲皠 (`token_map`)<br>- **CRUD**: Segments, Events, Places, Timeline, TimeSlices 鏌ヨ鎺ュ彛<br>- **Admin**: `build_event_relations`, `build_timeslices`, `build_cooccurs` 鎺ュ彛鍙傛暟閫忎紶 |
| `modules/memory/tests/unit/test_graph_v0_upsert.py`        |  **4/4**  | - **Service**: `GraphService.upsert` 閫昏緫鏍￠獙<br>- **Payload**: 楠岃瘉 `GraphUpsertRequest` 缁撴瀯瑙ｆ瀽锛泇0.3 鏂拌妭鐐?鍏崇郴 MERGE 瑕嗙洊                                                                                                     |
| `modules/memory/tests/unit/test_timeslice_cooccurs.py`     |  **1/1**  | - **Logic**: TimeSlice 鍒嗘《绠楁硶涓?Co-occurrence 鑱氬悎閫昏緫 (Mock Driver)                                                                                                                                                              |
| `modules/memory/tests/unit/test_graph_models_v03.py`       |  **7/7**  | - **Schema**: v0.3 鏂板鑺傜偣 (`Utterance`, `Region`, `State`, `Knowledge`) 涓?`Provenanced` 鍩虹被瀛楁楠岃瘉                                                                                                                             |
| `modules/memory/tests/unit/test_graph_gating.py`           |  **1/1**  | - **Gating**: 缃俊/閲嶈搴﹁繃婊や笌 top-K 鍏崇郴淇濈暀锛圙raphService 棰勮繃婊わ級                                                                                                                                                               |
| `modules/memory/tests/unit/test_graph_equiv_pending.py`    |  **3/3**  | - **Identity**: PendingEquiv 妯″瀷/绾︽潫/approve/reject 娴佺▼                                                                                                                                                                          |
| `modules/memory/tests/unit/test_graph_equiv_api.py`        |  **1/1**  | - **Identity API**: pending/list/approve/reject 绔偣锛坰tub store锛?                                                                                                                                                                 |
| `modules/memory/tests/unit/test_graph_soft_ttl_filters.py` |  **1/1**  | - **TTL**: Neo4j 鏌ヨ鍖呭惈 `expires_at > datetime()` 杞繃婊?                                                                                                                                                                         |
| `modules/memory/tests/unit/test_graph_ttl_defaults.py`     |  **1/1**  | - **TTL**: GraphService 濉厖 ttl/created_at/expires_at 榛樿鍊?                                                                                                                                                                      |
| `modules/memory/tests/unit/test_graph_ttl_export_api.py`   |  **1/1**  | - **Admin**: TTL 娓呯悊涓庡鍑虹鐐?stub 瑕嗙洊锛堝惈 dry_run锛?                                                                                                                                                                            |
| `modules/memory/tests/unit/test_graph_touch.py`            |  **1/1**  | - **Reinforce**: GraphService.touch 璋冪敤 store 鏇存柊 last_accessed_at/鎵╁睍杩囨湡                                                                                                                                                       |
| `modules/memory/tests/unit/test_memory_touch_reinforce.py` |  **1/1**  | - **Reinforce**: MemoryService 瑙﹁揪鑺傛祦/鎵归噺涓婇檺/寤跺鍙傛暟杩囨护                                                                                                                                                                       |
| `modules/memory/tests/unit/test_graph_decay.py`            |  **2/2**  | - **Decay**: `GRAPH_DECAY_HALF_LIFE_DAYS` 鍗婅“鏈熼厤缃敓鏁堬紱闀垮崐琛版湡闄嶄綆琛板噺锛岄『搴忎繚鎸佹渶杩戜紭鍏?                                                                                                                                       |

### 闆嗘垚娴嬭瘯 (Integration Scripts - Real Neo4j)
| 鑴氭湰鏂囦欢                                   |    鐘舵€?   | 楠岃瘉鍦烘櫙璇︽儏                                                                                                                                                    |
| :----------------------------------------- | :--------: | :-------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `scripts/test_neo4j_integration.py`        | **Passed** | **[鍩虹嚎]**<br>- **Upsert**: v0.1 鑺傜偣 (Segment/Entity/Event/Place) 鍐欏叆<br>- **Query**: 鎸夋椂闂存煡 Segment銆佸疄浣撴椂闂寸嚎銆佸缁磋繃婊ゆ煡 Event/Place                    |
| `scripts/test_neo4j_event_relations.py`    | **Passed** | **[閫昏緫]**<br>- **NEXT_EVENT**: 楠岃瘉 4 涓簨浠舵寜 `t_abs_start` 鎺掑簭鐢熸垚 3 鏉￠摼寮忚竟<br>- **CAUSES**: 楠岃瘉鍚屽湴鐐?(`place_id`) 浜嬩欢鎺ㄦ柇鐢熸垚 1 鏉″洜鏋滆竟              |
| `scripts/test_neo4j_timeslice_cooccurs.py` | **Passed** | **[鑱氬悎]**<br>- **TimeSlice**: 楠岃瘉 3600s 绐楀彛鐢熸垚 2 涓?TimeSlice 鑺傜偣<br>- **Co-occurrence**: 楠岃瘉璺ㄥ垏鐗囧疄浣撳叡鐜帮紝鑱氬悎鐢熸垚 1 鏉?`CO_OCCURS_WITH` 杈?(weight=1) |

> **鎵ц璇存槑**:
> - 鍗曞厓娴嬭瘯: `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest <file>`
> - 闆嗘垚娴嬭瘯: 闇€鏈湴鍚姩 Neo4j (Docker)锛岀劧鍚庤繍琛?`PYTHONPATH=. python scripts/<script_name>.py`

---

## 4. 涓嬩竴闃舵瑙勫垝锛堝榻?TKG-Graph-v1.0-Ultimate锛?

### v0.5 鐗╁寲闂ㄦ帶 / TTL / 瀵煎嚭锛堝畬鎴愶級
鍙傝€冩枃妗ｏ細docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/2. 瑙勫垝灞傦紙How over time锛?璁板繂閬楀繕涓庡寮烘満鍒惰璁?md
- v0.5a Schema/閰嶇疆 + Soft TTL锛堚渽锛? 
  - 瀛楁琛ラ綈锛歅rovenanced 澧?`memory_strength/last_accessed_at/expires_at/forgetting_policy`锛孏raphService 榛樿 TTL 濉厖锛汵eo4j/Qdrant 杞繃婊ゆ帴鍏ャ€? 
  - 楠屾敹锛歚test_graph_models_v03`銆乣test_graph_soft_ttl_filters`銆乣test_graph_ttl_defaults`銆?
- v0.5b Lazy Decay + Reinforce锛堚渽锛? 
  - 琛板噺鎺掑簭锛氬崐琛版湡 env `GRAPH_DECAY_HALF_LIFE_DAYS` + 涓綋 `memory_strength`锛沗_decay_score` 鎻愬彇銆? 
  - 瑙﹁揪寤跺锛歚GRAPH_TOUCH_MIN_INTERVAL_S`銆乣GRAPH_TOUCH_MAX_BATCH`銆乣GRAPH_TOUCH_EXTEND_SECONDS`锛岄渶閰嶇疆瑙﹁揪绉熸埛 `GRAPH_TOUCH_TENANT_ID` 鎴栨墜鍔?`set_graph_tenant`銆? 
  - 楠屾敹锛歚test_memory_touch_reinforce.py`銆乣test_graph_decay.py`銆?
- v0.5c Reaper/瀵煎嚭锛堚渽 鍩虹鐗堬級  
  - 娓呯悊锛歚/graph/v0/admin/ttl/cleanup` 鏀寔 dry_run/buffer/limit锛?s,r,o,t) 瀵煎嚭淇濇寔 rel/min_conf 杩囨护銆? 
  - 楠屾敹锛歚test_graph_ttl_export_api.py`锛坰tub锛夛紱寰呰ˉ鐢熶骇闃叉姢/褰掓。/闆嗘垚鑴氭湰锛堝垪鍏?v0.6+锛夈€?

> v0.5 鎬荤粨锛氬畬鎴愰棬鎺э紙缃俊/閲嶈搴﹂槇鍊?+ rel top-K锛夈€佽蒋 TTL锛堥粯璁?TTL 濉厖 + Neo4j/Qdrant 杩囨护锛夈€佽“鍑忔帓搴忥紙鍗婅“鏈熷彲閰嶏紝memory_strength 鍙犲姞锛夈€佹悳绱㈣Е杈捐妭娴?鎵归噺涓婇檺/鍙€夊欢瀵裤€乀TL 娓呯悊 dry_run銆?s,r,o,t) 瀵煎嚭銆傚崟娴嬭鐩栨牳蹇冭矾寰勶紙gating/TTL defaults/soft TTL/decay/touch/cleanup/export锛夈€?

### v0.6 闃叉姢涓庢不鐞嗗己鍖栵紙瀹屾垚锛?
- 闇€姹傦紙What锛夛細鍥哄寲璁块棶涓婇檺涓庣櫧鍚嶅崟锛岄伩鍏嶆煡璇?鎵╁睍婊ョ敤锛涢厤缃樉寮忓寲锛岀‘淇?Neo4j/Qdrant 鍚屾鐢熸晥銆?
  - 榛樿瀹夊叏闃堝€艰惤鍦帮細鍒嗛〉 `limit`銆佸浘閭诲眳 hop 涓?fanout銆佸叧绯?`rel_whitelist`銆佹渶灏忕疆淇?閲嶈搴︺€?
  - 閰嶇疆缁熶竴锛歄penAPI/pyproject/env 绀轰緥/README 鍚屾锛涜繍琛屾椂 overrides 鏀寔鐑洿鏂般€?
  - 瀹¤锛氭嫆缁?瑁佸壀璺緞鍐欏叆鏃ュ織/鎸囨爣锛堣秴闄愩€侀潪鐧藉悕鍗曞叧绯伙級銆?
- 涓庢绱㈠鏍囨竻鍗曠殑鍏崇郴锛? 
  - v0.6 鑱氱劍 **L1/L2 鍦烘櫙**锛堝熀纭€浜嬪疄 + 鏃跺簭/鐘舵€侊級锛岃姹傚湪榛樿闃堝€间笅閫氳繃 Memory/Graph API 绋冲畾鍥炵瓟锛屼笉渚濊禆鈥滃叧闂棬鎺?鏀惧紑 hop鈥濄€? 
  - 涓哄悗缁?L3/L4 鎺ㄧ悊淇濈暀瀹夊叏浣欓噺锛屼笉鍦?v0.6 寮曞叆鏂版帹鐞嗘ā寮忥紝浠呬繚璇佸簳搴ф煡璇㈠畨鍏ㄥ彲鎺с€?
- 楠屾敹锛圚ow/Done锛夛細  
  - 鍗曟祴锛氭柊澧?API/Service 灞傜敤渚嬭鐩栬秴闄愭嫆缁濅笌鐧藉悕鍗曡繃婊わ紙鍚ぇ灏忓啓銆乻cope锛夛紝Qdrant/Neo4j 鏌ヨ閮介檮甯﹂槇鍊硷紱瀵规爣娓呭崟涓?L1/L2 鐨勫吀鍨嬫煡璇㈣嚦灏戝悇钀戒竴涓崟鍏?闆嗘垚鐢ㄤ緥銆? 
  - 闆嗘垚锛氱湡瀹?Neo4j 灏忓浘楠岃瘉 hop/fanout/paging 鐢熸晥锛屾棤瓒婄晫锛涢厤缃垏鎹㈢儹鍔犺浇鐢熸晥銆? 
  - 鏂囨。锛歅ROCESS/README/OpenAPI 鏇存柊榛樿鍊间笌椋庢帶璇存槑锛屽苟鏍囨敞 v0.6 宸茶鐩栫殑 L1/L2 妫€绱㈠満鏅瓙闆嗐€?

- 褰撳墠杩涘睍锛?025-11-30锛夛細  
  - 閰嶇疆涓庤繍琛屾椂锛歚config/memory.config.yaml` 涓?`config/runtime_overrides.json` 宸茬粰鍑哄浘鎵╁睍瀹夊叏榛樿鍊硷細`max_hops`=2锛坥verride锛夈€乣neighbor_cap_per_seed`鈮?銆乣rel_whitelist` 绮剧畝鍒?APPEARS_IN/SAID_BY/LOCATED_IN/DESCRIBES/TEMPORAL_NEXT/EQUIVALENCE/EXECUTED/CO_OCCURS锛屼笖榛樿 `restrict_to_domain=True`锛沗application.config.get_graph_settings` 涓?`MemoryService.search`/`_graph.expand_neighbors` 宸茬粺涓€浣跨敤杩欎簺鍙傛暟锛屽苟绾冲叆鎼滅储缂撳瓨绛惧悕锛屼繚璇佸垏鎹㈡椂鏃犺剰缂撳瓨銆? 
  - 闅旂涓庨鎺э細`memory.config.yaml` 涓?search.scoping 榛樿 `default_scope=global`锛屼絾閫氳繃 `runtime_overrides.scoping` 灏嗚繍琛屾椂榛樿鏀剁揣涓?domain 绾э紱鍥炬墿灞曢粯璁?`restrict_to_user=True/restrict_to_domain=True`锛岀粨鍚?overrides 涓?`allow_cross_*` 鎺у埗鐗规畩璇婃柇鍦烘櫙锛涘崟娴?`test_qdrant_filter_user_domain.py`銆乣test_graph_scope_restriction_inmem.py`銆乣test_scoping_fallback.py` 宸查獙璇?user/domain/scope 琛屼负鏃犲洖褰掋€? 
  - L1/L2 Retrieval 瑕嗙洊鏄犲皠锛? 
    - L1 绫伙紙鍩虹浜嬪疄锛夛細  
      - 鈥滄垜鍘讳簡鍝簺鍦版柟鈥濈被 鈫?鏂板 `MemoryService.list_places_by_time_range` 鑱氬悎鎺ュ彛锛屽崟娴?`tests/unit/test_v06_retrieval_l1_l2.py::test_v06_l1_list_places_by_time_range_basic` 浣跨敤 InMemVectorStore 鏋勯€犱笉鍚屾椂鍒?鍦扮偣鐨?episodic 璁板繂锛岄獙璇佸湪缁欏畾鏃堕棿绐楀彛鍐呬粎杩斿洖瓒呭競/瀹惰€屼笉鍖呭惈鏇存棭鐨勯厭搴楋紱  
      - 鍏朵粬鍩虹妫€绱?鈫?`test_graph_api_endpoints.py`锛坰egments/events/places/timeslices/timeline 绔偣锛夈€乣test_object_search.py`锛堟寜瀵硅薄妫€绱㈢墖娈碉級銆乣test_filters_time_entities.py`锛堟椂闂?瀹炰綋杩囨护锛夈€? 
    - L2 绫伙紙鏃跺簭/鐘舵€侊級锛? 
      - 鈥滃洖瀹跺悗鍋氱殑绗竴浠朵簨/鐜╂墜鏈哄涔呪€濈被 鈫?鍦ㄥ師鏈?`test_timeline_summary.py::test_timeline_summary_basic`锛堟椂闂撮『搴忔憳瑕?+ 閭诲眳锛夈€乣test_graph_event_relations.py`锛圢EXT_EVENT 閾撅級銆乣test_graph_decay.py`锛堟椂闂磋“鍑忔帓搴忥級鍩虹涓婏紝鏂板 `tests/unit/test_v06_retrieval_l1_l2.py::test_v06_l2_timeline_summary_respects_time_range`锛岄獙璇?`MemoryService.timeline_summary` 鍚堝苟 `start_time/end_time` 鍚庝粎鎽樿鏈€杩戜袱灏忔椂鍐呯殑浜嬩欢锛堟帓闄ゆ棭浜庣獥鍙ｇ殑鈥滄棭涓?璧峰簥鈥濓級銆? 
  - v0.6 鏂板瀹夊叏鎶ゆ爮瀹炵幇锛堜唬鐮?+ 娴嬭瘯宸茶惤鍦帮級锛? 
      - 鍦?`application/config.py` 涓紩鍏ョ‖涓婇檺甯搁噺锛歚SEARCH_TOPK_HARD_LIMIT`銆乣GRAPH_MAX_HOPS_HARD_LIMIT`銆乣GRAPH_NEIGHBOR_CAP_HARD_LIMIT`锛屽苟鍦?`get_graph_settings` 涓 YAML 涓殑 `max_hops`/`neighbor_cap_per_seed` 鍋?clamp锛岄槻姝㈤厤缃璁捐繃澶э紱  
      - 鍦?`application/runtime_config.py.set_graph_params` 涓杩愯鏃惰鐩栫殑 `max_hops`/`neighbor_cap_per_seed` 鍋氬悓鏍?clamp锛岀‘淇?API `/config/graph` 鏃犳硶绐佺牬瀹夊叏涓婇檺锛? 
      - 鍦?`MemoryService.search` 涓鍏ュ弬 `topk` 鍋氱‖涓婇檺瑁佸壀锛堟渶浣?1锛屾渶楂?`SEARCH_TOPK_HARD_LIMIT`锛夛紝閬垮厤鍗曟鏌ヨ鎷夊彇杩囧缁撴灉鍘嬪灝涓嬫父锛? 
      - 鏂板鍗曟祴 `tests/unit/test_v06_safety_limits.py` 楠岃瘉 topk clamp 涓?graph override clamp 琛屼负锛屼綔涓?v0.6 闃叉姢灞傜殑鍥炲綊閿氱偣銆? 
  - 鐞嗚瀵归綈锛氭柊澧?`docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/2. 瑙勫垝灞傦紙How over time锛?璁板繂妫€绱笌鎺ㄧ悊瀵规爣娓呭崟.md`锛屽皢 L1鈥揕5 22 涓绱?鎺ㄧ悊鍦烘櫙浣滀负 v1.0 瀵规爣閿氱偣锛涙湰妯″潡 PROCESS 宸插紩鐢ㄨ娓呭崟浣滀负缁堟€侀獙鏀舵爣鍑嗐€? 
  - 鍏ㄩ噺娴嬭瘯锛?025-11-30锛夛細鍦ㄦ湰鍦?`.venv` 鐜涓嬭繍琛?`PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 ../../.venv/bin/python -m pytest modules/memory/tests -q --disable-warnings`锛岀粨鏋滀负 **188 passed, 1 skipped, 3 warnings**锛屽寘鎷柊鍔犵殑 v0.6 瀹夊叏涓庢绱㈢敤渚嬩互鍙婄湡瀹炴湰鍦?embedding 妯″瀷杩為€氭€ф祴璇曪紙`test_embedding_connectivity`锛夊潎涓虹豢鑹诧紝鏍囪 v0.6 闃舵宸ョ▼鏀跺熬瀹屾垚銆?

### v0.7 鎬ц兘涓庢帹鐞嗗嚭鍙ｏ紙瀹屾垚锛?
- 鐩爣锛圵hy锛夛細鍦?v0.6 宸插畨鍏ㄥ彲鎺х殑鍓嶆彁涓嬶紝闀垮嚭**灏戦噺楂樹环鍊肩殑瑙ｉ噴鍨?API**锛屽苟涓鸿繖浜涙帹鐞嗚鍥惧鍔犺交閲忕紦瀛樹笌鍩烘湰鎸囨爣锛岄伩鍏嶅皬瑙勬ā瀹㈡埛鍦烘櫙涓嬬殑鎬ц兘/鎴愭湰澶辨帶銆? 
- 瑙勫垝鎷嗗垎锛?
  - **v0.7a 瑙ｉ噴鍨?API锛圠3 鏈€灏忛棴鐜級**  
    - 鍦烘櫙 A锛氥€屾垜鍜?Alice 鏄€庝箞璁よ瘑鐨勶紵銆? 
      - GraphService 鏂板 `explain_first_meeting(tenant_id, me_id, other_id)`锛氬熀浜?Neo4j 鏌ヨ涓や汉鏈€鏃╁叡鍚屽嚭鐜扮殑 Event锛坄(me)-[:INVOLVES]->(e)<-[:INVOLVES]-(other)`锛屾寜鏃堕棿鎺掑簭锛夛紝杩斿洖 `{event_id, t_abs_start, place_id, summary, evidence_ids}`銆? 
      - API 灞傛柊澧?`/graph/v0/explain/first_meeting` 绔偣锛屼緵涓婂眰 LLM/UI 璋冪敤銆? 
      - 娴嬭瘯锛? 
        - 鍗曞厓锛氫娇鐢?MockNeo4jStore 鏋勯€犲皯閲?Event/INVOLVES锛岄獙璇佹壘鍒版渶鏃╁叡鍚屼簨浠躲€佹棤鍏卞悓浜嬩欢鏃惰繑鍥炵ǔ瀹氱殑鈥滄棤缁撴灉鈥濈粨鏋勩€? 
        - 闆嗘垚锛氬皬鍨?Neo4j 鑴氭湰锛坄scripts/test_neo4j_explain_first_meeting.py`锛夊啓鍏ユ牱渚嬪浘骞堕獙璇?explain 杈撳嚭銆? 
    - 鍦烘櫙 B锛氥€岃繖涓簨浠?缁撹鐨勮瘉鎹摼鏄粈涔堬紵銆? 
      - GraphService 鏂板 `explain_event_evidence(tenant_id, event_id)`锛氭部 `SUPPORTED_BY`/`INVOLVES`/`OCCURS_AT`/`COVERS_*` 绛夎竟锛岃繑鍥?`{event, entities, place, timeslices, evidences, utterances}` 缁撴瀯鍖栬瘉鎹摼銆? 
      - API 灞傛柊澧?`/graph/v0/explain/event` 绔偣锛屼綔涓衡€滆瘉鎹摼瑙ｉ噴鈥濇爣鍑嗗叆鍙ｃ€? 
      - 娴嬭瘯锛? 
        - 鍗曞厓锛歁ock 鍥句腑鏋勯€犵畝鍗曚簨浠?+ 璇佹嵁鍏崇郴锛岄獙璇?explain 缁撴灉涓庡簳灞傝矾寰勪竴鑷淬€? 
        - 闆嗘垚锛歂eo4j 灏忓浘鑴氭湰鍐欏叆涓€鏉′簨浠堕摼锛岄獙璇?explain 杈撳嚭瀹屾暣銆佸彲鍥炴函銆? 
  - **v0.7b 瑙ｉ噴瑙嗗浘缂撳瓨涓庢寚鏍囷紙Explain 缂撳瓨锛?*  
    - 涓轰笂杩拌В閲?API 澧炲姞鐙珛鐨?LRU 鍐呭瓨缂撳瓨锛歬ey 浣跨敤 `(tenant_id, me_id, other_id)` 鎴?`(tenant_id, event_id)` + 鐗堟湰鍙凤紝TTL 榛樿涓?5鈥?5 鍒嗛挓锛屽彲鐢辩幆澧冨彉閲忔帶鍒讹紱浠呭 explain API 鐢熸晥锛屼笉淇敼鎼滅储/鍥炬墿灞曠紦瀛樸€? 
    - 鍦?`application/metrics` 涓柊澧炴寚鏍囷細  
      - `explain_first_meeting_total{status}`銆乣explain_event_evidence_total{status}`锛? 
      - `explain_cache_hits_total`/`explain_cache_misses_total`锛? 
      - 寤惰繜鍒嗗竷锛歚explain_latency_ms_bucket`銆? 
    - 娴嬭瘯锛? 
      - 鍗曞厓锛氭瀯閫犳槀璐?store stub锛岄噸澶嶈皟鐢?explain锛岄獙璇佺浜屾璧峰懡涓紦瀛樹笖搴曞眰鍙璋冪敤涓€娆★紱TTL 鍒版湡鍚庨噸鏂拌闂細鍐嶆瑙﹀彂搴曞眰鏌ヨ銆? 
      - 鎬ц兘锛氬湪灏忓浘涓婃祴 explain 鍦ㄦ湁/鏃犵紦瀛樻儏鍐典笅鐨勫钩鍧囧欢杩燂紝璁板綍涓?v0.7 鎬ц兘鍩虹嚎銆? 
  - **v0.7c 瀵煎嚭/娓呯悊瑙嗗浘鐨勮交閲忔€ц兘涓庡彲闈犳€?*  
    - 瀵煎嚭锛氬湪宸叉湁 TTL/瀵煎嚭 API 鍩虹涓婂鍔犳父鏍囧紡鎵瑰鐞嗗鍑?(s,r,o,t)锛屾敮鎸?`batch_size/cursor/max_duration_ms`锛岄伩鍏嶅ぇ鍥句竴娆℃€ф壂鍏ㄥ簱锛涘厑璁?tenant/time_range/rel_whitelist 杩囨护锛屾湇鍔′簬绂荤嚎鎺ㄧ悊璁粌銆? 
    - 娓呯悊锛氫负 TTL 娓呯悊浠诲姟澧炲姞鍗曟鍒犻櫎涓婇檺涓庣畝鍗曢噸璇?鍥為€€绛栫暐锛岄伩鍏嶆竻鐞嗕綔涓氶暱鏃堕棿閿佽〃鎴栧紓甯镐腑鏂€? 
    - 鎸囨爣锛歚ttl_cleanup_total{status}`銆乣ttl_cleanup_duration_ms`銆乣graph_export_batches_total`銆乣graph_export_last_batch_size`銆? 
  - 楠屾敹锛圚ow/Done锛夛細  
  - v0.7a锛氫袱鏉¤В閲婂瀷 API 鍦ㄥ崟鍏?+ Neo4j 灏忓浘闆嗘垚娴嬭瘯涓嬪潎閫氳繃锛岃兘绋冲畾鍥炵瓟 L3 鍦烘櫙锛堥娆＄浉閬囥€佽瘉鎹摼瑙ｉ噴锛夛紱  
  - v0.7b锛欵xplain 缂撳瓨鍛戒腑鐜囦笌寤惰繜鎸囨爣娓呮櫚鍙锛岀紦瀛樺叧闂椂琛屼负涓?v0.6 瀹屽叏涓€鑷达紱  
  - v0.7c锛氬鍑?娓呯悊鑴氭湰鍦ㄥ皬鍥句笂閫氳繃锛屽鍑烘敮鎸佹父鏍囦笌杩囨护锛屾竻鐞嗕换鍔℃湁涓婇檺涓庨噸璇曪紝涓嶅嚭鐜版槑鏄炬€ц兘鍥為€€鎴栬祫婧愬嘲鍊煎紓甯搞€? 
- 闃舵杩涘睍锛?025-12-01锛夛細  
  - 宸插畬鎴?v0.7a 瑙ｉ噴鍨?API锛? 
    - GraphService 鏂板 `explain_first_meeting` 涓?`explain_event_evidence`锛屽苟鍦?`Neo4jStore` 涓疄鐜板搴旂殑 `query_first_meeting` / `query_event_evidence` 鏌ヨ锛? 
    - API 灞傛柊澧?`/graph/v0/explain/first_meeting` 涓?`/graph/v0/explain/event/{event_id}` 绔偣锛岄泦鎴愮粺涓€閴存潈涓庡浘鎸囨爣涓婃姤锛? 
  - 娴嬭瘯楠岃瘉锛? 
    - 鍗曞厓娴嬭瘯锛歚tests/unit/test_graph_explain_service.py` 涓庢墿灞曞悗鐨?`tests/unit/test_graph_api_endpoints.py` 鍏?20 涓敤渚嬶紝鍦ㄦ湰鍦?`.venv` 鐜涓嬭繍琛? 
      `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_graph_explain_service.py modules/memory/tests/unit/test_graph_api_endpoints.py -q --disable-warnings` 鍏ㄩ儴閫氳繃锛? 
    - 闆嗘垚鑴氭湰锛歚scripts/test_neo4j_explain_first_meeting.py` 鍦ㄧ湡瀹?Neo4j 鐜涓嬫瀯閫犳渶灏忓浘锛堥娆＄浉閬?+ 璇佹嵁閾撅級锛岄獙璇?`GraphService` explain 绯诲垪鏂规硶鍦ㄧ鍒扮閾捐矾涓婄殑姝ｇ‘鎬э紙闇€鎵嬪姩杩愯锛夈€?
  - 宸插惎鍔ㄥ苟鎺ㄨ繘 v0.7b Explain 缂撳瓨涓庢寚鏍囷細  
    - 鍦?`GraphService` 鍐呴儴鏂板 explain 涓撶敤 LRU 缂撳瓨锛? 
      - 閫氳繃鐜鍙橀噺 `GRAPH_EXPLAIN_CACHE_ENABLED`銆乣GRAPH_EXPLAIN_CACHE_TTL_SECONDS`銆乣GRAPH_EXPLAIN_CACHE_MAX_ENTRIES` 鎺у埗寮€鍏炽€乀TL 涓庡閲忥紱  
      - 缂撳瓨閿尯鍒嗛娆＄浉閬囦笌浜嬩欢璇佹嵁閾撅紙`first_meeting|tenant=...|me=...|other=...` / `event_evidence|tenant=...|event=...`锛夛紝閲囩敤绾跨▼瀹夊叏鐨?`OrderedDict` + `RLock` 瀹炵幇 LRU锛? 
    - Explain 鍏ュ彛鍦ㄥ懡涓紦瀛樻椂涓嶅啀璁块棶 Neo4jStore锛屼粎杩斿洖缁撴瀯鍖栫粨鏋滃壇鏈紝鍚屾椂閫氳繃 `metrics.inc` 璁板綍 `explain_cache_hits_total`銆乣explain_cache_misses_total` 涓?`explain_cache_evictions_total`锛岀粨鍚堟棦鏈?`memory_graph_requests_endpoint_total` 涓?`memory_graph_latency_ms_*` 鎸囨爣锛屽彲浠ユ帹瀵?explain 瑙嗗浘鐨勫懡涓巼涓庡欢杩熷垎甯冿紱  
    - 鍗曞厓娴嬭瘯鎵╁睍锛歚tests/unit/test_graph_explain_service.py` 鏂板缂撳瓨鐩稿叧鐢ㄤ緥锛屽湪鏈湴 `.venv` 鐜涓嬭繍琛? 
      `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_graph_explain_service.py modules/memory/tests/unit/test_graph_api_endpoints.py -q --disable-warnings` 鐜版湁 22 涓敤渚嬪叏閮ㄩ€氳繃锛岄獙璇?explain 鍦ㄥ惎鐢ㄧ紦瀛樻椂绗簩娆¤皟鐢ㄤ笉浼氶噸澶嶈Е鍙戝簳灞?store 鏌ヨ銆?
  - 宸插畬鎴?v0.7c 瀵煎嚭/娓呯悊澧炲己锛?025-12-01锛夛細  
    - 瀵煎嚭瑙嗗浘澧炲己锛? 
      - 鍦?`Neo4jStore.export_srot` 涓鍔犳父鏍囧紡鍒嗛〉鑳藉姏鍜岀畝鍗曡繃婊わ細鏀寔 `cursor`锛堝熀浜?`subject` id 鐨勭畝鍗曟父鏍囷級銆乣limit`銆乣rel_types` 涓?`min_confidence`锛岃繑鍥?`{"items": [...], "next_cursor": str|None}`锛屽苟鍦?API `/graph/v0/admin/export_srot` 涓€忓嚭锛? 
      - 褰撳墠瀹炵幇涓衡€滄寜 subject 鍗囧簭瀵煎嚭銆佹瘡娆℃渶澶?limit 鏉♀€濈殑杞婚噺杩唬鐗堬紝婊¤冻灏忚妯″浘璋辩殑绂荤嚎瀵煎嚭涓庡鐢紝鍦ㄥ悗缁?v1.0 闃舵鍙寜闇€瑕佽ˉ鍏呮椂闂寸獥鍙ｇ瓑鏇寸粏绮掑害杩囨护锛? 
    - TTL 娓呯悊涓庢寚鏍囷細  
      - 淇濇寔 `cleanup_expired` 鍗曟鍒犻櫎涓婇檺锛堣妭鐐?杈瑰垎鍒彈 `limit` 绾︽潫锛夛紝閬垮厤涓€娆℃€у垹闄よ繃澶氳褰曪紱  
      - 鍦?API 灞?`graph_ttl_cleanup` 涓紩鍏?`record_ttl_cleanup` + `add_graph_latency("ttl.cleanup", ...)`锛岃褰?dry_run / 姝ｅ父 / error 涓夌鐘舵€佺殑娆℃暟鍙婄疮璁″垹闄ょ殑鑺傜偣/杈规暟閲忥紱  
      - `metrics.as_prometheus_text` 涓鍔?`memory_ttl_cleanup_total{status=...}`銆乣memory_ttl_cleanup_nodes_total`銆乣memory_ttl_cleanup_edges_total` 鎸囨爣瀵煎嚭锛屼究浜庡湪 Prometheus/Grafana 涓瀵?TTL 娓呯悊鐨勯鐜囧拰寮哄害锛? 
    - 娴嬭瘯锛? 
      - 鏇存柊 `tests/unit/test_graph_ttl_export_api.py` 浠ラ€傞厤鏂扮殑 `export_srot` 杩斿洖缁撴瀯锛堝寘鍚?`items` 鍜?`next_cursor`锛夛紝骞跺湪鏈湴 `.venv` 鐜涓嬬敤  
        `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_graph_ttl_export_api.py -q --disable-warnings` 楠岃瘉 API 灞傚吋瀹规€э紙褰撳墠 2/2 鐢ㄤ緥閫氳繃锛夈€? 
  - 鍏ㄩ噺鍥炲綊锛?025-12-01锛夛細  
    - 鍦ㄦ湰鍦?`.venv` 鐜涓嬫墽琛? 
      `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests -q --disable-warnings`锛岀粨鏋?**197 passed, 1 skipped, 3 warnings**锛? 
    - 璺宠繃鐢ㄤ緥涓洪泦鎴?LLM/澶栭儴鏈嶅姟鐩稿叧鏍囪锛堥渶鐪熷疄瀵嗛挜鐜锛夛紝鍏朵綑 Graph/Neo4j/Qdrant/TTL/瀵煎嚭/Explain 鐩稿叧鍗曞厓涓庨泦鎴愭祴璇曞叏閮ㄩ€氳繃锛屾爣璁?v0.7 闃舵鎬ц兘涓庢帹鐞嗗嚭鍙ｈ兘鍔涢獙鏀跺畬鎴愩€?

### v0.8 妫€绱㈠鏍?L1鈥揕3锛堝畬鎴愶紝2025-12-02锛?
- **鑼冨洿**锛氬湪涓嶆柊澧為噸鍨?API 鐨勫墠鎻愪笅锛屽埄鐢ㄧ幇鏈?MemoryService helper锛坄list_places_by_time_range` / `entity_event_anchor` / `search` / `search_graph`锛変笌 InMem 瀛樺偍锛屼负 L1鈥揕3 涓殑浠ｈ〃鎬ч棶棰樻瀯閫犳渶灏忓悎鎴愬浘鏁版嵁骞跺仛闆嗘垚楠岃瘉銆? 
- **瀹炵幇锛圵hat/How锛?*锛? 
  - 鏂板闆嗘垚娴嬭瘯 `modules/memory/tests/integration/test_retrieval_l1_l3_scenarios.py`锛岃鐩栵細  
    - **L1-1銆屾煇涓椂闂磋寖鍥村唴鎴戝幓浜嗗摢浜涘湴鏂癸紵銆?*  
      - `test_l1_places_by_time_range_basic`锛氬啓鍏?3 鏉?episodic 鏂囨湰锛堝叾涓?2 鏉″湪鏃堕棿绐楀唴锛夛紝璋冪敤 `MemoryService.list_places_by_time_range(...)`锛屽熀浜?`metadata.entities` 涓殑 `place:*` 鏍囩鑱氬悎骞跺幓閲嶏紝楠岃瘉鍙繑鍥炴椂闂寸獥鍐呯殑鍦扮偣銆? 
    - **L1-4銆屾槰澶╀笅鍗堣窡鎴戝紑浼氱殑浜烘槸璋侊紵銆?*  
      - `test_l1_meeting_participants_via_search`锛氬啓鍏ヤ竴鏉″甫 `event_type="meeting"` 涓?`entities=["person:me","person:alice","person:bob"]` 鐨勪簨浠讹紝浣跨敤 `search(...)` + `SearchFilters(time_range, user_id, memory_domain)` 鍙洖绉嶅瓙浜嬩欢锛岀劧鍚庡湪娴嬭瘯涓粠 `metadata.entities` 涓娊鍙栧弬浼氫汉闆嗗悎锛岄獙璇佺粨鏋滀笌棰勬湡涓€鑷淬€? 
    - **L2锛堟椂搴?鐘舵€侀敋瀹氾級浠ｈ〃鍦烘櫙**  
      - `test_l2_entity_event_anchor_inmem`锛氬湪鐪熷疄 `InMemVectorStore` 涓婂啓鍏?鈥滅敺瀛愪笅鐝洖鍒板鈥濃€滅敺瀛愬洖瀹跺悗鎵撳紑鐢佃鈥?涓ゆ潯 episodic 鏂囨湰锛岃皟鐢?`entity_event_anchor(entity="鐢峰瓙", action="鍥炲埌瀹?)`锛岄獙璇佽繑鍥?triples 涓?`time_range` 瀛楁鍙敤锛堜粠 episodic metadata 娲剧敓锛夛紝璇佹槑瀹炰綋+鍔ㄤ綔鍙鏃堕棿閿氬畾銆? 
    - **L3-11銆岀粡甯稿拰 Bob 涓€璧峰嚭鐜扮殑鎴寸溂闀滅殑鐢蜂汉銆?*  
      - `test_l3_cooccurs_partner_for_bob`锛氬啓鍏?3 涓鑹茶妭鐐癸紙Bob/鎴寸溂闀滅殑鐢蜂汉/鍏朵粬鏈嬪弸锛変笌涓ゆ潯 `co_occurs` 杈癸紙鏉冮噸 3.0 vs 1.0锛夛紝閫氳繃 `MemoryService.search_graph(...)` 浠?Bob 浣滀负绉嶅瓙銆乣rel_whitelist=["CO_OCCURS"]` 灞曞紑閭诲眳锛岄獙璇佹潈閲嶆渶楂樼殑閭诲眳瀵瑰簲鈥滄埓鐪奸暅鐨勭敺浜衡€濄€? 
- **楠岃瘉锛圱est锛?*锛? 
  - 鍦ㄦ湰鍦?`.venv` 鐜涓嬫墽琛岋細  
    - `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/integration/test_retrieval_l1_l3_scenarios.py -q --disable-warnings`  
  - 缁撴灉锛?*4 passed, 0 failed**锛岀敤鏃剁害 0.12s锛屼緷璧栦粎涓?InMemVectorStore / InMemGraphStore / InMemAuditStore锛堟棤闇€鐪熷疄 Neo4j/Qdrant锛夈€? 
- **闃舵璇勪及锛圵hy OK & 椋庨櫓鐐癸級**锛? 
  - 瀵规爣娓呭崟涓?L1鈥揕3 鐨勪唬琛ㄦ€ч棶棰橈紝宸茬粡鍦ㄢ€滃皬鍥?+ 绾?Python鈥濈幆澧冧笅璇佹槑锛? 
    - Schema + MemoryService 鐜版湁瀛楁瓒充互琛ㄨ揪杩欎簺妫€绱?鎺ㄧ悊璺緞锛? 
    - 鏃犻渶淇敼鏍稿績涓氬姟閫昏緫锛屼粎閫氳繃缁勫悎宸叉湁 API 鍗冲彲瀹屾垚妫€绱€? 
  - 宸叉樉寮忓姞鍏モ€滃惁瀹氶€昏緫鈥濇柇瑷€锛堜緥濡傛椂闂寸獥澶栧湴鐐逛笉搴斿嚭鐜帮級锛岄槻姝㈣繃婊ら€昏緫鈥滄斁姘粹€濄€? 
  - 椋庨櫓涓庢敼杩涙柟鍚戯紙鍦?v0.9 鍙婁箣鍚庡鐞嗭級锛? 
    - 褰撳墠 L2 娴嬭瘯浠嶅亸鍚戔€滅粷瀵规椂闂存彁鍙栤€濓紙鍩轰簬鏂囨湰 + timestamp锛夛紝灏氭湭楠岃瘉鈥滃洖瀹朵箣鍚庣殑绗竴浠朵簨鈥濊繖绫荤浉瀵规椂搴忔帹鐞嗭紱  
    - InMemGraphStore 鐨?`expand_neighbors` 鐜板湪琚涓烘潈閲嶆帓搴忕殑鍙傝€冨疄鐜帮紝鍏惰涔夛紙鎸夋潈閲嶉檷搴忋€佸悓鑺傜偣淇濈暀鏈€澶ф潈閲嶈竟锛夊凡缁忓湪浠ｇ爜娉ㄩ噴涓啓姝伙紝鍚庣画 Neo4j 渚у疄鐜板繀椤诲榻愶紱  
    - L3/L4/L5 鍦烘櫙闇€瑕佹洿澶氣€滄壘涓嶅埌/涓嶅瓨鍦ㄢ€濈殑璐熷悜鏂█锛屼互淇濊瘉鍚﹀畾鎺ㄧ悊璺緞鐨勫彲闈犳€с€? 

### v0.9 妫€绱㈠鏍?L4鈥揕5 + 鎺ㄧ悊 Harness锛堣繘琛屼腑锛岀涓€鎵瑰満鏅畬鎴愶紝2025-12-02锛?
- **鑼冨洿**锛氫负楂橀樁璇箟涓庡惁瀹?缂哄け鍦烘櫙鏋勯€犲彲閲嶅鐨勫皬鍥撅紝鐢?Cypher + Service/API 楠岃瘉妫€绱㈣矾寰勬槸鍚﹂棴鍚堛€? 
- **褰撳墠钀藉湴鍦烘櫙锛堢涓€鎵癸級**锛? 
  1. **鑱氫細涓槸鍚︿笌鏌愪汉鏈夊璇濓紙L4/L5 娣峰悎锛?*  
     - 瀵规爣闂锛?鈥滃湪閭ｆ鑱氫細涓婏紝鎴戞湁娌℃湁鍜屾潕鍥涜璇濓紵鈥?  
     - Neo4j harness锛歚scripts/test_neo4j_retrieval_l4_l5_basic.py`  
       - `test_party_talk_to_scenario`锛? 
         - 鏋勯€犲浘锛歚(me)-[:INVOLVES]->(party-1)<-[:INVOLVES]-(li-si|wang-wu)`锛屽苟鍦?party 涓婃寕 `TALK_TO` 杈癸紱  
         - Cypher Q1锛氭鏌?party-1 涓婃槸鍚﹀瓨鍦?`(party)-[:TALK_TO]->(li-si)`锛屾柇瑷€涓?True锛? 
         - Cypher Q2锛氭煡鎵锯€滃弬涓庝絾鏈 TALK_TO 鐨勫疄浣撯€濓紝褰撳墠鏋勯€犱笅搴旇繑鍥炵┖闆嗭紙鏄惧紡鍚﹀畾閫昏緫锛夈€? 
     - InMem 閫昏緫鍥炲綊锛歚modules/memory/tests/integration/test_retrieval_l4_l5_inmem_harness.py::test_l4_l5_party_talk_to_inmem`  
       - 浣跨敤 `MemoryService + InMemVectorStore + InMemGraphStore`锛屽啓鍏?party 涓庡弬涓庤€呰妭鐐瑰強 `appears_in/said_by` 杈癸紱  
       - 璋冪敤 `search_graph(seeds=['party-1'], rel_whitelist=['SAID_BY'])`锛岄獙璇佸浘鎵╁睍閭诲眳涓寘鍚?`li-si` 涓?`wang-wu`銆? 
     - 杩愯锛圛nMem 閮ㄥ垎锛夛細  
       - `PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest modules/memory/tests/integration/test_retrieval_l4_l5_inmem_harness.py -q --disable-warnings` 鈫?**1 passed**銆? 
  2. **瀹屽叏娌″嚭闂ㄧ殑鏃ユ湡锛圠5 鍚﹀畾閫昏緫锛?*  
     - 瀵规爣闂锛?鈥滀笂鍛ㄦ垜鏈夊摢澶╁畬鍏ㄦ病鏈夊嚭闂紵鈥?  
     - Neo4j harness锛歚scripts/test_neo4j_retrieval_l4_l5_basic.py::test_days_without_outdoor`  
       - 鏋勯€犱袱澶╃殑 TimeSlice + Event锛? 
         - `day1` 閫氳繃 `COVERS_EVENT` 杩炴帴涓€涓甫 `tags:['OUTDOOR']` 鐨?Event锛? 
         - `day2` 鍙繛鎺?`tags:['INDOOR']` 鐨?Event锛? 
       - Cypher 鏌ヨ锛氭寜 TimeSlice 鑱氬悎锛屼娇鐢?`ALL(e IN evs WHERE e IS NULL OR NOT ('OUTDOOR' IN e.tags))` 杩囨护鍑衡€滄棤 OUTDOOR 浜嬩欢鈥濈殑澶╋紱  
       - 鏂█锛氳繑鍥為泦鍚堝寘鍚?`day2`锛屼笉鍖呭惈 `day1`銆? 
- **鐘舵€佷笌鍚庣画璁″垝**锛? 
  - InMem 渚у凡鎻愪緵瀵瑰簲鐨?graph 鎵╁睍鍥炲綊锛坧arty 瀵硅瘽鍦烘櫙锛夛紝鐢ㄤ簬楠岃瘉 Service 绾х粍鍚堥€昏緫锛? 
  - Neo4j harness 鑴氭湰鍙湪鏈湴 Neo4j 鐜涓嬭繍琛岋紝浣滀负 L4/L5 鐨勭湡瀹炲浘绾ч獙璇侊紱  
  - 鍚庣画 v0.9 杩唬灏嗙户缁ˉ鍏咃細  
    - 鎯呯华 + 琛屼负鑱斿悎锛堚€滅湅璧锋潵寰堢劍铏戞椂鍦ㄥ仛浠€涔堚€濓級锛? 
    - 鎰忓/鎽斿€掔被鐗囨锛? 
    - 鏇村鈥滃彧鍑虹幇 A/B 涓や釜浜衡€濃€滄湁/鏃犵涓変汉鈥濈瓑鎺掍粬鎬у満鏅€? 

### v1.0 鍩哄噯瀹為獙 L1鈥揕3锛圦drant + Neo4j + 鏈湴 Embedding锛屽畬鎴愶紝2025-12-xx锛?
- **鐩爣**锛氬湪鐪熷疄 Qdrant + Neo4j 鐜涓嬶紝鐢ㄥ皬瑙勬ā浣嗙粨鏋勫畬澶囩殑鍚堟垚鏁版嵁锛屽 v1.0 鍏冲績鐨勪笁浠朵簨鍋氱鍒扮楠屾敹锛? 
  1锛塎emoryService/GraphService 鍦ㄧ湡瀹炲悗绔笂鑳界ǔ瀹氳窇閫氾紱  
  2锛夌鎴烽殧绂伙紙tenant_id + user_id + domain锛夊湪鍚戦噺鍙洖闃舵纭害鏉燂紱  
  3锛夐€氳繃璇箟闃堝€煎尯鍒嗏€滄湰绉熸埛鐩稿叧鍐呭鈥濅笌鈥滃叾浠栫鎴峰櫔澹扳€濓紝鏀拺 L1鈥揕3 绾ф绱㈠鏍囥€? 
- **鏁版嵁闆嗕笌鍐欏叆锛圫tep 1 鈥?`scripts/benchmark_v1_dataset_ingest.py`锛?*锛? 
  - 涓轰袱涓鎴锋瀯閫犲悎鎴愭暟鎹細  
    - `tenant_home`锛歚user_home`锛宍memory_domain="home"`锛屽湴鐐?`place:living_room`锛? 
    - `tenant_work`锛歚user_work`锛宍memory_domain="work"`锛屽湴鐐?`place:meeting_room`锛? 
  - 姣忎釜绉熸埛鐢熸垚绾?25 鏉?episodic 鏂囨湰浜嬩欢锛? 澶?脳 5 浜嬩欢/澶╋級锛屽甫榻愶細`timestamp`銆乣clip_id`銆乣tenant_id`銆乣user_id`銆乣memory_domain`銆乣room`銆乣entities=["place:<room>"]` 绛夊厓鏁版嵁锛? 
  - 鍐欏叆鍚庣锛? 
    - **Qdrant**锛氶€氳繃 `QdrantStore.upsert_vectors` 鍐欏叆 `memory_text` 闆嗗悎锛屼娇鐢ㄦ湰鍦?Jina 鏂囨湰鍚戦噺妯″瀷锛涗负婊¤冻 Qdrant 绾︽潫锛屽皢涓氬姟 ID 鏄犲皠涓?UUID5锛? 
    - **Neo4j**锛氶€氳繃 `GraphService` / `Neo4jStore` 鍒涘缓 `Entity(me)`銆乣Place(living_room/meeting_room)`銆乣Event` 涓?`TimeSlice(kind='day')` 鑺傜偣锛屽苟寤虹珛 `INVOLVES` / `OCCURS_AT` / `COVERS_EVENT` 杈癸紱  
  - 杩愯鏂瑰紡锛? 
    - `NO_PROXY=localhost,127.0.0.1 HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy= http_proxy= https_proxy= uv run python scripts/benchmark_v1_dataset_ingest.py`锛? 
  - 缁撴灉锛氬湪鐢ㄦ埛鏈湴鐜涓垚鍔熷啓鍏ワ紝Qdrant `memory_text` 闆嗗悎涓?Neo4j 鍥惧潎鍙€氳繃妫€鏌ヨ剼鏈‘璁わ紙渚嬪 `scripts/check_qdrant_data.py`锛夈€? 
- **L1鈥揕3 鏌ヨ涓庣鎴烽殧绂伙紙Step 2 鈥?`scripts/benchmark_v1_queries.py`锛?*锛? 
  - **L1锛氬熀纭€浜嬪疄妫€绱紙鍦版柟鍒楄〃锛?*  
    - `_test_l1_places_memory`锛氳皟鐢?`MemoryService.list_places_by_time_range(...)`锛岃繃婊?`user_id` / `memory_domain` / `modality=["text"]` / `memory_type=["episodic"]`锛岃仛鍚?`place:*` 瀹炰綋锛岄獙璇侊細  
      - `tenant_home` 杩斿洖鐨勫湴鐐归泦鍚堝寘鍚?`place:living_room`锛? 
      - `tenant_work` 杩斿洖鐨勫湴鐐归泦鍚堝寘鍚?`place:meeting_room`锛? 
    - `_test_l1_places_graph`锛氳皟鐢?`GraphService.list_places(tenant_id=...)`锛岄獙璇佸浘渚?Place 鑺傜偣涓?Memory 渚ц仛鍚堢粨鏋滀竴鑷淬€? 
  - **L2锛氫簨浠惰鏁?+ 鏃堕棿瀛楁瀹屾暣鎬?*  
    - `_test_l2_events_per_tenant`锛氳皟鐢?`GraphService.list_events(tenant_id, place_id=tenant_*鈥憄lace鈥?room>)`锛岄獙璇侊細  
      - 姣忎釜绉熸埛杩斿洖 25 鏉′簨浠讹紱  
      - 鎵€鏈変簨浠剁殑 `t_abs_start` 闈炵┖锛堢‘淇濇椂搴忔帹鐞嗗熀纭€淇℃伅瀹屽锛夛紱  
    - 姝ゅ涓嶅啀纭€ф柇瑷€鎺掑簭鏂瑰紡锛屽皢鎺掑簭缁嗚妭浜ょ敱鍚庣画鍩轰簬琛板噺鏉冮噸鐨勭瓥鐣ョ粺涓€绠＄悊銆? 
  - **L3锛氱鎴烽殧绂?+ 璇箟闃堝€硷紙瀹㈠巺 vs 闈炲鍘咃級**  
    - `_test_l3_basic_scope_isolation`锛? 
      - 瀵?`tenant_home` 璋冪敤 `MemoryService.search("瀹㈠巺", filters=SearchFilters(tenant_id="tenant_home", user_id=["user_home"], memory_domain="home", modality=["text"], threshold=0.35), scope="domain", expand_graph=False)`锛屾湡鏈涘懡涓嫢骞插寘鍚€滃鍘呪€濊涔夌殑鏉＄洰锛? 
      - 瀵?`tenant_work` 浣跨敤鍚屾牱鏌ヨ鏂囨湰 `"瀹㈠巺"`锛屼絾 `tenant_id="tenant_work"` / `user_id=["user_work"]` / `memory_domain="work"`锛屾湡鏈涜繑鍥?0 涓粨鏋滐紱  
    - 瀹炴祴锛? 
      - `tenant_home` 鏌ヨ `"瀹㈠巺"` 鐨勬渶楂樺緱鍒?鈮?0.3785锛? 
      - `tenant_work` 鏌ヨ `"瀹㈠巺"` 鐨勬渶楂樺緱鍒嗭紙鍘嗗彶娴嬮噺锛?鈮?0.2117锛? 
      - 閫夊彇闃堝€?`threshold=0.35`锛屽彲浠ヨ嚜鐒跺湴鍖哄垎鈥滄湰绉熸埛瀹㈠巺鐩稿叧璁板繂鈥濅笌鈥滃叾浠栫鎴?鍘嗗彶鍣０鈥濓紝楠岃瘉鍚戦噺鍙洖 + 璇箟闃堝€煎湪绉熸埛闅旂鍦烘櫙涓嬬殑鍙敤鎬с€? 
- **鍏抽敭淇涓庢妧鏈喅绛栵紙Why锛?*锛? 
  - **浠ｇ悊骞叉壈涓庢湰鍦扮洿杩?*锛? 
    - 鐜扮綉鐜瀛樺湪绯荤粺绾?HTTP(S) 浠ｇ悊锛屽鑷?`requests` 閽堝 `localhost:6333` 鐨?Qdrant 璇锋眰琚敊璇浆鍙戯紱鍦?`modules/memory/infra/qdrant_store.py` 涓樉寮忚缃?`self.session.trust_env = False`锛屽己鍒跺拷鐣ョ幆澧冧唬鐞嗭紝淇濊瘉鏈湴鐩磋繛锛? 
  - **Qdrant Filter 缁撴瀯淇**锛? 
    - 鍘熷疄鐜颁娇鐢?`expires_at` 鑼冨洿杩囨护 + `minimum_should_match`锛屼袱鑰呭潎涓庡綋鍓?payload/schema 鎴?Qdrant Filter 璇硶涓嶅吋瀹癸細  
      - `expires_at` 瀛楁鍦?Qdrant payload 涓粯璁や笉瀛樺湪锛屽己琛岃繃婊や細鎶婃墍鏈夋枃妗ｇ瓫鎺夛紱  
      - `minimum_should_match` 涓嶆槸 Qdrant Filter 鏀寔鐨勫瓧娈碉紝浼氳Е鍙?400 Bad Request锛? 
    - 鏂板疄鐜颁腑锛? 
      - 瀹屽叏绉婚櫎瀵?`expires_at` 鐨勭‖杩囨护锛屽皢 TTL 浜ょ粰 Neo4j/娌荤悊渚у鐞嗭紱  
      - 浠呬娇鐢?Qdrant 鏀寔鐨?`must` / `should` / `must_not` 缁撴瀯锛屼笉鍐嶄笅鎺?`minimum_should_match`锛? 
      - 瀵?`user_id` 閲囩敤鏇翠繚瀹堢瓥鐣ワ細  
        - `user_match="all"` 鏃跺鍒楄〃涓瘡涓?user_id 鐢熸垚涓€涓?MUST 鏉′欢锛? 
        - `user_match="any"` 鏃跺彧涓嬫帹绗竴涓?user_id 鐨?MUST 鏉′欢锛岄伩鍏?SHOULD 璇箟瀵艰嚧鈥滄湭鏍囨敞 user_id 鐨勫巻鍙叉暟鎹€濊鎰忓鍙洖锛? 
      - 鏂板 `tenant_id` 浣滀负 `SearchFilters` 瀛楁锛屽苟鍦?`_build_filter()` 涓己鍒舵槧灏勪负 `{"key": "metadata.tenant_id", "match": {"value": tenant_id}}` 鐨?MUST 鏉′欢锛屽疄鐜板悜閲忓眰闈㈢殑纭鎴疯竟鐣屻€? 
  - **MemoryService.search 闃堝€间紶鎾慨澶?*锛? 
    - 鍘熷疄鐜颁粎浠庡嚱鏁板弬鏁颁笌閰嶇疆鏂囦欢涓鍙?threshold锛屽拷鐣ヤ簡 `SearchFilters.threshold` 瀛楁锛屽鑷磋皟鐢ㄦ柟鍦?filters 涓缃槇鍊兼棤鏁堬紱  
    - 鏂伴€昏緫锛氳嫢鏄惧紡鍙傛暟 `threshold` 涓?None锛屽垯浼樺厛浣跨敤 `filters.threshold`锛屽惁鍒欏啀鍥炶惤鍒伴厤缃粯璁ゅ€硷紱鏈€缁堢粺涓€浼犲叆 `vectors.search_vectors(..., score_threshold=threshold)`銆? 
  - **鏁版嵁鐢熸垚涓庤涔夆€滄薄鏌撯€濅慨澶?*锛? 
    - 鍘嗗彶鏁版嵁涓瓨鍦ㄥぇ閲?`tenant_id=None` 涓斿唴瀹瑰寘鍚€滃鍘呪€濈殑鏉＄洰锛屽鍏ㄥ眬妫€绱骇鐢熷櫔澹帮紱  
    - 鍦ㄥ熀鍑嗘暟鎹敓鎴愯剼鏈腑鏄惧紡鍖哄垎 `tenant_home` 涓?`tenant_work` 鐨勬枃鏈満鏅紝閬垮厤鍦?`tenant_work` 涓嬬敓鎴愬寘鍚€滃鍘呪€濈殑鍐呭锛屽苟閫氳繃 QdrantClient 鑴氭湰纭杩囨护鍚庣粨鏋滄纭€? 
- **楠岃瘉锛圱est锛?*锛? 
  - Neo4j + Qdrant + 鏈湴 Embedding 鐜涓嬫墽琛岋細  
    - `NO_PROXY=localhost,127.0.0.1 HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy= http_proxy= https_proxy= uv run python scripts/benchmark_v1_dataset_ingest.py`锛堝啓鍏ユ暟鎹級锛? 
    - 鍚屾牱鐜鍙橀噺涓嬫墽琛?`uv run python scripts/benchmark_v1_queries.py`锛孡1/L2/L3 鍦烘櫙鍏ㄩ儴閫氳繃锛? 
  - 闄勫姞 sanity 妫€鏌ワ細  
    - `scripts/check_qdrant_data.py` 鐢ㄥ畼鏂?QdrantClient 楠岃瘉 `metadata.tenant_id` 杩囨护琛屼负锛? 
    - `scripts/test_qdrant_filter.py` 楠岃瘉 SearchFilters 鈫?Qdrant Filter 鏄犲皠涓嶅啀浜х敓 400/TTL 璇潃闂銆? 
- **闃舵璇勪及**锛? 
  - 鍦ㄧ湡瀹炲悗绔紙Qdrant + Neo4j锛変笂锛屽凡缁忚瘉鏄庯細  
    - MemoryService / GraphService 鐨勬帴鍙ｄ笌鍐呴儴閫昏緫鍦ㄥ皬瑙勬ā鍚堟垚鏁版嵁闆嗕笅鍙敤锛? 
    - 鍚戦噺鍙洖闃舵鐨勭鎴烽殧绂讳笌 user/domain 浣滅敤鍩熻繃婊ゅ緱鍒板己鍖栵紝涓嶅啀渚濊禆鈥滀笂灞傝嚜寰嬧€濓紱  
    - 閫氳繃鍚堢悊璁剧疆璇箟闃堝€硷紝鍙互鍦ㄤ笉寮曞叆澶嶆潅 rerank 鐨勫墠鎻愪笅鍖哄垎鏈鎴风浉鍏冲唴瀹逛笌鍏朵粬鍣０锛屼负鍚庣画 L4鈥揕5 鍦烘櫙涓?v1.0 MVP 鎻愪緵鍙俊鐨勫熀纭€妫€绱㈣兘鍔涖€? 
- **琛ュ厖锛圠4/L5 鐪熷浘鍩哄噯鑴氭湰锛?*锛? 
  - 鏂板 `scripts/benchmark_v1_l4_l5_queries.py` 鑱氬悎骞朵覆琛岃繍琛?4 涓珮闃跺満鏅紙鑱氫細瀵硅瘽銆佹棤鍑洪棬鏃ャ€佺劍铏戣涓恒€佷粎涓や汉鎺掍粬锛夛紝澶嶇敤 `test_neo4j_retrieval_l4_l5_basic.py` 涓?`test_neo4j_retrieval_l4_l5_patterns.py` 鐨勫皬鍥炬瀯閫犲拰鏂█锛? 
  - 杩愯鏂瑰紡锛歚NO_PROXY=localhost,127.0.0.1 HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy= http_proxy= https_proxy= uv run python scripts/benchmark_v1_l4_l5_queries.py`锛堜細娓呯┖鏁版嵁搴擄紝璇峰嬁鍦ㄧ敓浜у簱鎵ц锛夛紱  
  - 浠呬緷璧?Neo4j锛屼笉瑙︾ Qdrant 鎴?Embedding锛岀敤浜?v1.0 鍙戝竷鍓嶇殑 L4/L5 绔埌绔獙鏀躲€?

### v1.0 Ultimate 鐩爣
- 瑕嗙洊 `TKG-Graph-v1.0-Ultimate.md` 鍏ㄨ妭鐐?杈?绾︽潫锛涚敓浜х骇椋庢帶銆佸璁°€佽繍缁村畬澶囷紱  
- 婊¤冻 `docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/2. 瑙勫垝灞傦紙How over time锛?璁板繂妫€绱笌鎺ㄧ悊瀵规爣娓呭崟.md` 涓畾涔夌殑 5 灞?22 涓绱?鎺ㄧ悊鍦烘櫙锛屽姣忎竴灞傛彁渚涚鍒扮 Retrieval 楠岃瘉锛圕ypher + Service/API锛夈€?

---

## 5. 寰呭姙鎽樿锛?.7 鈫?1.0 鏀跺熬瑙勫垝锛?

> 鐩爣锛氬湪涓嶅紩鍏ラ澶栧鏉傚害鐨勫墠鎻愪笅锛屾妸鐜版湁 Graph/Memory 鑳藉姏鎵撶（鎴愪竴涓€滃皬瑙勬ā瀹㈡埛鍙洿鎺ヨ惤鍦扳€濈殑 v1.0锛? 
> 1锛夋绱?鎺ㄧ悊鑳藉姏瀵归綈 22 鏉″鏍囨竻鍗曪紱2锛夊伐绋嬩晶鍙娴嬫€с€侀厤缃笌鏂囨。鏀跺彛锛?锛夐伩鍏嶈繃搴﹀伐绋嬨€?

1. **v0.8 妫€绱㈠鏍?L1鈥揕3锛圓PI 绾ч獙璇侊紝绗竴杞凡瀹屾垚锛屼粎淇濈暀涓鸿璁¤鏄庯級**  
   - 鑼冨洿锛氬洿缁曞鏍囨竻鍗曚腑鐨?L1锛堝熀纭€浜嬪疄锛? L2锛堟椂搴?鐘舵€侊級+ L3锛堝璺?闂存帴鍏崇郴锛夊満鏅紝琛ラ綈 MemoryService/GraphService 渚х殑鏌ヨ缁勫悎涓庢祴璇曪細  
     - 涓烘瘡涓満鏅畾涔夋渶灏忓悎鎴愬浘鏁版嵁闆嗭紙灏忓瀷 Neo4j fixture 鎴栬剼鏈級锛屾槑纭€滆緭鍏ラ棶鍙?鈫?鏈熸湜琚懡涓殑 Event/Entity/Place/TimeSlice 鑺傜偣鈥濓紱  
     - 鍦?`modules/memory/tests/integration` 涓柊澧?`test_retrieval_l1_l3_scenarios.py`锛岄€氳繃 MemoryService API锛堟垨 HTTP锛夌粍鍚堝凡鏈?search/graph 鎺ュ彛锛岄獙璇侊細  
       - L1锛氭椂闂磋寖鍥?+ 鍦扮偣/浜虹墿杩囨护鏄惁鑳界洿鎺ュ洖绛?鈥滀笂鍛ㄤ簲鍘讳簡鍝簺鍦版柟鈥濃€滄槰澶╀笅鍗堝紑浼氱殑浜烘槸璋佲€濓紱  
       - L2锛氶€氳繃浜嬩欢閾句笌 TimeSlice/CO_OCCURS 鑳藉惁鍥炵瓟 鈥滃洖瀹跺悗鍋氱殑绗竴浠朵簨鈥濃€滃嚭闂ㄥ墠鏄惁閿侀棬鈥濓紱  
       - L3锛氬埄鐢?CO_OCCURS銆丯EXT_EVENT 绛夊叧绯绘槸鍚﹁兘鍥炵瓟 鈥滄垜鍜?Alice 鎬庝箞璁よ瘑鐨勨€濃€滅粡甯稿拰 Bob 涓€璧峰嚭鐜扮殑閭ｄ釜浜衡€濓紱  
   - 楠屾敹锛? 
     - 鏂板闆嗘垚娴嬭瘯鍦ㄦ湰鍦?`.venv` 涓嬬ǔ瀹氶€氳繃锛? 
     - 姣忎釜 L1鈥揕3 鍦烘櫙鍦?PROCESS 涓湁鏄庣‘鏄犲皠锛堟祴璇曠敤渚嬪悕 鈫?瀵规爣娓呭崟缂栧彿锛夛紝渚夸簬鍚庣画鍥炲綊涓庡鏌ャ€?

2. **v0.9 妫€绱㈠鏍?L4鈥揕5 + 鎺ㄧ悊 Harness锛堝皬鍥?+ 鍚堟垚鏁版嵁锛?*  
   - 鑼冨洿锛氬湪涓嶈拷姹傗€滈€氱敤 AI鈥濇帹鐞嗙殑鍓嶆彁涓嬶紝涓洪珮闃惰涔夊拰鍚﹀畾/缂哄け鍦烘櫙寤虹珛涓€缁勫彲閲嶅鐨勩€佸皬瑙勬ā **鍚堟垚娴嬭瘯鍥?*锛? 
     - L4 璇箟娉涘寲涓庡妯℃€佸榻愶細  
       - 璁捐鍥哄畾鐨勮瑙?璇煶/鏂囨湰璇佹嵁缁勫悎锛堝鈥滅劍铏戣〃鎯?+ 鎶界儫鈥濃€滄憯鍊?鎵撶鐗╁搧鐗囨鈥濓級锛岄獙璇佸浘璋辫兘閫氳繃宸叉湁 schema + 鏌ヨ缁勫悎鍙洖瀵瑰簲浜嬩欢闆嗗悎锛? 
     - L5 鍚﹀畾閫昏緫涓庤竟缂樻儏鍐碉細  
       - 鍩轰簬 TimeSlice + Event 閾?+ Place 鍏崇郴锛屾瀯閫犫€滄煇澶╁畬鍏ㄦ病鍑洪棬鈥濃€滆仛浼氫腑鏈笌鏌愪汉璇磋瘽鈥濈瓑鍚堟垚鍦烘櫙锛岄獙璇佹煡璇㈣兘缁欏嚭鈥滅‘瀹氭病鏈夆€濊€屼笉鏄€滄煡涓嶅埌鈥濓紱  
   - 瀹炵幇锛? 
     - 鍦?`scripts/` 涓嬪鍔?`test_neo4j_retrieval_l4_l5_*.py` 涓€缁勮剼鏈紝涓撻棬閽堝杩欎簺灏忓浘鍦烘櫙鍋?Cypher 绾ч獙璇侊紙涓嶄緷璧?LLM锛夛紝骞跺湪 PROCESS 涓櫥璁帮紱  
     - 瀵逛簬闇€瑕?MemoryService 缂栨帓鐨勫満鏅紝鍦?`modules/memory/tests/integration` 澧炶ˉ鐩稿簲娴嬭瘯锛岀‘淇?API 缁勫悎鑳借鐩栬繖浜涘鏉傝矾寰勩€? 
   - 楠屾敹锛? 
     - 姣忎釜 L4鈥揕5 鍦烘櫙閮芥湁瀵瑰簲鐨勨€滃浘鏋勯€犺剼鏈?+ 鏌ヨ + 鏂█鈥濓紱  
     - 鍏ㄥ L1鈥揕5 娴嬭瘯鍦ㄦ棤澶栭儴 LLM 渚濊禆鐨勫墠鎻愪笅鍙竴閿繍琛岋紝璇佹槑 schema/鏈嶅姟鏈韩鍏锋湁鍙帹鐞嗘€с€?

3. **v1.0 宸ョ▼鏀跺熬涓庢枃妗ｅ喕缁?*  
   - 鑼冨洿锛氬洿缁曗€滃皬瑙勬ā瀹㈡埛 MVP鈥?涓?鈥滈暱鏈熷彲缁存姢鈥?涓や釜缁村害锛屽宸ョ▼涓庢枃妗ｅ仛涓€娆＄郴缁熸敹鍙ｏ細  
     - API & 閰嶇疆锛? 
       - 鏄庣‘鍝簺 HTTP 绔偣灞炰簬 v1.0 瀵瑰绋冲畾闈紙search/timeline/graph/ttl/export 绛夛級锛屾暣鐞嗗埌 `README.md` + 涓€涓畝鐭殑 `API_QUICKSTART.md`锛? 
       - 鍦?`config/memory.config.yaml` / `runtime_overrides` 涓爣娉ㄥ叧閿紑鍏筹紙graph 娣卞害銆乼opk銆乀TL銆丒xplain 缂撳瓨绛夛級鐨勬帹鑽愬尯闂达紝閬垮厤榛樿閰嶇疆鎶婂皬瀹㈡埛鎵撶垎锛? 
     - 鍙娴嬫€э細  
       - 鍩轰簬鐜版湁 metrics锛岀粰鍑轰竴浠?v1.0 鎺ㄨ崘鐩戞帶娓呭崟锛圦drant/Neo4j/TTL 娓呯悊/Explain 鍛戒腑鐜囷級锛屾寚瀵煎悗缁帴鍏?Prometheus/Grafana锛? 
     - 浠ｇ爜涓庢祴璇曟暣鐞嗭細  
       - 娓呯悊鏄庢樉杩囨椂鎴栭噸澶嶇殑娴嬭瘯/鑴氭湰锛堝湪 TEST_ANALYSIS 涓爣璁扮殑鈥滆繃鏃跺姛鑳解€濓級锛屼繚鐣欏鐓х悊璁轰笌瀵规爣娓呭崟鐨勪富璺緞娴嬭瘯锛? 
   - 楠屾敹锛? 
     - `modules/memory/PROCESS.md`銆乣Module_Arc.md` 涓?`docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚` 涓叧浜?v1.0 鐨勬弿杩颁竴鑷达紱  
     - 鍦ㄦ柊鐜涓寜鐓?README 鐨勬楠ら儴缃?+ 璺戜竴閬?L1鈥揕5 妫€绱㈠鏍囨祴璇曪紝鍙互鏃犻殰纰嶅畬鎴愶紝浣滀负 v1.0 鈥滀竴閿獙鏀垛€濊剼鏈€?

> 绠€鍖栨€荤粨锛? 
> - v0.8/v0.9 璐熻矗鎶?22 鏉℃绱?鎺ㄧ悊鍦烘櫙浠庘€滅悊璁哄鏍団€濊惤鍦颁负鈥滃彲鎵ц鐨勬祴璇曞浠垛€濓紱  
> - v1.0 鏀跺熬璐熻矗鍐荤粨鍏叡 API銆侀厤缃笌鏂囨。锛屾妸褰撳墠杩欏璁板繂绯荤粺鍖呰鎴愪竴涓灏忚妯″鎴疯冻澶熷疄鐢ㄣ€佸鎴戜滑鑷繁瓒冲鍙淮鎶ょ殑 MVP銆?

---

## 6. 鏂囨。閲嶆瀯锛圴2锛氬璇濈绾块珮灞?API 鍚堝悓琛ュ叏锛夛紙2025-12-13锛?

- 鑼冨洿锛團iles锛?
  - 鏂板/鏇存柊锛歚modules/memory/docs/00_INDEX.md`銆乣modules/memory/docs/API_QUICKSTART_v2.md`銆乣modules/memory/docs/GRAPH_v1.md`銆乣modules/memory/README.md`
- 鍐崇瓥锛圵hy锛?
  - 鍋滄鍦ㄦ棫鏂囨。涓娾€滆ˉ涓佸紡淇慨琛ヨˉ鈥濓紝鏀逛负鏂板 V2 鏂囨。浣滀负褰撳墠鎺ㄨ崘鍏ュ彛锛岄伩鍏嶅巻鍙茶〃杩颁笌鐜扮姸瀹炵幇闀挎湡婕傜Щ锛?
  - 鎶婂悗缁瀹炵幇鐨?`session_write/retrieval` 鍏堝浐鍖栦负鈥滃彲鏂藉伐鐨勫悎鍚屸€濓紙绛惧悕/杩斿洖/闄嶇骇瑙勫垯/闅旂瑙勮寖锛夛紝鍐嶅仛浠ｇ爜钀藉湴锛屽噺灏戣繑宸ャ€?
- 鍏抽敭琛ュ叏鐐癸紙What锛?
  - 鏄庣‘ Tenant 鐨勭幇瀹炵害鏉燂細`X-Tenant-ID`锛坔eader锛変笌 `filters.tenant_id`锛坆ody锛夊繀椤诲悓鏃跺叿澶囷紝鍚﹀垯浼氬嚭鐜拌法绉熸埛鍙洖椋庨櫓锛?
  - 鏄庣‘ `dialog_v1` 鐨?3 璺绱㈢瓥鐣ワ紙Fact / Trace / Event锛変笌铻嶅悎/鍘婚噸/rerank 鐨勫悎鍚岀粨鏋勶紙瀵归綈 benchmark 鎬濊矾锛夛紱
  - 琛ラ綈澶氱/璁惧闅旂锛氫笉寮曞叆鏂板瓧娈碉紝澶嶇敤 `metadata.user_id[]` token 鍖栨壙杞?`u:`/`p:`/`d:`/`pub`锛屽苟缁欏嚭鎺ㄨ崘缁勫悎涓?`user_match` 璇箟锛?
  - 鍖哄垎涓ょ被 key 鐨勮亴璐ｈ竟鐣岋細
    - 浜у搧 APIK锛氱敤浜庤法 MCP 瀹㈡埛绔?澶氳澶囩殑鐢ㄦ埛璁块棶锛堥壌鏉?闄愭祦/瀹¤锛夛紝寤鸿璧?`X-API-Token` 骞跺湪鐢熶骇寮€鍚?`auth/signing/limits`锛?
    - BYOK锛氫粎鐢ㄤ簬鎶藉彇/rerank锛堝鎴风搴撲晶锛夛紝鍚庣 `/search`/`/write` 涓嶆帴鏀朵篃涓嶄繚瀛樼敤鎴锋ā鍨?key銆?
  - 鏄庣‘鐜扮姸瀹炵幇鐨勯壌鏉?header锛氶粯璁よ鍙?`X-API-Token`锛堝彲閰嶇疆锛夛紝涓嶈В鏋?`Authorization: Bearer ...`锛岄伩鍏嶇嚎涓婃帴鍏ヨ鐢ㄣ€?
  - 琛ラ綈鈥滃鎺?SaaS/IdP 鏈畾鈥濈殑鍏煎绛栫暐锛氬喕缁撴渶灏?claims 鍚堝悓锛坄tenant_id` + `sub`锛夛紝鎺ㄨ崘鍦ㄧ綉鍏冲眰褰掍竴鍖栵紙绛惧彂鍐呴儴 JWT锛夛紝閬垮厤鎶?Memory 缁戞鍦ㄦ煇涓€瀹?SaaS 鐨?token 褰㈡€佷笂銆?
- 楠岃瘉锛圱est锛?
  - 鏈懆鏈熶负鏂囨。鍚堝悓琛ュ叏锛屾湭寮曞叆浠ｇ爜琛屼负鍙樻洿锛涗唬鐮佽惤鍦颁笌娴嬭瘯灏嗕綔涓轰笅涓€鍛ㄦ湡浜や粯椤癸紙瑙?TODO锛夈€?

---

## 7. P0 鍚戦噺妫€绱⑩€滈浂鍛戒腑鈥濇帓鏌ュ伐鍏凤紙2025-12-16锛?

- 鐩爣
  - 灏嗏€滃啓鍏ユ垚鍔熶絾 `/search` 杩斿洖 0 鍛戒腑鈥濈殑鎺掓煡浠庣寽娴嬪彉涓哄彲楠岃瘉浜嬪疄锛歈drant 閲屾槸鍚︾湡鐨勬湁 points锛焢ayload 鐨?`metadata.tenant_id/user_id/run_id` 闀夸粈涔堟牱锛?
  - 涓嶆墿寮?HTTP API 闈細鎻愪緵鑴氭湰鑰岄潪鏂板鏈嶅姟绔?debug 绔偣銆?
- 瀹炵幇
  - 鏂板鑴氭湰 `modules/memory/scripts/debug_qdrant_state.py`锛氬垪鍑?config 涓殑 collection锛岃緭鍑?points 鎬绘暟/鎸?tenant+user 杩囨护鍚庣殑 count锛屽苟 scroll 灏戦噺鏍锋湰鎵撳嵃 `metadata.*`銆?
  - 鏂板鍗曟祴 `modules/memory/tests/unit/test_debug_qdrant_state_filter.py`锛氶攣瀹氳剼鏈殑 filter 缁勮閫昏緫锛堜笉渚濊禆鐪熷疄 Qdrant锛夈€?
- 娴嬭瘯楠岃瘉
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_debug_qdrant_state_filter.py -q`
- 璇勪及
  - 鑳藉揩閫熷畾浣嶆槸鈥滄牴鏈病鍐欏叆鐐光€濊繕鏄€滆繃婊ら敭涓嶄竴鑷?涓虹┖鈥濓紝涓哄悗缁慨澶嶆彁渚涚‘瀹氫緷鎹€?

---

## 8. P0 ANN 闃堝€艰嚜鍔ㄩ檷绾э紙2025-12-16锛?

- 鐩爣
  - 瑙ｅ喅涓€绉嶅父瑙佲€滃亣绌虹粨鏋溾€濓細Qdrant 涓湁 points锛堣繃婊や篃鑳藉懡涓級锛屼絾鍥犱负閰嶇疆榛樿 `ann.threshold` 杩囬珮鎴?embedding 璐ㄩ噺涓嶇ǔ瀹氬鑷?`score_threshold` 鎶婄粨鏋滃叏杩囨护锛屾渶缁?`/search` 鐨?`vec_hits=0`銆?
  - 淇濇寔鍚戝悗鍏煎锛氳皟鐢ㄦ柟鏄惧紡浼?`threshold` 鏃朵笉鏀硅涓猴紱浠呭鈥滄潵鑷厤缃殑榛樿闃堝€尖€濆惎鐢ㄩ檷绾ч噸璇曘€?
- 瀹炵幇
  - `application/service.py`锛氬綋 `threshold` 鏉ヨ嚜閰嶇疆榛樿鍊间笖鏈疆 `search_vectors(...)` 杩斿洖绌烘椂锛岃嚜鍔ㄩ噸璇曚竴娆?`threshold=None`锛堜笉浼?`score_threshold`锛夛紝骞跺湪 trace attempts 閲岃褰?`relaxed_threshold/vec_hits_relaxed`銆?
  - 鏂板鍗曟祴 `tests/unit/test_search_threshold_relax_fallback.py`锛氱敤 fake vector store 鏂█浼氬彂鐢熺浜屾鏃犻槇鍊兼绱㈠苟杩斿洖 hits銆?
- 娴嬭瘯楠岃瘉
  - `PYTHONPATH=. PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest modules/memory/tests/unit/test_search_threshold_relax_fallback.py -q`
- 璇勪及
  - 鈥滈粯璁ら槇鍊煎鑷寸殑鍏ㄧ┖鈥濅細鑷姩闄嶇骇涓衡€滆嚦灏戞湁鍙洖鈥濓紝鏇寸鍚堢敤鎴烽鏈燂紱鍚屾椂淇濈暀鏄惧紡闃堝€肩殑涓ユ牸鎬э紝涓嶄細鎮勬倓鏀瑰彉瀵圭簿搴︽晱鎰熺殑璋冪敤鏂硅涓恒€?

---

##锛堝璇濈绾匡級闃舵鎬ц褰?

## 7. Phase 0锛氬啓鍏ュ幓閲嶉殧绂绘敹绱э紙璺ㄤ富浣撳悎骞堕闄╀慨澶嶏級锛?025-12-16锛?

- 鑼冨洿锛團iles锛?
  - 鏇存柊锛歚modules/memory/application/service.py`
  - 鏇存柊锛歚modules/memory/infra/inmem_vector_store.py`
  - 鏂板锛歚modules/memory/tests/unit/test_write_dedup_isolation.py`
- 鍔ㄦ満锛圵hy锛?
  - `MemoryService.write(...)` 鐨勫幓閲?鍚堝苟鍊欓€夐偦灞呮绱箣鍓嶅彧鎸?`modality` 杩囨护锛屼細鎶婁笉鍚?tenant/user/domain 鐨勫唴瀹瑰綋鎴愬悓涓€鈥滃璞♀€濆悎骞?鍒犻櫎锛涜繖浼氱洿鎺ユ薄鏌撹蹇嗐€佺牬鍧忓浘缁撴瀯涓€鑷存€э紝灞炰簬蹇呴』鍏堜慨鐨勫熀纭€瀹夊叏闂銆?
- 瀹炵幇锛圵hat锛?
  - 鍦?dedup 閭诲眳鎼滅储涓ˉ榻愰殧绂昏繃婊わ紙鏈夊垯鐢紝鏃犲垯涓嶅姞锛岄伩鍏嶇牬鍧忔棫璋冪敤锛夛細
    - `tenant_id`锛堣嫢瀛樺湪锛岀‖杈圭晫锛?
    - `user_id`锛堜娇鐢?`user_match="all"`锛岄伩鍏嶈法 principal 鍚堝苟锛?
    - `memory_domain`
    - `memory_scope`
    - `memory_type=[entry.kind]`锛堥伩鍏嶈法 kind 鍚堝苟锛?
    - `run_id`锛堜粎瀵?`kind="episodic"` 鐢熸晥锛氫紭鍏堜細璇濆唴鍘婚噸锛岄伩鍏嶈法 session 涓茶仈瀵艰嚧鏃堕棿绾胯鈥滀慨琛ュ紡鍚堝苟鈥濓級
  - 涓烘祴璇曠敤 InMemVectorStore 琛ラ綈 `tenant_id` / `memory_scope` 鐨勮繃婊ゆ敮鎸侊紝纭繚鍗曟祴鑳界湡瀹炶鐩栭殧绂婚€昏緫銆?
- 娴嬭瘯锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_write_dedup_isolation.py`
  - 缁撴灉锛歚5 passed`
- 缁撹锛圖one锛?
  - 鍘婚噸/鍚堝苟鐨勫€欓€夐泦琚己鍒堕檺瀹氬湪鍚屼竴 tenant/user/domain锛堜互鍙?episodic 鐨?session/run锛夊唴锛涜法涓讳綋鐨?UPDATE/DELETE 涓嶅啀鍙兘鍙戠敓锛岃蹇嗗簳搴х殑鈥滈殧绂讳笉闈犵害瀹氣€濆緱鍒拌惤瀹炪€?

---

## 8. Phase 1锛歀oCoMo 鏄犲皠瑙勮寖鍦?Memory 鍐呰惤鍦帮紙瀵归綈 benchmark Step3锛夛紙2025-12-16锛?

- 鑼冨洿锛團iles锛?
  - 鏂板锛歚modules/memory/domain/dialog_text_pipeline_v1.py`
  - 鏂板锛歚modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py`
  - 鏇存柊锛歚modules/memory/__init__.py`
- 鍔ㄦ満锛圵hy锛?
  - benchmark 宸茬粡璺戦€?鈥淓vent/TimeSlice/Fact 鈫?MemoryEntry + Edge锛圤CCURS_AT/REFERENCES/PART_OF锛夆€?鐨勮鑼冿紱绾夸笂/瀹㈡埛绔鏋滃啀鍙戞槑涓€濂楋紝寰堝揩灏变細 drift锛屾渶鍚庡彉鎴愨€滃榻愰潬浜鸿倝绁堢シ鈥濄€?
  - 鍙﹀锛宍modules/memory/__init__.py` 涔嬪墠寮哄埗瀵煎叆 `fastapi/neo4j`锛堥€氳繃 `create_service/GraphService`锛夛紝瀵艰嚧浠呮兂浣跨敤 `domain` 绾€昏緫涔熶細 import 澶辫触锛屼笉鍒╀簬娴嬭瘯涓庡鐢ㄣ€?
- 瀹炵幇锛圵hat锛?
  - 鍦?`modules/memory/domain/dialog_text_pipeline_v1.py` 鍐呮彁渚涚函鍑芥暟锛?
    - `generate_uuid(...)`锛氫弗鏍煎鍒?benchmark 鐨?uuid5 鏂规锛?
    - `event_record_to_entry(...)` / `timeslice_record_to_entry(...)` / `fact_item_to_entry(...)`锛氬瓧娈靛悕/璇箟涓?`benchmark/scripts/step3_build_graph.py` 涓€鑷达紱
    - `build_entries_and_links(...)`锛氱敓鎴?entries + links锛屽苟杈撳嚭 `OCCURS_AT/REFERENCES/PART_OF` 涓夌被杈广€?
  - 鍦?`modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py` 涓洿鎺?import benchmark 鐨?Step3 杞崲鍑芥暟鍋氬鐓э紝閿佹涓€鑷存€с€?
  - 鍦?`modules/memory/__init__.py` 寮曞叆 `__getattr__` 寤惰繜鍔犺浇锛坙azy import锛夛紝閬垮厤鏃?`fastapi/neo4j` 鐜涓嬫棤娉?import `modules.memory`銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py`
  - `python -m pytest -q modules/memory/tests/unit/test_write_dedup_isolation.py modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py`
  - 缁撴灉锛歚10 passed`
- 缁撹锛圖one锛?
  - LoCoMo 鏄犲皠瑙勮寖宸蹭綔涓?Memory 妯″潡鍐呴儴鈥滃彲澶嶇敤銆佸彲娴嬭瘯銆佸彲瀵归綈鈥濈殑绾嚱鏁拌惤鍦帮紱benchmark 涓庣嚎涓婁笉鍐嶉潬鍙ｅご绾﹀畾瀵归綈銆?

---

## 9. Phase 2锛歚session_write`锛堝璇濆啓鍏ュ鎴风 API锛夋渶灏忛棴鐜紙2025-12-16锛?

- 鑼冨洿锛團iles锛?
  - 鏂板锛歚modules/memory/session_write.py`
  - 鏇存柊锛歚modules/memory/application/service.py`
  - 鏂板锛歚modules/memory/tests/unit/test_session_write_api.py`
  - 鏇存柊锛歚modules/memory/__init__.py`
- 鍔ㄦ満锛圵hy锛?
  - 鎴戜滑瑕佺殑涓嶆槸鈥滃張涓€涓?/write 璋冪敤绀轰緥鈥濓紝鑰屾槸涓€鏉″彲浜у搧鍖栫殑鈥滃璇?鈫掞紙鍙€夋娊鍙栵級鈫?鍏ュ簱鈥濈殑绋冲畾绠＄嚎锛氬箓绛夈€佸彲閲嶈瘯銆佷笉鐮村潖瀵硅瘽 turn 鐨勭矑搴︼紝骞朵笖涓?benchmark 鐨?Entry/Edge 鏄犲皠淇濇寔涓€鑷淬€?
  - 鍘熸湁 `MemoryService.write` 鐨勫幓閲嶄細鍦ㄢ€滈噸澶嶆彁浜?閲嶈瘯/鐩稿悓鏂囨湰 turn鈥濆満鏅笅鍋氬悎骞讹紝杩欏 raw dialogue turn 鏄伨闅撅紙璇佹嵁涓㈠け/鍥惧叧绯绘柇瑁傦級銆?
- 瀹炵幇锛圵hat锛?
  - 鏂板 `modules/memory/session_write.py::session_write(...)`锛?
    - `session_id` 浣滀负 `run_id` 鐨勫箓绛夐敭锛?
    - 寮曞叆 `session_marker`锛坄node_type=session_marker`, `source=dialog_session_marker`锛夋爣璁?`in_progress/completed/failed`锛?
    - `overwrite_existing=true` 鏃讹細浠呭湪鍐欏叆鎴愬姛鍚庡垹闄ゆ棫 marker 涓褰曠殑鈥滆繃鏈?fact ids鈥濓紙纭垹闄わ紝閬垮厤 Qdrant 杞垹鍙鎬ч棶棰橈級锛涘悓鏃舵洿鏂?marker 鐨?`fact_ids/event_ids/timeslice_ids`锛?
    - 浜嬪疄鎶藉彇閲囩敤娉ㄥ叆寮?`fact_extractor`锛堣緭鍑洪渶鍏煎 benchmark FactItem 瀛楁锛夛紱`llm_policy=require/best_effort` 鐨勭己鐪佽涓哄凡鍥哄寲銆?
    - 浜嬩欢/浜嬪疄/杈圭殑缁撴瀯澶嶇敤 Phase 1 鐨?`dialog_text_pipeline_v1.build_entries_and_links(...)`锛岀‘淇?`OCCURS_AT/REFERENCES/PART_OF` 鍏崇郴涓?benchmark 涓€鑷淬€?
  - `MemoryService.write` 澧炲姞 per-entry 寮€鍏?`metadata.dedup_skip=true`锛?
    - raw turn / pipeline-managed entries 鐩存帴鍐欏叆锛坲psert by id锛夛紝璺宠繃 neighbor-based merge锛?
    - 鍐欏叆鍓嶄細绉婚櫎璇ュ唴閮ㄥ瓧娈碉紝閬垮厤姹℃煋鎸佷箙鍖?metadata銆?
  - `modules/memory/__init__.py` 瀵煎嚭 `session_write` 浣滀负鍏叡 API銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_session_write_api.py`
  - `python -m pytest -q modules/memory/tests/unit/test_write_dedup_isolation.py modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py modules/memory/tests/unit/test_session_write_api.py`
  - 缁撴灉锛氶€氳繃锛堟湰鏈鸿窇鍒?`17 passed`锛?
- 缁撹锛圖one锛?
  - `session_write` 宸插叿澶囷細骞傜瓑锛坢arker锛夈€佽鐩栵紙overwrite 璇箟锛夈€侀噸璇曞弸濂斤紙涓嶅洖婊氫簨浠堕粯璁わ級銆佷互鍙娾€滃璇?turn 涓嶈 dedup 鍚堝苟鈥濈殑纭害鏉燂紱涓哄悗缁?Phase 3 鐨?`retrieval(strategy=\"dialog_v1\")` 鎻愪緵浜嗗彲鐢ㄧ殑鏁版嵁鍏ュ彛銆?

---

## 10. Phase 3锛歚retrieval(strategy="dialog_v1")`锛堝榻?benchmark 3-way search + 铻嶅悎锛夛紙2025-12-16锛?

- 鑼冨洿锛團iles锛?
  - 鏂板锛歚modules/memory/retrieval.py`
  - 鏂板锛歚modules/memory/tests/unit/test_retrieval_dialog_v1.py`
  - 鏇存柊锛歚modules/memory/__init__.py`
- 鍔ㄦ満锛圵hy锛?
  - 绾夸笂瑕佽兘鈥滃儚 benchmark 涓€鏍封€濇绱㈠璇濊瘉鎹紝鍚﹀垯浣犺窇鍑烘潵鐨勬寚鏍囧彧鏄绾胯嚜鍡紱鏇寸碂鐨勬槸锛氱嚎涓婁綋楠屾紓绉伙紝debug 鍙ｅ緞涓嶄竴鑷达紝鏈€鍚庢病浜虹煡閬撻棶棰樺湪鍝€?
- 瀹炵幇锛圵hat锛?
  - 鏂板 `modules/memory/retrieval.py::retrieval(...)`锛屽疄鐜板浐瀹?`dialog_v1` 绛栫暐锛?
    - `fact_search`锛氫竴娆?`store.search(expand_graph=False)`锛岃繃婊?`memory_type=["semantic"]` + `source=["locomo_text_pipeline"]`锛堝榻?benchmark锛夛紱
    - `trace_references`锛氫笉棰濆璋冪敤 search锛岀洿鎺ヤ粠 fact 鐨?`source_turn_ids/source_sample_id` 鎺ㄥ `event_id`锛?
    - `event_search`锛氫竴娆?`store.search(expand_graph=True)`锛岃繃婊?`memory_type=["episodic"]`锛?
    - 铻嶅悎锛氭寜 benchmark 鏉冮噸 `fact=2.0 / ref=1.8 / event=1.0` 璁＄畻 `_final_score`锛屾帓搴忓苟鎸?`event_id/fact_id` 鍘婚噸銆?
  - `modules/memory/__init__.py` 瀵煎嚭 `retrieval`锛屼笌 `session_write` 褰㈡垚鏈€灏忊€滃啓鍏?妫€绱⑩€濋棴鐜€?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_retrieval_dialog_v1.py`
  - 缁撴灉锛氶€氳繃锛堝苟涓?Phase 0-2 鐨勫叧閿崟娴嬩竴璧疯窇鍒?`18 passed`锛?
- 缁撹锛圖one锛?
  - `dialog_v1` 鐨?3 璺绱?铻嶅悎宸插浐鍖栦负鍙皟鐢ㄧ殑瀹㈡埛绔?API锛宒ebug 缁撴瀯涓庢潈閲嶅彛寰勫榻?benchmark锛涘悗缁彧鍓?BYOK rerank锛堝彲閫夛級涓?Phase 4 鐨勫浘澧炲己涓庢暣浣撻獙鏀躲€?

---

## 11. Phase 4锛堝墠缃級锛欻TTP 瀹㈡埛绔€傞厤灞傦紙璁?pipeline 鐪熸鈥滃彲鍦ㄥ鎴风璋冪敤鏈嶅姟鈥濓級锛?025-12-16锛?

- 鑼冨洿锛團iles锛?
  - 鏂板锛歚modules/memory/adapters/http_memory_port.py`
  - 鏂板锛歚modules/memory/tests/unit/test_http_memory_port_adapter.py`
  - 鏇存柊锛歚modules/memory/__init__.py`
- 鍔ㄦ満锛圵hy锛?
  - `session_write/retrieval` 濡傛灉鍙兘鎺?in-process 鐨?`MemoryService`锛岄偅灏变笉鏄€滃鎴风 API 灏佽鈥濓紝鍙槸鍐呴儴鍑芥暟銆傞渶瑕佷竴涓槑纭殑 IO 閫傞厤灞傦紝鎶婂畠浠帴鍒扮幇鏈?HTTP `/search`/`/write`/`/delete` 涓娿€?
- 瀹炵幇锛圵hat锛?
  - 鏂板 `HttpMemoryPort`锛堝紓姝ユ帴鍙ｏ紝鍐呴儴鐢?`asyncio.to_thread + requests`锛夛細
    - `search` 鈫?`POST /search`锛岃В鏋愪负 `SearchResult(Hit/MemoryEntry)`锛?
    - `write` 鈫?`POST /write`锛岃В鏋愪负 `Version`锛堝彲閫?`id_map`锛夛紱
    - `delete` 鈫?`POST /delete`锛岃В鏋愪负 `Version`銆?
  - 璁よ瘉/绛惧悕绛栫暐淇濇寔鈥滆皟鐢ㄦ柟璐熻矗鈥濓細`HttpMemoryPort` 浠呴€忎紶 headers锛屼笉鍦ㄥ鎴风搴撻噷鍋峰伔鎷煎畨鍏ㄧ瓥鐣ワ紙閬垮厤 drift 涓庤鐢級銆?
  - `modules/memory/__init__.py` 瀵煎嚭 `HttpMemoryPort`锛屼究浜庡閮ㄧ洿鎺ヤ娇鐢細`from modules.memory import HttpMemoryPort, session_write, retrieval`銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_http_memory_port_adapter.py`
  - 缁撴灉锛氶€氳繃锛坮equests 璋冪敤鐢?monkeypatch stub 楠岃瘉 payload/瑙ｆ瀽锛?
- 缁撹锛圖one锛?
  - `session_write/retrieval` 鐜板湪鏃㈣兘鎺?`MemoryService`锛堟祴璇?鏈湴锛夛紝涔熻兘鎺?`HttpMemoryPort`锛堢湡瀹炲鎴风璋冪敤鏈嶅姟锛夛紝婊¤冻鈥滄ā鍧楄嚜韬彁渚涘鎴风鍔熻兘鍜?API 灏佽鈥濈殑鍩烘湰瑕佹眰銆?

---

## 12. Phase 4锛堣ˉ榻愶級锛歀oCoMo Fact 鎶藉彇鍣紙Prompt/Schema 涓?benchmark Step2 閿佹涓€鑷达級锛?025-12-16锛?

- 鑼冨洿锛團iles锛?
  - 鏂板锛歚modules/memory/application/fact_extractor_dialog_v1.py`
  - 鏂板锛歚modules/memory/application/prompts/dialog_fact_extractor_system_prompt_v1.txt`
  - 鏂板锛歚modules/memory/tests/unit/test_dialog_fact_extractor_prompt_alignment.py`
  - 鏇存柊锛歚modules/memory/session_write.py`
- 鍔ㄦ満锛圵hy锛?
  - 浣犺姹傜殑涓嶆槸鈥滃樊涓嶅灏辫鈥濈殑鎶藉彇鍣紝鑰屾槸 **prompt/schema 蹇呴』涓?benchmark 瀹屽叏涓€鑷?*锛屽惁鍒欎綘姘歌繙鏃犳硶瑙ｉ噴绾夸笂涓?benchmark 鐨勫樊寮傛潵鑷摢閲屻€?
  - 鍚屾椂瑕侀伩鍏嶆妸鐢熶骇瀹炵幇缁戝畾鍒?`benchmark/` 鐩綍锛堥儴缃叉椂寰堝彲鑳戒笉甯?benchmark锛夛紝鎵€浠?prompt 闇€瑕佸湪 Memory 妯″潡鍐呰嚜鎸侊紝骞剁敤娴嬭瘯閿佹涓€鑷存€с€?
- 瀹炵幇锛圵hat锛?
  - `fact_extractor_dialog_v1`锛?
    - Prompt 浠ョ函鏂囨湰鏂囦欢褰㈠紡瀛樻斁锛坄dialog_fact_extractor_system_prompt_v1.txt`锛夛紝骞跺湪 import 鏃跺姞杞戒负 `SYSTEM_PROMPT`锛?
    - `parse_facts_json(...)` 璐熻矗鍓ョ code fence 骞惰В鏋?`{"facts":[...]}`锛?
    - `build_dialog_fact_extractor_v1_from_env(...)` 浣跨敤鐜版湁 `llm_adapter.build_llm_from_env()` 鏋勫缓 LLMAdapter锛堟棤閰嶇疆鍒欒繑鍥?None锛夈€?
  - `session_write`锛?
    - 褰撴湭鏄惧紡浼犲叆 `fact_extractor` 涓?`extract/write_facts=true` 鏃讹紝浼氬皾璇曡皟鐢?`build_dialog_fact_extractor_v1_from_env(...)` 鑷姩鏋勫缓鎶藉彇鍣紱
    - 鑻ヤ粛涓嶅彲鐢紝鍒欐寜 `llm_policy=require/best_effort` 鎵ц锛堟姤閿?闄嶇骇涓嶆娊鍙栵級銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_dialog_fact_extractor_prompt_alignment.py`
  - 瑕嗙洊锛歱rompt 涓?benchmark Step2 鐨?`SYSTEM_PROMPT`锛堟寜鏂囦欢瑙ｆ瀽鎻愬彇锛変竴鑷达紱JSON 瑙ｆ瀽鍙鐞?code fence銆?
- 缁撹锛圖one锛?
  - 鎶藉彇渚х殑 prompt/schema 涓嶅啀鏄€滅害瀹氣€濓紝鑰屾槸鐢卞崟娴嬪己鍒堕攣姝伙紱绾夸笂涓?benchmark 鐨勫榻愰摼璺畬鏁撮棴鐜€?

---

## 13. Patch锛氬懡鍚嶈鑼冨寲锛堝幓鎺夎瀵兼€х殑 locomo 鏂囦欢鍛藉悕锛夛紙2025-12-17锛?

- 鑼冨洿锛團iles锛?
  - 閲嶅懡鍚嶏細`modules/memory/domain/locomo_text_pipeline.py` 鈫?`modules/memory/domain/dialog_text_pipeline_v1.py`
  - 閲嶅懡鍚嶏細`modules/memory/application/fact_extractor_locomo.py` 鈫?`modules/memory/application/fact_extractor_dialog_v1.py`
  - 閲嶅懡鍚嶏細`modules/memory/application/prompts/locomo_step2_system_prompt.txt` 鈫?`modules/memory/application/prompts/dialog_fact_extractor_system_prompt_v1.txt`
  - 閲嶅懡鍚嶏細`modules/memory/tests/unit/test_locomo_text_pipeline_alignment.py` 鈫?`modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py`
  - 閲嶅懡鍚嶏細`modules/memory/tests/unit/test_locomo_fact_extractor_prompt_alignment.py` 鈫?`modules/memory/tests/unit/test_dialog_fact_extractor_prompt_alignment.py`
  - 鏇存柊寮曠敤锛歚modules/memory/session_write.py`銆乣modules/memory/PROCESS.md`銆乣docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?瀵硅瘽鎺ュ叆涓巄enchmark瀵归綈_鏂藉伐璺嚎鍥?md`
- 鍔ㄦ満锛圵hy锛?
  - 杩欎簺瀹炵幇鏄€滃璇濈绾?dialog_v1鈥濈殑瀹㈡埛绔兘鍔涗笌鍩虹嚎瀹炵幇锛涙妸 locomo 鍐欒繘鏂囦欢鍚嶄細璇璇昏€呬互涓烘槸鈥滀粎鐢ㄤ簬鏌愪釜鏁版嵁闆嗙殑鐗瑰寲浠ｇ爜鈥濄€?
  - 鍚屾椂涓轰簡涓?benchmark 浜х墿涓ユ牸涓€鑷达紝**metadata.source 浠嶄繚鎸?`"locomo_text_pipeline"`**锛堣繖鏄吋瀹规€у悎鍚岋紝涓嶅簲涓轰簡鍛藉悕娲佺櫀鍘绘敼鏁版嵁鍙ｅ緞锛夈€?
- 瀹炵幇锛圵hat锛?
  - 浠呭仛鈥滄枃浠?绗﹀彿鍛藉悕鈥濈殑鍘?locomo 鍖栦笌寮曠敤鏇存柊锛涜涓轰繚鎸佷笉鍙樸€?
  - 琛ラ綈 prompt 鏈熬缂哄け鐨勬彁閱掕锛岀‘淇濅笌 `benchmark/scripts/step2_extract_facts.py::SYSTEM_PROMPT` 瀹屽叏涓€鑷淬€?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_write_dedup_isolation.py modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py modules/memory/tests/unit/test_session_write_api.py modules/memory/tests/unit/test_retrieval_dialog_v1.py modules/memory/tests/unit/test_http_memory_port_adapter.py modules/memory/tests/unit/test_dialog_fact_extractor_prompt_alignment.py`
  - 缁撴灉锛歚17 passed`
- 缁撹锛圖one锛?
  - 鍛藉悕鏇磋创杩戔€滃璇濈绾?v1鈥濈殑鐪熷疄瀹氫綅锛涘榻?benchmark 鐨勫叧閿悎鍚岋紙prompt/schema/source/UUID/edges锛変粛鐢卞崟娴嬮攣姝汇€?

---

## 14. Phase 3锛堣ˉ榻愶級锛歈A 鐢熸垚锛堣瘉鎹?鈫?绛旀锛夛紙2025-12-17锛?

- 鑼冨洿锛團iles锛?
  - 鏂板锛歚modules/memory/application/qa_dialog_v1.py`
  - 鏂板锛歚modules/memory/application/prompts/dialog_qa_system_prompt_general_v1.txt`
  - 鏂板锛歚modules/memory/tests/unit/test_dialog_qa_prompt_alignment.py`
  - 鏇存柊锛歚modules/memory/retrieval.py`
  - 鏇存柊锛歚modules/memory/tests/unit/test_retrieval_dialog_v1.py`
- 鍔ㄦ満锛圵hy锛?
  - 浠呰繑鍥?evidence id/鐗囨杩樹笉澶燂細benchmark 鐨勮瘎浼板彛寰勯噷杩樻湁鈥滃熀浜庤瘉鎹敓鎴愭渶缁堢瓟妗堚€濈殑 QA 姝ラ锛涚嚎涓婂鏋滀笉琛ラ綈锛屽氨浼氬嚭鐜扳€滄绱㈠榻愪簡浣嗗洖绛斿彛寰勪笉瀵光€濈殑婕傜Щ銆?
  - 鏇村叧閿殑鏄細QA prompt 涓?user prompt 鐨勬牸寮忎竴鏃?drift锛屼綘鏍规湰鏃犳硶瑙ｉ噴绾夸笂涓?benchmark 鐨勫樊寮傛潵鑷摢閲屻€?
- 瀹炵幇锛圵hat锛?
  - 鏂板 `qa_dialog_v1`锛?
    - `QA_SYSTEM_PROMPT_GENERAL` 浠ョ函鏂囨湰鏂囦欢褰㈠紡瀛樻斁锛屽苟鍦ㄦā鍧楀唴鍔犺浇锛?
    - `build_qa_user_prompt(...)` 涓ユ牸澶嶅埢 benchmark 鐨勮瘉鎹嫾瑁呮牸寮忥紙Top-15銆乣Fact/Reference/Event` 鍒嗙被銆乣ts=None` 琛屼负锛夈€?
  - 鎵╁睍 `retrieval(strategy="dialog_v1")`锛?
    - 鏂板鍙€夊弬鏁帮細`with_answer: bool=False`銆乣task: str="GENERAL"`銆乣llm_policy: str="best_effort"`銆乣qa_generate: (system,user)->str | None`锛?
    - `with_answer=true` 鏃讹細鐢?`QA_SYSTEM_PROMPT_GENERAL` + `build_qa_user_prompt(...)` 鐢熸垚 prompt锛岃皟鐢?`qa_generate`锛堟垨浠?env 鏋勯€?LLMAdapter锛夌敓鎴?`answer`锛?
    - 鏈厤缃?LLM 鏃讹細`llm_policy=require` 鐩存帴鎶ラ敊锛涘惁鍒欒繑鍥炲彲棰勬祴鐨勯檷绾ф枃鏈紙鏃犺瘉鎹啋`insufficient information`锛屾湁璇佹嵁鈫抈Unable to answer in dummy mode.`锛夈€?
    - debug 瀵归綈 benchmark锛氳ˉ榻?`plan.qa_latency_ms/total_latency_ms` 瀛楁銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_dialog_qa_prompt_alignment.py`
  - `python -m pytest -q modules/memory/tests/unit/test_retrieval_dialog_v1.py`
  - `python -m pytest -q modules/memory/tests/unit/test_write_dedup_isolation.py modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py modules/memory/tests/unit/test_session_write_api.py modules/memory/tests/unit/test_retrieval_dialog_v1.py modules/memory/tests/unit/test_http_memory_port_adapter.py modules/memory/tests/unit/test_dialog_fact_extractor_prompt_alignment.py modules/memory/tests/unit/test_dialog_qa_prompt_alignment.py`
  - 缁撴灉锛氶€氳繃锛堟湰鏈鸿窇鍒?`21 passed`锛?
- 缁撹锛圖one锛?
  - `dialog_v1` 浠庘€滆瘉鎹绱⑩€濊ˉ榻愬埌鈥滆瘉鎹?鈫?绛旀鈥濈殑瀹屾暣閾捐矾锛涘苟涓?QA prompt 涓庢牸寮忕敱鍗曟祴閿佹锛岄伩鍏嶆湭鏉?drift銆?

---

## 15. Phase 3锛堣ˉ榻愶級锛歊erank锛堝彲閫夛紝璇佹嵁閲嶆帓瀵归綈 benchmark锛夛紙2025-12-17锛?

- 鑼冨洿锛團iles锛?
  - 鏂板锛歚modules/memory/application/rerank_dialog_v1.py`
  - 鏂板锛歚modules/memory/application/prompts/dialog_rerank_prompt_v1.txt`
  - 鏇存柊锛歚modules/memory/retrieval.py`锛堝湪 fusion/dedup 鍚庛€丵A 鍓嶅彲閫?rerank锛?
  - 鏂板锛歚modules/memory/tests/unit/test_dialog_rerank_prompt_alignment.py`
  - 鏂板锛歚modules/memory/tests/unit/test_dialog_rerank_service_alignment.py`
  - 鏇存柊锛歚modules/memory/tests/unit/test_retrieval_dialog_v1.py`
- 鍔ㄦ満锛圵hy锛?
  - 绾夸笂濡傛灉涓嶈ˉ榻?rerank锛屾绱⑩€滆瘉鎹泦鍚堝榻愨€濅篃鍙兘鍥犱负鎺掑簭鍙ｅ緞婕傜Щ瀵艰嚧璇勬祴涓庝綋楠屼笉涓€鑷达紱鏇寸碂鐨勬槸 drift 鍚庢棤娉曞畾浣嶅樊寮傛潵鑷瀺鍚堣繕鏄?rerank銆?
  - 鍏抽敭绾︽潫锛歱rompt/鎵撳垎铻嶅悎蹇呴』涓?benchmark 瀹屽叏涓€鑷达紝鐢ㄦ祴璇曢攣姝讳竴鑷存€с€?
- 瀹炵幇锛圵hat锛?
  - 鏂板 dialog rerank 鏈嶅姟锛坣oop/llm 涓ょ妯″紡锛変笌 prompt 鏂囦欢锛?
  - `retrieval(dialog_v1)` 澧炲姞 `rerank={enabled,model,...}` 涓?`rerank_generate` 娉ㄥ叆鐐癸紝榛樿鍏抽棴锛屽紑鍚悗璁板綍 `executed_calls` 涓?`rerank_latency_ms`銆?
- 娴嬭瘯锛圱est锛?
  - 璇ラ樁娈电殑瀵归綈娴嬭瘯鍦ㄥ洖褰掑浠朵腑鎵ц锛堣鏈 Phase 4 鍥炲綊鍛戒护锛夈€?
- 缁撹锛圖one锛?
  - rerank 浣滀负鍙€夊眰寮曞叆锛屼笉褰卞搷榛樿琛屼负锛涗竴鑷存€х敱 prompt/service 瀵归綈娴嬭瘯绾︽潫銆?

---

## 16. Phase 4锛氬璇濆啓鍏ュ悓姝?upsert 鍒?TKG 涓诲浘锛?025-12-17锛?

- 鑼冨洿锛團iles锛?
  - 鏂板锛歚modules/memory/domain/dialog_tkg_graph_v1.py`锛堢函鍑芥暟锛歵urns 鈫?`GraphUpsertRequest`锛?
  - 鏇存柊锛歚modules/memory/session_write.py`锛堟柊澧?`graph_upsert/graph_policy`锛屽彲閫夎皟鐢?`graph_upsert_v0`锛?
  - 鏇存柊锛歚modules/memory/adapters/http_memory_port.py`锛堝疄鐜?`graph_upsert_v0` 鈫?`POST /graph/v0/upsert`锛?
  - 鏂板锛歚modules/memory/tests/unit/test_dialog_tkg_graph_v1.py`
  - 鏂板锛歚modules/memory/tests/unit/test_session_write_graph_upsert.py`
  - 鏇存柊锛歚modules/memory/tests/unit/test_http_memory_port_adapter.py`
  - 鏇存柊锛歚docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?瀵硅瘽鎺ュ叆涓巄enchmark瀵归綈_鏂藉伐璺嚎鍥?md`锛堟緞娓?Memory 鍥?vs TKG 鍥炬敹鏁涜矾绾匡級
  - 鏇存柊锛歚docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?瀵硅瘽绠＄嚎API_v1_鏂藉伐瑙勮寖.md`锛堣ˉ榻?graph_upsert 鍚堝悓锛?
- 鍔ㄦ満锛圵hy锛?
  - 褰撳墠瀵硅瘽 pipeline 鍙啓 `/write`锛圡emoryEntry+Edge锛夛紝鏃犳硶杩涘叆 TKG v1.0 鐨勪富鍥捐鍥撅紙Event/TimeSlice/UtteranceEvidence/Entity锛夛紝瀵艰嚧 explain/timeline/L4/L5 harness 鏃犳硶瑕嗙洊瀵硅瘽鍦烘櫙銆?
  - 鏀舵暃璺嚎鏄庣‘锛氭湭鏉ユ绱㈠簲閫愭浠?TKG 鍥句负涓伙紝MemoryEntry 鍥鹃€€鍖栦负鍏煎灞傦紱瀵硅瘽蹇呴』鍏堣繘鍏?TKG 鎵嶈皥寰椾笂鈥滅粺涓€妫€绱⑩€濄€?
- 瀹炵幇锛圵hat锛?
  - 鏂板 `build_dialog_graph_upsert_v1(...)`锛氫负姣忎釜 turn 鐗╁寲 `Event + UtteranceEvidence + Entity(Person)`锛屽苟寤虹珛锛?
    - `COVERS_EVENT`锛圱imeSlice鈫扙vent锛夈€乣NEXT_EVENT`锛圗vent鈫扙vent锛?
    - `SUPPORTED_BY`锛圗vent鈫扷tteranceEvidence锛夈€乣SPOKEN_BY`锛圲tterance鈫扙ntity锛夈€乣INVOLVES`锛圗vent鈫扙ntity锛?
    - 浠ュ強 `MediaSegment(modality="text")` 鐨勯敋鐐逛笌 `COVERS_SEGMENT`銆乣SUMMARIZES`銆乣CONTAINS_EVIDENCE`锛堝甫 type override锛夌瓑杈癸紝渚夸簬 source_id 绾ф煡璇笌澶嶇敤鏃㈡湁鍥炬ā寮忋€?
  - `session_write`锛?
    - 鍒濆鐗堟湰榛樿 `graph_upsert=false`锛堜笉鏀瑰彉鏃ц涓猴紱鍚庣画瑙?Patch 17 璋冩暣涓洪粯璁ゅ紑鍚級锛?
    - `graph_upsert=true` 鏃舵寜 `graph_policy=require|best_effort` 鎺у埗澶辫触璇箟锛坮equire 浼氳繑鍥?failed锛宐est_effort 浼氬湪 trace 鏍囪澶辫触浣嗕笉褰卞搷涓诲啓鍏ワ級銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_dialog_tkg_graph_v1.py modules/memory/tests/unit/test_session_write_graph_upsert.py modules/memory/tests/unit/test_http_memory_port_adapter.py`
  - 缁撴灉锛氶€氳繃锛堟湰鏈?`5 passed`锛夈€?
- 缁撹锛圖one锛?
  - 瀵硅瘽鍐欏叆鍏峰鈥滃彲閫夊悓姝ヨ繘鍏?TKG 涓诲浘鈥濈殑鑳藉姏锛屼负鍚庣画 `/search` 閫愭閲嶅缓鍦?TKG 涔嬩笂鎻愪緵鏈€灏忔敮鐐癸紙涓嶇牬鍧忕幇鏈?userspace锛夈€?

---

## 17. Patch锛歅hase 4 榛樿鍚敤 TKG 鍐欏叆锛堜笉鐮村潖 userspace锛夛紙2025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 浜у搧鐩爣鏄庣‘锛氬璇濇帴鍏ュ簲鈥滈粯璁ゅ啓 TKG銆侀粯璁よ蛋鍚?TKG 妫€绱⑩€濓紝鍚﹀垯绾夸笂浼氶暱鏈熷浜庘€滀袱濂楀浘鍚勫啓鍚勭殑鈥濈殑婕傜Щ椋庨櫓銆?
  - 浣嗛搧寰嬩篃鏄庣‘锛氫笉鑳藉洜涓洪澶栧啓鍥炬妸鍘熸湰鍙敤鐨勫璇濆啓鍏ユ悶鎸傦紙Never break userspace锛夈€?
- 瀹炵幇锛圵hat锛?
  - 榛樿琛屼负璋冩暣锛?
    - `modules/memory/session_write.py::session_write(...)`锛氶粯璁?`graph_upsert=True`锛?
    - 榛樿澶辫触璇箟涓嶅彉锛歚graph_policy="best_effort"`锛屽浘鍐欏叆澶辫触鍙湪 `trace.graph_upsert_status/error` 閲屽彲瑙傛祴锛屼笉褰卞搷涓诲啓鍏ユ垚鍔熴€?
  - 鍏煎涓庨檷绾э細
    - 淇濈暀鏄惧紡寮€鍏筹細璋冪敤鏂瑰彲 `graph_upsert=False` 瀹屽叏鍏抽棴 TKG 鍐欏叆锛?
    - 褰?store 鏈疄鐜?涓嶆敮鎸?`graph_upsert_v0` 鏃讹紝`trace.graph_upsert_status="unsupported"`锛坆est-effort 涓嬩笉澶辫触锛況equire 涓嬪け璐ワ級銆?
  - 琛ラ綈 in-process 鍏ュ彛锛?
    - `modules/memory/application/service.py::MemoryService.graph_upsert_v0(...)`锛氳嫢搴曞眰 graph store 鏀寔 `upsert_graph_v0`锛屽垯閫氳繃 `GraphService.upsert(...)` 鍐欏叆锛涘惁鍒欐姏 `NotImplementedError` 瑙﹀彂鍙娴嬮檷绾с€?
  - 鏂囨。鍚屾锛?
    - `docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?瀵硅瘽鎺ュ叆涓巄enchmark瀵归綈_鏂藉伐璺嚎鍥?md`锛氭洿鏂?Phase 4 榛樿鍊间笌澶辫触璇箟锛?
    - `docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?瀵硅瘽绠＄嚎API_v1_鏂藉伐瑙勮寖.md`锛氭洿鏂?`graph_upsert` 榛樿鍊硷紝骞朵慨姝?true/false 鐨勮涓烘弿杩般€?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_session_write_graph_upsert.py`
  - `python -m pytest -q modules/memory/tests/unit/test_session_write_api.py modules/memory/tests/unit/test_retrieval_dialog_v1.py`
  - 缁撹锛圖one锛?
  - 瀵硅瘽鍐欏叆榛樿浼氬皾璇曞悓姝ヨ繘鍏?TKG锛涘悓鏃朵繚鐣欐樉寮忓叧闂笌 best-effort 闄嶇骇锛屼繚璇佺幇鏈夎皟鐢ㄧǔ瀹氭€с€?

---

## 18. Phase 5锛圫tep 1-B锛夛細鍐欏叆 TKG UtteranceEvidence 鐨勫悜閲忕储寮曟潯鐩紙榛樿涓嶆薄鏌?/search锛夛紙2025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 浣犻€夋嫨浜?Phase 5 鐨?**B 璺嚎**锛氫负 TKG 鐨?`UtteranceEvidence`锛堜互鍙婂悗缁彲鎵╁睍鐨?Event/TimeSlice锛夊啓鍏ヤ笓鐢ㄥ悜閲忕储寮曟潯鐩紝瑙ｅ喅鈥滃悜閲忓彫鍥?鈫?TKG 鑺傜偣鈥濇ˉ鎺ラ棶棰樸€?
  - 鍏抽敭绾︽潫锛氳繖绫烩€滃唴閮ㄧ储寮曟潯鐩€?*涓嶈兘姹℃煋鐜版湁 `/search`**锛屽惁鍒欎細鎶婁袱濂楄瘉鎹贩鍦ㄤ竴璧凤紝绾夸笂琛屼负涓嶇ǔ瀹氫笖鏃犳硶瑙ｉ噴銆?
- 瀹炵幇锛圵hat锛?
  - 鏂板绾嚱鏁版瀯寤哄櫒锛?
    - `modules/memory/domain/dialog_tkg_vector_index_v1.py::build_dialog_tkg_utterance_index_entries_v1(...)`
    - 姣忔潯 turn 鐢熸垚涓€涓?`MemoryEntry(kind="semantic", modality="text")`锛?
      - `metadata.source="tkg_dialog_utterance_index_v1"`锛堜笌 benchmark/鏃у璇濈绾?source 鏄庣‘鍖哄垎锛?
      - `metadata.tkg_*_id` 鏄惧紡鎼哄甫 `tkg_utterance_id / tkg_event_id / tkg_timeslice_id / tkg_segment_id`
      - `metadata.dedup_skip=true`锛岄伩鍏嶅啓鍏ヤ晶 dedup/merge 鐮村潖璇佹嵁鍘熷瓙鎬?
  - 榛樿浠庡悜閲忔悳绱腑鎺掗櫎鍐呴儴绱㈠紩婧愶紙蹇呴』锛夛細
    - `modules/memory/infra/qdrant_store.py`锛?
      - `_build_filter(...)` 鏀寔 `must_not`锛屽苟鎺ュ彈鍐呴儴閿?`__exclude_sources`
      - `search_vectors(...)` 涓?`fetch_text_corpus(...)` 榛樿娉ㄥ叆 `__exclude_sources=["tkg_dialog_utterance_index_v1"]`
      - 鍙湁褰撹皟鐢ㄦ柟鏄惧紡浼犲叆 `filters.source` 鍖呭惈璇?source 鏃讹紝鎵嶅厑璁稿懡涓繖浜涙潯鐩?
  - `session_write` 涓茶捣鏉ワ細
    - `modules/memory/session_write.py` 鍦?graph_upsert 寮€鍚椂锛堥粯璁ゅ紑鍚級锛?
      - 棰勬瀯寤?`GraphUpsertRequest`锛堢函鍑芥暟锛夋嬁鍒扮ǔ瀹氱殑 `tkg_*` ids
      - 鍚屾鎶?utterance index entries 鍔犲叆 `/write` 鐨?entries 鍒楄〃
      - 鍥惧啓鍏ヤ粛鎸?`graph_policy` 鎺у埗澶辫触璇箟锛堥粯璁?best_effort锛?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_dialog_tkg_vector_index_v1.py`
  - `python -m pytest -q modules/memory/tests/unit/test_qdrant_filter_exclude_sources.py`
  - 鍥炲綊锛氱户缁窇瀵硅瘽鍐欏叆/妫€绱?瀵归綈鐩稿叧鐢ㄤ緥锛岀‘淇?dialog_v1 涓嶅彈姹℃煋
- 缁撹锛圖one锛?
  - B 璺嚎鐨勨€滃悜閲忕瀛?鈫?TKG 鑺傜偣鈥濇ˉ鎺ョ储寮曞凡鍙啓鍏ワ紝涓旈粯璁ゅ鏃?`/search` 閫忔槑銆?

---

## 19. Phase 5锛圫tep 0锛夛細瀵硅瘽鍐欏叆榛樿瑕佹眰 LLM facts锛堣鐭ュ眰鍒氶渶锛夛紙2025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 鍏辫瘑鏄庣‘锛氬鏋滃璇濆彧鍐?turns/events锛屼笉鍋?fact 鎶藉彇锛岄偅浣犲緱鍒扮殑鍙槸鈥滆褰曞眰鈥濓紝涓嶆槸鈥滆鐭ュ眰璁板繂鈥濄€傝繖浼氱洿鎺ュ鑷村悗缁帹鐞嗕笌妫€绱紙灏ゅ叾鏄亸濂?浠诲姟/瑙勫垯/鐘舵€侊級澶辩湡銆?
  - 鍥犳榛樿璇箟蹇呴』鏀舵暃涓猴細`session_write` 闇€瑕佸彲鐢ㄧ殑 LLM 鎶藉彇鍣紙鎴栨樉寮忔敞鍏ョ殑 `fact_extractor`锛夛紝鍚﹀垯澶辫触骞跺彲閲嶈瘯銆?
- 瀹炵幇锛圵hat锛?
  - `modules/memory/session_write.py::session_write(...)`锛?
    - 灏嗛粯璁?`llm_policy` 浠?`best_effort` 鏀逛负 `require`锛?
    - 褰?`extract=True && write_facts=True` 涓旀棤娉曟瀯寤烘娊鍙栧櫒鏃讹紝鎶涘嚭鏄庣‘閿欒骞惰蛋澶辫触 marker锛?
    - 浠嶄繚鐣欐樉寮忛檷绾ц矾寰勶紙鐢ㄤ簬 dev/鐗规畩鍦烘櫙锛夛細
      - `extract=False` 鎴?`write_facts=False`锛?
      - 鎴栨樉寮忎紶 `llm_policy="best_effort"`锛堜笉鎺ㄨ崘鐢ㄤ簬鐢熶骇锛夈€?
  - 鏂囨。鍚屾锛歚docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?瀵硅瘽绠＄嚎API_v1_鏂藉伐瑙勮寖.md` 鏇存柊榛樿 `llm_policy`銆?
- 娴嬭瘯锛圱est锛?
  - 鏂板锛歚modules/memory/tests/unit/test_session_write_llm_required.py`
    - 涓嶆彁渚涙娊鍙栧櫒銆佹棤 env LLM 閰嶇疆鏃讹紝榛樿搴?`status="failed"` 涓?marker 涓?failed锛?
  - 鍥炲綊锛氱户缁繍琛屽璇濆啓鍏?妫€绱㈠榻愬浠讹紝纭繚涓嶅奖鍝嶆樉寮忔敞鍏ユ娊鍙栧櫒鐨勭敤娉曘€?
- 缁撹锛圖one锛?
  - 瀵硅瘽鍐欏叆榛樿鎴愪负鈥滆鐭ュ眰鍏ュ彛鈥濓細娌℃湁鍙敤鎶藉彇鍣ㄥ氨澶辫触锛岄伩鍏嶉粯榛樿惤鍏モ€滃彧鏈夎褰曟病鏈夎鐭モ€濈殑鍋囨垚鍔熴€?

---

## 20. Phase 5锛圫tep 1.5锛夛細facts 鍚屾杩涘叆 TKG 涓诲浘锛圞nowledge + 璇佹嵁閾鹃棴鍚堬級锛?025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 鍏辫瘑鏄庣‘锛歍KG 鏄富鐪熺浉婧愶紱facts 鍙啓 `MemoryEntry(fact)` 绛変簬鎶娾€滆鐭ュ眰鈥濈暀鍦ㄥ吋瀹瑰眰锛屽悗缁绱㈣縼绉诲埌 TKG 鏃跺繀鐒舵柇閾俱€?
  - 鎵€浠ュ繀椤绘妸 facts 鏄犲皠涓?TKG 鐨?`Knowledge`锛堟垨鏈潵鐨?Fact 涓撶敤鑺傜偣锛夛紝骞舵樉寮忚繛鍥?`UtteranceEvidence/Event/Entity/TimeSlice`锛屽舰鎴愬彲瑙ｉ噴璇佹嵁閾俱€?
- 瀹炵幇锛圵hat锛?
  - `modules/memory/domain/dialog_tkg_graph_v1.py`锛?
    - 鏂板鍙€夊叆鍙?`facts_raw`锛?
    - 灏嗘瘡鏉?fact 鏄犲皠涓轰竴涓?`Knowledge` 鑺傜偣锛坕d 澶嶇敤瀵硅瘽 pipeline 鐨?fact uuid锛歚generate_uuid("locomo.facts", "fact:{sample_id}:{idx}")`锛屼繚璇佸箓绛夛級锛?
    - 鐢熸垚杈癸紙鍏ㄩ儴甯?src_type/dst_type锛岄伩鍏?Neo4j 渚ф涔夛級锛?
      - `TimeSlice -[:CONTAINS]-> Knowledge`锛堜細璇濆寘鍚簨瀹烇級
      - `Knowledge -[:DERIVED_FROM]-> Event`锛堜簨瀹炴潵婧愪簬鍝簺 turn/event锛?
      - `Knowledge -[:SUPPORTED_BY]-> UtteranceEvidence`锛堜簨瀹炲洖婧埌鍘熻瘽锛?
      - `Knowledge -[:STATED_BY]-> Entity(Person)`锛堥檲杩拌€咃級
  - `modules/memory/session_write.py`锛?
    - 鍦ㄦ瀯閫?`GraphUpsertRequest` 鏃舵妸 `facts_raw` 浼犲叆锛岀‘淇濆璇濆啓鍏ラ粯璁ゅ啓鍏モ€滀簨浠?璇佹嵁+璁ょ煡鈥濆埌 TKG銆?
- 娴嬭瘯锛圱est锛?
  - 鏂板锛歚modules/memory/tests/unit/test_dialog_tkg_graph_v1.py::test_dialog_graph_upsert_v1_includes_knowledge_from_facts`
  - 鍥炲綊锛氱‘淇濅笉浼?`facts_raw` 鏃朵粛淇濇寔鏈€灏忓浘缁撴瀯鐢ㄤ緥閫氳繃銆?
- 缁撹锛圖one锛?
  - 瀵硅瘽 facts 宸茶繘鍏?TKG 涓诲浘锛屽苟涓旇瘉鎹摼鍙粠 Knowledge 鍥炴函鍒?utterance/event/speaker锛屼负鍚庣画 `dialog_v1` 杩佺Щ TKG-first 濂犲畾蹇呰鍓嶆彁銆?

---

## 21. Phase 5锛圫tep 2-Prelude锛夛細琛ラ綈 MemoryPort 鐨?TKG 鏌ヨ鑳藉姏锛圚TTP + in-process锛夛紙2025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 鍏辫瘑瑕佹眰 鈥渀dialog_v1` 杩佺Щ涓?TKG-first鈥濓紝杩欐剰鍛崇潃妫€绱㈠眰蹇呴』鑳界ǔ瀹氳鍙?TKG 鐨?Event/Place/TimeSlice/Explain 绛夎鍥俱€?
  - 鐜板疄绾︽潫锛氫笂灞?pipeline 鏃㈠彲鑳借蛋 in-process锛堢洿鎺ヨ皟鐢?`MemoryService`锛夛紝涔熷彲鑳借蛋 HTTP锛坄HttpMemoryPort`锛夈€備袱鏉¤矾寰勫繀椤绘彁渚涗竴鑷寸殑 TKG 璇昏兘鍔涳紝鍚﹀垯杩佺Щ浼氱瑁傘€?
- 瀹炵幇锛圵hat锛?
  - `modules/memory/adapters/http_memory_port.py`锛?
    - `_request_json(...)` 鏀寔 GET query params锛堝苟閬垮厤 GET 鍙戦€?body锛夛紱
    - 鏂板 `graph_list_events / graph_list_places / graph_event_detail / graph_place_detail`锛屽榻愭湇鍔＄锛?
      - `GET /graph/v0/events`
      - `GET /graph/v0/places`
      - `GET /graph/v0/events/{event_id}`
      - `GET /graph/v0/places/{place_id}`
  - `modules/memory/application/service.py`锛?
    - 涓?`MemoryService` 琛ラ綈鍚屽悕鏂规硶锛屽唴閮ㄥ鎵?`GraphService`锛堣嫢搴曞眰 graph store 涓嶆敮鎸?query_*锛屽垯鎶?`NotImplementedError` 浠ヤ究璋冪敤鏂规樉寮忛檷绾э級銆?
- 娴嬭瘯锛圱est锛?
  - `modules/memory/tests/unit/test_http_memory_port_adapter.py` 鏂板 graph query 鐩稿叧鐢ㄤ緥锛岄獙璇侊細
    - GET method + params 浼犻€掞紱
    - `items/item` 瑙ｆ瀽姝ｇ‘銆?
- 缁撹锛圖one锛?
  - TKG 璇昏矾寰勫湪瀹㈡埛绔晶锛圚TTP/in-process锛夊叿澶囦竴鑷村叆鍙ｏ紝涓轰笅涓€姝ユ妸 `dialog_v1` 妫€绱㈣縼绉诲埌 TKG-first 鍋氬ソ鎺ュ彛鍑嗗銆?

---

## 22. Phase 5锛圫tep 2锛夛細`dialog_v1` 寮曞叆 TKG backend锛堣縼绉绘湡寮€鍏筹紝涓嶅舰鎴愰暱鏈熷垎鍙夛級锛?025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 鍏辫瘑瑕佹眰锛氭渶缁?`dialog_v1` 鏈韩杩佺Щ涓?TKG-first锛涗絾杩佺Щ鏈熼渶瑕佷竴涓彲鎺у紑鍏虫潵鍋?A/B 瀵圭収涓庡洖褰掗獙璇侊紝閬垮厤鈥滀竴鍒€鍒団€濆鑷存棤娉曞畾浣嶅樊寮傘€?
  - 鍚屾椂涓嶈兘寮曞叆闀挎湡骞跺瓨鐨勭浜岀瓥鐣ワ紙涓嶆悶 `dialog_tkg_v1` 甯搁┗鍒嗘敮锛夛紝鍚﹀垯绯荤粺浼氭案涔呭垎鍙夈€?
- 瀹炵幇锛圵hat锛?
  - `modules/memory/retrieval.py::retrieval(...)`锛?
    - 鏂板鍙傛暟 `backend: "memory"|"tkg" = "memory"`锛?
    - `backend="memory"` 鏃朵繚鎸佸師 `dialog_v1` 琛屼负锛坆enchmark 瀵归綈鍙ｅ緞涓嶅彉锛夛紱
    - `backend="tkg"` 鏃讹細
      - `event_search` 鏀逛负妫€绱?utterance index锛歚source=["tkg_dialog_utterance_index_v1"]` + `memory_type=["semantic"]`锛?
      - `fact_search` 浠嶅鐢ㄧ幇鏈?MemoryEntry facts锛圠oCoMo 瀵归綈锛夛紝浣嗕細鎶?fact 鐨?`event_ids` 浠?`s1_D1_1` 褰㈠紡**閲嶆槧灏?*涓?TKG 鐨?event uuid锛堟寜 turn index锛夛紝淇濊瘉涓?TKG 涓诲浘瀵归綈锛?
      - `debug.executed_calls` 涓皢绗簩璺爣璁颁负 `utterance_search_tkg`锛屼究浜庤瘖鏂€?
- 娴嬭瘯锛圱est锛?
  - 鏇存柊锛歚modules/memory/tests/unit/test_retrieval_dialog_v1.py`锛?
    - 鏂板 `backend="tkg"` 鐢ㄤ緥锛岄獙璇侊細
      - 浣跨敤 utterance index 鐨?source锛?
      - fact event ids 琚?remap 鎴?TKG event ids锛?
      - 涓ゆ search 璋冪敤鐨?filters/expand_graph 璇箟鍙娴嬨€?
- 缁撹锛圖one锛?
  - `dialog_v1` 宸插叿澶?TKG backend 鐨勮縼绉诲紑鍏筹紱鍚庣画鍙渶閫愭鎶婃洿澶氳瘉鎹墿灞?瑙ｉ噴閫昏緫杩佸叆 TKG锛屽苟鏈€缁堢炕杞粯璁ゅ埌 `backend="tkg"`銆?

---

## 23. Phase 5锛圫tep 3锛夛細妫€绱㈢粨鏋滆ˉ榻?TKG Explain 璇佹嵁閾撅紙鍙В閲婃€у寮猴紝涓嶅奖鍝?benchmark prompt锛夛紙2025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 鈥淭KG-first鈥濅笉鍙槸鎶婂悜閲忕瀛愭槧灏勫埌 TKG 鐨?event_id锛涙洿鍏抽敭鐨勬槸鎶?**鍙В閲婅瘉鎹摼**锛坲tterances/entities/timeslices/knowledge锛夊甫鍥炴潵锛屾敮鎾戜笂灞傛帹鐞嗐€佸彲瑙傛祴涓庤皟璇曘€?
  - 鍚屾椂瑕佷弗鏍奸伩鍏嶇牬鍧?benchmark 鐨?QA prompt 鏍煎紡锛堜緥濡?`ts=None`锛夛紝鍚﹀垯浣犳棤娉曞垽鍒槸妫€绱㈠彉浜嗚繕鏄?prompt drift銆?
- 瀹炵幇锛圵hat锛?
  - `modules/memory/ports/memory_port.py`锛氭柊澧?`graph_explain_event_evidence(...)` 浣滀负 TKG explain 鐨勭粺涓€璇绘帴鍙ｃ€?
  - `modules/memory/application/service.py`锛氬疄鐜?`MemoryService.graph_explain_event_evidence(...)`锛屽鎵?`GraphService.explain_event_evidence(...)`銆?
  - `modules/memory/adapters/http_memory_port.py`锛氬疄鐜?HTTP 鐗堟湰锛岃皟鐢?`GET /graph/v0/explain/event/{event_id}`銆?
  - `modules/memory/retrieval.py`锛?
    - `dialog_v1` 澧炲姞 `tkg_explain/tkg_explain_topn`锛?
    - 鍦?`backend="tkg"` 涓斿瓨鍦?event_id 鏃讹紝瀵?top-N 浜嬩欢璋冪敤 explain锛屽苟鎶婄粨鏋滄寕鍦?`evidence_details[*].tkg_explain`锛堝崟鐙瓧娈碉紝涓嶅奖鍝?QA prompt锛夈€?
- 娴嬭瘯锛圱est锛?
  - `modules/memory/tests/unit/test_http_memory_port_adapter.py`锛氭柊澧?explain endpoint 瑙ｆ瀽鏂█銆?
  - `modules/memory/tests/unit/test_retrieval_dialog_v1.py`锛氶獙璇?`tkg_explain` 瀛楁瀛樺湪涓斾笉褰卞搷涓昏瘉鎹垪琛ㄣ€?
- 缁撹锛圖one锛?
  - `dialog_v1(tkg)` 鐨勬绱㈢粨鏋滃紑濮嬪叿澶団€滃彲瑙ｉ噴璇佹嵁閾锯€濓紝涓斾笉瑙︾ benchmark prompt 鍚堝悓锛屼负涓嬩竴姝ュ交搴曟妸妫€绱?瑙ｉ噴缁熶竴鍒?TKG 鍋氬噯澶囥€?

---

## 24. Phase 5锛圫tep 3.5锛夛細Neo4j 璇佹嵁閾炬煡璇㈢撼鍏?Knowledge锛坒acts鈫扵KG 鐨勫彲鍥炴函闂幆锛夛紙2025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 鎴戜滑宸叉妸 facts 鍐欏叆 TKG 鐨?`Knowledge`锛屼絾濡傛灉 explain 鍙湅 `Event -> SUPPORTED_BY -> UtteranceEvidence`锛岄偅 鈥滆鐭ュ眰鈥濆湪 explain 閲屼緷鐒舵柇閾俱€?
  - 蹇呴』璁?explain/event_evidence 鏌ヨ鎶?`Knowledge -[:DERIVED_FROM]-> Event` 鐨勪簨瀹炰篃甯﹀嚭鏉ワ紝鎵嶈兘瀹炵幇瀹屾暣闂幆銆?
- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/neo4j_store.py::query_event_evidence(...)`锛?
    - 澧炲姞 `Knowledge -[:DERIVED_FROM]-> Event` 鐨勫尮閰嶏紱
    - 鍚屾椂姹囨€?`Knowledge -[:STATED_BY]-> Entity` 涓?`Knowledge -[:SUPPORTED_BY]-> UtteranceEvidence`锛屽苟涓庡師鏈夊垪琛ㄥ幓閲嶅悎骞讹紱
    - 杩斿洖缁撴瀯鏂板 `knowledge` 瀛楁銆?
  - `modules/memory/application/graph_service.py::explain_event_evidence(...)`锛氶€忎紶骞朵繚璇佹棤缁撴灉鏃?`knowledge=[]`銆?
- 娴嬭瘯锛圱est锛?
  - 鏇存柊锛歚modules/memory/tests/unit/test_graph_explain_service.py`锛坰tub 澧炲姞 knowledge锛屾柇瑷€杈撳嚭褰㈡€侊級銆?
  - 鏇存柊锛歚modules/memory/tests/unit/test_graph_api_endpoints.py`锛堟棤 fastapi 鏃惰烦杩囷紱鏈夋椂鏂█ knowledge 瀛楁閫忎紶锛夈€?
- 缁撹锛圖one锛?
  - explain 璇佹嵁閾剧幇鍦ㄨ兘瑕嗙洊 鈥淓vent 鈫?Utterance 鈫?Knowledge(facts)鈥?鐨勮鐭ュ眰闂幆锛屼负 `dialog_v1` 瀹屽叏杩佺Щ鍒?TKG 鎻愪緵鍏抽敭鍙В閲婃敮鎾戙€?

---

## 25. Patch锛欸raph API v0 鍛藉悕婢勬竻锛堥伩鍏嶆妸 API 鐗堟湰褰撴垚 TKG schema 鐗堟湰锛夛紙2025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 浣犳寚鍑虹殑鍥版儜鏄鐨勶細`upsert_graph_v0` / `/graph/v0/upsert` 鐨?`v0` **鍙槸 API 鐗堟湰**锛屼笉浠ｈ〃鎴戜滑杩樺仠鐣欏湪 鈥淭KG v0.x鈥?鐨?schema銆?
  - 濡傛灉鏂囨。/娉ㄩ噴缁х画鎶?`v0` 褰?schema 鐗堟湰鍐欙紝浼氳鍚庣画杩佺Щ锛堝挨鍏舵槸鈥滃叏閮ㄦ绱㈡敹鏁涘埌 TKG鈥濓級鐪嬭捣鏉ュ儚鍦ㄨ蛋鍥炲ご璺€?
- 瀹炵幇锛圵hat锛?
  - 浠呭仛鈥滄敞閲?鏂囨。鈥濅慨姝ｏ紝涓嶆敼琛屼负锛?
    - `modules/memory/application/graph_service.py`銆乣modules/memory/ports/memory_port.py`銆乣modules/memory/infra/neo4j_store.py`锛歞ocstring 鏄庣‘ 鈥淕raph API v0 (schema aligned to TKG v1.0)鈥濄€?
    - `modules/memory/docs/graph_v0_usage.md`锛氳ˉ鍏呰鏄?`v0.x` 鏄?HTTP API 鐗堟湰锛宻chema 浠?`TKG-Graph-v1.0-Ultimate.md` 涓哄噯銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_session_write_graph_upsert.py modules/memory/tests/unit/test_dialog_tkg_graph_v1.py modules/memory/tests/unit/test_retrieval_dialog_v1.py` 鈫?**passed**锛堝洖褰掗獙璇佹棤琛屼负鍙樺寲锛夈€?
- 缁撹锛圖one锛?
  - 鐗堟湰鍛藉悕璇箟鏄庣‘锛?*API 鐗堟湰绋冲畾鍚戝悗鍏煎**锛?*schema 鎸?TKG v1.0 婕旇繘**锛涢伩鍏嶆枃妗ｅ眰闈⑩€滆嚜鎴戞墦鑴糕€濄€?

---

## 26. Phase 5锛圫tep 3 绗竴鐗堬級锛氭湇鍔＄ `/search` 澧炲姞 `graph_backend="tkg"` 寮€鍏筹紙2025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 鎴戜滑鐨勯暱鏈熺洰鏍囨槸鈥滈粯璁ゅ啓 TKG銆侀粯璁ゆ悳 TKG鈥濓紝浣?**涓嶈兘涓€鍒€鍒?* 鎶婄幇鏈?`/search` 鐨勫浘鎵╁睍閫昏緫鏇挎崲鎺夛紝鍚﹀垯灏辨槸涓诲姩鐮村潖 userspace銆?
  - 杩佺Щ鏈熼渶瑕佷竴涓渶灏忋€佸彲瑙傛祴鐨勫紑鍏筹細鍚屼竴濂楀悜閲忓彫鍥炵粨鏋滀笅锛屽厑璁告妸鈥滃浘鎵╁睍/瑙ｉ噴鈥濆垏鍒?TKG锛屼互渚垮仛瀵归綈瀹為獙銆佸畾浣嶅樊寮備笌绋冲畾鎬ч棶棰樸€?
- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - `POST /search` 鏂板 body 瀛楁 `graph_backend: "memory"|"tkg" = "memory"`锛?
    - 鑻?`filters.tenant_id` 缂哄け锛屽垯灏濊瘯浠?`X-Tenant-ID` 澶村洖濉紙浠呯敤浜?TKG 鍚庣鐨?explain/鎵╁睍锛夈€?
  - `modules/memory/application/service.py`
    - `MemoryService.search(...)` 鏂板鍙傛暟 `graph_backend`锛堥粯璁?`"memory"`锛夛紱
    - 缂撳瓨 key 绾冲叆 `graph_backend`锛岄伩鍏?cache 姹℃煋锛坱kg 璇锋眰璇敤 memory cache锛夛紱
    - 褰?`graph_backend="tkg"` 涓?`expand_graph=true`锛?
      - 瀵?top-N seeds锛堥粯璁?5锛屽彲鐢?`graph_params.tkg_explain_topn` 瑕嗙洊锛夎皟鐢?`graph_explain_event_evidence`锛?
      - 鐢?explain 杈撳嚭鏋勯€?`neighbors`锛堢粨鏋勫榻?`expand_neighbors` 鐨?`{"neighbors": {seed: [...]}}` 褰㈡€侊級锛?
      - 缂哄け `tenant_id` / store 涓嶆敮鎸?explain 鏃惰嚜鍔ㄩ檷绾у洖 `memory`锛堝苟鍦?trace 鏍囨槑鍘熷洜锛夈€?
    - trace 澧炲姞瀛楁锛歚graph_backend_requested/graph_backend_used` + `tkg_expand` 缁熻锛屼究浜庢帓闅滀笌瀵归綈銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_search_graph_backend_tkg.py modules/memory/tests/unit/test_memory_service_search.py` 鈫?**passed**
- 缁撹锛圖one锛?
  - `/search` 宸插叿澶団€滃浘鎵╁睍鍙垏鎹㈠埌 TKG鈥濈殑鏈€灏忓紑鍏充笌鍙娴嬫€э紱榛樿浠嶈蛋 memory锛屼笉浼氱牬鍧忕幇鏈夌嚎涓婅皟鐢ㄣ€?
  - 鍚庣画 Step 4 鎵嶆槸鈥滄妸榛樿浠?memory 杩佸埌 tkg + 鏇撮€氱敤鐨?TKG 閭诲煙鎵╁睍/璺緞鎺ㄧ悊鈥濓紝闇€瑕佹洿涓ョ殑绾夸笂瀵规爣涓庢€ц兘璇勪及銆?

---

## 27. Patch锛氬叕鍏?API 鍦ㄦ棤 FastAPI 鐜涓嬪彲瀵煎叆锛?025-12-17锛?

- 鍔ㄦ満锛圵hy锛?
  - 褰撳墠寮€鍙?娴嬭瘯鐜骞朵笉淇濊瘉瀹夎 FastAPI锛屼絾 `modules.memory` 鐨勫叕鍏卞叆鍙ｉ渶瑕佸湪鈥滄渶灏忎緷璧栫幆澧冣€濅笅浠嶅彲琚鍏ヤ笌浣跨敤锛堜緥濡傚彧璺?`session_write/retrieval` 鐨勫崟娴嬶級銆?
  - 杩欎笉鏄€滀负浜嗕紭闆呪€濓紝鑰屾槸涓轰簡閬垮厤娴嬭瘯涓庡伐鍏烽摼鍦ㄦ棤鍏充緷璧栦笂纭穿婧冿細鍙敤鎬т紭鍏堛€?
- 瀹炵幇锛圵hat锛?
  - `modules/memory/__init__.py`锛?
    - `create_service` 鐨?lazy import 澧炲姞 `ModuleNotFoundError("fastapi")` 鍏滃簳锛氳繑鍥炰竴涓崰浣嶅嚱鏁帮紝璋冪敤鏃剁粰鍑烘竻鏅伴敊璇紱
    - 鍚屾瀵?`GraphService` 鍋氬悓绫讳繚鎶わ紙鏋佺畝 env 涓嬬己 neo4j 椹卞姩鏃朵篃涓嶅簲璇ュ奖鍝?`modules.memory` 鐨勫叾浣欒兘鍔涳級銆?
- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_public_api_imports.py` 鈫?**passed**
- 缁撹锛圖one锛?
  - `modules.memory` 鐨勫叕鍏?API 鍙互鍦ㄢ€滄棤 FastAPI/鏃?Neo4j 椹卞姩鈥濈殑鐜閲屾甯?import锛涢渶瑕佺浉鍏宠兘鍔涙椂鍐嶆樉寮忔姤閿欙紝涓嶅啀鍦?import 闃舵鐐告帀鐢ㄦ埛绌洪棿銆?

---

## 28. Phase 6锛歚session_write` 鍐欏叆渚у垏鎹负 TKG-first锛?025-12-18锛?

- 鍔ㄦ満锛圵hy锛?
  - 鍏辫瘑宸叉槑纭細TKG 鏄富鐪熺浉婧愶紱妫€绱晶 `retrieval(strategy="dialog_v1", backend="tkg")` 宸插榻愮洰鏍囧苟鍙敤銆?
  - 浣嗗啓鍏ヤ晶 `session_write(...)` 浠嶄互 鈥淟oCoMo Step3 鐨?MemoryEntry+links鈥?涓轰富璺緞锛?
    - 浼氳Е鍙戞棫鑼冨紡鐨勫浘鍐欏叆锛坄merge_nodes_edges`锛夛紝涓?TKG v1.0 schema 骞跺瓨鏃跺瓨鍦ㄤ笉鍏煎椋庨櫓锛?
    - 璁ょ煡灞備簨瀹炶瀛樻斁鍦ㄥ吋瀹瑰眰锛岃€屼笉鏄互 TKG Knowledge 涓轰腑蹇冦€?
  - 鍥犳闇€瑕佹妸 `session_write` 鐨勯粯璁ゅ啓鍏ヨ涔夋敹鏁涗负锛?*LLM 鎶藉彇锛圞nowledge锛夆啋 TKG 涓诲浘 鈫?鍚戦噺绱㈠紩**锛屾棫 Memory 鍥炬瀯閫犱笉鍐嶄綔涓轰富璺緞銆?

- 瀹炵幇锛圵hat锛?
  - 鏂板锛歚modules/memory/application/knowledge_extractor_dialog_tkg_v1.py`
    - prompt锛歚modules/memory/application/prompts/dialog_tkg_knowledge_extractor_system_prompt_v1.txt`
    - 閫氳繃 `build_llm_from_env()` 璋冪敤鐪熷疄 LLM锛岃緭鍑?`{"knowledge":[...]}`锛堢‖瑕佹眰姣忔潯閮芥湁 `source_turn_ids`锛夈€?
    - 娴嬭瘯閿佸畾锛氫笌 `benchmark/v2/prompts/tkg_knowledge_extractor_system_prompt_v1.txt` 淇濇寔涓€鑷达紝闃叉 drift銆?
  - 鏇存柊锛歚modules/memory/session_write.py`
    - 榛樿鎶藉彇鍣ㄤ粠 `fact_extractor_dialog_v1` 鍒囨崲涓?TKG knowledge extractor锛?
      - `llm_policy=require` 涓旀棤 LLM 閰嶇疆鏃跺け璐ュ苟鍐?failed marker锛堜繚鎸佲€滆鐭ュ眰鍏ュ彛鈥濈殑閾佸緥锛夈€?
    - 绉婚櫎鏃т富璺緞锛?
      - 涓嶅啀鏋勯€?Step1 records锛?
      - 涓嶅啀璋冪敤 `dialog_text_pipeline_v1.build_entries_and_links(...)` 鐢熸垚 legacy events/timeslice/fact 鐨?entries+links锛?
      - 涓嶅啀鍚?`store.write(...)` 浼?links锛堥伩鍏嶈Е鍙戞棫鑼冨紡 graph merge锛夈€?
    - 鏂颁富璺緞锛圱KG-first锛夛細
      - `build_dialog_graph_upsert_v1(...)` 鐢熸垚 `GraphUpsertRequest`锛圗vent/UtteranceEvidence/Knowledge/...锛夛紱
      - `build_dialog_tkg_utterance_index_entries_v1(...)` 鐢熸垚 utterance 鍚戦噺绱㈠紩锛坄source="tkg_dialog_utterance_index_v1"`锛夛紱
      - 閫氳繃 `store.graph_upsert_v0(...)` 鍐欏叆 TKG 涓诲浘锛堥粯璁ゅ紑鍚紱`graph_policy=best_effort/require` 鍙帶锛夛紱
      - 閫氳繃 `store.write(...)` 浠呭啓鍏ュ悜閲忕浉鍏虫潯鐩紙facts index + utterance index + marker锛夛紝涓嶅啓 legacy graph links銆?
    - 鍚戝悗鍏煎锛?
      - 浠嶅啓鍏?鈥渇act/knowledge index entries鈥?涓?`MemoryEntry(kind="semantic")`锛宍source="locomo_text_pipeline"`锛?
        浠ヤ繚鎸?`dialog_v1` 鐨?`fact_search` 鍙ｅ緞涓庢寚鏍囪绠椾笉婕傜Щ锛?
      - marker 浠嶄繚鐣?`fact_ids` 鐢ㄤ簬 `overwrite_existing` 鐨?stale 鍒犻櫎銆?
    - 鍏抽敭鍙潬鎬т慨澶嶏紙鍧戝繀椤诲～锛?
      - **Marker 骞傜瓑鎬у繀椤讳弗鏍?*锛氫紭鍏堜娇鐢?`store.get(marker_id)`锛堟柊澧?`MemoryService.get(...)`锛夊仛鈥滄寜 ID 绮剧‘璇诲彇鈥濓紝閬垮厤 ANN search 鐨?scope fallback 鎶婂埆鐨?session marker 璇懡涓紝瀵艰嚧 `skipped_existing` 鍋囬槼鎬с€?
      - **Fact/Knowledge UUID 蹇呴』绋冲畾**锛氬啓鍏?fact 鍚戦噺鏉＄洰鏃讹紝寮哄埗灏嗘娊鍙栫粨鏋滅殑 `sample_id/source_sample_id` 褰掍竴涓?`session_id`锛岄伩鍏?LLM 杈撳嚭缂哄瓧娈靛鑷?fact UUID 婕傜Щ/鍐茬獊锛岃繘鑰屾薄鏌?overwrite 鍒犻櫎涓庤法 session 鍘婚噸銆?
      - **graph_policy=require 鐨勫崐鎴愬姛鐘舵€佹敹鍙?*锛氳皟鏁撮『搴忎负鈥滃厛 `graph_upsert_v0`锛屽悗鍐欏悜閲忊€濓紝纭繚 require 妯″紡涓嬪浘鍐欏叆澶辫触鏃朵笉浼氱暀涓?vector-only 鐨勮剰鐘舵€併€?
      - **overwrite_existing 鐨勫垹闄ゅ欢鍚?*锛氫粎鍦ㄦ柊鍐欏叆璺緞瀹屾垚鍚庡啀鍒犻櫎 stale fact ids锛岄伩鍏嶅け璐ヨ矾寰勫厛鍒犲悗鍐欓€犳垚鏁版嵁涓㈠け銆?

- 娴嬭瘯锛圱est锛?
  - prompt 瀵归綈锛?
    - `python -m pytest -q modules/memory/tests/unit/test_dialog_tkg_knowledge_extractor_prompt_alignment.py`
  - session_write 鍥炲綊锛?
    - `python -m pytest -q modules/memory/tests/unit/test_session_write_api.py`
    - `python -m pytest -q modules/memory/tests/unit/test_session_write_graph_upsert.py`
    - `python -m pytest -q modules/memory/tests/unit/test_session_write_llm_required.py`
    - 鏂板瑕嗙洊锛?
      - `modules/memory/tests/unit/test_session_write_api.py::test_session_write_fact_ids_are_scoped_by_session_id_even_without_sample_id`

- 缁撹锛圖one锛?
  - `session_write` 鍐欏叆渚у凡鍒囨崲涓?TKG-first锛氶粯璁?LLM 鎶藉彇璁ょ煡灞?鈫?鍐?TKG 涓诲浘 + 鍚戦噺绱㈠紩锛?
  - 鏃?Memory 鍥炬瀯閫犱笉鍐嶄綔涓轰富璺緞锛屽噺灏戜笌 TKG schema 骞跺瓨鏃剁殑涓嶇‘瀹氭€э紱
  - 浠嶄繚鐣欏繀瑕佺殑鍚戝悗鍏煎锛坄fact_search` source 鍙ｅ緞 + overwrite marker 璇箟锛夛紝涓嶇牬鍧忔棦鏈夋绱笌璇勬祴銆?

---

## 29. Patch锛歝onv-26 瀹炴祴妫€楠岃剼鏈?+ 澶?session 涓婁笅鏂囧榻愶紙2025-12-18锛?

- 鍔ㄦ満锛圵hy锛?
  - 涓嬩竴姝ラ獙鏀舵槸鈥滅敤 `memory.session_write(...)` + `memory.retrieval(...)` 鎶?LoCoMo `conv-26` 鍏ㄩ噺璺戜竴閬嶁€濓紝杩欐槸瀵归綈鏈€鍏抽敭鐨勫疄娴嬮棴鐜€?
  - 浣?`conv-26` 鏄 session锛堟暟鍗佷釜 session锛夋暟鎹細LLM 鎶藉彇 prompt 鐨勪笂涓嬫枃鏍煎紡銆佹瘡涓?session 鐨?reference time銆佷互鍙婂娆¤皟鐢ㄧ殑鍒嗗潡绛栫暐閮藉繀椤讳笌 benchmark 鍙ｅ緞涓€鑷达紝鍚﹀垯缁撴灉涓嶅彲瀵规瘮銆佷篃寰堥毦瀹氫綅鍋忓樊鏉ユ簮銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/session_write.py`
    - `turns` 褰掍竴鍖栧寮猴細鏀寔 `session_idx/session_date_time/blip_caption` 閫忎紶锛?
    - 鑻ュ瓨鍦?`blip_caption` 涓旀鏂囨湭鍖呭惈 `[Image:`锛屽垯鎸?benchmark 绾﹀畾鎷兼帴锛歚... [Image: <caption>]`銆?
  - `modules/memory/application/knowledge_extractor_dialog_tkg_v1.py`
    - `build_dialogue_context(...)` 鍗囩骇涓?**澶?session** 鏍煎紡锛屽苟鎸?benchmark 瑙勫垯灏?`session_date_time` 褰掍竴涓?`YYYY-MM-DD HH:MM`锛?
    - 榛樿鍚敤 **鎸?session 鍒嗗潡鎶藉彇**锛堥伩鍏嶈秴闀夸笂涓嬫枃锛夛細閫氳繃鐜鍙橀噺 `MEMORY_DIALOG_TKG_EXTRACT_SESSIONS_PER_CALL` 鎺у埗锛堥粯璁?4锛夛紝澶氭 LLM 璋冪敤鍚庡仛绋冲畾鍘婚噸鍚堝苟锛坘ey=statement+source_turn_ids锛夈€?
  - `modules/memory/scripts/e2e_dialog_conv26_session_write_and_retrieval.py`
    - 绔埌绔剼鏈細鍐欏叆渚ц皟鐢?`session_write`锛堢湡瀹?LLM 鎶藉彇 + TKG upsert + 鍚戦噺绱㈠紩锛夛紝妫€绱晶璋冪敤 `retrieval(strategy="dialog_v1", backend="tkg")`锛?
    - 杈撳嚭瀵归綈 benchmark 鐨?`results_*.jsonl`锛屽苟棰濆鐢熸垚锛?
      - `aggregate_*.json`锛氭寜浠诲姟锛圠1/L2/L3/鈥︼級鑱氬悎 accuracy锛圝udge 浜屽厓鍙ｅ緞锛夛紱
      - `report_*.md`锛氫究浜庝汉宸ュ揩閫熷畾浣嶉棶棰橈紱
      - latency 缁熻锛歸rite/retrieval/qa/total + per-api锛坒act_search/trace/utterance_search/tkg_explain/rerank锛夈€?
    - 榛樿琛屼负涓?benchmark 鑴氭湰涓€鑷达細鍚姩鏃舵竻鐞?`HTTP(S)_PROXY/ALL_PROXY` 绛変唬鐞嗙幆澧冨彉閲忥紝閬垮厤 Judge锛坥penai+httpx锛夊湪 SOCKS 浠ｇ悊涓嬪洜缂哄皯 `socksio` 鐩存帴宕╂簝锛涘纭渶浠ｇ悊鍙紶 `--keep-proxies`銆?
  - `modules/memory/application/graph_service.py`
    - 褰?`ttl_default_days<=0`锛堟湭鍚敤 TTL 榛樿鍊硷級鏃讹紝浠嶄负鎵€鏈夊啓鍏ヨ妭鐐硅ˉ榻愪竴涓ǔ瀹氱殑 `expires_at=9999-01-01`锛堜粎鍦ㄧ己澶辨椂锛夛紝閬垮厤 Neo4j 鍦ㄦ煡璇㈤樁娈靛 `expires_at` 杞繃婊ゆ椂鍒峰睆 `UnknownPropertyKeyWarning`銆?

- 娴嬭瘯锛圱est锛?
  - 涓婁笅鏂囨牸寮忛攣瀹氾細
    - `python -m pytest -q modules/memory/tests/unit/test_dialog_tkg_knowledge_extractor_context_alignment.py` 鈫?**passed**
      - 浠?`conv-26` 鐨勫墠涓ゆ session 涓烘牱鏈紝鏂█ `build_dialogue_context` 涓?benchmark v2 鐨?`_build_context` 瀛楃绾т竴鑷达紙鐢ㄦ湰鍦伴暅鍍忓疄鐜伴伩鍏?benchmark script 鐨勭浉瀵瑰鍏ラ棶棰橈級銆?
  - 鍥炲綊锛?
    - `python -m pytest -q modules/memory/tests/unit/test_session_write_api.py modules/memory/tests/unit/test_retrieval_dialog_v1.py` 鈫?**passed**
    - TTL/soft-filter 鍣０鎺у埗锛?
      - `python -m pytest -q modules/memory/tests/unit/test_graph_ttl_defaults.py modules/memory/tests/unit/test_graph_soft_ttl_filters.py` 鈫?**passed**

- 缁撹锛圖one锛?
  - `conv-26` 鐨勨€滃啓鍏モ啋妫€绱⑩啋Judge鈫掔粺璁♀€濆疄娴嬪叆鍙ｅ凡鍏峰锛氫笉鏀?API锛屽彧閫氳繃澶栭儴鑴氭湰瀹屾垚 benchmark 椋庢牸杈撳嚭涓庡垎甯冪粺璁★紱
  - 澶?session 涓婁笅鏂囨牸寮忎笌 reference time 瑙勫垯宸查攣姝伙紝閬垮厤 drift锛涘悗缁彧闇€瑕佸湪鐪熷疄鐜杩愯鑴氭湰鍗冲彲鑾峰緱鍙姣旂殑缁撴灉涓庡畾浣嶇嚎绱€?

---

## 30. Patch锛氬幓闄ゅ鍏ユ椂鍓綔鐢?+ HTTP 绔彛寮傛鍖栵紙2025-12-19锛?

- 鍔ㄦ満锛圵hy锛?
  - 鏈嶅姟妯″潡瀵煎叆鍗冲垵濮嬪寲 DB/缃戠粶杩炴帴锛岀牬鍧忓彲娴嬫€т笌閮ㄧ讲鍙帶鎬э紱
  - `asyncio.to_thread(asyncio.run(...))` 鏄祵濂椾簨浠跺惊鐜殑鍧忓懗閬擄紝浼氬紩鍙戦€€鍑?绾跨▼娓呯悊闂锛?
  - `HttpMemoryPort` 鐢ㄥ悓姝?`requests` 鍖呰９寮傛鎺ュ彛锛屽甫鏉ョ嚎绋嬮樆濉炰笌娴嬭瘯涓嶇ǔ瀹氾紱
  - 瀵硅瘽鏂囨湰娴佹按绾挎湭鍐欏叆 `tenant_id`锛岀绾?鑴氭湰璺緞瀹规槗涓㈢鎴疯竟鐣屻€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - 寮曞叆 LazyProxy 涓庡欢杩熷垵濮嬪寲锛氶娆¤姹傛墠鍒涘缓 `MemoryService/GraphService/EquivStore`锛?
    - `runtime_config` 鏀逛负鎸夐渶鍔犺浇锛岄伩鍏?import 鏃舵薄鏌擄紱
    - 鍚姩闃舵鏀逛负鍚庡彴 best-effort `ensure_schema_v0`锛岀Щ闄?import-time 杩炴帴鍓綔鐢ㄣ€?
  - `modules/memory/infra/neo4j_store.py`
    - 鍘婚櫎鏋勯€犲嚱鏁板唴鐨?schema 鍒濆鍖栵紱鍏紑 `ensure_schema_v0()` 鏄惧紡璋冪敤鍏ュ彛銆?
  - `modules/memory/infra/qdrant_store.py`
    - `ensure_collections` 鎷嗕负 sync 瀹炵幇 + `asyncio.to_thread` 鍖呰锛岄伩鍏嶅祵濂?loop銆?
  - `modules/memory/adapters/http_memory_port.py`
    - 鍒囨崲鍒?`httpx.AsyncClient`锛岀Щ闄ょ嚎绋嬪寘瑁咃紱鏂板 `close()` 渚夸簬涓诲姩閲婃斁杩炴帴銆?
  - `modules/memory/domain/dialog_text_pipeline_v1.py`
    - 瀵?event/timeslice/fact 鐨?metadata 琛ラ綈 `tenant_id`锛岄伩鍏嶇绾垮啓鍏ヤ涪绉熸埛杈圭晫銆?
  - 娴嬭瘯鏇存柊
    - `modules/memory/tests/unit/test_http_memory_port_adapter.py` 浣跨敤 `httpx.MockTransport`锛?
    - `modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py` 琛ラ綈 `metadata.tenant_id` 瀵归綈鏂█銆?
    - 寮傛娴嬭瘯缁熶竴鏀逛负 `pytest.mark.anyio`锛岀Щ闄?`pytest.ini` 鐨?`asyncio_mode` 閰嶇疆锛?
    - `modules/memory/tests/conftest.py` 鍥哄畾 `anyio_backend="asyncio"`锛岄伩鍏?trio 渚濊禆銆?

- 娴嬭瘯锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_http_memory_port_adapter.py`
  - `pytest -q modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py`
  - `UV_CACHE_DIR=.uv-cache uv run pytest modules/memory/tests/unit/test_edge_expansion_config.py modules/memory/tests/unit/test_edit_safety.py modules/memory/tests/unit/test_event_publish_on_write.py modules/memory/tests/unit/test_graph_scope_filter.py modules/memory/tests/unit/test_link_whitelist.py modules/memory/tests/unit/test_metrics_histogram.py modules/memory/tests/unit/test_object_search.py modules/memory/tests/unit/test_runtime_config_hot_update.py modules/memory/tests/unit/test_speech_and_anchor.py modules/memory/tests/unit/test_timeline_summary.py modules/memory/tests/unit/test_http_memory_port_adapter.py modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py -q`

- 缁撹锛圖one锛?
  - 鏈嶅姟瀵煎叆涓嶅啀瑙﹀彂 DB/HTTP 杩炴帴涓庣储寮曞垱寤猴紱鍚姩涓庤繍缁磋涓哄彲鎺э紱
  - HTTP 绔彛 API 鐪熸寮傛鍖栵紝娴嬭瘯绋冲畾鎬ф彁鍗囷紱
  - anyio 鍚庣鍥哄畾涓?asyncio锛岄伩鍏?trio 缂哄け瀵艰嚧鐨勫崟娴嬪け璐ワ紱
  - 瀵硅瘽鏂囨湰娴佹按绾胯ˉ榻愮鎴峰厓鏁版嵁锛屽噺灏戣法绉熸埛姹℃煋椋庨櫓銆?

---

## 31. Patch锛欵2E Judge 閰嶇疆浠?`memory.config.yaml` 璇诲彇锛?025-12-19锛?

- 鍔ㄦ満锛圵hy锛?
  - E2E 鑴氭湰杩囧幓鍙兘浠庣幆澧冨彉閲忔瀯閫?Judge锛屽鑷粹€滃悓涓€濂楀璇濅笌妫€绱㈤摼璺€濆湪涓嶅悓鏈哄櫒涓婂嚭鐜颁笉鍙帶宸紓锛堝挨鍏舵槸 Judge 妯″瀷/鍚庣涓嶄竴鑷存椂锛夈€?
  - 鎴戜滑闇€瑕佹妸 Judge 涓?Memory 鐨?LLM 閫夋嫨缁熶竴鍒板悓涓€涓厤缃叆鍙ｏ紝鎵嶈兘鎶娾€滈摼璺樊寮傗€濆拰鈥滄ā鍨嬪樊寮傗€濇媶寮€鐪嬨€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/scripts/e2e_dialog_conv26_session_write_and_retrieval.py`
    - 鏂板 `build_judge_from_memory_config()`锛氫紭鍏堣鍙?`modules/memory/config/memory.config.yaml` 鐨?`memory.llm.judge`锛?
    - 鑻ラ厤缃己澶?鏋勯€犲け璐ワ紝鎵嶅洖閫€鍒?`create_judge_from_env()`锛堜繚鎸佸悜鍚庡吋瀹癸紝閬垮厤鐮村潖鐜版湁杩愯鏂瑰紡锛夈€?
  - `modules/memory/config/memory.config.yaml`
    - 淇濇寔涓?benchmark v2 榛樿鍙ｅ緞涓€鑷达細`extract=google/gemini-2.5-flash`銆乣qa=qwen-plus`銆乣judge=google/gemini-2.5-flash-lite`銆?

- 鑷锛圱est锛?
  - 璇硶妫€鏌ワ細
    - `python -m py_compile modules/memory/scripts/e2e_dialog_conv26_session_write_and_retrieval.py` 鈫?**passed**

---

## 32. Patch锛氬疄浣撴椂闂寸嚎钀藉湴锛?graph/v0/entities/{id}/timeline锛夛紙2025-12-23锛?

- 鍔ㄦ満锛圵hy锛?
  - `/graph/v0/entities/{id}/timeline` 鐩存帴 500锛坰tore 鏂规硶绌哄疄鐜帮級锛屽墠绔?璋冭瘯鎺ュ彛涓嶅彲鐢ㄣ€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/neo4j_store.py`
    - `query_entity_timeline` 琛ュ叏锛氭寜 `Evidence -> Entity` + `UtteranceEvidence -> Entity` 鎷夊彇鏃堕棿绾挎潯鐩紱
    - 杩斿洖瀛楁缁熶竴涓?`{segment_id, source_id, t_media_start, t_media_end, evidence_id, ...}`锛屽苟鏍囨敞 `kind`銆?
  - 鍗曟祴鏂板锛?
    - `modules/memory/tests/unit/test_neo4j_entity_timeline.py`锛團ake driver 鍚堝苟 evidence + utterance锛?

- 娴嬭瘯锛圱est锛?
  - `UV_CACHE_DIR=.uv-cache uv run pytest modules/memory/tests/unit/test_neo4j_entity_timeline.py -q`
    - 缁撴灉锛? passed锛坄joblib` 鏉冮檺璀﹀憡锛屼笉褰卞搷缁撴灉锛?

---

## 33. Patch锛氭竻鐞?build_event_relations 姝讳唬鐮侊紙2025-12-23锛?

- 鍔ㄦ満锛圵hy锛?
  - `build_event_relations` 灏鹃儴娈嬬暀涓€娈典笉鍙揪鐨勬煡璇唬鐮侊紝涓斿紩鐢ㄦ湭瀹氫箟 `entity_id`锛屾綔鍦ㄧ淮鎶ら闄┿€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/neo4j_store.py`
    - 鍒犻櫎 `build_event_relations` 鏈熬鐨勬浠ｇ爜鍧楋紙Evidence/Entity 鏌ヨ锛夈€?

- 娴嬭瘯锛圱est锛?
  - `UV_CACHE_DIR=.uv-cache uv run pytest modules/memory/tests/unit/test_graph_event_relations.py -q`
    - 缁撴灉锛? passed锛坄joblib` 鏉冮檺璀﹀憡锛屼笉褰卞搷缁撴灉锛?

---

## 34. Patch锛氫簨浠惰瘉鎹ˉ榻愯闊宠瘉鎹?+ 鎸?source_id 娓呯悊锛?025-12-25锛?

- 鍔ㄦ満锛圵hy锛?
  - 浜嬩欢璇︽儏鏃犳硶瀹氫綅鍒板叿浣撹闊崇墖娈碉紝鍓嶇鍙兘鐢?speaker 閲囨牱锛屽鑷撮煶棰戦敊閰嶃€?
  - Demo 閲嶅 /ingest 浼氱疮绉浘鏁版嵁锛岄渶瑕佹寜 `source_id` 娓呯悊銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/neo4j_store.py`
    - `query_event_evidence` 澧炲姞 `UtteranceEvidence -> Evidence` 璇煶璇佹嵁鏀堕泦骞跺幓閲嶅悎骞躲€?
    - 鏂板 `purge_source`锛氬垹闄ゆ寚瀹?`source_id` 鐨?segments/events/utterances/evidences/timeslices/knowledge锛屽彲閫夋竻鐞嗗鍎垮疄浣?鍦扮偣銆?
  - `modules/memory/application/graph_service.py`
    - 鏂板 `purge_source` 闂ㄩ潰鏂规硶锛屾竻绌?explain 缂撳瓨銆?
  - `modules/memory/api/server.py`
    - 鏂板 `/graph/v0/admin/purge_source`锛堢鍚嶄繚鎶わ級骞跺姞鍏?mutation 閫熺巼闄愬埗璺緞銆?
  - `modules/memory/tests/unit/test_graph_api_endpoints.py`
    - 鏂板 purge endpoint 鍗曟祴鍏ュ彛锛堣繍琛岄渶渚濊禆 FastAPI TestClient锛夈€?

- 娴嬭瘯锛圱est锛?
  - `MEMORY_STARTUP_ENSURE_GRAPH_SCHEMA=false MEMORY_STARTUP_ENSURE_COLLECTIONS_TIMEOUT_S=0 MEMORY_STARTUP_ENSURE_GRAPH_SCHEMA_TIMEOUT_S=0 UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memory/tests/unit/test_graph_api_endpoints.py -k purge --maxfail=1 -vv`
    - 缁撴灉锛氭湰鍦拌繍琛屽崱鍦?TestClient锛團astAPI lifespan锛夛紝宸蹭腑姝紱闇€鍚庣画鎺掓煡鎴栧湪 CI 鐜楠岃瘉銆?

---

## 35. Patch锛氫簨浠跺垪琛ㄨˉ榻?action/type/relations锛?025-12-26锛?

- 鍔ㄦ満锛圵hy锛?
  - L1/L2 鏌ヨ涓庡墠绔揩閫熼棶棰樹緷璧?`Event.action/event_type` 涓?`NEXT_EVENT` 閾捐矾锛屼絾 `/graph/v0/events` 鏈繑鍥炶繖浜涘瓧娈点€?
  - 缂哄皯 relations 浼氬鑷?UI 鏃犳硶鏋勫缓 `NEXT_EVENT` 杈癸紝L2 闂鏃犳硶鎺ㄦ柇銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/neo4j_store.py`
    - `query_events` 杩斿洖 `event_type/action/actor_id` 骞舵惡甯?`relations`锛圢EXT_EVENT/CAUSES 鐩爣浜嬩欢锛夈€?
  - `modules/memory/tests/unit/test_graph_query_events_fields.py`
    - 鏂板鍗曟祴楠岃瘉 action/type/relations 鐨勫簭鍒楀寲銆?

- 娴嬭瘯锛圱est锛?
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memory/tests/unit/test_graph_query_events_fields.py`
    - 缁撴灉锛? passed銆?

---

## 36. Patch锛氫慨澶?events 鍒楄〃涓㈣鍥炲綊锛?025-12-26锛?

- 鍔ㄦ満锛圵hy锛?
  - `query_events` 杩藉姞 `relations` 鍚庯紝`items.append` 閿欒缂╄繘瀵艰嚧鍙繑鍥炴渶鍚庝竴鏉′簨浠躲€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/neo4j_store.py`
    - 灏?`items.append(data)` 绉诲洖寰幆鍐咃紝鎭㈠澶氳杩斿洖銆?

- 娴嬭瘯锛圱est锛?
  - `UV_CACHE_DIR=.uv-cache PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -q modules/memory/tests/unit/test_graph_query_events_fields.py`
    - 缁撴灉锛? passed銆?
## 37. Patch锛歞ialog_v2 鍥捐氨璺敱 quickstart + 闆嗘垚鍥炲綊锛?025-12-20锛?

- 鍔ㄦ満锛圵hy锛?
  - dialog_v2 渚濊禆浜嬩欢鍚戦噺涓庡浘璋辫矾鐢憋紙E_event_vec/EN/T锛夛紝浣?quickstart 缂哄皯瀵瑰簲绔偣璇存槑锛?
  - 闇€瑕佷竴涓泦鎴愬眰娴嬭瘯楠岃瘉鈥滃浘璋卞厛鍙洖 + 鍚戦噺琛ヤ綅鈥濈殑骞惰璺緞鍦?MemoryService 涓婂彲璺戦€氥€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/docs/API_QUICKSTART_v2.md`
    - 澧炲姞 `/graph/v1/search`銆乣/graph/v0/entities/resolve`銆乣/graph/v0/timeslices/range` 鐨勬渶灏忚皟鐢ㄧず渚嬩笌杩斿洖璇存槑銆?
  - `modules/memory/tests/integration/test_dialog_v2_retrieval_integration.py`
    - 鏂板 dialog_v2 闆嗘垚娴嬭瘯锛歋tub graph store + InMemVectorStore锛岄獙璇?E_event_vec 淇濈暀涓?E_vec 琛ヤ綅銆?

- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/integration/test_dialog_v2_retrieval_integration.py` 鈫?**passed**

- 缁撹锛圖one锛?
  - dialog_v2 鐨勫浘璋辩鐐瑰湪 quickstart 涓湁浜嗘渶灏忕敤娉曪紱
  - 閫氳繃闆嗘垚娴嬭瘯閿佸畾鈥滃浘璋卞€欓€変繚鐣?+ 鍚戦噺琛ヤ綅鈥濈殑鍏抽敭琛屼负銆?

---

## 38. Patch锛歞ialog_v2 铻嶅悎绛栫暐淇锛圙raph Cap + RRF + Fact 璺敱锛夛紙2025-12-20锛?

- 鍔ㄦ満锛圵hy锛?
  - Graph-first 鍊掓帓鍙洖瀹规槗鍚炴帀鍊欓€夋睜锛屽鑷村悜閲?鐭ヨ瘑璺敱琚尋鍑猴紱
  - L2/L4 浠诲姟缂烘樉寮忔椂闂撮敋鏃讹紝蹇呴』渚濊禆 Knowledge/Fact 浣滀负鏃堕棿涓庡叧绯昏〃杩板叆鍙ｏ紱
  - 鍘熷鍒嗘暟鍔犳潈灏哄害涓嶄竴鑷达紝RRF 鏇寸ǔ瀹氥€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/retrieval.py`
    - dialog_v2 澧炲姞 `fact_search`锛圞nowledge/Fact 璺敱锛夊苟鏄犲皠鍒?event_id锛?
    - 寮曞叆 `graph_cap` 涓?RRF 铻嶅悎锛坄rrf_k`锛夛紝闄嶄綆鍊掓帓鍣０鍗犳瘮锛?
    - L2/L4 QA evidence 璁惧畾榛樿涓婇檺锛堥檷浣庡櫔澹板共鎵帮級銆?
  - `modules/memory/tests/unit/test_retrieval_dialog_v2.py`
    - 鏂板 fact 璺敱鍗曟祴锛岀‘淇?event_id 鏄犲皠鍙敤銆?

- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_retrieval_dialog_v2.py modules/memory/tests/integration/test_dialog_v2_retrieval_integration.py` 鈫?**passed**

- 缁撹锛圖one锛?
  - dialog_v2 鍊欓€夋睜涓嶄細琚?E_event_vec 鍏ㄩ噺鍚炴帀锛?
  - fact 璺敱杩涘叆鍊欓€夋睜锛屼负 L2/L4/L5 鎻愪緵璇箟鏃堕棿閿氱偣銆?

---

## 39. Patch锛歍KG 鐭ヨ瘑鎶藉彇鎻愮ず璇嶅寮猴紙Temporal Grounding 寮虹害鏉?+ One-shot锛夛紙2025-12-21锛?

- 鍔ㄦ満锛圵hy锛?
  - 鐜版湁鎶藉彇缁忓父婕忓～ `temporal_grounding`锛屽鑷?L2/L4 鏃堕棿鎺ㄧ悊璇佹嵁缂哄彛锛?
  - 闇€瑕侀€氳繃寮虹害鏉?+ one-shot 鏄庣‘鈥滄椂闂磋〃杈惧繀椤昏惤鍦扳€濈殑琛屼负銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/prompts/dialog_tkg_knowledge_extractor_system_prompt_v1.txt`
    - 澧炲姞 temporal grounding 寮虹害鏉熻鍒欎笌 one-shot 绀轰緥銆?
  - `benchmark/v2/prompts/tkg_knowledge_extractor_system_prompt_v1.txt`
    - 涓庣敓浜?prompt 鍚屾锛屼繚璇?benchmark 瀵归綈銆?

- 娴嬭瘯锛圱est锛?
  - 鏈繍琛岋紙浠呮枃妗堟洿鏂帮紝鍚庣画鍙繍琛?`python -m pytest -q modules/memory/tests/unit/test_dialog_tkg_knowledge_extractor_prompt_alignment.py`锛夈€?

- 缁撹锛圖one锛?
  - temporal grounding 杈撳嚭闂ㄦ鎻愰珮锛岄檷浣庘€滄湁鏃堕棿琛ㄨ揪鍗寸┖鏁扮粍鈥濈殑澶辫触鐜囥€?

---

## 40. Patch锛歍KG Knowledge 鍐欏叆淇濈暀 temporal_grounding/mentions锛?025-12-21锛?

- 鍔ㄦ満锛圵hy锛?
  - 鎶藉彇灞傚凡鐢熸垚 temporal_grounding/mentions锛屼絾鍥炬瀯寤洪樁娈典涪寮冿紝瀵艰嚧 L2/L4 鏃堕棿鎺ㄧ悊璇佹嵁缂哄彛銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/domain/dialog_tkg_graph_v1.py`
    - Knowledge.data 鍐欏叆 `temporal_grounding` 涓?`mentions`锛屼繚鎸佹娊鍙栬緭鍑哄畬鏁存€с€?

- 娴嬭瘯锛圱est锛?
  - 鏈繍琛岋紙閫昏緫瀛楁閫忎紶锛屽悗缁厤鍚堟娊鍙栬緭鍑烘墜鍔ㄦ牳鏌ワ級銆?

- 缁撹锛圖one锛?
  - Knowledge 鑺傜偣淇濈暀鏃堕棿閿氫俊鎭紝涓烘绱笌 QA 鏃堕棿绾︽潫鎻愪緵鍩虹銆?

---

## 41. Patch锛欵2E 鏃堕棿鎴充慨澶?+ QA Top30 + QA 妯″瀷鍒囨崲锛?025-12-20锛?

- 鍔ㄦ満锛圵hy锛?
  - `dialog_v2` 鐨?L2/L1 鍒嗘暟琚€滃啓鍏ユ椂闂存埑閿欒 + QA 璇佹嵁鎴柇鈥濈郴缁熸€ф嫋鍨紝瀵艰嚧瀹為獙缁撹涓嶅彲鐢紱
  - 闇€瑕佹彁渚涗竴涓€滆烦杩囧啓鍏モ€濈殑 rerun 妯″紡锛岀敤鍚屼竴浠?DB 鏁版嵁蹇€熷姣?QA/Prompt 鏀瑰姩鐨勫奖鍝嶃€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/scripts/e2e_dialog_conv26_session_write_and_retrieval.py`
    - 澶嶇敤 `modules/memory/domain/dialog_text_pipeline_v1.parse_datetime()`锛岄伩鍏嶈剼鏈唴閿欒姝ｅ垯瀵艰嚧鐨勬椂闂存埑鍥為€€锛?
    - 澧炲姞 `--skip-session-write`锛屽厑璁歌烦杩囨娊鍙栦笌鍐欏叆锛岀洿鎺ュ鐢ㄧ幇鏈?DB 鍋?retrieval+QA+judge 瀵规瘮銆?
  - `modules/memory/scripts/e2e_dialog_conv30_session_write_and_retrieval.py`
    - 鍚屾淇鏃堕棿瑙ｆ瀽骞跺鍔?`--skip-session-write`锛堜繚鎸佽剼鏈竴鑷存€э級銆?
  - `modules/memory/application/qa_dialog_v1.py`
    - QA prompt 璇佹嵁鏉℃暟涓婇檺浠?15 鎻愬崌鍒?30锛堢敤浜庢仮澶?baseline锛岄檷浣庘€済old 鍦?top30 浣嗕笉鍦?top15鈥濈殑绯荤粺鎬уけ璐ワ級銆?
  - `modules/memory/config/memory.config.yaml`
    - QA 妯″瀷鍒囨崲涓?`dashscope/qwen-flash`锛堥渶瑕?`DASHSCOPE_API_KEY` 鎴?`QWEN_API_KEY`锛夈€?

- 娴嬭瘯锛圱est锛?
  - `python -m py_compile`锛堣鏈鏀瑰姩鏂囦欢锛夆啋 棰勬湡閫氳繃
  - `pytest -q modules/memory/tests/unit/test_dialog_qa_prompt_alignment.py` 鈫?瑕嗙洊 QA Top30 鎴柇
  - `pytest -q modules/memory/tests/unit/test_dialog_text_pipeline_alignment.py` 鈫?瑕嗙洊 LoCoMo datetime 瑙ｆ瀽

- 缁撹锛圖one锛?
  - E2E 鍐欏叆鏃堕棿鎴充笉鍐嶈閿欒鍥為€€鍒伴粯璁ゆ椂闂达紱
  - QA 绔兘鐪嬪埌 top30 璇佹嵁锛宐aseline 鏇村彲淇★紱
  - rerun 鍙互閫夋嫨璺宠繃鍐欏叆锛屼究浜庡仛鈥滃彧鍙?QA/Prompt鈥濈殑鍙瘮瀹為獙銆?

---

## 42. Patch锛歈A 鍒囨崲 OpenRouter grok + dialog_v2 鍊欓€変簨浠?ID 鍚堝苟涓庡璺懡涓姞鍒嗭紙2025-12-21锛?

- 鍔ㄦ満锛圵hy锛?
  - L1 閿欓閲屽瓨鍦ㄢ€済old 宸插湪 top30 浣?QA 绛旈敊鈥濆拰鈥滃璺绱㈠懡涓悓涓€浜嬩欢鍗存棤娉曞湪鍊欓€夋睜鍐呭悎骞垛€濈殑闂锛?
  - 鍏堝仛鏈€灏忓彉鍔細涓嶆敼 prompt銆佷笉鏀?topK/鍊欓€夋睜澶у皬锛屽彧楠岃瘉鏇村己 QA 妯″瀷涓庝簨浠?ID 鍚堝苟鑳藉惁甯︽潵绋冲畾澧炵泭銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/config/memory.config.yaml`
    - QA 妯″瀷鍒囨崲涓?`openrouter/x-ai/grok-4.1-fast`锛堥渶瑕?`OPENROUTER_API_KEY`锛夈€?
  - `modules/memory/retrieval.py`
    - `dialog_v2`锛氬閫昏緫浜嬩欢 ID锛坄conv-xx_Dy_z`锛変笌 TKG event id锛圲UID锛夊仛 canonicalization 鍚堝苟锛岄伩鍏嶅璺懡涓椂鍊欓€夊垎瑁傦紱
    - `dialog_v2`锛氭柊澧炩€滃璺懡涓姞鍒嗏€?`_multi_bonus`锛堥粯璁ゆ潈閲?`multi=0.03`锛夛紝璁╁璺懡涓殑浜嬩欢鎺掑簭鏇撮潬鍓嶏紱
    - explain 闃舵濮嬬粓浣跨敤 `tkg_event_id` 璋冪敤鍥炬帴鍙ｏ紝閬垮厤閫昏緫 ID 璇叆 explain銆?
  - `modules/memory/tests/unit/test_retrieval_dialog_v2.py`
    - 鏂板鍗曟祴锛氶獙璇侀€昏緫 ID 涓?TKG ID 鑳藉湪 dialog_v2 鍐呭悎骞讹紝涓?explain 浣跨敤 TKG id銆?

- 娴嬭瘯锛圱est锛?
  - `python -m pytest -q modules/memory/tests/unit/test_retrieval_dialog_v2.py` 鈫?**passed**

- 缁撹锛圖one锛?
  - QA 妯″瀷宸插垏鎹负 OpenRouter grok fast锛?
  - dialog_v2 鍊欓€夋睜鍐呯殑鈥滃悓浜嬩欢澶氳矾鍛戒腑鈥濊兘鍚堝苟骞惰幏寰楀皬骞呮帓搴忔彁鍗囷紝涓哄悗缁?L1 鍙洖/鎺掑簭璇婃柇鎻愪緵鏇村共鍑€鐨勫姣斿熀绾裤€?

---

## 43. Patch锛欵2E 骞跺彂璺戞壒锛?025-12-21锛?

- 鍔ㄦ満锛圵hy锛?
  - 绔埌绔瘎娴嬩富瑕佽€楁椂鍦?QA / Judge 鐨勮繙绔?LLM 璋冪敤锛屼覆琛屾墽琛屼細鎶?wall time 鎷夊緱闈炲父闀匡紱
  - 闇€瑕佷竴涓畝鍗曘€佸彲鎺х殑骞跺彂寮€鍏虫潵鎺㈡祴闄愭祦涓庢彁鍗囧悶鍚愶紙鍏堢敤 concurrency=20 璇曟帰锛夈€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/scripts/e2e_dialog_conv26_session_write_and_retrieval.py`
    - 鏂板鍙傛暟 `--concurrency`锛氱敤 asyncio semaphore 骞跺彂鎵ц姣忔潯 query 鐨?retrieval+QA锛屽苟灏?judge 鏀惧叆 `asyncio.to_thread` 閬垮厤闃诲 event loop锛?
    - 淇濇寔缁熻涓庤惤鐩樺湪鍗曢攣鍐咃紝閬垮厤骞跺彂鍐欐枃浠朵笌璁℃暟閿欎贡銆?
  - `modules/memory/tests/unit/test_e2e_locomo_helpers.py`
    - 鏂板杞婚噺鍗曟祴锛氳鐩?`_resolve_queries_path` / `_discover_sample_ids`锛岀‘淇?`--sample-id 0` 鐨勨€滃叏閲忔牱鏈彂鐜扳€濋€昏緫绋冲畾銆?

- 娴嬭瘯锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_e2e_locomo_helpers.py` 鈫?**passed**

- 浣跨敤锛圧un锛?
  - 璺宠繃鍐欏叆銆佸苟鍙?20锛堟帰娴嬮檺娴侊級锛?
    - `python -m modules.memory.scripts.e2e_dialog_conv26_session_write_and_retrieval --sample-id conv-26 --skip-session-write --concurrency 20 ...`

---

## 44. Patch锛歚retrieval()` 榛樿绛栫暐鍒囨崲涓?`dialog_v2`锛?025-12-21锛?

- 鍔ㄦ満锛圵hy锛?
  - 褰撳墠宸ョ▼涓荤嚎宸蹭互 `dialog_v2` 浣滀负榛樿妫€绱㈢瓥鐣ワ紙澶氳矾骞惰鍙洖 + 鍊欓€夋睜铻嶅悎 + explain锛夛紝缁х画榛樿 `dialog_v1` 浼氳璋冪敤鏂瑰湪鈥滀笉浼?strategy鈥濇椂鎷垮埌杩囨椂鍩虹嚎銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/retrieval.py`
    - `retrieval(..., strategy: str = "dialog_v2")`锛堥粯璁ょ瓥鐣ユ敼涓?v2锛?
  - `modules/memory/tests/unit/test_retrieval_dialog_v1.py`
    - 瀵规墍鏈?v1 娴嬭瘯鏄惧紡浼?`strategy="dialog_v1"`锛岄伩鍏嶆祴璇曚緷璧栭粯璁ゅ€笺€?
  - `modules/memory/docs/API_QUICKSTART_v2.md`
    - 鏇存柊绛惧悕绀轰緥榛樿 strategy 涓?`dialog_v2`銆?
  - `modules/memory/docs/RETRIEVAL_API_AND_WORKFLOW.md`
    - 鏇存柊鏂囨。锛氶粯璁ょ瓥鐣ヤ负 `dialog_v2`锛宍dialog_v1` 浣滀负 benchmark/鍥炲綊鍩虹嚎銆?

- 娴嬭瘯锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_retrieval_dialog_v1.py modules/memory/tests/unit/test_retrieval_dialog_v2.py` 鈫?**passed**

---

## 45. Patch锛氬澶?Python SDK `omem`锛堜細璇?commit + 瀵硅瘽 retrieval锛孒TTP 瀹㈡埛绔級锛?025-12-22锛?

- 鍔ㄦ満锛圵hy锛?
  - 寮€鍙戣€呴渶瑕佷竴涓ǔ瀹氥€佷綆蹇冩櫤璐熸媴鐨?Python SDK锛屾妸鈥滀細璇濇彁浜わ紙commit锛夆€濅笌鈥滃璇濆彫鍥烇紙retrieval锛夆€濅袱鏉￠珮闃堕摼璺洿鎺ュ鎺ュ埌鍚庣鏈嶅姟锛?
  - SDK 蹇呴』浠?HTTP 鏂瑰紡宸ヤ綔锛堥潰鍚戣繙绋?Memory 鏈嶅姟锛夛紝閬垮厤 in-proc 渚濊禆涓庨儴缃茶€﹀悎锛?
  - 瀵瑰 import name 鍥哄畾涓?`omem`锛堝叏灏忓啓锛夛紝浣滀负闀挎湡绋冲畾鐨勭敤鎴风┖闂村叆鍙ｃ€?

- 瀹炵幇锛圵hat锛?
  - `omem/__init__.py`
    - 鍥哄畾瀵瑰瀵煎嚭锛歚MemoryClient` / `SessionBuffer` / `CommitHandle` 涓庣被鍨嬫ā鍨嬨€?
  - `omem/types.py`
    - 瀹氫箟 SDK 渚хǔ瀹氳緭鍏?鐘舵€佹ā鍨嬶細`CanonicalTurnV1`銆乣JobStatusV1`銆乣SessionStatusV1`銆?
  - `omem/client.py`
    - `MemoryClient`锛氬皝瑁?HTTP 璋冪敤涓庨粯璁?headers锛坄X-Tenant-ID`銆佸彲閫?`X-API-Token`锛夛細
      - `POST /ingest/dialog/v1`锛坈ommit锛?
      - `GET /ingest/jobs/{job_id}`锛坰tatus锛?
      - `GET /ingest/sessions/{session_id}`锛坈ursor/status锛?
      - `POST /retrieval/dialog/v2`锛坉ialog_v2 retrieval锛?
    - `SessionBuffer`锛氭湰鍦?`append_turn` 绱Н turns锛宍commit()` 浠呭彂閫佸閲?turns锛堝熀浜?cursor锛夛紝鏀寔 `sync_cursor_from_server()`銆?
  - `pyproject.toml`
    - `tool.setuptools.packages.find.include` 澧炲姞 `omem*`锛岀‘淇濆澶栧寘鍙鎵撳寘鍙戝竷銆?

- 娴嬭瘯锛圱est锛?
  - `modules/memory/tests/unit/test_omem_sdk_http.py`
    - 鐢?`httpx.MockTransport` 瑕嗙洊锛?
      - commit 璋冪敤 `/ingest/dialog/v1` + headers 娉ㄥ叆锛?
      - commit 澧為噺鍙戦€侊紙cursor 鐢熸晥锛夛紱
      - retrieval 璋冪敤 `/retrieval/dialog/v2`锛?
      - session cursor sync 鍚?turn_id 閫掑姝ｇ‘銆?
  - `pytest -q modules/memory/tests/unit/test_omem_sdk_http.py` 鈫?**passed**

---

## 46. Patch锛氭柊澧?ingest/retrieval 楂橀樁 HTTP 绔偣锛圫DK 瀵规帴闈級锛?025-12-22锛?

- 鍔ㄦ満锛圵hy锛?
  - SDK 宸茬‘瀹氫互 `omem` 瀵瑰鎻愪緵锛屽苟榛樿瀵规帴 `POST /ingest/dialog/v1` 涓?`POST /retrieval/dialog/v2`锛?
  - 褰撳墠 `server.py` 鍙湁搴曞眰 `/search` `/write` 绛夌鍙ｏ紝缂哄皯楂橀樁閾捐矾鐨?HTTP 鍏ュ彛锛?
  - 闇€瑕佹妸 in-proc 鐨?`session_write(...)` 涓?`retrieval(...)` 鏄惧紡鏆撮湶涓虹増鏈寲绔偣銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/ingest_jobs.py`
    - 鏂板鍐呭瓨鍨?`IngestJobStore`锛氳褰?job 鐘舵€併€乻ession cursor銆乧ommit 骞傜瓑绱㈠紩銆?
  - `modules/memory/api/server.py`
    - 鏂板绔偣锛?
      - `POST /ingest/dialog/v1`
      - `GET /ingest/jobs/{job_id}`
      - `GET /ingest/sessions/{session_id}`
      - `POST /retrieval/dialog/v2`
    - `POST /ingest/dialog/v1`锛?
      - 鎺ュ彈 `turns`锛屽啓鍏?job store 鍚庡紓姝ヨЕ鍙?`session_write(...)`锛?
      - 榛樿 `llm_policy=require`锛屽け璐ヨ繘鍏?`STAGE3_FAILED` 骞舵寜閫€閬块噸璇曘€?
    - `POST /retrieval/dialog/v2`锛?
      - 鐩存帴璋冪敤 `retrieval(..., strategy="dialog_v2")`锛屽苟鍙楅珮鎴愭湰鐔旀柇/瓒呮椂淇濇姢銆?
    - 鏂板鐔旀柇鍣?key锛歚retrieval`
    - 灏?`/ingest/dialog/v1` 绾冲叆 mutation 璺緞锛堥檺娴?鍐欑鍚嶇瓥鐣ヤ竴鑷达級

- 娴嬭瘯锛圱est锛?
  - `modules/memory/tests/unit/test_ingest_retrieval_endpoints.py`
    - 閫氳繃 monkeypatch 鍏抽棴 auth銆佺鐢ㄥ悗鍙颁换鍔★紝楠岃瘉绔偣鍙敤涓?job/session 鐘舵€佹纭紱
    - 楠岃瘉 `/retrieval/dialog/v2` 閫忎紶鍙傛暟骞惰皟鐢ㄩ珮闃舵绱㈠嚱鏁般€?
  - `pytest -q modules/memory/tests/unit/test_ingest_retrieval_endpoints.py` 鈫?**passed**

---

## 47. Patch锛歩ngest job 鎸佷箙鍖栵紙SQLite锛変笌鍚姩閲嶈瘯鎭㈠锛?025-12-22锛?

- 鍔ㄦ満锛圵hy锛?
  - 涔嬪墠鐨?ingest job 浠呬负杩涚▼鍐呭瓨缁撴瀯锛屾湇鍔￠噸鍚細涓㈠け鐘舵€侊紝鏃犳硶婊¤冻鈥滈噸璇曠洿鍒版垚鍔熲€濈殑璇箟锛?
  - 闇€瑕佹妸 job/commit/session 鐘舵€佹寔涔呭寲锛屽苟鍦ㄦ湇鍔″惎鍔ㄦ椂鑷姩鎭㈠寰呴噸璇曚换鍔°€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/ingest_job_store.py`
    - 鏂板 SQLite 鎸佷箙鍖栧瓨鍌細
      - `ingest_jobs`锛坖ob 璇︽儏 + turns + 鐘舵€侊級
      - `ingest_session_state`锛坰ession 鏈€鏂扮姸鎬佷笌 cursor锛?
      - `ingest_commit_index`锛坰ession+commit_id 骞傜瓑绱㈠紩锛?
    - `sqlite_path` 榛樿锛歚modules/memory/outputs/ingest_jobs.db`锛堝彲鐢?`MEMORY_INGEST_JOB_DB_PATH` 瑕嗙洊锛夈€?
  - `modules/memory/application/ingest_jobs.py`
    - 搴旂敤灞?re-export锛岄殧绂昏皟鐢ㄨ矾寰勶紝閬垮厤涓婂眰鐩磋繛 infra銆?
  - `modules/memory/api/server.py`
    - ingest_store 鏀逛负 SQLite 鐗堟湰锛堟敮鎸佽惤鐩橈級锛?
    - 鍚姩鏃舵壂鎻?`RECEIVED/STAGE2_FAILED/STAGE3_FAILED/STAGE2_RUNNING/STAGE3_RUNNING`锛岃嚜鍔ㄩ噸鍚换鍔★紱
    - `create_job` 璁板綍 tenant/user_tokens/memory_domain/llm_policy锛岀‘淇濋噸鍚彲璋冨害銆?

- 娴嬭瘯锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_ingest_retrieval_endpoints.py` 鈫?**passed**

---

## 48. Patch锛歋tage2 浠峰€兼爣娉紙TurnMark + PinIntent锛夋帴鍏?ingest 绠＄嚎锛?025-12-22锛?

- 鍔ㄦ満锛圵hy锛?
  - Stage2 鏄噸鍨嬪啓鍏ョ殑鍏抽敭娌荤悊鐜妭锛氬湪杩涘叆鎶藉彇/寤哄浘鍓嶅 turns 鍋氫环鍊兼爣娉ㄤ笌杩囨护锛?
  - 蹇呴』钀藉湴 TurnMark/PinIntent 鐨勬暟鎹绾︿笌鏍￠獙閫昏緫锛岄伩鍏?LLM 鎶勫啓/姹℃煋銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/turn_mark_extractor_dialog_v1.py`
    - 鏂板 Stage2 鎶藉彇鍣紙LLM锛夛細TurnMark 杈撳嚭瑙ｆ瀽 + 涓ユ牸鏍￠獙锛?
    - 绋嬪簭鍖栫敓鎴?PinIntent锛堢敤鎴蜂富鍔ㄤ繚瀛橈級涓?kept turns锛?
    - 榛樿 TTL/forget_policy 浣跨敤纭紪鐮佺瓥鐣ワ紙涓嶄俊浠?LLM 杈撳嚭锛夈€?
  - `modules/memory/application/prompts/dialog_turn_mark_system_prompt_v1.txt`
    - Stage2 TurnMark 绯荤粺鎻愮ず锛堜弗鏍?JSON 杈撳嚭銆佹棤 text_exact锛夈€?
  - `modules/memory/infra/ingest_job_store.py`
    - job 鎸佷箙鍖栨柊澧?`stage2_marks`銆乣stage2_pin_intents` 瀛楁锛?
    - 澧炲姞 `update_stage2(...)` 浠ユ寔涔呭寲 Stage2 浜х墿銆?
  - `modules/memory/api/server.py`
    - ingest 浠诲姟涓彃鍏?Stage2锛?
      - `llm_policy=require` 鈫?Stage2 澶辫触鍒欒繘鍏ラ噸璇曪紱
      - `llm_policy=best_effort` 鈫?鏃?LLM 鏃朵娇鐢ㄢ€渒eep all鈥濆洖閫€锛?
    - PinIntent 鐢熸垚鍚庤拷鍔犱负 note 浜嬪疄鍐欏叆锛坄extra_facts`锛夈€?
  - `modules/memory/session_write.py`
    - 鏂板 `extra_facts` 鍙傛暟锛氱敤浜庢敞鍏?PinIntent note銆?

- 娴嬭瘯锛圱est锛?
  - `modules/memory/tests/unit/test_turn_mark_extractor_dialog_v1.py`
    - 瑕嗙洊 TurnMark 鏍￠獙銆乻pan 瑁佸壀銆丳inIntent 涓?note 鐢熸垚銆?
- `pytest -q modules/memory/tests/unit/test_turn_mark_extractor_dialog_v1.py` 鈫?**passed**

---

## 49. Patch锛歋tage3 鍙戝竷闂ㄦ帶锛坧ublished锛変笌妫€绱㈣繃婊わ紙2025-12-22锛?

- 鍔ㄦ満锛圵hy锛?
  - Stage3 鑻ュ啓鍏ヤ腑鏂紙鍥?鍚戦噺閮ㄥ垎鎴愬姛锛夛紝蹇呴』淇濊瘉鈥滃澶栦笉鍙鈥濓紝閬垮厤涓嶅畬鏁存暟鎹薄鏌撴绱紱
  - 闇€瑕佷竴涓渶灏忕殑鍙戝竷闂ㄦ帶锛坧ublished锛夋潵瀹炵幇骞傜瓑閲嶈瘯涓庡彲瑙佹€ч殧绂汇€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/contracts/memory_models.py`
    - `MemoryEntry.published` + `SearchFilters.published`锛?
  - `modules/memory/contracts/graph_models.py`
    - `Provenanced.published`锛岃 TKG 鑺傜偣/杈瑰彲鎸佷箙鍖栧彂甯冪姸鎬侊紱
  - `modules/memory/application/service.py`
    - 鎼滅储榛樿鍔?`published=True`锛堟帓闄ゆ樉寮?unpublished锛夛紱
    - 鏂板 `publish_entries(...)`锛屽彂甯冨悜閲?鍥捐妭鐐癸紱
  - `modules/memory/infra/qdrant_store.py`
    - `published` 杩囨护 + `set_published(...)` 鎵归噺鏍囪锛?
  - `modules/memory/infra/inmem_vector_store.py`
    - `published` 杩囨护 + `set_published(...)`锛?
  - `modules/memory/infra/neo4j_store.py`
    - 鏌ヨ涓?expand_neighbors 澧炲姞 published 杩囨护锛?
    - 鏂板 `set_nodes_published(...)`锛?
  - `modules/memory/infra/inmem_graph_store.py`
    - expand_neighbors 璺宠繃 unpublished 鑺傜偣锛?
  - `modules/memory/session_write.py`
    - 浠呭綋 store 鏀寔鍙戝竷鏃讹紝鍏堝啓鍏?`published=False`锛?
    - Stage3 鎴愬姛鍚庤皟鐢?`publish_entries(...)` 缁熶竴鍙戝竷銆?

- 娴嬭瘯锛圱est锛?
  - `modules/memory/tests/unit/test_filters_published.py`
  - `pytest -q modules/memory/tests/unit/test_filters_published.py modules/memory/tests/unit/test_session_write_graph_upsert.py modules/memory/tests/unit/test_session_write_api.py` 鈫?**passed**

---

## 50. Patch锛歋tage2 TTL/importance 鍥炲啓鍒颁簨瀹炰笌鍥捐妭鐐癸紙2025-12-22锛?

- 鍔ㄦ満锛圵hy锛?
  - Stage2 杈撳嚭浜?TTL/importance锛屼絾鏈惤鍏ュ疄浣撹妭鐐癸紝瀵艰嚧娌荤悊淇℃伅鈥滃彧鍋滅暀鍦?job 璁板綍閲屸€濓紱
  - 闇€瑕佹妸鐢熷懡鍛ㄦ湡淇℃伅鍐欏叆 Event/Utterance/Knowledge/Facts锛屾敮鎾戝悗缁“鍑忎笌娓呯悊銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/session_write.py`
    - 鏀寔 `turn_marks` 鍏ュ弬锛?
    - turn_id 鈫?index 鏄犲皠锛屾寜鏍囨敞鍥炲啓锛?
      - TKG utterance 鍚戦噺鏉＄洰锛坢etadata.importance/ttl/forgetting_policy锛夛紱
      - fact 鍚戦噺鏉＄洰锛坢etadata.importance/ttl/forgetting_policy锛夛紱
    - fact 鑱氬悎绛栫暐锛?
      - importance = max(fact_importance, max(mark_importance))
      - ttl = min(鎵€鏈夋鏁?TTL)锛岃嫢鏃犳鏁板垯 0锛堟案涔咃級
      - forget_policy锛氫紭鍏?until_changed 鈫?permanent 鈫?temporary
  - `modules/memory/domain/dialog_tkg_graph_v1.py`
    - 鏀寔 `turn_marks_by_index`锛?
    - Event/Utterance 鑺傜偣鍥炲啓 importance/ttl/forgetting_policy锛?
    - Knowledge 鑺傜偣鍥炲啓 importance/ttl/forgetting_policy锛堟潵鑷?fact 鑱氬悎缁撴灉锛夈€?
  - `modules/memory/api/server.py`
    - Stage2 杈撳嚭 `marks` 閫忎紶鍒?`session_write(turn_marks=...)`銆?

- 娴嬭瘯锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_session_write_graph_upsert.py modules/memory/tests/unit/test_session_write_api.py` 鈫?**passed**

---

## 51. Patch锛歋tage2 鏍囨敞瀹归敊 + TTL=0 淇 + 鏈€灏?e2e 楠岃瘉锛?025-12-22锛?

- 鍔ㄦ満锛圵hy锛?
  - Stage2 LLM 杈撳嚭鍋跺彂闈炴硶绫诲埆瀵艰嚧鏁存潯绠＄嚎澶辫触锛坄category_invalid`锛夛紱
  - TTL=0锛堟案涔咃級鍦?Knowledge 鑺傜偣琚敊璇悶鎺夛紱
  - 闇€瑕佷竴鏉℃渶灏忕湡瀹?LLM 鐨勭鍒扮楠岃瘉锛岀‘璁?Stage2鈫扴tage3鈫掑彂甯冮棴鐜€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/turn_mark_extractor_dialog_v1.py`
    - `validate_and_normalize_marks(..., strict: bool = True)`锛?
    - `strict=False` 鏃跺閿欙細闈炴硶 category/subtype/evidence 绾犲亸涓洪粯璁ゅ€硷紝闈炴硶 span/importance 绾犲亸鎴栧拷鐣ワ紝閬垮厤鏁存壒澶辫触锛?
  - `modules/memory/api/server.py`
    - Stage2 浣跨敤 `strict=False`锛岄槻姝?LLM 缁嗚妭鍣０瀵艰嚧 job 澶辫触锛?
  - `modules/memory/domain/dialog_tkg_graph_v1.py`
    - 淇 TTL=0 琚?`or` 鍚炴帀鐨勯棶棰橈紙鏄惧紡鍒ょ┖鍚庡啀鍙?`ttl` 鍏滃簳锛夈€?

- 娴嬭瘯涓庨獙璇侊紙Test锛?
  - `pytest -q modules/memory/tests/unit/test_turn_mark_extractor_dialog_v1.py` 鈫?**passed**
  - 鏈€灏?e2e锛堢湡瀹?LLM锛夛細
    - Stage2 marks: `user_triggered_save=true`, `importance=0.9`, `ttl=0`, `permanent`
    - Stage3: `graph_upsert_status=ok`, `publish_updates={vectors:10, graph:6}`
    - Qdrant锛歠act entries `importance=0.9`, `ttl=0`, `published=true`
    - Neo4j锛欵vent/Knowledge/Utterance `importance=0.9`, `ttl=0`, `published=true`

---

## 52. Patch锛歋tage2 榛樿 best鈥慹ffort + 涓ゆ潯绠＄嚎瀹炴祴琛ラ綈锛?025-12-23锛?

- 鍔ㄦ満锛圵hy锛?
  - 绾夸笂鐜涓嶅厑璁稿洜 LLM 灏忓箙鏍煎紡鍣０瀵艰嚧鏁存潯 ingest 澶辫触锛?
  - 琛ラ綈涓ゆ潯鍏抽敭楠屾敹锛?*閮ㄥ垎鍐欏叆涓嶅彲瑙?* 涓?**澧為噺缁啓鍙彁浜ゆ柊澧?turns**銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/turn_mark_extractor_dialog_v1.py`
    - Stage2 鏍￠獙鏀寔 `strict` 鍙傛暟锛岄粯璁ょ敱璋冪敤鏂规帶鍒讹紱
  - `modules/memory/api/server.py`
    - Stage2 浣跨敤 `stage2_strict=false` 浣滀负榛樿锛坆est鈥慹ffort锛夛紱
  - `modules/memory/scripts/e2e_ingest_contracts.py`
    - 鏂板涓ゆ潯 e2e contract 鎺㈤拡锛?
      - failure_path锛堝浘鎴愬姛/鍚戦噺澶辫触 鈫?瀵瑰涓嶅彲瑙侊級
      - incremental_commit锛堜袱娆?commit 浠呮彁浜ゆ柊澧?turns锛?
    - `base-url=local` 鏀寔鍦ㄦ棤 HTTP/浠ｇ悊鐜涓嬮獙璇?ingest cursor 閫昏緫銆?

- 娴嬭瘯涓庨獙璇侊紙Test锛?
  - `pytest -q modules/memory/tests/unit/test_turn_mark_extractor_dialog_v1.py` 鈫?**passed**
  - `modules/memory/scripts/e2e_ingest_contracts.py --base-url local`锛?
    - failure_path锛歚neo4j_event_published=false`锛宍graph_explain_filtered_out=true`
    - failure_path锛歚vector_count=0`锛坮un_id 缁村害鏃犲悜閲忓彲瑙侊級
    - incremental_commit锛歚cursor_after_commit_1=t0003`锛宍cursor_after_commit_2=t0005`

---

## 53. Patch锛歀ongMemEval锛坥racle 瀛愰泦锛塃2E 鑴氭湰锛?025-12-22锛?

- 鍔ㄦ満锛圵hy锛?
  - LongMemEval `m_cleaned` 浣撻噺宸ㄥぇ锛堝璇濆共鎵板簱鏆存定锛夛紝涓嶉€傚悎涓€涓婃潵鍏ㄩ噺鍋?LLM 鎶藉彇涓庡啓鍏ワ紱
  - 闇€瑕佷竴鏉″彲澶嶇幇銆佸彲闅旂銆佸彲鏂偣鐨?E2E 璺緞锛氬厛瀵瑰瓙闆嗗仛鎶藉彇寤哄浘锛屼汉宸ョ‘璁ゅ悗鍐嶈窇妫€绱笌姹囨€汇€?

- 瀹炵幇锛圵hat锛?
  - 鏂板 `modules/memory/scripts/e2e_longmemeval_oracle_subset_write_and_retrieval.py`锛?
    - 璇诲彇瀛愰泦鏂囦欢锛坄meta+items`锛夛紝鎸?`question_id` 浣滀负 `session_id/run_id` 鍐欏叆锛?
    - 寮洪殧绂伙細`--tenant` + `--memory-domain` + `--user-prefix`锛堟瘡棰樹竴涓?user token锛夛紱
    - 鏀寔涓ら樁娈佃繍琛岋細`--mode ingest|benchmark|all`锛?
    - Benchmark 鏀寔骞跺彂妫€绱細`--benchmark-concurrency N`锛堟敞鎰忥細寮€鍚?`with_answer` 鏃朵細骞跺彂璋冪敤 QA LLM锛屽鏄撹Е鍙戦檺娴侊紝寤鸿灏忔璋冨弬锛夛紱
    - 鎶藉彇鍒嗗潡锛氶€氳繃 `MEMORY_DIALOG_TKG_EXTRACT_SESSIONS_PER_CALL` 鎺у埗锛堥伩鍏嶄笂涓嬫枃婧㈠嚭锛夛紱
    - benchmark 榛樿浣跨敤浣庢垚鏈瓧绗︿覆鍖归厤鎵撳垎锛涘彲閫夊惎鐢?LLM judge锛堣嫢閰嶇疆瀛樺湪锛夈€?
    - 鎶藉彇/寤哄浘浜х墿鎸佷箙鍖栵細
      - `<out-dir>/artifacts/<question_id>.json`锛氫繚瀛?LLM 鎶藉彇 trace锛堝惈 raw 鍝嶅簲锛夈€佹渶缁?facts銆佷互鍙婄函鍑芥暟鏋勫缓鐨?graph_upsert_request 蹇収锛?
      - `<out-dir>/audit.db`锛氱储寮?artifacts 璺緞涓?sha256锛堝ぇ瀵硅薄涓嶅啓鍏?sqlite锛夈€?
      - 鍙€夛細`LONGMEMEVAL_TRACE_INCLUDE_CONTEXT=1` 灏嗘瘡涓?chunk 鐨?context 涓€骞惰惤鐩橈紙榛樿鍏抽棴锛岄伩鍏嶉噸澶嶅瓨鍌ㄥ璇濆師鏂囷級銆?

- 楠岃瘉锛圱est锛?
  - 璇ヨ剼鏈负澶栭儴渚濊禆鍨嬶紙Qdrant/Neo4j/LLM锛夛紝涓嶅湪鍗曞厓娴嬭瘯涓己鍒舵墽琛岋紱瀛愰泦鎶芥牱鐨勭‘瀹氭€т笌鍒嗗竷鐢?`benchmark/tests/test_longmemeval_subset.py` 瑕嗙洊銆?

---

## 54. Patch锛歀ongMemEval 涓撶敤 QA Prompt锛?025-12-23锛?

- 鍔ㄦ満锛圵hy锛?
  - LongMemEval 鐨?`temporal-reasoning` 渚濊禆棰樼洰鑷甫鐨?`question_date` 浣滀负 鈥淐urrent Date鈥?閿氱偣锛?
  - 閫氱敤 QA prompt 缂哄皯璇ラ敋鐐癸紝瀵艰嚧妯″瀷鎶?evidence 涓殑 鈥渢oday鈥?璇В閲婁负鍚屼竴澶╋紝浜х敓绯荤粺鎬у亸宸€?

- 瀹炵幇锛圵hat锛?
  - 鏂板 `modules/memory/application/qa_longmemeval.py`锛?
    - LongMemEval 涓撶敤 system prompt锛?
      - `LME_SYSTEM_PROMPT`锛氬己鍒垛€滃彧杈撳嚭绛旀/涓嶈冻鍒欏浐瀹氭枃鏈€濓紝骞堕伩鍏嶈緭鍑?Evidence/鎺ㄧ悊锛?
      - `LME_PREFERENCE_SYSTEM_PROMPT`锛氶拡瀵?`single-session-preference` 寮哄埗杈撳嚭 鈥淭he user would prefer ... They might not prefer ...鈥?鐢诲儚鏍煎紡锛?
      - `LME_TEMPORAL_SYSTEM_PROMPT`锛氶拡瀵?`temporal-reasoning` 寮哄寲 鈥淐urrent Date 鏄敮涓€鏃堕棿閿氱偣鈥濓紝鍑忓皯 today 姝т箟锛?
      - `LME_ASSISTANT_SYSTEM_PROMPT`锛氶拡瀵?`single-session-assistant` 寮哄埗鐭瓟妗堣緭鍑猴紝鍑忓皯鍐椾綑涓庢埅鏂闄╋紱
    - `should_use_longmemeval_prompt(...)`锛氭寜 `memory_domain`/`task` 鑷姩鍚敤锛?
    - `extract_question_date_from_time_hints(...)`锛氫粠 `time_hints` 鑾峰彇棰樼洰鏃ユ湡銆?
  - `modules/memory/retrieval.py`
    - 鍦?`with_answer=True` 鏃讹紝濡傛灉鍛戒腑 LongMemEval 涓?`time_hints` 鎻愪緵浜?`question_date`锛屼娇鐢?LongMemEval 涓撶敤 system prompt + user prompt锛堝寘鍚?`Current Date`锛夈€?
  - `modules/memory/scripts/e2e_longmemeval_oracle_subset_write_and_retrieval.py`
    - benchmark 璋冪敤 retrieval 鏃朵紶鍏?`time_hints={"question_date": <raw question_date>}`銆?

- 娴嬭瘯锛圱est锛?
  - 鏂板 `modules/memory/tests/unit/test_qa_longmemeval_prompt.py`锛氳鐩?prompt 閫夋嫨涓?user prompt 鐢熸垚銆?

---

## 55. Patch锛歀ongMemEval 榛樿浣跨敤 LLM Judge 璇箟鎵撳垎锛?025-12-23锛?

- 鍔ㄦ満锛圵hy锛?
  - LongMemEval 鐨?gold answer 閲屾湁澶ч噺鑷敱鏂囨湰锛堝挨鍏?`single-session-preference`锛夛紝鐢ㄥ瓧绗︿覆鍖呭惈/绛夊€肩殑鈥滀究瀹滄墦鍒嗏€濅細鍒堕€犲ぇ閲忓亣闃存€э紝璇璋冨弬鏂瑰悜銆?
  - 鈥滀笉閰嶇疆 judge 鏃惰嚜鍔ㄩ檷绾у埌瑙勫垯鎵撳垎鈥濇槸鍗遍櫓琛屼负锛氬畠浼氬湪鏃ュ織閲岀湅璧锋潵鍍忊€滃噯纭巼寰堜綆鈥濓紝浣嗘湰璐ㄦ槸鍦ㄦ祴鏍煎紡鍣０鑰屼笉鏄涔夈€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/scripts/e2e_longmemeval_oracle_subset_write_and_retrieval.py`
    - 榛樿鍚敤 judge锛堜笌 `e2e_dialog_conv26_session_write_and_retrieval.py` 涓€鑷达級锛屽苟鎻愪緵 `--no-judge` 鏄惧紡鍏抽棴銆?
    - judge 涓嶅彲鐢ㄦ椂涓嶅啀闈欓粯闄嶇骇鍒拌鍒欐墦鍒嗭細榛樿璺宠繃 accuracy锛坄verdict=None`锛夛紝闄ら潪鏄惧紡 `--no-judge`銆?
    - verdict 瑙ｆ瀽鍏煎澶氱 judge 杈撳嚭褰㈡€侊紙`score/binary_correct/label/binary_label`锛夈€?

- 楠岃瘉锛圱est锛?
  - 閫氳繃 `python -m compileall` 楠岃瘉鑴氭湰璇硶姝ｇ‘锛涘疄闄呰瘎娴嬮渶渚濊禆澶栭儴 LLM/瀛樺偍鏈嶅姟鐜銆?

---

## 56. Patch锛歀ongMemEval benchmark 瀹炴椂鎵撳嵃杩愯涓噯纭巼锛?025-12-23锛?

- 鍔ㄦ満锛圵hy锛?
  - 骞跺彂璺?200 棰樻椂锛岀己灏戔€滆繍琛屼腑鍑嗙‘鐜?鍒嗙被鍨嬪噯纭巼鈥濅細璁╄皟鍙傚彉鎴愮洸椋烇紙灏ゅ叾鏄檺娴?閿欒瀵艰嚧 verdict 缂哄け鏃讹級銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/scripts/e2e_longmemeval_oracle_subset_write_and_retrieval.py`
    - benchmark 闃舵姣?`--log-every N` 棰樻墦鍗颁竴娆★細鎬昏€楁椂銆佺疮璁″噯纭巼銆佹寜 `question_type` 鐨勮繍琛屼腑鍑嗙‘鐜囷紙浠跨収 conv26 鑴氭湰椋庢牸锛夈€?
    - 浠呯粺璁?`verdict != None` 鐨勯锛堝嵆鐪熸瀹屾垚 judge/鎵撳垎鐨勯锛夛紱缂哄け verdict 鐨勭洿鎺ヨ烦杩囩粺璁★紝閬垮厤璇銆?

- 楠岃瘉锛圱est锛?
  - 閫氳繃 `python -m compileall` 楠岃瘉鑴氭湰璇硶姝ｇ‘锛涜繍琛屼腑杈撳嚭鍙洿鎺ュ湪缁堢瑙傚療銆?

---

## 57. Patch锛氱粺涓€ LongMemEval QA 妯″瀷涓?GPT-4o-mini锛?025-12-23锛?

- 鍔ㄦ満锛圵hy锛?
  - 澶?profile 鏂囦欢浼氬鍔犵淮鎶ゆ垚鏈笌璇敤椋庨櫓锛決A 妯″瀷缁熶竴鍚庢洿鍒╀簬瀵规瘮瀹為獙涓庡鐜板疄楠岀粨鏋溿€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/config/memory.config.yaml`锛氬皢 `memory.llm.qa.model` 缁熶竴璁剧疆涓?`openai/gpt-4o-mini`锛圤penRouter锛夈€?

---

## 52. Patch锛歋DK BYOK 鐢ㄩ噺涓婃姤鍏ュ彛琛ラ綈锛?025-12-27锛?

- 鍔ㄦ満锛圵hy锛?
  - SDK 闇€瑕佺ǔ瀹氱殑 LLMAdapter 鍏ュ彛涓庣敤閲?hook锛岄伩鍏?BYOK 璋冪敤鍚勮嚜鏁ｈ惤锛?
  - 缁熶竴 `LLMUsageContext`/hook 鐨勫鍑猴紝渚夸簬 SDK 渚т笂鎶?`llm` usage 浜嬩欢銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/__init__.py`锛氬鍑?`LLMAdapter`銆乣LLMUsageContext`銆乣build_llm_from_env/config` 浠ュ強 usage hook API銆?
  - `modules/memory/tests/unit/test_omem_sdk_byok_usage.py`锛氭柊澧?SDK BYOK 鐢ㄩ噺涓婃姤鐨勫崟娴嬶紙浜嬩欢鏋勯€?+ 璇锋眰鍙戦€侊級銆?

- 楠岃瘉锛圱est锛?
  - `.venv/bin/python -m pytest modules/memory/tests/unit/test_omem_sdk_byok_usage.py -q`

---

## 53. Patch锛歸ith_answer 鍏綉寮€鍏充笌 scope 绾︽潫锛?025-12-27锛?

- 鍔ㄦ満锛圵hy锛?
  - SaaS 鍏綉榛樿 BYOK锛屾湇鍔＄ QA 蹇呴』鍙寮哄埗绂佺敤鎴栧彈鎺у紑鏀撅紱
  - 閬垮厤 `with_answer=true` 琚鐢ㄥ鑷存垚鏈笌鍚堣椋庨櫓銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`锛?
    - 鏂板 `MEMORY_API_WITH_ANSWER_ENABLED` / `MEMORY_API_WITH_ANSWER_SCOPE` 寮€鍏筹紱
    - `retrieval/dialog/v2` 鍦?`with_answer=true` 鏃惰Е鍙?`_enforce_with_answer`銆?
  - `modules/memory/config/memory.config.yaml` / `config/hydra/memory.yaml`锛?
    - 澧炶ˉ `memory.api.retrieval.with_answer_enabled/with_answer_scope` 閰嶇疆銆?
  - 鍗曟祴锛歚modules/memory/tests/unit/test_with_answer_gate.py` 瑕嗙洊绂佺敤涓?scope 鎷掔粷銆?

- 楠岃瘉锛圱est锛?
  - `.venv/bin/python -m pytest modules/memory/tests/unit/test_with_answer_gate.py -q`

---

## 54. Patch锛歍urn 鏍囪瑙勫垯琛ュ己锛堝櫔澹拌繃婊?鎯呯华淇濈暀锛夛紙2025-12-27锛?

- 鍔ㄦ満锛圵hy锛?
  - 闄嶅櫔浼樺厛浜庢娊鍙栵紝鍏堢‘淇濇棤鎰忎箟鍐呭涓嶈繘鍏?Stage3锛?
  - 鏄庣‘鎯呯华涓庨暱鏈熷亸濂戒笉琚粯璁や涪寮冦€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/prompts/dialog_turn_mark_system_prompt_v1.txt`锛?
    - 鏄庣‘浠呭仛 keep/drop锛屼笉杈撳嚭 span锛?
    - 琛ュ厖鍣０绫诲瀷锛坆ase64/闀垮搱甯?URL 鍒楄〃/浠ｇ爜鍧楋級涓庝涪寮冭鍒欙紱
    - 寮哄寲韬唤/鍋忓ソ/鎯呯华淇濈暀涓庡姪鎵嬪洖澶嶉粯璁や涪寮冭鍒欍€?

- 楠岃瘉锛圱est锛?
  - `.venv/bin/python -m pytest modules/memory -q`
  - `.venv/bin/python -m pytest modules/saas_gateway -q`

---

## 58. Patch锛欼ngest commit 绾ф椂闂撮敋瀹氫笌璐ㄩ噺姹囨€伙紙2025-12-28锛?

- 鍔ㄦ満锛圵hy锛?
  - 澧為噺鎻愪氦闇€瑕佺嫭绔嬬殑鏃堕棿鍙俊搴﹀垽瀹氾紱涓嶈兘鐢?session 鍒涘缓鏃剁殑鍗曟 skew 浠ｈ〃鍚庣画 commits銆?
  - 涓烘绱笌璇婃柇鎻愪緵鍙拷婧殑鏃堕棿閿氾紙server_received_at_utc + clock_skew_s + time_quality锛夈€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/ingest_job_store.py`
    - `ingest_jobs` 澧炲姞 `server_received_at_utc/clock_skew_s/time_quality`锛?
    - `ingest_session_state` 澧炲姞 `time_quality_summary`锛屾寜鏈€宸€兼眹鎬伙紙`trusted < suspect < logical_only`锛岀函 imported 渚嬪锛夈€?
  - `modules/memory/api/server.py`
    - `/ingest/dialog/v1` 璁＄畻 commit 绾?`clock_skew_s/time_quality` 骞跺啓鍏?job锛?
    - `/ingest/jobs/{job_id}` 涓?`/ingest/sessions/{session_id}` 鍥炰紶鏃堕棿瀛楁銆?
  - `modules/memory/tests/unit/test_ingest_retrieval_endpoints.py`
    - 鏂█鏃?`timestamp_iso` 鏃?`time_quality=logical_only` 涓?session 姹囨€讳竴鑷淬€?

- 楠岃瘉锛圱est锛?
  - `.venv/bin/python -m pytest modules/memory/tests/unit/test_ingest_retrieval_endpoints.py -q`

---

## 59. Patch锛欱YOK 鏁版嵁闈㈣В鏋愪笌 LLM 璺敱锛?025-12-29锛?

- 鍔ㄦ満锛圵hy锛?
  - BYOK 宸插湪鎺у埗闈㈠叿澶?Registry/瀵嗛挜鎵樼锛屾暟鎹潰闇€瑕佽В鏋愮粦瀹氬苟缁熶竴鎺ュ叆 Stage2/Stage3/QA銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/byok_resolver.py`
    - 鏂板 `ByokResolver`锛坆inding/profile/credential 瑙ｆ瀽 + TTL 缂撳瓨锛夛紱
    - 瑙ｆ瀽缁撴灉涓嶇紦瀛樻槑鏂?key锛屼粎缂撳瓨 `secret_cipher`锛堟弧瓒斥€滄槑鏂囧彧瀛樺崟娆¤皟鐢ㄢ€濓級銆?
  - `modules/memory/application/llm_adapter.py`
    - 鏂板 `build_llm_from_byok`锛屾寜 provider 鐢熸垚 LLMAdapter锛圤penRouter/Qwen/GLM/Gemini 绛夛級銆?
    - `LLMUsageContext` 澧炶ˉ BYOK 鍏冧俊鎭瓧娈碉紝usage 浜嬩欢鍖呭惈 `byok_route/credential_fingerprint/resolver_status`銆?
  - `modules/memory/api/server.py`
    - Stage2/Stage3/QA 浣跨敤 BYOK adapter 浼樺厛锛涜В鏋愬け璐ユ椂鍥炶惤骞冲彴璺緞锛?
    - LLM usage 浜嬩欢鎼哄甫 BYOK 瑙ｆ瀽鐘舵€併€?

- 楠岃瘉锛圱est锛?
  - `.venv/bin/python -m pytest modules/memory/tests/unit/test_byok_resolver.py -q`
  - `.venv/bin/python -m pytest modules/memory/tests/unit/test_llm_usage_hook.py -q`
  - `.venv/bin/python -m pytest modules/memory/byok_control/tests/unit/test_registry.py -q`

---

## 60. Patch锛氶厤缃€昏涓庢壒閲忕儹鏇存柊鎺ュ彛锛?026-01-08锛?

- 鍔ㄦ満锛圵hy锛?
  - 闇€瑕侀€氳繃 API 璇诲彇鏍稿績閰嶇疆骞舵槑纭摢浜涘瓧娈垫敮鎸佺儹鏇存柊锛岄伩鍏嶈鏀广€?
  - 鏀寔鎵归噺鐑洿鏂帮紝鍑忓皯澶氭璋冪敤涓庨厤缃紓绉婚闄┿€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - 鏂板 `GET /config`锛氳繑鍥炴牳蹇冮厤缃揩鐓с€佺儹鏇存柊璺緞涓庡綋鍓嶇敓鏁堝€硷紙鍚劚鏁忓鐞嗭級銆?
    - 鏂板 `PATCH /config`锛氭壒閲忔洿鏂?rerank/graph/scoping/ann/modality_weights 骞惰繑鍥炵敓鏁堝揩鐓с€?
  - `modules/memory/tests/unit/test_config_endpoints.py`
    - 瑕嗙洊 GET/PATCH /config 鐨勫熀纭€琛屼负涓庣敓鏁堢粨鏋溿€?
  - `SDK浣跨敤璇存槑.md`銆乣寮€鍙戣€匒PI 璇存槑鏂囨。.md`
    - 琛ュ厖閰嶇疆鎬昏涓庢壒閲忕儹鏇存柊鐨勬帴鍙ｈ鏄庝笌绀轰緥銆?

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_config_endpoints.py -q`

---

## 61. Patch锛氭繁搴﹀仴搴锋鏌?(Deep Health Check)锛?026-01-07锛?

- 鍔ㄦ満锛圵hy锛?
  - 鍘熸湁 `/health` 浠呮鏌?vectors/graph 瀛樻椿鐘舵€侊紝鏃犳硶鍙戠幇 OpenRouter 浣欓鑰楀敖鎴栫鐩樼┖闂翠笉瓒崇瓑闅愭偅銆?
  - SaaS Worker 渚濊禆 503 鐘舵€佺爜鍒ゆ柇鏄惁鏆傚仠娲惧崟锛岄渶瑕佹湇鍔′富鍔ㄩ檷绾с€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/service.py`
    - 鏂板 `_check_llm_provider_health()`锛氭鏌?OpenRouter 璁よ瘉 (`/auth/key`) 涓庝綑棰?(`/credits`)锛屽尯鍒?`API_KEY_MISSING`/`AUTH_FAILED`/`CONNECTION_FAILED`/`BALANCE_BELOW_THRESHOLD` 鍥涚閿欒鐮侊紝杩斿洖瀹為檯浣欓鏁板€?(`remaining_usd`)锛屽甫 60 绉掔紦瀛樸€?
    - 鏂板 `_check_disk_health()`锛氭鏌ユ寚瀹氳矾寰勭殑鍓╀綑绌洪棿锛屽尯鍒?`PATH_NOT_ACCESSIBLE`/`SPACE_BELOW_THRESHOLD`锛岃繑鍥炲疄闄呯┖闂?(`free_mb`)銆?
    - 閲嶆瀯 `health_check()`锛氳仛鍚?vectors/graph/llm_provider/disk 鍥涢」妫€鏌ワ紝浠讳竴澶辫触鍒欐暣浣?`status=fail`銆?
  - `modules/memory/api/server.py`
    - `/health` 绔偣鏍规嵁 `status` 杩斿洖 200 OK 鎴?503 Service Unavailable銆?
    - 鏂板 `JSONResponse` import銆?
  - `modules/memory/tests/unit/test_health_readiness.py`
    - 鏇存柊鏂█浠ュ尮閰嶆柊鐨勫祵濂楀搷搴旂粨鏋?(`dependencies.llm_provider`/`dependencies.disk`)銆?

- 鐜鍙橀噺閰嶇疆
  | 鍙橀噺鍚?| 榛樿鍊?| 璇存槑 |
  |--------|--------|------|
  | `OPENROUTER_API_KEY` | (蹇呭～) | OpenRouter API Key |
  | `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | OpenRouter API 鍦板潃 |
  | `MEMORY_HEALTH_OPENROUTER_MIN_USD` | `1.0` | 鏈€灏忎綑棰濋槇鍊?(缇庡厓) |
  | `MEMORY_HEALTH_LLM_CACHE_TTL_S` | `60` | LLM 妫€鏌ョ紦瀛?TTL (绉? |
  | `MEMORY_HEALTH_DISK_PATH` | (鑷姩妫€娴? | 纾佺洏妫€鏌ヨ矾寰?|
  | `MEMORY_HEALTH_DISK_MIN_FREE_MB` | `512` | 鏈€灏忓墿浣欑┖闂撮槇鍊?(MB) |

- 閿欒鐮佸畾涔?
  | 缁勪欢 | 閿欒鐮?| 鍚箟 |
  |------|--------|------|
  | LLM Auth | `API_KEY_MISSING` | 鐜鍙橀噺鏈厤缃?|
  | LLM Auth | `AUTH_FAILED` | Key 鏃犳晥 (401/403) |
  | LLM Auth | `CONNECTION_FAILED` | 缃戠粶涓嶅彲杈?|
  | LLM Balance | `BALANCE_BELOW_THRESHOLD` | 浣欓浣庝簬闃堝€?|
  | Disk | `PATH_NOT_ACCESSIBLE` | 璺緞涓嶅瓨鍦ㄦ垨鏃犳潈闄?|
  | Disk | `SPACE_BELOW_THRESHOLD` | 鍓╀綑绌洪棿浣庝簬闃堝€?|

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_health_readiness.py -v`
  - 缁撴灉锛?*3 passed in 0.26s**
    - `test_health_check_includes_openrouter_and_disk_ok` 鉁?
    - `test_health_check_fails_when_openrouter_key_missing` 鉁?
    - `test_health_http_returns_503_when_unhealthy` 鉁?

#### 2026-01-07 娣卞眰鍋ュ悍妫€鏌ュ璁′慨澶?
- 鑳屾櫙锛氬鏌ュ彂鐜版枃妗ｄ笌瀹炵幇婕傜Щ銆佹椂闂存埑鏍煎紡涓嶄弗璋ㄣ€佹祴璇曠敤渚嬩笉瓒炽€?
- 鍙樻洿锛?
  - 浠ｇ爜淇锛?
    - `MemoryService.health_check`锛氭椂闂存埑鏍煎紡淇涓?`%Y-%m-%dT%H:%M:%SZ`锛堜弗鏍?ISO 8601 UTC锛夈€?
  - 鏂囨。淇锛?
    - 姝ゆ搷浣滃苟鏈慨鏀瑰叕寮€鎺ュ彛琛屼负锛岃€屾槸纭鍐呯綉/SaaS妯″瀷涓?`/health` 璇︾粏淇℃伅鐨勫悎鐞嗘€с€?
    - 寮€鍙戣€呮枃妗ｈˉ鍏呴敊璇爜 `CREDITS_API_FAILED`銆?
  - 娴嬭瘯琛ュ叏锛?
    - 鏂板 `test_health_check_fails_when_balance_low`
    - 鏂板 `test_health_check_handles_credits_api_failure`
    - 鏂板 `test_health_check_fails_when_disk_inaccessible`
    - 鏂板 `test_health_check_timestamp_format`
- 楠岃瘉锛歚pytest modules/memory/tests/unit/test_health_readiness.py` 鍏ㄩ儴閫氳繃銆?

---

## 62. Fix锛欱YOK 璇锋眰浣撳榻愶紙platform 鍏滃簳 + 缁熶竴鏍￠獙 400锛夛紙2026-01-07锛?

- 鐩爣锛圙oal锛?
  - 瀵归綈 SaaS 鈫?Memory Service 鐨?BYOK 璇锋眰浣擄細鏂板 `byok.provider/model_name/llm_api_key`锛屽苟鍏佽 platform 缂虹渷鍥為€€銆?
  - 缁熶竴 ingest/retrieval 鐨勬牎楠屽け璐ュ搷搴斾负 `{code,message,missing}` 缁撴瀯銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - 鏂板 `ByokBody`锛宍IngestDialogBody` / `RetrievalDialogBody` 澧炲姞 `byok` 瀛楁锛?
    - `byok` 缂虹渷鎴?`provider=platform` 鎴?`llm_api_key` 涓虹┖ 鈫?platform 璺敱锛?
    - 浠呭湪 `provider+model_name+llm_api_key` 榻愬叏鏃惰蛋 BYOK锛?
    - `session_id` 涓虹┖鏃跺洖濉?`X-Request-Id`锛?
    - ingest/retrieval 鏍￠獙澶辫触缁熶竴杩斿洖 `missing_core_requirements`銆?
  - `modules/memory/tests/unit/test_ingest_retrieval_endpoints.py`
    - 鎸夋柊 schema 琛ラ綈 `byok` + `client_meta`銆?
  - `modules/memory/tests/unit/test_client_meta_byok_routing.py`
    - 鏇存柊涓?`byok` resolver 娴嬭瘯銆?
  - `modules/memory/tests/unit/test_with_answer_gate.py`
    - 琛ラ綈 `byok` + `client_meta` 浠ラ€氳繃鏂版牎楠屻€?

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_ingest_retrieval_endpoints.py::test_ingest_dialog_v1_creates_job_and_status -q`
  - `pytest modules/memory/tests/unit/test_ingest_retrieval_endpoints.py::test_retrieval_dialog_v2_calls_retrieval -q`
  - `pytest modules/memory/tests/unit/test_ingest_retrieval_endpoints.py::test_retrieval_dialog_v2_with_answer_uses_client_meta_adapter -q`
  - `pytest modules/memory/tests/unit/test_client_meta_byok_routing.py -q`
  - `pytest modules/memory/tests/unit/test_with_answer_gate.py -q`

---

## 63. Fix锛欱YOK 鍥炲綊 client_meta 缁撴瀯锛?026-01-07锛?

- 鐩爣锛圙oal锛?
  - 瀵归綈 SaaS 鈫?Memory Service 鐨?BYOK 缁撴瀯锛氫粎浣跨敤 `client_meta.llm_*`锛岀Щ闄ら《灞?`byok`銆?
  - 淇濇寔骞冲彴鍏滃簳涓庣己瀛楁鏍￠獙鐨勪竴鑷存€с€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - 绉婚櫎 `ByokBody` 涓?`IngestDialogBody` / `RetrievalDialogBody` 鐨?`byok` 瀛楁锛?
    - 鏂板 `_llm_meta_missing`锛屼粎褰?`llm_mode=byok` 鎴栨惡甯︿笉瀹屾暣 `llm_*` 鏃惰繑鍥炵己瀛楁锛?
    - LLM 璺敱缁熶竴浠?`client_meta.llm_*` 瑙ｆ瀽銆?
  - `modules/memory/tests/unit/test_ingest_retrieval_endpoints.py`
    - 璇锋眰浣撴敼涓?`client_meta.llm_*`銆?
  - `modules/memory/tests/unit/test_client_meta_byok_routing.py`
    - 璺敱娴嬭瘯鏀逛负 `client_meta` 杈撳叆銆?
  - `modules/memory/tests/unit/test_with_answer_gate.py`
    - 榛樿璇锋眰浣撴敼涓?`client_meta.llm_mode=platform`銆?

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_ingest_retrieval_endpoints.py modules/memory/tests/unit/test_with_answer_gate.py modules/memory/tests/unit/test_client_meta_byok_routing.py -q`

---

## 64. Refactor锛欼ngest 鍗曚竴闃熷垪娑堣垂锛?026-01-07锛?

- 鐩爣锛圙oal锛?
  - 鍙栨秷 Memory Service 鍐呴儴 SQLite 闃熷垪璋冨害锛屽閮?worker 璐熻矗娑堣垂骞惰Е鍙戞墽琛屻€?
  - 淇濈暀 job/status 璇箟涓?`_run_ingest_job` 鎵ц鍣ㄣ€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - 绉婚櫎 `_schedule_ingest_job` 涓庡惎鍔ㄦ椂 pending job 缁窇閫昏緫锛?
    - `_run_ingest_job` 涓嶅啀鍋氬唴閮ㄩ噸璇曡皟搴︼紝浠呮爣璁板け璐ョ姸鎬侊紱
    - 鏂板 `POST /ingest/jobs/execute` 浣滀负 worker 鎵ц鍏ュ彛銆?
  - `Sealos_Saas/Qbrain_Saas/apps/worker/src/index.js`
    - `/ingest/dialog/v1` 鍚庤拷鍔犺皟鐢?`/ingest/jobs/execute`锛屽苟鏍￠獙鏈€缁堢姸鎬佷负 `COMPLETED`銆?
  - `寮€鍙戣€匒PI 璇存槑鏂囨。.md` / `SDK浣跨敤璇存槑.md`
    - 璇存槑澶栭儴闃熷垪娑堣垂妯″紡闇€瑕佹樉寮忚皟鐢?`POST /ingest/jobs/execute`銆?

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_ingest_job_execute.py -q`

---

## 65. Fix锛欼ngest Job Store 閫忎紶涓庡垪閿欎綅淇锛?026-01-07锛?

- 鐩爣锛圙oal锛?
  - Job store 浠呭仛鈥滆处鏈€濓紝璇锋眰浣撳師鏍烽€忎紶锛岄伩鍏嶅崗璁紨杩涘鑷撮樆濉炪€?
  - 淇鏃у簱鍒楅『搴忛敊浣嶅鑷寸殑 status/attempts/metrics/user_tokens 璇婚敊闂銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/async_ingest_job_store.py`
    - 鏂板 `payload_raw` 瀛楁锛涘啓鍏ュ師濮嬭姹?JSON锛?
    - 璇诲彇浣跨敤鍒楀悕鏄犲皠锛岄伩鍏?`SELECT *` 椤哄簭閿欎綅銆?
  - `modules/memory/infra/ingest_job_store.py`
    - 鍚屾琛ラ綈 `payload_raw` 涓庡垪鍚嶆槧灏勮鍙栥€?
  - `modules/memory/api/server.py`
    - `/ingest/dialog/v1` 淇濆瓨鍘熷 payload锛?
    - `/ingest/jobs/execute` 浣跨敤 payload_raw 浼樺厛椹卞姩鎵ц銆?

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_ingest_job_execute.py -q`

---

## 64. Feat锛歎sage & Metering Phase 1 - 鏍稿績濂戠害锛?026-01-07锛?

- 鐩爣锛圙oal锛?
  - 寤虹珛鈥滀簨瀹炵骇鈥濊璐逛俊浠绘牴锛圵AL锛変笌鈥滃洖鎵х骇鈥濆搷搴旓紙UsageSummary锛夈€?
  - 瀹氫箟缁熶竴鐨勬暟鎹ā鍨嬨€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/contracts/usage_models.py`
    - 瀹氫箟 `UsageEvent`锛歐AL 钀藉簱鐢ㄧ殑鍘熷瓙浜嬪疄銆?
    - 瀹氫箟 `UsageSummary` / `TokenUsageDetail`锛欰PI Response 鐢ㄧ殑鑱氬悎鍥炴墽銆?
    - 瀹氫箟 `EmbeddingUsage` / `LLMUsage`锛氫腑闂村眰浼犻€掔粨鏋勩€?

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_usage_models.py -v` 閫氳繃銆?

---

## 65. Feat锛歎sage & Metering Phase 1 - Adapter 鏀归€狅紙2026-01-07锛?

- 鐩爣锛圙oal锛?
  - 璁╁簳灞?Adapter 鍏峰鎻愬彇 Usage 浣嗕笉鐮村潖鏃х鍚嶇殑鑳藉姏銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/embedding_adapter.py`
    - 閲嶆瀯 `_build_openai_sdk_embedder`锛屽湪鏃?`_embed` 涓婃寕杞?`embed_with_usage` 鏂规硶銆?
    - 鏀寔瑙ｆ瀽 OpenAI SDK / REST 鍝嶅簲涓殑 usage 瀛楁銆?
  - `modules/memory/application/llm_adapter.py`
    - 鏂板 `generate_with_usage`锛屽埄鐢?`contextvars` hook 鎹曡幏鍐呴儴 `_emit_llm_usage` 鍙戝嚭鐨勪簨浠讹紝瀹炵幇鏃犱镜鍏ュ紡鏀归€犮€?

- 楠岃瘉锛圱est锛?
  - `modules/memory/tests/unit/test_adapters_usage.py`
    - 楠岃瘉 `embedder.embed_with_usage` 杩斿洖 `(vec, usage)`銆?
    - 楠岃瘉 `llm_adapter.generate_with_usage` 鎹曡幏 upstream usage銆?

---

## 66. Feat锛歎sage & Metering Phase 1 - Retrieval/WAL 鍏ㄩ摼璺墦閫氾紙2026-01-07锛?

- 鐩爣锛圙oal锛?
  - 鍦ㄦ绱富娴佺▼鏀堕泦 embedding/LLM usage锛岃仛鍚堝洖鎵у苟鍐欏叆 WAL銆?
  - 缁熶竴 WAL 浜嬩欢缁撴瀯锛屽吋瀹?write 浜嬩欢銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/retrieval.py`
    - 澧炲姞 usage hook 鏀堕泦涓?`UsageSummary` 鑱氬悎鍥炴墽锛堝惈 `usage` 瀛楁锛夈€?
    - 鍦ㄦ绱㈢粨鏉熷悗鍐欏叆 WAL锛坋mbedding/LLM 浜嬩欢锛夈€?
  - `modules/memory/api/server.py`
    - LLM usage WAL 浜嬩欢缁熶竴涓?`UsageEvent` 缁撴瀯銆?
    - write 浜嬩欢浣跨敤 `UsageEvent` 缁撴瀯钀?WAL銆?
  - `modules/memory/contracts/usage_models.py`
    - 琛ュ厖 `UsageEvent` 瀛楁锛坱race/鎺ュ彛涓婁笅鏂囦笌鍙€?usage锛夈€?
  - `omem/usage.py`
    - SDK 渚ф敼涓烘柊 `UsageEvent` 缁撴瀯锛屼繚鎸佷竴鑷淬€?

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_llm_usage_hook.py modules/memory/tests/unit/test_omem_sdk_byok_usage.py modules/memory/tests/unit/test_adapters_usage.py modules/memory/tests/unit/test_usage_models.py -q`

---

## 67. Feat锛歎sage & Metering Phase 1 - OpenRouter 鐪熷疄璁¤垂涓庡け璐ヤ簨浠讹紙2026-01-07锛?

- 鐩爣锛圙oal锛?
  - OpenRouter 鎴愭湰蹇呴』閫氳繃 `/api/v1/generation` 鑾峰彇鐪熷疄 cost銆?
  - 澶辫触璋冪敤涔熻鍐欏叆 WAL锛岄伩鍏嶈璐逛笌鍙娴嬫€х己鍙ｃ€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/application/llm_adapter.py`
    - OpenRouter HTTP 璺緞鎷夊彇 generation stats 骞跺洖濉?cost/token銆?
    - LLM hook 鏀寔澶辫触浜嬩欢涓?error_code/error_detail銆?
    - LiteLLM 璺緞鍦ㄥ紓甯告椂鍙戝嚭澶辫触浜嬩欢銆?
  - `modules/memory/api/server.py` / `modules/memory/retrieval.py`
    - WAL 浜嬩欢鎺ュ叆 `status/error_code/cost_usd/generation_id`銆?
  - 鏂囨。鏇存柊锛?
    - `寮€鍙戣€匒PI 璇存槑鏂囨。.md`銆乣SDK浣跨敤璇存槑.md` 澧炶ˉ OpenRouter 璁¤垂璇存槑銆?

- 楠岃瘉锛圱est锛?
  - `pytest modules/memory/tests/unit/test_llm_usage_hook.py modules/memory/tests/unit/test_omem_sdk_byok_usage.py modules/memory/tests/unit/test_adapters_usage.py modules/memory/tests/unit/test_usage_models.py -q`

---

## 68. Feat锛欼ngest 鍗虫墽琛岋紙Auto-Execute + 鍙€?Wait锛?2026-01-08)

- 鐩爣锛圙oal锛?
  - 瀵瑰 API锛歚POST /ingest(/dialog/v1)` 涓€娆¤皟鐢ㄥ畬鎴?鈥滃叆搴?+ 鑷姩瑙﹀彂鎵ц鈥濓紝涓嶅啀瑕佹眰澶栭儴鏄惧紡璋冪敤 execute銆?
  - 鎻愪緵 `wait=true` 浠ヤ究灏忚姹?璋冭瘯鍦烘櫙鍚屾绛夊緟缁堟€侊紱澶ц姹傛垨瓒呮椂鑷姩闄嶇骇涓哄紓姝ワ紙杩斿洖 `202 + job_id`锛夈€?
  - 淇濈暀 `GET /ingest/jobs/{job_id}` 浣滀负杞/瑙傛祴鍏ュ彛锛沗POST /ingest/jobs/execute` 鏀舵暃涓哄唴閮ㄥ吋瀹规帴鍙ｏ紙admin/signed锛夈€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - `POST /ingest(/dialog/v1)` 澧炲姞 `wait`/`wait_timeout_ms`锛岄粯璁よ繑鍥?`202` 骞跺湪鍚庡彴 `create_task` 鑷姩鎵ц銆?
    - `_run_ingest_job` 澧炲姞 `claim` 鍙傛暟锛岃嚜鍔ㄦ墽琛岃矾寰勪娇鐢?DB 鍘熷瓙杞Щ閬垮厤閲嶅 runner銆?
    - `POST /ingest/jobs/execute` 鎻愬崌涓?`memory.admin` 涓旀嫆缁濇棤-scope token锛坕nternal-only锛夈€?
  - `modules/memory/infra/async_ingest_job_store.py`
    - 鏂板 `try_transition_status()`锛岀敤浜庡師瀛愮姸鎬佽浆绉伙紙闃叉骞跺彂閲嶅鎵ц锛夈€?
  - `modules/memory/application/config.py` / `modules/memory/config/memory.config.yaml`
    - 鏂板 `memory.ingest.auto_execute.*` 閰嶇疆锛坋nabled/wait_timeout_ms/wait_turns_threshold/poll_interval_ms锛夈€?
  - 鏂囨。鏇存柊锛?
    - `SDK浣跨敤璇存槑.md`銆乣寮€鍙戣€匒PI 璇存槑鏂囨。.md` 鍚屾鏇存柊锛欼ngest 鑷姩鎵ц涓?Wait 璇箟銆乪xecute 绔偣瀵瑰搴熷純璇存槑銆?

- 楠岃瘉锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_ingest_auto_execute.py modules/memory/tests/unit/test_ingest_retrieval_endpoints.py::test_ingest_dialog_v1_creates_job_and_status`

---

## 69. Fix锛氶槻姝?execute 瑙﹀彂閲嶅鎵ц (2026-01-08)

- 鑳屾櫙锛圵hy锛?
  - 鑷姩鎵ц寮€鍚悗锛岄仐鐣欒剼鏈?鏃?worker 浠嶅彲鑳借皟鐢?`POST /ingest/jobs/execute`銆?
  - 鑻?job 宸插湪 `STAGE2_RUNNING/STAGE3_RUNNING`锛岄噸澶嶈Е鍙戜細瀵艰嚧閲嶅鍐欏叆/鎸囨爣缈诲€嶆垨鐘舵€佸洖閫€椋庨櫓銆?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - `_run_ingest_job` 鎵ц鍓嶇粺涓€浠?DB 鍘熷瓙鐘舵€佽浆绉伙紙浠呭厑璁?`RECEIVED -> STAGE2_RUNNING`锛変綔涓衡€滈鍙栤€濇満鍒躲€?
    - 褰?job 涓嶅湪 `RECEIVED`锛堝惈 running/terminal/failed锛夋椂鐩存帴 no-op锛岄伩鍏嶉噸澶?runner銆?

- 楠岃瘉锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_ingest_job_dedup.py`

---

## 70. Improve锛歐ait 璇箟涓庡彲瑙傛祴鎬цˉ寮?(2026-01-08)

- 鑳屾櫙锛圵hy锛?
  - `wait=true` 瓒呮椂鍚庝粛杩斿洖 `202`锛岄渶瑕佹樉寮忔爣璁伴伩鍏嶅鎴风璇В銆?
  - `auto_execute` 鍏抽棴鏃跺厑璁?`wait=true` 浼氬鑷粹€滄案杩滅瓑涓嶅埌鎵ц鈥濈殑鍥版儜銆?
  - 鍚庡彴 `create_task` 澶辫触鎴?task 鍐呴儴寮傚父涓嶅簲闈欓粯鍚炴帀锛岄渶鍙娴嬨€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/api/server.py`
    - `wait=true` 浣嗘湭鍦ㄨ秴鏃跺唴缁堟€侊細杩斿洖 `202` 骞跺湪鍝嶅簲涓爣璁?`wait_timed_out=true`锛屽悓鏃惰ˉ鍏?`wait_*` 涓?`auto_execute_enabled` 瀛楁銆?
    - `auto_execute` 鍏抽棴鏃讹細`wait=true` 杩斿洖 `400 auto_execute_disabled`銆?
    - 鍚庡彴 task 澶辫触涓庡紓甯革細璁板綍鏃ュ織锛堝寘鍚?job_id锛夈€?
    - 绮剧畝 `POST /ingest/jobs/execute` scope 鍒ゆ柇閫昏緫銆?
  - 鏂囨。鍚屾锛?
    - `SDK浣跨敤璇存槑.md`銆乣寮€鍙戣€匒PI 璇存槑鏂囨。.md` 琛ュ厖 `wait_timed_out`/`auto_execute_disabled` 琛屼负璇存槑銆?

- 楠岃瘉锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_ingest_auto_execute.py::test_ingest_wait_timeout_marks_timed_out modules/memory/tests/unit/test_ingest_auto_execute.py::test_ingest_wait_requires_auto_execute`

---

## 71. Fix锛歈drant 鍐欏叆涓€鑷存€т笌浠ｇ悊骞叉壈闃叉姢 (2026-01-08)

- 鑳屾櫙锛圵hy锛?
  - 瑙傚療鍒?`vector_points_written>0` 浣?Qdrant `points_count=0` 鐨勭幇璞★紝鍏稿瀷鎴愬洜鍖呮嫭锛?
    - Qdrant upsert 榛樿 `wait=false` 瀵艰嚧鍐欏叆寮傛钀界洏锛屾湇鍔＄杩囨棭杩斿洖鈥滃凡瀹屾垚鈥濓紱
    - 鐜 HTTP 浠ｇ悊閿欒杞彂 localhost 璇锋眰锛屽鑷粹€滃啓鍏ユ垚鍔熲€濆亣璞★紱
    - 闈為鏈?200 鍝嶅簲浣擄紙HTML/缃戝叧椤碉級琚綋浣滄垚鍔熷鐞嗐€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/infra/qdrant_store.py`
    - 榛樿蹇界暐鐜浠ｇ悊锛歚requests.Session.trust_env=False`銆?
    - upsert 榛樿 `wait=true`锛堝彲鐢?`MEMORY_QDRANT_UPSERT_WAIT` 鍏抽棴锛夌‘淇濆啓鍏ュ畬鎴愬悗鍐嶈繑鍥炪€?
    - 鏍￠獙 upsert 鍝嶅簲 JSON `status=="ok"`锛岄伩鍏?200 浣嗛潪 Qdrant 姝ｅ父鍝嶅簲瀵艰嚧鐨勨€滈潤榛樻垚鍔熲€濄€?

- 楠岃瘉锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_qdrant_upsert_wait_and_response.py`

---

## 72. Refactor锛欼ngest 寮傛鎵ц涓庨槦鍒楀寲 (2026-01-09)

- 鑳屾櫙锛圵hy锛?
  - SaaS 缃戝叧瀛樺湪鍥哄畾瓒呮椂锛堢害 30s锛夛紝澶?payload 浼氳Е鍙?504锛汭ngest 蹇呴』蹇€?ACK銆?
  - 鏃х殑 `create_task` fire-and-forget 瀛樺湪闃诲涓庝笉鍙帶闂锛屼笖 `wait=true` 璇箟闇€瑕侀€€鍑恒€?
  - Stage3 鍐欏叆閾捐矾鍖呭惈鍚屾 I/O锛圦drant/Neo4j/LLM/Embedding锛夛紝闇€瑕侀伩鍏嶉樆濉炰富浜嬩欢寰幆銆?

- 瀹炵幇锛圵hat锛?
  - **IngestExecutor**锛坄modules/memory/application/ingest_executor.py`锛夛細杩涚▼鍐呴槦鍒?+ worker pool锛屾敮鎸佸叏灞€/绉熸埛骞跺彂闄愬埗銆佽秴鏃躲€侀噸璇曘€佸惎鍔ㄦ仮澶嶄笌浼橀泤鍋滄満銆?
  - **/ingest 琛屼负鏀舵暃**锛坄modules/memory/api/server.py`锛夛細钀藉簱 鈫?enqueue 鈫?绔嬪嵆 `202 Accepted`锛沗wait=true` 鍙栨秷锛堣繑鍥?`400 wait_not_supported`锛夛紱enqueue 澶辫触杩斿洖 `503` 骞舵爣璁?`ENQUEUE_FAILED`銆?
  - **execute 绔偣鍐呭寲**锛歚POST /ingest/jobs/execute` 鏀逛负鍏ラ槦锛屼笉鍐嶅悓姝ユ墽琛屻€?
  - **闃诲娑堥櫎**锛?
    - `QdrantStore` 鐨?HTTP 璋冪敤鏀逛负 `asyncio.to_thread`锛宔mbedding 璋冪敤涔熸敼涓?to_thread銆?
    - `Neo4jStore.upsert_graph_v0` 杩佺Щ涓虹嚎绋嬫墽琛岋紝閬垮厤闃诲涓讳簨浠跺惊鐜€?
    - `session_write` 鐨?fact_extractor 涓?ingest Stage2 extractor 璧?`asyncio.to_thread`銆?
  - **閰嶇疆鏇存柊**锛歚memory.ingest.executor.*` 鍙栦唬 `auto_execute`锛坄memory.config.yaml` / `config/hydra/memory.yaml`锛夈€?
  - **鑴氭湰瀵归綈**锛欻TTP e2e 鑴氭湰涓?benchmark 鏀逛负 ingest 鈫?poll锛屼笉鍐嶈皟鐢?execute銆?
  - **鏂囨。鍚屾**锛歚SDK浣跨敤璇存槑.md`銆乣寮€鍙戣€匒PI 璇存槑鏂囨。.md` 鏇存柊涓衡€滄案杩?202 + 杞鈥濄€?

- 楠岃瘉锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_ingest_executor.py \
modules/memory/tests/unit/test_ingest_auto_execute.py \
modules/memory/tests/unit/test_ingest_retrieval_endpoints.py \
modules/memory/tests/unit/test_ingest_job_execute.py \
modules/memory/tests/unit/test_qdrant_upsert_wait_and_response.py \
modules/memory/tests/unit/test_qdrant_search_dedup_and_dims.py \
modules/memory/tests/unit/test_qdrant_multimodal_search.py`
  - 缁撴灉锛?*17 passed**

---

## 73. Patch锛歋moke 鑴氭湰 Stage3 鎶藉彇寮€鍏宠涔変慨姝?(2026-01-09)

- 鑳屾櫙锛圵hy锛?
  - `e2e_remote_ingest_retrieval_smoke.py` 涔嬪墠鏃犳潯浠跺彂閫?`client_meta.stage3_extract=false`锛堝洜涓?CLI 浠?`--stage3-extract` 涓旈粯璁?false锛夛紝浼氬鑷?Stage3 鎶藉彇琚鍏筹紝杩涜€屸€滅湅璧锋潵 Stage3 寰堝揩/涓嶅仛鎶藉彇鈥濄€?

- 瀹炵幇锛圵hat锛?
  - `modules/memory/scripts/e2e_remote_ingest_retrieval_smoke.py`
    - `stage3_extract` 鏀逛负 tri-state锛氭湭璁剧疆鍒欎笉涓嬪彂璇ュ瓧娈碉紝浜ょ敱鏈嶅姟绔粯璁よ涓哄喅瀹氾紱
    - 澧炲姞 `--stage3-no-extract` 鏄庣‘鍏抽棴鎶藉彇锛?
    - `client_meta` 鏋勯€犳敼涓轰粎鍦ㄦ樉寮忚缃椂娉ㄥ叆 `stage3_extract`銆?

- 楠岃瘉锛圱est锛?
  - `python -m py_compile modules/memory/scripts/e2e_remote_ingest_retrieval_smoke.py`

---

## 74. Feature锛歅ostgreSQL Backend for AsyncIngestJobStore (2026-01-13)

- 鑳屾櫙锛圵hy锛?
  - mem 鏈嶅姟浣跨敤 StatefulSet + PVC 瀛樺偍 SQLite 鏁版嵁搴擄紝瀵艰嚧鏃犳硶姘村钩鎵╁睍銆?
  - 涓哄疄鐜版棤鐘舵€侀儴缃诧紙Deployment锛夛紝闇€瑕佸皢 SQLite 杩佺Щ鍒板閮?PostgreSQL銆?
  - Sealos 鐜宸叉彁渚?PostgreSQL 鏈嶅姟 (`test-db-postgresql`)銆?

- 瀹炵幇锛圵hat锛?
  - **鏂板渚濊禆**锛歚asyncpg>=0.29.0` (pyproject.toml)
  - **PgIngestJobStore** (`modules/memory/infra/pg_ingest_job_store.py`)
    - 瀹屾暣瀹炵幇 AsyncIngestJobStore 鎺ュ彛鐨?9 涓紓姝ユ柟娉?
    - 浣跨敤 asyncpg 杩炴帴姹狅紝鏀寔閰嶇疆 `pool_min/pool_max`
    - 鑷姩鍒濆鍖?schema锛? 寮犺〃锛歚ingest_jobs`, `ingest_session_state`, `ingest_commit_index_v2`锛?
    - `PgIngestJobStoreSettings` 鏀寔浠庣幆澧冨彉閲忓姞杞介厤缃?
  - **Store Factory** (`modules/memory/api/server.py:1162-1182`)
    - `_create_ingest_store()` 鏍规嵁 `MEMORY_STORE_BACKEND` 鐜鍙橀噺閫夋嫨鍚庣
    - `postgresql` 鈫?`PgIngestJobStore`
    - `sqlite`锛堥粯璁わ級鈫?`AsyncIngestJobStore`
  - **閰嶇疆椤?*锛?
    - `MEMORY_STORE_BACKEND=postgresql|sqlite`
    - `MEMORY_PG_HOST`, `MEMORY_PG_PORT`, `MEMORY_PG_USER`, `MEMORY_PG_PASSWORD`, `MEMORY_PG_DATABASE`
    - `MEMORY_PG_POOL_MIN`, `MEMORY_PG_POOL_MAX`

- 楠岃瘉锛圱est锛?
  - `PYTHONPATH="" pytest -v modules/memory/tests/unit/test_pg_ingest_job_store.py`
  - 缁撴灉锛?*6 passed, 3 skipped**锛堥泦鎴愭祴璇曢渶瑕?PostgreSQL 杩炴帴锛?


---

## 75. Feature锛欴ialog TKG 浜嬩欢鎶藉彇涓庤瘉鎹榻愶紙2026-01-18锛?

- 鑳屾櫙锛圵hy锛?
  - 鐜版湁鍐欏叆灏?turn 鐩存帴鐗╁寲涓?Event锛岃涔夊眰鍣０澶с€佷簨浠舵暟閲忕垎鐐革紝涓斺€滆瘉鎹?浜嬩欢/浜嬪疄鈥濆眰娆′笉娓呫€?
  - 闇€瑕佽惤瀹炩€渢urn=璇佹嵁銆乪vent=鎶借薄璇箟鈥濈殑鍐欏叆/妫€绱㈣鑼冿紝骞朵繚璇佸洖閾句笌鍙В閲婃€с€?

- 瀹炵幇锛圵hat锛?
  - 浜嬩欢鎶藉彇妯″潡锛歚modules/memory/application/event_extractor_dialog_tkg_v1.py`
    - 鏂板 Event 鎶藉彇涓庡榻愪慨澶嶉€昏緫锛堜細璇濈骇鎶藉彇 + 璇佹嵁瀵归綈鍏滃簳锛夈€?
    - 鍒嗘閫昏緫淇涓衡€滃厛鎸?session 杈圭晫锛屽啀鎸?max_turns 鍒囧垎鈥濓紱骞跺彂鎶藉彇鍙厤缃€?
  - 鏂板 Prompt锛歚modules/memory/application/prompts/dialog_tkg_event_extractor_system_prompt_v1.txt`銆?
  - 鍐欏叆閾捐矾锛歚modules/memory/session_write.py`
    - 鎺ュ叆浜嬩欢鎶藉彇鍣紙鍙敞鍏?鍙€€鍖栵級锛屽苟鎸?`evidence_status`/`event_confidence` 搴旂敤闂ㄦ帶涓?TTL銆?
  - 鍥炬瀯寤猴細`modules/memory/domain/dialog_tkg_graph_v1.py`
    - Event 涓嶅啀鎸?turn 鐢熸垚锛涗粠浜嬩欢鎶藉彇缁撴灉鐗╁寲 Event銆?
    - 浜嬩欢涓庤瘉鎹€氳繃 `SUPPORTED_BY` 瀵归綈锛涙柊澧?`TEMPORALLY_CONTAINS` 杈归敋瀹?Utterance銆?
  - 鍚戦噺绱㈠紩锛歚modules/memory/domain/dialog_tkg_vector_index_v1.py`
    - Utterance 绱㈠紩鍏佽鏃犱簨浠舵槧灏勶紱浠呭湪鍗曚簨浠跺榻愭椂鍐欏叆 `tkg_event_id`銆?
  - 妫€绱㈠洖閾撅細`modules/memory/retrieval.py`
    - Utterance 鍛戒腑鏃犱簨浠舵椂杩斿洖 evidence锛屽苟鏍囨敞 `unmapped_to_event=true`銆?
  - 閰嶇疆鏂板锛歚modules/memory/config/memory.config.yaml` + `modules/memory/config/hydra/memory.yaml`
    - 澧炲姞 `memory.dialog.*` 浜嬩欢鎶藉彇/瀵归綈/TTL/瑁佸壀鍙傛暟銆?
    - 鍥剧櫧鍚嶅崟鎵╁睍鏀寔 `SUPPORTED_BY/TEMPORALLY_CONTAINS/INVOLVES`銆?
  - SDK/API 鏂囨。鍚屾锛?
    - `MOYAN_AGENT_INFRA/SDK浣跨敤璇存槑.md`
    - `MOYAN_AGENT_INFRA/寮€鍙戣€匒PI 璇存槑鏂囨。.md`

- 楠岃瘉锛圱est锛?
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
    modules/memory/tests/unit/test_dialog_tkg_graph_v1.py \
    modules/memory/tests/unit/test_dialog_tkg_vector_index_v1.py \
    modules/memory/tests/unit/test_retrieval_dialog_v2.py \
    modules/memory/tests/unit/test_dialog_tkg_event_extractor_basics.py \
    modules/memory/tests/integration/test_session_write_event_pipeline.py`
  - 缁撴灉锛?*12 passed**


---

## 76. Feature锛欴ialog TKG 缁熶竴鎶藉彇锛圗vents + Knowledge 鍚屾杈撳嚭锛夛紙2026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - 浜嬩欢/鐭ヨ瘑鍒嗕袱娆?LLM 璋冪敤瀵艰嚧寤惰繜鍙犲姞涓庤秴鏃堕闄╋紱session 杩囬暱鏃堕樆濉炴洿鏄庢樉銆?
  - 闇€瑕佹妸 event + knowledge 缁熶竴涓哄崟娆℃娊鍙栵紝閰嶅悎 session 杈圭晫鍒嗘涓庡苟鍙戦檷浣庡欢杩熴€?

- 瀹炵幇锛圵hat锛?
  - 鏂板缁熶竴鎶藉彇鍣細`modules/memory/application/dialog_tkg_unified_extractor_v1.py`
    - 鍗曟杈撳嚭 `events + knowledge`锛屾敮鎸?session 杈圭晫鍒嗘 + max_turns 鍒囧潡 + 骞跺彂鎶藉彇銆?
    - 鍐呯疆浜嬩欢璇佹嵁瀵归綈淇锛坵eak/unmapped 鍏滃簳锛夈€?
  - 鏂板 Prompt锛歚modules/memory/application/prompts/dialog_tkg_unified_extractor_system_prompt_v1.txt`銆?
  - 鍐欏叆閾捐矾锛歚modules/memory/session_write.py`
    - 鍒囨崲涓虹粺涓€鎶藉彇鍏ュ彛锛屼粎涓€娆?LLM 璋冪敤閾句骇鍑?events+knowledge銆?
  - 寮傛鏈嶅姟锛歚modules/memory/api/server.py`
    - Stage3 鏀圭敤缁熶竴鎶藉彇鍣紙BYOK 閫傞厤锛夈€?
  - 娴嬭瘯涓庤剼鏈洿鏂帮細
    - `modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py`锛堟柊澧烇級
    - session_write 鐩稿叧鍗曟祴涓庨泦鎴愭祴鏇存柊涓?tkg_extractor銆?
  - 鏂囨。鍚屾锛?
    - `MOYAN_AGENT_INFRA/docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?鏂囨湰瀵硅瘽TKG绠＄嚎璇存槑.md`
    - `MOYAN_AGENT_INFRA/SDK浣跨敤璇存槑.md`
    - `MOYAN_AGENT_INFRA/寮€鍙戣€匒PI 璇存槑鏂囨。.md`

- 楠岃瘉锛圱est锛?
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
    modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py \
    modules/memory/tests/integration/test_session_write_event_pipeline.py \
    modules/memory/tests/unit/test_session_write_api.py \
    modules/memory/tests/unit/test_session_write_llm_required.py \
    modules/memory/tests/unit/test_session_write_llm_missing_marker.py`
  - 缁撴灉锛?*12 passed**


---

## 77. Config锛氭彁鍗囩粺涓€鎶藉彇骞跺彂涓?Stage3 瓒呮椂锛?026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - 闀夸細璇?Stage3 鏄撹秴鏃讹紱缁熶竴鎶藉彇骞跺彂涓婇檺鍋忎綆瀵艰嚧娉㈡杩囧銆?

- 瀹炵幇锛圵hat锛?
  - 骞跺彂涓婇檺鎻愬崌锛?
    - `memory.dialog.event_extract_concurrency: 8`
    - 閰嶇疆鏂囦欢锛歚modules/memory/config/memory.config.yaml`銆乣modules/memory/config/hydra/memory.yaml`
    - 榛樿鍊煎悓姝ワ細`modules/memory/application/config.py`
  - Stage3 瓒呮椂鎻愬崌锛?
    - `memory.ingest.executor.job_timeout_s: 900`
    - 閰嶇疆鏂囦欢锛歚modules/memory/config/memory.config.yaml`銆乣modules/memory/config/hydra/memory.yaml`
    - 榛樿鍊煎悓姝ワ細`modules/memory/application/config.py`
    - 鎵ц鍣ㄩ粯璁ゅ€硷細`modules/memory/application/ingest_executor.py`

- 楠岃瘉锛圱est锛?
  - 鏈柊澧炵敤渚嬶紙閰嶇疆璋冩暣锛夛紱娌跨敤鏃㈡湁 ingest executor 鍗曟祴銆?


---

## 78. Perf锛氳瘉鎹榻?Embedding 鎵归噺鍖栦笌骞跺彂涓婇檺锛?026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - 璇佹嵁瀵归綈闃舵瀵规瘡涓?turn 閫愭潯 embedding锛屽鑷村ぇ閲忎覆琛岃姹備笌 Stage3 鍫靛銆?
  - 闇€瑕佸紩鍏ユ壒閲?embedding 涓庡苟鍙戜笂闄愶紝鍑忓皯璇锋眰娆℃暟骞剁ǔ瀹氬悶鍚愩€?

- 瀹炵幇锛圵hat锛?
  - 鎵归噺瀵归綈锛歚modules/memory/application/dialog_tkg_unified_extractor_v1.py`
    - 璇佹嵁瀵归綈鏀逛负鎵归噺 embedding锛坱urns + event queries锛夛紝绌轰簨浠剁洿鎺ヨ烦杩囧榻愩€?
    - 澧炲姞 `alignment_embed_batch_size` / `alignment_embed_concurrency` 鍙傛暟璇诲彇涓庡苟鍙戜俊鍙烽噺銆?
  - Embedding 閫傞厤锛歚modules/memory/application/embedding_adapter.py`
    - OpenAI 鍏煎 embedding 鏀寔鎵归噺 HTTP 璇锋眰锛坙ist input锛夈€?
    - Session 鏀逛负 thread-local锛岀Щ闄ゅ叏灞€閿佷互閲婃斁骞跺彂銆?
    - 缂撳瓨鍖呰淇濈暀 `encode_batch` 鑳藉姏锛岀‘淇濅笂灞傝兘璋冪敤鎵归噺鎺ュ彛銆?
  - 閰嶇疆琛ラ綈锛?
    - `memory.dialog.event_alignment.embed_batch_size: 128`
    - `memory.dialog.event_alignment.embed_concurrency: 8`
    - 瑕嗙洊锛歚modules/memory/config/memory.config.yaml`銆乣modules/memory/config/hydra/memory.yaml`銆侀粯璁ゅ€?`modules/memory/application/config.py`
  - 鏂囨。鍚屾锛?
    - `MOYAN_AGENT_INFRA/docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?鏂囨湰瀵硅瘽TKG绠＄嚎璇存槑.md`

- 楠岃瘉锛圱est锛?
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
    modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py`
  - 缁撴灉锛?*4 passed**


---

## 79. Fix锛欼ngest overwrite_existing 閫忎紶锛?026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - e2e 閲嶈窇鏃?`--overwrite-existing` 鏈敓鏁堬紝Stage3 鍛戒腑鏃?marker 鐩存帴璺宠繃锛屽鑷?graph/vector 涓嶆洿鏂般€?

- 瀹炵幇锛圵hat锛?
  - 璇锋眰閫忎紶锛歚MOYAN_AGENT_INFRA/benchmark/scripts/e2e_http_benchmark.py`
    - `--overwrite-existing` 涓嬪彂鍒?`client_meta.overwrite_existing=true`銆?
  - Stage3 閫忎紶锛歚modules/memory/api/server.py`
    - 浠?`client_meta.overwrite_existing` 璇诲彇骞朵紶鍏?`session_write(..., overwrite_existing=...)`銆?
  - 鏂囨。鍚屾锛?
    - `MOYAN_AGENT_INFRA/SDK浣跨敤璇存槑.md`
    - `MOYAN_AGENT_INFRA/寮€鍙戣€匒PI 璇存槑鏂囨。.md`
  - 鍗曟祴鏂板锛?
    - `modules/memory/tests/unit/test_ingest_job_overwrite_existing.py`

- 楠岃瘉锛圱est锛?
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
    modules/memory/tests/unit/test_ingest_job_overwrite_existing.py`
  - 缁撴灉锛?*1 skipped**锛坒astapi 鏈畨瑁咃級


---

## 80. Config锛氬彇娑堜簨浠朵笂闄愭埅鏂紙2026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - 鍏ㄥ眬 `max_events_per_session` 鎴柇浼氫涪澶卞悗缁?session 鐨勭湡瀹炰簨浠讹紝瑕嗙洊闈笉瓒炽€?

- 瀹炵幇锛圵hat锛?
  - 榛樿涓庨厤缃粺涓€涓衡€滀笉鎴柇鈥濓細
    - `memory.dialog.event_gate.max_events_per_session: 0`锛? 琛ㄧず鏃犻檺鍒讹級
    - 瑕嗙洊锛歚modules/memory/application/config.py`銆乣modules/memory/config/memory.config.yaml`銆乣modules/memory/config/hydra/memory.yaml`
  - 鏂囨。鍚屾锛?
    - `MOYAN_AGENT_INFRA/docs/鏃剁┖鐭ヨ瘑璁板繂绯荤粺鏋勫缓鐞嗚/5. 鏂囨湰灞傝璁?鏂囨湰瀵硅瘽TKG绠＄嚎璇存槑.md`
  - 鍗曟祴鏂板锛?
    - `modules/memory/tests/unit/test_dialog_event_settings_defaults.py`

- 楠岃瘉锛圱est锛?
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
    modules/memory/tests/unit/test_dialog_event_settings_defaults.py`
  - 缁撴灉锛?*1 passed**


---

## 81. TKG 鍥為摼淇 + overwrite 鍥炬竻鐞?+ reference time 绋冲畾锛?026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - 澶?session 杈撳叆鏃讹紝`D2:1` 杩欑被 turn_id 琚В鏋愭垚 `1`锛屽鑷翠簨浠?鐭ヨ瘑璇佹嵁鍥為摼閿欎綅銆?
  - `overwrite_existing` 浠呮竻鐞嗘棫 fact 鍚戦噺锛屽浘渚т簨浠?杈规畫鐣欙紝鍙洖鍙兘姹℃煋銆?
  - 缁熶竴鎶藉彇鍦ㄦ棤 session 鏃堕棿鏃舵瘡娈典娇鐢?`datetime.now()`锛屽苟鍙戝垎娈典細閫犳垚 reference time 涓嶄竴鑷淬€?

- 瀹炵幇锛圵hat锛?
  - 鍥為摼淇锛?
    - `modules/memory/domain/dialog_tkg_graph_v1.py`
    - 寤虹珛 `{turn_id/dia_id -> index}` 鏄犲皠锛屼紭鍏堟寜瀛楀吀瀹氫綅锛涙暟瀛楀熬閮ㄤ粎浣滀负鍏滃簳銆?
  - overwrite 鍥炬竻鐞嗭細
    - `modules/memory/session_write.py`
    - `overwrite_existing && write_events` 鏃惰皟鐢?`purge_source(source_id="dialog::{session_id}")`锛岀‘淇濆浘涓庡悜閲忎竴鑷淬€?
  - reference time 绋冲畾锛?
    - `modules/memory/application/dialog_tkg_unified_extractor_v1.py`
    - extractor 鏋勫缓鏃朵竴娆℃€х‘瀹?fallback reference time锛屽苟鐢ㄤ簬鎵€鏈夊垎娈典笂涓嬫枃銆?
  - 鍗曟祴鏂板锛?
    - `modules/memory/tests/unit/test_dialog_tkg_graph_v1.py`
    - `modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py`
    - `modules/memory/tests/unit/test_session_write_api.py`

- 楠岃瘉锛圱est锛?
  - `pytest -q \
    MOYAN_AGENT_INFRA/modules/memory/tests/unit/test_dialog_tkg_graph_v1.py \
    MOYAN_AGENT_INFRA/modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py \
    MOYAN_AGENT_INFRA/modules/memory/tests/unit/test_session_write_api.py`
  - 缁撴灉锛?*13 passed**


---

## 82. E2E 楠岃瘉锛歝onv-30 绔埌绔啓鍏?+ 妫€绱紙2026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - 鍦ㄥ洖閾?overwrite/reference_time 淇鍚庯紝杩涜涓€娆＄鍒扮楠岃瘉銆?

- 楠岃瘉锛圱est锛?
  - `MOYAN_AGENT_INFRA/benchmark/scripts/e2e_http_benchmark.py`锛坈onv-30锛屽惈 ingest+retrieval+judge锛?
  - 鍏抽敭鎸囨爣锛?
  - Stage3 瀹屾垚绾?61s

## 92. Observability锛欼ngest 鍒嗛樁娈佃€楁椂涓庡苟鍙戣娴嬶紙2026-01-25锛?

**鐩爣**
- 鍙娴?Stage2/Stage3 鐨勮€楁椂涓庣摱棰堝垎甯冿紙LLM 鎶藉彇 / 鍥惧啓鍏?/ 鍚戦噺鍐欏叆 / 鍙戝竷锛?
- 鏆撮湶 LLM/Embedding 瀹為檯骞跺彂锛坕nflight & max锛夌敤浜庢帓鏌ュ牭鐐?

**鍙樻洿**
- `modules/memory/application/metrics.py`
  - 鏂板 `llm_inflight` / `embedding_inflight` gauge锛堝惈 max锛?
  - 鏂板 ingest 鍚勯樁娈佃€楁椂璁℃暟锛坰um/count锛?
  - Prometheus 鏂囨湰瀵煎嚭鏂板瀵瑰簲鎸囨爣
- `modules/memory/application/llm_adapter.py`
  - 杩涘叆/閫€鍑?LLM 璋冪敤鏃剁淮鎶?inflight gauge
- `modules/memory/application/embedding_adapter.py`
  - 鍗曟 embedding 涓?batch chunk 缁存姢 inflight gauge
- `modules/memory/session_write.py`
  - 璁板綍 `timing_ms`锛歟xtract/build/graph_upsert/vector_write/publish/overwrite_delete/total
- `modules/memory/api/server.py`
  - Stage2/Stage3 璁℃椂鍐欏叆 job metrics锛坄stage2_ms` / `stage3_ms` 绛夛級
  - 灏?session_write 鐨?timing 閫忎紶骞跺啓鍏?metrics

**楠岃瘉**
- `/metrics_prom` 鍙湅鍒?`memory_llm_inflight` / `memory_embedding_inflight` 涓?`memory_ingest_*_ms_{sum,count}`銆?
- `/ingest/jobs/{job_id}` metrics 鍖呭惈 `stage2_ms` / `stage3_ms` 涓庡瓙椤癸紙extract/build/graph/vector/publish锛夈€?
- 娴嬭瘯锛歚pytest modules/memory/tests/unit/test_ingest_observability_metrics.py -q`
    - `graph_nodes_written=71`
    - `vector_points_written=522`
    - Judge accuracy锛?*0.864**锛坮esults 105锛?
  - 杈撳嚭鐩綍锛?
    - `MOYAN_AGENT_INFRA/benchmark/outputs/run_034_20260119_012115_conv-30/`

---

## 83. 缁熶竴鎶藉彇绋冲仴鎬т笌瑕嗙洊鎻愬崌锛堜簨浠剁疆淇″害/澶氫簨浠跺洖閾?骞跺彂瀹夊叏锛夛紙2026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - Review 鎸囧嚭锛氫簨浠剁疆淇″害缂哄け浼氳闈欓粯涓㈠純銆乷verwrite 娓呯悊瀛樺湪涓€鑷存€ч闄┿€乣max_events_per_session` 鍏ㄥ眬鎴柇銆乵ulti鈥慹vent 鍥為摼缂哄け銆佸苟鍙?LLM 璋冪敤绾跨▼瀹夊叏闅愭偅銆?

- 瀹炵幇锛圵hat锛?
  - 浜嬩欢缃俊搴︾己澶变笉鍐嶅綊闆讹細
    - `modules/memory/application/dialog_tkg_unified_extractor_v1.py`
    - `modules/memory/application/event_extractor_dialog_tkg_v1.py`
    - 缂哄け/绌哄€间繚鎸佷负 `None`锛屼笉瑙﹀彂 `min_event_confidence` 涓㈠純銆?
  - 鎸?session 鎴柇浜嬩欢鏁帮細
    - `modules/memory/application/dialog_tkg_unified_extractor_v1.py`
    - `modules/memory/application/event_extractor_dialog_tkg_v1.py`
    - `max_events_per_session` 浠庘€滃叏灞€鎴柇鈥濇敼涓衡€滄寜 session 璁℃暟鈥濄€?
  - 骞跺彂瀹夊叏锛?
    - `modules/memory/application/dialog_tkg_unified_extractor_v1.py`
    - `modules/memory/application/event_extractor_dialog_tkg_v1.py`
    - extractor 鍐呴儴鏀逛负绾跨▼鏈湴 LLM adapter锛岄伩鍏嶅绾跨▼鍏变韩娼滃湪闈炵嚎绋嬪畨鍏ㄥ璞°€?
  - multi鈥慹vent 鍥為摼澧炲己锛?
    - `modules/memory/domain/dialog_tkg_vector_index_v1.py`
    - `modules/memory/retrieval.py`
    - utterance metadata 鍐欏叆 `tkg_event_ids`锛堝浜嬩欢锛夛紱妫€绱㈢鏀寔澶氫簨浠舵槧灏勫洖閾俱€?
  - overwrite 涓€鑷存€х瓥鐣ヨ皟鏁达細
    - `modules/memory/session_write.py`
    - 浠呭綋 graph store 鏀寔 `upsert_graph_v0` 鏃讹紝overwrite 鑷姩鎻愬崌涓?`graph_policy=require`锛岄伩鍏嶅浘澶辫触瀵艰嚧 vector鈥憃nly 鐘舵€併€?

- 楠岃瘉锛圱est锛?
  - `pytest -q \
    modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py \
    modules/memory/tests/unit/test_dialog_tkg_vector_index_v1.py \
    modules/memory/tests/unit/test_retrieval_dialog_v2.py \
    modules/memory/tests/unit/test_session_write_api.py`
  - 缁撴灉锛?*21 passed**

---

## 84. 缁熶竴鎶藉彇姝ｅ垯淇涓庤鐩栧啓鍏ュけ璐ュ厹搴曪紙2026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - PR Review 鎸囧嚭缁熶竴鎶藉彇涓殑鍙傝€冩椂闂磋В鏋愭鍒欏け鏁堬紱瑕嗙洊鍐欏叆鏃?purge 鎴愬姛浣?graph upsert 澶辫触浼氬鑷村浘绌烘礊銆?

- 瀹炵幇锛圵hat锛?
  - 淇鍙傝€冩椂闂磋В鏋愭鍒欙細
    - `modules/memory/application/dialog_tkg_unified_extractor_v1.py`
    - 浣跨敤姝ｇ‘鐨?`\d` 鎹曡幏锛岀‘淇?`hh:mm am/pm on Month day, year` 鑳借В鏋愩€?
  - 瑕嗙洊鍐欏叆澶辫触鍏滃簳锛?
    - `modules/memory/session_write.py`
    - 鑻?purge 宸叉垚鍔熻€?graph upsert 澶辫触锛屽己鍒跺け璐ュ苟瑙﹀彂閲嶈瘯锛岄伩鍏嶉潤榛樼┖娲炪€?

- 楠岃瘉锛圱est锛?
  - 鏈柊澧炴祴璇曪紙淇鐐瑰眬閮ㄤ笖宸叉湁鐩稿叧鍗曟祴瑕嗙洊锛夈€?

---

## 85. 閫昏緫浜嬩欢 ID 鍐茬獊瑙勯伩锛?026-01-19锛?

- 鑳屾櫙锛圵hy锛?
  - 鍚屼竴 turn 鎶藉彇澶氫簨浠舵椂锛屼娇鐢ㄩ涓?turn 鐢熸垚 `logical_event_id` 浼氬啿绐佸苟瀵艰嚧妫€绱㈠悎骞躲€?

- 瀹炵幇锛圵hat锛?
  - 浠呭湪鈥滃崟 turn 涓旇 turn 鍙搴斾竴涓簨浠垛€濇椂璁剧疆 `logical_event_id`锛岄伩鍏嶅浜嬩欢鍚堝苟锛?
    - `modules/memory/domain/dialog_tkg_graph_v1.py`

- 楠岃瘉锛圱est锛?
  - `pytest -q modules/memory/tests/unit/test_dialog_tkg_graph_v1.py`

---

## 86. Milvus vector store adapter (2026-01-22)

- Why:
  - Add a Milvus backend compatible with the existing Qdrant vector-store contract.

- What:
  - Added MilvusStore (pymilvus) with upsert/search/get/delete/ensure_collections.
  - create_service now selects milvus when memory.vector_store.kind == "milvus".
  - Documented MILVUS_HOST/MILVUS_PORT alongside Qdrant in memory.config.yaml.

- Test:
  - Not run (local environment missing pymilvus/uv).
---

## 87. Tenant-based vector store routing (2026-01-22)

- Why:
  - Allow online migration by routing per-tenant requests to Qdrant or Milvus without changing default config.

- What:
  - Added VectorStoreRouter with a temporary in-memory route table (tenant -> backend) and per-request routing logs.
  - QdrantStore now exposes tenant_exists() using points/count for tenant probing.
  - API request context is captured in middleware and used to log route decisions.

- Test:
  - Added unit tests: modules/memory/tests/unit/test_vector_store_router.py
- Update (2026-01-23):
  - Worker-side ingest now sets request context for route logs (request_id/tenant_id/path).

---

## 88. Mainflow retrieval fixes (threshold/summary/time) (2026-01-24)

- Why:
  - Address dialog_v2 recall failures caused by vector threshold filtering, summary topic drift, and missing absolute timestamps.

- What:
  - Enabled ANN fallback when threshold clears all hits (`relax_threshold_on_empty: true`) in config.
  - Graph search now returns `desc`, and dialog_v2 E_event_vec evidence text concatenates summary + desc.
  - Added fulltext index on Event.summary + Event.desc and prefer it in graph search.
  - Unified/event extractor prompts now enforce output language to match source turns (no translation).
  - Unified extractor prompt updated to force summaries to include key prices/fees/dates when present.
  - Session write fills missing `timestamp_iso` using reference time + interval, so t_abs/recency are available.

- Test:
  - `python -m pytest modules/memory/tests/unit/test_retrieval_dialog_v2.py modules/memory/tests/unit/test_session_write_timestamp_fill.py`

---

## 89. Language guard + event mapping fix (2026-01-24)

- Why:
  - LLM output language drift (Chinese turns producing English summaries) and a graph build bug causing event summaries/turn links to be overwritten.

- What:
  - Strengthened prompts: per-item language must match its own source_turn_ids (no mixing/translation).
  - Added unified extractor language validation + one retry with explicit language hints.
  - Added schema stats tracing for raw LLM outputs.
  - Fixed dialog graph build to use per-event summary/source_turn_ids (no shared outer-loop variables).

- Test:
  - `python -m pytest modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py`
  - Manual smoke (session_write + graph explain) on a bilingual 4-turn sample.

---

## 90. Replace E_graph with E_event_vec (2026-01-24)

- Why:
  - Graph fulltext is keyword-based and noisy; event-level semantic recall should be the primary route.

- What:
  - Use event vector index (`source=tkg_dialog_event_index_v1`) instead of graph fulltext for dialog_v2 E_event_vec route.
  - GraphService now writes event vectors with `summary+desc`, `tkg_event_id`, logical `event_id`, and `timestamp_iso`.
  - Dialog graph events now carry `user_id` and `memory_domain` for vector filtering.
  - Default internal exclusions now hide `tkg_dialog_event_index_v1` from generic /search.
  - Debug call renamed to `event_search_event_vec`.

- Test:
  - `python -m pytest modules/memory/tests/unit/test_retrieval_dialog_v2.py modules/memory/tests/integration/test_dialog_v2_retrieval_integration.py modules/memory/tests/unit/test_qdrant_filter_exclude_sources.py`

---

## 91. Ingest concurrency improvements (LLM + embedding) (2026-01-25)

- Why:
  - Ingest speed was bottlenecked by conservative defaults and serial embedding batches.

- What:
  - Raised default LLM concurrency fallback from 2 鈫?8 (still bounded by `MEMORY_LLM_MAX_CONCURRENT`).
  - Parallelized event alignment embedding batches inside unified extractor.
  - Added embedding batch concurrency for vectorization (config: `memory.vector_store.embedding.embed_concurrency`).
  - Updated config defaults for embed concurrency in YAML configs.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py -q`

---

## 92. Backfill Qdrant metadata for topic fields (2026-01-29)

- Why:
  - Topic backfill ran for Neo4j but Qdrant coverage stayed at 0 because updates targeted `metadata.node_id` and wrote top-level payload instead of `metadata.*`.

- What:
  - Reworked `backfill_event_topics.py` to build an event→point index from Qdrant scroll using `event_id/tkg_event_id/tkg_event_ids/node_id`.
  - Merged topic fields into existing `payload.metadata` and wrote back per point id (no metadata wipe).
  - Re-ran Qdrant backfill and re-exported coverage report for verification.

- Test:
  - `python -m pytest modules/memory/tests/unit/test_qdrant_filter_topic_fields.py modules/memory/tests/unit/test_dialog_tkg_graph_v1.py::test_dialog_graph_upsert_v1_derives_time_bucket -q`
  - `PYTHONPATH=. python modules/memory/scripts/backfill_event_topics.py --apply-qdrant --limit 5000`
  - `python modules/memory/scripts/backup_qdrant.py --host 127.0.0.1 --port 6333 --collection memory_text --out modules/memory/outputs/qdrant_text.jsonl`
  - `python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl`

---

## 93. Event-only coverage reporting (2026-01-29)

- Why:
  - Overall coverage was diluted by non-event points. We need event-only coverage for Phase 0.5 gating.

- What:
  - Added `--event-only` + `--event-sources` to `topic_coverage_report.py`.
  - Default event sources: `tkg_dialog_event_index_v1`, `dialog_unified`.
  - New unit test verifies non-event entries are excluded from totals.

- Test:
  - `python -m pytest modules/memory/tests/unit/test_topic_coverage_report.py -q`
  - `python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only`

---

## 94. Vocab expansion + normalization backfill loop (2026-01-29)

- Why:
  - Event coverage plateaued because `_uncategorized/*` was treated as final. We need vocab expansion and allow re-normalization to lift coverage.

- What:
  - Expanded vocab: added paths/tags/synonyms/rules for business, dance, volunteering/community, mentorship, leisure, attendance, art, outdoor.
  - TopicNormalizer now treats `_uncategorized/*` as remappable (re-normalizes during backfill).
  - normalization_queue_backfill updated to merge Qdrant `payload.metadata` via point index (event_id/tkg_event_id/tkg_event_ids/node_id).
  - Re-ran backfill to update Neo4j + Qdrant with new vocab.

- Test:
  - `python -m pytest modules/memory/tests/unit/test_normalization_rules_no_conflict.py modules/memory/tests/unit/test_topic_normalizer.py modules/memory/tests/unit/test_normalization_queue_backfill.py -q`
  - `PYTHONPATH=. python modules/memory/scripts/backfill_event_topics.py --apply-neo4j --apply-qdrant --limit 50000`
  - `python modules/memory/scripts/backup_qdrant.py --host 127.0.0.1 --port 6333 --collection memory_text --out modules/memory/outputs/qdrant_text.jsonl`
  - `python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only`

---

## 95. Coverage filters by tenant/domain/source (2026-01-29)

- Why:
  - Benchmark-heavy data can bias vocab expansion. Coverage must be computed per-tenant/domain/source.

- What:
  - Added `--tenant`, `--memory-domain`, `--source` filters to `topic_coverage_report.py`.
  - New unit test ensures tenant filter works with event-only mode.

- Test:
  - `python -m pytest modules/memory/tests/unit/test_topic_coverage_report.py -q`
  - `python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only --tenant locomo_bench`
  - `python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only --tenant local`

---

## 96. Keyword derivation + backfill (2026-01-29)

- Why:
  - Historical events had no keywords; coverage stayed 0 even after topic/tags backfill.

- What:
  - TopicNormalizer now derives lightweight keywords from summary/desc/topic_id when missing.
  - Added unit test for keyword derivation.
  - Re-ran backfill to write keywords to Neo4j + Qdrant metadata.

- Test:
  - `python -m pytest modules/memory/tests/unit/test_topic_normalizer.py -q`
  - `PYTHONPATH=. python modules/memory/scripts/backfill_event_topics.py --apply-neo4j --apply-qdrant --limit 50000`
  - `python modules/memory/scripts/backup_qdrant.py --host 127.0.0.1 --port 6333 --collection memory_text --out modules/memory/outputs/qdrant_text.jsonl`
  - `python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only`

---

## 97. Event index baseline coverage (2026-01-29)

- Why:
  - Coverage gating should align with actual event vector retrieval, not diluted by non-event points.

- What:
  - Computed baseline coverage with `--source tkg_dialog_event_index_v1` (event index only).
  - This is the primary metric for Phase 0.5 Go/No-Go and future vocab iterations.

- Test:
  - `python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only --source tkg_dialog_event_index_v1`

---

## 98. State property distribution probe (2026-01-29)

- Why:
  - Phase 3 needs Top-3 state properties. We need a data-driven prior instead of guesswork.

- What:
  - Added `state_property_distribution.py` to estimate candidate State properties from event index text using heuristic triggers.
  - Added unit test for distribution script.
  - Generated baseline report from `tkg_dialog_event_index_v1` to guide Phase 3 property selection.

- Test:
  - `python -m pytest modules/memory/tests/unit/test_state_property_distribution.py -q`
  - `python modules/memory/scripts/state_property_distribution.py --input modules/memory/outputs/qdrant_text.jsonl --source tkg_dialog_event_index_v1 --output modules/memory/outputs/state_property_distribution_event_index.json`

---

## 99. State chain infrastructure (Phase 3 kick-off) (2026-01-29)

- Why:
  - Phase 3 requires deterministic state updates, CURRENT pointer, and TRANSITIONS_TO chain.

- What:
  - Extended `State` model with raw_value/confidence/last_seen/source_event_id/extractor_version/status.
  - Added Neo4j constraints for `StateKey` and relationship mapping for `TRANSITIONS_TO`.
  - Implemented `apply_state_update`, `get_current_state`, `get_state_at_time` in `Neo4jStore`.
  - Added GraphService wrappers for state operations.
  - Added integration test for state chain updates (create → touch → update).

- Test:
  - `pytest modules/memory/tests/integration/test_state_chain_update_integration.py -q`

---

## 100. State candidates extraction + session write updates (2026-01-29)

- Why:
  - Phase 3 needs state updates to flow from extraction → graph write deterministically.

- What:
  - Unified extractor now parses `states` and normalizes against `state_properties.yaml` + allowlist.
  - Prompt updated with State rules (subject_ref/property/value/negation/time).
  - Session write resolves `subject_ref` → entity_id using `speaker_entity_map` and applies state updates with confidence gating.
  - Added support for raw_value + confidence metadata on State nodes.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_session_write_graph_upsert.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_session_write_api.py -q`
  - `NEO4J_URI=bolt://127.0.0.1:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=moyan_secure_2024 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/integration/test_state_chain_update_integration.py -q`

---

## 101. Local backfill + coverage check (benchmark tenants) (2026-01-29)

- Why:
  - Validate vocab expansion + backfill loop on local benchmark data before moving to larger tenants.

- What:
  - Backed up Qdrant points to JSONL for reproducible coverage reporting.
  - Ran `backfill_event_topics.py` to update Neo4j + Qdrant payloads.
  - Recomputed coverage on event-only scope and event index scope.

- Result:
  - Event-only coverage stayed at ~0.3096 after backfill.
  - Event-index coverage remained ~0.9895 (already high).
  - Indicates low coverage is dominated by non-event sources or points without event metadata; further gains require
    expanding normalization inputs or source-specific extraction.

- Test/Run:
  - `PYTHONPATH=. python modules/memory/scripts/backup_qdrant.py --host 127.0.0.1 --port 6333 --collection memory_text --out modules/memory/outputs/qdrant_text.jsonl`
  - `PYTHONPATH=. python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only --output modules/memory/outputs/topic_coverage_report_before.json`
  - `PYTHONPATH=. python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only --source tkg_dialog_event_index_v1 --output modules/memory/outputs/topic_coverage_report_event_index_before.json`
  - `NEO4J_URI=bolt://127.0.0.1:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=moyan_secure_2024 QDRANT_HOST=127.0.0.1 QDRANT_PORT=6333 PYTHONPATH=. python modules/memory/scripts/backfill_event_topics.py --apply-neo4j --apply-qdrant --limit 50000`
  - `PYTHONPATH=. python modules/memory/scripts/backup_qdrant.py --host 127.0.0.1 --port 6333 --collection memory_text --out modules/memory/outputs/qdrant_text.jsonl`
  - `PYTHONPATH=. python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only --output modules/memory/outputs/topic_coverage_report_after.json`
  - `PYTHONPATH=. python modules/memory/scripts/topic_coverage_report.py --input modules/memory/outputs/qdrant_text.jsonl --event-only --source tkg_dialog_event_index_v1 --output modules/memory/outputs/topic_coverage_report_event_index_after.json`

---

## 102. Event index coverage shortcut (2026-01-29)

- Why:
  - We gate vocab coverage by Event Index only; avoid dilution from utterance points.

- What:
  - Added `--event-index-only` to `topic_coverage_report.py` to lock both event detection and source filter to
    `tkg_dialog_event_index_v1`.
  - Added unit test to ensure the shortcut only counts event-index points.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_topic_coverage_report.py -q`

---

## 103. State MVP allowlist from vocab (2026-01-29)

- Why:
  - Phase 3 MVP should only extract Top-3 state properties by default to avoid noise.

- What:
  - Added `mvp: true` markers to `state_properties.yaml` for job_status/relationship_status/mood.
  - Unified extractor defaults to MVP allowlist when `MEMORY_STATE_PROPERTIES` is unset.
  - Added unit test to ensure non-MVP properties are filtered by default.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py -q`

---

## 104. State change query (Phase 3 query surface) (2026-01-29)

- Why:
  - Phase 3 requires a minimal "what-changed" query surface (range query over state changes).

- What:
  - Added `get_state_changes()` to `Neo4jStore` and `GraphService` (filter by valid_from range).
  - Extended integration test to validate change list ordering and contents.

- Test:
  - `NEO4J_URI=bolt://127.0.0.1:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=moyan_secure_2024 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/integration/test_state_chain_update_integration.py -q`

---

## 105. State read API endpoints (Phase 3 closure) (2026-01-29)

- Why:
  - Phase 3 requires external read surface (current / at_time / changes) to validate state chain end-to-end.

- What:
  - Added `/memory/state/current`, `/memory/state/at_time`, `/memory/state/changes` endpoints.
  - Added ISO datetime parsing helper and scope mapping for `/memory/state/*`.
  - Added unit tests with graph stub to validate request → graph args mapping.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_memory_state_endpoints.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_api_scope_coverage.py -q`

---

## 106. Pending + out-of-order state handling (2026-01-29)

- Why:
  - Phase 3 requires safe handling for low-confidence and out-of-order updates without corrupting CURRENT chain.

- What:
  - Added `PendingState` schema + indexes.
  - `apply_state_update` now records low-confidence updates as `PendingState` (status=pending, reason=low_confidence).
  - Out-of-order updates (`valid_from < current.valid_from`) are diverted to `PendingState` (reason=out_of_order).
  - Session write now routes low-confidence state candidates into pending instead of dropping.
  - Integration test updated to assert out-of-order creates pending and preserves CURRENT.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/integration/test_state_chain_update_integration.py -q`

---

## 107. Pending review endpoints (Phase 3 closure) (2026-01-29)

- Why:
  - Phase 3 needs human-in-the-loop control over PendingState (list / approve / reject).

- What:
  - Added `/memory/state/pending/list|approve|reject` endpoints (admin scope).
  - Added PendingState list/approve/reject methods in GraphService + Neo4jStore.
  - Updated API/SDK docs with PendingState usage.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_memory_state_endpoints.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_api_scope_coverage.py -q`

---

## 108. State business wrappers (what-changed / time-since) (2026-01-29)

- Why:
  - Phase 3 needs business-friendly wrappers on top of state changes (what-changed / time-since).

- What:
  - Added `/memory/state/what-changed` (alias to changes).
  - Added `/memory/state/time-since` (compute time since last change).
  - Extended unit tests and updated API/SDK docs.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_memory_state_endpoints.py -q`

---

## 109. Vocab path migration (2026-01-29)

- Why:
  - Vocab files are module assets; move from docs to `modules/memory/vocab` and update all references.

- What:
  - Moved vocab YAMLs to `modules/memory/vocab`.
  - Updated TopicNormalizer and state vocab loader paths.
  - Updated docs + tests to new location.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_topic_normalizer.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py -q`
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_normalization_rules_no_conflict.py -q`
  - `source .venv/bin/activate && pytest modules/memory -q`

---

## 110. Topic timeline endpoint (Phase 4 / P0) (2026-01-29)

- Why:
  - Expose TKG topic timeline as a semantic API with hard filters and timeline ordering.

- What:
  - Added `/memory/v1/topic-timeline` endpoint (hard filter by `topic_path/topic_id`, retrieval fallback).
  - Added Neo4j queries: `query_events_by_topic` + `query_events_by_ids`.
  - Added GraphService wrapper `topic_timeline` for batch timeline reads.
  - Updated API/SDK docs for the new endpoint (beta semantics).

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_memory_topic_timeline.py -q`

---

## 111. Entity profile endpoint (Phase 4 / P0) (2026-01-29)

- Why:
  - Provide entity-centric semantic output (facts / relations / recent events) for UI sidebars.

- What:
  - Added `/memory/v1/entity-profile` endpoint with entity resolve + profile aggregation.
  - Added Neo4j queries: `query_entity_detail`, `query_entity_knowledge`, `query_entity_relations`.
  - Added GraphService wrappers for entity detail/facts/relations.
  - Updated API/SDK docs with entity-profile usage (beta).

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_memory_entity_profile.py -q`

---

## 112. Quotes endpoint (Phase 4 / P0) (2026-01-29)

- Why:
  - Provide utterance-level quotes for entities/topics with evidence anchors.

- What:
  - Added `/memory/v1/quotes` endpoint with entity/topic filters.
  - Added unit test for quotes (entity path).
  - Updated API/SDK docs with quotes usage.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_memory_quotes.py -q`

---

## 113. Relations endpoint (Phase 4 / P0) (2026-01-29)

- Why:
  - Expose entity relationship strength based on co-involved events within a time range.

- What:
  - Added `/memory/v1/relations` endpoint with entity resolve + event-based aggregation.
  - Added Neo4j query `query_entity_relations_by_events`.
  - Added GraphService wrapper `entity_relations_by_events`.
  - Updated API/SDK docs with relations usage.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_memory_relations.py -q`

---

## 114. Time-since endpoint (Phase 4 / P0) (2026-01-29)

- Why:
  - Provide a lightweight “last mentioned + days ago” view for topics/entities.

- What:
  - Added `/memory/v1/time-since` endpoint with topic/entity resolution.
  - Uses topic timeline / entity events as base, computes last_mentioned + days_ago.
  - Updated API/SDK docs with time-since usage.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_memory_time_since.py -q`

---

## 115. Phase 5 evaluation plan + scripts (2026-01-29)

- Why:
  - Establish measurable quality gates for Phase 4 semantic APIs.

- What:
  - Added Phase 5 evaluation plan doc with metrics/thresholds.
  - Added ground-truth template samples under `modules/memory/data/phase5/ground_truth`.
  - Added Phase 5 evaluation scripts + shared metrics/utils.
  - Added unit tests for metrics helpers.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_phase5_metrics.py -q`

---

## 116. Phase 5 LoCoMo ground-truth + eval wiring (2026-01-30)

- Why:
  - Run Phase 5 evaluation on real LoCoMo ingest (conv-26) after LLM extraction,
    and align eval payloads with API limit semantics.

- What:
  - Added `build_locomo_ground_truth.py` to generate Phase 5 ground truth from Neo4j
    (topic-timeline/time-since/entity-profile/relations/quotes).
  - Updated `eval_entity_profile.py` to pass facts/relations/events limits inferred from samples.
  - Updated `eval_quotes.py` to pass limit inferred from samples.

- Test:
  - `python modules/memory/scripts/phase5/build_locomo_ground_truth.py --tenant-id locomo_bench_phase5 --user-token locomo_user_conv-26`
  - `python modules/memory/scripts/phase5/eval_entity_profile.py --input modules/memory/data/phase5/ground_truth/locomo_conv26_phase5/entity_profile.jsonl --base-url http://127.0.0.1:8000 --tenant-id locomo_bench_phase5`
  - `python modules/memory/scripts/phase5/eval_quotes.py --input modules/memory/data/phase5/ground_truth/locomo_conv26_phase5/quotes.jsonl --base-url http://127.0.0.1:8000 --tenant-id locomo_bench_phase5`

---

## 117. Phase 5 LoCoMo evaluation summary + coverage alignment (2026-01-30)

- Why:
  - Provide a clear Phase 5 outcome summary aligned to coverage and API quality thresholds.

- What:
  - Added a consolidated Phase 5 report for LoCoMo conv-26 with pass/fail against thresholds:
    `modules/memory/outputs/phase5/locomo_conv26_phase5/phase5_report.md`.
  - Included coverage metrics (topic_path/tags/keywords/_uncategorized) and API results,
    plus the root cause for entity-profile relations (missing CO_OCCURS_WITH edges).

- Test:
  - N/A (report-only).

---

## 118. Build CO_OCCURS_WITH from Event co-occurrence (2026-01-30)

- Why:
  - Entity-profile relations rely on `CO_OCCURS_WITH`, but LoCoMo ingest lacks TimeSlice-based cooccurs.
  - Add Event-based cooccurrence builder to close Phase 5 relations gap.

- What:
  - Added Neo4j builder `build_cooccurs_from_events` (Event → INVOLVES → Entity pairs).
  - Extended graph service and admin endpoint `POST /graph/v0/admin/build_cooccurs` with `mode=timeslice|event`.
  - Updated docs: graph_v0 usage, API quickstart, retrieval workflow, developer API doc, SDK usage.
  - Added unit test for event mode routing in graph admin endpoint.

- Test:
  - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest modules/memory/tests/unit/test_graph_api_endpoints.py -q`

---

## 119. Phase 5 cooccurs rebuild + entity_profile eval fix (2026-01-30)

- Why:
  - Build `CO_OCCURS_WITH` from Event co-involvement to unblock entity-profile relations.
  - Align eval precision with expected entity_id matching.

- What:
  - Restarted server to load event-mode cooccurs builder, executed:
    - `POST /graph/v0/admin/build_cooccurs` with `mode=event` (tenant: locomo_bench_phase5).
  - Updated entity-profile evaluation to prefer `entity_id` over `name`.
  - Rebuilt LoCoMo ground truth and re-ran Phase 5 evaluation.
  - Updated Phase 5 report.

- Test:
  - `PYTHONPATH=. python modules/memory/scripts/phase5/build_locomo_ground_truth.py --tenant-id locomo_bench_phase5 --user-token locomo_user_conv-26 --output-dir modules/memory/data/phase5/ground_truth/locomo_conv26_phase5`
  - `PYTHONPATH=. python modules/memory/scripts/phase5/eval_entity_profile.py --input modules/memory/data/phase5/ground_truth/locomo_conv26_phase5/entity_profile.jsonl --base-url http://127.0.0.1:8000 --tenant-id locomo_bench_phase5 --output modules/memory/outputs/phase5/locomo_conv26_phase5/entity_profile_report.json`

---

## 92. Extract speaker from "Name: text" turns (2026-01-31)

- Why:
  - Queries embed speaker in text while role=simple user, which collapses entities to "user".

- What:
  - Parse leading "Name:" when speaker is missing and use it as speaker.
  - Strip the prefix from text and keep original in `text_raw` (only when extracted).

- Test:
  - Not run (manual verification only).

---

## 93. Semantic API precision improvements (relations/quotes/topic_timeline/time_since) (2026-02-01)

- Why:
  - Improve semantic match rate without altering default/simple behavior.

- What:
  - Added optional query hints (`topic_text`/`topic`) for `/memory/quotes` (complex path).
  - Added `relations_evidence` + `relationship_summary` for `/memory/relations` when `other_entity` is provided (complex path).
  - Added keyword filtering for `/memory/topic-timeline` (complex path).
  - Return non-404 not_found payloads for `/memory/time-since` on complex path.

- Test:
  - Not run (local semantic API tests expected).

---

## 2026-01-29

- Add semantic HTTP endpoints (/memory/*) behind feature flag `MEMORY_API_SEMANTIC_ENABLED`.
- Add semantic service layer + request models; extend graph queries with topic/user/domain filters.
- Tests: `modules/memory/tests/unit/test_semantic_api_endpoints.py` (stub-based).

### 语义接口文本解析（complex_search）(2026-01-29)

- **范围**：`modules/memory/contracts/semantic_api_models.py` 新增 `event_text/entity_text/complex_search`；
  `modules/memory/api/server.py` 增加文本解析与分流；
  `modules/memory/application/semantic_service.py` 修复 entity_id 解析；
  `service_新api/local_semantic_api_test.ps1` 支持文本参数；
  `modules/memory/tests/unit/test_semantic_api_endpoints.py` 增加解析测试；
  文档同步更新。
- **实现**：默认复用 `/graph/v0/entities/resolve` + `/graph/v1/search`；
  `complex_search=true` 时走 `/retrieval/dialog/v2` 再定位 event/entity。
- **验证**：`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest modules/memory/tests/unit/test_semantic_api_endpoints.py -q`

