"""Build the offline runtime from pinned archives. No pip, registry or global writes."""
from pathlib import Path, PurePosixPath
from concurrent.futures import ThreadPoolExecutor
import argparse, hashlib, os, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile

ROOT = Path(__file__).resolve().parents[1] / "build" / "deps"
CACHE = ROOT / ".runtime-archives"
PACKAGES = {
    "Python 3.13.17": (
        "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip",
        "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"),
    "NumPy 2.3.5": (
        "https://files.pythonhosted.org/packages/0c/88/e2eaa6cffb115b85ed7c7c87775cb8bcf0816816bc98ca8dbfa2ee33fe6e/numpy-2.3.5-cp313-cp313-win_amd64.whl",
        "00dc4e846108a382c5869e77c6ed514394bdeb3403461d25a829711041217d5b"),
    "Pillow 13.0.0": (
        "https://files.pythonhosted.org/packages/d7/ed/1b16fb66a37e1b9e41370b93b2c614c7da761a5b2a41dc333f7af4639962/pillow-13.0.0-cp313-cp313-win_amd64.whl",
        "9dda0788a9932776a75d8bcc020076edc308ce2508b51f6739a45e3158b3fc42"),
    "FFmpeg + ffprobe 9.1": (
        "https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip",
        "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"),
}

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def fetch(item):
    name, (url, sha) = item
    dst = CACHE / url.split('/')[-1]
    if dst.exists() and digest(dst) == sha:
        return name, dst
    print('Requesting', name, flush=True)
    for i in range(3):
        try:
            with urllib.request.urlopen(url, timeout=90) as src, dst.open('wb') as out:
                shutil.copyfileobj(src, out, 1 << 20)
            if digest(dst) != sha:
                raise ValueError("archive SHA-256 mismatch")
            print(name, dst.stat().st_size, 'verified', flush=True)
            return name, dst
        except Exception as e:
            print(name, e, flush=True)
            if i == 2:
                raise
            time.sleep(1 + i)
    
def acquire():
    CACHE.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(fetch, PACKAGES.items()))

def extract(sources):
    runtime = ROOT / "runtime"
    tools = ROOT / "tools"
    notices = ROOT / "notices"
    for d in (runtime, tools, notices):
        if d.exists() and any(d.iterdir()):
            raise SystemExit(f"Please start with a clean build folder. {d.name} is not empty.")
        d.mkdir(exist_ok=True)
    for name, src in sources.items():
        with zipfile.ZipFile(src) as z:
            for entry in z.infolist():
                if entry.is_dir():
                    continue
                p = PurePosixPath(entry.filename)
                if p.is_absolute() or '..' in p.parts or any(k in str(p) for k in (':', '\\')):
                    raise ValueError('unexpected archive name')
                if name.startswith('Python '):
                    dest = runtime / p
                    if p.name == 'LICENSE.txt':
                        dest = notices / 'Python-LICENSE'
                elif name.startswith('FFmpeg'):
                    if p.name == 'LICENSE':
                        dest = notices / 'FFmpeg-GPL-3.0'
                    elif p.name == 'README.txt':
                        # Names the source commit and the exact versions of the linked libraries.
                        dest = notices / 'FFmpeg-README.txt'
                    elif p.name in ('ffmpeg.exe', 'ffprobe.exe') and p.parent.name == 'bin':
                        dest = tools / p.name
                    else:
                        continue
                else:
                    # Keep original notices and metadata intact. No tests or input fixtures.
                    if 'tests' in p.parts or '__pycache__' in p.parts or p.name == 'RECORD':
                        continue
                    dest = runtime / 'Lib' / 'site-packages' / p
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(entry) as rf, dest.open("xb") as wf:
                    shutil.copyfileobj(rf, wf, 1 << 20)
    (runtime / 'python313._pth').write_text("python313.zip\n.\nLib/site-packages\n", encoding="ascii")

TEST_CODE = r"""
import sys
import io, json, os, sqlite3, ctypes, http.server, socket, pathlib, ssl
from PIL import Image, ImageDraw, ImageFont
import PIL, numpy as np
from pathlib import Path
rt = Path(sys.executable).resolve().parent
assert sys.flags.isolated and sys.flags.utf8_mode and sys.dont_write_bytecode
assert all(Path(p).resolve().is_relative_to(rt) for p in sys.path)
assert sys.version_info[:3] == (3,13,17)
assert np.__version__ == '2.3.5' and PIL.__version__ == '13.0.0'
db = sqlite3.connect(':memory:')
assert db.execute('select 1').fetchone() == (1,)
assert np.array_equal(np.dot([1.,2.], [3.,4.]), 11.)
img = Image.new('RGB', (240,135), (255,211,10))
ImageDraw.Draw(img).rectangle((40, 50, 180, 90), fill=(182, 88, 105))
for kind in ['JPEG','PNG','WEBP']:
    f = io.BytesIO()
    img.save(f, kind)
    f.seek(0)
    im = Image.open(f)
    im.load()
    assert im.size == img.size
# Trace all DLLs loaded by this process. The clean runtime must not rely on another app.
W = ctypes.WinDLL('kernel32')
from ctypes import wintypes as wt
W.GetCurrentProcess.restype = wt.HANDLE
W.K32EnumProcessModules.argtypes = [wt.HANDLE,ctypes.POINTER(wt.HMODULE),wt.DWORD,ctypes.POINTER(wt.DWORD)]
W.K32GetModuleFileNameExW.argtypes = [wt.HANDLE,wt.HMODULE,wt.LPWSTR,wt.DWORD]
arr = (wt.HMODULE * 4096)()
sz = wt.DWORD()
proc = W.GetCurrentProcess()
assert W.K32EnumProcessModules(proc,arr,ctypes.sizeof(arr),ctypes.byref(sz))
assert sz.value <= ctypes.sizeof(arr)
ret = {'Python':sys.version.split()[0], 'Pillow':PIL.__version__, 'NumPy':np.__version__, 'SQLite':sqlite3.sqlite_version, 'bundled':0,'os':0,'outside':[]}
for mod in arr[:sz.value//ctypes.sizeof(wt.HMODULE)]:
    b = ctypes.create_unicode_buffer(32768)
    assert W.K32GetModuleFileNameExW(proc,mod,b,len(b))
    path = Path(b.value).resolve()
    if path.is_relative_to(rt):
        ret['bundled'] += 1
    elif path.is_relative_to(Path(os.environ['SystemRoot']).resolve()):
        ret['os'] += 1
    else:
        ret['outside'].append(path.name)
assert not ret['outside'], ret['outside']
print(json.dumps(ret))
"""

def invoke(exe, *args, data=None):
    root = os.environ['SystemRoot']
    env = {'SystemRoot':root, 'PATH':str(Path(root) / 'System32'), 'WINDIR':root,
           'PYTHONPATH':'Z:\\ignored', 'PYTHONHOME':'Z:\\ignored', 'OPENBLAS_NUM_THREADS':'1'}
    return subprocess.run([str(exe),*args], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          cwd=ROOT, env=env, timeout=45, creationflags=subprocess.CREATE_NO_WINDOW, check=True)

def test():
    rt = ROOT / 'runtime'
    tools = ROOT / 'tools'
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        check = Path(tmp) / 'verify.py'
        check.write_text(TEST_CODE,encoding='utf-8')
        stats = invoke(rt / 'python.exe','-I','-B','-X','utf8',str(check)).stdout.decode().strip()
        print(stats)
        invoke(rt / 'pythonw.exe','-I','-B','-X','utf8',str(check))
    for exe in ('ffmpeg.exe', 'ffprobe.exe'):
        result = invoke(tools / exe, '-version').stdout.decode()
        assert '--enable-gpl' in result and '--enable-nonfree' not in result and 'version 9.1-' in result
        print(result.splitlines()[0])
        if exe == 'ffmpeg.exe':
            conf = result.splitlines()[2]
        assert 'either version 3' in invoke(tools / exe, '-L').stdout.decode()
    sample = invoke(tools / 'ffmpeg.exe','-hide_banner','-nostdin','-v','error','-protocol_whitelist','pipe',
                    '-f','lavfi','-i','color=blue:size=32x32:duration=0.2:rate=5','-frames:v','1','-c:v','mjpeg',
                    '-f','image2pipe','pipe:1').stdout
    assert sample.startswith(b'\xff\xd8\xff')
    probe = invoke(tools / 'ffprobe.exe','-v','error','-show_entries','stream=width,height',
                   '-of','csv=p=0','-protocol_whitelist','pipe','-f','mjpeg','pipe:0', data=sample)
    assert probe.stdout.strip() == b'32,32'
    print('Single-frame JPEG in-memory pipe, dimensions verified.')
    return stats, conf

def report(stats, conf):
    notes = ROOT / "notices"
    notice = """# INKing Studio 第三方组件与许可

安装包里带了四个第三方组件，程序文件都取自各自发布者的压缩包，没有改动。INKing Studio 自己的代码按 GPL-3.0 开源，版权声明、附加条款和许可全文见安装包里的 LICENSE.txt。这里说明的是第三方组件。

## 组件和许可

- [CPython 3.13.17](https://www.python.org/downloads/release/python-31317/)（Windows embeddable x64）：PSF 许可，全文见 Python-LICENSE。只改了搜索路径配置 python313._pth。
- [NumPy 2.3.5](https://pypi.org/project/numpy/2.3.5/)：BSD 许可，和随附计算库的许可一起放在 runtime/Lib/site-packages/numpy-2.3.5.dist-info/LICENSE.txt。去掉了测试目录。
- [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/)：MIT-CMU 许可，和随附图像编解码库的许可一起放在 runtime/Lib/site-packages/pillow-13.0.0.dist-info/licenses/LICENSE。
- [FFmpeg 和 ffprobe 9.1](https://www.gyan.dev/ffmpeg/builds/)（Essentials 构建）：GPL v3 或更高版本，全文见 FFmpeg-GPL-3.0。INKing Studio 把它们当作独立的命令行程序调用。

## 获取 FFmpeg 源码

FFmpeg 按 GPL 分发，你有权取得这份程序对应的源码。下面的地址都可以免费下载：

- FFmpeg 9.1 源码包：https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz
  - SHA-256：1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433
- 构建所用的提交，也就是官方标签 n9.1：https://github.com/FFmpeg/FFmpeg/commit/74e4393595
- x264 源码：https://code.videolan.org/videolan/x264
- x265 源码：https://bitbucket.org/multicoreware/x265_git
- 构建者的说明：https://www.gyan.dev/ffmpeg/builds/

FFmpeg 静态链接了其他开源库，名称和准确版本列在 FFmpeg-README.txt 末尾。构建参数附在本文最后。把安装包转发给别人时，请连同这份说明一起给，不要删掉许可文件。

参考：[FFmpeg 许可说明](https://www.ffmpeg.org/legal.html)、[GPL v3 第 6 节](https://www.gnu.org/licenses/gpl-3.0.en.html#section6)。

## 下载来源和校验值

打包时按下面的 SHA-256 核对压缩包。安装后每个文件的校验值见 runtime-sha256.md。

"""
    for name, (url, sha) in PACKAGES.items():
        notice += f"- [{name}]({url})\n  - {sha}\n"
    notice += "\n## FFmpeg 构建参数\n\n```\n" + conf + "\n```\n"
    (notes / 'THIRD-PARTY.md').write_text(notice, encoding='utf-8')
    report = """# 本机构建验证

运行检查使用空白 Python 搜索配置和仅含 Windows 系统目录的 PATH。Python 与无窗口 Python 分别执行了 SQLite 内存查询、NumPy 运算，以及 JPEG、PNG、WebP 内存编解码。

以下记录列出 Python 进程在该测试时实际加载的随包模块数、系统模块数和包外非系统模块名。

```json
""" + stats + """
```

FFmpeg 对内存构造的纯色画面编码出一帧 JPEG，ffprobe 通过管道读回 32 × 32 尺寸。媒体工具版本、配置与授权信息检查通过。该检查不涉及真实作品，不证明其他实体机器已经通过。
"""
    (notes / 'runtime-check.md').write_text(report, encoding='utf-8')
    output = notes / 'runtime-sha256.md'
    files = sorted(f for d in ['runtime','tools','notices'] for f in (ROOT/d).rglob('*') if f.is_file() and f != output)
    data = "# 离线运行组件 · SHA-256\n\n```\n"
    for p in files:
        data += f"{digest(p)}  {p.relative_to(ROOT).as_posix()}\n"
    output.write_text(data + "```\n", encoding='utf-8')
    print(len(files), 'files hashed')

def clear_downloads():
    if not CACHE.exists():
        return
    for url, sha in PACKAGES.values():
        p = CACHE / url.rsplit('/',1)[-1]
        if p.is_file() and p.resolve().parent == CACHE and digest(p) == sha:
            p.unlink()
    CACHE.rmdir()

if __name__ == '__main__':
    opts = argparse.ArgumentParser()
    opts.add_argument('--resume',action='store_true', help='Skip the download, re-run the checks and rewrite the notices.')
    opts.add_argument('--check',action='store_true', help='Only run isolated verification, no new notices or downloads.')
    args = opts.parse_args()
    if not args.resume and not args.check:
        extract(acquire())
    try:
        versions, cfg = test()
    except subprocess.CalledProcessError as exc:
        print(exc.stderr.decode("utf-8", errors="replace"))
        raise
    if not args.check:
        report(versions, cfg)
        clear_downloads()
