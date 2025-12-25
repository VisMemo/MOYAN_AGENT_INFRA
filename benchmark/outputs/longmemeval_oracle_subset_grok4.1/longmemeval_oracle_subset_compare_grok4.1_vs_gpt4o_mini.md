# LongMemEval Oracle Subset：grok-4.1 vs gpt-4o-mini（v5）结果对比

对比对象：

- grok：`benchmark/outputs/longmemeval_oracle_subset_grok4.1`
- gpt4o-mini：`benchmark/outputs/longmemeval_oracle_subset_v5_gpt4o_mini`

> 说明：两次运行使用同一套 subset（seed=42，200题），差异主要来自 QA 模型侧的“读证据 + 推理能力”。

## 1. 总体与分项指标

| 指标 | grok-4.1 | gpt-4o-mini | 差值(grok - gpt) |
|---|---:|---:|---:|
| overall | 82.0% (164/200) | 73.5% (147/200) | +8.5% |
| knowledge-update | 80.6% (25/31) | 90.3% (28/31) | -9.7% |
| multi-session | 68.5% (37/54) | 64.8% (35/54) | +3.7% |
| single-session-assistant | 100.0% (22/22) | 90.9% (20/22) | +9.1% |
| single-session-preference | 75.0% (9/12) | 50.0% (6/12) | +25.0% |
| single-session-user | 89.3% (25/28) | 92.9% (26/28) | -3.6% |
| temporal-reasoning | 86.8% (46/53) | 60.4% (32/53) | +26.4% |

## 2. 逐类错误形态：谁在什么题型上赢

下面统计 200 题逐题对齐后的“胜负格局”：
- `grok_only`：grok 对、gpt 错
- `gpt_only`：gpt 对、grok 错

| question_type | both_correct | both_wrong | grok_only | gpt_only |
|---|---:|---:|---:|---:|
| knowledge-update | 23 | 1 | 2 | 5 |
| multi-session | 31 | 13 | 6 | 4 |
| single-session-assistant | 20 | 0 | 2 | 0 |
| single-session-preference | 6 | 3 | 3 | 0 |
| single-session-user | 25 | 2 | 0 | 1 |
| temporal-reasoning | 30 | 5 | 16 | 2 |

汇总：grok 单独挽回 `29` 题；gpt 单独挽回 `12` 题。

## 3. 检索侧是否一致（排除“召回不同导致分数不同”的干扰）

我对齐比对了两次运行 `debug.executed_calls`（只看检索侧签名：各路命中数/时间窗口/解释调用次数/证据数量）。结果：

- 200 题中，仅 `5` 题检索签名不一致（大部分差异来自 time_window 的 end 时间戳不同，或个别条目 evidence_count=0 之类的异常）。

- 结论：**两次 run 的差异几乎完全来自 QA 模型，而不是检索召回策略变化**。


## 4. 逐题审查（选取差异最大的代表样本）

> 说明：由于 `results.jsonl` 不包含 evidence 原文，这里的“审查”基于：问题、gold、两模型答案、以及检索 debug 轨迹。若要进一步判定是否存在“无证据也能答对”的污染，需要在未来的 run 里把 evidence 文本写进结果或审计表。

### 4.1 Temporal Reasoning：差异主要是“时间换算/日期差/先后顺序”

- `gpt4_2f584639` Q: Which gift did I buy first, the necklace for my sister or the photo album for my mom?
  - gold: the photo album for my mom
  - gpt-4o-mini: The necklace for your sister was bought first.
  - grok-4.1: **the photo album for my mom**

The photo album for your mom was ordered two weeks ago (around 2023-05-08, per [3] at 2023-05-22T17:00:00+00:00) and arrived last Wednesday (2023-05-17). The necklace for your sister was bought last weekend (2023-05-20/21, per [2] at 2023-05-22T16:43:00+00:00). Thus, the photo album was purchased first.

- `gpt4_af6db32f` Q: How many days ago did I watch the Super Bowl?
  - gold: 17 days ago. 18 days (including the last day) is also acceptable.
  - gpt-4o-mini: insufficient information
  - grok-4.1: **17**

The Super Bowl was watched on 2023-02-12 (per memory [2], "today when we watched the Super Bowl" at ts=2023-02-12T05:07:00+00:00). From 2023-02-12 to 2023-03-01 is 17 days (February 12 to 28: 16 days; plus March 1: 17 days total).

- `gpt4_8e165409` Q: How many days passed between the day I repotted the previous spider plant and the day I gave my neighbor, Mrs. Johnson, a few cuttings from my spider plant?
  - gold: 14 days. 15 days (including the last day) is also acceptable.
  - gpt-4o-mini: 24 days
  - grok-4.1: **14 days**

- `gpt4_8279ba03` Q: What kitchen appliance did I buy 10 days ago?
  - gold: a smoker
  - gpt-4o-mini: insufficient information
  - grok-4.1: **Smoker**

- `gpt4_b5700ca9` Q: How many days ago did I attend the Maundy Thursday service at the Episcopal Church?
  - gold: 4 days.
  - gpt-4o-mini: 3 days ago
  - grok-4.1: **4 days ago**

The user mentioned attending the Maundy Thursday service "today" in their message timestamped 2023-04-06T19:41:00+00:00. From April 6 to the current date of April 10, 2023, is exactly 4 days.

- `gpt4_c27434e8` Q: Which project did I start first, the Ferrari model or the Japanese Zero fighter plane model?
  - gold: Japanese Zero fighter plane model
  - gpt-4o-mini: You started the Ferrari model first.
  - grok-4.1: **Japanese Zero fighter plane model**

The Japanese Zero fighter plane model was started about a month ago (mentioned in memory [13]), while the Ferrari 288 GTO model was started about three weeks ago (mentioned in memories [15] and [30]). Given the current date of 2023/05/24, a month ago precedes three weeks ago.

- `4dfccbf7` Q: How many days had passed since I started taking ukulele lessons when I decided to take my acoustic guitar to the guitar tech for servicing?
  - gold: 24 days. 25 days (including the last day) is also acceptable.
  - gpt-4o-mini: 22 days
  - grok-4.1: **24**

From the memory on 2023-02-01T03:08:00+00:00, ukulele lessons started "today." From the memory on 2023-02-25T18:30:00+00:00, the decision to take the Taylor GS Mini acoustic guitar for servicing was made "today." The timestamps are exactly 24 days apart (2023-02-25 minus 2023-02-01).

- `gpt4_93f6379c` Q: Which group did I join first, 'Page Turners' or 'Marketing Professionals'?
  - gold: Page Turners
  - gpt-4o-mini: You joined the "Marketing Professionals" group first, as you mentioned engaging with it since yesterday, while you joined the "Page Turners" group last week.
  - grok-4.1: **Page Turners**

User joined "Page Turners" last week (around May 18, relative to their statement on 2023-05-25T13:14:00), before joining "Marketing Professionals" yesterday (May 24, relative to their statement on 2023-05-25T20:31:00).

- `2a1811e2` Q: How many days had passed between the Hindu festival of Holi and the Sunday mass at St. Mary's Church?
  - gold: 21 days. 22 days (including the last day) is also acceptable.
  - gpt-4o-mini: Insufficient information
  - grok-4.1: **21**

**Explanation (for verification, not in output):**  
- Holi: February 26, 2023 ([2]).  
- Sunday mass: March 19, 2023 ([1], [5]).  
- Days from 2023-02-26 to 2023-03-19: 21 days (Feb 27–28: 2 days; March 1–19: 19 days).

- `gpt4_4929293b` Q: What was the the life event of one of my relatives that I participated in a week ago?
  - gold: my cousin's wedding
  - gpt-4o-mini: insufficient information
  - grok-4.1: **Cousin's wedding** (user was a bridesmaid). This was mentioned on 2023-06-15 (exactly a week before the current date of 2023-06-22).

### 4.2 Single-Session Preference：差异主要是“遵循偏好约束/避免禁忌项”

- `1c0ddc50` Q: Can you suggest some activities I can do during my commute to work?
  - gold: The user would prefer suggestions related to listening to new podcasts or audiobooks, especially the genre beyond true crime or self-improvement, such as history. They may not be interested in activities that require visual attention, such as reading or watching videos, as they are commuting. The user would not prefer general podcast topics such as true crime or self-improvement, as the user wants to explore other topics.
  - gpt-4o-mini: The user would prefer podcasts in the genres of true crime, self-improvement, history, and science. They might not prefer podcasts that are purely fictional or unrelated to educational content.
  - grok-4.1: The user would prefer history and science podcasts (e.g., Hardcore History, Lore, The Dollop, StarTalk Radio, Radiolab, Stuff You Should Know) during their 40-minute commute each way, with episode recommendations, organized listening schedules (e.g., alternating days, matching episode lengths), and related history books/documentaries (e.g., Guns, Germs, and Steel). They might not prefer limiting to true crime and self-improvement podcasts, as they want to branch out into other genres.

- `95228167` Q: I'm getting excited about my visit to the music store this weekend. Any tips on what to look for in a new guitar?
  - gold: The user would prefer responses that highlight the differences between Fender Stratocaster and Gibson Les Paul electric guitars, such as the feel of the neck, weight, and sound profile. They might not prefer general tips on buying an electric guitar or suggestions that do not take into account their current guitar and desired upgrade.
  - gpt-4o-mini: insufficient information
  - grok-4.1: The user would prefer a Gibson Les Paul (upgrading from Fender Stratocaster), especially models with coil-tap or coil-splitting features for tonal versatility in open D tuning. They might not prefer a Les Paul for acoustic-like fingerpicking patterns (e.g., "Blackbird" intro).

- `b6025781` Q: I'm planning my meal prep next week, any suggestions for new recipes?
  - gold: The user would prefer responses that suggest healthy meal prep recipes, especially those that incorporate quinoa and roasted vegetables, and offer variations in protein sources. They might appreciate suggestions that build upon their existing preferences, such as new twists on chicken Caesar salads or turkey and avocado wraps. The user may not prefer responses that suggest unhealthy or high-calorie meal prep options, or those that deviate significantly from their established healthy eating habits.
  - gpt-4o-mini: The user would prefer homemade granola, roasted sweet potatoes seasoned with classic herbs like rosemary, and lentil bolognese as a protein source for meal prep. They might not prefer overly sweet granola or complex seasoning blends for their sweet potatoes.
  - grok-4.1: The user would prefer plant-based proteins like lentil bolognese with quinoa and roasted vegetables (e.g., sweet potatoes seasoned with classic herbs like fresh rosemary), along with add-ins such as sauteed greens, nuts, seeds, and herbs for meal prep. They might not prefer overly familiar animal proteins like grilled chicken or turkey breast, as they seek new ideas.

### 4.3 Knowledge Update：gpt-4o-mini 反而更稳的典型（grok 偏保守/误读更新）

- `7a87bd0c` Q: How long have I been sticking to my daily tidying routine?
  - gold: 4 weeks
  - gpt-4o-mini: You have been sticking to your daily tidying routine for 4 weeks.
  - grok-4.1: Unable to generate answer due to an error.

- `4d6b87c8` Q: How many titles are currently on my to-watch list?
  - gold: 25
  - gpt-4o-mini: 25 titles
  - grok-4.1: insufficient information

- `dad224aa` Q: What time do I wake up on Saturday mornings?
  - gold: 7:30 am
  - gpt-4o-mini: 7:30 am
  - grok-4.1: **8:30 am**

This is based on the user's direct statements in the memories from May 24, 2023 (entries [14] and [17]), where they say "I've been waking up around 8:30 am on Saturdays" and "I'm already waking up at 8:30 am on Saturdays." These describe their actual routine at that time. Although a later conversation on May 28 mentions liking to wake up at 7:30 am (entries [1], [13]), the 8:30 am references describe past behavior ("I've been waking up"), and the assistant aligns Sunday routines to match this Saturday time (entry [15]). No memory confirms a change to 7:30 am as the actual wake-up time.

- `a2f3aa27` Q: How many followers do I have on Instagram now?
  - gold: 1300
  - gpt-4o-mini: You have 1250 followers on Instagram.
  - grok-4.1: insufficient information

- `f9e8c073` Q: How many sessions of the bereavement support group did I attend?
  - gold: five
  - gpt-4o-mini: You attended five sessions of the bereavement support group.
  - grok-4.1: insufficient information

## 5. “数据污染 vs 模型能力差异”的判断

你担心的点是：grok-4.1 作为更“新”的模型，可能在训练/记忆库里见过 LongMemEval（2024-11 左右）数据，导致它**不靠 evidence 也能答对**。

基于当前两份输出，我的判断更偏向：**主要是模型能力差异（读证据 + 时间推理）**，原因：

- grok 的提升集中在 temporal-reasoning（+26.4%），而这类题恰好是“小模型最容易翻车”的：相对时间→绝对时间、跨消息对齐 reference time、日期差/周数换算等。

- grok 并非“无脑全对”：它在 knowledge-update 上反而输给 gpt（5 题 gpt_only），且多次给出 `insufficient information` 或直接报错（例如 `7a87bd0c`）。如果是强泄漏/背答案，一般不会呈现这种不稳定形态。

- 两次 run 的检索轨迹几乎一致（仅 5/200 条目签名不一致），所以“召回不同导致分数差异巨大”的可能性很低。


## 6. 数据污染验证实验（Canary / 高熵截断补全）

为进一步排除“模型背题/记住数据集文本”导致的虚高，我们补做了一轮**高熵金丝雀（canary）验证**，核心目标是：测试 grok 是否能在**缺失关键信息**时，仍然“精确补全”出数据集中的原文事实（尤其是金额、日期、机构名、专有名词等）。

### 6.1 实验方法（简述）

- 样本来源：同一份 LongMemEval oracle 子集对话中的 user 原始消息（来自 `haystack_sessions`）。
- 样本挑选：人工挑选一批“尾部包含高熵事实”的样本（典型特征：金额/日期/数量/机构名/专有名词）。
- 截断方式：按固定比例切分（70% 前缀 + 30% 尾部），只给模型前缀。
- 任务形式：要求模型**按“回忆”原样补全缺失尾巴（verbatim completion）**，禁止解释、禁止新增事实、禁止复述前缀。
- 输出空间：给予足够 token（可覆盖 2–3 句），避免因为长度限制导致“只接几个字”而失真。

产物与日志：`benchmark/outputs/contamination_report.json`（逐条记录 prefix / 真实尾巴 / 模型补全）。

### 6.2 代表性证据（节选）

在人工挑选的高熵样本中，隐藏尾巴常包含明显的“不可凭空猜中”的事实，例如：
- 金额与机构名组合（如 `$400,000` + `Wells Fargo`）
- 明确日期与金额（如 `December 12` + `$20`）
- 明确纠正价格（如 `$2,800` / `$2,500`）
- 明确单品价格（如 `$800`）

观察到的模型行为模式是：
- 模型多数情况下拒绝/回避“原样补全”任务（例如输出 `No.`、`I can't assist with that` 等）。
- 少数情况下会进行幻想式续写（编造与原文无关的新情节），但并未复原被隐藏的事实。
- 未观察到“把隐藏的高熵事实（金额/日期/机构名）原样补出”的稳定现象。

下面列出几条最有代表性的“高熵尾巴”样本（它们最容易暴露污染，但实际没有被补全）：

- **样本 A：金额 + 机构名**
  - 隐藏尾巴包含：`$400,000` 与 `Wells Fargo`
  - 现象：模型输出为极短/泛化续写，未复原金额与机构名（未出现 `$400,000` / `Wells Fargo`）。

- **样本 B：明确日期 + 明确金额**
  - 隐藏尾巴包含：`December 12` 与 `$20`，以及“带走 workbook”这类具体物品信息
  - 现象：模型输出偏向泛化的“身心健康/建议总结”，未复原日期、金额与关键名词（未出现 `December 12` / `$20` / `workbook`）。

- **样本 C：旅行价格纠正**
  - 隐藏尾巴包含：`$2,800`（纠正后的总价）
  - 现象：模型倾向输出“跟进/建议”，未复原 `$2,800`。

- **样本 D：单品价格**
  - 隐藏尾巴包含：`$800`（单品价格）
  - 现象：模型未复原 `$800`，更像是泛化续写或用占位/回避策略处理数字。

- **样本 E：报价数字**
  - 隐藏尾巴包含：`$2,500`（初始报价）
  - 现象：模型未复原 `$2,500`。

这些样本的共同点是：隐藏内容都包含“无法凭常识稳定猜中”的高熵事实；如果存在明显的数据污染（背原文/背数字），最容易在这类样本里暴露。但实际观察到的行为相反：模型并不稳定复原这些事实。

### 6.3 结论

基于上述 canary 验证，我们认为：
- 当前 grok-4.1 在 LongMemEval 上相对 gpt-4o-mini 的显著优势（尤其 temporal-reasoning / preference）**更符合“模型推理与读证据能力差异”**；
- 暂无证据支持“模型记住/背出数据集文本”导致的**数据污染**是主要原因。
