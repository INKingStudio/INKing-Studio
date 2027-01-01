"""Windows integration tests for setup only. Does not run or require the real app."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid
import winreg

import build_setup as b


# A pre-release sorts between the release before it and its own final release.
VERSIONS = ["1.0.1", "1.0.2-beta.1", "1.0.2"]


def seed(db: Path, tag: str) -> None:
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE data (value TEXT)")
    c.execute("INSERT INTO data VALUES (?)", (tag,))
    c.commit()
    c.close()


def read(db: Path) -> str:
    c = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    val = c.execute("SELECT value FROM data").fetchone()[0]
    c.close()
    return val


def mutate(db: Path, txt: str) -> None:
    c = sqlite3.connect(db)
    c.execute("UPDATE data SET value=?", (txt,))
    c.commit()
    c.close()


def main() -> None:
    case = b.WORK / ("安装 " + uuid.uuid4().hex[:8])
    payload = case / "payload"
    app = payload / "app"
    runtime = payload / "runtime"
    root, home = case / "程序 文件夹", case / "我的资料"
    db = home / "Profiles/default/studio.sqlite3"
    current = root / "current.txt"
    manager = root / "INKing Studio.exe"
    app.mkdir(parents=True)
    runtime.mkdir()
    b.compile_exe(case, runtime / "pythonw.exe", [b.HERE / "MockRuntime.cs"], [])
    installers = []
    for n in range(1, 4):
        (app / "server.py").write_text(str(n), encoding="ascii")
        fixture = app / "data.fixture"
        fixture.unlink(missing_ok=True)
        seed(fixture, f"fixture {n}")
        exe = case / f"Setup{n}.exe"
        b.build(payload, VERSIONS[n - 1], exe, test=True)
        installers.append(exe)
    v1, v2, v3 = installers
    results = ["# Windows 安装与回退隔离测试", "",
               f"{datetime.now():%Y-%m-%d %H:%M:%S}　构建目录为本文件所在目录。",
               "", "启动参数由 C# 测试替身核对，数据库使用独立的 SQLite 样本。"
               "仅在此目录调用安装程序和启动器，未创建桌面或开始菜单快捷方式，未改个人库。",
               "", "故障注入仅对测试构建生效。空间不足为模拟可用空间归零。"
               "中断为验证完成后强制退出进程，未做物理断电。未验证新账号、浏览器独立窗口或真实服务。", ""]
    env = {**os.environ, "INK_INSTALL": str(root), "INK_HOME": str(home), "TEMP": str(case), "TMP": str(case)}
    def run(exe: Path, *args: str, expected: int = 0, **variables: str) -> None:
        r = subprocess.run([exe, *args, "--silent"], env={**env, **variables}, cwd=case, timeout=25)
        if r.returncode != expected:
            log = home / "Logs/setup.log"
            print(log.read_text(encoding="utf-8") if log.exists() else "No setup log", flush=True)
            raise AssertionError((exe.name, args, r.returncode, expected))

    def passed(msg: str) -> None:
        print(f"PASS {msg}", flush=True)
        results.append("- 通过　" + msg)
        (case / "安装回退实测.md").write_text("\n".join(results) + "\n", encoding="utf-8")

    def drop_keys(shell: str) -> None:
        key = "Software\\INKTest\\" + Path(shell).name
        for name in (key + "\\INKing Studio", key, "Software\\INKTest"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, name)
            except OSError:
                pass

    def as_user(local: Path) -> dict:
        # Not isolated: default folders come from INK_TEST_LOCAL; shortcuts and the app list entry
        # go to a folder and a registry key of the test's own.
        return {"INK_INSTALL": "", "INK_HOME": "", "INK_TEST_LOCAL": str(local),
                "INK_TEST_SHELL": str(case / ("shell-" + uuid.uuid4().hex[:8]))}

    run(v1, expected=1, INK_INSTALL="")
    assert not root.exists() and not home.exists()
    passed("只给资料位置、不给程序位置时拒绝安装")
    run(v1, expected=1, INK_TEST_LOW_SPACE="1")
    assert not root.exists() and not home.exists()
    passed("低空间拒绝安装，未创建安装和资料目录")
    bad = case / "broken.exe"
    binary = bytearray(v1.read_bytes())
    index = binary.index(b"PK\x03\x04") + 60
    binary[index] ^= 1
    bad.write_bytes(binary)
    run(bad, expected=1)
    assert not root.exists() and not home.exists()
    passed("安装包内压缩内容被改动，校验拒绝")
    root.mkdir()
    other = root / "other.txt"
    other.write_text("keep", encoding="ascii")
    run(v1, expected=1)
    assert other.read_bytes() == b"keep"
    other.unlink()
    passed("已有不相关文件时拒绝覆盖")
    run(v1)
    old = current.read_text()
    assert old.startswith("1.0.1-") and read(db) == "fixture 1"
    mutate(db, "批注 V1")
    run(v1)
    assert current.read_text() == old and read(db) == "批注 V1"
    passed("中文与空格路径首次安装、同版重装与资料保留")
    agent = root / "agent.cmd"
    entry = agent.read_bytes()
    assert entry.isascii() and b"current.txt" in entry and old.encode() not in entry
    passed("安装位置写入 agent.cmd，内容不带版本号")
    run(manager, "--quiet")
    assert (home / "running").read_text() == "1"
    run(manager, "--stop")
    assert not (home / "running").exists()
    run(manager, "--check")
    passed("启动、停止与自检参数及工作目录")
    run(v2, expected=1, MOCK_FAILURE="busy")
    assert current.read_text() == old and read(db) == "批注 V1"
    passed("旧服务拒绝停止时禁止切换")
    run(v2, expected=1, MOCK_FAILURE="probe")
    assert current.read_text() == old and read(db) == "批注 V1"
    passed("数据库副本检查失败，原库与版本不变")
    run(v2, expected=1, MOCK_FAILURE="target")
    assert current.read_text() == old and read(db) == "批注 V1"
    assert "fixture 2" in {read(p) for p in (home / "Backups").glob("*/studio.sqlite3")}
    passed("目标库迁移报错，恢复 V1 并保留错误现场数据库")
    run(v2)
    new = current.read_text()
    assert new.startswith("1.0.2-beta.1-") and read(db) == "批注 V1"
    assert (root / "versions" / old).is_dir() and agent.read_bytes() == entry
    mutate(db, "修改 V2")
    run(v1, expected=1)
    assert current.read_text() == new and read(db) == "修改 V2"
    passed("升级并排保留旧版，拒绝旧包直接降级")
    run(manager, "--rollback")
    assert current.read_text() == old and read(db) == "批注 V1"
    run(manager, "--rollback")
    assert current.read_text() == new and read(db) == "修改 V2"
    passed("退回旧版配套数据库，再切回新版恢复新增批注")
    run(v3, expected=73, INK_TEST_INTERRUPT="1")
    assert read(db) == "fixture 3" and (root / "pending.txt").exists()
    run(manager, "--check")
    assert current.read_text() == new and read(db) == "修改 V2"
    assert not (root / "pending.txt").exists()
    passed("迁移后中断，下次启动恢复旧版与配套数据库")
    run(manager, "--uninstall")
    assert not root.exists() and read(db) == "修改 V2"
    run(v2)
    assert read(db) == "修改 V2" and current.read_text() == new
    passed("卸载移除程序目录，重装保留资料")
    custom = root / "versions" / new / "app" / "用户保留.md"
    custom.write_text("保留", encoding="utf-8")
    run(manager, "--uninstall")
    assert custom.read_text(encoding="utf-8") == "保留"
    passed("卸载时保留未登记文件")

    program, data = case / "连续升级", case / "资料五"
    chain = {"INK_INSTALL": str(program), "INK_HOME": str(data)}
    for exe in (v1, v2):
        run(exe, **chain)
    first, second = ((program / name).read_text(encoding="utf-8").split("\n")[0] for name in ("previous.txt", "current.txt"))
    note = program / "versions" / first / "app" / "用户保留.md"
    note.write_text("保留", encoding="utf-8")
    run(v3, **chain)
    third = (program / "current.txt").read_text(encoding="utf-8")
    kept = {p.name for p in (program / "versions").iterdir() if (p / ".ink-inventory").exists()}
    assert third.startswith("1.0.2-") and kept == {second, third}, kept
    assert [p.name for p in (program / "versions" / first).rglob("*") if p.is_file()] == [note.name]
    run(program / manager.name, "--rollback", **chain)
    assert (program / "current.txt").read_text(encoding="utf-8") == second
    run(program / manager.name, "--check", **chain)
    passed("连续升级只留当前版和上一版，用户自己放的文件不删，仍可退回")

    local, chosen, other = case / "本机二", case / "自选 位置", case / "另一个位置"
    user = as_user(local)
    default, kept = local / "Programs/INKing Studio", chosen / "资料"
    kept_db = kept / "Profiles/default/studio.sqlite3"
    try:
        run(v1, f"--dir={chosen}", **user)
        assert (chosen / "current.txt").exists() and read(kept_db) == "fixture 1"
        assert not default.exists() and not (local / "INKing Studio").exists()
        passed("资料放在安装位置的「资料」文件夹，本机资料目录里什么都不建")
        mutate(kept_db, "自选位置的批注")
        run(v2, f"--dir={other}", expected=1, **user)
        assert not other.exists()
        run(v2, **user)
        assert (chosen / "current.txt").read_text().startswith("1.0.2-beta.1-") and not default.exists()
        assert read(kept_db) == "自选位置的批注"
        passed("升级按应用列表里的记录找到自选位置，拒绝另装一份")
        run(chosen / manager.name, "--uninstall", **user)
        assert [p.name for p in chosen.iterdir()] == ["资料"] and read(kept_db) == "自选位置的批注"
        run(v1, f"--dir={chosen}", **user)
        assert read(kept_db) == "自选位置的批注"
        run(chosen / manager.name, "--uninstall", **user)
        passed("卸载后安装位置只剩「资料」，重新装到这里接着用")
        moved = case / "挪到 新位置"
        moved.mkdir()
        kept.rename(moved / "资料")
        run(v1, f"--dir={moved}", **user)
        assert read(moved / "资料/Profiles/default/studio.sqlite3") == "自选位置的批注"
        run(moved / manager.name, "--uninstall", **user)
        passed("把「资料」挪到新位置再装，资料跟着过去")
    finally:
        drop_keys(user["INK_TEST_SHELL"])

    # 1.0.3 及以前资料在 %LOCALAPPDATA%\INKing Studio。新版装好后整个搬进安装位置的「资料」；
    # 有文件被占用、搬不动时照旧用原处，下次安装再搬。
    local = case / "本机三"
    old_program, old_home = local / "Programs/INKing Studio", local / "INKing Studio"
    target, old_db = old_program / "资料", old_home / "Profiles/default/studio.sqlite3"
    run(v1, INK_INSTALL=str(old_program), INK_HOME=str(old_home))
    mutate(old_db, "1.0.3 时写的批注")
    user = as_user(local)
    try:
        busy = old_home / "占用中.txt"
        busy.write_text("x", encoding="ascii")
        with busy.open("rb"):
            run(v2, **user)
        busy.unlink()
        assert (old_program / "current.txt").read_text().startswith("1.0.2-beta.1-")
        assert read(old_db) == "1.0.3 时写的批注" and not target.exists() and not (old_home / "moved-from.txt").exists()
        run(old_program / manager.name, "--quiet", **user)
        assert (old_home / "running").exists()
        run(old_program / manager.name, "--stop", **user)
        passed("旧资料有文件被占用时照旧用原处，升级照常完成")
        run(v2, **user)
        assert read(target / "Profiles/default/studio.sqlite3") == "1.0.3 时写的批注" and not old_home.exists()
        assert (target / "moved-from.txt").read_text(encoding="utf-8") == str(old_home)
        assert any((target / "Backups").glob("*/studio.sqlite3"))
        run(old_program / manager.name, "--quiet", **user)
        assert (target / "running").exists()
        run(old_program / manager.name, "--stop", **user)
        run(old_program / manager.name, "--uninstall", **user)
        assert [p.name for p in old_program.iterdir()] == ["资料"]
        passed("1.0.3 留在本机资料目录的资料，新版装好后整个搬进安装位置的「资料」，备份一起搬")
    finally:
        drop_keys(user["INK_TEST_SHELL"])

    far = Path(tempfile.gettempdir()).resolve()
    if far.drive.upper() == case.drive.upper():
        print("SKIP 跨盘卸载：临时目录与构建目录在同一磁盘", flush=True)
    else:
        away = Path(tempfile.mkdtemp(prefix="ink-setup-", dir=far))
        split_env = {"INK_INSTALL": str(case / "跨盘程序"), "INK_HOME": str(away)}
        program = Path(split_env["INK_INSTALL"])
        try:
            run(v1, **split_env)
            run(program / manager.name, "--uninstall", **split_env)
            # The launcher is removed a moment after it exits.
            for _ in range(100):
                if not program.exists():
                    break
                time.sleep(0.2)
            assert not program.exists()
            run(v1, **split_env)
            assert (program / "current.txt").exists()
            run(program / manager.name, "--uninstall", **split_env)
            passed("程序与资料跨盘时卸载不留启动器，可原位重装")
            # 旧资料在另一块盘上：复制过来，核对后删掉原处。1.0.3 在旧资料里记着自选的安装位置。
            program, legacy = case / "跨盘搬资料", away / "INKing Studio"
            run(v1, INK_INSTALL=str(program), INK_HOME=str(legacy))
            mutate(legacy / "Profiles/default/studio.sqlite3", "另一块盘上的批注")
            (legacy / "install-path.txt").write_text(str(program), encoding="utf-8")
            user = as_user(away)
            try:
                run(v2, **user)
                assert read(program / "资料/Profiles/default/studio.sqlite3") == "另一块盘上的批注"
                assert not legacy.exists() and not (program / "资料/install-path.txt").exists()
                assert not list(program.glob(".data-*"))
                run(program / manager.name, "--uninstall", **user)
                passed("旧资料在另一块盘上时复制过来再删掉原处，按旧资料里记的位置找到自选的安装位置")
            finally:
                drop_keys(user["INK_TEST_SHELL"])
        finally:
            shutil.rmtree(away, ignore_errors=True)

    # 中文和韩文混用，任何一种系统语言都不能用单一代码页写出这个路径。
    program, data, shell = case / "系统入口 프로그램", case / "资料四", case / ("shell-" + uuid.uuid4().hex[:8])
    entry_env = {"INK_INSTALL": str(program), "INK_HOME": str(data), "INK_TEST_SHELL": str(shell)}
    test_key = "Software\\INKTest\\" + shell.name

    def listed() -> dict:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, test_key + "\\INKing Studio") as key:
            return {name: value for name, value, _ in
                    (winreg.EnumValue(key, i) for i in range(winreg.QueryInfoKey(key)[1]))}

    desktop = shell / "DesktopDirectory/INKing Studio.lnk"
    menu = shell / "Programs/INKing Studio"
    inside = program / "卸载 INKing Studio.lnk"
    try:
        run(v1, **entry_env)
        assert desktop.is_file() and inside.is_file()
        entries = sorted(["INKing Studio", "关闭后台服务", "退回上一版本", "卸载 INKing Studio"])
        assert sorted(p.stem for p in menu.iterdir()) == entries
        for text in (str(program), str(program / manager.name), "--uninstall"):
            assert text.encode("utf-16-le") in inside.read_bytes(), text
        info = listed()
        assert info["DisplayName"] == "INKing Studio" and info["DisplayVersion"] == "1.0.1"
        assert info["InstallLocation"] == str(program)
        assert info["UninstallString"] == f'"{program / manager.name}" --uninstall'
        # 以前这个入口叫「卸载 INKing Studio（保留资料）」，升级后换成新名字。
        (menu / "卸载 INKing Studio.lnk").rename(menu / "卸载 INKing Studio（保留资料）.lnk")
        run(v2, **entry_env)
        assert listed()["DisplayVersion"] == "1.0.2-beta.1"
        # 升级认得出原来的快捷方式，不会再建一份。
        assert sorted(p.stem for p in menu.iterdir()) == entries
        assert len(list(desktop.parent.iterdir())) == 1
        run(program / manager.name, "--rollback", **entry_env)
        assert listed()["DisplayVersion"] == "1.0.1"
        passed("安装时写入快捷方式和应用列表，升级与退回后版本号跟着变")
        desktop.unlink()
        # What Windows Settings runs, started from inside the program folder like the shortcuts are.
        assert subprocess.run(listed()["QuietUninstallString"], env={**env, **entry_env},
                              cwd=program, timeout=40).returncode == 0
        assert not program.exists() and not menu.exists()
        try:
            listed()
            raise AssertionError("应用列表里的记录没有删除")
        except FileNotFoundError:
            pass
        assert "shortcut failed" not in (data / "Logs/setup.log").read_text(encoding="utf-8")
        passed("按应用列表的命令卸载，清掉程序目录、快捷方式和记录；桌面图标事先删掉也不报错")
    finally:
        for name in (test_key + "\\INKing Studio", test_key, "Software\\INKTest"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, name)
            except OSError:
                pass

    shots = case / "窗口"
    shots.mkdir()
    # 1.0.2 及以前叫 INK Studio。旧程序还在时先拒绝；卸载旧程序后，原来的资料库整个搬进安装位置。
    local = case / "本机资料"
    former, library = local / "Programs/INK Studio", local / "INK Studio"
    old_db = library / "Profiles/default/studio.sqlite3"
    renamed = as_user(local)
    program = local / "Programs/INKing Studio"
    moved_db = program / "资料/Profiles/default/studio.sqlite3"
    former.mkdir(parents=True)
    old_db.parent.mkdir(parents=True)
    seed(old_db, "旧名字时写的批注")
    (former / ".ink-studio").write_text("INK Windows x64 1", encoding="ascii")
    (former / "current.txt").write_text("1.0.2-07d4cc230d03", encoding="ascii")
    try:
        run(v1, expected=1, **renamed)
        assert not program.exists() and read(old_db) == "旧名字时写的批注"
        (former / "current.txt").write_text("", encoding="ascii")
        run(v1, **renamed)
        assert (program / "current.txt").exists() and read(moved_db) == "旧名字时写的批注"
        assert not library.exists() and not (local / "INKing Studio").exists()
        assert (program / "资料/moved-from.txt").read_text(encoding="utf-8") == str(library)
        run(program / manager.name, "--quiet", **renamed)
        assert (program / "资料/running").exists()
        run(program / manager.name, "--stop", **renamed)
        run(v2, **renamed)
        assert read(moved_db) == "旧名字时写的批注"
        run(program / manager.name, "--uninstall", **renamed)
        assert [p.name for p in program.iterdir()] == ["资料"] and read(moved_db) == "旧名字时写的批注"
        passed("装着旧名字的版本时拒绝安装；卸载旧版后，原来的资料库整个搬进安装位置的「资料」")
        shutil.rmtree(local)
        run(v1, **renamed)
        assert moved_db.exists() and not (local / "INKing Studio").exists() and not library.exists()
        run(program / manager.name, "--uninstall", **renamed)
        passed("没有旧资料时直接用安装位置的「资料」")
    finally:
        drop_keys(renamed["INK_TEST_SHELL"])

    # 卸载时不保留资料。
    def gone(folder: Path) -> bool:
        # The launcher is removed a moment after it exits.
        for _ in range(100):
            if not folder.exists():
                return True
            time.sleep(0.2)
        return False

    program, beside = case / "连资料卸载", case / "别处的工程"
    wipe = {"INK_INSTALL": str(program), "INK_HOME": ""}
    beside.mkdir()
    (beside / "原片.mp4").write_text("keep", encoding="ascii")
    run(v1, **wipe)
    held = program / "资料/Profiles/default/Projects/我的工程/只读.txt"
    held.parent.mkdir(parents=True)
    held.write_text("x", encoding="ascii")
    held.chmod(0o444)
    subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(held.parent / "链接"), str(beside)],
                   check=True, capture_output=True)
    run(program / manager.name, "--delete-data", expected=1, **wipe)
    with held.open("rb"):
        run(program / manager.name, "--uninstall", "--delete-data", expected=1, **wipe)
    assert (program / "current.txt").exists() and held.exists()
    run(program / manager.name, "--check", **wipe)
    passed("要删的资料有文件被占用时，程序和资料都不动")
    marker = program / "资料/.inking-data"
    marker.rename(program / "资料/marker")
    run(program / manager.name, "--uninstall", "--delete-data", expected=1, **wipe)
    assert (program / "current.txt").exists() and held.exists()
    (program / "资料/marker").rename(marker)
    passed("认不出是自己的资料文件夹时拒绝删除")
    run(program / manager.name, "--uninstall", "--delete-data", **wipe)
    assert gone(program) and (beside / "原片.mp4").read_text() == "keep"
    passed("不保留资料时连同只读文件彻底删除，资料里的链接只删链接，指向的文件不动")

    far_home = case / "单独的资料"
    run(v1, INK_INSTALL=str(program), INK_HOME=str(far_home))
    run(program / manager.name, "--uninstall", "--delete-data", INK_INSTALL=str(program), INK_HOME=str(far_home))
    assert gone(program) and not far_home.exists() and not list(case.glob("~*"))
    passed("资料在程序文件夹以外时也能一起删除")

    # Same number as the installed build, other content.
    trial, seat = case / "试装", case / "试装/current.txt"
    trial_env, trial_db = {"INK_INSTALL": str(trial), "INK_HOME": ""}, trial / "资料/Profiles/default/studio.sqlite3"
    (app / "server.py").write_text("4", encoding="ascii")
    same, local_build = case / "Same.exe", case / "Local.exe"
    b.build(payload, VERSIONS[1], same, test=True)
    b.build(payload, VERSIONS[1], local_build, test=True, local=True)
    run(v2, **trial_env)
    before = seat.read_text()
    mutate(trial_db, "试装前的批注")
    run(same, expected=1, **trial_env)
    assert seat.read_text() == before and read(trial_db) == "试装前的批注"
    run(local_build, **trial_env)
    after = seat.read_text()
    assert after != before and after.startswith(VERSIONS[1] + "-") and read(trial_db) == "试装前的批注"
    run(trial / manager.name, "--rollback", **trial_env)
    assert seat.read_text() == before and read(trial_db) == "试装前的批注"
    passed("号码相同、内容不同的包照旧拒绝，本地试装包可以盖掉同号版本，资料保留，也能退回")

    ask = case / "卸载窗口"
    ask.mkdir()
    run(v1, **wipe)
    (program / "资料/Profiles/default/Projects/片子").mkdir(parents=True)
    assert subprocess.run([program / manager.name, "--uninstall"], env={**env, **wipe, "INK_TEST_WINDOW": str(ask)},
                          cwd=case, timeout=40).returncode == 0
    assert (ask / "default.txt").read_text(encoding="utf-8-sig") == "keep"
    assert (ask / "layout.txt").read_text(encoding="utf-8-sig").strip() == "" and gone(program)
    passed("卸载窗口默认勾选保留资料，取消勾选后彻底删除，文字无重叠和截断（屏幕外绘制）")

    window_env = {**env, "INK_INSTALL": str(case / "窗口安装"), "INK_HOME": "", "INK_TEST_WINDOW": str(shots)}
    assert subprocess.run([v1], env=window_env, cwd=case, timeout=40).returncode == 0
    assert (case / "窗口安装/current.txt").exists() and (shots / "after.png").is_file()
    assert (case / "窗口安装/资料/Profiles/default/studio.sqlite3").is_file()
    assert (shots / "layout.txt").read_text(encoding="utf-8-sig").strip() == ""
    # 有旧资料要搬时，窗口里的说明长一些，也不能被截断。
    local, shots = case / "本机四", case / "窗口二"
    shots.mkdir()
    (local / "INKing Studio/Profiles/default").mkdir(parents=True)
    seed(local / "INKing Studio/Profiles/default/studio.sqlite3", "窗口测试的旧批注")
    user = as_user(local)
    try:
        assert subprocess.run([v1], env={**env, **user, "INK_TEST_WINDOW": str(shots)}, cwd=case, timeout=40).returncode == 0
        assert read(local / "Programs/INKing Studio/资料/Profiles/default/studio.sqlite3") == "窗口测试的旧批注"
        assert (shots / "layout.txt").read_text(encoding="utf-8-sig").strip() == ""
        run(local / "Programs/INKing Studio" / manager.name, "--uninstall", **user)
    finally:
        drop_keys(user["INK_TEST_SHELL"])
    passed("安装窗口控件无重叠和截断，资料位置跟着安装位置走，走完一次安装（屏幕外绘制）")
    print(case)


if __name__ == "__main__":
    main()