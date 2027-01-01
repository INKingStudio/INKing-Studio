"""Local-only static release audit. This developer tool must stay outside the payload."""
from __future__ import annotations
import argparse
import base64
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import html
import io
import ipaddress
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from urllib.parse import unquote, unquote_to_bytes, urlsplit
import zipfile

REPORT = Path(__file__).resolve().parent / 'evidence' / '发行检查.md'
# 四个第三方组件全部文件的指纹。换组件版本时，用检查输出的新值替换。
PIN_COMPONENTS = '4b444c1f988cd4575578bd456227b432a36af112c3e02c837b0dc5acf278e193'
# 打包时生成的说明，内容随文字和电脑环境变化，不计入上面的指纹。
GENERATED = {'notices/THIRD-PARTY.md','notices/runtime-check.md'}
# crimson-editor.css 里内嵌的工具图标：剪辑页的「箭头」和播放条的齿轮。增减或改动图标时两项一起改。
ICON_COUNT = 2
PIN_ICONS = 'd3500787064b9fa5a2457f6a0be59e167a368b6a8ad9da28a9225667f78833aa'
ASSETS = {
    'app/web/grain.svg':'127266425ae06831f05a57c21a2a7c74e9fb3fbb9098f9b959e403a796570872',
    # 下面三个由 design/图标/make_icons.py 生成，改了图标就用它打印的新值替换。
    'app/web/ink-mark.svg':'96cc5e930b4974310a3c3f0bad64ad8a6c51b26d45b1c47cb116847e194b9b1f',
    'app/web/favicon.ico':'7dbcb0e8c460fc0b10ade350b11b1b7bacbb5bb424f789e82b15618caa8c1511',
    'app/app.ico':'744a71f223c4c7418ebdef406a054bad389559042fdab4476ce06d8379db9560',
}
APP_FILES = {'app/'+n for n in 'VERSION agent.py analyze.py library.py render.py server.py shelf.py studio.py timeline.py'.split()}
APP_FILES |= {'app/web/'+n for n in (
    'app.js clips.js common.js crimson-editor.css cut.css cut.js crimson.css '
    'features.js index.html keys.js lanes.js main.css menu.js panes.js pick.js '
    'prefs.js rail.js sheet.js shelf.css shelf.js shell.css shell.js spans.js stage.js start.js steps.js '
    'talk.css talk.js transport.js '
    'versions.css versions.js').split()}
REQUIRED = set(ASSETS) | {'app/VERSION','app/server.py','app/studio.py','app/library.py','app/web/index.html','app/web/app.js'}
OWN_LICENSE = 'LICENSE.txt'
DEPENDENCY_DIRS = ('runtime/','tools/','notices/')
MANIFEST = 'notices/runtime-sha256.md'
LICENSES = {
    'notices/FFmpeg-GPL-3.0','notices/FFmpeg-README.txt','notices/Python-LICENSE','notices/THIRD-PARTY.md',
    'runtime/Lib/site-packages/numpy-2.3.5.dist-info/LICENSE.txt',
    'runtime/Lib/site-packages/pillow-13.0.0.dist-info/licenses/LICENSE',
}
DATAFILE = re.compile(r'(?:^|/)(?:\.git|\.env|node_modules|__pycache__|profiles?|backups?|sessions?|cookies?|logs?|cache|exports?|drafts?)(?:/|$)|\.(?:db|bak|db3|sqlite3?|sql|key|pem|pfx|kdbx|lnk|url|log|har|srt|ass|lrc|psd|aep|prproj|blend|flp|wav|ogg|flac|mp3|m4a|mov|avi|mkv|webm|jpe?g|png|webp|bmp|gif|tiff?|mp4|pyc|bat|vbs|cmd|ps1|reg|csv|jsonl)(?:-(?:wal|shm|journal))?$',re.I)
ART_TITLE = re.compile(r'private-fixture|sample-private-project',re.I)
SECRET = re.compile(r'-----BEGIN (?:[A-Z\d ]+ )?PRIVATE KEY-----|\b(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-)[A-Za-z0-9_\-]{16,}|AKIA[A-Z0-9]{16}|(?i:\b(?:token|api[_-]?key|access[_-]?key|password|secret|authorization|bearer)\b[\s"\x27:=>]{1,12}[a-z0-9+_\-./]{20,})')
PERSONAL = re.compile(r'(?<![\w])[\w.+\-]+@[\w.\-]+\.[a-z]{2,}\b|(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\w)[A-Za-z]:[\\/](?![\\/])|file:///|(?i:[\\/]AppData[\\/]|[\\/]Users[\\/][^\\/\s]+[\\/])', re.I)
URL = re.compile(r'(?i)\b(?:https?|wss?|ftp)://[a-z\d.\-_\[\]:]+(?:/[^\s"<>)}\x27]*)?')
IP = re.compile(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])|(?<!\w)::1(?!\w)')
URI = re.compile(r'data:([a-z\d.+/\-]+)((?:;[a-z\d.+\-_=]+)*),([^\s"\x27<>)]{4,})',re.I)
NAMESPACE = 'http://www.w3.org/2000/svg'
TERMS = ['private-fixture', 'sample-private-project']
for k in ('USERPROFILE','COMPUTERNAME'):
    u = os.getenv(k)
    if u and len(u) >= 5:
        TERMS.extend([u,u.replace('\\','/'),u.replace('\\','\\\\')])
BANNED = {word.encode(enc).lower() for word in TERMS for enc in ('utf-8','utf-16-le')}
BANNED |= {w.encode('gbk') for w in TERMS if not w.isascii() and len(w)>=3 and w.isalnum()}
def sha(data):
    return hashlib.sha256(data).hexdigest()

def path_id(rel):
    # Never copy the matching line, secrets or unknown user file names to the report.
    if rel in APP_FILES or rel in ASSETS or rel in LICENSES or rel in (MANIFEST,'runtime/python313.zip'):
        return rel
    clean = PurePosixPath(rel).suffix
    safe = clean if re.fullmatch(r'\.[a-z\d]{1,8}',clean,re.I) else ''
    return '待查文件-' + sha(rel.encode('utf-8'))[:12] + safe

def unsafe_path(rel):
    p = PurePosixPath(rel)
    return p.is_absolute() or '..' in p.parts or '\\' in rel or ':' in rel or any(a.startswith('.') for a in p.parts)

def inspect_files(root):
    for p in sorted(root.iterdir()):
        if p.is_symlink() or (getattr(p.lstat(),'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            yield p, 'link'
        elif p.is_dir():
            yield p, 'dir'
            yield from inspect_files(p)
        elif p.is_file():
            yield p, 'file'
        else:
            yield p, 'unknown'

class Audit:
    def __init__(self,app_only):
        self.app_only=app_only
        self.count=Counter()
        self.issues=set()
        self.hashes={}
        self.icons=[]
        self.links=defaultdict(set)
        self.ips=defaultdict(set)
        self.internal=Counter()
        self.internal_ips=Counter()
        self.manifest={}
        self.docs=[]
        self.total=0
        self.zip_bytes=0
        self.manifest_ok=False
    def flag(self,rel,reason,ln=0):
        place = path_id(rel)+(' L'+str(ln) if ln else '')
        entry = (place,reason)
        if entry not in self.issues:
            self.issues.add(entry)
            print('!',str(rel).encode('unicode_escape').decode('ascii')[:220],ln,reason)
    def inspect_rel(self,rel,is_dir=False):
        if unsafe_path(rel) or ART_TITLE.search(rel) or any(s.casefold() in rel.casefold() for s in TERMS):
            self.flag(rel,'路径含禁用标记或不安全字符')
        if DATAFILE.search(rel) and rel not in ASSETS:
            self.flag(rel,'发现用户数据、外部素材或不允许的文件')
        if is_dir:
            if not rel.startswith(DEPENDENCY_DIRS) and rel not in {'tools','notices','runtime','docs','app','app/web'}:
                self.flag(rel,'目录不在发行范围')
            return
        if rel.startswith(DEPENDENCY_DIRS):
            return
        if rel in APP_FILES or rel in ASSETS or rel == OWN_LICENSE:
            return
        if re.fullmatch(r'(?:docs/)?[^/]+\.md',rel,re.I):
            self.docs.append(rel)
            return
        self.flag(rel,'文件未列入发行白名单')
    def links_text(self,rel,text):
        for match in URL.finditer(text):
            addr = match[0].rstrip('.,')
            try:
                parts = urlsplit(addr)
                host = parts.hostname
                if not host:
                    raise ValueError
            except ValueError:
                self.flag(rel,'地址格式无法识别')
                continue
            active = rel.startswith('app/')
            if active and addr != NAMESPACE and host not in {'127.0.0.1','localhost','::1'}:
                self.flag(rel,'应用源码或资源含非回环 URL',text.count('\n',0,match.start())+1)
            if addr == NAMESPACE:
                label = 'SVG 命名空间'
            elif active:
                label = '应用源码'
            elif rel.startswith('notices/'):
                label='许可与来源说明'
            else:
                label='说明文档'
            # Omit query parameters and fragments by construction.
            if active and addr != NAMESPACE:
                addr = parts.scheme + '://' + host
            if any(t.casefold() in addr.casefold() for t in TERMS) or SECRET.search(addr) or PERSONAL.search(addr):
                addr='已遮蔽待查链接'
            self.links[label].add(addr.split('?')[0].split('#')[0][:280])
        for m in IP.finditer(text):
            try:
                ip = ipaddress.ip_address(m[0])
            except ValueError:
                continue
            self.ips['应用' if rel.startswith('app/') else '文档'].add(str(ip))
            if rel.startswith('app/') and not ip.is_loopback:
                self.flag(rel,'源码含非回环 IP 字面量',text.count('\n',0,m.start())+1)
    def text(self,rel,body):
        try:
            text = body.decode('utf-8-sig')
        except UnicodeDecodeError:
            self.flag(rel,'源码或说明未使用 UTF-8 编码，需核对')
            return
        if '\0' in text:
            self.flag(rel,'文本含二进制内容')
        for i,line in enumerate(text.splitlines(),1):
            line = html.unescape(unquote(line))
            line = re.sub(r'\\u([a-fA-F\d]{4})',lambda m:chr(int(m[1],16)),line)
            if ART_TITLE.search(line):
                self.flag(rel,'含作品或旧项目专用标记',i)
            if any(mark.casefold() in line.casefold() for mark in TERMS):
                self.flag(rel,'解码后含作者、工作机或旧工程标记',i)
            if SECRET.search(line):
                self.flag(rel,'疑似密钥或凭据',i)
            if PERSONAL.search(re.sub(r'(?i)\b[0-9a-f]{64}\b','',line)):
                self.flag(rel,'疑似绝对路径或联系方式',i)
            if rel.startswith('app/') and re.search(r'(?:src|href)\s*=\s*["\x27]//|url\(\s*["\x27]?//',line,re.I):
                self.flag(rel,'疑似远程相对协议资源',i)
            if rel not in ASSETS and re.search(r'<svg(?:\s|>)',line,re.I) and 'data:image/svg' not in line:
                self.flag(rel,'未核对的内联 SVG',i)
        self.links_text(rel,text)
        for match in URI.finditer(text):
            try:
                buf = unquote_to_bytes(match[3])
                if 'base64' in match[2].lower():
                    buf = base64.b64decode(buf,validate=True)
                if match[1].lower() == 'image/svg+xml':
                    self.icons.append(buf)
                    self.links_text(rel,buf.decode('utf-8'))
                else:
                    self.flag(rel,'未登记的嵌入资源')
                self.raw(rel,buf,False)
            except (UnicodeError,ValueError):
                self.flag(rel,'内嵌数据解码失败')
        # Catch opaque blobs that are not introduced with an explicit data URI.
        if rel.startswith('app/') and re.search(r'[A-Za-z0-9+/]{256,}={0,2}',text):
            self.flag(rel,'长编码块需人工复查')

    def raw(self,rel,body,third=True):
        lower = body.lower()
        # 第三方文件已按组件指纹逐个核对，内容不会来自本机。上游在 GitHub 上编译，留下的路径会和 Actions 的账户同名。
        if not third and any(t in lower for t in BANNED):
            self.flag(rel,'命中本机环境、旧工程或作者标记')
        if third:
            for m in re.finditer(rb'(?:https?|wss?|ftp)://([a-z0-9][a-z0-9.\-]{2,126})',lower):
                host=m[1].decode('ascii').rstrip('.')
                if '.' in host or host=='localhost':
                    self.internal[host]+=1
            for m in re.finditer(rb'[0-9]{1,3}(?:\.[0-9]{1,3}){3}',body):
                try:
                    self.internal_ips[str(ipaddress.ip_address(m[0].decode('ascii')))]+=1
                except ValueError:
                    pass
    def archive(self,rel,body,depth=0):
        if depth > 3:
            self.flag(rel,'压缩嵌套层数超出检查上限')
            return
        try:
            with zipfile.ZipFile(io.BytesIO(body)) as arc:
                for e in arc.infolist():
                    if e.is_dir(): continue
                    self.zip_bytes += e.file_size
                    self.count['zip'] += 1
                    if self.zip_bytes > 256*1024**2 or self.count['zip']>6000:
                        self.flag(rel,'归档展开超过检查上限')
                        return
                    if unsafe_path(e.filename) or ART_TITLE.search(e.filename) or any(s.casefold() in e.filename.casefold() for s in TERMS):
                        self.flag(rel,'归档有疑似私人路径')
                    if not e.filename.endswith('.pyc') and e.filename not in {
                        'email/architecture.rst','pydoc_data/_pydoc.css','site-packages/README.txt','tomllib/mypy.ini',
                        '_pyrepl/mypy.ini','ctypes/macholib/fetch_macholib','ctypes/macholib/fetch_macholib.bat',
                        'ctypes/macholib/README.ctypes'}:
                        self.flag(rel,'标准库归档含意外文件类型')
                    buf = arc.read(e)
                    self.raw(rel,buf)
                    if buf.startswith(b'PK\x03\x04'):
                        self.archive(rel,buf,depth+1)
        except (OSError,zipfile.BadZipFile,RuntimeError,ValueError,NotImplementedError):
            self.flag(rel,'压缩归档无法完整检查')
    def examine(self,p,rel):
        size=p.stat().st_size
        if size > (160*1024**2 if rel.startswith(DEPENDENCY_DIRS) else 16*1024**2):
            self.flag(rel,'单文件超出本版预算')
            return
        body=p.read_bytes()
        self.total += len(body)
        self.hashes[rel]=sha(body)
        self.count[rel.partition('/')[0] if '/' in rel else 'docs']+=1
        if rel in ASSETS and ASSETS[rel] != self.hashes[rel]:
            self.flag(rel,'图形资源指纹异常')
        if rel == MANIFEST:
            rows=re.findall(r'^([a-f0-9]{64})  ([^\r\n]+)',body.decode('utf-8','replace'),re.M)
            self.manifest={key:value for value,key in rows}
            components=sha('\n'.join(f'{v}  {k}' for k,v in sorted(self.manifest.items()) if k not in GENERATED).encode('utf-8'))
            self.manifest_ok = components == PIN_COMPONENTS
            if not self.manifest_ok:
                self.flag(rel,'第三方组件与固定版本不一致')
                print('  组件指纹',components)
        packaged=rel.startswith(('runtime/','tools/'))
        self.raw(rel,body,packaged)
        if body.startswith(b'PK\x03\x04') or rel.endswith('.zip'):
            if rel != 'runtime/python313.zip':
                self.flag(rel,'发现未批准的归档文件')
            self.archive(rel,body)
        if (not packaged and not rel.endswith(('.ico','.mp4')) and
            not rel.startswith(('notices/FFmpeg-','notices/Python-'))):
            self.text(rel,body)
    def compare_deps(self):
        expected = set(self.manifest)|{MANIFEST}
        actual={n for n in self.hashes if n.startswith(DEPENDENCY_DIRS)}
        if not LICENSES.issubset(actual):
            self.flag(MANIFEST,'第三方许可或组件清单不全')
        if MANIFEST not in actual:
            self.flag(MANIFEST,'缺少依赖散列基线')
        for rel in sorted(actual-expected):
            self.flag(rel,'依赖目录出现未核对文件')
        for rel in sorted(expected-actual):
            self.flag(rel,'依赖缺失')
        for rel in sorted((actual & expected)-{MANIFEST}):
            if self.hashes[rel] != self.manifest[rel]:
                self.flag(rel,'依赖文件散列不一致')
    def check(self,root,extra=None):
        inputs=[(root,'app/' if self.app_only or extra else '')]
        if extra:
            inputs.append((extra,''))
        for base,prefix in inputs:
            if not base.is_dir() or base.is_symlink() or (getattr(base.lstat(),'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError('检查目录无效，或指向重解析点')
            for p,kind in inspect_files(base):
                name=prefix+p.relative_to(base).as_posix()
                if kind not in ('file','dir'):
                    self.flag(name,'禁止软链接、连接点或特殊文件')
                    continue
                self.inspect_rel(name,kind=='dir')
                if kind=='file':
                    self.examine(p,name)
        full=not self.app_only and not extra
        for rel in sorted((REQUIRED|({OWN_LICENSE} if full else set()))-self.hashes.keys()):
            self.flag(rel,'必需文件缺失')
        if len(self.icons)!=ICON_COUNT or sha(b'\n'.join(sorted(self.icons)))!=PIN_ICONS:
            self.flag('app/web/crimson-editor.css','内嵌图标与已核对集合不一致')
        if not self.app_only:
            self.compare_deps()
    def summary(self,extra):
        status='未通过' if self.issues else '所列静态检查通过'
        mode='仅应用预查' if self.app_only else ('应用与依赖分目录预查' if extra else '打包前完整载荷')
        digest=sha('\n'.join(f'{self.hashes[n]}  {n}' for n in sorted(self.hashes)).encode('utf-8'))
        lines=['# 发行检查','',f'**{mode} · {status}**','',
               f'- 本机时间 {datetime.now().astimezone().isoformat(timespec="seconds")}',
               f'- 磁盘文件 {len(self.hashes)} 个，合计 {self.total:,} 字节。额外检查归档成员 {self.count["zip"]} 个，展开 {self.zip_bytes:,} 字节。',
               f'- 应用文件 {self.count["app"]} 个。说明文档 {len(self.docs)} 份。运行时 {self.count["runtime"]} 个文件。独立媒体工具 {self.count["tools"]} 个。许可和构建记录 {self.count["notices"]} 个。',
               f'- 全体文件按相对路径排序，将小写文件 SHA-256、两个空格和相对路径用 LF 连接后取 UTF-8 SHA-256，所得指纹为 {digest}。',
               f'- 待处理 {len(self.issues)} 项。','',
               '本次只读检查传入的目录内容，不启动工作台，不访问网络，不上传样本。报告不复制命中行、凭据或未知文件原名。若有命中，可在本机命令行查阅相对位置。','',
               '## 发行边界','',
               '- 应用脚本和网页按相对路径准入。拒绝意外数据库、日志、缓存、用户配置、私人资料、未知媒体、外层归档、隐藏路径及文件系统连接点。',
               '- 对文件名、内容、归档成员以及解码后的资源查找历史项目与工作机标记。应用与说明另查常见凭据、绝对路径、联系方式、网络地址及不明内嵌资源。',
               f'- 核对 2 个几何 SVG、2 个应用图标的已审指纹。CSS 中实际解码出 {len(self.icons)} 个工具图标。',
               '- 校验值用于识别替换，不能代替著作权或品牌审核。']
        if not self.app_only:
            lines += [f'- 第三方组件按独立固定的清单校验。清单列出 {len(self.manifest)} 个文件。指纹核对{"一致" if self.manifest_ok else "失败"}。Python、Pillow、NumPy 与 FFmpeg 的许可和总表检查{"齐备" if LICENSES.issubset(self.hashes) else "缺失"}。']
        else:
            lines += ['- 本次未检查第三方依赖、媒体工具与许可。']
        lines += ['','## 发现项','']
        if self.issues:
            lines += [f'- {place} · {why}' for place,why in sorted(self.issues)]
        else:
            lines += ['上述静态规则未发现待处理项。']
        lines += ['','## 地址与链接','',
                  '应用源代码和文档中的显式网络字符串单独列示。XML 命名空间、许可链接和源码字面量自身不表示实际联网。','']
        for group,entries in sorted(self.ips.items()):
            lines.append(f'- {group}内 IP 字面量 ' + '、'.join(sorted(entries)))
        for group,entries in sorted(self.links.items()):
            for item in sorted(entries):
                lines.append(f'- {group} · '+chr(96)+item.replace(chr(96),'')+chr(96))
        if not self.app_only:
            lines += ['','### 运行时与工具内可见字符串','',
                      '以下仅按原始字符串统计，含库文档、编码器信息、测试地址和可能被识别成 IPv4 的版本号。实际依赖再与固定哈希清单比对。','',
                      f'- URL 中提取的主机名 {len(self.internal)} 种，共 {sum(self.internal.values())} 处。', 
                      '- '+ '、'.join(chr(96)+k+chr(96) for k in sorted(self.internal)),
                      f'- IPv4 形式的字符串 {len(self.internal_ips)} 种，共 {sum(self.internal_ips.values())} 处。',
                      '- '+'、'.join(chr(96)+k+chr(96) for k in sorted(self.internal_ips))]
        lines += ['','## 仍需人工处理','',
                  '- 自动规则无法保证识别全部个人信息、动态拼接的网址、图像中的文字、未登记语义和隐藏的二进制内容。运行时内置字串不能证明实际访问过网络。',
                  '- 检查对象为目录文件。生成的安装器、自解压外壳、系统浏览器行为、签名和其他真实电脑上的表现需单独验证。',
                  '- 对外分发前，仍需人工核对第三方再分发条件和标识授权。','']
        REPORT.parent.mkdir(parents=True,exist_ok=True)
        REPORT.write_text('\n'.join(lines),encoding='utf-8')
        print(mode,status,len(self.hashes),'files',len(self.issues),'findings',digest)

def main():
    parse=argparse.ArgumentParser(description=__doc__)
    parse.add_argument('root',type=Path,help='payload directory, or application directory in preview mode')
    modes=parse.add_mutually_exclusive_group()
    modes.add_argument('--app-only',action='store_true',help='preflight the app folder only')
    modes.add_argument('--deps',type=Path,help='preflight app plus a separate dependency directory')
    opts=parse.parse_args()
    audit=Audit(opts.app_only)
    try:
        audit.check(opts.root.absolute(),opts.deps.absolute() if opts.deps else None)
    except Exception as err:
        audit.flag('payload','检查未完成，错误类型 '+type(err).__name__)
        print(type(err).__name__, str(err)[:180])
    audit.summary(bool(opts.deps))
    return int(bool(audit.issues))
if __name__=='__main__':
    sys.exit(main())
