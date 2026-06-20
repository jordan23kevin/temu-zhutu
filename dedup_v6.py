"""
印花去重 v6 - CLIP参考中心法
① 用已确认纯色图做CLIP embedding参考中心 → 检测纯色（直接删除）
② CLIP+FAISS+DBSCAN找同印花（每组保留1张）
本地运行，0 token消耗

用法: python dedup_v6.py [纯色阈值] [相似阈值]
  纯色阈值: 默认0.78 (越高越严)
  相似阈值: 默认0.85 (找真正同一张印花)
"""

import sys, shutil, pickle
from pathlib import Path
import numpy as np
import torch
import open_clip
import faiss
from PIL import Image
from sklearn.cluster import DBSCAN
from sklearn.cluster import KMeans

AI_DIR = Path(r"D:\Semems\2印花\ai")
PLAIN_TH = float(sys.argv[1]) if len(sys.argv) > 1 else 0.78
SIM_TH = float(sys.argv[2]) if len(sys.argv) > 2 else 0.85
FB_TH = 0.74

def center_crop(img):
    w, h = img.size
    size = min(w, h)
    cs = int(size * 0.6)
    l, t = (w - cs) // 2, (h - cs) // 2
    return img.crop((l, t, l + cs, t + cs))

def main():
    device = "cuda" if torch.cuda.is_available() else "cpu"

    print("🧠 加载CLIP模型...", flush=True)
    model, _, preprocess = open_clip.create_model_and_transforms(
        "ViT-B-32", pretrained="laion400m_e32"
    )
    model.to(device).eval()

    files = sorted([f for f in AI_DIR.iterdir() 
                    if f.suffix.lower() in ('.jpg','.jpeg','.png','.webp') 
                    and f.name.startswith(('26.','temu_'))])
    if not files:
        print("📭 无图片", flush=True)
        return
    print(f"📸 加载 {len(files)} 张...", flush=True)

    # 生成所有embedding
    print("🔢 生成CLIP特征向量...", flush=True)
    embeddings, valid_names = {}, []
    batch_size = 32
    for i in range(0, len(files), batch_size):
        batch = files[i:i+batch_size]
        imgs, names = [], []
        for f in batch:
            try:
                img = Image.open(f).convert("RGB")
                imgs.append(preprocess(center_crop(img)))
                names.append(f.name)
            except:
                pass
        if not imgs:
            continue
        with torch.no_grad():
            t = torch.stack(imgs).to(device)
            feats = model.encode_image(t)
            feats = feats / feats.norm(dim=-1, keepdim=True)
            for name, feat in zip(names, feats.cpu().numpy()):
                embeddings[name] = feat
                valid_names.append(name)

    # ---------- ① 从错题本加载参考 + 纯色检测 ----------
    print(f"\n🔍 ① 从错题本加载参考 + 纯色检测 (≥{PLAIN_TH})...", flush=True)

    ct_plain_dir = AI_DIR / "错题本" / "纯色"
    centroid = None
    if ct_plain_dir.exists():
        ref_files = sorted([f for f in ct_plain_dir.iterdir() 
                            if f.suffix.lower() in ('.jpg','.jpeg','.png')])
        if ref_files:
            ref_embs = []
            for f in ref_files:
                try:
                    img = preprocess(Image.open(f).convert("RGB")).unsqueeze(0)
                    with torch.no_grad():
                        feat = model.encode_image(img)
                        feat = feat / feat.norm()
                    ref_embs.append(feat.cpu().numpy().flatten())
                except:
                    pass
            if ref_embs:
                centroid = np.mean(ref_embs, axis=0)
                centroid = centroid / np.linalg.norm(centroid)
                print(f"  错题本纯色参考: {len(ref_embs)} 张 ✅", flush=True)
        else:
            print(f"  错题本纯色目录为空", flush=True)

    if centroid is None:
        print("  ⚠️ 无纯色参考，跳过纯色检测", flush=True)
        print_files = valid_names
    else:
        plain_files, print_files = [], []
        for name, emb in embeddings.items():
            if emb @ centroid >= PLAIN_TH:
                plain_files.append(name)
            else:
                print_files.append(name)
        print(f"  纯色无印花: {len(plain_files)} 张", flush=True)
        print(f"  有印花: {len(print_files)} 张", flush=True)
        if plain_files:
            ct_dir = AI_DIR / "错题本" / "纯色"
            ct_dir.mkdir(parents=True, exist_ok=True)
            for fname in sorted(plain_files):
                shutil.move(str(AI_DIR / fname), str(ct_dir / fname))
            print(f"  ✂ 移出 {len(plain_files)} 张纯色到 错题本/纯色/", flush=True)

    if len(print_files) < 2:
        print("\n✅ 有印花图少于2张", flush=True)
        return

    # ---------- ② CLIP找同印花 ----------
    print(f"\n🔍 ② CLIP寻找同印花 (≥{SIM_TH})...", flush=True)
    
    print_embs = np.array([embeddings[n] for n in print_files])
    
    eps = 1 - SIM_TH
    clustering = DBSCAN(eps=eps, min_samples=2, metric="cosine")
    labels = clustering.fit_predict(print_embs)

    groups = {}
    for name, label in zip(print_files, labels):
        if label == -1: continue
        groups.setdefault(label, []).append(name)

    if not groups:
        print("  ✅ 无双胞胎印花", flush=True)
    else:
        total = 0
        for idx, (label, members) in enumerate(sorted(groups.items()), 1):
            members.sort()
            keep = members[0]
            deleted = 0
            for fname in members[1:]:
                (AI_DIR / fname).unlink()
                deleted += 1
            print(f"  组{idx}: [{len(members)}张] 保留{keep}  删除{deleted}张", flush=True)
            total += deleted
        print(f"  🗑️ 共删除 {total} 张同印花重复", flush=True)

    print(f"\n✅ 纯色已删除，同印花已去重", flush=True)

    # ---------- ③ 前后幅检测 ----------
    print(f"\n🔍 ③ 前后幅检测...", flush=True)
    fb_dir = AI_DIR / "前后幅"
    fb_centroid = None
    if fb_dir.exists():
        fb_refs = sorted([f for f in fb_dir.iterdir() 
                          if f.is_file() and f.suffix.lower() in ('.jpg','.jpeg','.png')])
        if fb_refs:
            fb_embs = []
            for f in fb_refs:
                try:
                    img = preprocess(Image.open(f).convert("RGB")).unsqueeze(0)
                    with torch.no_grad():
                        feat = model.encode_image(img)
                        feat = feat / feat.norm()
                    fb_embs.append(feat.cpu().numpy().flatten())
                except:
                    pass
            if fb_embs:
                fb_centroid = np.mean(fb_embs, axis=0)
                fb_centroid = fb_centroid / np.linalg.norm(fb_centroid)
                print(f"  前后幅参考: {len(fb_embs)} 张 ✅", flush=True)
        else:
            print(f"  前后幅目录为空", flush=True)
    else:
        print(f"  前后幅目录不存在", flush=True)

    if fb_centroid is not None:
        # 检测还在ai里的有印花图
        fb_found = []
        for name in print_files:
            emb = embeddings.get(name)
            if emb is not None and emb @ fb_centroid >= FB_TH:
                fb_found.append(name)
        
        if fb_found:
            fb_dir_out = AI_DIR / "前后幅"
            fb_dir_out.mkdir(exist_ok=True)
            for fname in fb_found:
                shutil.move(str(AI_DIR / fname), str(fb_dir_out / fname))
            print(f"  ✂ 移出 {len(fb_found)} 张前后幅图到 前后幅/ 目录", flush=True)
            for n in fb_found:
                print(f"    - {n}", flush=True)
        else:
            print(f"  ✅ 未检测到前后幅图", flush=True)
    else:
        print(f"  ⚠️ 无前后幅参考，跳过", flush=True)

    print(f"\n✅ 全部完成！", flush=True)

if __name__ == "__main__":
    main()
