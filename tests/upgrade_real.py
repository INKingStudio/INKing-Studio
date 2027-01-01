from pathlib import Path
import os, sys, json, time, subprocess, tempfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
from install_real import LocalSession, check, digest
base=Path(__file__).resolve().parents[1]
root=Path(tempfile.mkdtemp(prefix='upgrade-',dir=base/'build/setup'))
install=root/'app'
home=root/'profile'
manager=install/'INKing Studio.exe'
version1=(base/'app/VERSION').read_text(encoding='utf-8').strip()
# Build the fixture with build_setup.py and the next patch number.
major,minor,patch=version1.split('-')[0].split('.')
version2=f'{major}.{minor}.{int(patch)+1}'
first=base/f'dist/INKing-Studio-{version1}-win-x64.exe'
second=base/'build/setup/upgrade-fixture.exe'
report=base/'tests/evidence/升级实测.md'
lines=['# 双版本安装与退回','', '受测包为完整的当前版本与同一载荷、仅提高安装器版本号的下一版测试件。测试件只在本机测试目录使用。此次检查版本切换、备份与恢复，未模拟真实跨架构数据迁移。','','- 首包 '+digest(first),'- 升级测试件 '+digest(second),'']
def cmd(exe,*args):
    subprocess.run([str(exe),*args,'--silent'],env={**os.environ,'INK_INSTALL':str(install),'INK_HOME':str(home)},creationflags=subprocess.CREATE_NO_WINDOW,timeout=100,check=True)
def openstudio(ver):
    version=(install/'current.txt').read_text(encoding='utf-8')
    check(version.startswith({'1':version1,'2':version2}[ver]+'-'))
    cmd(manager,'--quiet')
    return LocalSession(json.loads((home/'Profiles/default/running.json').read_text('ascii')))
def record(note):
    lines.append('- 通过　'+note)
    report.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(note,flush=True)
try:
    cmd(first)
    c=openstudio('1')
    pid=c.api('/api/create',{'name':'升级测试'})['id']
    key='/api/state/edit-'+pid
    initial={'rev':1,'notes':[{'frame':360,'text':'保留月轮'}]}
    c.api(key,initial)
    record('第一版新建空白工程并写入第 360 帧记录')
    cmd(second)
    c=openstudio('2')
    check(c.api(key)==initial)
    updated={'rev':2,'notes':initial['notes']+[{'frame':400,'text':'补充建议'}]}
    c.api(key,updated)
    record('运行时安装升级测试件，自动停止旧服务并保留第一版数据，追加第 400 帧记录')
    cmd(manager,'--rollback')
    c=openstudio('1')
    check(c.api(key)==initial and len(c.api('/api/catalog')['items'])==1)
    record('退回第一版，恢复配套数据库与第 360 帧记录')
    cmd(manager,'--rollback')
    c=openstudio('2')
    check(c.api(key)==updated)
    record('切回升级测试件，第 360 和 400 帧记录均保留，未将第二版意见自动合并入第一版')
    cmd(manager,'--uninstall')
    check(not install.exists() and (home/'Profiles/default/studio.sqlite3').exists())
    record('卸载两个版本，保留隔离资料库')
finally:
    if manager.is_file():cmd(manager,'--stop')
