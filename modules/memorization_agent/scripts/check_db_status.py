#!/usr/bin/env python3
"""
直接检查数据库状态，验证数据写入情况
"""

import sqlite3
import json
from pathlib import Path

# 查找数据库文件
db_paths = [
    ".artifacts/memory/memory.db",
    ".artifacts/memory/vector_store.db",
    "modules/memory/.artifacts/memory.db",
]

print("=" * 80)
print("📊 检查记忆数据库状态")
print("=" * 80)

found_db = None
for db_path in db_paths:
    p = Path(db_path)
    if p.exists():
        found_db = str(p)
        print(f"\n✅ 找到数据库: {found_db}")
        print(f"   大小: {p.stat().st_size / 1024:.2f} KB")
        break

if not found_db:
    print("\n❌ 未找到数据库文件")
    print("\n请先运行Pipeline写入数据:")
    print("  python scripts/e2e_minimal_demo.py")
    exit(1)

print("\n" + "-" * 80)

try:
    conn = sqlite3.connect(found_db)
    cursor = conn.cursor()
    
    # 检查表结构
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    print(f"\n📋 数据库表: {', '.join(tables)}")
    
    if 'memories' not in tables:
        print("\n❌ 未找到memories表")
        exit(1)
    
    # 统计总记录数
    cursor.execute("SELECT COUNT(*) FROM memories")
    total = cursor.fetchone()[0]
    print(f"\n📊 总记录数: {total}")
    
    if total == 0:
        print("\n⚠️  数据库为空，请先运行Pipeline写入数据")
        exit(0)
    
    # 统计按source分类
    print("\n📊 按source分类:")
    cursor.execute("""
        SELECT 
            json_extract(metadata, '$.source') as source,
            COUNT(*) as count
        FROM memories
        GROUP BY source
        ORDER BY count DESC
    """)
    
    for row in cursor.fetchall():
        source = row[0] or "unknown"
        count = row[1]
        print(f"   - {source}: {count}条")
    
    # 统计按kind/modality分类
    print("\n📊 按kind/modality分类:")
    cursor.execute("""
        SELECT 
            kind,
            modality,
            COUNT(*) as count
        FROM memories
        GROUP BY kind, modality
        ORDER BY count DESC
    """)
    
    for row in cursor.fetchall():
        kind = row[0]
        modality = row[1]
        count = row[2]
        print(f"   - {kind}/{modality}: {count}条")
    
    # 统计时间信息覆盖
    print("\n📊 时间信息覆盖:")
    cursor.execute("""
        SELECT 
            COUNT(CASE WHEN json_extract(metadata, '$.timestamp') IS NOT NULL THEN 1 END) as with_timestamp,
            COUNT(CASE WHEN json_extract(metadata, '$.clip_id') IS NOT NULL THEN 1 END) as with_clip_id,
            COUNT(*) as total
        FROM memories
    """)
    row = cursor.fetchone()
    print(f"   - timestamp: {row[0]}/{row[2]} ({row[0]*100//row[2]}%)")
    print(f"   - clip_id: {row[1]}/{row[2]} ({row[1]*100//row[2]}%)")
    
    # 显示每种source的样例
    print("\n📋 各来源数据样例:")
    sources = ["asr", "llm_semantic", "scene", "objects", "thumbnail"]
    
    for source in sources:
        cursor.execute("""
            SELECT contents, metadata
            FROM memories
            WHERE json_extract(metadata, '$.source') = ?
            LIMIT 2
        """, (source,))
        
        rows = cursor.fetchall()
        if rows:
            print(f"\n  🔹 {source} ({len(rows)}条样例):")
            for i, row in enumerate(rows, 1):
                try:
                    contents = json.loads(row[0]) if row[0] else []
                    metadata = json.loads(row[1]) if row[1] else {}
                    content_text = contents[0] if contents else ""
                    content_preview = content_text[:60] if content_text else ""
                    
                    print(f"     [{i}] {content_preview}")
                    
                    time_info = []
                    if metadata.get("timestamp"):
                        time_info.append(f"ts={metadata['timestamp']:.1f}s")
                    if metadata.get("clip_id") is not None:
                        time_info.append(f"clip={metadata['clip_id']}")
                    if time_info:
                        print(f"         {', '.join(time_info)}")
                except Exception as e:
                    print(f"     [解析错误: {e}]")
    
    conn.close()
    
    print("\n" + "=" * 80)
    print("✅ 数据库检查完成")
    print("=" * 80)
    
    # 给出下一步建议
    cursor = sqlite3.connect(found_db).cursor()
    cursor.execute("SELECT COUNT(*) FROM memories WHERE json_extract(metadata, '$.source') = 'asr'")
    asr_count = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM memories WHERE json_extract(metadata, '$.source') = 'llm_semantic'")
    llm_count = cursor.fetchone()[0]
    
    print("\n💡 下一步建议:")
    if asr_count == 0:
        print("   ⚠️  缺少ASR数据 - 需要重新运行Pipeline并启用enable_diarization")
    if llm_count == 0:
        print("   ⚠️  缺少LLM语义 - 需要重新运行Pipeline并启用enable_llm_semantic")
    if asr_count > 0 and llm_count > 0:
        print("   ✅ 数据完整，可以运行搜索测试:")
        print("      python scripts/test_search_completeness.py")
    
except Exception as e:
    print(f"\n❌ 数据库查询失败: {e}")
    import traceback
    traceback.print_exc()