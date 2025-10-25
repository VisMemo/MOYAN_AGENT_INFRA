# 时间链表（Timeline）规范与不变量

目的：将“固定窗口+固定步长”的分段策略提升为可执行契约，定义时间轴对齐、空洞修复、ID稳定性与版本治理，确保跨实现/部署一致。

## 1. 基本定义
- 窗口长度 `W=4.0s`，步长 `S=2.0s`。
- 索引：`i∈Z`（整数序），`t_start[i+1] = t_start[i] + S`，`t_end[i] = t_start[i] + W`。
- 观测时间轴：经NTP对齐后的单调时间，作为所有`timing`的参考系。

## 2. 不变量
1) 单调性：`t_start[i] < t_end[i] < t_start[i+1] + W` 且 `t_start` 严格单调递增。
2) 覆盖性：在任意滚动窗口 `T` 内，空洞总长度 `gap(T) ≤ ε`，默认 `ε=0.04s`；超过部分计入 `gap_seconds` 指标。
3) 重叠固定：`overlap_with_prev = S`（±`ε`）。
4) 边界稳定：同一 `video_id`、同一 `algo_version`、同一 `W/S` 与相同对齐输入，生成的 `(t_start,t_end)` 序列一致。

## 3. 修复策略（当源流异常）
- PTS回退/重连导致空洞：
  - 优先“补洞”：在不影响后续窗口边界的前提下，扩展前段 `t_end` 或插入“零媒体”占位段；
  - 记录 `repair.applied=true` 与 `repair.reason`（`pts_rollback`/`reconnect_gap`/`discontinuity`）。
- B帧重排序：按对齐后的显示时间（DTS/呈现时间）构建时间轴。
- 无IDR/GOP错位：允许软切并进入重编码队列，不改变窗口边界；在 `technical.transcode.queue` 标记。

## 4. ID稳定性
- `segment_id = base32(sha1(video_id + round_us(t_start) + W + S + algo_version))[:12]`
- 要求：跨集群、跨时间重放同一输入生成相同 `segment_id`；若算法升级，变更 `algo_version`，新旧并存。

## 5. 版本治理
- `algo_version` 采用 `seg.v{major}.W{W}S{S}`；重大变更仅在主版本升级时允许改变边界计算规则。
- 弃用策略：在事件与API响应中保留旧字段一个小版本周期，并发出 `DeprecationWarning`。

## 6. 指标口径
- 覆盖率 `segment_coverage_rate`：见主文档 6.4；该值作为SLO门槛的依据。
- `gap_seconds`：统计观测窗口内空洞累计秒数（扣除 `ε`）。

## 7. 一致性校验清单
- 无重复/倒序 `t_start`；
- 任意相邻段满足 `|overlap - S| ≤ ε`；
- `coverage_rate ≥ 0.995` 在窗口 `T=60s` 内；
- 所有Manifest存在 `algo_version` 与 `repair` 字段。

