# 多模态记忆系统实验指南

## 🎯 实验概述

本实验提供了完整的多模态记忆系统可视化流程，从视频输入到记忆搜索的端到端演示。

## 📋 实验文件

- `01_Memory_Pipeline_Visualization.ipynb` - 主要实验notebook
- `README.md` - 本文件，实验指南

## 🔧 环境配置状态

### ✅ 已完成的配置

1. **基础环境** - UV虚拟环境 + Python 3.11
2. **PyTorch** - 2.8.0 + Apple Silicon MPS加速
3. **InsightFace** - 0.7.3 + Buffalo_L模型已下载
4. **SpeakerLab** - 0.0.6 语音处理库
5. **权重目录** - 创建了models目录结构

### ⚠️ 需要注意的问题

1. **OpenCLIP** - 已安装但需要网络连接下载模型权重
2. **ERes2NetV2权重** - 需要手动下载到指定位置
3. **SSL证书** - 某些模型下载可能遇到SSL问题

## 🚀 实验开始

### 1. 启动Jupyter Notebook

```bash
# 激活虚拟环境
source .venv/bin/activate

# 启动Jupyter
jupyter lab
```

### 2. 运行实验步骤

在浏览器中打开 `01_Memory_Pipeline_Visualization.ipynb`，按顺序执行以下步骤：

#### 步骤0: 环境验证
- 检查所有模型依赖是否正常
- 验证PyTorch MPS加速
- 确认InsightFace模型可用性

#### 步骤1: 视频预处理
- 设置您的视频文件路径
- 提取视频帧和音频
- 可视化视频帧采样

#### 步骤2: 人脸检测与聚类
- 执行人脸检测
- 人物聚类分析
- 可视化人脸聚类结果

#### 步骤3: 语音处理与嵌入
- 音频分段处理
- 说话人识别
- 语音嵌入提取

#### 步骤4: 多模态融合
- 构建人物-声音关联图
- 分析多模态关系
- 可视化图结构

#### 步骤5: 记忆存储
- 存储到向量数据库
- 图数据库关系存储
- 统计存储性能

#### 步骤6: 记忆搜索与分析
- 执行相似度搜索
- 命中率分析
- 搜索性能评估

## 📁 需要准备的文件

### 视频文件
- 准备一个包含人脸和语音的MP4视频文件
- 建议时长：1-5分钟
- 建议分辨率：720p或1080p

### 模型权重文件（可选）
如果需要完整的语音处理功能：

1. **下载ERes2NetV2权重**：
   ```bash
   # 使用ModelScope官方下载地址
   wget https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt

   # 放置到：modules/memorization_agent/ops/models/pretrained_eres2netv2w24s4ep4.ckpt
   ```

## 🛠️ 故障排除

### 常见问题

1. **InsightFace模型下载失败**
   - 模型会自动下载到 `~/.insightface/models/`
   - 确保网络连接正常
   - 如果失败，可手动下载Buffalo_L模型

2. **OpenCLIP SSL错误**
   - 这是SSL证书验证问题
   - 可以在notebook中跳过图像嵌入部分
   - 或者配置SSL证书

3. **内存不足**
   - 减少视频帧数：设置 `max_frames=30`
   - 缩短视频长度
   - 使用较低分辨率视频

4. **MPS加速不可用**
   - 系统会自动回退到CPU
   - 不影响功能，只影响速度

### 网络问题解决方案

如果遇到模型下载困难：

1. **使用代理**：
   ```bash
   export HTTP_PROXY=your_proxy
   export HTTPS_PROXY=your_proxy
   ```

2. **手动下载模型**：
   - InsightFace: 手动下载Buffalo_L到 `~/.insightface/models/`
   - OpenCLIP: 模型会在首次使用时缓存到 `~/.cache/clip/`

## 📊 实验输出

实验过程中会生成以下可视化结果：

1. **视频帧采样图** - 显示视频的关键帧
2. **人脸聚类结果** - 每个人物的人脸样本
3. **语音时间线** - 语音段的时序分布
4. **多模态图结构** - 人物-声音关系网络
5. **记忆存储统计** - 存储性能图表
6. **搜索分析报告** - 相似度分布和命中率

## 🎯 学习目标

通过本实验，您将理解：

- 多模态数据的处理流程
- 人脸识别和聚类的原理
- 语音识别和说话人分离
- 图数据库和向量数据库的应用
- 记忆系统的搜索机制
- 多模态融合的技术实现

## 🚀 扩展实验

完成基础实验后，可以尝试：

1. **性能优化** - 测试不同参数下的处理速度
2. **准确性评估** - 使用标注数据评估识别准确率
3. **大规模测试** - 处理更长的视频
4. **实时处理** - 实现流式处理架构

## 📚 参考资料

- [InsightFace文档](https://github.com/deepinsight/insightface)
- [OpenCLIP文档](https://github.com/mlfoundations/open_clip)
- [SpeakerLab文档](https://github.com/yeyupiaoling/SpeakerLab)
- [PyTorch文档](https://pytorch.org/docs/)

---

🎉 **开始您的多模态记忆探索之旅吧！**