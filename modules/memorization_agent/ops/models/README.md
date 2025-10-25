# 多模态模型权重文件

## 权重文件清单

### 语音处理 (Voice Processing)
- **ERes2NetV2 权重**: `pretrained_eres2netv2w24s4ep4.ckpt`
- **用途**: 说话人嵌入提取，192维向量
- **官方下载地址**: https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt
- **下载方法**:
  ```bash
  # 方法1: 自动下载脚本
  python scripts/download_weights.py

  # 方法2: 手动下载
  wget https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt

  # 方法3: curl下载
  curl -o pretrained_eres2netv2w24s4ep4.ckpt https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt
  ```
- **状态**: ⚠️ 需要手动下载或运行下载脚本

### 人脸处理 (Face Processing)
- **InsightFace Buffalo_L 模型**: 自动下载
- **用途**: 人脸检测、识别、聚类
- **缓存位置**: `~/.insightface/models/`
- **状态**: ✅ 首次运行时自动下载

### 图像嵌入 (Image Embedding)
- **OpenCLIP 权重**: 自动下载
- **用途**: 图像语义嵌入
- **缓存位置**: `~/.cache/clip/`
- **状态**: ✅ 首次运行时自动下载

## 安装验证

```bash
# 验证依赖安装
python3 -c "
import insightface
import open_clip_torch
import speakerlab
print('✅ 所有多模态依赖已安装')
"

# 验证权重文件
ls -la modules/memorization_agent/ops/models/
```

## 注意事项

1. **ERes2NetV2 需要手动下载**: 这是语音处理的核心权重，必须手动放置
2. **其他权重自动缓存**: InsightFace和OpenCLIP会在首次使用时自动下载
3. **网络环境**: 建议使用稳定的网络连接，首次下载可能需要较长时间
4. **存储空间**: 所有权重文件总计约 2-3GB