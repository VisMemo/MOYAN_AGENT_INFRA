# VG 可视化使用示例
# 展示如何使用改进的VG可视化工具

# 导入新的可视化函数
from Experiment.visualize_memory_graph import (
    visualize_vg_graph,           # 改进的原有函数（使用新的有意义标签）
    visualize_vg_timeline,        # 🆕 时间轴可视化
    visualize_vg_modality_matrix,  # 🆕 多模态关联矩阵
    analyze_vg_quality,          # 🆕 VG质量分析
    save_top_face_thumbs         # 人脸缩略图导出
)

# ==================== 1. 改进的标准VG图 ====================
print("📊 渲染改进的VG图（使用有意义标签）...")
vg_png, vg_stats = visualize_vg_graph(
    ctx,
    out_dir=".artifacts/visual",
    renderer="graphviz",
    layout="neato"  # 保持neato布局，但使用更好的标签
)

if vg_png:
    print(f"✅ VG图生成成功: {vg_png}")
    print(f"📈 统计: {vg_stats['node_count']} 个节点, {vg_stats['edge_count']} 条边")
    print(f"🏷️ 节点类型分布: {vg_stats['by_type']}")
    display(Image(filename=vg_png))
else:
    print("⚠️ 无法生成VG图像，请检查依赖")

# ==================== 2. 🆕 VG时间轴可视化 ====================
print("\n⏰ 渲染VG时间轴（专门展示时间流）...")
timeline_png, timeline_stats = visualize_vg_timeline(
    ctx,
    out_dir=".artifacts/visual"
)

if timeline_png and timeline_png.endswith('.png'):
    print(f"✅ 时间轴图生成成功: {timeline_png}")
    print(f"⏱️ 时间范围: {timeline_stats.get('time_range', ['未知', '未知'])}秒")
    print(f"🎯 有时间戳的节点: {timeline_stats.get('time_nodes', 0)}个")
    print(f"📋 按类型统计: {timeline_stats.get('by_type', {})}")
    display(Image(filename=timeline_png))
else:
    print("⚠️ 时间轴可视化失败，可能的原因:")
    if 'error' in timeline_stats:
        print(f"   错误: {timeline_stats['error']}")
    else:
        print("   matplotlib不可用，已生成文本格式")

# ==================== 3. 🆕 VG多模态关联矩阵 ====================
print("\n🔗 渲染VG多模态关联矩阵...")
matrix_png, matrix_stats = visualize_vg_modality_matrix(
    ctx,
    out_dir=".artifacts/visual"
)

if matrix_png and matrix_png.endswith('.png'):
    print(f"✅ 关联矩阵生成成功: {matrix_png}")
    print(f"🌐 总连接数: {matrix_stats.get('total_connections', 0)}")
    display(Image(filename=matrix_png))
else:
    print("⚠️ 关联矩阵可视化失败，已生成文本格式")

# ==================== 4. 🆕 VG质量分析 ====================
print("\n🔍 执行VG质量分析...")
quality_report = analyze_vg_quality(
    ctx,
    out_dir=".artifacts/visual"
)

if 'error' not in quality_report:
    print(f"✅ 质量分析完成")
    print(f"📊 总体质量评分: {quality_report.get('overall_quality', 0):.2f}/1.0 ({quality_report.get('quality_grade', 'Unknown')})")

    print("\n📋 分项评分:")
    for metric, score in quality_report.get('quality_scores', {}).items():
        print(f"   {metric}: {score:.2f}")

    print("\n🎯 质量改进建议:")
    for rec in quality_report.get('recommendations', []):
        print(f"   {rec}")

    # 时间覆盖率详情
    temporal = quality_report.get('temporal_coverage', {})
    if 'duration' in temporal:
        print(f"\n⏱️ 时间覆盖: {temporal['duration']:.1f}秒 "
              f"(密度: {temporal.get('time_density', 0):.2f}节点/秒)")

        # 显示时间间隙
        gaps = temporal.get('temporal_gaps', [])
        if gaps:
            print(f"⚠️ 发现 {len(gaps)} 个时间间隙 (>5秒):")
            for gap in gaps[:3]:  # 只显示前3个
                print(f"   {gap['start']:.1f}s - {gap['end']:.1f}s (间隙: {gap['duration']:.1f}s)")

    # 模态平衡详情
    balance = quality_report.get('modality_balance', {})
    print(f"\n⚖️ 模态平衡度: {balance.get('balance_score', 0):.2f}")
    print(f"   模态分布: {balance.get('stats', {})}")

else:
    print(f"❌ 质量分析失败: {quality_report.get('error', '未知错误')}")

# ==================== 5. 人脸缩略图 ====================
print("\n👤 导出人脸缩略图...")
thumbs = save_top_face_thumbs(ctx, out_dir=".artifacts/visual/faces", max_faces=3)
if thumbs:
    print(f"✅ 导出 {len(thumbs)} 张人脸缩略图:")
    for i, thumb_path in enumerate(thumbs):
        print(f"   {i+1}. {thumb_path}")
        display(Image(filename=thumb_path))
else:
    print("⚠️ 未导出人脸缩略图（可能未检测到人脸）")

# ==================== 总结 ====================
print("\n" + "="*60)
print("🎉 VG可视化分析完成！")
print("\n📝 生成的文件:")
print("   • vg_graph.png - 改进的标准VG图（使用有意义标签）")
print("   • vg_timeline.png - 🆕 时间轴可视化")
print("   • vg_modality_matrix.png - 🆕 多模态关联矩阵")
print("   • vg_quality_report.json - 🆕 质量分析报告")
print("   • faces/*.jpg - 人脸缩略图")

print("\n💡 使用建议:")
print("   1. 首先查看质量报告，了解VG构建的整体质量")
print("   2. 使用时间轴理解事件的时序发展")
print("   3. 通过关联矩阵发现模态间的关联模式")
print("   4. 原VG图现在使用更有意义的标签，更容易理解")

print("\n🎯 这些可视化回答了以下关键问题:")
print("   • 什么时间发生了什么？（时间轴）")
print("   • 哪些模态经常同时出现？（关联矩阵）")
print("   • 我们的记忆系统构建得好吗？（质量分析）")
print("   • 如何改进记忆系统？（质量建议）")