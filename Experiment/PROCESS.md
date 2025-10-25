# PROCESS

## 2025-10-24 Memory Parameter Optimization Notebook Fix

- **目标**：确保参数优化实验在本地 `MemoryService` 实例上真正应用重排权重。  
- **代码实现**：在 `03_Memory_Parameter_Optimization.ipynb` 中引入 `runtime_config` 覆盖逻辑，新增 `_apply_local_rerank_weights` 辅助函数，同时保留对远程 API 的调用以维持一致性；为每轮实验输出当前覆盖权重信息，并在收尾阶段无条件恢复原始配置。  
- **测试验证**：尝试执行 `python3 -m modules.memory` 相关导入以校验 runtime 覆盖接口，因缺少 `pydantic` 依赖无法完成（环境未安装项目依赖）。  
- **结论评估**：Notebook 现已能够在本地同步热更新权重；待依赖安装后需重新运行 Experiment/03 验证不同权重组合是否产生差异。

## 2025-10-24 MemoryService BM25 Fallback

- **目标**：在缺少 `rank_bm25` 依赖时仍保持 BM25 得分，用于支持权重调优及实验分析。  
- **代码实现**：在 `modules/memory/application/service.py` 中实现 `_SimpleBM25` 纯 Python 版本；当第三方库缺失或初始化失败时自动切换并打印一次性警告，同时复用单次分词结果避免重复开销。  
- **测试验证**：尚未重新运行 Notebook 验证效果，需待环境或 fallback 参与后确认权重变化。  
- **结论评估**：BM25 分量不再恒为 0，预计重排权重调整将产生可观察的分数差异。
