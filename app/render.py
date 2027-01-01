"""剪辑出片：把时间线的一段画成 FFmpeg 滤镜图，渲染预览、截图和成片。

预览按 2 秒一段渲染。每段按它用到的内容（片段、素材文件的大小和修改时间、文字）算指纹，
存在工程的 .inking/cache 里；下一步只重渲改到的段，再拼成这一步的预览片。

画面规则：
- 视频轨和文字轨按 tracks 里的顺序从下往上叠，主轨在最底下。文字轨在哪一层就盖住它下面的画面。
- 片段按 fit 放进画布，再按 scale、x、y、rotate 变换；x、y 是中心相对画布中心的偏移，按画布宽高的比例。
- 转场以剪接点为中心，前后各占一半，前一段往后延、后一段往前延；素材不够长就停在首帧或尾帧。
- 时间都对齐到画布帧率的帧上。
"""
import concurrent.futures, copy, hashlib, json, math, os, re, secrets, shutil, threading, time
from fractions import Fraction
from pathlib import Path
import timeline as T
import analyze as A
from analyze import FORMATS, part, publish, run, tile, stamp

VERSION=3          # 改了滤镜图的画法就加一，旧缓存自动作废
CHUNK=2            # 预览每段秒数
EXPORT_CHUNK=10    # 导出每段秒数
CLARITY=(540,720,1080)   # 预览清晰度：画面短边的像素数，人在剪辑页选，整台电脑共用一个
PARALLEL=max(1,min(3,(os.cpu_count() or 4)//4))
KEEP_PREVIEWS=40
PREVIEW_BYTES=3e9
XFADE={'dissolve':'fade','scatter':'dissolve'}   # 转场名到 FFmpeg xfade 名称
QUALITY={'draft':('veryfast',24),'standard':('medium',20),'high':('slow',17)}
WL=['-protocol_whitelist','file','-format_whitelist',FORMATS]

def rate(fps):
    if fps in T.NTSC:return Fraction(round(fps*1.001)*1000,1001)
    return Fraction(int(fps))

def even(v):
    return max(2,int(round(v/2))*2)

def sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()[:32]

class Layout:
    """时间线按帧排好：每条视频轨分成若干组（组内片段由转场连着），文字和声音各一张表。"""
    def __init__(self,s,tl):
        self.tl=tl
        cv=tl['canvas']
        self.r=rate(cv['fps'])
        self.W,self.H=cv['width'],cv['height']
        self.bg='0x'+cv.get('background','#000000')[1:7]
        self.layers=[];self.texts=[];self.sounds=[];self.total=0
        self.stamps={}
        for m in tl['media'].values():
            try:self.stamps[m['path']]=s.fingerprint(Path(m['path']))
            except OSError:raise ValueError(f'素材不见了：{m["path"]}') from None
        for layer,t in enumerate(tl['tracks']):
            if t['kind']=='text':
                for c in sorted(t['clips'],key=lambda c:c['at']):
                    fa,fe=self.frame(c['at']),self.frame(T.end(c))
                    self.total=max(self.total,fe)
                    if fe>fa and not t.get('hidden'):self.texts.append(dict(fa=fa,fe=fe,layer=layer,c=c))
                continue
            items=[]
            for c in sorted(t['clips'],key=lambda c:c['at']):
                fa,fe=self.frame(c['at']),self.frame(T.end(c))
                self.total=max(self.total,fe)
                if fe<=fa:continue
                it=dict(c=c,m=tl['media'][c['media']],fa=fa,fe=fe,vs=fa,ve=fe,fd=0,fo=0,type=None)
                tr=c.get('transition') if t['kind']=='video' else None
                if tr and items and abs(items[-1]['fe']-fa)<=1:
                    prev=items[-1]
                    fd=min(self.frame(tr['duration']),prev['fe']-prev['fa'],fe-fa)
                    if fd>=2:
                        half=fd//2
                        it.update(vs=fa-half,fd=fd,type=tr['type'])
                        prev.update(ve=fa-half+fd,fo=fd)
                items.append(it)
            if t['kind']=='video' and not t.get('hidden'):
                groups=[]
                for it in items:
                    if it['fd'] and groups:groups[-1].append(it)
                    else:groups.append([it])
                self.layers.append((layer,groups))
            if not t.get('muted'):
                self.sounds+=[it for it in items if it['m'].get('audio') and T.get(it['c'],'volume')>0]

    def frame(self,t):
        return round(Fraction(t)*self.r)

    def sec(self,frames):
        return float(Fraction(frames)/self.r)

    def ts(self,frames):
        return f'{self.sec(frames):.6f}'

    def move(self,frames):
        """把画面整体平移若干帧。setpts 会舍去小数，秒数写成小数就可能早一帧，片段末尾便漏出一帧底色，所以按整帧算。"""
        return f'setpts=PTS+round(({frames})*{self.r.denominator}/{self.r.numerator}/TB)'

    def size(self,short):
        k=min(1,short/min(self.W,self.H))
        return even(self.W*k),even(self.H*k)

    def pick(self,w0,w1):
        """这一段用到的片段组，以及每段要解码的起止帧。"""
        out=[]
        for layer,groups in self.layers:
            for g in groups:
                sel=[it for it in g if it['vs']<w1 and it['ve']>w0]
                if not sel:continue
                ds=[it['vs'] for it in sel];de=[it['ve'] for it in sel]
                ds[0]=max(sel[0]['vs'],w0)
                if len(sel)>1 and ds[0]>sel[1]['vs']:ds[0]=sel[1]['vs']
                de[-1]=min(sel[-1]['ve'],w1)
                if len(sel)>1:de[-1]=max(de[-1],min(sel[-1]['ve'],sel[-1]['vs']+sel[-1]['fd']))
                out.append((sel,ds,de,layer))
        return out

    def key(self,w0,w1,size,mode):
        groups=[[layer]+[dict(c=it['c'],m=it['m'],stamp=self.stamps[it['m']['path']],**{k:it[k] for k in ('fa','fe','vs','ve','fd','type')}) for it in sel] for sel,_,_,layer in self.pick(w0,w1)]
        texts=[e for e in self.texts if e['fa']<w1 and e['fe']>w0]
        return sha([VERSION,mode,size,str(self.r),self.bg,self.W,self.H,w0,w1,groups,texts])

# ---------- 画面里的位置 ----------

def placement(tl,c,m=None):
    """片段在画布上的中心、宽高（像素）和旋转角度（顺时针为正）。和 clip_chain 的算法一致；文字按字数估算。"""
    W,H=tl['canvas']['width'],tl['canvas']['height']
    if 'text' in c:
        fs=T.get(c,'size')*H
        lines=c['text'].split('\n')
        w=max(sum(1 if ord(ch)>=0x2e80 else 0.55 for ch in l) for l in lines)*fs
        h=len(lines)*fs*1.25
        px,py=(0.5+T.get(c,'x'))*W,(0.5+T.get(c,'y'))*H
        align=T.get(c,'align')
        return (px+w/2 if align=='left' else px-w/2 if align=='right' else px),py,w,h,0
    sw,sh=m['width'],m['height']
    cw,ch=(c['crop'][2]*sw,c['crop'][3]*sh) if c.get('crop') else (sw,sh)
    sc=T.get(c,'scale');fit=T.get(c,'fit')
    if fit=='stretch':tw,th=W*sc,H*sc
    else:
        z=(min if fit=='contain' else max)(W/cw,H/ch)*sc
        tw,th=cw*z,ch*z
    return W/2+T.get(c,'x')*W,H/2+T.get(c,'y')*H,tw,th,T.get(c,'rotate')

def corners(tl,cx,cy,w,h,deg):
    """四个角（左上、右上、右下、左下），按画布宽高的比例。"""
    W,H=tl['canvas']['width'],tl['canvas']['height']
    a=math.radians(deg);co,si=math.cos(a),math.sin(a)
    return [[round((cx+dx*co-dy*si)/W,4),round((cy+dx*si+dy*co)/H,4)] for dx,dy in ((-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2))]

def source_time(c,m,t):
    """时间线上 t 秒对应素材里的第几秒。"""
    if m['kind']=='image':return 0
    v=c['in']+(min(max(t,c['at']),T.end(c))-c['at'])*T.get(c,'speed')
    return round(max(0,min(v,m['duration']-0.05)),3)

def layers_at(tl,t):
    """t 秒时画面里看得见的片段，最上面的排在最前。转场时前后两段都算。"""
    out=[];layer=0
    for tr in tl['tracks']:
        if tr['kind'] not in T.VISUAL:continue
        layer+=1
        if tr.get('hidden'):continue
        clips=sorted(tr['clips'],key=lambda c:c['at'])
        spans={c['id']:[c['at'],T.end(c)] for c in clips}
        for a,b in zip(clips,clips[1:]):
            g=b.get('transition')
            if g and abs(T.end(a)-b['at'])<=0.02:
                half=min(g['duration'],T.length(a),T.length(b))/2
                spans[a['id']][1]+=half;spans[b['id']][0]-=half
        for c in clips:
            s0,s1=spans[c['id']]
            if not s0-T.EPS<=t<s1:continue
            m=tl['media'].get(c.get('media'))
            box=corners(tl,*placement(tl,c,m))
            xs,ys=[p[0] for p in box],[p[1] for p in box]
            e={'id':c['id'],'track':tr['id'],'layer':layer,'main':bool(tr.get('main')),'kind':'text' if 'text' in c else m['kind'],
               'label':c.get('label') or (c['text'][:30] if 'text' in c else m.get('label') or Path(m['path']).name),'corners':box,
               'box':[round(min(xs),4),round(min(ys),4),round(max(xs)-min(xs),4),round(max(ys)-min(ys),4)]}
            if m:e['source']=source_time(c,m,t)
            out.append(e)
    return out[::-1]

def clip_frame(s,folder,tl,cid,t=None,width=640):
    """片段素材在 t 秒对应的原始画面（没裁切、没变换），给剪辑页画调整示意用。"""
    from analyze import grab
    _,c=T.find(tl,cid)
    T.need('text' not in c,'文字片段没有素材画面')
    m=tl['media'][c['media']]
    T.need(m['kind']!='audio','音频没有画面')
    src=source_time(c,m,c['at'] if t is None else t)
    width=even(min(int(width),m['width'],1280))
    p=Path(m['path'])
    out=cache(folder)/'frames'/('src-'+sha([m['path'],s.fingerprint(p),src,width])+'.jpg')
    grab(s,p,src,width,out)
    return {'path':str(out),'source':src,'width':m['width'],'height':m['height'],'crop':c.get('crop')}

# ---------- 画面滤镜图 ----------

def clip_chain(lay,it,ds,de,O,size,full,flags):
    """一个片段的输入参数和滤镜链。full=True 时铺成整张透明画布，给转场用。"""
    c,m,r=it['c'],it['m'],lay.r
    ow,oh=size
    n=de-ds
    if m['kind']=='image':
        args=['-loop','1','-framerate',str(r),'-t',lay.ts(n+2),'-f','image2',*WL,'-i',m['path']]
        f=[f'fps={r}',f'trim=end_frame={n}','setpts=PTS-STARTPTS']
    else:
        speed=T.get(c,'speed')
        at=Fraction(it['fa'])/r
        src=lambda fr:c['in']+float(Fraction(fr)/r-at)*speed
        a,b=src(ds),src(de)
        dur=m['duration']
        pre=round(max(0,-a)/speed*r)
        read=min(max(a,0),max(0,dur-0.25))
        skip=round((min(max(a,0),dur)-read)/speed*r)
        span=min(dur,max(b,read+0.05)+0.5)-read
        args=['-ss',f'{read:.6f}','-t',f'{span:.6f}',*WL,'-i',m['path']]
        f=['setpts=PTS-STARTPTS']
        if speed!=1:f.append(f'setpts=PTS/{speed}')
        f+=[f'fps={r}',f'tpad=start={pre}:stop={n+skip+2}:start_mode=clone:stop_mode=clone',f'trim=start_frame={skip}:end_frame={skip+n}','setpts=PTS-STARTPTS']
    sw,sh=m['width'],m['height']
    cx,cy,cw,ch=0,0,sw,sh
    if c.get('crop'):
        x,y,w,h=c['crop'];cx,cy,cw,ch=x*sw,y*sh,w*sw,h*sh
    W,H=lay.W,lay.H
    sc=T.get(c,'scale');fit=T.get(c,'fit')
    if fit=='stretch':tw,th=W*sc,H*sc
    else:
        z=(min if fit=='contain' else max)(W/cw,H/ch)*sc
        tw,th=cw*z,ch*z
    tw,th=tw*ow/W,th*oh/H
    X=(ow-tw)/2+T.get(c,'x')*ow
    Y=(oh-th)/2+T.get(c,'y')*oh
    rot=T.get(c,'rotate')%360
    visible=True
    def crop(x0,y0,w,h):
        x0,y0=max(0,min(sw-1,round(x0))),max(0,min(sh-1,round(y0)))
        w,h=max(1,min(sw-x0,round(w))),max(1,min(sh-y0,round(h)))
        if (x0,y0,w,h)!=(0,0,sw,sh):f.append(f'crop={w}:{h}:{x0}:{y0}')
    if not rot:
        x0,y0,x1,y1=max(0,X),max(0,Y),min(ow,X+tw),min(oh,Y+th)
        if x1-x0<1 or y1-y0<1:visible=False;px=py=0
        else:
            px,py=math.floor(x0/2)*2,math.floor(y0/2)*2
            qx,qy=min(ow,math.ceil(x1/2)*2),min(oh,math.ceil(y1/2)*2)
            fx,fy=cw/tw,ch/th
            sx0,sy0=max(cx,cx+(px-X)*fx),max(cy,cy+(py-Y)*fy)
            sx1,sy1=min(cx+cw,cx+(qx-X)*fx),min(cy+ch,cy+(qy-Y)*fy)
            crop(sx0,sy0,sx1-sx0,sy1-sy0)
            f.append(f'scale={qx-px}:{qy-py}:flags={flags}')
            iw,ih=qx-px,qy-py
    else:
        crop(cx,cy,cw,ch)
        iw,ih=even(tw),even(th)
        f.append(f'scale={iw}:{ih}:flags={flags}')
    if visible:
        g=c.get('color')
        if g:f.append('eq='+':'.join(f'{k}={g.get(k,T.GRADE[k][2])}' for k in T.GRADE))
        f.append('format=yuva420p')
        if rot:
            a=math.radians(rot)
            rw,rh=even(abs(iw*math.cos(a))+abs(ih*math.sin(a))+1),even(abs(iw*math.sin(a))+abs(ih*math.cos(a))+1)
            f.append(f'rotate=a={a:.6f}:ow={rw}:oh={rh}:c=none')
            px,py=round(X+tw/2-rw/2),round(Y+th/2-rh/2)
            iw,ih=rw,rh
        op=T.get(c,'opacity')
        if op<1:f.append(f'lutyuv=a=val*{op}')
        if full:
            ix0,iy0=max(0,-px),max(0,-py)
            ix1,iy1=min(iw,ow-px),min(ih,oh-py)
            if ix1-ix0<2 or iy1-iy0<2:visible=False
            else:
                if (ix0,iy0,ix1,iy1)!=(0,0,iw,ih):
                    f.append(f'crop={ix1-ix0}:{iy1-iy0}:{ix0}:{iy0}');px+=ix0;py+=iy0
                f.append(f'pad={ow}:{oh}:{px}:{py}:color=black@0')
    if not visible:
        if not full:return None
        f+=['format=yuva420p','crop=2:2:0:0','lutyuv=a=0',f'pad={ow}:{oh}:0:0:color=black@0']
    span=(it['fe']-it['fa'])/r
    fi,fo=min(T.get(c,'fade_in'),span),min(T.get(c,'fade_out'),span)
    if fi or fo:
        if ds!=it['vs']:f.append(lay.move(ds-it['vs']))
        if fi:f.append(f'fade=t=in:st={lay.ts(it["fa"]-it["vs"])}:d={float(fi):.6f}:alpha=1')
        if fo:f.append(f'fade=t=out:st={lay.sec(it["fe"]-it["vs"])-float(fo):.6f}:d={float(fo):.6f}:alpha=1')
        shift=it['vs']-O
    else:shift=ds-O
    if shift:f.append(lay.move(shift))
    return args,f,(0,0) if full else (px,py)

def build(lay,w0,w1,size,mode):
    """一段时间 [w0, w1)（帧号）的输入参数、滤镜图和各文字层的字幕。"""
    flags='bicubic'
    picked=lay.pick(w0,w1)
    O=min([w0]+[ds[0] for _,ds,_,_ in picked])
    ow,oh=size
    args=['-f','lavfi','-i',f'color=c={lay.bg}:s={ow}x{oh}:r={lay.r}:d={lay.ts(w1-O)}']
    graph=[];acc='0:v';k=0
    def add(a,f):
        nonlocal k
        k+=1
        args.extend(a)
        graph.append(f'[{k}:v]'+','.join(f)+f'[v{k}]')
        return f'v{k}'
    events=[e for e in lay.texts if e['fa']<w1 and e['fe']>w0]
    # 视频组和文字层按所在层从下往上排。文字层用字幕滤镜画在已经叠好的画面上，时间是整条时间线的绝对时间。
    stack=[(layer,0,p) for *p,layer in picked]+[(layer,1,None) for layer in sorted({e['layer'] for e in events})]
    subs=[]
    for layer,is_text,p in sorted(stack,key=lambda x:(x[0],x[1])):
        if is_text:
            subs.append(ass(lay,[e for e in events if e['layer']==layer]))
            graph.append(f'[{acc}]{lay.move(O)},subtitles=filename={{ASS{len(subs)-1}}},setpts=PTS-STARTPTS[s{len(subs)}]');acc=f's{len(subs)}'
            continue
        sel,ds,de=p
        if len(sel)==1:
            got=clip_chain(lay,sel[0],ds[0],de[0],O,size,False,flags)
            if not got:continue
            a,f,(px,py)=got
            label=add(a,f)
            graph.append(f'[{acc}][{label}]overlay=x={px}:y={py}:eof_action=pass[o{k}]');acc=f'o{k}'
            continue
        labels=[add(*clip_chain(lay,it,d0,d1,O,size,True,flags)[:2]) for it,d0,d1 in zip(sel,ds,de)]
        cur=labels[0]
        for j in range(1,len(sel)):
            off=lay.sec(sel[j]['vs']-ds[0])
            graph.append(f'[{cur}][{labels[j]}]xfade=transition={XFADE.get(sel[j]["type"],sel[j]["type"])}:duration={lay.ts(sel[j]["fd"])}:offset={off:.6f}[x{k}_{j}]')
            cur=f'x{k}_{j}'
        graph.append(f'[{acc}][{cur}]overlay=x=0:y=0:eof_action=pass[o{k}]');acc=f'o{k}'
    post=[]
    if O<w0:post+=[f'trim=start_frame={w0-O}:end_frame={w1-O}','setpts=PTS-STARTPTS']
    post.append('format=yuvj420p' if mode=='frame' else 'format=yuv420p')
    graph.append(f'[{acc}]'+','.join(post)+'[vout]')
    return args,';'.join(graph),subs

def ass_color(v):
    return f'&H{v[5:7]}{v[3:5]}{v[1:3]}&',f'&H{255-int(v[7:9] or "FF",16):02X}&'

def ass_time(sec):
    # 字幕只精确到百分之一秒，往前让几毫秒，免得取整后晚一帧才出来
    cs=math.floor(max(0,sec-0.004)*100+1e-6)
    h,cs=divmod(cs,360000);m,cs=divmod(cs,6000);s_,cs=divmod(cs,100)
    return f'{h}:{m:02d}:{s_:02d}.{cs:02d}'

def ass(lay,events):
    W,H=lay.W,lay.H
    lines=['[Script Info]','ScriptType: v4.00+',f'PlayResX: {W}',f'PlayResY: {H}','WrapStyle: 0','ScaledBorderAndShadow: yes','YCbCr Matrix: None','',
           '[V4+ Styles]','Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
           f'Style: Default,{T.DEFAULT["font"]},{round(H*0.06)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,{H*0.003:.2f},0,5,{round(W*0.04)},{round(W*0.04)},0,1','',
           '[Events]','Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    for e in events:
        c=e['c'];g=lambda k:T.get(c,k)
        fill,fa_=ass_color(g('fill'));line,la=ass_color(g('outline'))
        tags=[f'\\an{ {"left":4,"center":5,"right":6}[g("align")]}',f'\\pos({(0.5+g("x"))*W:.1f},{(0.5+g("y"))*H:.1f})',f'\\fn{g("font")}',f'\\fs{g("size")*H:.1f}',
              f'\\1c{fill}\\1a{fa_}\\3c{line}\\3a{la}\\4c&H000000&\\4a&H60&',f'\\bord{g("outline_width")*H:.2f}\\shad{g("shadow")*H:.2f}',f'\\b{int(g("bold"))}\\i{int(g("italic"))}']
        fi,fo=g('fade_in'),g('fade_out')
        if fi or fo:tags.append(f'\\fad({round(fi*1000)},{round(fo*1000)})')
        text=c['text'].replace('\\','＼').replace('{','｛').replace('}','｝').replace('\r','').replace('\n','\\N')
        lines.append(f'Dialogue: {e["layer"]},{ass_time(lay.sec(e["fa"]))},{ass_time(lay.sec(e["fe"]))},Default,,0,0,0,,{{{"".join(tags)}}}{text}')
    return '\n'.join(lines)+'\n'

def render_window(s,lay,w0,w1,size,mode,out,cache,encode):
    args,graph,subs=build(lay,w0,w1,size,mode)
    cwd=None
    for i,sub in enumerate(subs):
        name=sha(sub)+'.ass'
        cwd=cache/'ass'
        cwd.mkdir(parents=True,exist_ok=True)
        if not (cwd/name).is_file():
            tmp=part(cwd/name)
            tmp.write_text(sub,encoding='utf-8')
            publish(tmp,cwd/name)
        graph=graph.replace('{ASS%d}'%i,name)
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=part(out)
    try:
        run(s,[str(s.FF),'-nostdin','-v','error','-y',*args,'-filter_complex',graph,'-map','[vout]','-frames:v',str(w1-w0),*encode,str(tmp)],timeout=900,cwd=cwd)
        publish(tmp,out)
    finally:tmp.unlink(missing_ok=True)
    return out

def preview_encode(lay,frames):
    # 半秒一个关键帧，拖浮标时解码得快
    return ['-c:v','libx264','-preset','superfast','-crf','21','-g',str(max(1,min(frames,round(lay.r/2)))),'-pix_fmt','yuv420p','-an','-threads','4']

# ---------- 声音 ----------

def atempo(speed):
    out=[]
    while speed>2:out.append('atempo=2');speed/=2
    while speed<0.5:out.append('atempo=0.5');speed/=0.5
    if abs(speed-1)>1e-6:out.append(f'atempo={speed:.6f}')
    return out

def sound_key(lay):
    return sha([VERSION,str(lay.r),lay.total,[dict(c=it['c'],path=it['m']['path'],stamp=lay.stamps[it['m']['path']],**{k:it[k] for k in ('fa','fe','vs','ve','fd','fo')}) for it in lay.sounds]])

def render_sound(s,lay,out,bitrate='160k'):
    """整条时间线的声音：每段声音按位置延后，叠在一起，补齐到时间线长度。"""
    r=lay.r;args=[];graph=[];labels=[]
    for it in lay.sounds:
        c,m=it['c'],it['m']
        speed,vol=T.get(c,'speed'),T.get(c,'volume')
        at=Fraction(it['fa'])/r
        src=lambda fr:c['in']+float(Fraction(fr)/r-at)*speed
        a,b=src(it['vs']),min(src(it['ve']),m['duration'])
        lead=0
        if a<0:lead,a=-a/speed,0
        if b-a<0.01:continue
        args+=['-ss',f'{a:.6f}','-t',f'{b-a:.6f}',*WL,'-i',m['path']]
        k=len(labels)
        f=['aresample=48000','aformat=sample_fmts=fltp:channel_layouts=stereo','asetpts=PTS-STARTPTS',*atempo(speed)]
        if vol!=1:f.append(f'volume={vol}')
        start=lay.sec(it['vs'])+lead
        rel=lambda frames:max(0,lay.sec(frames)-start)
        span=(it['fe']-it['fa'])/r
        if it['fd']:f.append(f'afade=t=in:st={rel(it["vs"]):.6f}:d={lay.sec(it["fd"]):.6f}')
        fi=min(T.get(c,'fade_in'),span)
        if fi:f.append(f'afade=t=in:st={rel(it["fa"]):.6f}:d={float(fi):.6f}')
        if it['fo']:f.append(f'afade=t=out:st={rel(it["ve"]-it["fo"]):.6f}:d={lay.sec(it["fo"]):.6f}')
        fo=min(T.get(c,'fade_out'),span)
        if fo:f.append(f'afade=t=out:st={max(0,lay.sec(it["fe"])-float(fo)-start):.6f}:d={float(fo):.6f}')
        f.append(f'adelay={round(start*48000)}S:all=1')
        graph.append(f'[{k}:a]'+','.join(f)+f'[a{k}]')
        labels.append(f'[a{k}]')
    samples=round(lay.sec(lay.total)*48000)
    # 第一段声音不从开头开始时，amix 出来的时间戳会丢，编码就失败，所以按采样数重新编号
    tail=f'asetpts=N/SR/TB,apad=whole_len={samples},atrim=end_sample={samples}[aout]'
    if not labels:
        args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
        graph.append(f'[0:a]atrim=end_sample={samples}[aout]')
    elif len(labels)==1:graph.append(f'{labels[0]}{tail}')
    else:graph.append(''.join(labels)+f'amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0,{tail}')
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=part(out)
    try:
        run(s,[str(s.FF),'-nostdin','-v','error','-y',*args,'-filter_complex',';'.join(graph),'-map','[aout]','-c:a','aac','-b:a',bitrate,'-ar','48000',str(tmp)],timeout=1800)
        publish(tmp,out)
    finally:tmp.unlink(missing_ok=True)
    return out

def join(s,folder,chunks,sound,out):
    """把各段画面接起来，配上声音。各段编码参数相同，直接拷贝不重编码。"""
    listing=folder/('list-'+secrets.token_hex(4)+'.txt')
    listing.write_text(''.join(f"file '{p.name}'\n" for p in chunks),encoding='utf-8')
    tmp=part(out)
    try:
        run(s,[str(s.FF),'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',str(listing),'-i',str(sound),'-map','0:v','-map','1:a','-c','copy','-movflags','+faststart',str(tmp)],timeout=1800)
        publish(tmp,out)
    finally:
        listing.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    return out

# ---------- 预览任务 ----------

_jlock=threading.Lock()
_jobs={}
_clarity=None

def clarity(s):
    global _clarity
    if _clarity is None:
        with s.db() as c:row=c.execute("select body from meta where id='clarity'").fetchone()
        v=int(row[0]) if row and row[0].isdigit() else 0
        _clarity=v if v in CLARITY else 720
    return _clarity

def set_clarity(s,v):
    """换预览清晰度。各步的预览按新清晰度重新渲染，换回来时用原来那份。"""
    global _clarity
    T.need(type(v) is int and v in CLARITY,f'预览清晰度只能是 {"、".join(map(str,CLARITY))}')
    with s.db() as c:c.execute("insert or replace into meta values('clarity',?)",(str(v),))
    _clarity=v
    with _jlock:
        for j in _jobs.values():
            for n in [n for n,x in j['preview'].items() if x['state']!='rendering']:del j['preview'][n]
            for n in j['want']:j['preview'][n]={'state':'queued'}
    return {'clarity':v}

def job(folder):
    with _jlock:
        return _jobs.setdefault(str(folder).casefold(),{'want':set(),'thread':None,'preview':{},'export':None,'exporter':None,'halt':threading.Event()})

def cache(folder):
    return T.home(folder)/'cache'/f'v{VERSION}'

def preview_file(s,folder,n):
    return T.home(folder)/'previews'/f'v{VERSION}-{clarity(s)}'/f'{n:06d}.mp4'

def cover(s,folder,index):
    """工程封面用的预览：优先当前清晰度最新的一步，没有就用别的清晰度或旧版本留下的。"""
    for e in reversed(index):
        f=preview_file(s,folder,e['n'])
        if f.is_file():return f
    return max((T.home(folder)/'previews').glob('**/*.mp4'),key=lambda p:p.name,default=None)

def status(s,folder,n=None):
    j=job(folder)
    with _jlock:
        # 渲染好没有只看文件在不在：片子可能已被清理，或者是换清晰度之前的
        prev={str(k):{'state':'none'} if v['state']=='ready' else dict(v) for k,v in j['preview'].items()}
        exp=dict(j['export']) if j['export'] else None
    if n is not None:
        f=preview_file(s,folder,n)
        if f.is_file():prev[str(n)]={'state':'ready','path':str(f)}
        return prev.get(str(n),{'state':'none'}),exp
    return prev,exp

def schedule(s,folder,n=None):
    """让后台渲染这一步的预览。不给步骤号就渲染最新一步。"""
    if n is None:n=T.state(folder)['head']
    j=job(folder);out=preview_file(s,folder,n)
    with _jlock:
        if out.is_file():
            j['preview'][n]={'state':'ready','path':str(out)}
            return
        j['want'].add(n)
        if j['preview'].get(n,{}).get('state')!='rendering':j['preview'][n]={'state':'queued'}
        if not j['thread'] or not j['thread'].is_alive():
            j['thread']=threading.Thread(target=worker,args=(s,folder,j),daemon=True,name='preview')
            j['thread'].start()

def worker(s,folder,j):
    A.belong(j['halt'])
    while True:
        with _jlock:
            if not j['want'] or A.halted(j['halt']):
                j['thread']=None
                return
            n=max(j['want']);j['want'].discard(n)
        try:preview(s,folder,n,j)
        except Exception as e:
            with _jlock:j['preview'][n]={'state':'error','error':str(e)[:900]}
            if not A.halted(j['halt']):s.record('render.log',e,'preview')

def stop(timeout=10):
    """本机服务退出时调用：停掉所有 FFmpeg，等预览和导出的线程删完没做完的临时文件再走。"""
    A.stop()
    end=time.time()+timeout
    for t in threading.enumerate():
        if t.name in ('preview','export'):t.join(max(0,end-time.time()))

def drop(folder,timeout=15):
    """工程要删了：停掉它的预览和导出，等线程删完临时文件，再把它从任务表里拿掉。停下了返回 True。
    别的工程照常渲染。以后同一个位置再建工程，会拿到新的任务。"""
    key=str(folder).casefold()
    with _jlock:
        j=_jobs.get(key)
        if not j:return True
        j['want'].clear()
        threads=[t for t in (j['thread'],j['exporter']) if t]
    A.kill(j['halt'])
    end=time.time()+timeout
    for t in threads:t.join(max(0,end-time.time()))
    with _jlock:
        if _jobs.get(key) is j:del _jobs[key]
    return not any(t.is_alive() for t in threads)

def preview(s,folder,n,j):
    short=clarity(s);out=preview_file(s,folder,n)
    if out.is_file():
        with _jlock:j['preview'][n]={'state':'ready','path':str(out)}
        return
    lay=Layout(s,T.read_step(folder,n)['timeline'])
    if not lay.total:
        with _jlock:j['preview'][n]={'state':'empty'}
        return
    size=lay.size(short)
    N=max(1,round(CHUNK*lay.r))
    wins=[(a,min(a+N,lay.total)) for a in range(0,lay.total,N)]
    folder_c=cache(folder)/'chunks'
    chunks=[folder_c/(lay.key(a,b,size,'preview')+'.mp4') for a,b in wins]
    todo=[(w,p) for w,p in zip(wins,chunks) if not p.is_file()]
    for p in chunks:
        if p.is_file():os.utime(p)
    info={'state':'rendering','done':len(chunks)-len(todo),'total':len(chunks)+1,'size':list(size)}
    with _jlock:j['preview'][n]=info
    with concurrent.futures.ThreadPoolExecutor(PARALLEL,initializer=A.belong,initargs=(j['halt'],)) as pool:
        futures=[pool.submit(render_window,s,lay,a,b,size,'preview',p,cache(folder),preview_encode(lay,b-a)) for (a,b),p in todo]
        for fu in concurrent.futures.as_completed(futures):
            fu.result()
            with _jlock:
                info['done']+=1
                newer=j['want'] and max(j['want'])>n or _clarity!=short
            if newer:
                for other in futures:other.cancel()
                with _jlock:j['preview'][n]={'state':'skipped'}
                return
    sound=cache(folder)/'sound'/(sound_key(lay)+'.m4a')
    if not sound.is_file():render_sound(s,lay,sound)
    out.parent.mkdir(parents=True,exist_ok=True)
    join(s,folder_c,chunks,sound,out)
    with _jlock:j['preview'][n]={'state':'ready','path':str(out),'size':list(size)}
    prune(folder,chunks)

def prune(folder,keep):
    """每种清晰度的预览片只留最近渲染的 40 份，预览片和分段缓存各自超过 3 GB 时删最久的。旧版画法留下的全部删掉。"""
    def drop(p):
        try:p.unlink(missing_ok=True)
        except OSError:pass          # 正在播放的那份删不掉，下次再删
    root=T.home(folder)/'previews'
    left=PREVIEW_BYTES;seen={}
    # 按渲染的先后留，不按步骤号：人回头点很早的一步，刚渲好的那份不能马上删掉
    for p in sorted(root.glob('**/*.mp4'),key=lambda p:p.stat().st_mtime_ns,reverse=True):
        size=p.stat().st_size
        k=seen[p.parent]=seen.get(p.parent,0)+1
        left-=size
        if not p.parent.name.startswith(f'v{VERSION}-') or k>KEEP_PREVIEWS or k>1 and left<0:drop(p);left+=size
    for d in cache(folder).parent.glob('v*'):
        if d!=cache(folder):shutil.rmtree(d,ignore_errors=True)
    files=sorted(cache(folder).glob('chunks/*.mp4'),key=lambda p:p.stat().st_mtime)
    size=sum(p.stat().st_size for p in files)
    keep=set(keep)
    for p in files:
        if size<3e9:break
        if p in keep:continue
        size-=p.stat().st_size
        drop(p)

# ---------- 截图 ----------

def frame(s,folder,tl,t,width=960):
    """时间线在 t 秒的画面，存成 JPG。返回路径和实际取到的时间（对齐到帧）。"""
    lay=Layout(s,tl)
    T.need(lay.total,'时间线是空的，先放片段')
    T.need(type(width) is int and 64<=width<=3840,'width 需在 64～3840 之间')
    T.need(type(t) in (int,float) and t>=0,'t 需要不小于 0 的秒数')
    f=min(lay.frame(t),lay.total-1)
    size=(even(width),even(width*lay.H/lay.W))
    out=cache(folder)/'frames'/(lay.key(f,f+1,size,'frame')+'.jpg')
    if not out.is_file():render_window(s,lay,f,f+1,size,'frame',out,cache(folder),['-q:v','3','-c:v','mjpeg','-f','image2'])
    return out,round(lay.sec(f),3)

def sheet(s,folder,tl,times,width=480,columns=4):
    """多个时间点的画面拼成一张图，每格标时间。"""
    T.need(isinstance(times,list) and 0<len(times)<=48,'需要 1～48 个时间点')
    T.need(type(columns) is int and 1<=columns<=8,'columns 需在 1～8 之间')
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        got=list(pool.map(lambda t:frame(s,folder,tl,t,width),times))
    name=sha([str(p) for p,_ in got]+[columns])
    out=tile([p for p,_ in got],[stamp(t) for _,t in got],min(columns,len(got)),cache(folder)/'sheets'/(name+'.jpg'))
    return out,[t for _,t in got]

# ---------- 导出 ----------

def export(s,folder,n,name,quality='standard',by='agent'):
    """在后台导出第 n 步的成片到工程的 exports 目录。人导出的（by 是 human）记成一个历史版本。"""
    T.need(quality in QUALITY,f'quality 只能是 {"、".join(QUALITY)}')
    T.need(isinstance(name,str) and 0<len(name.strip())<=80 and not re.search(r'[\x00-\x1f\\/:*?"<>|]',name),'name 需要 1～80 字的文件名，不含 \\ / : * ? " < > |')
    j=job(folder)
    step=T.read_step(folder,n)
    lay=Layout(s,step['timeline'])
    T.need(lay.total,'时间线是空的，没有可导出的内容')
    dest=folder/'exports'
    base=name.strip()
    target=dest/(base+'.mp4')
    i=2
    while target.exists():target=dest/f'{base}-{i}.mp4';i+=1
    with _jlock:
        T.need(not (j['export'] and j['export']['state']=='rendering'),'上一个导出还没完成')
        j['export']={'state':'rendering','step':n,'path':str(target),'done':0,'total':0,'quality':quality,'by':by,'started':time.time()}
        j['exporter']=threading.Thread(target=export_worker,args=(s,folder,lay,target,quality,j),daemon=True,name='export')
        j['exporter'].start()
        return dict(j['export'])

def export_worker(s,folder,lay,target,quality,j):
    A.belong(j['halt'])
    work=cache(folder)/('export-'+secrets.token_hex(4))
    try:
        size=(lay.W,lay.H)
        N=max(1,round(EXPORT_CHUNK*lay.r))
        wins=[(a,min(a+N,lay.total)) for a in range(0,lay.total,N)]
        preset,crf=QUALITY[quality]
        with _jlock:j['export']['total']=len(wins)+1
        chunks=[work/f'{i:05d}.mp4' for i in range(len(wins))]
        enc=lambda frames:['-c:v','libx264','-preset',preset,'-crf',str(crf),'-profile:v','high','-g',str(min(frames,2*N)),'-pix_fmt','yuv420p','-an']
        with concurrent.futures.ThreadPoolExecutor(max(1,PARALLEL-1),initializer=A.belong,initargs=(j['halt'],)) as pool:
            for fu in concurrent.futures.as_completed([pool.submit(render_window,s,lay,a,b,size,'export',p,cache(folder),enc(b-a)) for (a,b),p in zip(wins,chunks)]):
                fu.result()
                with _jlock:j['export']['done']+=1
        sound=render_sound(s,lay,work/'sound.m4a','192k')
        target.parent.mkdir(parents=True,exist_ok=True)
        join(s,work,chunks,sound,target)
        # 历史版本先记好，再报导出完成
        v={'v':T.add_version(folder,j['export']['step'],target,quality)['v']} if j['export']['by']=='human' else {}
        with _jlock:j['export'].update(state='ready',done=j['export']['total'],seconds=round(time.time()-j['export']['started'],1),**v)
    except Exception as e:
        with _jlock:j['export'].update(state='error',error=str(e)[:900])
        if not A.halted(j['halt']):s.record('render.log',e,'export')
    finally:shutil.rmtree(work,ignore_errors=True)
