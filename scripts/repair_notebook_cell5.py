# -*- coding: utf-8 -*-
import json
from pathlib import Path

NB_PATH = Path("Experiment/02_System_Performance_Validation.ipynb")

CELL_MARKER = "# 🔧 Cell 5: 完整流水线执行测试"

NEW_CELL_SOURCE = r'''
# 🔧 Cell 5: 完整流水线执行测试
# ========================================
# 功能：执行完整的8步记忆流水线并监控性能
# 作用：端到端测试整个记忆处理流程，验证系统真实运行效果
# 流水线步骤：probe -> slice -> vision -> audio -> fusion -> semantic -> graph -> write
# ========================================

from pathlib import Path
import logging
import asyncio
import threading

def _run_coro(coro):
    """在同步单元中运行一个协程，兼容已有事件循环。"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    res = {"v": None, "e": None}

    def _worker():
        nl = asyncio.new_event_loop()
        asyncio.set_event_loop(nl)
        try:
            res["v"] = nl.run_until_complete(coro)
        except Exception as exc:
            res["e"] = exc
        finally:
            nl.close()

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    t.join()
    if res["e"] is not None:
        raise res["e"]
    return res["v"]


def execute_complete_pipeline(video_path: str, ctx: dict):
    """
    执行完整的记忆流水线并监控性能 (ctx模式)

    流水线包含8个标准步骤：
    1. Step 1: 视频探测 - 获取视频基本信息
    2. Step 2: 视频切片 - 将视频分割为时间片段
    3. Step 3: 视觉处理 - 人脸检测和识别
    4. Step 4: 音频处理 - 说话人分离和转录
    5. Step 5: 多模态融合 - 关联视觉和音频信息
    6. Step 6: 语义增强 - 提取概念和关系
    7. Step 7: 构建记忆图谱 - 创建节点和边
    8. Step 8: 写入记忆存储 - 保存到向量数据库

    Args:
        video_path: 视频文件路径
        ctx: 路由上下文 (dict模式)

    Returns:
        Dict: 包含流水线执行结果和性能指标的字典
    """
    print("🎬 开始执行完整记忆流水线 (ctx模式)...")

    pipeline_results = {}

    try:
        # === Step 1: 视频探测 (Probe) ===
        monitor.start_step("step_probe", video_path=video_path)
        memo_steps.step_probe(ctx)  # ctx模式
        probe_result = ctx.get('meta', {})

        # 增强输出：派生fps和视频详细信息
        original_fps = float(probe_result.get("fps", 0) or 0)
        target_fps = ctx.get('processing_config', {}).get('fps', original_fps)
        duration = float(probe_result.get("duration", 0) or 0)
        frame_count = int(probe_result.get("frames", 0) or 0)

        monitor.end_step(
            "step_probe",
            video_duration=duration,
            frame_count=frame_count,
            original_fps=original_fps,
            target_fps=target_fps,
            codec=probe_result.get("codec", "unknown"),
            resolution=probe_result.get("resolution", "unknown"),
        )
        pipeline_results["probe"] = probe_result

        print(f"✅ Step 1 视频探测完成:")
        print(f"   📹 视频时长: {duration:.2f}s")
        print(f"   🖼️ 总帧数: {frame_count}帧")
        print(f"   🎬 原始FPS: {original_fps}")
        print(f"   ⚙️ 处理FPS: {target_fps}")
        print(f"   📐 分辨率: {probe_result.get('width', '?')}x{probe_result.get('height', '?')}")
        print(f"   🎞️ 编码: {probe_result.get('codec', 'N/A')}")

        # === Step 2: 视频切片 (Slice) ===
        monitor.start_step(
            "step_slice",
            total_frames=frame_count,
            slice_duration=ctx.get('processing_config', {}).get('slice_duration', 30),
        )
        memo_steps.step_slice(ctx)  # ctx模式
        slice_result = ctx.get('slice', {})

        segments = slice_result.get("segments") or []
        frames_list = slice_result.get("frames") or []
        slices_count = len(segments)
        frames_extracted = (
            sum(int(seg.get("frame_count", 0) or 0) for seg in segments)
            if segments else len(frames_list)
        )
        avg_frames_per_slice = (frames_extracted / slices_count) if slices_count else 0
        audio_b64 = slice_result.get("audio_b64")
        audio_exists = bool(audio_b64)
        slice_total_duration = float(slice_result.get("total_duration", duration if slices_count else 0.0) or 0)
        sample_fps = slice_result.get("sample_fps")

        monitor.end_step(
            "step_slice",
            slices_created=slices_count,
            frames_extracted=frames_extracted,
            total_duration=slice_total_duration,
            audio_exists=audio_exists,
        )
        pipeline_results["slice"] = slice_result

        print(f"✅ Step 2 视频切片完成:")
        print(f"   🎬 创建片段: {slices_count}个")
        print(f"   ⏱️ 总时长: {slice_total_duration:.2f}s")
        print(f"   🎵 音频存在: {'✅ 是' if audio_exists else '❌ 否'}")
        print(f"   📊 抽取帧数: {frames_extracted}帧")
        if sample_fps:
            print(f"   ⚙️ 抽帧FPS: {float(sample_fps):.2f}")
        if slices_count:
            avg_frames_per_slice = frames_extracted / max(1, slices_count)
            print(f"   📊 平均每片帧数: {avg_frames_per_slice:.1f}帧")
            first_segment = segments[0]
            print(
                f"   🕒 首片范围: {first_segment['start']}s - {first_segment['end']}s "
                f"(帧 {first_segment['frame_start']} - {first_segment['frame_end']})"
            )
            if slices_count > 1:
                last_segment = segments[-1]
                print(
                    f"   🕒 末片范围: {last_segment['start']}s - {last_segment['end']}s "
                    f"(帧 {last_segment['frame_start']} - {last_segment['frame_end']})"
                )

        # === Step 3: 视觉处理 (Vision) ===
        monitor.start_step("step_vision")
        vis_result = memo_steps.step_vision(ctx)
        monitor.end_step("step_vision")
        pipeline_results["vision"] = vis_result
        # 兼容性统计输出
        faces_stats = (vis_result or {}).get('faces') or {}
        n_faces = int(faces_stats.get('num_faces', 0) or faces_stats.get('detected', 0) or 0)
        n_clusters = int(faces_stats.get('num_clusters', 0) or faces_stats.get('clusters', 0) or 0)
        avg_conf = float(faces_stats.get('avg_confidence', 0) or 0)
        print("✅ Step 3 视觉处理完成:")
        if n_faces or n_clusters:
            print(f"   👤 检测人脸: {n_faces}张")
            print(f"   🏷️ 人脸聚类: {n_clusters}个")
            print(f"   📊 平均置信度: {avg_conf:.3f}")

        # === Step 4: 音频处理 (Audio) ===
        monitor.start_step("step_audio")
        aud_result = memo_steps.step_audio(ctx)
        monitor.end_step("step_audio")
        pipeline_results["audio"] = aud_result
        print("✅ Step 4 音频处理完成")

        # === Step 5: 多模态融合 (Fusion) ===
        monitor.start_step("step_fusion")
        fu_result = memo_steps.step_fusion(ctx)
        monitor.end_step("step_fusion")
        pipeline_results["fusion"] = fu_result
        print("✅ Step 5 多模态融合完成")

        # === Step 6: 语义增强 (Semantic via LLM) ===
        # 注意：实现函数名为 step_semantic_enhance
        monitor.start_step("step_semantic")
        se_result = memo_steps.step_semantic_enhance(ctx)
        monitor.end_step("step_semantic")
        pipeline_results["semantic"] = se_result
        print("✅ Step 6 语义增强完成")

        # === Step 7: 构建记忆图谱 (Build Graph) ===
        monitor.start_step("step_build_graph")
        bg_result = memo_steps.step_build_graph(ctx)
        monitor.end_step("step_build_graph")
        nodes_created = int((bg_result or {}).get('nodes_created', 0))
        edges_created = int((bg_result or {}).get('edges_created', 0))
        graph_density = float((bg_result or {}).get('graph_density', 0.0))
        node_types = (bg_result or {}).get('node_types', {})
        edge_types = (bg_result or {}).get('edge_types', {})
        pipeline_results["graph"] = bg_result

        print(f"✅ Step 7 记忆图谱构建完成:")
        print(f"   📍 图谱节点: {nodes_created}个")
        print(f"   🔗 图谱边: {edges_created}条")
        print(f"   📊 图密度: {graph_density:.4f}")
        print(f"   🏷️ 节点类型分布:")
        for node_type, count in sorted(node_types.items(), key=lambda x: x[1], reverse=True):
            print(f"      - {node_type}: {count}个")
        print(f"   🔗 关系类型分布:")
        for edge_type, count in sorted(edge_types.items(), key=lambda x: x[1], reverse=True):
            print(f"      - {edge_type}: {count}条")

        # === Step 8: 写入记忆存储 (Write Memory) ===
        # 写入前预览映射条数（诊断尝试数）
        try:
            from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
            _mapper = VideoGraphMapper()
            _defaults = {k: ctx['routing_ctx'].get(k) for k in ('user_id', 'memory_domain', 'run_id') if ctx.get('routing_ctx', {}).get(k) is not None}
            _preview_entries, _preview_edges = _mapper.map(ctx.get('vg'), defaults=_defaults)
            print(f"   🔎 写入预览: entries={len(_preview_entries)}, edges={len(_preview_edges)}")
        except Exception as _e:
            print(f"   ⚠️ 写入预览失败: {_e}")

        enhanced_entities = []  # 仅用于 monitor 字段，不参与真实写入
        monitor.start_step("step_write_memory", entries_to_write=len(enhanced_entities))

        ok, wr = _run_coro(memo_steps.step_write_memory(ctx))

        written = int((wr or {}).get('written') or 0)
        attempted = int((wr or {}).get('attempted') or written)
        failed = int((wr or {}).get('failed') or max(0, attempted - written))

        # 增强输出：详细的写入分析
        merge_suggestions = (wr or {}).get('merge_suggestions', 0)
        equivalence_pending = (wr or {}).get('equivalence_pending', 0)
        applied_versions = (wr or {}).get('applied_versions', 0)

        monitor.end_step(
            "step_write_memory",
            attempted=attempted,
            written=written,
            failed=failed,
            merge_suggestions=merge_suggestions,
            equivalence_pending=equivalence_pending,
            applied_versions=applied_versions,
        )
        pipeline_results["write_memory"] = wr

        print(f"✅ Step 8 记忆写入完成:")
        print(f"   📝 尝试写入: {attempted}条")
        print(f"   ✅ 成功写入: {written}条")
        print(f"   ❌ 写入失败: {failed}条")
        print(f"   🔄 合并建议: {merge_suggestions}个")
        print(f"   ⏸️ 等价处理: {equivalence_pending}个")
        print(f"   📈 应用版本: {applied_versions}个")

        return {
            "status": "success",
            "pipeline_results": pipeline_results,
            "ctx": ctx,
            "memory_entries_created": written,
        }

    except Exception as e:
        # 流水线执行失败时记录错误
        logging.error(f"流水线执行失败: {e}")
        return {
            "status": "error",
            "error": str(e),
            "pipeline_results": pipeline_results,
            "ctx": ctx,
        }

# 执行完整流水线测试
if Path(VIDEO_PATH).exists():
    print("🚀 开始执行完整流水线性能测试...")
    # 使用ctx模式执行流水线
    pipeline_execution = execute_complete_pipeline(VIDEO_PATH, ctx)

    if pipeline_execution["status"] == "success":
        print("\n🎉 流水线执行成功!")
        print(f"   创建记忆条目: {pipeline_execution['memory_entries_created']}")
        print(f"   处理状态: 所有8个步骤完成")
        print(f"   ctx模式: ✅ 启用")
    else:
        print(f"\n❌ 流水线执行失败: {pipeline_execution['error']}")
        print("请检查系统配置和依赖是否正确")
else:
    print("❌ 请设置正确的视频路径后再执行流水线测试")
    print(f"当前路径: {VIDEO_PATH}")
'''


def main():
    if not NB_PATH.exists():
        raise SystemExit(f"Notebook not found: {NB_PATH}")
    data = json.loads(NB_PATH.read_text(encoding="utf-8"))
    cells = data.get("cells", [])
    target_idx = None
    for i, c in enumerate(cells):
        if c.get("cell_type") == "code":
            src = "".join(c.get("source", []))
            if CELL_MARKER in src:
                target_idx = i
                break
    if target_idx is None:
        raise SystemExit("Target cell not found. Marker missing: " + CELL_MARKER)

    # Replace cell source
    new_lines = [line + ("\n" if not line.endswith("\n") else "") for line in NEW_CELL_SOURCE.splitlines()]
    data["cells"][target_idx]["source"] = new_lines

    NB_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ Patched cell at index {target_idx} in {NB_PATH}")


if __name__ == "__main__":
    main()
