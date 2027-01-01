"""素材分析：基本信息、镜头切换、静音段、响度、节拍和能量，以及素材的多帧拼图。

素材只读。分析结果按“路径 + 文件大小和修改时间 + 参数”缓存在资料库的 Cache/analysis 里，
同一份素材再问一次直接读缓存。
"""
import concurrent.futures, hashlib, json, math, os, re, secrets, subprocess, threading, time
from pathlib import Path

VIDEO={'mp4','mov','m4v','mkv','webm','avi'}
AUDIO={'wav','mp3','flac','m4a','ogg','aac','opus'}
IMAGES={'jpg','jpeg','png','webp','bmp'}
# 只让 FFmpeg 用这些容器读素材，读不到别的协议和格式。
FORMATS='mov,matroska,webm,avi,mp3,wav,flac,ogg,aac,image2,png_pipe,jpeg_pipe,webp_pipe,bmp_pipe'
HIDE=subprocess.CREATE_NO_WINDOW|0x4000  # 不弹窗，低于正常优先级，让出处理器
LONGEST=4*3600

# 本机服务退出时设上：不再开新的 FFmpeg，正在跑的结束掉，排队的渲染很快就走完。
STOP=threading.Event()
_live=set()
_live_lock=threading.Lock()
# 线程起的 FFmpeg 记在哪个工程名下。删工程时只停这个工程的渲染，别的照跑。
_mine=threading.local()

class Stopped(RuntimeError):
    pass

def stop():
    STOP.set()
    with _live_lock:live=list(_live)
    for p in live:
        try:p.kill()
        except OSError:pass

def belong(halt):
    """这个线程往后起的 FFmpeg 都记在 halt 名下。halt 是工程渲染任务的 threading.Event。"""
    _mine.halt=halt

def kill(halt):
    """停掉记在 halt 名下的 FFmpeg。之后这些线程再调 run() 直接报 Stopped。"""
    halt.set()
    with _live_lock:live=[p for p in _live if p.halt is halt]
    for p in live:
        try:p.kill()
        except OSError:pass

def halted(halt):
    if STOP.is_set():return '本机服务已退出'
    if halt is not None and halt.is_set():return '工程已删除'

def run(s,args,timeout=600,cwd=None,binary=False):
    halt=getattr(_mine,'halt',None)
    if halted(halt):raise Stopped(halted(halt))
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.DEVNULL,creationflags=HIDE,cwd=cwd) as p:
        p.halt=halt
        with _live_lock:_live.add(p)
        try:
            # stop() 或 kill() 可能正好在启动和登记之间，这里再看一次
            if halted(halt):p.kill()
            try:out,err=p.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                p.kill();p.communicate()
                raise
        finally:
            with _live_lock:_live.discard(p)
    if halted(halt):raise Stopped(halted(halt))
    r=subprocess.CompletedProcess(args,p.returncode,out,err)
    if r.returncode:
        tail=r.stderr.decode('utf-8','replace').strip().splitlines()[-6:]
        raise RuntimeError('FFmpeg 出错：'+' / '.join(tail)[:900])
    return r if binary else r.stderr.decode('utf-8','replace')

def part(out):
    """同目录的临时文件名。几处同时生成同一份文件时各写各的。"""
    return out.with_name(out.stem+'.'+secrets.token_hex(3)+'.part'+out.suffix)

def publish(tmp,out):
    """临时文件写完后改成正式名字。正式文件名由内容决定，已经有了就是同一份，留着原来的：
    别的 FFmpeg 可能正读着它，Windows 不让换掉打开着的文件。"""
    for i in range(40):
        try:return os.rename(tmp,out)
        except FileExistsError:return tmp.unlink(missing_ok=True)
        except PermissionError:
            if i==39:raise
            time.sleep(0.05)

def source(s,raw):
    """素材路径：本机磁盘上的具体文件，格式在支持范围内。"""
    s.check(isinstance(raw,str) and raw.strip(),'请给出素材的完整路径')
    try:p=s.local(raw.strip().strip('"'))
    except FileNotFoundError:raise ValueError(f'找不到素材：{raw.strip()}') from None
    s.check(p.is_file(),f'找不到素材：{p}')
    s.check(p.suffix.lower()[1:] in VIDEO|AUDIO|IMAGES,f'不支持的素材格式：{p.suffix or p.name}（视频 {"/".join(sorted(VIDEO))}，音频 {"/".join(sorted(AUDIO))}，图片 {"/".join(sorted(IMAGES))}）')
    return p

def inputs(p):
    return ['-protocol_whitelist','file','-format_whitelist',FORMATS]

def cached(s,p,what,params,work):
    key=hashlib.sha256(json.dumps([str(p),s.fingerprint(p),what,params],ensure_ascii=False).encode()).hexdigest()[:32]
    f=s.CACHE/'analysis'/(key+'.json')
    if f.is_file():
        try:return json.loads(f.read_text('utf-8'))
        except ValueError:f.unlink(missing_ok=True)
    result=work()
    f.parent.mkdir(parents=True,exist_ok=True)
    tmp=part(f)
    tmp.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
    publish(tmp,f)
    return result

def rate(text):
    try:
        a,b=map(int,text.split('/'))
        return round(a/b,3) if a and b else None
    except (ValueError,AttributeError):return None

def probe(s,raw):
    """时长、画面尺寸、帧率、有没有声音。竖拍手机视频按显示方向给宽高。"""
    p=source(s,raw)
    def work():
        r=subprocess.run([str(s.PROBE),'-v','error',*inputs(p),'-show_entries','stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration,channels,sample_rate,disposition:stream_side_data=rotation:format=duration,format_name','-of','json',str(p)],capture_output=True,creationflags=HIDE,timeout=30,stdin=subprocess.DEVNULL)
        s.check(r.returncode==0,f'读不出素材信息：{p.name}')
        info=json.loads(r.stdout)
        streams=info.get('streams',[])
        video=[x for x in streams if x.get('codec_type')=='video' and not x.get('disposition',{}).get('attached_pic')]
        audio=[x for x in streams if x.get('codec_type')=='audio']
        fmt=info.get('format',{})
        ext=p.suffix.lower()[1:]
        out=dict(path=str(p),label=p.name,audio=bool(audio))
        if ext in IMAGES:
            s.check(video,f'读不出图片：{p.name}')
            out.update(kind='image',duration=None,width=video[0]['width'],height=video[0]['height'],audio=False)
            return out
        total=float(fmt.get('duration') or 0)
        if video and ext in VIDEO:
            v=video[0]
            w,h=v['width'],v['height']
            turn=next((abs(round(float(d.get('rotation',0)))) for d in v.get('side_data_list',[]) if 'rotation' in d),0)
            if turn%180==90:w,h=h,w
            dur=float(v.get('duration') or total)
            out.update(kind='video',duration=round(min(dur,total) if total else dur,6),width=w,height=h,fps=rate(v.get('avg_frame_rate')) or rate(v.get('r_frame_rate')))
        else:
            s.check(audio,f'素材里没有画面也没有声音：{p.name}')
            out.update(kind='audio',duration=round(float(audio[0].get('duration') or total),6))
        s.check(out['duration'] and 0<out['duration']<=LONGEST,f'素材时长无效或超过 4 小时：{p.name}')
        if audio:out.update(channels=audio[0].get('channels'),sample_rate=int(audio[0].get('sample_rate') or 0))
        return out
    return cached(s,p,'probe',1,work)

def window(start,end):
    args=[]
    if start:args+=['-ss',f'{float(start):.3f}']
    if end:args+=['-to',f'{float(end):.3f}']
    return args

def scenes(s,raw,threshold=10,start=None,end=None):
    """镜头切换点。threshold 是 0～100 的画面变化程度，越小越敏感。"""
    p=source(s,raw)
    s.check(probe(s,raw)['kind']=='video','只有视频能找镜头切换')
    s.check(type(threshold) in (int,float) and 1<=threshold<=60,'threshold 需在 1～60 之间')
    def work():
        log=run(s,[str(s.FF),'-nostdin','-hide_banner','-v','info',*window(start,end),*inputs(p),'-i',str(p),'-map','0:v:0','-an','-vf',f'scale=240:-2,scdet=threshold={threshold}','-f','null','-'])
        base=float(start or 0)
        return [dict(time=round(float(m[2])+base,3),score=round(float(m[1]),1)) for m in re.finditer(r'lavfi\.scd\.score:\s*([\d.]+),\s*lavfi\.scd\.time:\s*([\d.]+)',log)]
    return cached(s,p,'scenes',[threshold,start,end],work)

def silence(s,raw,noise=-35,minimum=0.4):
    """静音段，可用来找停顿、剪掉空白。noise 是判为静音的音量（dB），minimum 是最短秒数。"""
    p=source(s,raw)
    s.check(probe(s,raw)['audio'],'这份素材没有声音')
    s.check(type(noise) in (int,float) and -90<=noise<=-5 and type(minimum) in (int,float) and 0.05<=minimum<=30,'noise 需在 -90～-5，minimum 需在 0.05～30 秒')
    def work():
        log=run(s,[str(s.FF),'-nostdin','-hide_banner','-v','info',*inputs(p),'-i',str(p),'-map','0:a:0','-vn','-af',f'silencedetect=n={noise}dB:d={minimum}','-f','null','-'])
        spans=[];begin=None
        for m in re.finditer(r'silence_(start|end):\s*(-?[\d.]+)',log):
            if m[1]=='start':begin=max(0,float(m[2]))
            elif begin is not None:spans.append(dict(start=round(begin,3),end=round(float(m[2]),3)));begin=None
        if begin is not None:spans.append(dict(start=round(begin,3),end=probe(s,raw)['duration']))
        return spans
    return cached(s,p,'silence',[noise,minimum],work)

def loudness(s,raw):
    """整体响度（LUFS）、响度范围（LU）和峰值（dBFS）。"""
    p=source(s,raw)
    s.check(probe(s,raw)['audio'],'这份素材没有声音')
    def work():
        log=run(s,[str(s.FF),'-nostdin','-hide_banner','-v','info',*inputs(p),'-i',str(p),'-map','0:a:0','-vn','-af','ebur128=peak=true:framelog=quiet','-f','null','-'])
        part=log[log.rfind('Summary:'):]
        pick=lambda k:float(re.search(k+r':\s*(-?[\d.]+|-inf)',part)[1].replace('-inf','-120'))
        return dict(integrated=pick('I'),range=pick('LRA'),peak=pick('Peak'))
    return cached(s,p,'loudness',1,work)

def pcm(s,p,rate=22050):
    r=run(s,[str(s.FF),'-nostdin','-v','error',*inputs(p),'-i',str(p),'-map','0:a:0','-vn','-ac','1','-ar',str(rate),'-f','f32le','pipe:1'],binary=True,timeout=900)
    import numpy as np
    return np.frombuffer(r.stdout,np.float32)

def beats(s,raw):
    """节拍：估计的速度（BPM）、每一拍的时间、明显的重音，以及每 0.5 秒的能量（dB）。

    做法是常见的频谱通量起音检测，加自相关估速和动态规划找拍。适合有稳定节奏的音乐，
    人声、环境声这类没有节拍的素材，速度和拍点只作参考。
    """
    p=source(s,raw)
    s.check(probe(s,raw)['audio'],'这份素材没有声音')
    def work():
        import numpy as np
        sr,hop,n=22050,512,2048
        x=pcm(s,p,sr)
        s.check(len(x)>sr,'声音太短，不到 1 秒')
        x=x[:sr*1200]
        step=sr//2
        rms=[float(np.sqrt(np.mean(np.square(x[i:i+step],dtype=np.float64)))) for i in range(0,len(x)-step+1,step)]
        energy=[round(20*math.log10(max(v,1e-6)),1) for v in rms]
        frames=1+(len(x)-n)//hop
        win=np.hanning(n).astype(np.float32)
        flux=np.zeros(frames,np.float32)
        prev=None
        for a in range(0,frames,1024):
            b=min(frames,a+1024)
            idx=np.arange(a,b)[:,None]*hop+np.arange(n)[None,:]
            mag=np.log1p(10*np.abs(np.fft.rfft(x[idx]*win,axis=1)))
            if prev is not None:mag=np.vstack([prev,mag])
            d=np.maximum(0,np.diff(mag,axis=0)).sum(axis=1)
            flux[a+(0 if prev is not None else 1):b]=d
            prev=mag[-1:]
        fr=sr/hop
        k=max(1,int(fr*0.5))
        local=np.convolve(flux,np.ones(k)/k,mode='same')
        env=np.maximum(0,flux-local)
        env=env/(env.max() or 1)
        spec=np.fft.rfft(env-env.mean(),2*len(env))
        ac=np.fft.irfft(np.abs(spec)**2)[:len(env)]
        bpm=np.arange(60,201)
        lags=fr*60/bpm
        score=np.interp(lags,np.arange(len(ac)),ac)*np.exp(-0.5*(np.log2(bpm/120)/1.0)**2)
        tempo=float(bpm[int(np.argmax(score))])
        period=fr*60/tempo
        # 动态规划：每一拍都尽量落在起音上，相邻两拍的间隔尽量接近 period。
        best=env.astype(np.float64).copy()
        back=np.full(len(env),-1)
        lo,hi=int(round(period/2)),int(round(period*2))
        for t in range(lo,len(env)):
            a,b=max(0,t-hi),t-lo+1
            if b<=a:continue
            prevs=np.arange(a,b)
            cost=best[prevs]-100*np.log((t-prevs)/period)**2
            j=int(np.argmax(cost))
            if cost[j]>0:best[t]+=cost[j];back[t]=prevs[j]
        tail=len(env)-int(period)
        t=int(np.argmax(best[max(0,tail):]))+max(0,tail)
        beat=[]
        while t>=0:
            beat.append(t);t=back[t]
        beat=[round(i*hop/sr,3) for i in reversed(beat)]
        peaks=[i for i in range(1,len(env)-1) if env[i]>=0.3 and env[i]>=env[i-1] and env[i]>env[i+1]]
        accents=[];last=-1e9
        for i in peaks:
            if i-last>=fr*0.1:accents.append(round(i*hop/sr,3));last=i
        return dict(tempo=tempo,beats=beat,accents=accents[:3000],energy_step=0.5,energy=energy)
    return cached(s,p,'beats',1,work)

def grab(s,p,t,width,out):
    if out.is_file():return out
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=part(out)
    if p.suffix.lower()[1:] in IMAGES:
        args=[str(s.FF),'-nostdin','-v','error','-y','-f','image2',*inputs(p),'-i',str(p)]
    else:
        args=[str(s.FF),'-nostdin','-v','error','-y','-ss',f'{t:.3f}',*inputs(p),'-i',str(p)]
    try:
        run(s,args+['-map','0:v:0','-frames:v','1','-vf',f'scale={width}:-2','-q:v','3','-f','image2','-c:v','mjpeg',str(tmp)],timeout=60)
        publish(tmp,out)
    finally:tmp.unlink(missing_ok=True)
    return out

def tile(paths,labels,columns,out):
    """把若干帧拼成一张图，每格左下角标时间。"""
    from PIL import Image, ImageDraw, ImageFont
    ims=[Image.open(x).convert('RGB') for x in paths]
    try:
        w=max(i.width for i in ims);h=max(i.height for i in ims)
        rows=math.ceil(len(ims)/columns)
        gap=4
        sheet=Image.new('RGB',(columns*w+(columns+1)*gap,rows*h+(rows+1)*gap),(24,24,24))
        font=ImageFont.load_default(size=max(12,h//12))
        draw=ImageDraw.Draw(sheet)
        for i,(im,label) in enumerate(zip(ims,labels)):
            x=gap+(i%columns)*(w+gap);y=gap+(i//columns)*(h+gap)
            sheet.paste(im,(x,y))
            box=draw.textbbox((0,0),label,font=font)
            draw.rectangle((x,y+h-(box[3]-box[1])-10,x+box[2]-box[0]+12,y+h),fill=(0,0,0))
            draw.text((x+6,y+h-(box[3]-box[1])-7-box[1]),label,fill=(255,255,255),font=font)
        out.parent.mkdir(parents=True,exist_ok=True)
        tmp=part(out)
        sheet.save(tmp,'JPEG',quality=86)
        publish(tmp,out)
    finally:
        for im in ims:im.close()
    return out

def stamp(t):
    m,sec=divmod(t,60)
    return f'{int(m)}:{sec:05.2f}'

def times(duration,count=None,at=None,start=0,end=None):
    if at is not None:
        assert isinstance(at,list) and 0<len(at)<=48 and all(type(t) in (int,float) and 0<=t for t in at),'times 需要 1～48 个时间点'
        return [float(t) for t in at]
    count=count or 12
    assert type(count) is int and 1<=count<=48,'count 需在 1～48 之间'
    end=duration if end is None else min(end,duration)
    assert 0<=start<end,'起止时间无效'
    span=end-start
    return [round(start+span*(i+0.5)/count,3) for i in range(count)]

def sheet(s,raw,count=None,at=None,start=0,end=None,width=320,columns=4):
    """素材的多帧拼图：均匀取 count 帧，或取 at 指定的时间点。返回拼图路径和每格时间。"""
    p=source(s,raw)
    info=probe(s,raw)
    s.check(info['kind'] in ('video','image'),'只有视频和图片能拼帧')
    s.check(type(width) is int and 80<=width<=960 and type(columns) is int and 1<=columns<=8,'width 需在 80～960，columns 需在 1～8')
    try:ts=[0.0] if info['kind']=='image' else times(info['duration'],count,at,start,end)
    except AssertionError as e:raise ValueError(str(e))
    ts=[min(t,max(0,info['duration']-0.05)) if info['duration'] else 0 for t in ts]
    key=lambda t:hashlib.sha256(json.dumps([str(p),s.fingerprint(p),round(t,3),width]).encode()).hexdigest()[:24]
    folder=s.CACHE/'frames'
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        files=list(pool.map(lambda t:grab(s,p,t,width,folder/(key(t)+'.jpg')),ts))
    name=hashlib.sha256(json.dumps([str(p),s.fingerprint(p),ts,width,columns]).encode()).hexdigest()[:24]
    out=tile(files,[stamp(t) for t in ts],min(columns,len(ts)),s.CACHE/'sheets'/(name+'.jpg'))
    return dict(path=str(out),times=ts)
