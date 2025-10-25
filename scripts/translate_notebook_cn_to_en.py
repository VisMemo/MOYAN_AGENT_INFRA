from __future__ import annotations

import json
import sys
from typing import Dict, List, Any


CN_EN_MAP: Dict[str, str] = {
    # Headings / sections
    "多模态记忆系统性能验证与调试": "Multimodal Memory System Validation & Debug",
    "验证目标": "Validation Goals",
    "主要验证内容": "Key Validation Items",
    "技术架构": "Technical Architecture",
    "系统架构验证": "System Architecture Validation",
    "完整流水线执行": "Full Pipeline Execution",
    "真实记忆检索": "Real Memory Retrieval",
    "性能监控分析": "Performance Monitoring",
    "数据质量评估": "Data Quality Evaluation",
    "验证报告生成": "Report Generation",
    # Bullets
    "真实数据": "Real data",
    "标准API": "Standard API",
    "性能监控": "Performance monitoring",
    "质量评估": "Quality evaluation",
    "检索测试": "Retrieval test",
    # Paths / info
    "Notebook目录": "Notebook Directory",
    "项目根目录": "Project Root",
    "加载环境变量": "Loaded env file",
    "模块导入路径验证成功": "Module import path OK",
    "配置加载测试通过": "Config load OK",
    "功能测试警告": "Warning",
    "未找到modules目录，请检查项目路径": "modules directory not found; check project path",
    "已添加项目路径到sys.path": "Added project path to sys.path",
    "环境信息": "Environment",
    "Python版本": "Python Version",
    "路径": "Path",
    "环境配置完成，可以开始性能验证！": "Environment ready; start validation!",
    # Health / embedding
    "嵌入": "Embedding",
    "服务健康": "Service Health",
    "健康": "Health",
    "健康检查失败": "Health check failed",
    "已保存": "Saved",
    # Common UI phrases
    "设置图白名单": "Set graph whitelist",
    "确保向量集合存在": "Ensure vector collections exist",
    "快速诊断": "Quick Diagnosis",
    "搜索取回种子ID": "Search seed id",
    "直接读取邻居": "Read neighbors directly",
    # Query examples
    "电视": "tv",
    "遥控器": "remote",
    "爆米花": "popcorn",
    "电热水壶": "kettle",
    "窗帘": "curtain",
    "空调": "air conditioner",
    "可乐": "cola",
    "零食": "snack",
    "客厅": "living room",
}


def _replace_text(s: str) -> str:
    out = s
    for cn, en in CN_EN_MAP.items():
        if cn in out:
            out = out.replace(cn, en)
    return out


def translate_notebook(path: str) -> None:
    with open(path, "r", encoding="utf-8") as f:
        nb = json.load(f)
    changed = 0
    for cell in nb.get("cells", []):
        src = cell.get("source")
        if isinstance(src, list):
            new_src = []
            mod = False
            for line in src:
                nl = _replace_text(line)
                if nl != line:
                    mod = True
                new_src.append(nl)
            if mod:
                cell["source"] = new_src
                changed += 1
        elif isinstance(src, str):
            nl = _replace_text(src)
            if nl != src:
                cell["source"] = nl
                changed += 1
    with open(path, "w", encoding="utf-8") as f:
        json.dump(nb, f, ensure_ascii=False, indent=2)
    print(f"translated_cells={changed}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/translate_notebook_cn_to_en.py <notebook.ipynb>")
        sys.exit(1)
    translate_notebook(sys.argv[1])

