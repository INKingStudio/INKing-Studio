"""Build the self-contained, offline Windows x64 internal test installer."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
WORK = HERE.parent / "build" / "setup"
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
VERSION = r"\d{1,4}\.\d{1,4}\.\d{1,4}(?:-(?:alpha|beta|rc)\.\d{1,6})?"
MAX_UNPACKED = 400 * 1024 * 1024


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def compile_exe(tmp: Path, out: Path, sources: list[Path], args: list[str]) -> None:
    command = [str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
               "/codepage:65001", "/out:" + str(out), *args, *map(str, sources)]
    subprocess.run(command, check=True, cwd=tmp, env={**os.environ, "TEMP": str(tmp), "TMP": str(tmp)})


def collect(root: Path) -> list[Path]:
    if not all((root / n).is_file() for n in ("app/server.py", "runtime/pythonw.exe")):
        raise ValueError("Payload must contain app/server.py and runtime/pythonw.exe")
    files, size, names = [], 0, set()
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Linked paths are not allowed: {rel}")
        if p.is_dir():
            continue
        if not p.is_file() or p.is_reserved() or rel.as_posix().lower() in names:
            raise ValueError(f"Invalid payload entry: {rel}")
        if (p.suffix.lower() in {".sqlite3", ".sqlite", ".db", ".log", ".pdb", ".lnk", ".pyc"}
                or any(part.lower() in {".git", ".env", "__pycache__", "profiles"} for part in rel.parts)
                or rel.as_posix() == ".ink-inventory"):
            raise ValueError(f"Personal or development file in payload: {rel}")
        size += p.stat().st_size
        names.add(rel.as_posix().lower())
        files.append(p)
    if size > MAX_UNPACKED or len(files) > 18000:
        raise ValueError("Payload too large")
    return files


def build(payload: Path, version: str, out: Path, *, test: bool = False, local: bool = False) -> None:
    if not re.fullmatch(VERSION, version):
        raise ValueError("Expected version x.y.z or x.y.z-alpha.N, -beta.N, -rc.N")
    out = out.resolve()
    payload = payload.resolve(strict=True)
    if out.is_relative_to(payload) or out.suffix.lower() != ".exe":
        raise ValueError("Choose an EXE output outside the payload")
    if test and not out.is_relative_to(WORK.resolve()):
        raise ValueError("Test builds are only allowed under build/setup")
    files = collect(payload)
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as tmpstr:
        tmp = Path(tmpstr)
        payload_zip, launcher = tmp / "payload.zip", tmp / "Launcher.exe"
        # The launcher and the installer carry the version in their file properties and manifest.
        numeric = version.split("-")[0] + ".0"
        stamp = tmp / "Version.cs"
        stamp.write_text("using System.Reflection;\n" + "".join(
            f'[assembly: Assembly{kind}("{value}")]\n' for kind, value in
            (("Version", numeric), ("FileVersion", numeric), ("InformationalVersion", version))), encoding="ascii")
        manifest = tmp / "asInvoker.manifest"
        template = (HERE / "asInvoker.manifest").read_text(encoding="utf-8")
        assert 'version="0.0.0.0"' in template
        manifest.write_text(template.replace('version="0.0.0.0"', f'version="{numeric}"'), encoding="utf-8")
        args = ["/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.IO.Compression.dll",
                "/win32manifest:" + str(manifest)]
        if test:
            args.append("/define:SETUP_TEST")
        icon = payload / "app/app.ico"
        if icon.is_file():
            args.append("/win32icon:" + str(icon))
        with zipfile.ZipFile(payload_zip, "w") as z:
            for p in files:
                info = zipfile.ZipInfo(p.relative_to(payload).as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
                z.writestr(info, p.read_bytes(), zipfile.ZIP_DEFLATED, 6)
        source = [HERE / "Installer.cs", HERE / "SetupWindow.cs", HERE / "UninstallWindow.cs", stamp]
        compile_exe(tmp, launcher, source, args)
        metadata = tmp / "Build.cs"
        metadata.write_text(
            'static class Build { public const string Version = "' + version +
            '", ZipHash = "' + digest(payload_zip) + '", LauncherHash = "' + digest(launcher) + '"; '
            # A local trial build may replace an installed build with the same number.
            'public static readonly bool Local = ' + str(local).lower() + '; }\n',
            encoding="ascii")
        setup = tmp / "Setup.exe"
        compile_exe(tmp, setup, source + [metadata], args + [
            "/define:SETUP", "/resource:payload.zip,Payload", "/resource:Launcher.exe,Launcher"])
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(setup, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--local", action="store_true", help="for trying out only: may replace the same number")
    options = parser.parse_args()
    build(options.payload, options.version, options.out, local=options.local)
    print(f"{options.out.name}   {digest(options.out)}")