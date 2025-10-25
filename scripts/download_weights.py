#!/usr/bin/env python3
"""
下载多模态模型权重文件
"""
import os
import sys
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def download_eres2netv2():
    """下载ERes2NetV2语音模型权重"""
    target_path = Path(__file__).parent.parent / "modules/memorization_agent/ops/models/pretrained_eres2netv2w24s4ep4.ckpt"

    if target_path.exists() and target_path.stat().st_size > 1000:
        logger.info(f"权重文件已存在: {target_path}")
        return True

    logger.info("开始下载ERes2NetV2权重文件...")

    # ModelScope官方下载地址
    download_url = "https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt"

    try:
        import requests
        from tqdm import tqdm

        logger.info(f"从ModelScope下载: {download_url}")

        # 创建目录
        target_path.parent.mkdir(parents=True, exist_ok=True)

        # 下载文件
        response = requests.get(download_url, stream=True, timeout=300)
        response.raise_for_status()

        total_size = int(response.headers.get('content-length', 0))

        with open(target_path, 'wb') as f:
            with tqdm(total=total_size, unit='B', unit_scale=True, desc="下载权重文件") as pbar:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        pbar.update(len(chunk))

        logger.info(f"✅ 权重文件下载完成: {target_path}")
        logger.info(f"文件大小: {target_path.stat().st_size:,} bytes")
        return True

    except ImportError:
        logger.warning("requests库未安装，尝试手动下载")
        return manual_download_instructions(target_path)
    except Exception as e:
        logger.error(f"下载失败: {e}")
        return manual_download_instructions(target_path)

def manual_download_instructions(target_path):
    """提供手动下载指导"""
    logger.info("ERes2NetV2权重文件需要手动下载")
    logger.info("请使用以下任一方法下载:")
    logger.info("1. 官方ModelScope地址:")
    logger.info("   https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common")
    logger.info("   直接下载: pretrained_eres2netv2w24s4ep4.ckpt")
    logger.info("")
    logger.info("2. 使用wget或curl:")
    download_url = "https://modelscope.cn/models/iic/speech_eres2netv2w24s4ep4_sv_zh-cn_16k-common/resolve/master/pretrained_eres2netv2w24s4ep4.ckpt"
    logger.info(f"   wget {download_url}")
    logger.info(f"   curl -o pretrained_eres2netv2w24s4ep4.ckpt {download_url}")
    logger.info("")
    logger.info(f"下载后重命名为 pretrained_eres2netv2w24s4ep4.ckpt 并放置到: {target_path}")

    # 创建占位文件
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.touch()
    logger.info(f"创建占位文件: {target_path}")
    return False

def main():
    logger.info("开始检查和下载模型权重...")

    # 检查weights目录
    weights_dir = Path(__file__).parent.parent / "modules/memorization_agent/ops/models"
    weights_dir.mkdir(parents=True, exist_ok=True)
    logger.info(f"权重目录: {weights_dir}")

    # 下载ERes2NetV2
    eres_success = download_eres2netv2()

    logger.info("权重检查完成")
    logger.info("注意: InsightFace和OpenCLIP的权重会在首次运行时自动下载缓存")

if __name__ == "__main__":
    main()