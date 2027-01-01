"""Agent 的入口。本机的 Agent 通过它剪片，人在软件的「剪辑」页跟看。

两种用法，工具相同：
  命令行：<安装位置>\\agent.cmd <工具名> 参数=值 …   能运行命令的 Agent 都能用，不用配置。首页的接入提示词用的是这种。
  MCP：  不带参数运行时是 stdio 的 MCP 服务器。
agent.cmd 由安装器写，按 current.txt 找到当前版本，升级后路径不变。本机服务没开时会在后台启动它，没人用了它自己退出。

每个带工程编号的工具调用完，都会顺带取一次人的新意见，附在返回结果末尾。
notes 一次查遍所有工程，人说「看一下新意见」时不用先知道是哪个工程。
人在「设置」里发来的软件建议也这样附上，任何工具都带，请 Agent 帮人到 GitHub 提 issue。
"""
import base64, http.client, json, os, socket, subprocess, sys, time
from pathlib import Path

BASE=Path(__file__).resolve().parent
VERSION=(BASE/'VERSION').read_text(encoding='utf-8').strip()
def library():
    """资料库位置，和 studio.py 的 library() 一样：INK_HOME，或者 <安装位置>\\资料，
    旧资料还留在 %LOCALAPPDATA% 时用原处，从源码运行时用 %LOCALAPPDATA%\\INKing Studio。"""
    if os.environ.get('INK_HOME'):return Path(os.environ['INK_HOME']).absolute()
    local=Path(os.environ.get('LOCALAPPDATA','.'))
    root=BASE.parents[2]
    if not (root/'.inking-studio').is_file():return (local/'INKing Studio').absolute()
    mine=root/'资料'
    if not (mine/'Profiles/default/studio.sqlite3').is_file():
        for old in (local/'INKing Studio',local/'INK Studio'):
            if (old/'Profiles/default/studio.sqlite3').is_file():return old.absolute()
    return mine
LIBRARY=library()
HOME=LIBRARY/'Profiles/default'
GUIDE=BASE.parent/'docs/Agent剪辑指南.md'
MEDIA={'.mp4','.mov','.m4v','.mkv','.webm','.avi','.wav','.mp3','.flac','.m4a','.ogg','.aac','.opus','.jpg','.jpeg','.png','.webp','.bmp'}
HIDE=subprocess.CREATE_NO_WINDOW

class Failure(Exception):pass
class Closed(Failure):
    """用到一半，软件退出了。"""
    def __init__(self):super().__init__('INKing Studio 已经退出，这一步没有做完。要接着做，先问人。')

def entry():
    """调用这个文件的命令。装好的程序用安装位置的 agent.cmd，从源码运行时直接用 Python。"""
    cmd=BASE.parents[2]/'agent.cmd'
    if (BASE.parents[2]/'.inking-studio').is_file() and cmd.is_file():return [str(cmd)]
    # 服务可能由 pythonw.exe 启动，这里要用带控制台的 python.exe。
    exe=Path(sys.executable)
    if exe.name.lower()=='pythonw.exe' and exe.with_name('python.exe').is_file():exe=exe.with_name('python.exe')
    return [str(exe),'-I','-B','-X','utf8',str(BASE/'agent.py')]

def shell():
    """给提示词用的一行命令，PowerShell 写法。"""
    first,*rest=entry()
    return ' '.join([f'& "{first}"']+[f'"{x}"' if ' ' in x or '\\' in x else x for x in rest])

def mcp():
    """MCP 配置里的 command 和 args。cmd 文件不能直接当程序启动，要经过 cmd.exe。"""
    first,*rest=entry()
    if first.lower().endswith('.cmd'):return {'command':'cmd','args':['/d','/c','call',first]}
    return {'command':first,'args':rest}

class Service:
    def __init__(self):
        self.port=self.secret=None
        self.live=False     # 这次调用工具已经连上过
    def connect(self):
        """读本机服务的端口和令牌。没有在运行就返回 False。"""
        try:
            info=json.loads((HOME/'running.json').read_text('ascii'))
            self.port,self.secret=int(info['port']),info['secret']
            return True
        except (OSError,ValueError,KeyError):return False
    def running(self):
        """本机服务在不在运行。只看一眼，不启动它。"""
        try:
            if self.connect():socket.create_connection(('127.0.0.1',self.port),2).close();return True
        except OSError:pass
        return False
    def launch(self):
        """在后台启动本机服务。已经在运行就什么也不做。"""
        # 服务和这里用同一个资料库。从安装位置运行时也带上安装位置，和启动器一样。
        env={**os.environ,'INK_HOME':str(LIBRARY)}
        if (BASE.parents[2]/'.inking-studio').is_file():env['INK_INSTALL']=str(BASE.parents[2])
        subprocess.run([sys.executable,'-I','-B','-X','utf8',str(BASE/'server.py'),'--quiet'],env=env,creationflags=HIDE,timeout=60,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if not self.connect():raise Failure('INKing Studio 的本机服务没有运行')
    def call(self,method,path,body=None,timeout=900):
        met=self.live
        for attempt in (0,1):
            if self.port is None or attempt:
                up=self.connect()
                # 连上过又断开，running.json 也没了，是人退出了软件，不再把它拉起来。
                if met and not up:raise Closed()
                # 没用上过就启动它。第二次不信 running.json：服务被强行结束的话，它还留着。
                if not up or attempt and not self.live:self.launch()
            try:
                c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=timeout)
                try:
                    c.connect();met=True
                    c.request(method,path,json.dumps(body,ensure_ascii=False).encode() if body is not None else None,{'X-Local':self.secret,'X-Studio':'INK','Content-Type':'application/json'})
                    r=c.getresponse();data=json.loads(r.read() or b'{}')
                finally:c.close()
            except (ConnectionError,OSError,http.client.HTTPException):
                if attempt:raise Closed() if self.live else Failure('连不上 INKing Studio 的本机服务')
                continue
            if r.status==403 and not attempt:continue
            self.live=True
            if r.status!=200:raise Failure(data.get('error') or f'服务返回 {r.status}')
            return data

svc=Service()
get=lambda route,**q:svc.call('GET',route+('?'+'&'.join(f'{k}={quote(v)}' for k,v in q.items()) if q else ''))
post=lambda route,body,**kw:svc.call('POST',route,body,**kw)

def quote(v):
    from urllib.parse import quote as q
    return q(str(v),safe='')

def dump(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':'))

def image(path):
    return {'type':'image','data':base64.b64encode(Path(path).read_bytes()).decode('ascii'),'mimeType':'image/jpeg'}

def stamp(t):
    m,s=divmod(round(float(t),2),60)
    return f'{int(m)}:{s:05.2f}'

REPO='INKingStudio/INKing-Studio'
def suggestion_text(rows):
    """人在软件里写好、点了「发给 Agent」的建议，请 Agent 代提 issue。"""
    head=(f'人在 INKing Studio 的设置里写了 {len(rows)} 条软件建议，已经看过原文并点了「发给 Agent」，请你帮人到 GitHub 提成 issue，一条一个：\n'
          f'- 仓库是 GitHub 上的 {REPO}。能用 gh 就运行 gh issue create --repo {REPO}；不能就把标题和正文交给人，请他到这个仓库的 Issues 页面新建一条贴上提交。\n'
          '- 标题用一句话概括这条建议。正文照原文，不改写，也不要加本机路径、工程名、日志或画面，issue 是公开的。\n'
          '- 提完把 issue 链接告诉人。')
    return head+''.join(f'\n\n--- 建议 {i}（{r["at"][:16].replace("T"," ")}）---\n{r["text"]}' for i,r in enumerate(rows,1))

def suggestions():
    """取走人发来的建议。这次调用没用到本机服务时不取，免得为了它把服务拉起来。"""
    if not svc.live:return []
    try:return post('/api/timeline/suggestions',{})['suggestions']
    except Failure:return []

FULL=12   # 一条意见里最多写全几个片段，其余只写编号
SCOPE={'check':'只改这一处，同类的也检查一下','all':'勾选的同类一起改'}   # 旧意见才有

def num(v):
    return f'{v:g}' if isinstance(v,float) else json.dumps(v,ensure_ascii=False)

def where(n):
    """意见写在第几步、哪一刻，或者选了哪几段时间。"""
    text=f'第 {n["step"]} 步'
    if 'ranges' in n:text+=' '+'、'.join(f'{stamp(a)}～{stamp(b)}' for a,b in n['ranges'])
    elif 't' in n:text+=f' {stamp(n["t"])}'+(f'～{stamp(n["end"])}' if 'end' in n else '')
    if 'frame' in n:text+=f'，画面停在 {stamp(n["frame"])}'
    return text

def full(n,cid):
    """写全一个片段：编号、轨道、名字，那一刻在素材里的第几秒。"""
    r=n.get('refs',{}).get(cid)
    if not r:return cid
    return f'{cid}（{r["track"]}，{r["label"]}'+(f'，素材 {r["source"]:.2f} 秒处' if 'source' in r else '')+'）'

def spot(m):
    """框或箭头在画面上的位置。"""
    if m['type']=='rect':return '['+', '.join(f'{v:.2f}' for v in m['box'])+']（左, 上, 宽, 高，按画面比例）'
    return f'从 ({m["from"][0]:.2f}, {m["from"][1]:.2f}) 指到 ({m["to"][0]:.2f}, {m["to"][1]:.2f})（按画面比例）'

def wanted(w):
    """想要的参数，每一项从多少改成多少。"""
    return '，'.join(f'{k} 从 {num(w["was"].get(k))} 改成 {num(v)}' for k,v in w['set'].items())

def note_text(n):
    """一条意见写成几行字：在哪、怎么改、只改哪里、框和箭头、不要动的、想要的参数。"""
    if any(k in n for k in ('kind','scope','also','want','under')):return old_text(n)
    clips,marks,wants=(n.get(k,[]) for k in ('clips','marks','wants'))
    told=set()
    def ref(cid):
        # 第一次写全，后面只写编号。
        if cid in told or len(told)>=FULL:return cid
        told.add(cid)
        return full(n,cid)
    refs=lambda ids:'、'.join(map(ref,ids))
    lines=[f'- {n["id"]}（{where(n)}）：'+(n['text'] or ('（没写文字，按下面的参数改）' if wants else '（没写怎么改，只写了不要动的内容）'))]
    # 只写了不要动时，选中的不是要改的地方。
    only='只改' if n['text'] or wants else '说的是'
    timed='end' in n or 'ranges' in n
    if clips:lines.append(f'  {only}'+(f'这 {len(clips)} 段' if timed or len(clips)>1 else '')+('在上面时间段里的部分' if timed else '')+'：'+refs(clips))
    elif marks:
        kinds={m['type'] for m in marks}
        lines.append(f'  {only}'+('上面时间段里、' if timed else '')+('框和箭头指到的地方' if len(kinds)>1 else '框里的地方' if 'rect' in kinds else '箭头指的地方'))
    elif timed:lines.append(f'  {only}上面时间段里的画面、文字和声音')
    look=n.get('frame',n.get('t'))
    for i,m in enumerate(marks):
        name,on=('框','，碰到 ') if m['type']=='rect' else ('箭头','，起点在 ')
        no=m.get('n') or sum(x['type']==m['type'] for x in marks[:i+1])
        when=f'（{stamp(m["t"])} 的画面）' if 't' in m and (look is None or stamp(m['t'])!=stamp(look)) else ''
        lines.append(f'  {name} {no}{when}：{spot(m)}'+(on+refs(m['under']) if m.get('under') else ''))
    if n.get('keep'):lines.append('  不要动：'+n['keep'])
    if wants:lines.append('  想要的参数：'+'；'.join(f'{ref(w["clip"])} {wanted(w)}' for w in wants))
    return '\n'.join(lines)

def old_text(n):
    """旧意见照原来的写法：有改动类型和同类范围，参数只有一个片段的，框和箭头碰到的片段合在一行。"""
    refs=lambda ids:'、'.join(full(n,x) for x in ids)
    lines=[f'- {n["id"]}（{where(n)}）'+(f'[{n["kind"]}]' if n.get('kind') else '')+f'：{n["text"] or "（没写文字，看下面的参数）"}']
    if n.get('clips'):lines.append('  指的是：'+refs(n['clips']))
    for m in n.get('marks',[]):lines.append('  '+('画面框 ' if m['type']=='rect' else '箭头')+spot(m))
    if n.get('under'):lines.append('  框和箭头落在：'+refs(n['under']))
    if n.get('keep'):lines.append('  不要动：'+n['keep'])
    if n.get('scope'):lines.append('  范围：'+SCOPE[n['scope']]+('：'+refs(n['also']) if n.get('also') else ''))
    if n.get('want'):lines.append(f'  想要的参数：{full(n,n["want"]["clip"])} {wanted(n["want"])}')
    return '\n'.join(lines)

# ---------- 工具 ----------

def t_guide(a):
    return GUIDE.read_text(encoding='utf-8') if GUIDE.is_file() else '找不到剪辑指南文件，请重新安装 INKing Studio。'

def t_projects(a):
    return dump(get('/api/timeline/projects'))

def t_create(a):
    r=post('/api/timeline/create',{k:a[k] for k in ('name','width','height','fps','background','parent') if k in a})
    return f'已新建工程 {r["id"]}，目录 {r["folder"]}。下一步调用 show 打开跟看页。'

def t_open(a):
    r=post('/api/timeline/open',{'path':a.get('path')})
    return f'已打开工程 {r["id"]}，目录 {r["folder"]}。'

def t_show(a):
    pid=a.get('id','')
    if not pid or not all(ch.isalnum() or ch in '_-' for ch in pid):raise Failure('需要工程编号 id')
    get('/api/timeline/state',id=pid)
    # 软件已经开着时，由那个窗口自己跳到剪辑页，不再开一个新的。
    if post('/api/timeline/show',{'id':pid})['shown']:return '已在 INKing Studio 打开着的窗口里切到这个工程的剪辑页。人会在那里看每一步的预览并留意见。'
    r=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(BASE/'server.py'),'--view','cut/'+pid],creationflags=HIDE,timeout=60,stdin=subprocess.DEVNULL,capture_output=True)
    if r.returncode:raise Failure('打不开 INKing Studio 窗口：'+r.stderr.decode('utf-8','replace').strip()[-300:])
    return '已在 INKing Studio 打开这个工程的剪辑页。人会在那里看每一步的预览并留意见。'

def t_find(a):
    root=Path(str(a.get('folder','')).strip().strip('"'))
    if not root.is_absolute() or not root.is_dir():raise Failure('需要本机目录的完整路径')
    found=[]
    walker=os.walk(root) if a.get('recursive',True) else [(str(root),[],os.listdir(root))]
    for folder,dirs,files in walker:
        dirs[:]=[d for d in dirs if not d.startswith(('.','~'))]
        for name in sorted(files):
            if Path(name).suffix.lower() in MEDIA:found.append(Path(folder)/name)
            if len(found)>=300:break
        if len(found)>=300:break
    rows=[]
    for p in found:
        try:
            i=get('/api/timeline/probe',path=str(p))
            rows.append({k:i[k] for k in ('path','kind','duration','width','height','fps','audio') if i.get(k) is not None})
        except Failure as e:rows.append({'path':str(p),'error':str(e)})
    more='（只列了前 300 个）' if len(found)>=300 else ''
    return f'{len(rows)} 个素材{more}\n'+dump(rows)

def t_probe(a):
    paths=a.get('paths')
    if not isinstance(paths,list) or not paths:raise Failure('paths 需要素材路径列表')
    out=[]
    for p in paths[:100]:
        try:out.append(get('/api/timeline/probe',path=p))
        except Failure as e:out.append({'path':p,'error':str(e)})
    return dump(out)

def t_analyze(a):
    return dump(post('/api/timeline/analyze',{k:a[k] for k in ('path','what','threshold','start','end','noise','minimum') if k in a}))

def t_look(a):
    body={'path':a.get('path')}
    if 'times' in a:body['times']=a['times']
    for k in ('count','start','end'):
        if k in a:body[k]=a[k]
    body.setdefault('columns',4)
    r=post('/api/timeline/media_sheet',body)
    return [{'type':'text','text':'各格时间（秒）：'+', '.join(map(str,r['times']))+f'\n拼图文件：{r["path"]}'},image(r['path'])]

def t_timeline(a):
    s=get('/api/timeline/state',id=a.get('id',''))
    head=f'当前第 {s["head"]} 步，时长 {s["duration"]} 秒，预览：{s["preview"].get("state")}'
    if s['paused']:head+=f'。人暂停了剪辑：{s["pause_text"] or "没写原因"}'
    if s['file_error']:head+=f'。{s["file_error"]}'
    return head+'\n'+json.dumps(s['timeline'],ensure_ascii=False,indent=1)

def t_edit(a):
    r=post('/api/timeline/edit',{'id':a.get('id'),'title':a.get('title'),'ops':a.get('ops')})
    st=r['step']
    text=f'已记成第 {st["n"]} 步「{st["title"]}」，时间线长 {st["duration"]} 秒。预览在后台渲染，人会在剪辑页看到。\n结果：{dump(r["results"])}'
    if r['warnings']:text+='\n提醒：'+'；'.join(r['warnings'])
    return text,r.get('notes',[])

def t_view(a):
    body={k:a[k] for k in ('id','t','times','count','start','end','step','width') if k in a}
    r=post('/api/timeline/frame',body)
    if 'times' in r:return [{'type':'text','text':'各格时间（秒）：'+', '.join(map(str,r['times']))+f'\n拼图文件：{r["path"]}'},image(r['path'])]
    return [{'type':'text','text':f'{r["t"]} 秒的画面（已对齐到帧）：{r["path"]}'},image(r['path'])]

def t_revert(a):
    r=post('/api/timeline/revert',{'id':a.get('id'),'step':a.get('step')})
    return f'已记成第 {r["step"]["n"]} 步「{r["step"]["title"]}」。',r.get('notes',[])

def t_steps(a):
    return dump(get('/api/timeline/steps',id=a.get('id',''))['steps'])

def notes_text(rows,pid):
    """各工程的新意见。pid 那个工程的排在前面、不写工程名；别的工程写明是哪个，改和回复都要用那个编号。"""
    rows=sorted(rows,key=lambda r:r['id']!=pid)
    parts=[]
    for r in rows:
        body='\n'.join(note_text(n) for n in r['notes'])
        parts.append(body if r['id']==pid else f'工程「{r["name"]}」（编号 {r["id"]}）的新意见，改和回复都用这个编号：\n{body}')
    return '\n'.join(parts)

def t_notes(a):
    pid=a.get('id')
    wait=a.get('wait',0)
    if type(wait) not in (int,float) or not 0<=wait<=50:raise Failure('wait 需在 0～50 秒之间')
    if a.get('all'):
        if not pid:raise Failure('all 要带工程编号 id')
        rows=get('/api/timeline/notes',id=pid)['notes']
        # 从旧审片工程转过来的批注标出来，免得当成新要求
        mark=lambda n:'审片时记的' if n.get('origin')=='审片' else {"new":"未读","seen":"已读","done":"已处理"}[n["status"]]
        return '\n'.join(note_text(n)+f'　[{mark(n)}]'+(f'　回复：{n["reply"]}' if n.get('reply') else '') for n in rows) or '还没有意见'
    # 每次都查遍所有工程：人可能在别的工程、刚建的工程里写了意见。带 id 时还看那个工程暂停了没有。
    later='先结束，并告诉人：写完意见后回来说一句「看一下新意见」。'
    # 软件没开着，人写不了意见，不为了等意见把它拉起来。
    if wait and not svc.running():return 'INKing Studio 没有开着，人现在写不了意见，没有等。要看以前写好的意见，去掉 wait 再调一次；没有就'+later
    end=time.time()+wait;fresh=[];was=paused=None
    try:
        was=paused=pid and get('/api/timeline/state',id=pid)['paused']
        while True:
            fresh=post('/api/timeline/take_all',{})['projects']
            if pid:paused=get('/api/timeline/state',id=pid)['paused']
            # 有建议发来也返回，建议由 call() 附在结果末尾。
            if fresh or (was and not paused) or time.time()>=end or get('/api/timeline/suggestions')['waiting']:break
            time.sleep(1)
    except Closed:
        if not fresh:return 'INKing Studio 已经退出，不用再等意见。'+later
    text=notes_text(fresh,pid) if fresh else '所有工程都没有新意见'
    if paused:text+='\n人还在暂停中，继续等，或先处理已有意见。'
    elif was:text+='\n人已点继续，可以接着改。'
    return text

def t_suggestions(a):
    rows=post('/api/timeline/suggestions',{})['suggestions']
    return suggestion_text(rows) if rows else '没有新的软件建议'

def t_reply(a):
    post('/api/timeline/notes',{'id':a.get('id'),'ids':a.get('ids'),'reply':a.get('text')})
    return '已回复，人会在这条意见下面看到。'

def export_text(e):
    if not e:return '没有导出任务'
    if e['state']=='ready':return f'导出完成：{e["path"]}（第 {e["step"]} 步，用时 {e.get("seconds")} 秒）'
    if e['state']=='error':return f'导出失败：{e.get("error")}'
    return f'正在导出第 {e["step"]} 步：{e["done"]}/{e["total"]} 段，文件 {e["path"]}。稍后用 export_status 查看'

def t_export(a):
    pid=a.get('id','')
    post('/api/timeline/export',{k:a[k] for k in ('id','name','quality','step') if k in a})
    end=time.time()+45
    while time.time()<end:
        e=get('/api/timeline/jobs',id=pid)['export']
        if e and e['state']!='rendering':break
        time.sleep(1)
    return export_text(get('/api/timeline/jobs',id=pid)['export'])

def t_export_status(a):
    return export_text(get('/api/timeline/jobs',id=a.get('id',''))['export'])

S=lambda d='':{'type':'string','description':d}
N=lambda d='':{'type':'number','description':d}
I=lambda d='':{'type':'integer','description':d}
PID={'id':S('工程编号')}
TOOLS=[
    ('guide',t_guide,'读剪辑指南：工作方式、timeline.json 格式、全部剪辑命令和字段、转场名称、出片规则。第一次用先读一遍。',{},[]),
    ('projects',t_projects,'列出剪辑工程：编号、名称、目录、当前步骤号、时长。',{},[]),
    ('create_project',t_create,'新建剪辑工程。默认 1920×1080、30 帧、黑底，放在资料库的 Projects 目录。',{'name':S('工程名，也是目录名'),'width':I('画布宽，偶数'),'height':I('画布高，偶数'),'fps':N('帧率'),'background':S('底色 #RRGGBB'),'parent':S('放在哪个目录（可选）')},['name']),
    ('open_project',t_open,'打开一个含 timeline.json 的目录作为剪辑工程。',{'path':S('工程目录')},['path']),
    ('show',t_show,'在人的电脑上打开 INKing Studio 的剪辑页，显示这个工程。人在那里看每一步的预览、写意见。开始剪之前调用一次。',PID,['id']),
    ('find_media',t_find,'列出目录里的视频、音频和图片，带时长、尺寸、帧率、有没有声音。最多 300 个。',{'folder':S('目录完整路径'),'recursive':{'type':'boolean','description':'是否包含子目录，默认是'}},['folder']),
    ('probe',t_probe,'读素材信息：时长、尺寸、帧率、有没有声音。',{'paths':{'type':'array','items':{'type':'string'},'description':'素材完整路径'}},['paths']),
    ('analyze',t_analyze,'分析素材。what：scenes 镜头切换（threshold 1～60，越小越敏感，可限 start、end）；silence 静音段（noise dB、minimum 秒）；loudness 响度；beats 速度、拍点、重音和每 0.5 秒的能量。',{'path':S('素材完整路径'),'what':{'type':'string','enum':['scenes','silence','loudness','beats']},'threshold':N(),'start':N(),'end':N(),'noise':N(),'minimum':N()},['path','what']),
    ('look',t_look,'看素材画面：均匀取 count 帧（默认 12），或取 times 指定的时间点，拼成一张图，每格标时间。',{'path':S('视频或图片完整路径'),'count':I('取几帧，1～48'),'times':{'type':'array','items':{'type':'number'},'description':'时间点（秒）'},'start':N('从第几秒起'),'end':N('到第几秒')},['path']),
    ('timeline',t_timeline,'读当前时间线的完整 JSON，以及当前步骤号、时长、预览状态、是否暂停。',PID,['id']),
    ('edit',t_edit,'改时间线：ops 里的一组命令按顺序执行，记成一步，人会看到这一步的预览。任何一条出错整批不生效。命令有 add_media、add_clip、add_text、set、move、split、delete、add_track、set_track、remove_track、marker、unmarker、canvas、replace，字段见 guide。title 用一句话写清这一步做了什么。',
     {**PID,'title':S('这一步做了什么，人会在步骤列表里看到'),'ops':{'type':'array','items':{'type':'object'},'description':'命令列表，每条有 op 字段'}},['id','title','ops']),
    ('view',t_view,'看时间线出片的画面：给 t 看单帧；给 times 或 count（可限 start、end）拼多帧图。默认看当前一步，也可指定 step。',{**PID,'t':N('秒'),'times':{'type':'array','items':{'type':'number'}},'count':I('均匀取几帧，1～48'),'start':N(),'end':N(),'step':I('步骤号'),'width':I('每帧宽度，像素')},['id']),
    ('revert',t_revert,'回到某一步的时间线，记成新的一步。',{**PID,'step':I('步骤号')},['id','step']),
    ('steps',t_steps,'列出步骤记录：步骤号、标题、谁改的、时间、时长。',PID,['id']),
    ('notes',t_notes,'读人的新意见，一次查遍所有工程，别的工程的意见写明工程编号。人说「看一下新意见」时先不带 wait 调一次，马上返回；都没有再带 wait 等。wait 秒数内（最多 50）没有新意见就一直等，带 id 时人点继续也会返回；软件没开着就不等。all 为 true 时列出这个工程的全部意见和处理状态，要带 id。',{'id':S('工程编号（可选）'),'wait':N('最多等几秒'),'all':{'type':'boolean'}},[]),
    ('reply',t_reply,'处理完意见后回复，说明改了什么、在第几步，人会在这条意见下面看到。提到片段就写编号，如 c3，人能点编号看那一段。意见让检查别处时，在这里列出片段编号和问题，先不改。',{**PID,'ids':{'type':'array','items':{'type':'string'},'description':'意见编号，如 n3'},'text':S('回复')},['id','ids','text']),
    ('export',t_export,'导出成片到工程的 exports 目录，默认导出当前一步。只出文件，不进人看的「历史版本」，导完把文件位置告诉人。quality：draft、standard（默认）、high。最多等 45 秒，没完成就用 export_status 查。',{**PID,'name':S('文件名，不含扩展名'),'quality':{'type':'string','enum':['draft','standard','high']},'step':I('步骤号')},['id']),
    ('export_status',t_export_status,'查看导出进度。',PID,['id']),
    ('suggestions',t_suggestions,'读人在软件设置里发来的软件建议。其他工具的结果末尾也会带上；读到后按说明帮人到 GitHub 提 issue。',{},[]),
]
BY={name:(fn,props) for name,fn,_,props,_ in TOOLS}

def listing():
    return [{'name':n,'description':d,'inputSchema':{'type':'object','properties':p,'required':r}} for n,_,d,p,r in TOOLS]

def call(name,args):
    if name not in BY:raise Failure(f'没有 {name} 这个工具')
    if not isinstance(args,dict):raise Failure('参数需要对象')
    # 端口每次都重新读：走 MCP 时这个进程一直开着，中间软件可能退了又开，原来的端口也可能归了别的程序。
    svc.port,svc.live=None,False
    out=BY[name][0](args)
    notes=[]
    if isinstance(out,tuple):out,notes=out
    content=[{'type':'text','text':out}] if isinstance(out,str) else out
    if 'id' in args and name not in ('notes','show','create_project','open_project'):
        try:notes+=post('/api/timeline/take',{'id':args['id']})['notes']
        except Failure:pass
    if notes:content.append({'type':'text','text':'人的新意见（先处理这些，只改写明的范围，改完用 reply 回复）：\n'+'\n'.join(note_text(n) for n in notes)})
    rows=suggestions()
    if rows:content.append({'type':'text','text':suggestion_text(rows)})
    return content

INSTRUCTIONS=('INKing Studio 是本机剪辑软件。你用这些工具剪片，人在软件的剪辑页跟着看每一步的预览，随时写意见。'
              '第一次用先调用 guide。开始剪之前用 show 打开跟看页。每次 edit 只做一件人看得懂的事，改完用 view 检查画面。'
              '工具结果末尾出现「人的新意见」时先处理，再用 reply 回复。'
              '人说「看一下新意见」时，先调用 notes，不带 id 和 wait，马上查遍所有工程；都没有再带 wait 等。'
              '处理意见时只改写明的范围（「只改」那一行），别处不动；片段长度变了，后面跟着挪位置不算动到别处。没有这一行时按文字说的范围改，「这里」指画面停住的那一刻。'
              '话里明说了更大的范围，比如「整体」「所有字幕」，就按话里的改，回复时写明改了哪些。'
              '意见让检查别处有没有同样的问题时，只在回复里列出片段编号和问题，先不改；写明一起改的才一起改。'
              '回复里提到片段就写编号，如 c3，人能点编号看那一段。'
              '工具结果末尾出现「软件建议」时，按里面写的帮人到 GitHub 提 issue，提完把链接告诉人。')

def handle(msg):
    method,mid=msg.get('method'),msg.get('id')
    if mid is None:return None
    if method=='initialize':
        version=(msg.get('params') or {}).get('protocolVersion') or '2025-06-18'
        return {'protocolVersion':version,'capabilities':{'tools':{}},'serverInfo':{'name':'inking-studio','version':VERSION},'instructions':INSTRUCTIONS}
    if method=='ping':return {}
    if method=='tools/list':return {'tools':listing()}
    if method=='tools/call':
        p=msg.get('params') or {}
        try:return {'content':call(p.get('name'),p.get('arguments') or {}),'isError':False}
        except (Failure,ValueError,KeyError,TypeError) as e:return {'content':[{'type':'text','text':str(e) or type(e).__name__}],'isError':True}
        except subprocess.TimeoutExpired:return {'content':[{'type':'text','text':'操作超时，请稍后重试'}],'isError':True}
    raise LookupError(method)

# ---------- 命令行 ----------

def value(name,spec,raw):
    """命令行里的「参数=值」按工具声明的类型转换。列表可以写 JSON、用逗号隔开数字，或把同一个参数写几遍。"""
    kind=spec.get('type')
    try:
        if kind=='integer':return int(raw)
        if kind=='number':return float(raw)
        if kind=='array':
            if raw.lstrip().startswith('['):return json.loads(raw)
            return [float(x) for x in raw.split(',')] if spec.get('items',{}).get('type')=='number' else [raw]
    except ValueError:raise Failure(f'{name} 的值不对：{raw}')
    if kind=='boolean':
        if raw.lower() not in ('true','false','1','0'):raise Failure(f'{name} 写 true 或 false')
        return raw.lower() in ('true','1')
    return raw

def arguments(name,words):
    if name not in BY:raise Failure(f'没有 {name} 这个工具。运行 help 看全部工具')
    props=BY[name][1]
    args={}
    words=list(words)
    while words:
        w=words.pop(0)
        if w=='--file':
            if not words:raise Failure('--file 后面要写 JSON 文件的路径')
            try:body=json.loads(Path(words.pop(0)).read_text(encoding='utf-8-sig'))
            except (OSError,ValueError) as e:raise Failure(f'读不了 JSON 文件：{e}')
            if isinstance(body,list) and 'ops' in props:body={'ops':body}
            if not isinstance(body,dict):raise Failure('JSON 文件的内容要是一个对象；edit 也可以直接写 ops 列表')
            args.update(body);continue
        k,eq,raw=w.partition('=')
        if not eq or k not in props:raise Failure(f'不认识 {w}。{name} 的参数写成 参数=值，可用的有：{"、".join(props) or "无"}')
        v=value(k,props[k],raw)
        args[k]=args[k]+v if k in args and isinstance(v,list) else v
    missing=[r for n,_,_,_,req in TOOLS if n==name for r in req if r not in args]
    if missing:raise Failure(f'{name} 还缺参数：{"、".join(missing)}')
    return args

def usage():
    kinds={'string':'文字','integer':'整数','number':'数字','boolean':'true 或 false','array':'列表','object':'对象'}
    rows=[]
    for name,_,about,props,required in TOOLS:
        rows.append(f'### {name}\n{about}')
        for k,p in props.items():
            tip='、'.join(p['enum']) if 'enum' in p else p.get('description','')
            rows.append(f'- {k}（{kinds[p["type"]]}{"，必填" if k in required else ""}）{tip}')
    return f"""## 怎么调用

{shell()} 工具名 参数=值 参数=值

这是 PowerShell 的写法。在 Git Bash 或 cmd 里去掉开头的 &。例子（工程编号换成实际的）：

{shell()} find_media "folder=D:\\素材"
{shell()} create_project "name=城市夜跑" width=1920 height=1080 fps=30
{shell()} edit id=工程编号 "title=排好前 3 个镜头" --file ops.json
{shell()} view id=工程编号 count=8

- 值里有空格时，把「参数=值」整个用引号括起来。
- 剪辑命令先写进一个 UTF-8 的 JSON 文件，再用 --file 传。文件内容是 ops 列表，也可以是包含全部参数的对象。不要把 JSON 直接写在命令行里，引号会被 PowerShell 改掉。
- look 和 view 返回图片文件的路径，用你读图片的工具打开来看。
- 出错时退出码是 1，输出里有原因。
- 工具结果末尾出现「人的新意见」时，先处理再用 reply 回复。出现「软件建议」时，按里面写的帮人到 GitHub 提 issue。
- 人说「看一下新意见」时，先运行 notes，不带 id 和 wait，马上查遍所有工程，别的工程的意见写明了工程编号。都没有再带 wait 等。
- 剪完一轮后用 notes 加 wait=50 等人的意见，可以连着等几次。一直没有就先结束，并告诉人：写完意见后回来说一句「看一下新意见」。

## 工具

"""+'\n'.join(rows)

def welcome():
    """接入提示词让 Agent 运行的第一条命令：登记接入，交代用法、现有工程和剪辑规则。"""
    post('/api/timeline/hello',{})
    rows=get('/api/timeline/projects')['projects']
    mine='\n'.join(f'- {p["name"]}：编号 {p["id"]}，第 {p["head"]} 步，{p["duration"]} 秒，{p["folder"]}' for p in rows) or '还没有。'
    waiting=suggestions()
    return f"""已接入 INKing Studio {VERSION}。软件里会显示 Agent 已接入。

{suggestion_text(waiting)+chr(10)+chr(10) if waiting else ''}{INSTRUCTIONS.replace('第一次用先调用 guide。','')}下面是全部用法和剪辑规则。

{usage()}

## 已有的剪辑工程

{mine}

"""+t_guide({}).replace('\n#','\n##').replace('# Agent 剪辑指南','## Agent 剪辑指南',1)

def command(words):
    """命令行调用一次工具。返回退出码。"""
    name,*rest=words
    code=0
    try:
        if name in ('help','--help','-h'):text=usage()
        elif name=='start':text=welcome()
        else:text='\n'.join(c['text'] for c in call(name,arguments(name,rest)) if c['type']=='text')
    except (Failure,ValueError,KeyError,TypeError) as e:text,code=f'出错：{e or type(e).__name__}',1
    except subprocess.TimeoutExpired:text,code='出错：操作超时，请稍后重试',1
    sys.stdout.buffer.write((text+'\n').encode('utf-8'));sys.stdout.buffer.flush()
    return code

def main():
    if len(sys.argv)>1:sys.exit(command(sys.argv[1:]))
    if sys.stdin is None or sys.stdin.isatty():sys.exit(command(['help']))
    out=sys.stdout.buffer
    for line in sys.stdin.buffer:
        line=line.strip()
        if not line:continue
        try:msg=json.loads(line)
        except ValueError:
            out.write((dump({'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}})+'\n').encode());out.flush();continue
        try:
            result=handle(msg)
            if result is None:continue
            reply={'jsonrpc':'2.0','id':msg['id'],'result':result}
        except LookupError as e:reply={'jsonrpc':'2.0','id':msg.get('id'),'error':{'code':-32601,'message':f'Method not found: {e}'}}
        except Exception as e:reply={'jsonrpc':'2.0','id':msg.get('id'),'error':{'code':-32603,'message':str(e)[:500]}}
        out.write((dump(reply)+'\n').encode('utf-8'));out.flush()

if __name__=='__main__':main()
