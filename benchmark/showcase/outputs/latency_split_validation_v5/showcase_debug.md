# Showcase Debug Report: 中文时序记忆体验包 V1

> 这是供内部开发者排查问题使用的调试报告。对外请使用 showcase_report.md。
> 这里记录的答案、证据与耗时，均来自真实 Memory 服务本次运行返回；脚本不会在本地伪造回答。

## Technical Summary
- generated_at: `2026-03-10T09:59:48.810713`
- pack_id: `showcase_pack_v1`
- target_base_url: `https://zdfdulpnyaci.sealoshzh.site/api/v1/memory`
- ingest_status: `SKIPPED`
- queries: `19`
- correct: `15`
- accuracy: `78.9%`
- retrieval_latency: `mean=780ms p50=775ms p95=1257ms`
- qa_latency: `mean=3702ms p50=3802ms p95=6263ms`
- remote_total_latency: `mean=4501ms p50=4478ms p95=6932ms`
- client_roundtrip_latency: `mean=5648ms p50=5017ms p95=10473ms`
- avg_tokens: `prompt=1371.8 completion=141.6`
- ingest_metrics: `kept_turns=60, graph_nodes_written=23, vector_points_written=86`

## Per-Query Details

### ❌ [01] q01 · Fact
- **Question**: Mia 正在做的内部工具项目代号叫什么？
- **Answer**: insufficient information
- **Expected**: Aurora
- **Correct**: False
- **Retrieval latency**: 800ms
- **QA latency**: 491ms
- **Remote total latency**: 1311ms
- **Client round-trip latency**: 1507ms
- **Prompt tokens**: 1407
- **Completion tokens**: 3
- **Commentary**: 这题本该是最稳定的基础记忆，答错说明核心事实没有被稳稳取回。
- **Evidence**:
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 停止每周二瑜伽，改为周日早上沿河骑车 二月开始就停了
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 从二月起停止周二瑜伽，改为周日早上沿河骑车 运动习惯变更
- [E_vec] 2025-07-02T19:18:00: Leo: 周末运动有没有断掉？
- [E_vec] 2025-07-02T19:17:00: Mia: 对，靠过道已经成固定选择了。
- [E_vec] 2025-07-02T19:14:00: Leo: 你现在早上还是喝咖啡吗？

### ❌ [02] q02 · Fact
- **Question**: Mia 把供应商联系人主要记在哪里？
- **Answer**: insufficient information
- **Expected**: Notion
- **Correct**: False
- **Retrieval latency**: 809ms
- **QA latency**: 566ms
- **Remote total latency**: 1395ms
- **Client round-trip latency**: 1535ms
- **Prompt tokens**: 1404
- **Completion tokens**: 3
- **Commentary**: 这题本该是最稳定的基础记忆，答错说明核心事实没有被稳稳取回。
- **Evidence**:
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 停止每周二瑜伽，改为周日早上沿河骑车 二月开始就停了
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 从二月起停止周二瑜伽，改为周日早上沿河骑车 运动习惯变更
- [E_vec] 2025-07-02T19:18:00: Leo: 周末运动有没有断掉？
- [E_vec] 2025-07-02T19:17:00: Mia: 对，靠过道已经成固定选择了。
- [E_vec] 2025-07-02T19:14:00: Leo: 你现在早上还是喝咖啡吗？

### ✅ [03] q03 · Update
- **Question**: Mia 现在早上主要喝什么，而不是之前那种饮料？
- **Answer**: Mia 现在早上主要喝 **茉莉花茶**，而不是之前那种饮料（咖啡）。

Evidence:  
- Entries [6], [7], [13], and [14] all consistently state: **“Mia 早上以茉莉花茶为主，咖啡只是偶尔喝”**。  
- This indicates a clear, sustained preference shift:茉莉花茶 is now the primary morning beverage; coffee has been downgraded to occasional use.

No evidence mentions any other beverage replacing coffee — only jasmine tea is specified as the main morning drink.

✅ Answer: **茉莉花茶**
- **Expected**: 茉莉花茶
- **Correct**: True
- **Retrieval latency**: 518ms
- **QA latency**: 3624ms
- **Remote total latency**: 4160ms
- **Client round-trip latency**: 4273ms
- **Prompt tokens**: 1145
- **Completion tokens**: 128
- **Matched aliases**: 茉莉花茶, jasmine tea
- **Commentary**: 这题验证系统有没有抓住更新后的事实，而不是停留在旧记忆里。
- **Evidence**:
- [E_event_vec] 2025-08-18T21:04:00+00:00: Mia 因为长途时窗边位会让她晕车更严重而放弃窗边位，改坐靠过道 过去状态变更并持续
- [K_vec] unknown: Mia 周日早上坚持骑车
- [K_vec] unknown: Mia 周日早上坚持骑车
- [K_vec] unknown: Mia 坐车固定选择靠过道
- [K_vec] unknown: Mia 坐车固定选择靠过道

### ✅ [04] q04 · Temporal
- **Question**: Mia 三月最终去见客户的城市是哪里？
- **Answer**: 苏州

依据证据 [14]：  
(Event) id=showcase_6abbcffd5f_s3_10, ts=2025-03-22T18:48:00+00:00  
**Mia 将苏州出差报销票据收好放进第二层抽屉的黄色文件夹**

该事件时间戳为 2025-03-22（三月），明确提及“苏州出差”，且是报销票据——说明 Mia 在三月确有赴苏州的公务出行；结合问题“Mia 三月最终去见客户的城市是哪里？”，“出差”在职场语境中通常即指见客户，且该条是三月唯一明确出现的城市信息，无其他城市被提及。

因此，答案是：**苏州**。
- **Expected**: 苏州
- **Correct**: True
- **Retrieval latency**: 775ms
- **QA latency**: 4375ms
- **Remote total latency**: 5170ms
- **Client round-trip latency**: 5308ms
- **Prompt tokens**: 1408
- **Completion tokens**: 180
- **Matched aliases**: 苏州
- **Commentary**: 这题要求系统回答明确的时间或最终时间状态。
- **Evidence**:
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 停止每周二瑜伽，改为周日早上沿河骑车 二月开始就停了
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 从二月起停止周二瑜伽，改为周日早上沿河骑车 运动习惯变更
- [E_vec] 2025-07-02T19:18:00: Leo: 周末运动有没有断掉？
- [E_vec] 2025-07-02T19:17:00: Mia: 对，靠过道已经成固定选择了。
- [E_vec] 2025-07-02T19:14:00: Leo: 你现在早上还是喝咖啡吗？

### ❌ [05] q05 · Update
- **Question**: Aurora 的后端后来是从什么框架改成了什么框架？
- **Answer**: insufficient information

The provided evidence contains no information about Aurora’s backend framework—neither the original nor the new framework is mentioned anywhere. All entries refer to project milestones (pilot agreement, demo scheduling,物料, expansion of usage scope), but none discuss technical stack, architecture, or framework migrations.

Therefore, there is **insufficient information** to answer the question.
- **Expected**: 从 Flask 改成 FastAPI
- **Correct**: False
- **Retrieval latency**: 817ms
- **QA latency**: 2278ms
- **Remote total latency**: 3115ms
- **Client round-trip latency**: 3503ms
- **Prompt tokens**: 1531
- **Completion tokens**: 75
- **Missing required**: Flask, FastAPI
- **Commentary**: 这题答错通常意味着系统被旧信息干扰，没抓住后来的更新内容。
- **Evidence**:
- [E_event_vec] 2025-05-09T16:32:00+00:00: 展位物料确定，绿色横幅印 Aurora Assist
- [E_event_vec] 2025-05-09T16:32:00+00:00: 展位物料已定，绿色横幅上印 Aurora Assist 物料确认完成
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差返回，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差返回，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差回来，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成

### ✅ [06] q06 · Preference
- **Question**: Mia 现在长途出行更偏好什么位置？
- **Answer**: Mia 现在长途出行更偏好**靠过道的位置**。

依据如下：
- 证据 [4] 和 [8] 中，Mia 明确表示：“对，靠过道已经成固定选择了。”（两次重复，时间均为2025-07-02）
- 证据 [9] 中 Leo 问：“你现在坐车还是坚持靠过道？”，说明该偏好已持续存在、且被他人观察到。
- 最关键的解释来自证据 [15]：Mia 亲自说明原因——“因为长途时窗边位会让我晕车更严重，所以后来就一直改坐靠过道。”

综上，这是明确、稳定、有因果解释的偏好，且适用于“长途出行”场景。
- **Expected**: 靠过道
- **Correct**: True
- **Retrieval latency**: 765ms
- **QA latency**: 4071ms
- **Remote total latency**: 4857ms
- **Client round-trip latency**: 5017ms
- **Prompt tokens**: 1407
- **Completion tokens**: 165
- **Matched aliases**: 靠过道
- **Commentary**: 这题验证系统是否能记住当前生效的个人偏好。
- **Evidence**:
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 停止每周二瑜伽，改为周日早上沿河骑车 二月开始就停了
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 从二月起停止周二瑜伽，改为周日早上沿河骑车 运动习惯变更
- [E_vec] 2025-07-02T19:18:00: Leo: 周末运动有没有断掉？
- [E_vec] 2025-07-02T19:17:00: Mia: 对，靠过道已经成固定选择了。
- [E_vec] 2025-07-02T19:14:00: Leo: 你现在早上还是喝咖啡吗？

### ✅ [07] q07 · Temporal
- **Question**: Lin 的生日是几月几日？
- **Answer**: Lin 的生日是 3 月 18 日。

依据如下多条明确证据：
- [6] 妹妹 Lin 的生日是 3 月 18 日  
- [7] 妹妹 Lin 的生日是 3 月 18 日  
- [9] Lin 的生日是 3 月 18 日，现在在想要不要送她一支钢笔  
- [10] Lin 的生日是 3 月 18 日，现在在想要不要送她一支钢笔  
- [11] 妹妹 Lin 的生日是 3 月 18 日  
- [12] Mia 考虑送妹妹 Lin 一支钢笔作为生日礼物，Lin 生日为 3 月 18 日  
- [14] Mia 考虑送妹妹 Lin 钢笔作为 3 月 18 日生日礼物  

所有直接提及日期的证据一致指向 **3 月 18 日**，且多次重复、来源独立（含不同 event id 和时间戳），可信度高。

答案：**3 月 18 日**。
- **Expected**: 3 月 18 日
- **Correct**: True
- **Retrieval latency**: 628ms
- **QA latency**: 6027ms
- **Remote total latency**: 6676ms
- **Client round-trip latency**: 6770ms
- **Prompt tokens**: 1301
- **Completion tokens**: 251
- **Matched aliases**: 3月18日, 3 月 18 日
- **Commentary**: 这题要求系统回答明确的时间或最终时间状态。
- **Evidence**:
- [E_vec] 2025-03-22T18:42:00: Leo: Lin 生日最后送了什么？
- [E_vec] 2025-03-22T18:42:00: Leo: Lin 生日最后送了什么？
- [E_event_vec] 2025-03-22T18:42:00+00:00: Mia 送给 Lin 生日礼物：一支钢笔和手写明信片
- [E_event_vec] 2025-03-22T18:42:00+00:00: Mia 给 Lin 生日送了钢笔和手写明信片
- [K_vec] unknown: Lin 生日最后礼物是一支钢笔附手写明信片

### ✅ [08] q08 · Update
- **Question**: Mia 最后给 Lin 准备的生日礼物是什么？
- **Answer**: Mia 最后给 Lin 准备的生日礼物是一支钢笔和一张手写明信片。

依据如下证据：
- [3] Mia 送给 Lin 生日礼物：一支钢笔和手写明信片  
- [4] Mia 给 Lin 生日送了钢笔和手写明信片  
- [5] Mia 给 Lin 生日送了一支钢笔，还附了一张手写明信片  
- [6] Lin 生日最后礼物是一支钢笔附手写明信片  

所有直接相关证据一致确认该组合为最终生日礼物。
- **Expected**: 钢笔和手写明信片
- **Correct**: True
- **Retrieval latency**: 580ms
- **QA latency**: 3635ms
- **Remote total latency**: 4237ms
- **Client round-trip latency**: 4325ms
- **Prompt tokens**: 1187
- **Completion tokens**: 130
- **Commentary**: 这题验证系统有没有抓住更新后的事实，而不是停留在旧记忆里。
- **Evidence**:
- [E_vec] 2025-03-22T18:42:00: Leo: Lin 生日最后送了什么？
- [E_vec] 2025-03-22T18:42:00: Leo: Lin 生日最后送了什么？
- [E_event_vec] 2025-03-22T18:42:00+00:00: Mia 送给 Lin 生日礼物：一支钢笔和手写明信片
- [E_event_vec] 2025-03-22T18:42:00+00:00: Mia 给 Lin 生日送了钢笔和手写明信片
- [K_vec] unknown: Mia 给 Lin 生日送了一支钢笔，还附了一张手写明信片

### ✅ [09] q09 · Cross-Session
- **Question**: 苏州出差之后，哪家客户同意先做 Aurora 的 pilot？
- **Answer**: BlueRiver 同意先做 Aurora 的 pilot。

依据多条事件记录（[2], [4], [5], [6], [10]），均明确指出：Mia 从苏州出差返回后，**BlueRiver 口头同意先做一个 Aurora pilot**，且多次强调“出差顺利完成”“苏州那趟挺顺利”。所有相关时间戳均为 2025-03-22T18:40:00+00:00（即苏州出差刚结束时），指向同一客户、同一决策节点。

后续证据进一步佐证该 pilot 的落地与延续：  
- [8], [11], [12], [13] 显示 BlueRiver 的 pilot 已于 2025-07-02 续约，并扩展使用范围（从客服到 onboarding），表明 pilot 不仅达成，且取得积极成效。

因此，答案是：**BlueRiver**。
- **Expected**: BlueRiver
- **Correct**: True
- **Retrieval latency**: 855ms
- **QA latency**: 5001ms
- **Remote total latency**: 5876ms
- **Client round-trip latency**: 18114ms
- **Prompt tokens**: 1534
- **Completion tokens**: 205
- **Matched aliases**: BlueRiver
- **Commentary**: 这题需要跨会话整合线索，而不是只看最近一次对话。
- **Evidence**:
- [E_event_vec] 2025-05-09T16:32:00+00:00: 展位物料确定，绿色横幅印 Aurora Assist
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差返回，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成
- [E_event_vec] 2025-05-09T16:32:00+00:00: 展位物料已定，绿色横幅上印 Aurora Assist 物料确认完成
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差返回，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差回来，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成

### ✅ [10] q10 · Update
- **Question**: Sesame 发现过敏之后，现在吃什么猫粮？
- **Answer**: Sesame now eats **duck-based (duck meat formula) cat food**, as a result of being diagnosed with a salmon allergy by a veterinarian. This dietary change was implemented after the diagnosis and remains in effect — confirmed by multiple statements indicating Sesame “still needs to avoid salmon” and “can only eat duck formula, absolutely no salmon treats.” The update is consistent across events dated March 22, 2025, and reaffirmed as of August 18, 2025.
- **Expected**: 鸭肉配方猫粮
- **Correct**: True
- **Retrieval latency**: 659ms
- **QA latency**: 2691ms
- **Remote total latency**: 3367ms
- **Client round-trip latency**: 3987ms
- **Prompt tokens**: 1251
- **Completion tokens**: 104
- **Matched aliases**: duck-based
- **Commentary**: 这题验证系统有没有抓住更新后的事实，而不是停留在旧记忆里。
- **Evidence**:
- [E_event_vec] 2025-03-22T18:44:00+00:00: Sesame 看兽医后确诊对三文鱼过敏，现改吃鸭肉配方猫粮 饮食状态变更
- [E_event_vec] 2025-03-22T18:44:00+00:00: Sesame 猫经兽医检查发现对三文鱼过敏，改吃鸭肉配方猫粮
- [E_event_vec] 2025-03-22T18:44:00+00:00: 兽医检查发现 Sesame 对三文鱼过敏，改吃鸭肉配方猫粮 健康状态变化
- [E_event_vec] 2025-03-22T18:44:00+00:00: 兽医诊断 Sesame 对三文鱼过敏，饮食改为鸭肉配方猫粮 去看兽医后发现
- [E_event_vec] 2025-03-22T18:44:00+00:00: Sesame 猫确诊对三文鱼过敏，改吃鸭肉配方猫粮 兽医检查后饮食调整

### ✅ [11] q11 · Preference
- **Question**: 什么运动取代了 Mia 原本每周二晚上的瑜伽？
- **Answer**: 沿河骑车（周日早上）取代了 Mia 原本每周二晚上的瑜伽。

依据：
- [1] 和 [2] 明确指出：Mia 从二月起停止每周二的瑜伽，改为**周日早上沿河骑车**；
- [6] 进一步证实该习惯仍在持续：“周日早上骑车这件事我一直还在坚持”（2025-07-02）；
- 所有其他事件（如靠过道坐、喝茶等）与运动变更无直接冲突，且未提及其他替代运动。

因此，答案是：**沿河骑车**。
- **Expected**: 周日早上骑车
- **Correct**: True
- **Retrieval latency**: 784ms
- **QA latency**: 3672ms
- **Remote total latency**: 4478ms
- **Client round-trip latency**: 5339ms
- **Prompt tokens**: 1411
- **Completion tokens**: 139
- **Matched aliases**: 周日早上骑车
- **Commentary**: 这题验证系统是否能记住当前生效的个人偏好。
- **Evidence**:
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 停止每周二瑜伽，改为周日早上沿河骑车 二月开始就停了
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 从二月起停止周二瑜伽，改为周日早上沿河骑车 运动习惯变更
- [E_vec] 2025-07-02T19:18:00: Leo: 周末运动有没有断掉？
- [E_vec] 2025-07-02T19:17:00: Mia: 对，靠过道已经成固定选择了。
- [E_vec] 2025-07-02T19:14:00: Leo: 你现在早上还是喝咖啡吗？

### ✅ [12] q12 · Temporal
- **Question**: Aurora 的 demo 安排在什么时候？
- **Answer**: Aurora 的 demo 安排在 **2025 年 5 月 22 日下午**。

依据如下：
- [7] (Event) ts=2025-05-09T16:30:00+00:00：*“Aurora 演示定于 5 月 22 日下午，Mia 本周准备 演示准备进行中”*
- [9] (Event) ts=2025-05-09T16:30:00+00:00：*“Aurora 演示定在 5 月 22 日下午，Mia 这周都在准备 Mia 确认演示日期并表示本周专注准备”*

两处事件时间戳相同（2025-05-09），内容一致，明确指出 demo 时间为 **5 月 22 日下午**。
- **Expected**: 5 月 22 日下午
- **Correct**: True
- **Retrieval latency**: 829ms
- **QA latency**: 5252ms
- **Remote total latency**: 6099ms
- **Client round-trip latency**: 7751ms
- **Prompt tokens**: 1557
- **Completion tokens**: 214
- **Matched aliases**: 5月22日下午, 5 月 22 日下午
- **Commentary**: 这题要求系统回答明确的时间或最终时间状态。
- **Evidence**:
- [E_event_vec] 2025-05-09T16:32:00+00:00: 展位物料确定，绿色横幅印 Aurora Assist
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差返回，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成
- [E_event_vec] 2025-05-09T16:32:00+00:00: 展位物料已定，绿色横幅上印 Aurora Assist 物料确认完成
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差返回，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成
- [E_event_vec] 2025-03-22T18:40:00+00:00: Mia 从苏州出差回来，BlueRiver 口头同意先做一个 Aurora pilot 出差顺利完成

### ✅ [13] q13 · Fact
- **Question**: 绿色横幅上印的那句词是什么？
- **Answer**: 绿色横幅上印的那句词是：**Aurora Assist**。

依据证据 [13]（Event）：  
> 展位物料已定，绿色横幅上印 **Aurora Assist**，物料确认完成。  

这是唯一明确提及绿色横幅内容的记录，且为直接陈述事实。
- **Expected**: Aurora Assist
- **Correct**: True
- **Retrieval latency**: 1242ms
- **QA latency**: 2054ms
- **Remote total latency**: 3314ms
- **Client round-trip latency**: 5359ms
- **Prompt tokens**: 1552
- **Completion tokens**: 71
- **Matched aliases**: Aurora Assist
- **Commentary**: 这题主要看基础记忆有没有稳定保留下来。
- **Evidence**:
- [E_event_vec] 2025-05-09T16:30:00+00:00: Aurora 演示定在 5 月 22 日下午，Mia 这周都在准备 Mia 确认演示日期并表示本周专注准备
- [E_event_vec] 2025-07-02T19:12:00+00:00: 九月团建地点从厦门改为青岛 大家想去更凉快的地方
- [E_event_vec] 2025-07-02T19:10:00+00:00: BlueRiver pilot 被续约，并将 Aurora 使用范围从客服扩展到 onboarding
- [E_event_vec] 2025-08-18T21:04:00+00:00: Mia彻底放弃窗边座位 因为长途时窗边位会让她晕车更严重，后来一直改坐靠过道
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师Chen已审核launch checklist

### ✅ [14] q14 · Fact
- **Question**: 是谁帮 Mia 过了一遍 launch checklist？
- **Answer**: 导师 Chen 帮 Mia 过了一遍 launch checklist。

依据证据 [2]：  
“(Event) id=showcase_456bcc4d0e_s4_6, ts=2025-05-09T16:34:00+00:00  
导师 Chen 已帮 Mia 过一遍 launch checklist 上线清单已审阅”  

该条明确指出动作执行者是“导师 Chen”，动作是“帮 Mia 过一遍 launch checklist”。  
证据 [1] 进一步佐证 Chen 参与了 checklist 的审核工作（“已审核 launch checklist”），与 [2] 一致。  

因此，答案为：**导师 Chen**。
- **Expected**: Chen
- **Correct**: True
- **Retrieval latency**: 535ms
- **QA latency**: 3802ms
- **Remote total latency**: 4355ms
- **Client round-trip latency**: 4822ms
- **Prompt tokens**: 1137
- **Completion tokens**: 155
- **Matched aliases**: Chen
- **Commentary**: 这题主要看基础记忆有没有稳定保留下来。
- **Evidence**:
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师 Chen 已审核 launch checklist
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师 Chen 已帮 Mia 过一遍 launch checklist 上线清单已审阅
- [K_vec] unknown: Mia 周日早上坚持骑车
- [K_vec] unknown: Mia 周日早上坚持骑车
- [K_vec] unknown: Mia 坐车固定选择靠过道

### ✅ [15] q15 · Update
- **Question**: 因为要准备 demo，Mia 的 one-on-one 现在改到什么时候了？
- **Answer**: Mia 的 one-on-one 会议因准备 demo，已从**每周四下午**改到**每周五上午**。

依据：  
- [1] 和 [2] 明确指出：“one-on-one 会议因准备 demo 从每周四下午改到周五上午”，且时间戳均为 2025-05-09T16:36:00+00:00，属同一变更事件的重复确认。  
- [5]、[7]、[10] 中 Leo 的提问（“你们不是每周四下午开 one-on-one 吗？”） further implies the original time was Thursday afternoon，与调整前一致，佐证了变更事实。

因此，更新后的时间是：**每周五上午**。
- **Expected**: 周五上午
- **Correct**: True
- **Retrieval latency**: 722ms
- **QA latency**: 4741ms
- **Remote total latency**: 5481ms
- **Client round-trip latency**: 5763ms
- **Prompt tokens**: 1126
- **Completion tokens**: 166
- **Matched aliases**: 周五上午
- **Commentary**: 这题验证系统有没有抓住更新后的事实，而不是停留在旧记忆里。
- **Evidence**:
- [E_event_vec] 2025-05-09T16:36:00+00:00: one-on-one 会议因准备 demo 从每周四下午改到周五上午 状态变更
- [E_event_vec] 2025-05-09T16:36:00+00:00: one-on-one 会议因准备 demo 从每周四下午改到周五上午 会议时间调整
- [K_vec] unknown: 导师 Chen 已帮过 launch checklist
- [K_vec] unknown: 导师 Chen 已审阅 launch checklist
- [E_vec] 2025-05-09T16:36:00: Leo: 你们不是每周四下午开 one-on-one 吗？

### ✅ [16] q16 · Temporal
- **Question**: 九月的 team offsite 现在计划去哪座城市？
- **Answer**: 青岛
- **Expected**: 青岛
- **Correct**: True
- **Retrieval latency**: 1394ms
- **QA latency**: 758ms
- **Remote total latency**: 2175ms
- **Client round-trip latency**: 3636ms
- **Prompt tokens**: 1591
- **Completion tokens**: 1
- **Matched aliases**: 青岛
- **Commentary**: 这题要求系统回答明确的时间或最终时间状态。
- **Evidence**:
- [E_event_vec] 2025-07-02T19:12:00+00:00: 九月团建地点从厦门改为青岛 因大家想去更凉快的地方
- [E_event_vec] 2025-03-22T18:48:00+00:00: Mia 将苏州出差报销票据存入第二层抽屉里的黄色文件夹 都收好了
- [E_event_vec] 2025-05-09T16:38:00+00:00: 关键里程碑在 Obsidian，供应商联系人在 Notion Leo 确认工具位置，Mia 肯定
- [E_event_vec] 2025-05-09T16:36:00+00:00: one-on-one 会议因准备 demo 从每周四下午改到周五上午 会议时间调整
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师 Chen 已帮 Mia 过一遍 launch checklist 上线清单已审阅

### ✅ [17] q17 · Multi-Hop
- **Question**: 如果有人现在要找供应商电话，Mia 应该让他去看 Notion 还是 Obsidian？
- **Answer**: Mia 应该让对方去看 **Notion**。

理由如下（全部 from证据）：

- 多次明确指出：  
  - “现在全都记在 Notion 的一个数据库里，找电话和邮箱都很方便。”（[3][5][6][7][14]，时间从2025-01-08起反复确认）  
  - “供应商联系信息还是去 Notion 找，不在 Obsidian。”（[4][8][11]，含2025-08-18最新确认）  
  - “关键里程碑在 Obsidian，供应商联系人在 Notion”（[10][12][13]，清晰分工：Obsidian 用于里程碑，Notion 用于供应商联系人）

- 所有相关证据一致表明：**供应商电话（及邮箱）仅存于 Notion，不在 Obsidian**。

因此，答案是：**Notion**。
- **Expected**: Notion
- **Correct**: True
- **Retrieval latency**: 577ms
- **QA latency**: 4987ms
- **Remote total latency**: 5585ms
- **Client round-trip latency**: 5838ms
- **Prompt tokens**: 1363
- **Completion tokens**: 204
- **Matched aliases**: Notion
- **Commentary**: 这题需要把分散的两条记忆拼起来才能答完整。
- **Evidence**:
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师 Chen 已审核 launch checklist
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师 Chen 已帮 Mia 过一遍 launch checklist 上线清单已审阅
- [E_vec] 2025-01-08T19:32:00: Mia: 现在全都记在 Notion 的一个数据库里，找电话和邮箱都很方便。
- [E_vec] 2025-08-18T21:01:00: Mia: 供应商联系信息还是去 Notion 找，不在 Obsidian。
- [E_vec] 2025-01-08T19:32:00: Mia: 现在全都记在 Notion 的一个数据库里，找电话和邮箱都很方便。

### ❌ [18] q18 · Cross-Session
- **Question**: Mia 为什么后来不再偏好窗边位了？
- **Answer**: Mia 后来不再偏好窗边位，是因为她**将靠过道的位置“固定”为首选**——这在2025-07-02的两次对话中被明确确认：

- [4] Mia: “对，靠过道已经成固定选择了。”  
- [8] Mia: “对，靠过道已经成固定选择了。”（重复确认，强化该习惯已稳定）

虽然证据未直接说明“为何放弃窗边位”，但结合行为模式变化可推断：**这一转变与她生活节奏/习惯调整相关**。关键线索是她在**二月起停止了每周二瑜伽，转为坚持周日早上沿河骑车**（[1][2][6]），且该运动持续至七月（[6]：“周日早上骑车这件事我一直还在坚持”）。

骑车属于户外动态活动，可能增强了她对**行动便利性、快速出入、或身体舒展空间的需求**，从而更倾向靠过道（便于起身、伸展、拿取物品等），而窗边位相对封闭、出入不便。

此外，无任何证据显示她仍偏好窗边；相反，“靠过道已成固定选择”是唯一关于座位偏好的明确陈述，且出现在两个独立对话片段中（[4][8]），具有高度一致性。

✅ 结论：Mia 不再偏好窗边位，是因为她**主动将靠过道位确立为固定习惯**，这一变化很可能与其二月起建立的**新运动生活方式（周日骑车）所带来对行动便利性的重视有关**。
- **Expected**: 因为长途时窗边位会让她更容易头晕/晕车
- **Correct**: False
- **Retrieval latency**: 834ms
- **QA latency**: 8386ms
- **Remote total latency**: 9237ms
- **Client round-trip latency**: 9624ms
- **Prompt tokens**: 1402
- **Completion tokens**: 343
- **Commentary**: 这题需要跨会话拼接线索，当前回答没有把分散信息整合起来。
- **Evidence**:
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 停止每周二瑜伽，改为周日早上沿河骑车 二月开始就停了
- [E_event_vec] 2025-03-22T18:46:00+00:00: Mia 从二月起停止周二瑜伽，改为周日早上沿河骑车 运动习惯变更
- [E_vec] 2025-07-02T19:18:00: Leo: 周末运动有没有断掉？
- [E_vec] 2025-07-02T19:17:00: Mia: 对，靠过道已经成固定选择了。
- [E_vec] 2025-07-02T19:14:00: Leo: 你现在早上还是喝咖啡吗？

### ✅ [19] q19 · Multi-Hop
- **Question**: 那份 Chen 看过的 checklist 现在和苏州收据一起放在哪里？
- **Answer**: 那份 Chen 看过的 checklist 现在和苏州收据一起放在**第二层抽屉里的黄色文件夹**中。

依据如下：
- 事件 [6]：Mia 明确说：“我把那份 checklist 和苏州收据放在同一个地方，就是第二层抽屉里的黄色文件夹。”
- 事件 [7]：明确指出“Mia 将 Chen 看过的 checklist 和苏州收据放在第二层抽屉里的黄色文件夹同一个地方”，并标注“文件存放位置确认”。
- 事件 [15]：Mia 再次重复相同信息，与 [6] 一致，强化可信度。

所有相关证据均指向同一位置，无矛盾信息。
- **Expected**: 第二层抽屉里的黄色文件夹
- **Correct**: True
- **Retrieval latency**: 688ms
- **QA latency**: 3927ms
- **Remote total latency**: 4634ms
- **Client round-trip latency**: 4839ms
- **Prompt tokens**: 1350
- **Completion tokens**: 153
- **Commentary**: 这题需要把分散的两条记忆拼起来才能答完整。
- **Evidence**:
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师 Chen 已审核 launch checklist
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师 Chen 已帮 Mia 过一遍 launch checklist 上线清单已审阅
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师Chen已审阅launch checklist 上线清单有人把关
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师Chen已审核launch checklist
- [E_event_vec] 2025-05-09T16:34:00+00:00: 导师Chen已审阅launch checklist
