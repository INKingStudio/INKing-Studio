"""INKing Studio 本地服务。项目资料只作数据读取，不执行任何项目代码。"""
import base64, contextlib, hashlib, io, json, math, mimetypes, os, re, secrets, sqlite3
import subprocess, sys, threading, time, traceback, copy
import os,ctypes,select,shutil,socket,stat
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from PIL import Image

BASE=Path(__file__).resolve().parent
TEST=os.environ.get('INK_TEST')=='1'
PORT=0
VERSION=(Path(__file__).resolve().parent/'VERSION').read_text(encoding='utf-8').strip()
def library():
    """资料库位置。启动器总会传 INK_HOME。直接运行装好的程序时用 <安装位置>\\资料，
    1.0.3 及以前留在 %LOCALAPPDATA% 的资料还没搬过来时用原处。从源码运行时用 %LOCALAPPDATA%\\INKing Studio。
    agent.py 里有同样的一份，安装器的 HomeFor 也按这个顺序找。"""
    if os.environ.get('INK_HOME'):return Path(os.environ['INK_HOME']).absolute()
    local=Path(os.environ.get('LOCALAPPDATA','.'))
    root=BASE.parents[2]
    if not (root/'.inking-studio').is_file():return (local/'INKing Studio').absolute()
    mine=root/'资料'
    if not (mine/'Profiles/default/studio.sqlite3').is_file():
        for old in (local/'INKing Studio',local/'INK Studio'):
            if (old/'Profiles/default/studio.sqlite3').is_file():return old.absolute()
    return mine
PROFILE=library()
HOME=PROFILE/'Profiles/default'
DATA=HOME
CACHE=HOME/'Cache'
NEW=HOME/'Projects'
PERSONAL=HOME/'Assets'
EXPORT=HOME/'Exports'
for d in (DATA,CACHE,NEW,EXPORT,PERSONAL):
    d.mkdir(parents=True,exist_ok=True)
    if d.resolve()!=d:raise ValueError('资料库位置异常')
ROOTS=[PERSONAL,EXPORT]
SINGLES=set()
TEXT=set('txt md py cjs mjs js ts tsx jsx csv json jsonl lrc srt ass htm html yaml toml glsl ps1 tsv cs vert frag'.split())
IMAGE=set('jpg jpeg webp png gif bmp'.split())
MOVIE=set('mp4 mov webm m4v mkv'.split())
SOUND=set('wav mp3 flac m4a ogg aac'.split())
DB=DATA/'studio.sqlite3'
FF=BASE.parent/'tools/ffmpeg.exe'
PROBE=BASE.parent/'tools/ffprobe.exe'
STAMP=lambda: datetime.now().isoformat(timespec='seconds')
dumps=lambda x:json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)
lock=threading.RLock()
catalog_data=None
catalog_n=0         # 项目列表每变一次加一。首页开着时隔几秒问一次，变了才重新读
# Agent 的接入情况。每次变化 n 加一，界面用 /api/agent/watch 等它变。
agent_cv=threading.Condition()
agent_n=0
agent_last=None     # 最近一次调用的时间；None 表示还没从资料库读
agent_saved=0
agent_show=None     # Agent 请求打开的剪辑工程，等界面来领
shutting=False      # 本机服务正在退出，等着的请求都放行
AGENT_BUSY=90       # 多少秒内有调用算正在用
# 没人用了自己退出，见 retire()。开着的网页一直挂着一个 /api/agent/watch，窗口一关浏览器就断开它，靠这个知道窗口还在不在。
AWAY=10             # 窗口都关了多少秒后退出。刷新页面、关掉马上又打开都来得及
IDLE=600            # Agent 用过、导出过以后，最少再留多少秒
watching=0          # 挂着几个 /api/agent/watch
page_seen=False     # 刚才有没有网页来过
working={'agent':0,'page':0}   # 正在处理的 Agent 调用和界面操作，没做完不退出
thumbslots=threading.Semaphore(2)
thumbguards=[threading.Lock() for _ in range(16)]

@contextlib.contextmanager
def db():
    with contextlib.closing(sqlite3.connect(DB,timeout=10)) as c:
        with c:
            yield c

def agent_seen():
    global agent_last,agent_saved
    if agent_last is None:
        with db() as c:row=c.execute("select body from meta where id='agent'").fetchone()
        agent_last=agent_saved=float(row[0]) if row else 0
    return agent_last

def agent_touch():
    """Agent 每次带令牌调用都会到这里。界面只需要知道它刚回来，所以隔了一阵才通知，也只隔一阵写一次库。"""
    global agent_n,agent_last,agent_saved
    with agent_cv:
        now=time.time()
        fresh=now-agent_seen()>AGENT_BUSY
        agent_last=now
        if now-agent_saved>20:
            with db() as c:c.execute("insert or replace into meta values('agent',?)",(str(now),))
            agent_saved=now
        if fresh:
            agent_n+=1
            agent_cv.notify_all()

def agent_idle():
    """距离最近一次调用多少秒。从没接入过是 None。"""
    with agent_cv:
        last=agent_seen()
        return round(max(0,time.time()-last)) if last else None

def closing():
    """本机服务要退出了：叫醒等着接入变化的请求，关服务器时不用再等它们。"""
    global shutting
    with agent_cv:
        shutting=True
        agent_cv.notify_all()

@contextlib.contextmanager
def busy(who):
    with agent_cv:working[who]+=1
    try:yield
    finally:
        with agent_cv:working[who]-=1

def retire(srv,away=AWAY,idle=IDLE,tick=1):
    """窗口都关了，Agent 也没在用，就关服务器，不在后台留着。按醒着的时间数，电脑睡眠的那段不算。"""
    global page_seen,shutting
    import library
    last=agent_seen();quiet=max(0,time.time()-last);empty=0
    while not shutting:
        time.sleep(tick)
        threads={t.name for t in threading.enumerate()}
        # 正在导出的，不论谁导的都算在用。预览只在 Agent 还在用的时候算：人关了窗口，就不用接着渲染给他看。
        if agent_last!=last or working['agent'] or 'export' in threads or quiet<idle and 'preview' in threads:last,quiet=agent_last,0
        else:quiet+=tick
        seen,page_seen=page_seen,False
        with lock:
            opening=any(t>time.time() for t in srv.tickets.values())
            if seen or watching or any(working.values()) or opening or library.still_open(sys.modules[__name__]):empty=0
            else:empty+=tick
            # 从这里起不再发新的入口。这时又打开软件的，会等这一个退完，另起一个。
            if empty>=away and quiet>=idle:shutting=True
    srv.shutdown()

def agent_status(known=None,gone=lambda:False):
    """接入情况。带上已知的 n 时，没变化就最多等 25 秒，对方断开了就不等。"""
    global watching
    with agent_cv:
        if known is not None:
            watching+=1
            try:
                end=time.time()+25
                while agent_n==known and not shutting and time.time()<end and not gone():agent_cv.wait(1)
            finally:watching-=1
        idle=agent_idle()
        return dict(n=agent_n,connected=idle is not None,idle=idle,busy=idle is not None and idle<AGENT_BUSY,show=agent_show)

def agent_open(pid,wait=3):
    """Agent 想让人看这个工程。开着的窗口领走就返回 True，没人领返回 False，由 agent.py 另开窗口。"""
    global agent_n,agent_show
    with agent_cv:
        agent_n+=1
        mine=agent_show=dict(n=agent_n,id=pid)
        agent_cv.notify_all()
        taken=agent_cv.wait_for(lambda:agent_show is not mine,wait)
        if not taken:agent_show=None
        return taken

def agent_take(n):
    global agent_show
    with agent_cv:
        if not agent_show or agent_show['n']!=n:return False
        agent_show=None
        agent_cv.notify_all()
        return True

# 人在「设置」里写建议，点「发给 Agent」后排在资料库里。Agent 下一次调用工具时由 agent.py 取走，
# 帮人到 GitHub 提 issue。issue 是公开的，所以路径、链接、邮箱和密钥挡在这里。取走的记下时间，不交第二次。
PRIVATE=re.compile(r'(?i)([a-z]:[\\/]|\\\\|https?://|[\w.+-]+@[\w.-]+|bearer\s|(?:token|password|api[_-]?key|密码|密钥)\s*[:=：]|sk-[\w-]{12})')
def suggest(text):
    check(isinstance(text,str) and len(text)<10000 and text.strip(),'请先写下建议')
    check(not PRIVATE.search(text),'请先移除路径、链接、邮箱或密钥')
    with db() as c:
        c.execute('begin immediate')
        check(c.execute('select count(*) from suggestions where taken is null').fetchone()[0]<20,'已有 20 条建议等 Agent 取走，请先让它处理')
        c.execute('insert into suggestions(at,body) values(?,?)',(STAMP(),text))
    return suggestions_waiting()

def suggestions_waiting():
    with db() as c:return {'waiting':c.execute('select count(*) from suggestions where taken is null').fetchone()[0]}

def suggestions_take():
    with db() as c:
        c.execute('begin immediate')
        rows=c.execute('select id,at,body from suggestions where taken is null order by id').fetchall()
        c.executemany('update suggestions set taken=? where id=?',[(STAMP(),r[0]) for r in rows])
    return [dict(at=at,text=body) for _,at,body in rows]

def setup():
    with db() as c:
        c.executescript("""
        pragma journal_mode=WAL;
        create table if not exists libraries(id text primary key, body text);
        create table if not exists projects(id text primary key, indexed text, body text);
        create table if not exists state(id text primary key, updated text, body text);
        create table if not exists exports(created text,path text);
        create table if not exists meta(id text primary key, body text);
        create table if not exists suggestions(id integer primary key, at text, body text, taken text);
        drop table if exists thumbs;
        """)
        relocate(c)

def relocate(c):
    """资料库整个换了位置时，把库里记下的旧路径换成新路径。

    换位置有两种：安装器把 1.0.3 及以前留在 %LOCALAPPDATA% 的资料搬进安装位置的「资料」文件夹，
    或者人把「资料」文件夹挪到新的安装位置。库里记着上次所在的位置，没记过时（1.0.3 的库）
    看安装器留下的 moved-from.txt。路径按原样、JSON 转义后和正斜杠三种写法替换。"""
    row=c.execute("select body from meta where id='home'").fetchone()
    moved=PROFILE/'moved-from.txt'
    old=row[0] if row else moved.read_text('utf-8').strip() if moved.is_file() else ''
    new=str(PROFILE)
    if old and old.casefold()!=new.casefold():
        pairs=[(old+'\\',new+'\\'),(dumps(old+'\\')[1:-1],dumps(new+'\\')[1:-1]),
               (old.replace('\\','/')+'/',new.replace('\\','/')+'/')]
        for (table,) in c.execute("select name from sqlite_master where type='table'").fetchall():
            for col in [r[1] for r in c.execute(f'pragma table_info("{table}")') if r[2].upper() in ('TEXT','')]:
                for a,b in pairs:
                    c.execute(f'update "{table}" set "{col}"=replace("{col}",?,?) where instr("{col}",?)>0',(a,b,a))
    c.execute("insert into meta values('home',?) on conflict(id) do update set body=excluded.body",(new,))

def record(name,error,where=''):
    """把出错位置写进资料库日志。本机路径换成占位，超过 1 MB 另起一份并保留上一份。"""
    file=DATA/name
    text=re.sub(r'(?i)(?:[a-z]:[\\/]|\\\\)[^\r\n"\'<>|]*','<路径>',str(error)).replace('\n',' ')[:400]
    frames=' < '.join(f'{Path(f.filename).name}:{f.lineno} {f.name}' for f in reversed(traceback.extract_tb(error.__traceback__)))
    try:
        if file.is_file() and file.stat().st_size>1_000_000:file.replace(file.with_suffix('.old.log'))
        with file.open('a',encoding='utf-8') as f:print(STAMP(),VERSION,where,type(error).__name__,text,'|',frames,file=f)
    except OSError:pass

def check(ok,message='无效的请求'):
    if not ok:
        raise ValueError(message)

def local(value,must=True):
    raw=str(value).replace('/','\\')
    check(re.fullmatch(r'[a-zA-Z]:\\[^:*?"<>|\x00-\x1f]+',raw) and not any(not x or x.endswith((' ','.')) for x in raw[3:].split('\\')),'请选择本地磁盘上的具体文件或目录')
    p=Path(raw)
    check(ctypes.windll.kernel32.GetDriveTypeW(p.anchor) in (2,3) and not p.is_reserved(),'仅允许本地磁盘')
    for a in (*reversed(p.parents),p):
        if not must and a==p:break
        check(not a.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,'不读取链接或重解析点')
    check(p.resolve(strict=must)==p,'位置发生变化')
    return p

def pathcheck(value,extensions):
    p=Path(value)
    check(p in SINGLES or any(p.is_relative_to(r) for r in ROOTS),'不在授权范围')
    p=local(p)
    check((p in SINGLES or any(p.is_relative_to(r) for r in ROOTS)) and p.is_file() and p.suffix.lower()[1:] in extensions,'不支持的位置或格式')
    return p

def fingerprint(p):
    st=p.stat()
    return f'{st.st_size}-{st.st_mtime_ns}'

def video_info(p):
    info={'stamp':fingerprint(p)}
    if p.suffix.lower()[1:] in IMAGE:
        with Image.open(p) as im:info.update(width=im.width,height=im.height)
        return info
    if p.suffix.lower()[1:] not in MOVIE:return info
    if PROBE.is_file():
        result=subprocess.run([str(PROBE),'-loglevel','error','-protocol_whitelist','file,pipe','-format_whitelist','mov,matroska,webm','-select_streams','v:0','-show_entries','stream=avg_frame_rate,r_frame_rate,width,height,duration,nb_frames','-of','json',str(p)],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,timeout=10)
        if result.returncode==0:
            v=json.loads(result.stdout)['streams'][0]
            a,b=map(int,v['r_frame_rate'].split('/'))
            if a and b:info.update(fraction=v['r_frame_rate'],fps=a/b,width=v['width'],height=v['height'],frames=int(v.get('nb_frames',0)),duration=float(v.get('duration',0)),variable=v['avg_frame_rate']!=v['r_frame_rate'])
    return info

def thumb(p,t,alpha=False):
    alpha=alpha and p.suffix.lower() in {'.png','.webp','.gif'}
    key=hashlib.sha256(f'{p}{fingerprint(p)}{t}'.encode()).hexdigest()[:24]
    out=CACHE/(key+('.webp' if alpha else '.jpg'))
    with thumbguards[int(key[0],16)],thumbslots:
        if not out.exists():
            if p.suffix.lower()[1:] in IMAGE:
                with Image.open(p) as im:
                    im.thumbnail((640,400))
                    if alpha:im.convert('RGBA').save(out,'WEBP',quality=87,method=2)
                    else:im.convert('RGB').save(out,'JPEG',quality=89)
            else:
                result=subprocess.run([str(FF),'-nostdin','-loglevel','error','-protocol_whitelist','file,pipe','-format_whitelist','mov,matroska,webm','-threads','2','-ss',str(t),'-i',str(p),'-map','0:v:0','-frames:v','1','-vf','scale=640:-2','-q:v','3','-f','image2pipe','-c:v','mjpeg','pipe:1'],timeout=15,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
                check(result.stdout.startswith(b'\xff\xd8'),'取帧失败')
                out.write_bytes(result.stdout)
    return out

def goodtime(t):
    return type(t) in (float,int) and math.isfinite(t) and t>=0

def boxcheck(box):
    check(len(box)==4 and all(goodtime(n) and n<=1 for n in box) and box[0]+box[2]<=1.00001 and box[1]+box[3]<=1.00001 and min(box[2:])>0,'框坐标需归一化并位于画内')

# 项目列表。读过一次就记着，登记、新建、导入和点「↻」时才重新读。
def scan(force=False):
    global catalog_data,catalog_n
    with lock:
        if force or catalog_data is None:
            import library
            result=library.scan(sys.modules[__name__])
            if result!=catalog_data:catalog_n+=1
            catalog_data=result
        return catalog_data

def export(data):
    name=re.sub(r'[^\w·（）《》 -]+','_',str(data['title']))[:70].strip() or '修改单'
    check(isinstance(data.get('markdown'),str) and data['markdown'].strip(),'没有可导出的文字')
    imgs=data.get('images',[])
    check(len(imgs)<101 and EXPORT.resolve()==EXPORT)
    folder=EXPORT/(datetime.now().strftime('%Y%m%d-%H%M%S')+'_'+name+'_'+secrets.token_hex(3))
    prepared=[]
    for entry in imgs:
        check(re.fullmatch(r'\d{2,3}\.jpg',entry['name']))
        blob=base64.b64decode(entry['data'].split(',')[-1],validate=True)
        with Image.open(io.BytesIO(blob)) as im:
            check(im.format=='JPEG' and im.width*im.height<=18000000,'只接受 JPG 核验图')
            im.verify()
        prepared.append((entry['name'],blob))
    folder.mkdir()
    for file,blob in prepared:(folder/file).write_bytes(blob)
    target=folder/(name+'.md')
    target.write_bytes(data['markdown'].encode('utf-8'))
    with db() as c:c.execute('insert into exports values (?,?)',(STAMP(),str(target)))
    return {'path':str(target)}

def readtext(p,limit=1600000):
    with p.open('rb') as f:blob=f.read(limit)
    try:return blob.decode('utf-8-sig')
    except UnicodeDecodeError:return blob.decode('gb18030','replace')

def search(pid,q,kind,skip):
    project=next(p for p in scan()['items'] if p['id']==pid)
    import library
    folder=Path(project['folder'])
    q=q.lower().strip()
    results=[]
    ext={'源码':TEXT,'影像':MOVIE,'图像':IMAGE,'音频':SOUND}.get(kind,TEXT|IMAGE|MOVIE|SOUND)
    files=[Path(project['entry'])] if project['single'] else library.walk(folder)
    for f in files:
        if f.suffix[1:].lower() not in ext or q not in str(f).lower():continue
        if skip:skip-=1
        else:results.append(str(f))
        if len(results)>120:break
    return results

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,code,typ,size,headers=None):
        self.send_response(code)
        self.send_header('Content-Type',typ)
        self.send_header('Content-Length',str(size))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Cache-Control','no-store')
        for k,v in (headers or {}).items():self.send_header(k,str(v))
        self.end_headers()

    def respond(self,result,code=200):
        blob=dumps(result).encode()
        self.reply(code,'application/json; charset=utf-8',len(blob))
        if self.command!='HEAD':self.wfile.write(blob)

    def sendfile(self,p,static=False):
        typ={'.js':'text/javascript','.css':'text/css','.html':'text/html','.wav':'audio/wav','.m4v':'video/mp4','.mp4':'video/mp4'}.get(p.suffix.lower()) or mimetypes.guess_type(p.name)[0] or 'application/octet-stream'
        with p.open('rb') as src:
            size=os.fstat(src.fileno()).st_size
            a,b,code=0,size-1,200
            headers={'Accept-Ranges':'bytes'}
            rg=self.headers.get('Range')
            if rg:
                m=re.fullmatch(r'bytes=(\d*)-(\d*)',rg)
                if m and (m[1] or m[2]):
                    a=int(m[1]) if m[1] else max(0,size-int(m[2]))
                    if m[1] and m[2]:b=min(b,int(m[2]))
                else:a=size
                if a>b:return self.reply(416,typ,0,{'Content-Range':f'bytes */{size}'})
                headers['Content-Range']=f'bytes {a}-{b}/{size}'
                code=206
            left=b-a+1
            self.reply(code,typ,left,headers)
            if self.command=='HEAD':return
            src.seek(a)
            while left>0:
                chunk=src.read(min(left,256*1024))
                if not chunk:break
                self.wfile.write(chunk)
                left-=len(chunk)

    def gone(self):
        """对方断开了没有。窗口一关，浏览器就断开还挂着的请求。"""
        try:return bool(select.select([self.connection],[],[],0)[0]) and not self.connection.recv(1,socket.MSG_PEEK)
        except OSError:return True

    def route(self):
        global page_seen
        host=f'127.0.0.1:{PORT}'
        if self.headers.get('Host')!=host or self.headers.get('Origin','http://'+host)!='http://'+host or self.headers.get('Sec-Fetch-Site','none') not in ('same-origin','none'):
            return self.respond({'error':'仅允许本机工作台访问'},403)
        url=urlsplit(self.path)
        path=url.path
        qs={k:v[0] for k,v in parse_qs(url.query).items()}
        post=self.command=='POST'
        if not post and path=='/api/health':return self.respond(dict(app='INKing-Studio',version=VERSION))
        if not post and path.startswith('/boot/'):
            with lock:
                if self.server.tickets.pop(path[6:],0)<time.time():return self.respond(dict(error='入口过期，请重新启动'),403)
            return self.reply(303,'text/plain',0,{'Set-Cookie':self.server.cookie+'; HttpOnly; SameSite=Strict; Path=/','Location':'/'})
        # 本机令牌只开放命令行入口和剪辑接口（Agent 用），界面靠启动时种下的 Cookie。
        cli=secrets.compare_digest(self.headers.get('X-Local',''),self.server.token) and (post and path in ('/api/ticket','/api/stop') or path.startswith('/api/timeline/'))
        called=cli and path.startswith('/api/timeline/')
        if called:agent_touch()
        if not cli:
            if self.server.cookie not in self.headers.get('Cookie','').split('; '):return self.respond({'error':'请从应用入口重新启动'},403)
            page_seen=True
        with busy('agent' if called else 'page') if post or called else contextlib.nullcontext():self.answer(host,path,qs,post,cli)

    def answer(self,host,path,qs,post,cli):
        import library
        if post:
            check(self.headers.get('Content-Type','').split(';')[0]=='application/json')
            check(self.headers.get('X-Studio')=='INK' or self.headers.get('Origin')=='http://'+host)
            length=int(self.headers.get('Content-Length','0'))
            check(0<length<60_000_000,'请求太大，请分批导出')
            data=json.loads(self.rfile.read(length))
            check(isinstance(data,dict))
            if cli and path=='/api/ticket':
                k=secrets.token_urlsafe(32)
                with lock:
                    check(not shutting,'本机服务正在退出')
                    self.server.tickets={a:b for a,b in self.server.tickets.items() if b>time.time()}
                    self.server.tickets[k]=time.time()+35
                return self.respond(dict(url='http://'+host+'/boot/'+k))
            if path=='/api/exit' or cli and path=='/api/stop':
                check(cli or data.get('close') is True)
                self.respond({'ok':True})
                return threading.Thread(target=self.server.shutdown,daemon=True).start()
            if path in ['/api/'+x for x in ('create','preview','register','versions','pick','clipboard','unlink','reveal','contents','delete')]:
                return self.respond(library.action(sys.modules[__name__],path[5:],data))
            if path=='/api/feedback':return self.respond(suggest(data.get('text')))
            if path=='/api/agent/shown':return self.respond({'ok':agent_take(data.get('n'))})
            if path=='/api/export':return self.respond(export(data))
            if path=='/api/refresh':return self.respond(dict(scan(True),n=catalog_n))
        # 这几组接口各有同名模块，由模块里的 route() 处理。
        module=re.match(r'/api/(shelf|timeline)/',path)
        if module:
            import importlib
            return self.respond(importlib.import_module(module[1]).route(sys.modules[__name__],path,qs,data if post else None))
        if re.fullmatch(r'/api/state/[a-zA-Z0-9_-]{1,64}',path):
            key=path.rsplit('/',1)[1]
            with db() as c:
                if post:
                    # 带 merge 的只送来改了的几项，和存着的合起来。
                    if qs.get('merge'):
                        c.execute('begin immediate')
                        old=c.execute('select body from state where id=?',(key,)).fetchone()
                        if old:data={**json.loads(old[0]),**data}
                    c.execute('insert or replace into state values(?,?,?)',(key,STAMP(),dumps(data)))
                    # 先提交再回复，不然紧接着的读取可能读到旧值。
                    c.commit()
                    return self.respond({'ok':True})
                row=c.execute('select body from state where id=?',(key,)).fetchone()
                return self.respond(json.loads(row[0]) if row else {})
        if post:return self.respond({'error':'未提供该操作'},404)
        if path=='/api/feedback':return self.respond(suggestions_waiting())
        if path=='/api/agent':
            import agent
            return self.respond(dict(agent_status(),shell=agent.shell(),mcp=agent.mcp()))
        if path=='/api/agent/watch':return self.respond(agent_status(int(qs.get('n','-1')),self.gone))
        if path=='/api/catalog':return self.respond(dict(scan(),n=catalog_n))
        if path=='/api/catalog/n':return self.respond({'n':catalog_n})
        if path=='/api/recent':
            with db() as c:
                rows=c.execute("select id,updated,body from state where id like 'edit-%' order by updated desc")
                recent={}
                for k,t,b in rows:
                    s=json.loads(b)
                    recent[k[5:]]=dict(updated=t,frame=s.get('frame'),v=s.get('v'),fps=s.get('fps'),notes=len(s.get('notes',[])),decisions=s.get('decisions',[]),path=s.get('path'))
                return self.respond({'recent':recent,'exports':[r[0] for r in c.execute('select path from exports order by rowid desc limit 80')]})
        if path=='/api/help':
            f=BASE.parent/{'manual':'docs/使用说明.md','agent':'docs/Agent剪辑指南.md','license':'LICENSE.txt','licenses':'notices/THIRD-PARTY.md'}[qs['doc']]
            check(f.is_file(),'从源码运行时没有这份文件，请看仓库里的 LICENSE 和 build/deps/notices')
            return self.respond({'text':readtext(f)})
        if path=='/api/find':return self.respond(search(qs['id'],qs.get('q',''),qs.get('kind',''),max(0,int(qs.get('skip','0')))))
        if path=='/api/text':
            p=pathcheck(qs['path'],TEXT)
            return self.respond({'text':readtext(p),'partial':p.stat().st_size>1600000})
        if path=='/api/probe':return self.respond(video_info(pathcheck(qs['path'],MOVIE|IMAGE)))
        if path=='/media':return self.sendfile(pathcheck(qs['path'],IMAGE|MOVIE|SOUND))
        if path=='/thumb':return self.sendfile(thumb(pathcheck(qs['path'],IMAGE|MOVIE),min(10000,max(0,float(qs.get('t','1')))),qs.get('alpha')=='1'))
        if path=='/':path='/index.html'
        if re.fullmatch(r'/[a-zA-Z0-9_-]+\.(css|js|html|ico|svg)',path):
            return self.sendfile(BASE/'web'/path[1:],True)
        return self.respond({'error':'找不到该资源'},404)

    def handle_request(self):
        try:self.route()
        except (ConnectionError,TimeoutError):pass
        except FileNotFoundError:self.respond({'error':'文件已移动或不存在'},404)
        except (ValueError,KeyError,StopIteration,PermissionError) as e:self.respond({'error':str(e) or '参数不符'},400)
        except Exception as e:
            record('service.log',e,self.command+' '+re.sub('^/boot/.*','/boot',urlsplit(self.path).path))
            self.respond({'error':'操作失败，请检查路径、格式和权限。详情记在资料库的 service.log'},500)
    do_GET=do_HEAD=do_POST=handle_request

