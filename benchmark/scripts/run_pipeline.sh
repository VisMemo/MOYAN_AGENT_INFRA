#!/bin/bash
#
# LoCoMo Text Pipeline - 一键运行脚本
#
# 用法:
#   ./run_pipeline.sh                    # 默认运行 conv-26
#   ./run_pipeline.sh conv-26            # 指定 sample_id
#   ./run_pipeline.sh conv-26 --skip-import  # 跳过导入步骤
#   ./run_pipeline.sh conv-26 --skip-benchmark  # 跳过评测步骤
#
# 环境要求:
#   - OPENROUTER_API_KEY 已设置
#   - Memory API 服务已启动 (http://127.0.0.1:8000)
#   - Qdrant 已启动 (http://127.0.0.1:6333)
#

set -e  # 遇到错误立即退出

# ============================================================================
# 配置
# ============================================================================

SAMPLE_ID="${1:-conv-26}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$(dirname "$SCRIPT_DIR")"

# 数据目录 (locomo 数据集)
RAW_DATA="$BASE_DIR/data/locomo/raw/locomo10.json"
STEP1_DIR="$BASE_DIR/data/locomo/step1_events/$SAMPLE_ID"
STEP2_DIR="$BASE_DIR/data/locomo/step2_facts/${SAMPLE_ID}_latest"
STEP3_DIR="$BASE_DIR/data/locomo/step3_graph/${SAMPLE_ID}_latest"
OUTPUT_DIR="$BASE_DIR/outputs/${SAMPLE_ID}_$(date +%Y%m%d_%H%M%S)"

# 模型配置
EXTRACT_MODEL="${EXTRACT_MODEL:-google/gemini-2.5-flash}"
BATCH_SESSIONS="${BATCH_SESSIONS:-3}"

# API 配置
MEMORY_API_URL="${MEMORY_API_URL:-http://127.0.0.1:8000}"
TENANT_ID="${TENANT_ID:-locomo_bench}"

# 跳过选项
SKIP_IMPORT=false
SKIP_BENCHMARK=false
SKIP_EXTRACT=false

for arg in "$@"; do
    case $arg in
        --skip-import) SKIP_IMPORT=true ;;
        --skip-benchmark) SKIP_BENCHMARK=true ;;
        --skip-extract) SKIP_EXTRACT=true ;;
    esac
done

# 绕过代理
export NO_PROXY="*"
export no_proxy="*"
export http_proxy=""
export https_proxy=""
export HTTP_PROXY=""
export HTTPS_PROXY=""

# OpenRouter API Key (硬编码)
export OPENROUTER_API_KEY="${OPENROUTER_API_KEY:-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}"

# DashScope API Key (硬编码)
export DASHSCOPE_API_KEY="${DASHSCOPE_API_KEY:-sk-9cf87146700641cb80564612af7b1733}"

# ============================================================================
# 激活虚拟环境
# ============================================================================

PROJECT_ROOT="$(dirname "$BASE_DIR")"
VENV_PATH="$PROJECT_ROOT/.venv"

if [ -f "$VENV_PATH/bin/activate" ]; then
    source "$VENV_PATH/bin/activate"
    echo -e "\033[32m[OK]\033[0m 已激活虚拟环境: $VENV_PATH"
else
    echo -e "\033[31m[ERROR]\033[0m 虚拟环境不存在: $VENV_PATH"
    echo "请先运行: cd $PROJECT_ROOT && uv sync"
    exit 1
fi

# ============================================================================
# 辅助函数
# ============================================================================

log_info() {
    echo -e "\033[34m[INFO]\033[0m $1"
}

log_success() {
    echo -e "\033[32m[OK]\033[0m $1"
}

log_error() {
    echo -e "\033[31m[ERROR]\033[0m $1"
}

log_step() {
    echo ""
    echo "============================================================================"
    echo -e "\033[33m$1\033[0m"
    echo "============================================================================"
}

check_service() {
    local url="$1"
    local name="$2"
    if curl -s --max-time 5 "$url" > /dev/null 2>&1; then
        log_success "$name 服务正常"
        return 0
    else
        log_error "$name 服务不可用: $url"
        return 1
    fi
}

# ============================================================================
# 环境检查
# ============================================================================

log_step "Step 0: 环境检查"

# 检查 OPENROUTER_API_KEY
if [ -z "$OPENROUTER_API_KEY" ]; then
    log_error "OPENROUTER_API_KEY 未设置"
    echo "请设置: export OPENROUTER_API_KEY='sk-or-v1-xxx'"
    exit 1
fi
log_success "OPENROUTER_API_KEY 已设置"

# 检查原始数据
if [ ! -f "$RAW_DATA" ]; then
    log_error "原始数据不存在: $RAW_DATA"
    exit 1
fi
log_success "原始数据存在: $RAW_DATA"

# 检查服务（仅在需要时）
if [ "$SKIP_IMPORT" = false ]; then
    check_service "$MEMORY_API_URL/health" "Memory API" || exit 1
fi

# ============================================================================
# 重置数据库
# ============================================================================

reset_databases() {
    log_step "重置数据库"
    
    cd "$BASE_DIR"
    PYTHONPATH="$BASE_DIR" python3 << 'PYEOF'
import sys

# 1. 重置 Qdrant
print("重置 Qdrant...")
try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, VectorParams
    
    client = QdrantClient(host="127.0.0.1", port=6333)
    
    # 删除 memory_text collection
    try:
        client.delete_collection("memory_text")
        print("  删除 memory_text collection")
    except:
        pass
    
    # 重新创建
    client.create_collection(
        collection_name="memory_text",
        vectors_config=VectorParams(size=1536, distance=Distance.COSINE),
    )
    print("  ✅ 重新创建 memory_text (dim=1536, cosine)")
except Exception as e:
    print(f"  ❌ Qdrant 重置失败: {e}")
    sys.exit(1)

# 2. 重置 Neo4j
print("重置 Neo4j...")
try:
    from neo4j import GraphDatabase
    
    driver = GraphDatabase.driver(
        "bolt://127.0.0.1:7687",
        auth=("neo4j", "zhaoxiang973100")
    )
    
    with driver.session() as session:
        result = session.run("MATCH (n) RETURN count(n) as count")
        count = result.single()["count"]
        print(f"  当前节点数: {count}")
        
        session.run("MATCH (n) DETACH DELETE n")
        print("  ✅ 已清空所有节点和关系")
    
    driver.close()
except Exception as e:
    print(f"  ❌ Neo4j 重置失败: {e}")
    sys.exit(1)

print("✅ 数据库重置完成")
PYEOF

    if [ $? -ne 0 ]; then
        log_error "数据库重置失败"
        exit 1
    fi
    log_success "数据库重置完成"
}

# 执行数据库重置（在导入前）
if [ "$SKIP_IMPORT" = false ]; then
    reset_databases
fi

log_info "Sample ID: $SAMPLE_ID"
log_info "Extract Model: $EXTRACT_MODEL"
log_info "Output Dir: $OUTPUT_DIR"

# ============================================================================
# Step 1: 转换 Event/TimeSlice
# ============================================================================

log_step "Step 1: 转换 Event/TimeSlice"

mkdir -p "$STEP1_DIR"

cd "$BASE_DIR"
PYTHONPATH="$BASE_DIR" python3 "$SCRIPT_DIR/step1_convert_events.py" \
    --input "$RAW_DATA" \
    --output-dir "$STEP1_DIR" \
    --sample-filter "$SAMPLE_ID"

if [ ! -f "$STEP1_DIR/events.jsonl" ]; then
    log_error "Step 1 输出文件不存在"
    exit 1
fi

EVENTS_COUNT=$(wc -l < "$STEP1_DIR/events.jsonl" | tr -d ' ')
QUERIES_COUNT=$(wc -l < "$STEP1_DIR/queries.jsonl" | tr -d ' ')
log_success "Step 1 完成: $EVENTS_COUNT events, $QUERIES_COUNT queries"

# ============================================================================
# Step 2: LLM 抽取 Fact
# ============================================================================

if [ "$SKIP_EXTRACT" = false ]; then
    log_step "Step 2: LLM 抽取 Fact (使用 $EXTRACT_MODEL)"

    mkdir -p "$STEP2_DIR"

    cd "$BASE_DIR"
    PYTHONPATH="$BASE_DIR" python3 "$SCRIPT_DIR/step2_extract_facts.py" \
        --input "$RAW_DATA" \
        --output "$STEP2_DIR/facts.jsonl" \
        --sample-filter "$SAMPLE_ID" \
        --model "$EXTRACT_MODEL" \
        --batch-sessions "$BATCH_SESSIONS"

    if [ ! -f "$STEP2_DIR/facts.jsonl" ]; then
        log_error "Step 2 输出文件不存在"
        exit 1
    fi

    FACTS_COUNT=$(wc -l < "$STEP2_DIR/facts.jsonl" | tr -d ' ')
    log_success "Step 2 完成: $FACTS_COUNT facts"
else
    log_info "跳过 Step 2 (--skip-extract)"
    # 使用已有的最新数据 (优先级: _latest > _v3 > 无后缀)
    STEP2_DIR="$BASE_DIR/data/locomo/step2_facts/${SAMPLE_ID}_latest"
    if [ ! -f "$STEP2_DIR/facts.jsonl" ]; then
        STEP2_DIR="$BASE_DIR/data/locomo/step2_facts/${SAMPLE_ID}_v3"
    fi
    if [ ! -f "$STEP2_DIR/facts.jsonl" ]; then
        STEP2_DIR="$BASE_DIR/data/locomo/step2_facts/${SAMPLE_ID}"
    fi
    log_info "使用已有数据: $STEP2_DIR"
fi

# ============================================================================
# Step 3: 构建完整图谱
# ============================================================================

log_step "Step 3: 构建完整图谱"

mkdir -p "$STEP3_DIR"

cd "$BASE_DIR"
PYTHONPATH="$BASE_DIR" python3 "$SCRIPT_DIR/step3_build_graph.py" \
    --events "$STEP1_DIR/events.jsonl" \
    --facts "$STEP2_DIR/facts.jsonl" \
    --output-dir "$STEP3_DIR" \
    --tenant "$TENANT_ID"

if [ ! -f "$STEP3_DIR/all_entries.jsonl" ] || [ ! -f "$STEP3_DIR/all_links.jsonl" ]; then
    log_error "Step 3 输出文件不存在"
    exit 1
fi

ENTRIES_COUNT=$(wc -l < "$STEP3_DIR/all_entries.jsonl" | tr -d ' ')
LINKS_COUNT=$(wc -l < "$STEP3_DIR/all_links.jsonl" | tr -d ' ')
log_success "Step 3 完成: $ENTRIES_COUNT entries, $LINKS_COUNT links"

# ============================================================================
# Step 4: 导入数据库
# ============================================================================

if [ "$SKIP_IMPORT" = false ]; then
    log_step "Step 4: 导入数据库"

    cd "$BASE_DIR"
    PYTHONPATH="$BASE_DIR" python3 "$SCRIPT_DIR/step4_import_to_db.py" \
        --entries "$STEP3_DIR/all_entries.jsonl" \
        --links "$STEP3_DIR/all_links.jsonl" \
        --base-url "$MEMORY_API_URL" \
        --tenant "$TENANT_ID"

    log_success "Step 4 完成: 数据已导入"
else
    log_info "跳过 Step 4 (--skip-import)"
fi

# ============================================================================
# Step 5: 运行评测
# ============================================================================

if [ "$SKIP_BENCHMARK" = false ]; then
    log_step "Step 5: 运行评测"

    mkdir -p "$OUTPUT_DIR"

    cd "$BASE_DIR"
    PYTHONPATH="$BASE_DIR" python3 "$SCRIPT_DIR/step5_run_benchmark.py" \
        --queries "$STEP1_DIR/queries.jsonl" \
        --output-dir "$OUTPUT_DIR" \
        --enable-judge \
        --concurrency 4

    log_success "Step 5 完成: 结果保存在 $OUTPUT_DIR"
else
    log_info "跳过 Step 5 (--skip-benchmark)"
fi

# ============================================================================
# 完成
# ============================================================================

log_step "Pipeline 完成"

echo ""
echo "数据文件:"
echo "  - Events/TimeSlices: $STEP1_DIR/events.jsonl"
echo "  - Queries: $STEP1_DIR/queries.jsonl"
echo "  - Facts: $STEP2_DIR/facts.jsonl"
echo "  - Graph Entries: $STEP3_DIR/all_entries.jsonl"
echo "  - Graph Links: $STEP3_DIR/all_links.jsonl"
if [ "$SKIP_BENCHMARK" = false ]; then
    echo "  - Benchmark Results: $OUTPUT_DIR/"
fi
echo ""
log_success "全部完成!"
