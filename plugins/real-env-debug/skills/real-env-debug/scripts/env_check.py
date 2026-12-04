#!/usr/bin/env python3
"""Real-environment check for a Windows desktop AI agent.

First question: do GUI / vision / mouse results from THIS process reflect the user's
real screen? (Codex's Windows sandbox can run commands on a hidden private desktop.)
Then: DPI scaling, mouse, screenshot, GPU + PyTorch kernels, VRAM, local model server.

Run from the project root:
    python devtools/env_check.py [--window "Notepad"] [--save-screenshot]

Statuses:
    PASS / WARN / INFO / SKIP
    FAIL     a real problem in this environment
    BLOCKED  this environment can't verify it (sandbox) - not a code bug
    ERROR    the check itself crashed
Exit code: 1 if any FAIL or ERROR, else 2 if any BLOCKED, else 0. Report: logs/env_check.json
"""
import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RESULTS = []
SERVERS = [("Ollama", "http://127.0.0.1:11434/api/tags"),
           ("LM Studio", "http://127.0.0.1:1234/v1/models"),
           ("llama.cpp server", "http://127.0.0.1:8080/health"),
           ("KoboldCpp", "http://127.0.0.1:5001/api/v1/model")]


def rec(status, check, detail="", **data):
    RESULTS.append({"status": status, "check": check, "detail": detail, **data})
    print(f"[{status}] {check}: {detail}")


def run(cmd, timeout=15):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        return (p.stdout + p.stderr).strip()
    except Exception as e:  # tool missing, timed out, or blocked by the sandbox
        return f"<{type(e).__name__}: {e}>"


def safe(name, fn, *args):
    try:
        return fn(*args)
    except Exception as e:
        rec("ERROR", name, f"check crashed: {type(e).__name__}: {e}")


def check_python():
    venv = "yes" if sys.prefix != sys.base_prefix else "no"
    rec("INFO", "python", f"{sys.version.split()[0]} at {sys.executable} (venv: {venv})")
    hints = [k if len(v) > 12 else f"{k}={v}" for k, v in sorted(os.environ.items())  # long values may be secrets
             if "CODEX" in k.upper() or "SANDBOX" in k.upper()]
    if hints:
        rec("INFO", "sandbox env vars", ", ".join(hints))


def windows_checks(args):
    """Desktop, DPI, mouse and window checks. Returns True if this process is on the user's screen."""
    import ctypes
    from ctypes import wintypes as W

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    dwm = ctypes.WinDLL("dwmapi")
    H, P = W.HANDLE, ctypes.POINTER
    ENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    for fn, argtypes, restype in [
        (k32.GetCurrentThreadId, [], W.DWORD),
        (u32.GetProcessWindowStation, [], H),
        (u32.GetThreadDesktop, [W.DWORD], H),
        (u32.OpenInputDesktop, [W.DWORD, W.BOOL, W.DWORD], H),
        (u32.CloseDesktop, [H], W.BOOL),
        (u32.GetUserObjectInformationW, [H, ctypes.c_int, ctypes.c_void_p, W.DWORD, P(W.DWORD)], W.BOOL),
        (u32.FindWindowW, [W.LPCWSTR, W.LPCWSTR], W.HWND),
        (u32.GetDC, [W.HWND], W.HDC),
        (u32.ReleaseDC, [W.HWND, W.HDC], ctypes.c_int),
        (gdi.GetDeviceCaps, [W.HDC, ctypes.c_int], ctypes.c_int),
        (u32.GetCursorPos, [P(W.POINT)], W.BOOL),
        (u32.SetCursorPos, [ctypes.c_int, ctypes.c_int], W.BOOL),
        (u32.EnumWindows, [ENUMPROC, W.LPARAM], W.BOOL),
        (u32.GetWindowTextLengthW, [W.HWND], ctypes.c_int),
        (u32.GetWindowTextW, [W.HWND, W.LPWSTR, ctypes.c_int], ctypes.c_int),
        (u32.IsWindowVisible, [W.HWND], W.BOOL),
        (u32.IsIconic, [W.HWND], W.BOOL),
        (u32.GetWindowRect, [W.HWND, P(W.RECT)], W.BOOL),
        (dwm.DwmGetWindowAttribute, [W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD], ctypes.c_long),
    ]:
        fn.argtypes, fn.restype = argtypes, restype

    def name_of(handle):
        buf, need = ctypes.create_unicode_buffer(256), W.DWORD()
        ok = handle and u32.GetUserObjectInformationW(handle, 2, buf, ctypes.sizeof(buf), ctypes.byref(need))  # 2 = UOI_NAME
        return buf.value if ok else None

    # --- Is this process on the desktop the user is looking at?
    station = name_of(u32.GetProcessWindowStation())
    mine = name_of(u32.GetThreadDesktop(k32.GetCurrentThreadId()))
    h_input = u32.OpenInputDesktop(0, False, 0x0001)  # DESKTOP_READOBJECTS; can fail inside a restricted sandbox
    screen = name_of(h_input)
    if h_input:
        u32.CloseDesktop(h_input)
    taskbar = bool(u32.FindWindowW("Shell_TrayWnd", None))
    if station != "WinSta0":
        real = False
    elif screen:
        real = mine == screen
    else:
        real = mine == "Default" and taskbar
    detail = f"window station={station}, this process={mine}, user's screen={screen or 'unreadable'}, taskbar visible={taskbar}"
    if real:
        rec("PASS", "interactive desktop", detail + " -> GUI/vision/mouse results here are real")
    else:
        rec("BLOCKED", "interactive desktop", detail + " -> windows opened from here are INVISIBLE to the user, and "
            "screenshot/mouse/window checks here don't reflect the real screen. Test GUI from a normal terminal.")

    def dpi():
        hdc = u32.GetDC(None)
        lw, lh = gdi.GetDeviceCaps(hdc, 8), gdi.GetDeviceCaps(hdc, 10)     # HORZRES/VERTRES: what this process sees
        pw, ph = gdi.GetDeviceCaps(hdc, 118), gdi.GetDeviceCaps(hdc, 117)  # DESKTOPHORZRES/VERTRES: physical pixels
        u32.ReleaseDC(None, hdc)
        try:
            u32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            u32.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            aware = {0: "unaware", 1: "system-aware", 2: "per-monitor-aware"}.get(
                u32.GetAwarenessFromDpiAwarenessContext(u32.GetThreadDpiAwarenessContext()), "unknown")
        except AttributeError:  # Windows older than 10 version 1607
            aware = "unknown"
        scale = round(100 * pw / lw) if lw else 100
        detail = f"primary screen {pw}x{ph} physical, {lw}x{lh} as this process sees it ({scale}%), DPI awareness: {aware}"
        if scale != 100:
            rec("WARN", "DPI scaling", detail + ". Screenshot pixels and mouse pixels can disagree by this factor, so "
                "clicks land off-target. Compare the app's DPI awareness and the coordinate space used "
                "for capture and input.")
        else:
            rec("PASS", "DPI scaling", detail)

    def mouse():
        pt, after = W.POINT(), W.POINT()
        if not u32.GetCursorPos(ctypes.byref(pt)):
            return rec("FAIL" if real else "BLOCKED", "mouse control",
                       f"can't read the cursor (winerror {ctypes.get_last_error()})")
        x, y = pt.x, pt.y
        moved = u32.SetCursorPos(x - 5 if x > 10 else x + 5, y - 5 if y > 10 else y + 5)
        err = ctypes.get_last_error()
        u32.GetCursorPos(ctypes.byref(after))
        u32.SetCursorPos(x, y)  # put it back
        if moved and (after.x, after.y) != (x, y):
            rec("PASS", "mouse control", "cursor moved 5 px and back")
        else:
            rec("FAIL" if real else "BLOCKED", "mouse control", f"cursor didn't move (SetCursorPos ok={bool(moved)}, "
                f"winerror {err}). A full-screen game can also lock the cursor.")

    def window():
        found = []

        def collect(hwnd, _):
            n = u32.GetWindowTextLengthW(hwnd)
            if n and u32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(n + 1)
                u32.GetWindowTextW(hwnd, buf, n + 1)
                if args.window.lower() in buf.value.lower():
                    r, cloaked = W.RECT(), W.DWORD()
                    u32.GetWindowRect(hwnd, ctypes.byref(r))
                    dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))  # 14 = DWMWA_CLOAKED
                    found.append({"title": buf.value, "rect": [r.left, r.top, r.right, r.bottom],
                                  "minimized": bool(u32.IsIconic(hwnd)), "cloaked": bool(cloaked.value)})
            return True

        u32.EnumWindows(ENUMPROC(collect), 0)  # only sees windows on this process's desktop
        titles = "; ".join(repr(w["title"]) + (" (minimized)" if w["minimized"] else "")
                           + (" (cloaked: on another virtual desktop or suspended)" if w["cloaked"] else "") for w in found)
        if real and any(not w["cloaked"] for w in found):
            rec("PASS", "window", f"visible: {titles}", windows=found)
        elif real and found:
            rec("WARN", "window", f"exists but the user can't see it: {titles}", windows=found)
        elif found:
            rec("BLOCKED", "window", f"found only on this hidden desktop, so the user can't see it: {titles}", windows=found)
        else:
            rec("FAIL" if real else "BLOCKED", "window", f"no visible window with {args.window!r} in its title on this desktop")

    safe("DPI scaling", dpi)
    safe("mouse control", mouse)
    if args.window:
        safe("window", window)
    return real


def check_screen(args, logs):
    shot = logs / "env_check_screen.png"
    try:
        import mss
        import mss.tools
        with mss.mss() as s:
            g = s.grab(s.monitors[1])
            size, data, lib = tuple(g.size), g.rgb, "mss"
            if args.save_screenshot:
                mss.tools.to_png(data, g.size, output=str(shot))
    except ImportError:
        try:
            from PIL import ImageGrab
        except ImportError:
            return rec("SKIP", "screen capture", "pip install mss (or pillow) to test it")
        img = ImageGrab.grab().convert("RGB")
        size, data, lib = img.size, img.tobytes(), "pillow"
        if args.save_screenshot:
            img.save(shot)
    sample = data[::4099] or b"\0"
    blank = max(sample) - min(sample) < 12  # one flat colour = locked, asleep or hidden screen
    detail = f"{lib} captured {size[0]}x{size[1]}" + (f", saved {shot}" if args.save_screenshot else "")
    if blank:
        rec("WARN", "screen capture", detail + " but the image is one flat colour: screen locked, asleep, or capture blocked?")
    else:
        rec("PASS", "screen capture", detail)


def check_gpu():
    smi = shutil.which("nvidia-smi")
    if not smi:
        rec("SKIP", "GPU memory", "nvidia-smi not found (no NVIDIA driver on PATH)")
    else:
        out = run([smi, "--query-gpu=name,driver_version,memory.used,memory.total", "--format=csv,noheader,nounits"])
        try:
            name, driver, used, total = [s.strip() for s in out.splitlines()[0].split(",")]
            pct = 100 * int(used) // int(total)
        except (ValueError, IndexError, ZeroDivisionError):
            rec("WARN", "GPU memory", f"couldn't read nvidia-smi: {out[:300]}")
        else:
            detail = f"{name}, driver {driver}, VRAM {used}/{total} MiB used ({pct}%)"
            if pct >= 85:
                rec("WARN", "GPU memory", detail + " - nearly full: a vision model loaded now may fall back to CPU "
                    "or run out of memory")
            else:
                rec("PASS", "GPU memory", detail)

    if importlib.util.find_spec("torch") is None:
        return rec("SKIP", "torch", "not installed in this Python")
    try:
        import torch
    except Exception as e:  # e.g. a DLL load error from a broken install
        return rec("FAIL", "torch", f"installed but won't import: {type(e).__name__}: {e}")
    ver = f"torch {torch.__version__} (CUDA build {torch.version.cuda})"
    if not torch.cuda.is_available():
        hint = ". This PyTorch build has no CUDA runtime." if smi and torch.version.cuda is None else ""
        return rec("WARN" if smi else "INFO", "torch CUDA", f"{ver}: CUDA unavailable in this process{hint}")
    cap = torch.cuda.get_device_capability(0)
    gpu = f"{torch.cuda.get_device_name(0)} (sm_{cap[0]}{cap[1]})"
    try:
        if torch.ones(4, device="cuda").mul(2).sum().item() != 8:
            raise RuntimeError("wrong result")
        rec("PASS", "torch CUDA kernel test", f"{ver} runs on {gpu}")
    except Exception as e:
        rec("FAIL", "torch CUDA kernel test", f"{ver} on {gpu}: {type(e).__name__}: {e}. "
            "Check the driver and the architectures supported by this PyTorch build.",
            arch_list=torch.cuda.get_arch_list())


def check_model_server():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost must bypass any proxy
    up = []
    for name, url in SERVERS:
        try:
            with opener.open(url, timeout=2) as r:
                up.append(f"{name} (HTTP {r.status})")
        except urllib.error.HTTPError as e:  # something answered, just not with 200
            up.append(f"{name} (HTTP {e.code})")
        except Exception:
            pass
    procs = run(["tasklist", "/FO", "CSV", "/NH"] if os.name == "nt" else ["ps", "-A"]).lower()
    running = [n for n in ("ollama", "lm studio", "llama-server", "koboldcpp") if n in procs]
    if up:
        rec("PASS", "local model server", "answering: " + ", ".join(up))
    elif running:
        rec("BLOCKED", "local model server", f"{', '.join(running)} is running but nothing answers on localhost from "
            "here: this sandbox probably blocks network/localhost. Test model calls from a normal terminal.")
    else:
        rec("WARN", "local model server", "nothing answers on Ollama :11434, LM Studio :1234, llama.cpp :8080 or "
            "KoboldCpp :5001. Fine if the agent loads the model in-process (llama-cpp-python, transformers); "
            "otherwise start the server.")
    if shutil.which("ollama"):
        rec("INFO", "ollama ps", run(["ollama", "ps"])[:500].replace("\n", " | "))


def main():
    ap = argparse.ArgumentParser(description="Real-environment check for a Windows desktop AI agent.")
    ap.add_argument("--window", help="check that a visible window with this text in its title exists")
    ap.add_argument("--save-screenshot", action="store_true",
                    help="save logs/env_check_screen.png (off by default: it is your real screen)")
    ap.add_argument("--logs", default="logs", help="folder for the report (default: logs)")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # window titles may not fit the console code page
    logs = Path(args.logs)
    logs.mkdir(parents=True, exist_ok=True)
    print(f"env_check {time.strftime('%Y-%m-%d %H:%M:%S')} on {platform.platform()}\n")

    check_python()
    real = None
    if os.name == "nt":
        real = safe("interactive desktop", windows_checks, args)
        if real is False:
            rec("BLOCKED", "screen capture", "skipped: this process can't see the user's screen")
        else:
            safe("screen capture", check_screen, args, logs)
    else:
        rec("SKIP", "desktop / DPI / mouse / screen", "not Windows")
    safe("GPU", check_gpu)
    safe("local model server", check_model_server)

    verdict = {True: "YES", False: "NO - run GUI/vision/mouse tests in a normal terminal, not here"}.get(real, "UNKNOWN")
    print(f"\n=== VERDICT ===\nGUI / vision / mouse results from this process are real: {verdict}")
    statuses = {r["status"] for r in RESULTS}
    code = 1 if statuses & {"FAIL", "ERROR"} else 2 if "BLOCKED" in statuses else 0
    report = logs / "env_check.json"
    report.write_text(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "platform": platform.platform(),
                                  "real_desktop": real, "exit_code": code, "results": RESULTS},
                                 indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Report: {report} (exit code {code})")
    return code


if __name__ == "__main__":
    sys.exit(main())
