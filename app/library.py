"""Local indexes. Nothing under imported roots is ever written."""
import re, json, os, stat, hashlib, secrets, subprocess, ctypes, threading, time
from datetime import datetime
from pathlib import Path
from studio import check, local, pathcheck, goodtime, boxcheck, STAMP, dumps, fingerprint, MOVIE, IMAGE, SOUND, TEXT
import shelf
PARTS=('tracks','objects','points')
def h(value):return hashlib.sha256(value.encode()).hexdigest()[:24]
def walk(folder):
    root=local(folder)
    todo=[root]
    while todo:
        f=todo.pop()
        try:
            with os.scandir(f) as files:
                for entry in files:
                    if entry.name.startswith(('.','~')) or entry.name.lower() in shelf.SKIP:continue
                    if entry.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:continue
                    if entry.is_dir(follow_symlinks=False):todo.append(Path(entry.path))
                    elif entry.is_file(follow_symlinks=False):yield Path(entry.path)
        except (PermissionError,FileNotFoundError):continue
def namecheck(value):
    check(isinstance(value,str) and 0<len(value.strip())<=80 and not re.search(r'[\x00-\x1f\\/:*?"<>|]',value),'请填写有效名称，最多 80 字')
    return value.strip()
def load(f):
    check(local(f).stat().st_size<8_000_000,'清单过大')
    obj=json.loads(f.read_text('utf-8-sig'))
    check(isinstance(obj,dict),'清单需要 JSON 对象')
    return obj
def sample(path):
    # Match quick candidates, then require a separate confirmation. This is not a full-file digest.
    with path.open('rb') as f:
        raw=f.read(65536)
        f.seek(max(0,path.stat().st_size-65536))
        return hashlib.sha256(raw+f.read(65536)).hexdigest()
def workspace(s,p):
    avoid=[s.BASE.parent,s.PROFILE,Path(os.environ['WINDIR'])]+([Path(os.environ['INK_INSTALL'])] if os.environ.get('INK_INSTALL') else [])
    check(not any(p==z or p.is_relative_to(z) or z.is_relative_to(p) for z in avoid),'请选择独立的工程位置，避开应用、资料库和系统目录')
def inspect(s,raw):
    p=local(str(raw).strip().strip('"').rstrip('\\/'))
    workspace(s,p)
    single=p.is_file()
    check(not single or p.suffix.lower()[1:] in MOVIE,'请选择视频文件或工程目录')
    files=[p] if single else walk(p)
    stats={};total=0;names=[];digest=hashlib.sha256()
    for i,f in enumerate(files):
        check(i<50000,'目录超过五万项，请选择更小的工程目录')
        k=shelf.FORMATS.get(f.suffix[1:].lower(),'其他')
        stats[k]=stats.get(k,0)+1
        total+=f.stat().st_size
        if f.suffix[1:].lower() in MOVIE and len(names)<24:names.append(str(f.relative_to(p)) if not single else p.name)
        digest.update((str(f)+fingerprint(f)).encode())
    k=sample(p) if single else sample(p/'studio.json') if (p/'studio.json').is_file() and local(p/'studio.json') else None
    return dict(path=str(p),single=single,name=p.stem if single else p.name,counts=stats,bytes=total,videos=names,manifest=bool(not single and k),signature=digest.hexdigest(),sample=k)
def rowset(s):
    with s.db() as c:return [json.loads(x[0]) for x in c.execute('select body from libraries order by rowid desc')]
def write(s,r):
    with s.db() as c:c.execute('insert into libraries values (?,?) on conflict(id) do update set body=excluded.body',(r['id'],dumps(r)))
    shelf._cache=None
def get(s,pid):
    r=next((x for x in rowset(s) if x['id']==pid),None)
    check(r,'工程已断开，请刷新')
    return r
def create(s,data):
    name=namecheck(data['name'])
    parent=local(data.get('parent') or s.NEW)
    if parent!=s.NEW:workspace(s,parent)
    check(not any(parent.is_relative_to(z) for z in s.ROOTS),'不允许在已导入目录里写入')
    folder=local(parent/name,False)
    check(not folder.exists(),'同名项目已存在')
    pid='new'+secrets.token_hex(8)
    folder.mkdir()
    (folder/'studio.json').write_text(dumps(dict(schema=1,id=pid,name=name,created=STAMP())),encoding='utf-8')
    r=dict(id=pid,name=name,path=str(folder),single=False,createdHere=True)
    write(s,r)
    return dict(folder=str(folder),id=pid)
def parts(meta,folder,target,source):
    def ref(value,ext):
        check(isinstance(value,str) and value and not Path(value).drive and not Path(value).root,'工程内请用相对路径')
        p=pathcheck(folder/value,ext)
        check(p.is_relative_to(folder),'超出当前工程')
        return str(p)
    for k in PARTS:
        for a in meta.get(k,[]):
            check(isinstance(a,dict) and goodtime(a['start']) and goodtime(a['end']) and a['end']>a['start'] and isinstance(a['label'],str),'镜头起止或名称无效')
            item={key:a[key] for key in ['start','end','label','detail','line','track','shot','review','charIndex'] if key in a}
            item.update(source=ref(a['source'],TEXT) if a.get('source') else str(source),v=namecheck(a.get('version') or target['latest']))
            item.setdefault('track',dict(tracks='镜头',objects='物件',points='复核点')[k])
            if a.get('asset'):item['asset']=ref(a['asset'],MOVIE|IMAGE|SOUND)
            if k=='objects':
                item.update(id=namecheck(a['id']),box=a['box'],keyboxes=a.get('keyboxes',[]))
                boxcheck(item['box']);last=-1
                for b in item['keyboxes']:
                    check(goodtime(b['time']) and b['time']>last)
                    boxcheck(b['box']);last=b['time']
            target[k].append(item)
def build(s,r,warnings):
    pid=r['id'];entry=Path(r['path']);one=r['single']
    folder=s.HOME/'Singles'/pid if one else entry
    if one:
        folder.mkdir(parents=True,exist_ok=True)
    p=dict(id=pid,entry=str(entry),single=one,folder=str(folder),name=r['name'],createdHere=r.get('createdHere',False),latest='未出片',base='',withdrawn=[],media=[],objects=[],tracks=[],points=[],evidence='本人登记 · 原件只读',status='等待重连',offline=True)
    # 已经转成剪辑工程的旧审片工程，首页不再列，素材库还用它。没转成的首页会提示重连原件再试
    if r.get('merged'):p['merged']=r['merged']
    if r.get('merge_failed'):p['mergeFailed']=True
    try:
        local(entry)
        if entry.is_file()!=one:return p
    except (OSError,ValueError):return p
    p['offline']=False
    mfile=folder/'studio.json'
    meta={}
    if not one and mfile.exists():
        try:
            meta=load(mfile)
            check(meta.get('schema',1)==1,'工程格式版本不支持')
            p['source']=str(mfile)
        except Exception:meta={};warnings.append(p['name']+' · studio.json 未能读取，仅列本地文件')
    spec={}
    for a in meta.get('media',[]) if isinstance(meta.get('media'),list) else []:
        if not isinstance(a,dict) or not isinstance(a.get('path'),str):continue
        spec[str(Path(a['path'])).casefold()]=a
    files=[entry] if one else walk(folder)
    media=[]
    fullFps=next((meta[k] for k in ('fps','songFps') if goodtime(meta.get(k)) and meta[k]>0),None)
    for f in files:
        if f.suffix[1:].lower() not in MOVIE:continue
        rel=f.name if one else str(f.relative_to(folder))
        if not f.stat().st_size:continue
        key='single' if one else rel.casefold()
        a=spec.get(rel.casefold(),{})
        override=r.get('tags',{}).get(key,{})
        inferred=re.search(r'(?i)(?<![a-z])V(\d{1,5})(?!\d)',f.stem)
        v=namecheck(override.get('version') or a.get('version') or ('V'+inferred[1] if inferred else '待标-'+h(key)[:5]))
        branch=namecheck(override.get('branch') or a.get('branch') or '主线')
        full=override.get('full',a.get('full',r.get('full',False))) is True
        spans=[]
        if not full:
            try:
                for z in a.get('map',[]):
                    check(goodtime(z['start']) and goodtime(z['end']) and goodtime(z['fullStart']) and z['end']>z['start'] and (not spans or spans[-1]['end']<=z['start']))
                    spans.append(dict(start=z['start'],end=z['end'],fullStart=z['fullStart'],source=str(mfile),label=str(z.get('label','选段'))))
            except Exception:spans=[];warnings.append(f.name+' · 无效区间，暂用片内时码')
        media.append(dict(rel=rel,key=key,fileId=h(pid+'/'+key),path=str(f),stamp=fingerprint(f),updated=datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec='seconds'),v=v,branch=branch,label=f.name,kind=str(a.get('kind') or ('快审' if full else '片段')),fullFps=fullFps,map=spans,mapDuration=spans[-1]['end'] if spans else None,full=full))
    media.sort(key=lambda m:(m['updated'],m['rel']),reverse=True)
    deny=r.get('withdrawn',meta.get('withdrawn',[]))
    p['withdrawn']=[x for x in deny if isinstance(x,str)] if isinstance(deny,list) else []
    allowed=[m['v'] for m in media if m['v'] not in p['withdrawn']]
    latest=r.get('latest',meta.get('latest',''))
    base=r.get('base',meta.get('base',''))
    p.update(media=media,latest=latest if latest in allowed else next(iter(allowed),'未出片'),base=base if base in allowed and base!=latest else '',status='等待预览' if not allowed else '待人工确认',evidence='按登记的本地工程与清单读取' if meta else '本人登记 · 文件名只作版本线索，需核对')
    if p['base']==p['latest']:p['base']=''
    if not p['base'] and not one and not latest and len(allowed)>1:
        p['evidence']+=' · 请在管理中指定当前版本与对照底版'
    if meta:
        try:parts(meta,folder,p,mfile)
        except Exception:
            for k in PARTS:p[k]=[]
            warnings.append(p['name']+' · 清单中的图层、时间或来源需要核对')
    p['activity']=[dict(kind='文件记录',ts=Path(m['path']).stat().st_mtime,version=m['v'],updated=m['updated'],path=m['path'],label='本地文件 · 修改时间',preview=True) for m in media[:16]]
    return p
def scan(s):
    import timeline
    timeline.merge_reviews(s)
    records=rowset(s)
    s.ROOTS[:]=[s.PERSONAL,s.EXPORT]+[Path(r['path']) if not r['single'] else s.HOME/'Singles'/r['id'] for r in records]
    s.SINGLES={Path(r['path']) for r in records if r['single']}
    # 导入成片建的剪辑工程，原件也算授权过的，能看缩略图；也不能在原件的文件夹里新建工程
    for r in records:
        if r.get('source'):
            src=Path(r['source'])
            if src.suffix[1:].lower() in MOVIE:s.SINGLES.add(src)
            else:s.ROOTS.append(src)
    warnings=[];items=[]
    for r in records:
        try:items.append(build(s,r,warnings))
        except Exception as e:warnings.append(r['name']+' · 工程索引暂不可用，检查清单和磁盘位置')
    byid={p['id']:p for p in items}
    prior={p['id']:p for p in (s.catalog_data or {}).get('items',[])}
    for p in byid.values():
        key=h(dumps(p));last=prior.get(p['id'],{})
        p.update(key=key,indexed=last.get('indexed') if last.get('key')==key else STAMP())
    return dict(items=list(byid.values()),warnings=warnings,home=str(s.HOME),newFolder=str(s.NEW),test=False)

def owner():
    """人正在点的 INKing Studio 窗口（Chrome 或 Edge 的应用窗口）。
    选文件的窗口由后台服务弹出，不挂在它下面就会被 Windows 压到它后面；挂上以后总在它上面。不是它就不挂。"""
    u=ctypes.windll.user32
    u.GetForegroundWindow.restype=ctypes.c_void_p
    h=u.GetForegroundWindow()
    if not h:return None
    kind=ctypes.create_unicode_buffer(64);title=ctypes.create_unicode_buffer(256)
    u.GetClassNameW(ctypes.c_void_p(h),kind,64);u.GetWindowTextW(ctypes.c_void_p(h),title,256)
    return h if kind.value=='Chrome_WidgetWin_1' and title.value.startswith('INKing Studio') else None

# ---------- 用资源管理器打开 ----------
# 资源管理器的窗口是后台服务开的，Windows 不让它抢到前面，会压在软件窗口后面。
# 人正在点软件窗口时，等资源管理器的窗口出来，借软件窗口的输入线程把它提到前面。人已经切到别的程序就不动它。
EACH=ctypes.WINFUNCTYPE(ctypes.c_bool,ctypes.c_void_p,ctypes.c_void_p)
def visible(cls):
    """开着的某一类窗口和标题，最小化的也算。"""
    u=ctypes.windll.user32;found={}
    kind=ctypes.create_unicode_buffer(64);title=ctypes.create_unicode_buffer(256)
    def each(h,_):
        u.GetClassNameW(ctypes.c_void_p(h),kind,64)
        if kind.value==cls and u.IsWindowVisible(ctypes.c_void_p(h)):
            u.GetWindowTextW(ctypes.c_void_p(h),title,256);found[h]=title.value
        return True
    call=EACH(each);u.EnumWindows(call,None)
    return found
def explorers():
    """开着的资源管理器窗口和标题。"""
    return visible('CabinetWClass')
def still_open(s):
    """软件的应用窗口还开着，最小化的也算。窗口放久了不看，浏览器会冻结或清掉里面的网页，网页就不再来连，靠这个知道窗口没关。"""
    # lockfile 在浏览器开着时才有，没有它说明这份资料库的窗口都关了。
    return (s.PROFILE/'Browser/lockfile').exists() and any(t.startswith('INKing Studio') for t in visible('Chrome_WidgetWin_1').values())
def explore(s,path,select=False):
    """用资源管理器打开文件夹；select 时打开它所在的文件夹并选中它。"""
    top=owner()
    before=explorers() if top else {}
    path=local(Path(path))
    subprocess.Popen([str(Path(os.environ['SystemRoot'])/'explorer.exe')]+(['/select,'] if select else [])+[str(path)],cwd=s.BASE)
    if top:threading.Thread(target=bring,args=(before,(path.parent if select else path).name),daemon=True,name='explore').start()
def bring(before,name,wait=8):
    """等资源管理器的窗口出来，提到前面。新开的窗口、换了标题的窗口（开成了新标签页）都算；
    过一秒半还没有，就找标题是这个文件夹名的窗口（它已经开着时资源管理器不另开）。"""
    u=ctypes.windll.user32;k=ctypes.windll.kernel32
    began=time.time();found=None
    while not found and time.time()<began+wait:
        time.sleep(.1)
        now=explorers()
        found=next((h for h,t in now.items() if before.get(h)!=t),None)
        if not found and time.time()>began+1.5 and name:found=next((h for h,t in now.items() if t.startswith(name+' - ')),None)
    # 等的时候人切到了别的程序，就不抢
    top=owner()
    if not found or not top:return
    u.PeekMessageW(ctypes.byref(ctypes.create_string_buffer(64)),None,0,0,0)  # 先有消息队列，才能接到软件窗口的输入线程上
    mine=k.GetCurrentThreadId();theirs=u.GetWindowThreadProcessId(ctypes.c_void_p(top),None)
    joined=bool(theirs and theirs!=mine and u.AttachThreadInput(mine,theirs,True))
    try:
        h=ctypes.c_void_p(found)
        if u.IsIconic(h):u.ShowWindow(h,9)
        u.BringWindowToTop(h);u.SetForegroundWindow(h)
    finally:
        if joined:u.AttachThreadInput(mine,theirs,False)

def pick(video):
    import ctypes.wintypes as w
    ptr=ctypes.c_void_p
    buf=ctypes.create_unicode_buffer(32768)
    top=owner()
    if video:
        class OFN(ctypes.Structure):
            _fields_=[('size',w.DWORD),('window',ptr),('instance',ptr),('filter',w.LPCWSTR),('custom',ptr),('maxcustom',w.DWORD),('index',w.DWORD),('file',w.LPWSTR),('maxfile',w.DWORD),('title',ptr),('maxtitle',w.DWORD),('dir',ptr),('caption',w.LPCWSTR),('flags',w.DWORD),('offset',w.WORD),('ext',w.WORD),('defext',ptr),('data',ptr),('hook',ptr),('template',ptr),('reserved',ptr),('d1',w.DWORD),('d2',w.DWORD)]
        a=OFN();a.size=ctypes.sizeof(a);a.window=top;a.filter='视频\0*.mp4;*.mov;*.webm;*.mkv;*.m4v\0\0'
        a.caption='仅选择一个本地视频';a.file=ctypes.cast(buf,w.LPWSTR);a.maxfile=len(buf);a.flags=0x1000|8|4|0x10000000
        return buf.value if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(a)) else ''
    class BROWSE(ctypes.Structure):
        _fields_=[('owner',ptr),('root',ptr),('display',ptr),('title',w.LPCWSTR),('flags',w.UINT),('callback',ptr),('param',ptr),('image',ctypes.c_int)]
    ctypes.windll.ole32.CoInitialize(None)
    try:
        b=BROWSE();b.owner=top;b.title='选择本地目录';b.flags=0x245
        call=ctypes.windll.shell32.SHBrowseForFolderW;call.restype=ptr
        pid=call(ctypes.byref(b))
        if not pid:return ''
        try:return buf.value if ctypes.windll.shell32.SHGetPathFromIDListW(ptr(pid),buf) else ''
        finally:ctypes.windll.ole32.CoTaskMemFree(ptr(pid))
    finally:ctypes.windll.ole32.CoUninitialize()
def clipboard():
    """剪贴板里的文字，没有文字就是空的。右键菜单的「粘贴」用。
    不让浏览器读：它要人先允许，还按网址记，服务每次启动换一个端口，就每次都要再问。"""
    u=ctypes.windll.user32;k=ctypes.windll.kernel32;ptr=ctypes.c_void_p
    u.GetClipboardData.restype=k.GlobalLock.restype=ptr;k.GlobalSize.restype=ctypes.c_size_t
    # 别的程序正占着就打不开，等它放手。
    for _ in range(25):
        if u.OpenClipboard(None):break
        time.sleep(.02)
    else:check(False,'剪贴板正被别的程序占着，请按 Ctrl+V 粘贴')
    try:
        data=ptr(u.GetClipboardData(13))    # 13 是 CF_UNICODETEXT
        at=k.GlobalLock(data)
        if not at:return ''
        try:return ctypes.wstring_at(at,k.GlobalSize(data)//2).split('\0')[0].replace('\r\n','\n')
        finally:k.GlobalUnlock(data)
    finally:u.CloseClipboard()

# ---------- 彻底删除剪辑工程 ----------
# 工程文件夹整个删掉，不进回收站，再从项目页移除。原件在工程文件夹外面的不动；在里面的（旧审片工程就地转的）先列给人看。
def contents(s,r):
    """删之前给人看的：工程文件夹在不在、多大、里面有哪些导出的成片和别的文件。key 跟着这些文件变，人看过的和删的要是同一批。"""
    import timeline as T
    check(r.get('edit'),'只有剪辑工程能彻底删除')
    raw=Path(r['path'])
    out=dict(id=r['id'],folder=str(raw),source=None)
    if not raw.exists():return dict(out,exists=False,key='gone')
    folder=local(raw)
    check(folder.is_dir() and ((folder/'timeline.json').is_file() or T.home(folder).is_dir()),'这个位置不像剪辑工程文件夹，不删')
    keep=[s.PROFILE,s.HOME,s.NEW,s.CACHE,s.PERSONAL,s.EXPORT,s.BASE.parent,Path.home(),Path(os.environ['WINDIR'])]+([Path(os.environ['INK_INSTALL'])] if os.environ.get('INK_INSTALL') else [])
    check(folder!=Path(folder.anchor) and not any(z.is_relative_to(folder) for z in keep),'工程文件夹里有应用、资料库或系统目录，不删')
    check(not any(folder.is_relative_to(z) for z in (s.BASE.parent,s.PERSONAL,s.EXPORT)),'工程文件夹在应用或资料库的目录里，不删')
    other=next((x for x in rowset(s) if x['id']!=r['id'] and Path(x['path']).is_relative_to(folder)),None)
    check(not other,f'工程文件夹里还有别的工程「{other and other["name"]}」，先把它移走再删')
    exports=[];others=[];size=0;count=0;todo=[folder]
    while todo:
        try:
            with os.scandir(todo.pop()) as files:
                for e in files:
                    st=e.stat(follow_symlinks=False);rel=Path(e.path).relative_to(folder)
                    link=st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    if not link and e.is_dir(follow_symlinks=False):todo.append(Path(e.path));continue
                    # 链接只挪链接本身，不进去
                    count+=1;size+=0 if link else st.st_size
                    top=rel.parts[0].casefold()
                    if top=='.inking' or len(rel.parts)==1 and top in ('timeline.json','studio.json'):continue
                    (exports if top=='exports' else others).append((str(rel),st.st_size))
        except OSError as e:check(False,f'读不了 {e.filename}，没有删')
    exports.sort();others.sort()
    inside={str(Path(p).relative_to(folder)) for p in T.imports(folder) if Path(p).is_relative_to(folder)}
    source=r.get('source')
    if source and Path(source).is_relative_to(folder):source=None
    key=hashlib.sha256(dumps([exports,others]).encode()).hexdigest()[:24]
    return dict(out,exists=True,bytes=size,files=count,exports=[a for a,_ in exports],others=[a for a,_ in others],originals=sorted(x for x in inside if x in {a for a,_ in others}),source=source,key=key)
def erase(folder):
    """永久删除工程文件夹，不进回收站。先在同一个位置改个名：里面有文件正被占用时改名就失败，什么都没删。
    改名成功再逐个删，只读文件去掉只读再删，文件夹里的链接和挂接点只删链接本身。返回删不掉、还留着的位置。"""
    import shutil
    gone=folder.with_name('.inking-delete-'+secrets.token_hex(4))
    try:folder.rename(gone)
    except OSError:check(False,'没有删：文件夹正被占用或没有权限。关掉正在播放的画面和打开的文件后再试')
    def retry(func,path,exc):
        try:os.chmod(path,stat.S_IWRITE);func(path)
        except OSError:pass
    shutil.rmtree(gone,onexc=retry)
    return str(gone) if gone.exists() else None
def delete(s,d):
    import render, timeline as T
    r=get(s,d.get('id'))
    look=contents(s,r)
    check(d.get('key')==look['key'],'工程文件夹里的文件有变化，请重新确认')
    left=None
    if look['exists']:
        folder=Path(look['folder'])
        check(render.drop(folder),'这个工程的预览或导出还没停下，请稍后再试')
        with T.lock(folder):left=erase(folder)
    with s.lock:
        with s.db() as c:
            c.execute('delete from libraries where id=?',(r['id'],))
            c.execute('delete from state where id=?',('edit-'+r['id'],))
        shelf._cache=None
        s.scan(True)
    return dict(ok=True,erased=look['exists'],left=left)
def action(s,name,d):
    if name=='pick':return dict(path=pick(d.get('video')))
    if name=='clipboard':return dict(text=clipboard())
    if name=='contents':return contents(s,get(s,d.get('id')))
    if name=='delete':return delete(s,d)
    if name=='preview':return inspect(s,d['path'])
    if name=='reveal':
        if d.get('id'):
            folder=Path(get(s,d['id'])['path'])
            if folder.is_file():folder=folder.parent
            check(folder.is_dir(),'工程文件夹不在原来的位置了')
        else:folder={'exports':s.EXPORT,'home':s.HOME,'new':s.NEW,'notices':s.BASE.parent/'notices'}[d['where']]
        if s.TEST:return dict(ok=True,path=str(folder))
        explore(s,folder)
        return dict(ok=True)
    with s.lock:
        if name=='create':result=create(s,d)
        elif name=='register':
            v=inspect(s,d['path'])
            check(v['signature']==d['signature'],'文件已变化，请重新预览')
            check(not any(r['id']!=d.get('id') and Path(r['path'])==Path(v['path']) for r in rowset(s)),'位置已登记')
            if d.get('id'):
                r=get(s,d['id'])
                check(r['single']==v['single'],'请选择同类位置')
                if r.get('sample'):check(r['sample']==v['sample'],'文件首尾样本不同，建议独立导入')
                before=r['path'];after=v['path']
                r.update(path=after,createdHere=False)
                # 没转成剪辑工程的旧审片工程，重连以后再转一次
                r.pop('merge_failed',None)
                with s.db() as c:
                    row=c.execute('select body from state where id=?',('edit-'+r['id'],)).fetchone()
                    if row:
                        val=row[0].replace(dumps(before)[1:-1],dumps(after)[1:-1])
                        c.execute('update state set body=? where id=?',(val,'edit-'+r['id']))
            else:r=dict(id='p'+secrets.token_hex(8),name=namecheck(d['name']),path=v['path'],single=v['single'],sample=v['sample'],full=v['single'] and bool(d.get('full')))
            write(s,r);result=dict(id=r['id'])
        elif name=='unlink':
            r=get(s,d['id'])
            with s.db() as c:c.execute('delete from libraries where id=?',(r['id'],))
            shelf._cache=None;result=dict(ok=True)
        elif name=='versions':
            r=get(s,d['id'])
            p=next(p for p in s.scan()['items'] if p['id']==r['id'])
            check(d['key']==p['key'],'资料已更新，请重开')
            media={m['key']:m for m in p['media'] if m.get('key')}
            tags={};deny=[];latest=base=''
            for i,a in enumerate(d['rows']):
                key=a['key'];check(key in media)
                version=namecheck(a['version'])
                tags[key]=dict(version=version,branch=namecheck(a['branch']),full=bool(a['full']))
                if a['withdrawn']:deny.append(version)
                if i==d['latest']:latest=version
                if i==d['base']:base=version
            check(not latest or latest not in deny,'当前版本不可撤审，请先选其他版本')
            check(not base or base!=latest and base not in deny,'对照底版需独立且未撤审')
            check(set(media)==set(tags),'文件清单已变，请重开')
            r.update(tags=tags,withdrawn=sorted(set(deny)),latest=latest,base=base)
            write(s,r);result=dict(id=r['id'])
        else:check(False)
        s.scan(True)
        return result
