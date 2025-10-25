# 🎨 专业版视频时间轴可视化 v3.0 - 实时YOLO检测版
# 新增：实时YOLO物体检测 + 人脸检测框绘制

import cv2
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np
import unicodedata
import base64
from IPython.display import Image, display
from matplotlib import rcParams
import os

# 设置中文字体
try:
    rcParams['font.sans-serif'] = ['PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'SimHei', 'Arial Unicode MS']
    rcParams['axes.unicode_minus'] = False
except:
    pass

# 全局YOLO模型缓存
_YOLO_MODEL = None

def get_yolo_model():
    """获取或初始化YOLO模型"""
    global _YOLO_MODEL
    if _YOLO_MODEL is not None:
        return _YOLO_MODEL
    
    try:
        from ultralytics import YOLO
        model_name = os.getenv("MEMA_YOLO_MODEL", "yolov8n.pt")
        print(f"🔧 加载YOLO模型: {model_name}")
        _YOLO_MODEL = YOLO(model_name)
        print(f"✅ YOLO模型加载成功")
        return _YOLO_MODEL
    except Exception as e:
        print(f"❌ YOLO模型加载失败: {e}")
        print("   提示: pip install ultralytics")
        return None

def detect_objects_in_frame(frame_img, model, conf=0.35):
    """
    对单帧图片进行YOLO检测
    
    返回: [{
        'bbox': [x1, y1, x2, y2],
        'class': 'sofa',
        'confidence': 0.95
    }, ...]
    """
    if model is None:
        return []
    
    try:
        results = model.predict(frame_img, conf=conf, verbose=False)
        if not results:
            return []
        
        detections = []
        res = results[0]
        
        # 获取类别名称映射
        names = getattr(model, "names", {})
        
        # 提取检测结果
        if hasattr(res, 'boxes') and res.boxes is not None:
            boxes = res.boxes
            
            # 获取xyxy坐标
            if hasattr(boxes, 'xyxy'):
                xyxy_list = boxes.xyxy.cpu().numpy()
            else:
                xyxy_list = []
            
            # 获取类别和置信度
            cls_list = boxes.cls.cpu().numpy() if hasattr(boxes, 'cls') else []
            conf_list = boxes.conf.cpu().numpy() if hasattr(boxes, 'conf') else []
            
            for bbox, cls_id, conf_val in zip(xyxy_list, cls_list, conf_list):
                x1, y1, x2, y2 = bbox
                class_name = names.get(int(cls_id), f"class_{int(cls_id)}")
                
                detections.append({
                    'bbox': [float(x1), float(y1), float(x2), float(y2)],
                    'class': class_name,
                    'confidence': float(conf_val)
                })
        
        return detections
    
    except Exception as e:
        print(f"⚠️ 检测失败: {e}")
        return []

def decode_base64_image(b64_str):
    """解码base64图片"""
    try:
        if ',' in b64_str:
            b64_str = b64_str.split(',')[1]
        img_data = base64.b64decode(b64_str)
        img_array = np.frombuffer(img_data, dtype=np.uint8)
        img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
        return cv2.cvtColor(img, cv2.COLOR_BGR2RGB) if img is not None else None
    except Exception as e:
        print(f"解码图片失败: {e}")
        return None

def clean_text(text: str) -> str:
    """清理文本，保留中英文"""
    if text is None:
        return ""
    s = str(text).replace('\uFFFD', '').replace('\x00', '')
    s = unicodedata.normalize('NFKC', s)
    s = ''.join(ch for ch in s if not unicodedata.category(ch).startswith('C'))
    return s.strip()[:30]

def create_professional_timeline(ctx, output_path="professional_timeline.png"):
    """
    创建按时间顺序排列的多行时间轴可视化
    
    改进：
    - 按时间顺序排列（每行一个时间轴）
    - 增加YOLO物体检测标签
    - 修复中文乱码（只使用ASCII安全字符）
    - 丰富语义信息（场景+物体+人脸）
    """
    
    print("🎨 开始生成时间轴可视化...")
    
    # 提取数据
    sl = ctx.get("slice", {}) or {}
    frames = sl.get("frames") or []
    segments = sl.get("segments") or []
    vision = ctx.get("vision") or {}
    vg = ctx.get("vg")
    
    if not frames:
        print("❌ 没有找到frames数据")
        return None
    
    # 配置参数
    frames_per_row = 6  # 每行6帧
    max_frames = 24     # 总共4行
    
    duration = float(sl.get("total_duration") or 0.0)
    fps = float(sl.get("sample_fps") or 0.0) or 1.0
    total_frames = len(frames)
    
    print(f"📊 总帧数={total_frames}, 时长={duration:.1f}s, FPS={fps:.1f}")
    
    # 按时间顺序均匀采样
    if total_frames <= max_frames:
        sample_indices = list(range(total_frames))
    else:
        step = total_frames / max_frames
        sample_indices = [min(int(i * step), total_frames - 1) for i in range(max_frames)]
    
    # 解码图片并按时间排序
    valid_frames = []
    for idx in sample_indices:
        img = decode_base64_image(frames[idx])
        if img is not None:
            time_sec = idx / fps if fps > 0 else 0.0
            valid_frames.append((idx, time_sec, img))
    
    # 按时间排序（确保顺序正确）
    valid_frames.sort(key=lambda x: x[1])
    
    if not valid_frames:
        print("❌ 没有成功解码任何帧")
        return None
    
    print(f"✅ 成功解码 {len(valid_frames)} 帧")
    
    # 初始化YOLO模型（用于实时检测）
    yolo_model = get_yolo_model()
    yolo_conf = 0.35  # 置信度阈值
    
    # 计算行数
    num_rows = (len(valid_frames) + frames_per_row - 1) // frames_per_row
    
    # 创建图表 - 每行包含帧和时间轴
    fig_height = num_rows * 4 + 2
    fig = plt.figure(figsize=(20, fig_height), dpi=200)
    fig.suptitle('Video Timeline with Object Detection & Semantic Analysis',
                 fontsize=18, fontweight='bold', y=0.98)
    
    # 获取所有数据源
    semantic_nodes = vision.get("semantic_nodes") or []
    id2faces = vision.get("id2faces") or {}
    nodes = getattr(vg, "nodes", {}) if vg is not None else {}
    
    # 调试信息
    print(f"🔍 Vision数据键: {list(vision.keys())}")
    print(f"👤 人脸数据: {len(id2faces)} 个ID")
    
    if yolo_model:
        print(f"🎯 将对每一帧进行实时YOLO检测（conf={yolo_conf}）")
    else:
        print(f"⚠️ YOLO模型未加载，将跳过物体检测")
    
    # 辅助函数
    def get_clip_at_time(t: float):
        for seg in segments:
            if float(seg.get("start", 0.0)) <= t <= float(seg.get("end", 0.0)):
                return int(seg.get("index", 0))
        return None
    
    def safe_text(text: str) -> str:
        """只保留ASCII可打印字符，避免乱码"""
        if not text:
            return ""
        # 移除非ASCII字符
        text = ''.join(c if ord(c) < 128 else ' ' for c in str(text))
        # 清理控制字符
        text = ''.join(c for c in text if c.isprintable() or c == ' ')
        return text.strip()[:25]
    
    # 按行绘制
    for row_idx in range(num_rows):
        # 计算当前行的帧范围
        start_idx = row_idx * frames_per_row
        end_idx = min(start_idx + frames_per_row, len(valid_frames))
        row_frames = valid_frames[start_idx:end_idx]
        
        if not row_frames:
            continue
        
        # 创建子图网格：帧行 + 时间轴行
        gs = fig.add_gridspec(
            num_rows * 2, frames_per_row,
            hspace=0.15, wspace=0.15,
            top=0.94, bottom=0.05, left=0.05, right=0.95,
            height_ratios=[3, 0.5] * num_rows
        )
        
        # 绘制当前行的帧
        for col_idx, (frame_idx, time_sec, frame_img) in enumerate(row_frames):
            # 帧子图
            ax_img = fig.add_subplot(gs[row_idx * 2, col_idx])
            
            # 裁剪为正方形（保留原始尺寸用于检测框计算）
            h, w = frame_img.shape[:2]
            size = min(h, w)
            crop_y = (h-size)//2
            crop_x = (w-size)//2
            frame_img_cropped = frame_img[crop_y:crop_y+size, crop_x:crop_x+size]
            
            ax_img.imshow(frame_img_cropped)
            ax_img.axis('off')
            
            # 🎯 实时YOLO检测
            detections = []
            if yolo_model is not None:
                detections = detect_objects_in_frame(frame_img, yolo_model, conf=yolo_conf)
            
            # 绘制检测框
            img_h, img_w = frame_img_cropped.shape[:2]
            
            # 1. 绘制YOLO物体检测框（实时检测结果）
            for idx_obj, obj in enumerate(detections[:5]):  # 最多显示5个物体
                bbox = obj.get('bbox', [])
                if len(bbox) >= 4:
                    x1, y1, x2, y2 = bbox[:4]
                    
                    # 调整坐标到裁剪后的图片
                    x1_adj = max(0, x1 - crop_x)
                    y1_adj = max(0, y1 - crop_y)
                    x2_adj = min(img_w, x2 - crop_x)
                    y2_adj = min(img_h, y2 - crop_y)
                    
                    # 确保框在图片内且有效
                    if x2_adj > x1_adj and y2_adj > y1_adj and x1_adj < img_w and y1_adj < img_h:
                        # 绘制矩形框
                        rect = patches.Rectangle(
                            (x1_adj, y1_adj), x2_adj - x1_adj, y2_adj - y1_adj,
                            linewidth=2.5, edgecolor='#00FF00', facecolor='none',
                            linestyle='-', alpha=0.9, zorder=10
                        )
                        ax_img.add_patch(rect)
                        
                        # 添加物体标签
                        obj_class = safe_text(obj.get('class', 'object'))
                        conf = obj.get('confidence', 0.0)
                        label_text = f'{obj_class} {conf:.2f}'
                        
                        ax_img.text(
                            x1_adj, max(5, y1_adj - 5), label_text,
                            fontsize=9, color='white', fontweight='bold',
                            bbox=dict(boxstyle='round,pad=0.4',
                                    facecolor='#00FF00', alpha=0.9, edgecolor='white', linewidth=1),
                            zorder=11
                        )
            
            # 2. 绘制人脸检测框
            face_count = 0
            if id2faces:
                for face_id, faces in id2faces.items():
                    if not faces:
                        continue
                    for face in faces:
                        if not isinstance(face, dict):
                            continue
                        fid = int(face.get("frame_id", -10))
                        if abs(fid - frame_idx) > 3:
                            continue
                        
                        face_count += 1
                        
                        # 获取人脸框坐标 - 尝试多种键名
                        bbox = face.get('bbox') or face.get('box') or face.get('face_box')
                        if bbox and len(bbox) >= 4:
                            x1, y1, x2, y2 = bbox[:4]
                            
                            # 调整坐标到裁剪后的图片
                            x1_adj = max(0, x1 - crop_x)
                            y1_adj = max(0, y1 - crop_y)
                            x2_adj = min(img_w, x2 - crop_x)
                            y2_adj = min(img_h, y2 - crop_y)
                            
                            # 确保框在图片内且有效
                            if x2_adj > x1_adj and y2_adj > y1_adj and x1_adj < img_w and y1_adj < img_h:
                                # 绘制人脸框（红色，更粗）
                                rect = patches.Rectangle(
                                    (x1_adj, y1_adj), x2_adj - x1_adj, y2_adj - y1_adj,
                                    linewidth=3, edgecolor='#FF0000', facecolor='none',
                                    linestyle='-', alpha=0.95, zorder=10
                                )
                                ax_img.add_patch(rect)
                                
                                # 人脸ID标签
                                conf = face.get('confidence') or face.get('conf') or 0.0
                                label_text = f'Face-{str(face_id)[:4]} {conf:.2f}' if conf > 0 else f'Face-{str(face_id)[:4]}'
                                ax_img.text(
                                    x1_adj, max(5, y1_adj - 5), label_text,
                                    fontsize=9, color='white', fontweight='bold',
                                    bbox=dict(boxstyle='round,pad=0.4',
                                            facecolor='#FF0000', alpha=0.9, edgecolor='white', linewidth=1),
                                    zorder=11
                                )
            
            # 时间标签（图片内部上方）
            ax_img.text(0.5, 0.95, f'{time_sec:.1f}s',
                       transform=ax_img.transAxes, ha='center', va='top',
                       fontsize=10, fontweight='bold', color='white',
                       bbox=dict(boxstyle='round,pad=0.3', facecolor='black', alpha=0.7),
                       zorder=5)
            
            # 收集标注信息
            labels = []
            
            # 1. YOLO物体检测（使用实时检测结果）
            if detections:
                obj_labels = [safe_text(obj.get('class', '')) for obj in detections[:3]]
                obj_labels = [l for l in obj_labels if l]
                if obj_labels:
                    labels.append(f"Objects: {', '.join(obj_labels)}")
            
            # 2. 人脸检测（使用前面统计的face_count）
            if face_count > 0:
                labels.append(f"Faces: {face_count}")
            
            # 3. 场景/语义标签
            clip_id = get_clip_at_time(time_sec)
            if clip_id is not None:
                scene_labels = []
                for sem in semantic_nodes:
                    if int(sem.get("clip_id", -1)) == clip_id:
                        node_id = sem.get("node_id")
                        node = nodes.get(node_id)
                        if node:
                            contents = getattr(node, "metadata", {}).get("contents", []) or []
                            for content in contents:
                                label = safe_text(content)
                                if label and label not in scene_labels:
                                    scene_labels.append(label)
                                    if len(scene_labels) >= 2:
                                        break
                    if len(scene_labels) >= 2:
                        break
                if scene_labels:
                    labels.append(f"Scene: {', '.join(scene_labels)}")
            
            # 添加标注（图片内部下方）
            if labels:
                label_text = '\n'.join(labels[:3])
                ax_img.text(0.5, 0.05, label_text,
                           transform=ax_img.transAxes, ha='center', va='bottom',
                           fontsize=8, color='white', linespacing=1.3,
                           bbox=dict(boxstyle='round,pad=0.4', facecolor='black', alpha=0.7),
                           zorder=5)
            
            # 边框
            for spine in ax_img.spines.values():
                spine.set_edgecolor('#2E86AB')
                spine.set_linewidth(2.5)
        
        # 绘制当前行的时间轴
        ax_time = fig.add_subplot(gs[row_idx * 2 + 1, :])
        
        # 计算时间范围
        row_start_time = row_frames[0][1]
        row_end_time = row_frames[-1][1]
        time_span = row_end_time - row_start_time
        padding = max(time_span * 0.1, 1.0)
        
        ax_time.set_xlim(row_start_time - padding, row_end_time + padding)
        ax_time.set_ylim(0, 1)
        ax_time.set_yticks([])
        
        # 时间轴线
        ax_time.axhline(y=0.5, color='#2E86AB', linewidth=3, alpha=0.8)
        
        # 标记帧位置
        for frame_idx, time_sec, _ in row_frames:
            ax_time.plot(time_sec, 0.5, 'o', color='#E74C3C', markersize=12,
                        markeredgecolor='white', markeredgewidth=2.5, zorder=5)
            ax_time.text(time_sec, 0.15, f'{time_sec:.1f}s',
                        ha='center', va='top', fontsize=9, color='#2C3E50')
        
        # 刻度
        num_ticks = min(len(row_frames) + 1, 8)
        ticks = np.linspace(row_start_time, row_end_time, num_ticks)
        ax_time.set_xticks(ticks)
        ax_time.set_xticklabels([f'{t:.1f}' for t in ticks], fontsize=9)
        ax_time.tick_params(axis='x', which='both', length=6, width=1.5)
        
        ax_time.grid(True, alpha=0.3, linestyle='--', axis='x')
        ax_time.spines['top'].set_visible(False)
        ax_time.spines['right'].set_visible(False)
        ax_time.spines['left'].set_visible(False)
        ax_time.spines['bottom'].set_linewidth(2)
        
        # 行标签
        if row_idx == 0:
            ax_time.set_xlabel('Timeline (seconds)', fontsize=11, fontweight='bold')
    
    # 统计信息
    stats = (f'Total Frames: {total_frames} | Sampled: {len(valid_frames)} | '
             f'Duration: {duration:.1f}s | Semantic Nodes: {len(semantic_nodes)} | '
             f'Faces Detected: {len(id2faces)}')
    fig.text(0.5, 0.01, stats, ha='center', fontsize=10,
             color='#34495E', bbox=dict(boxstyle='round,pad=0.5', facecolor='#ECF0F1', alpha=0.9))
    
    # 保存
    plt.savefig(output_path, dpi=200, bbox_inches='tight', facecolor='white')
    display(Image(filename=output_path))
    print(f"✅ 时间轴可视化已保存: {output_path}")
    
    return output_path

# 🚀 执行绘图
if __name__ == "__main__":
    # 在 Jupyter Notebook 中使用:
    # from professional_timeline_viz import create_professional_timeline
    # timeline = create_professional_timeline(ctx, "professional_research_timeline.png")
    print("请在 Jupyter Notebook 中导入并使用此模块")
    print("示例代码：")
    print("from professional_timeline_viz import create_professional_timeline")
    print("timeline = create_professional_timeline(ctx, 'timeline.png')")