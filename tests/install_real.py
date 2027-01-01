"""Run an offline end-to-end check against a built EXE under two fresh C: directories."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import socket
import sqlite3
import stat
import subprocess
import tempfile
import time
from urllib import request, error, parse


REPORT = Path(__file__).resolve().parent / "evidence" / "安装实测.md"
MEDIA = Path(__file__).resolve().parent / "media"


def check(ok, reason="验证结果不符合预期"):
    if not ok:
        raise AssertionError(reason)


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def image_path(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    h = kernel.OpenProcess(0x1000, False, pid)
    check(h, "无法读取测试进程路径")
    try:
        buf = ctypes.create_unicode_buffer(32768)
        count = wintypes.DWORD(len(buf))
        check(kernel.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(count)), "无法验证服务进程")
        return Path(buf.value).resolve(strict=True)
    finally:
        kernel.CloseHandle(h)


def unlocked(action):
    """刚运行过的 exe 可能还被杀毒软件占着，删不掉就等一下再试，最多 15 秒。"""
    for i in range(30):
        try:
            return action()
        except PermissionError:
            if i == 29:
                raise
            time.sleep(0.5)


def clean(path, parent, prefix):
    if not path.exists():
        return
    check(path.is_dir() and path.name.startswith(prefix) and path.parent == parent and path.resolve() == path,
          "检测到非本次测试的目录，已停止清理")
    for p in [path, *path.rglob("*")]:
        check(not (p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT),
              "临时目录中含重解析点，已停止清理")
    unlocked(lambda: shutil.rmtree(path))


def verify_db(p, marker):
    conn = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)
    try:
        check(conn.execute("pragma quick_check").fetchone()[0] == "ok")
        row = conn.execute("select body from state where id='restoretest'").fetchone()
        check(row and json.loads(row[0]) == marker)
    finally:
        conn.close()


def corrupt_copy(src: Path, dst: Path):
    # Touch one byte of compressed data only, leaving the launcher and PE headers intact.
    shutil.copyfile(src, dst)
    with dst.open("r+b") as f:
        block = f.read(4 * 1024 * 1024)
        start = block.find(b"PK\x03\x04")
        check(start > 0, "未找到安装包内的数据压缩段")
        entry = start + 30 + int.from_bytes(block[start + 26:start + 28], "little")
        entry += int.from_bytes(block[start + 28:start + 30], "little")
        check(block[start + 8:start + 10] == b"\x08\x00" and start + 30 < entry < len(block)
              and int.from_bytes(block[start + 18:start + 22], "little") > 0,
              "无法确认内嵌压缩包位置")
        f.seek(entry)
        f.write(bytes([block[entry] ^ 1]))


class LocalSession:
    def __init__(self, instance):
        self.origin = f"http://127.0.0.1:{instance['port']}"
        self.opener = request.build_opener(request.ProxyHandler({}),
                                           request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.denied("/api/catalog")
        ticket = self.api("/api/ticket", {}, {"X-Local": instance["secret"]})["url"]
        check(ticket.startswith(self.origin + "/boot/"))
        with self.opener.open(ticket, timeout=10) as r:
            check(r.status == 200 and r.geturl() == self.origin + "/" and b"INK" in r.read())
        self.denied(ticket[len(self.origin):])

    def denied(self, path):
        try:
            with self.opener.open(self.origin + path, timeout=10):
                raise AssertionError("请求未按预期被拒绝")
        except error.HTTPError as e:
            with e:
                check(e.code == 403)

    def api(self, path, data=None, extra=None):
        headers = {"X-Studio": "INK", "Origin": self.origin, "Content-Type": "application/json"}
        headers.update(extra or {})
        body = None if data is None else json.dumps(data).encode("utf-8")
        with self.opener.open(request.Request(self.origin + path, body, headers), timeout=25) as r:
            check(r.status == 200)
            return json.load(r)

    def media(self, file):
        query = parse.urlencode({"path": str(file)})
        headers = {"Range": "bytes=0-127"}
        with self.opener.open(request.Request(self.origin + "/media?" + query, headers=headers), timeout=10) as r:
            check(r.status == 206 and r.headers["Content-Range"] == f"bytes 0-127/{file.stat().st_size}")
            with file.open("rb") as f:
                check(r.read() == f.read(128))
        return self.api("/api/probe?" + query)


def run_case(setup):
    check(os.name == "nt")
    setup = setup.resolve(strict=True)
    check(setup.suffix.lower() == ".exe" and setup.is_file())
    checksum = digest(setup)
    parent = Path(tempfile.gettempdir()).resolve(strict=True)
    check(parent.drive.upper() == "C:", "测试需要 C 盘临时目录")
    check(shutil.disk_usage(parent).free > 1_300_000_000)
    prefix = "INK-test-" + secrets.token_hex(4) + "-"
    root = Path(tempfile.mkdtemp(dir=parent, prefix=prefix + "程序 "))
    work = Path(tempfile.mkdtemp(dir=parent, prefix=prefix + "工作 "))
    moved = None
    # 资料默认放在安装位置的「资料」文件夹。
    home = root / "资料"
    profile = home / "Profiles/default"
    db = profile / "studio.sqlite3"
    running = profile / "running.json"
    manager = root / "INKing Studio.exe"
    exe = work / "package.exe"
    marker = {"note": "重装核验", "value": secrets.token_hex(16)}
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"WINDIR", "SYSTEMROOT", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
                            "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "PATHEXT", "COMSPEC",
                            "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA"}}
    env.update({"INK_INSTALL": str(root), "TEMP": str(work), "TMP": str(work),
                "PATH": str(Path(os.environ["WINDIR"]) / "System32")})
    report = ["# INKing Studio · 本机安装与恢复", "",
              f"测试时间为 {datetime.now():%Y-%m-%d %H:%M:%S}，系统版本 {platform.version()}，{platform.machine()}。",
              f"安装包为 {setup.name}，共 {setup.stat().st_size:,} 字节。", "",
              f"SHA-256 为 `{checksum}`。未验证发布者签名。", "",
              "将安装包复制到 C 盘随机中文空格目录，装到另一个随机目录，资料用安装位置里的「资料」文件夹。"
              "受测进程 PATH 仅含 Windows System32，未提供外置 Python 或媒体工具路径。"
              "测试使用本机 Python 驱动安装器、发起回环 HTTP 请求和检查 SQLite。", "",
              "本项未新建 Windows 用户或虚拟机，未移除宿主 E 盘、浏览器或 Python。"
              "使用隔离静默开关，未测试实际桌面、开始菜单、系统弹窗或真实浏览器绘制效果。", "",
              "## 检查结果", ""]

    def command(binary, *args, expected=0):
        result = subprocess.run([binary, *args, "--silent"], env=env, cwd=work,
                                timeout=210, creationflags=subprocess.CREATE_NO_WINDOW)
        check(result.returncode == expected, f"进程返回 {result.returncode}，预期为 {expected}")

    def save():
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")

    def passed(msg):
        report.append("- 通过　" + msg)
        save()
        print(msg, flush=True)

    def stop():
        active = json.loads(running.read_text("ascii"))
        command(manager, "--stop")
        check(not running.exists())
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(2)
            check(sock.connect_ex(("127.0.0.1", active["port"])) != 0, "服务端口仍在监听")

    stage = "安装包本机复制"
    started = time.perf_counter()
    try:
        shutil.copyfile(setup, exe)
        check(digest(exe) == checksum)
        stage = "坏包拦截"
        bad = work / "bad.exe"
        corrupt_copy(exe, bad)
        check(digest(bad) != checksum)
        command(bad, expected=1)
        check(not any(root.iterdir()) and not db.exists())
        unlocked(bad.unlink)
        passed("单独破坏内嵌压缩内容后，安装包以错误码 1 退出，未创建程序或个人库。")
        stage = "首次安装"
        t = time.perf_counter()
        command(exe)
        elapsed = time.perf_counter() - t
        check(manager.is_file() and db.is_file())
        version = (root / "current.txt").read_text("utf-8")
        version_dir = (root / "versions" / version).resolve(strict=True)
        check(version_dir.parent == root / "versions")
        runtime = version_dir / "runtime/pythonw.exe"
        inventory = (version_dir / ".ink-inventory").read_text(encoding="utf-8").splitlines()
        for line in inventory[1:]:
            expected, name = line.split(" ", 1)
            f = (version_dir / name).resolve(strict=True)
            check(f.is_relative_to(version_dir) and digest(f) == expected)
        passed(f"首次安装用时 {elapsed:.1f} 秒，版本目录为 {version}。逐项复核 {len(inventory)-1} 个安装文件的摘要。")
        stage = "健康检查与重复启动"
        command(manager, "--check")
        command(manager, "--quiet")
        active = json.loads(running.read_text("ascii"))
        check(image_path(active["pid"]) == runtime)
        command(manager, "--quiet")
        check(json.loads(running.read_text("ascii")) == active)
        passed("独立启动器自检成功，服务进程映像来自随包 pythonw.exe。连续两次静默启动复用同一进程、端口与实例。")
        stage = "Agent 接入"
        # 和接入提示词里写的一样，经 PowerShell 运行安装位置的 agent.cmd。
        shell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        talk = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", f'& "{root / "agent.cmd"}" start'],
                              env=env, cwd=work, capture_output=True, timeout=60,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        text = talk.stdout.decode("utf-8", "replace")
        check(talk.returncode == 0 and "已接入 INKing Studio" in text and str(root / "agent.cmd") in text)
        wrong = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", f'& "{root / "agent.cmd"}" nope'],
                               env=env, cwd=work, capture_output=True, timeout=60,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        check(wrong.returncode == 1)
        hello = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n"
        mcp = subprocess.run([Path(os.environ["WINDIR"]) / "System32/cmd.exe", "/d", "/c", "call", str(root / "agent.cmd")],
                             env=env, cwd=work, input=hello.encode(), capture_output=True, timeout=60,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        check(json.loads(mcp.stdout)["result"]["serverInfo"]["name"] == "inking-studio")
        passed("按接入提示词里的命令运行 agent.cmd，登记接入并输出用法。同一个入口也能当 MCP 服务器用。")
        stage = "一次性登录"
        session = LocalSession(active)
        check(session.api("/api/catalog")["items"] == [])
        passed("无认证读取项目被拒绝。一次性入口建立会话，重复使用同一入口返回 403，初始库为空。")
        stage = "新建工程"
        # 新建空白工程，再把测试片和分层清单放进去，和用户之后往文件夹里放视频一样。
        made = session.api("/api/create", {"name": "纸月"})
        pid, folder = made["id"], Path(made["folder"])
        check(folder.is_relative_to(profile))
        for f in MEDIA.glob("*.mp4"):
            shutil.copy2(f, folder / f.name)
        meta = json.loads((folder / "studio.json").read_text("utf-8"))
        meta.update({k: v for k, v in json.loads((MEDIA / "studio.json").read_text("utf-8")).items() if k != "name"})
        (folder / "studio.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
        items = session.api("/api/refresh", {})["items"]
        check(len(items) == 1)
        proj = items[0]
        check(proj["id"] == pid and proj["name"] == "纸月" and not proj["offline"])
        check(proj["latest"] == "V2" and proj["base"] == "V1")
        close = next(m for m in proj["media"] if m["rel"] == "Close_V2.mp4")
        f = Path(close["path"]).resolve(strict=True)
        check(f.is_relative_to(profile))
        span = close["map"][0]
        check(span["start"] == 0 and span["end"] == 4 and span["fullStart"] == 3)
        probe = session.media(f)
        check(probe["frames"] == 240)
        cuts = session.api("/api/timeline/projects")["projects"]
        check([c["id"] for c in cuts] == [pid] and (folder / "timeline.json").is_file())
        passed("新建空白工程（带时间线，是剪辑工程）并放入测试片和清单，识别 V2 和底版 V1。短审 240 帧，映射起点为整片第 3 秒。返回的 206 区间与文件前 128 字节一致。")
        stage = "资料保留"
        route = "/api/state/restoretest"
        check(session.api(route, marker)["ok"] and session.api(route) == marker)
        stop()
        verify_db(db, marker)
        passed("写入独立状态标记，关闭后实例记录消失且端口停止监听。SQLite 快速检查与内容核对通过。")
        stage = "保留资料卸载"
        command(manager, "--uninstall")
        check([p.name for p in root.iterdir()] == ["资料"])
        verify_db(db, marker)
        passed("卸载后安装目录里只剩「资料」文件夹，库和测试标记都在。")
        stage = "重装复验"
        command(exe)
        command(manager, "--quiet")
        active = json.loads(running.read_text("ascii"))
        check(image_path(active["pid"]) == runtime)
        session = LocalSession(active)
        check(session.api(route) == marker)
        restored = session.api("/api/catalog")["items"]
        check(len(restored) == 1 and restored[0]["id"] == pid and not restored[0]["offline"])
        backups = list((home / "Backups").glob("*/studio.sqlite3"))
        check(len(backups) == 1)
        verify_db(backups[0], marker)
        stop()
        command(manager, "--uninstall")
        check([p.name for p in root.iterdir()] == ["资料"])
        verify_db(db, marker)
        passed("重装到原位置后通过新会话找回同一工程和测试标记，安装前备份也包含该标记。再次关闭并卸载成功。")
        stage = "资料挪到新位置"
        moved = Path(tempfile.mkdtemp(dir=parent, prefix=prefix + "新位置 "))
        (root / "资料").rename(moved / "资料")
        env["INK_INSTALL"] = str(moved)
        home, manager = moved / "资料", moved / "INKing Studio.exe"
        profile = home / "Profiles/default"
        db, running = profile / "studio.sqlite3", profile / "running.json"
        command(exe)
        command(manager, "--quiet")
        session = LocalSession(json.loads(running.read_text("ascii")))
        check(session.api(route) == marker)
        items = session.api("/api/catalog")["items"]
        check(len(items) == 1 and items[0]["id"] == pid and not items[0]["offline"])
        close = next(m for m in items[0]["media"] if m["rel"] == "Close_V2.mp4")
        check(Path(close["path"]).resolve(strict=True).is_relative_to(profile))
        cuts = session.api("/api/timeline/projects")["projects"]
        check([c["id"] for c in cuts] == [pid] and Path(cuts[0]["folder"]).is_relative_to(profile))
        stop()
        command(manager, "--uninstall")
        verify_db(db, marker)
        passed("卸载后把「资料」挪到新位置再装，新建工程的路径跟着换到新位置，剪辑页照样读得到，测试标记还在。")
    except Exception as exc:
        report.append(f"- 未通过　{stage}，错误类别为 {type(exc).__name__}。")
        save()
        raise
    finally:
        if running.exists():
            check(manager.exists(), "测试服务仍在运行，缺少关闭入口")
            stop()
        check(not running.exists(), "测试服务仍在运行，停止清理")
        clean(root, parent, prefix + "程序 ")
        clean(work, parent, prefix + "工作 ")
        if moved:
            clean(moved, parent, prefix + "新位置 ")
        report.extend(["", f"测试耗时 {time.perf_counter() - started:.1f} 秒，已清理本次创建的临时目录。"])
        save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path)
    run_case(parser.parse_args().installer)