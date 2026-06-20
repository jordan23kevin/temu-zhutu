"""
视觉相似图片检测 v2 - 只对比印花边缘，忽略衣服颜色和模特
原理：用Canny边缘检测提取图案轮廓 → 对比边缘图的phash

用法: python dedup_visual.py [阈值]
默认阈值: 15（越小越严格）
"""

import shutil, sys
from pathlib import Path
from PIL import Image
import imagehash
import cv2
import numpy as np

AI_DIR = Path(r"D:\Semems\2印花\ai")
THRESHOLD = int(sys.argv[1]) if len(sys.argv) > 1 else 15

def get_print_hash(img_path):
    """提取图片的印花边缘特征，返回phash（用PIL读图，支持中文路径）"""
    # 用PIL读图（支持中文路径），转numpy给OpenCV
    try:
        pil_img = Image.open(str(img_path)).convert('RGB')
    except:
        return None
    img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    h, w = img.shape[:2]
    if h < 50 or w < 50:
        return None

    # 1. 只取中间60%区域（印花通常在衣服中央）
    cy, cx = h // 2, w // 2
    crop_h, crop_w = int(h * 0.6), int(w * 0.6)
    crop = img[cy - crop_h // 2 : cy + crop_h // 2, cx - crop_w // 2 : cx + crop_w // 2]

    # 2. 灰度 + 高斯模糊
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    # 3. 自适应阈值（提取图案，比Canny更稳定）
    thresh = cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY, 11, 2)

    # 4. 边缘图转PIL → phash
    edge_pil = Image.fromarray(thresh)
    return imagehash.phash(edge_pil)

def main():
    dup_dir = AI_DIR / '去重'
    if dup_dir.exists():
        import shutil as sh
        for f in dup_dir.iterdir():
            if f.is_dir(): sh.rmtree(f)
            else: f.unlink()
    dup_dir.mkdir(exist_ok=True)

    # 加载所有图片
    files = sorted([f for f in AI_DIR.iterdir() 
                    if f.suffix.lower() in ('.jpg','.jpeg','.png','.webp') 
                    and f.name.startswith(('26.','temu_'))])
    print(f'📸 加载 {len(files)} 张...', flush=True)

    # 计算印花边缘phash
    hashes = {}
    for f in files:
        h = get_print_hash(f)
        if h is not None:
            hashes[f.name] = h

    print(f'  计算完成', flush=True)

    # 分组
    names = list(hashes.keys())
    groups = []
    used = set()

    for i in range(len(names)):
        if names[i] in used: continue
        group = [names[i]]
        used.add(names[i])
        for j in range(i+1, len(names)):
            if names[j] in used: continue
            if hashes[names[i]] - hashes[names[j]] <= THRESHOLD:
                group.append(names[j])
                used.add(names[j])
        if len(group) > 1:
            groups.append(group)

    print(f'\n🔍 印花相似组 (阈值 ≤ {THRESHOLD}): {len(groups)} 组', flush=True)

    # 按组分目录输出
    total = 0
    for idx, g in enumerate(sorted(groups, key=lambda x: len(x), reverse=True), 1):
        g.sort()
        group_dir = dup_dir / f'组{idx:02d}_{len(g)}张'
        group_dir.mkdir()
        for fname in g:
            shutil.copy2(str(AI_DIR / fname), str(group_dir / fname))
            total += 1
        # 显示每组缩略信息
        names_short = [n[:15] for n in g[:3]]
        if len(g) > 3:
            names_short.append('...共%d张' % len(g))
        print('  组%02d: [%d张] %s' % (idx, len(g), '  '.join(names_short)), flush=True)

    if not groups:
        print('  ✅ 无视觉相似图片', flush=True)
    else:
        print(f'\n📁 全部复制到 {dup_dir}', flush=True)
        print(f'   {len(groups)} 组, {total} 张', flush=True)

if __name__ == "__main__":
    main()
