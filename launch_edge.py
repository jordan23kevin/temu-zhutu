"""
启动Edge（带远程调试端口9222），打开Temu首页
用法: python launch_edge.py
流程：启动 → 爸爸登录搜索 → 爸爸说"好了" → 运行 extract_temu_images.py
"""

import subprocess, time, json, urllib.request, sys, os

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9222

def main():
    # 杀掉占用端口的旧进程
    os.system(
        f'powershell -Command "Get-Process -Id '
        f'(Get-NetTCPConnection -LocalPort {PORT} -ErrorAction SilentlyContinue).OwningProcess '
        f'-ErrorAction SilentlyContinue | Stop-Process -Force" 2>$null'
    )
    time.sleep(2)

    # 启动Edge
    proc = subprocess.Popen(
        [EDGE, f"--remote-debugging-port={PORT}", "--no-first-run",
         "--no-default-browser-check", "--start-maximized",
         "https://www.temu.com/"],
    )
    print(f"Edge已启动 (PID: {proc.pid})", flush=True)

    # 等待CDP就绪
    for i in range(30):
        try:
            resp = urllib.request.urlopen(
                f"http://127.0.0.1:{PORT}/json/version", timeout=3
            )
            info = json.loads(resp.read())
            print(f"✅ CDP端口{PORT}就绪: {info.get('Browser', '')}", flush=True)
            print("=" * 50, flush=True)
            print("步骤：", flush=True)
            print("  1) 登录Temu", flush=True)
            print("  2) 搜索商品", flush=True)
            print("  3) 说【好了】→ 我运行 extract_temu_images.py", flush=True)
            print("=" * 50, flush=True)
            break
        except Exception:
            if i % 5 == 0:
                print(f"  等待Edge启动... ({i+1}s)", flush=True)
            time.sleep(1)
    else:
        print("❌ Edge启动超时", flush=True)
        sys.exit(1)

    # 保持运行，让Edge不关闭
    try:
        while True:
            time.sleep(10)
            if proc.poll() is not None:
                print("⚠️ Edge进程已退出", flush=True)
                break
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
