"""
Temu图片去重整理工具 v2
功能：MD5检测重复图片 → 删除重复 → 连续重编号（日期_序号格式）
用法: python organize_temu_images.py [目录]

默认目录: D:\Semems\2印花\ai
"""

import hashlib, os, sys, re, datetime
from pathlib import Path
from collections import defaultdict

DEFAULT_DIR = r"D:\Semems\2印花\ai"

def today_prefix():
    return datetime.datetime.now().strftime("%y.%m.%d")

def organize(save_dir):
    """去重+重编号，只整理当天日期的图片"""
    save_dir = Path(save_dir)
    prefix = today_prefix()

    # 只匹配当天日期的图片
    files = sorted([
        f for f in os.listdir(save_dir)
        if f.startswith(prefix) and f.lower().endswith((".jpg", ".png", ".webp"))
    ])

    total_before = len(files)
    print(f"📊 扫描 {total_before} 张图片...", flush=True)

    # MD5去重（保留每组第一张）
    hash_map = {}
    keep, remove = [], []
    for f in files:
        md5 = hashlib.md5(open(Path(save_dir) / f, "rb").read()).hexdigest()
        if md5 in hash_map:
            remove.append(f)
        else:
            hash_map[md5] = f
            keep.append(f)

    if remove:
        for f in remove:
            (Path(save_dir) / f).unlink()
            print(f"  ✗ 删除重复: {f}", flush=True)
    else:
        print(f"✅ 无重复图片", flush=True)

    # 重编号（统一用今天日期前缀）
    keep.sort()
    renamed = 0
    for i, f in enumerate(keep, 1):
        ext = os.path.splitext(f)[1]
        new = f"{prefix}_{i:03d}{ext}"
        if f != new:
            os.rename(Path(save_dir) / f, Path(save_dir) / new)
            renamed += 1

    final_count = len(keep)
    print(f"\n✅ 整理完成！删除 {len(remove)} 张重复，重命名 {renamed} 张", flush=True)
    print(f"   原: {total_before}张 → 现: {final_count}张 (编号连续)", flush=True)
    return total_before, len(remove), final_count

def main():
    save_dir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DIR
    if not Path(save_dir).exists():
        print(f"❌ 目录不存在: {save_dir}", flush=True)
        return
    organize(save_dir)

if __name__ == "__main__":
    main()
