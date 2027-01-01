"""Stage a local build from the isolated application tree. Never ships development sources or profiles."""
import hashlib,os,subprocess,sys,shutil,tempfile
from pathlib import Path
base=Path(__file__).resolve().parents[1]
os.chdir(base)
tag=(base/'app/VERSION').read_text(encoding='utf-8').strip()
if sys.argv[1:] not in ([],['--local']):sys.exit('用法：release.py [--local]')
# --local：自己反复试装用，可以盖掉同号的已装版本。文件名带 -local，不要发布。
local=sys.argv[1:]
name='INKing-Studio-'+tag+('-local' if local else '')+'-win-x64.exe'
dest=base/'dist'/name
def run(*args):
    subprocess.run([sys.executable,'-I','-B','-X','utf8',*args],check=True)
def main():
    if not (base/'build/deps/runtime/python.exe').is_file():
        sys.exit('缺少依赖，请先运行 python -I -B -X utf8 packaging/runtime.py')
    # 说明文件每次重新生成，改了 runtime.py 里的文字不会漏进旧内容。
    run('packaging/runtime.py','--resume')
    stage=Path(tempfile.mkdtemp(prefix='clean-',dir=base/'build'))
    for entry in ('runtime','tools','notices'):
        shutil.copytree(base/'build/deps'/entry,stage/entry)
    shutil.copytree(base/'app',stage/'app',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for f in ('使用说明.md','接入示例.md','Agent剪辑指南.md'):
        (stage/'docs').mkdir(exist_ok=True)
        shutil.copyfile(base/'docs'/f,stage/'docs'/f)
    # 软件里「软件许可」打开的就是这份：先是版权声明和附加条款，再是 GPL-3.0 全文。
    (stage/'LICENSE.txt').write_bytes((base/'NOTICE.md').read_bytes()+'\r\n## 许可全文\r\n\r\n'.encode('utf-8')+(base/'LICENSE').read_bytes())
    run('tests/audit_package.py',str(stage))
    run('packaging/build_setup.py','--payload',str(stage),'--version',tag,'--out',str(dest),*local)
    digest=hashlib.sha256(dest.read_bytes()).hexdigest()
    report=['# 本机构建记录','',name,'',str(dest.stat().st_size)+' bytes','','SHA-256　'+digest,'','本次从空目录组装。构建输入 '+stage.name+'。尚未签名。','','## 源码和文档指纹','']
    for root in [stage/'app',stage/'docs',base/'packaging']:
        for f in sorted(root.rglob('*')):
            if not f.is_file() or f.suffix in ('.pyc','.exe'):continue
            report.append('- `'+str(f.relative_to(root.parent))+'`　'+hashlib.sha256(f.read_bytes()).hexdigest())
    (base/'tests/evidence/构建记录.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    print(dest,digest,flush=True)
if __name__=='__main__':main()
