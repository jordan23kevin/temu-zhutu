---
name: Temu商品主图下载
description: 从Temu搜索结果页批量下载商品主图到本地，通过Edge CDP连接实现免验证
version: 1.3.0
author: Hermes Agent
trigger: 爸爸说"下载Temu主图" 或 "temu主图"
---

# Temu商品主图下载 v1.3

## 概述

通过Edge浏览器的Chrome DevTools Protocol (CDP) 连接，从Temu搜索结果页提取商品主图（kwcdn图片），**每次最多200张**，自动翻页，自动去重，**自动对比归档目录删除重复**，增量编号下载到本地。

**核心优势**：爸爸亲自操作Edge登录Temu（绕过反爬验证），我通过CDP连接提取数据，两者互不干扰。

## 架构

```
┌────────────────────────────────────────────────────┐
│                 Hermes Agent                        │
│                                                    │
│  launch_edge.py                                    │
│    ↓ 杀掉所有msedge                                │
│    ↓ 启动 Edge (--remote-debugging-port=9222)      │
│    ↓ 打开 Temu 首页                                │
│                                                    │
│  爸爸操作 (手动)                                    │
│    ↓ 登录 Temu                                     │
│    ↓ 搜索商品                                      │
│    ↓ 说 "好了"                                     │
│                                                    │
│  extract_temu_images.py v1.3                       │
│    ↓ connect_over_cdp("http://127.0.0.1:9222")     │
│    ↓ 定位 Temu 搜索结果页                           │
│    ↓ 检测分页 (当前页 / 总页数)                     │
│    ↓                                              │
│    ┌─ 遍历每一页 (累计≤200张) ─────────────┐       │
│    │  翻到第N页 → 滚动到底(懒加载)          │       │
│    │  → 提取 kwcdn 商品图 URL              │       │
│    │  → dedup 去重 → 累计达200张自动停止    │       │
│    └───────────────────────────────────────┘       │
│    ↓                                              │
│    下载 (增量编号)                                  │
│    ↓                                              │
│    ① 内部MD5去重整理                                │
│    ↓                                              │
│    跨页整体去重 → 增量编号下载 → 不覆盖旧文件       │
│                                              │
│  Edge 保持打开 → 爸爸检查结果                       │
│                                              │
│  自动去重整理 (organize_temu_images.py)          │
│    ↓ MD5检测重复                               │
│    ↓ 删除重复                                   │
│    ↓ 连续重编号                                 │
└────────────────────────────────────────────────────┘
```

## 文件结构

```
E:\Hermes\项目\Temu主图下载\
├── launch_edge.py            # 启动Edge（带CDP端口9222）
├── extract_temu_images.py    # 连接Edge → 翻页提取 → 增量下载 → 自动去重
├── organize_temu_images.py   # 独立去重整理工具（MD5检测+删重复+重编号）
├── SKILL.md                  # 本文档
└── .gitignore                # 排除图片文件
```

## 工作流程

### 标准流程（每次使用）

| 步骤 | 执行者 | 操作 |
|------|--------|------|
| ① | **Hermes** | 杀掉所有msedge → `launch_edge.py` 启动带调试端口的Edge → 打开Temu首页 |
| ② | **爸爸** | 在Edge中登录Temu |
| ③ | **爸爸** | 搜索商品、浏览筛选 |
| ④ | **爸爸** | 说 **「好了」** |
| ⑤ | **Hermes** | 运行 `extract_temu_images.py` → CDP连接 → **自动翻页累计200张** → 增量编号下载 |
| ⑥ | **Hermes** | **①内部MD5去重** → **②对比归档删重复** → 保持连续编号 |
| ⑦ | **Hermes** | Edge保持打开，供爸爸检查结果 |

### 调用方式

爸爸只需说触发词，Hermes自动执行①②，等爸爸说"好了"后自动执行⑤。

## 脚本说明

### launch_edge.py

- **功能**：杀掉占用9222端口的旧进程 → 启动Edge（带`--remote-debugging-port=9222`） → 打开Temu首页
- **运行方式**：`python launch_edge.py`（后台进程，while True常驻）
- **保持浏览器**：进程不退出，确保Edge不自动关闭
- **⚠️ 关键注意**：Windows下Edge自动合并进程，若有已有Edge实例，新实例的`--remote-debugging-port`会失效。**必须先杀所有msedge**再启动。

### extract_temu_images.py v1.2

- **功能**：通过CDP连接已有Edge → 自动定位Temu搜索结果页 → 检测分页 → **遍历每一页** → 滚动加载懒渲染图片 → 提取kwcdn商品图URL → 去重 → **增量编号**下载 → **自动调用organize去重整理**
- **运行方式**：`python extract_temu_images.py [保存目录]`
- **默认保存目录**：`D:\Semems\2印花\ai\`
- **可配置常量**（脚本顶部）：
  | 常量 | 默认值 | 说明 |
  |------|--------|------|
  | `CDP_URL` | `http://127.0.0.1:9222` | Edge远程调试地址 |
  | `DEFAULT_SAVE_DIR` | `D:\Semems\2印花\ai` | 默认保存目录 |
  | `MAX_IMAGES` | `200` | 每次最多下载张数，达到即停止翻页 |
  | `IMG_MIN_KB` | `5` | 下载后最小文件KB，过滤无效图 |
  | `PAGE_LOAD_WAIT` | `3` | 翻页后等待加载秒数 |
  | `SCROLL_BATCH_WAIT` | `0.5` | 每次滚动间隔(秒) |

#### organize_temu_images.py

- **功能**：独立去重整理工具。MD5检测重复图片 → 删除重复 → 连续重编号
- **运行方式**：`python organize_temu_images.py [目录]`（默认 `D:\Semems\2印花\ai`）
- **调用时机**：
  - 自动：`extract_temu_images.py` 下载完成后自动调用
  - 手动：单独运行，随时整理已有图片库
- **去重策略**：按文件MD5哈希值去重，保留每组编号最小的那张

### 提取逻辑（v1.2）

```javascript
// DOM级提取 - 直接querySelectorAll操作
document.querySelectorAll('img')
  .filter(img => {
    const src = img.currentSrc || img.src 
      || img.getAttribute('data-src')      // 懒加载图片
      || img.getAttribute('data-original') || '';
    return src.includes('kwcdn')            // Temu商品图CDN
      && src.includes('/product/')          // 只取商品图路径
      && !src.includes('material-put')      // 排除横幅素材
      && !src.includes('upload_commimg');   // 排除公共图片
  })
  .map(img => img.currentSrc || img.src || img.getAttribute('data-src'))
  .filter(去重);
```

#### 去重策略（三层）

| 层 | 位置 | 方式 |
|----|------|------|
| 1 | JS层 | `(v,i,a) => a.indexOf(v) === i` 去重完全相同的URL |
| 2 | Python层 | 按base URL（去掉`?`和`!`后的路径）去重 |
| 3 | **跨页** | 合并所有页的URL后整体去重（不同页可能推荐相同商品） |

#### 增量编号机制

```python
def get_start_number(save_dir):
    """扫描目录中已有temu_xxx文件，返回max编号+1"""
    max_n = 0
    for f in save_dir.iterdir():
        if f.name.startswith("temu_") and f.suffix in (".jpg",".png"):
            m = re.search(r"temu_(\d+)", f.name)
            if m: max_n = max(max_n, int(m.group(1)))
    return max_n + 1
```

**效果**：每次下载从已有最大编号+1开始，**永不覆盖**已有文件。

#### 自动翻页机制

```python
current_pg, total_pg = await get_pagination_info(page)
# 检测Temu底部页码（WYn3Fkad类名）
for pg in range(current_pg + 1, total_pg + 1):
    await go_to_page(page, pg)       # 点击页码
    await scroll_to_load_all(page)   # 滚动加载所有懒渲染图片
    urls = await extract_page_images(page)  # 提取
    all_urls.extend(urls)
```

## 版本历史

| 版本 | 日期 | 说明 |
|------|------|------|
| v0.1 | 2026-06-14 | Playwright Chromium headed（输出缓冲问题） |
| v0.2 | 2026-06-14 | Camoufox尝试（Temu反爬拦截） |
| v0.3 | 2026-06-14 | Camoufox CDP直连（Firefox内核不兼容） |
| v0.4 | 2026-06-14 | Edge Playwright launch（无法同时用日常Edge） |
| **v1.0** | **2026-06-14** | **Edge CDP方案定型**（杀Edge→启动调试端口→爸爸操作→CDP连接→单页提取） |
| **v1.1** | **2026-06-14** | **自动翻页+增量编号**（遍历所有页P1~P9→不覆盖旧文件→懒加载data-src提取） |
| **v1.2** | **2026-06-14** | **自动去重整理**（MD5检测→删重复→重编号→下载后自动调用） |
| **v1.3** | **2026-06-15** | **限200张+归档对比**（每次最多200张，自动对比归档删重复） |

### v1.3 相比 v1.2 的改进

| 问题 | v1.2 | v1.3 |
|------|------|------|
| 下载数量 | 全部页全下，445张（超时） | **限200张**，达到即停 |
| 归档去重 | 无 | 自动对比归档目录，重复删除 |

| 问题 | v1.1 | v1.2 |
|------|------|------|
| 跨批次重复 | 不同批次下载可能有重叠 | 下载后自动MD5去重+重编号 |
| 手动整理 | 需要手动删重复 | 新增`organize_temu_images.py`，可单独跑 |

| 问题 | v1.0 | v1.1 |
|------|------|------|
| 覆盖旧文件 | 每次从`temu_001`开始，覆盖之前的 | 增量编号，从最大编号+1开始 |
| 只提取当前页 | 只滚动当前页，拿到30+张 | 自动检测分页，遍历所有页，拿到128张 |
| 懒加载图片 | 只看currentSrc，可能漏懒加载图 | 同时检查data-src/data-original |
| 非商品图 | 只靠尺寸过滤 | 加/product/路径过滤+排除material-put/upload_commimg |

## 注意事项

### 已知问题与解决方案

| # | 问题 | 解决方案 |
|---|------|----------|
| 1 | **Edge合并进程**导致CDP端口失效 | 必须先 `Stop-Process msedge` 杀掉所有Edge再启动 |
| 2 | **输出缓冲** | 脚本内用`flush=True`，运行时加`python -u` |
| 3 | **浏览器不关闭** | 不调`context.close()`/`browser.close()`，保持Edge运行 |
| 4 | **超时**（128张下载约4-5分钟） | 设足够timeout(300s)，必要时分批下载 |
| 5 | **翻页点击可能不生效** | Temu分页用div.WYn3Fkad模拟点击，需等待页面加载 |
| 6 | **每页128张有重复** | 跨页整体去重，9页去重后约128张（每页内容相近） |

### 反爬策略

- 不启动headless → 用爸爸日常Edge，通过验证
- 不修改User-Agent → 用Edge原生指纹
- 不注入多余JS → 只用`page.evaluate()`执行一次提取
