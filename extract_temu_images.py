"""
从已打开的Edge（CDP端口9222）提取Temu商品主图并下载
v1.4 - 自动翻页 + 增量编号 + 内部去重 + 归档对比 + 纯色/同印花检测

用法: python extract_temu_images.py [保存目录]

依赖: playwright, requests
前置条件: Edge已通过 launch_edge.py 启动（带--remote-debugging-port=9222）
          且已在Temu搜索页
"""

import asyncio, sys, requests, time, re, hashlib, datetime
from pathlib import Path
from playwright.async_api import async_playwright

# ===== 配置 =====
CDP_URL = "http://127.0.0.1:9222"
DEFAULT_SAVE_DIR = r"D:\Semems\2印花\ai"
MAX_IMAGES = 200           # 每次最多下载张数
IMG_MIN_KB = 5             # 下载后最小文件大小(KB)，过滤无效图
PAGE_LOAD_WAIT = 3         # 翻页后等待加载秒数
SCROLL_BATCH_WAIT = 0.5    # 每次滚动间隔

def today_prefix():
    """返回今天的日期前缀，如 26.06.15"""
    return datetime.datetime.now().strftime("%y.%m.%d")

def parse_filename(fname):
    """解析文件名，返回(序号)或None"""
    m = re.search(r"_(\d+)", fname)
    return int(m.group(1)) if m else None

def parse_args():
    save_dir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SAVE_DIR
    return Path(save_dir)

def get_start_number(save_dir):
    """获取当天已有文件最大编号，新文件从max+1开始"""
    save_dir.mkdir(parents=True, exist_ok=True)
    prefix = today_prefix()
    max_n = 0
    for f in save_dir.iterdir():
        if f.name.startswith(prefix) and f.suffix.lower() in (".jpg", ".png", ".webp"):
            n = parse_filename(f.name)
            if n and n > max_n:
                max_n = n
    return max_n + 1

async def find_temu_page(browser):
    """在所有context/page中找Temu搜索结果页"""
    for ctx in browser.contexts:
        for pg in ctx.pages:
            if "search_result" in pg.url and "temu.com" in pg.url:
                return pg
    for ctx in browser.contexts:
        for pg in ctx.pages:
            if "temu.com" in pg.url:
                return pg
    return None

async def scroll_to_load_all(page):
    """滚动到底部触发所有懒加载，等图片渲染"""
    print("  📜 滚动到底部加载所有商品...", flush=True)
    last_height = 0
    for _ in range(30):
        await page.evaluate("window.scrollBy(0, 1200)")
        await asyncio.sleep(SCROLL_BATCH_WAIT)
        new_height = await page.evaluate("document.body.scrollHeight")
        if new_height == last_height:
            break
        last_height = new_height
    await asyncio.sleep(2)
    await page.evaluate("window.scrollTo(0, 0)")
    await asyncio.sleep(1)

async def extract_page_images(page):
    """提取当前页的商品主图URL"""
    urls = await page.evaluate("""() => {
        return [...document.querySelectorAll('img')]
            .filter(img => {
                const src = img.currentSrc || img.src || img.getAttribute('data-src') || img.getAttribute('data-original') || '';
                return src.includes('kwcdn')
                    && src.includes('/product/')
                    && !src.includes('material-put')
                    && !src.includes('upload_commimg');
            })
            .map(img => img.currentSrc || img.src || img.getAttribute('data-src') || '')
            .filter((v, i, a) => a.indexOf(v) === i);
    }""")
    return urls

def dedup_urls(urls):
    """按base URL去重"""
    seen = set()
    unique = []
    for u in urls:
        base = u.split("?")[0].split("!")[0]
        if base not in seen:
            seen.add(base)
            unique.append(u)
    return unique

async def get_pagination_info(page):
    """检测Temu分页信息"""
    info = await page.evaluate("""() => {
        const pageEls = document.querySelectorAll('div.WYn3Fkad');
        const pages = [...pageEls].map(el => parseInt(el.textContent.trim())).filter(n => !isNaN(n));
        if (pages.length === 0) return {current: 1, total: 1};
        let current = 1;
        for (const el of pageEls) {
            if (el.classList.contains('_2niWyXrm')) {
                current = parseInt(el.textContent.trim()) || 1;
                break;
            }
        }
        return {current, total: Math.max(...pages)};
    }""")
    return info.get("current", 1), info.get("total", 1)

async def go_to_page(page, target_page):
    """翻到指定页码"""
    clicked = await page.evaluate(f"""target => {{
        const els = document.querySelectorAll('div.WYn3Fkad');
        for (const el of els) {{
            if (el.textContent.trim() === String(target)) {{
                el.click();
                return true;
            }}
        }}
        return false;
    }}""", target_page)
    return clicked

def download_images(all_urls, save_dir, start_num):
    """批量下载图片到目录（日期_序号）"""
    prefix = today_prefix()
    print(f"\n⬇️ 下载 {len(all_urls)} 张到 {save_dir} (从 {prefix}_{start_num:03d} 开始)...", flush=True)

    downloaded, failed = 0, 0
    for i, url in enumerate(all_urls):
        try:
            clean_url = url.split("?")[0].split("!")[0]
            headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.temu.com/"}
            resp = requests.get(clean_url, headers=headers, timeout=30)

            ct = resp.headers.get("content-type", "")
            if "jpeg" in ct or "jpg" in ct:
                ext = ".jpg"
            elif "png" in ct:
                ext = ".png"
            elif "webp" in ct:
                ext = ".webp"
            else:
                ext = ".jpg"

            seq = start_num + i
            fname = save_dir / f"{prefix}_{seq:03d}{ext}"
            with open(fname, "wb") as f:
                f.write(resp.content)

            kb = len(resp.content) / 1024
            if kb >= IMG_MIN_KB:
                print(f"  ✓ [{seq:03d}] {fname.name} ({kb:.0f}KB)", flush=True)
                downloaded += 1
            else:
                fname.unlink(missing_ok=True)
                print(f"  - [{seq:03d}] 跳过(仅{kb:.0f}KB)", flush=True)
                failed += 1
        except Exception as e:
            print(f"  ✗ [{seq:03d}] {str(e)[:60]}", flush=True)
            failed += 1

    return downloaded, failed

def dedup_with_archive(save_dir):
    """对比归档目录，删除ai中已存在的重复"""
    archive_dir = save_dir / "归档"
    if not archive_dir.exists():
        print("  📭 归档目录不存在，跳过", flush=True)
        return

    # 扫描归档MD5
    print("  📚 扫描归档目录...", flush=True)
    archive_hashes = set()
    total = 0
    for f in archive_dir.iterdir():
        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and f.is_file():
            archive_hashes.add(hashlib.md5(f.read_bytes()).hexdigest())
            total += 1
    print(f"     归档: {total} 张", flush=True)

    # 对比ai目录（匹配所有日期前缀的图片）
    prefix = today_prefix()
    ai_files = sorted([f for f in save_dir.iterdir()
                       if f.name.startswith(prefix) and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")])
    removed = 0
    for f in ai_files:
        md5 = hashlib.md5(f.read_bytes()).hexdigest()
        if md5 in archive_hashes:
            f.unlink()
            print(f"  ✗ 与归档重复 → 删除: {f.name}", flush=True)
            removed += 1

    if removed == 0:
        print("  ✅ 无重复", flush=True)
    else:
        print(f"  🗑️ 删除 {removed} 张", flush=True)

        # 重编号
        remaining = sorted([f for f in save_dir.iterdir()
                            if f.name.startswith(prefix) and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")])
        for i, f in enumerate(remaining, 1):
            ext = f.suffix
            new = f"{prefix}_{i:03d}{ext}"
            if f.name != new:
                f.rename(save_dir / new)
        print(f"     重编号完成，当前: {len(remaining)} 张", flush=True)

async def main():
    save_dir = parse_args()
    start_num = get_start_number(save_dir)
    all_urls = []
    total_pages_scanned = 0
    reached_limit = False

    async with async_playwright() as p:
        print(f"🔗 连接Edge (CDP: {CDP_URL})...", flush=True)
        try:
            browser = await p.chromium.connect_over_cdp(CDP_URL)
        except Exception as e:
            print(f"❌ 连接失败: {e}", flush=True)
            print("💡 请先运行 launch_edge.py 启动带调试端口的Edge", flush=True)
            return

        page = await find_temu_page(browser)
        if not page:
            print("❌ 没找到Temu页面！请先在Edge中打开Temu并搜索商品。", flush=True)
            return

        print(f"✅ 找到Temu页面: {page.url[:70]}...", flush=True)
        await page.bring_to_front()

        # 检测分页
        current_pg, total_pg = await get_pagination_info(page)
        print(f"📄 当前第 {current_pg} 页 / 共 {total_pg} 页", flush=True)

        # 翻页提取，直到满200张或翻完所有页
        for pg in range(current_pg, total_pg + 1):
            if pg > current_pg:
                print(f"📄 翻到第 {pg} 页...", flush=True)
                clicked = await go_to_page(page, pg)
                if not clicked:
                    print(f"  ⚠️ 翻页失败", flush=True)
                    break
                await asyncio.sleep(PAGE_LOAD_WAIT)

            # 滚动加载
            await scroll_to_load_all(page)

            # 提取
            print(f"📄 提取第 {pg} 页...", flush=True)
            urls = await extract_page_images(page)
            urls = dedup_urls(urls)
            print(f"   → 本页 {len(urls)} 张", flush=True)

            # 去重后追加
            before = len(all_urls)
            for u in urls:
                base = u.split("?")[0].split("!")[0]
                if base not in {x.split("?")[0].split("!")[0] for x in all_urls}:
                    all_urls.append(u)
            new_added = len(all_urls) - before
            print(f"   → 新增 {new_added} 张 (累计 {len(all_urls)})", flush=True)
            total_pages_scanned += 1

            # 达到200张就停
            if len(all_urls) >= MAX_IMAGES:
                all_urls = all_urls[:MAX_IMAGES]
                print(f"  ✅ 已达 {MAX_IMAGES} 张上限，停止翻页", flush=True)
                reached_limit = True
                break

        if not all_urls:
            print("⚠️ 未提取到任何商品图", flush=True)
            return

        print(f"\n📸 扫描 {total_pages_scanned} 页，共 {len(all_urls)} 张", flush=True)
        if reached_limit:
            print(f"   (已达上限 {MAX_IMAGES} 张，如需更多请再次搜索)", flush=True)

        # 下载
        dl, fail = download_images(all_urls, save_dir, start_num)

        end_num = start_num + len(all_urls) - 1
        prefix = today_prefix()
        print(f"\n{'=' * 50}", flush=True)
        print(f"  ✅ 下载完成！成功: {dl} 张 | 失败: {fail} 张", flush=True)
        print(f"     命名: {prefix}_{start_num:03d} ~ {prefix}_{end_num:03d}", flush=True)
        print(f"  📁 保存: {save_dir}", flush=True)
        print(f"{'=' * 50}", flush=True)

    # ===== 下载完成后整理 =====
    # 1. 内部去重
    print(f"\n🔍 内部去重整理...", flush=True)
    from organize_temu_images import organize
    organize(save_dir)

    # 2. 对比归档去重
    print(f"\n🔍 对比归档去重...", flush=True)
    dedup_with_archive(save_dir)

    # 3. 纯色检测+同印花去重
    print(f"\n🔍 ③ 纯色检测+同印花去重...", flush=True)
    import subprocess, pickle
    dedup_script = Path(__file__).parent / "dedup_v6.py"
    venv_python = r"E:\印花对比工具\venv\Scripts\python.exe"
    print(f"\n🔍 运行完整去重 (CLIP纯色+前后幅+同印花)...", flush=True)
    result = subprocess.run(
        [venv_python, str(dedup_script)],
        capture_output=True, text=True, timeout=600
    )
    # 输出关键信息
    for line in result.stdout.split("\n"):
        if any(k in line for k in ["纯色", "前后幅", "同印花", "✅", "🗑️", "✂", "移出", "删除"]):
            print(f"  {line}", flush=True)
    if result.stderr:
        for line in result.stderr.split("\n"):
            if "Warning" not in line and "warn" not in line.lower():
                print(f"  ⚠️ {line}"[:100], flush=True)

    print(f"\n✅ 全部完成！图片已整理好", flush=True)

if __name__ == "__main__":
    asyncio.run(main())
