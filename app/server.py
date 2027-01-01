"""Bootstrap. All state, workspaces and instance controls belong to this profile."""
import os, re, sys, json, time, secrets, ctypes, subprocess, tempfile, threading, http.client, msvcrt, contextlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import studio as s
instance=s.HOME/'running.json'
hidden=subprocess.CREATE_NO_WINDOW

def command(name):
    try:
        r=json.loads(instance.read_text('ascii'))
        c=http.client.HTTPConnection('127.0.0.1',int(r['port']),timeout=2)
        try:
            c.request('POST','/api/'+name,'{}',{'X-Studio':'INK','X-Local':r['secret'],'Content-Type':'application/json'})
            resp=c.getresponse()
            if resp.status==200:return json.loads(resp.read())
        finally:c.close()
    except (OSError,ValueError,KeyError,http.client.HTTPException):pass

@contextlib.contextmanager
def exclusive(file,wait=25):
    with (s.HOME/file).open('a+b') as h:
        for _ in range(wait*10+1):
            try:h.seek(0);msvcrt.locking(h.fileno(),msvcrt.LK_NBLCK,1);break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('另一进程正在操作资料库')
        try:yield
        finally:h.seek(0);msvcrt.locking(h.fileno(),msvcrt.LK_UNLCK,1)

def serve():
    # 上一个可能正在退出，等它退完。
    with exclusive('server.lock',10):
        s.setup()
        s.ThreadingHTTPServer.request_queue_size=64
        with s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler) as srv:
            s.PORT=srv.server_port
            srv.token=secrets.token_hex(32)
            srv.tickets={}
            srv.cookie='ink_'+str(s.PORT)+'='+secrets.token_urlsafe(32)
            t=instance.with_suffix('.new')
            t.write_text(json.dumps(dict(pid=os.getpid(),port=s.PORT,secret=srv.token)),encoding='ascii')
            t.replace(instance)
            threading.Thread(target=s.retire,args=(srv,),daemon=True).start()
            try:srv.serve_forever(poll_interval=.1)
            finally:
                instance.unlink(missing_ok=True)
                # 退出时正在导出或渲染预览的，马上停下，不等排队的片段做完。
                # 还挂着的请求（网页等 Agent 状态的长轮询）也叫醒，关服务器时不用等它们。
                import render
                s.closing()
                render.stop()

def browser(url):
    for suffix in (r'Google\Chrome\Application\chrome.exe',r'Microsoft\Edge\Application\msedge.exe'):
        for key in ('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA'):
            if not os.getenv(key):continue
            app=Path(os.environ[key])/suffix
            if app.is_file():
                subprocess.Popen([str(app),'--user-data-dir='+str(s.PROFILE/'Browser'),'--disable-extensions','--disable-sync','--disable-background-networking','--no-first-run','--no-default-browser-check','--app='+url],cwd=app.parent,creationflags=hidden)
                return
    raise RuntimeError('需要已安装的 Chrome 或 Edge 浏览器')

def main():
    if '--serve' in sys.argv:return serve()
    with exclusive('startup.lock'):
        if '--stop' in sys.argv:
            command('stop')
            with exclusive('server.lock',20):instance.unlink(missing_ok=True)
            return
        if '--check' in sys.argv:
            import library, shelf, timeline, render, analyze, numpy, PIL
            s.setup()
            with s.db() as c:
                s.check(c.execute('pragma quick_check').fetchone()[0]=='ok','资料库检查失败')
            for f in [s.PROBE,s.FF]:
                subprocess.run([str(f),'-version'],capture_output=True,timeout=8,check=True,creationflags=hidden)
            # 现做一秒的小视频再读回来，出片和读帧数用的两个工具都要能用。
            with tempfile.TemporaryDirectory(dir=s.CACHE) as tmp:
                clip=Path(tmp)/'check.mp4'
                subprocess.run([str(s.FF),'-loglevel','error','-f','lavfi','-i','color=c=black:s=64x36:r=30:d=1','-c:v','libx264','-pix_fmt','yuv420p',str(clip)],capture_output=True,timeout=30,check=True,creationflags=hidden)
                s.check(s.video_info(clip).get('frames')==30,'视频工具检查失败')
            s.check((s.BASE/'web/index.html').is_file() and (s.BASE/'web/shell.js').is_file())
            return
        t=command('ticket')
        if not t:
            p=subprocess.Popen([sys.executable,'-I','-B','-X','utf8',str(s.BASE/'server.py'),'--serve'],cwd=s.BASE,creationflags=hidden|subprocess.CREATE_NEW_PROCESS_GROUP,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            for i in range(120):
                time.sleep(.1)
                t=command('ticket')
                if t or p.poll() is not None:break
        if not t:raise RuntimeError('无法启动离线服务，请关闭后重试')
        # --view cut/<工程编号>：打开窗口后直接进剪辑页，给 Agent 的 show 工具用。
        view=sys.argv[sys.argv.index('--view')+1] if '--view' in sys.argv[:-1] else ''
        s.check(not view or re.fullmatch(r'cut/[A-Za-z0-9_-]{1,40}',view),'无效的页面')
        if '--quiet' not in sys.argv:browser(t['url']+('#'+view if view else ''))
if __name__=='__main__':
    try:main()
    except Exception as e:
        s.record('startup.log',e,'start '+' '.join(sys.argv[1:]))
        if len(sys.argv)==1:ctypes.windll.user32.MessageBoxW(None,str(e),'INKing Studio',0x10)
        elif sys.stderr:print(str(e),file=sys.stderr)
        sys.exit(1)
