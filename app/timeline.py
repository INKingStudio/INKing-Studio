"""剪辑工程：timeline.json 的格式、剪辑命令、步骤记录和人的意见。

工程目录：
  studio.json         工程清单，和审片工程共用
  timeline.json       当前时间线。可以用 edit 命令改，也可以直接改这个文件，下次读取时记成一步
  exports/            导出的成片。人导出的默认带版本号 V1、V2，Agent 导出的默认带步骤号
  .inking/steps/      每一步的完整时间线和当时的命令
  .inking/index.json  步骤列表
  .inking/state.json  当前步骤号、是否暂停
  .inking/notes.json  人在跟看时留下的意见
  .inking/versions.json  历史版本：人在剪辑页导出的成片，各记着是第几版、第几步
  .inking/cache/      预览分段和截图，可以删，删了会重算
素材按绝对路径引用，只读不改。时间都按秒记，出片时对齐到帧。

轨道和剪映一样分两组：
- 画面层：视频轨和文字轨。主轨（main: true 的视频轨）在最底下，tracks 里排在它后面的画面轨依次往上叠。
- 音轨：显示在主轨下面，按 tracks 里的先后从上往下排。
"""
import copy, hashlib, json, math, os, re, secrets, threading, time
from datetime import datetime
from pathlib import Path

SCHEMA='inking.timeline/1'
EPS=1e-4
PREFIX={'video':'V','audio':'A','text':'T'}
VISUAL=('video','text')   # 画面层，按 tracks 里的顺序从下往上叠
# dissolve 是交叉溶解（和 fade 一样），scatter 是随机像素溶解，其余名称同 FFmpeg 的 xfade。
TRANSITIONS=tuple('dissolve fade scatter fadeblack fadewhite fadegrays fadefast fadeslow wipeleft wiperight wipeup wipedown '
    'wipetl wipetr wipebl wipebr slideleft slideright slideup slidedown smoothleft smoothright smoothup smoothdown '
    'coverleft coverright coverup coverdown revealleft revealright revealup revealdown circlecrop rectcrop circleopen '
    'circleclose vertopen vertclose horzopen horzclose radial distance pixelize hblur zoomin squeezeh squeezev '
    'diagtl diagtr diagbl diagbr hlslice hrslice vuslice vdslice hlwind hrwind vuwind vdwind'.split())
NTSC=(23.976,29.97,47.952,59.94,119.88)
COLOR=re.compile(r'#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?')
ID=re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,31}')
FONT=re.compile(r'[^\\{}\r\n,]{1,60}')
NUM={'speed':(0.1,16,1),'volume':(0,4,1),'x':(-4,4,0),'y':(-4,4,0),'scale':(0.01,10,1),'rotate':(-360,360,0),
     'opacity':(0,1,1),'fade_in':(0,60,0),'fade_out':(0,60,0),'size':(0.01,0.5,0.06),'outline_width':(0,0.05,0.003),'shadow':(0,0.05,0)}
GRADE={'brightness':(-1,1,0),'contrast':(0,3,1),'saturation':(0,3,1),'gamma':(0.1,10,1)}
FIELDS={
    'video':('media','in','out','at','speed','volume','fit','x','y','scale','rotate','opacity','fade_in','fade_out','crop','transition','color','label'),
    'audio':('media','in','out','at','speed','volume','fade_in','fade_out','label'),
    'text':('text','at','duration','font','size','fill','outline','outline_width','shadow','bold','italic','align','x','y','fade_in','fade_out','label'),
}
REQUIRED={'video':('media','in','out','at'),'audio':('media','in','out','at'),'text':('text','at','duration')}
DEFAULT=dict(fit='contain',font='Microsoft YaHei',fill='#FFFFFF',outline='#000000',bold=False,italic=False,align='center',**{k:v[2] for k,v in NUM.items()})
TEXT_Y=0.38   # 文字默认在画面中心往下 38%，即靠近底部
STAMP=lambda:datetime.now().isoformat(timespec='seconds')

def need(ok,message):
    if not ok:raise ValueError(message)

def get(c,key):
    if key in c:return c[key]
    if key=='y' and 'text' in c:return TEXT_Y
    return DEFAULT.get(key)

def length(c):
    return c['duration'] if 'text' in c else (c['out']-c['in'])/get(c,'speed')

def end(c):
    return c['at']+length(c)

def r6(v):
    v=round(float(v),6)
    return int(v) if v==int(v) else v

def number(v,name,lo,hi):
    need(type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi,f'{name} 需要 {lo}～{hi} 之间的数，收到 {v!r}')
    return v

def seconds(v,name):
    return r6(number(v,name,0,86400))

def total(tl):
    return r6(max((end(c) for t in tl['tracks'] for c in t['clips']),default=0))

# ---------- 校验 ----------

def field(kind,key,v,name=''):
    """校验一个片段字段，返回规范化后的值。"""
    label=f'{name}.{key}' if name else key
    need(key in FIELDS[kind],f'{label}：{ {"video":"视频","audio":"音频","text":"文字"}[kind]}片段没有这个字段，可用：{", ".join(FIELDS[kind])}')
    if key in ('in','out','at'):return seconds(v,label)
    if key=='duration':
        need(type(v) in (int,float) and v>0,f'{label} 需要大于 0 的秒数')
        return seconds(v,label)
    if key in NUM:return number(v,label,*NUM[key][:2])
    if key=='media':
        need(isinstance(v,str) and ID.fullmatch(v),f'{label} 需要素材编号')
        return v
    if key in ('label','text'):
        need(isinstance(v,str) and 0<len(v)<=(2000 if key=='text' else 80) and (key=='text' or '\n' not in v),f'{label} 需要 1～{2000 if key=="text" else 80} 字的文字')
        return v
    if key=='fit':
        need(v in ('contain','cover','stretch'),f'{label} 只能是 contain（完整放进画面）、cover（铺满裁边）或 stretch（拉伸）')
        return v
    if key=='align':
        need(v in ('left','center','right'),f'{label} 只能是 left、center 或 right')
        return v
    if key in ('bold','italic'):
        need(type(v) is bool,f'{label} 需要 true 或 false')
        return v
    if key in ('fill','outline'):
        need(isinstance(v,str) and COLOR.fullmatch(v),f'{label} 需要 #RRGGBB 或 #RRGGBBAA 格式的颜色')
        return v.upper()
    if key=='font':
        need(isinstance(v,str) and FONT.fullmatch(v),f'{label} 需要字体名，不能含逗号、反斜杠和花括号')
        return v
    if key=='crop':
        need(isinstance(v,list) and len(v)==4 and all(type(n) in (int,float) and 0<=n<=1 for n in v) and v[2]>0 and v[3]>0 and v[0]+v[2]<=1.00001 and v[1]+v[3]<=1.00001,f'{label} 需要 [左, 上, 宽, 高]，都是 0～1 的比例')
        return v
    if key=='color':
        need(isinstance(v,dict) and v and set(v)<=set(GRADE),f'{label} 可用 {", ".join(GRADE)}')
        return {k:number(n,f'{label}.{k}',*GRADE[k][:2]) for k,n in v.items()}
    if key=='transition':
        if isinstance(v,str):v={'type':v}
        need(isinstance(v,dict) and set(v)<={'type','duration'},f'{label} 需要 {{"type": 转场名, "duration": 秒数}}')
        kind_=v.get('type','fade')
        need(kind_ in TRANSITIONS,f'{label}.type 不认识 {kind_!r}，可用：{" ".join(TRANSITIONS)}')
        return {'type':kind_,'duration':number(v.get('duration',0.5),label+'.duration',0.04,10)}
    raise ValueError(f'{label}：未处理的字段')

def check_media(mid,m):
    need(ID.fullmatch(mid),f'素材编号 {mid!r} 需要字母开头，只含字母、数字、_ 和 -')
    need(isinstance(m,dict) and isinstance(m.get('path'),str) and re.match(r'[A-Za-z]:\\',m['path']),f'素材 {mid} 需要绝对路径 path')
    need(m.get('kind') in ('video','image','audio'),f'素材 {mid} 的 kind 只能是 video、image 或 audio')
    if m['kind']!='image':need(type(m.get('duration')) in (int,float) and m['duration']>0,f'素材 {mid} 缺少时长')
    if m['kind']!='audio':need(type(m.get('width')) is int and type(m.get('height')) is int and m['width']>0 and m['height']>0,f'素材 {mid} 缺少画面宽高')
    need(type(m.get('audio',False)) is bool,f'素材 {mid} 的 audio 需要 true 或 false')

def validate(tl):
    """检查整条时间线，有错就抛出说明，没错返回提醒列表。"""
    need(isinstance(tl,dict),'时间线需要 JSON 对象')
    need(tl.get('schema')==SCHEMA,f'schema 需要是 {SCHEMA}')
    extra=set(tl)-{'schema','canvas','media','tracks','markers','title'}
    need(not extra,f'时间线顶层不认识：{", ".join(sorted(extra))}')
    cv=tl.get('canvas')
    need(isinstance(cv,dict) and set(cv)<={'width','height','fps','background'},'canvas 需要 width、height、fps，可选 background')
    for k in ('width','height'):need(type(cv.get(k)) is int and 16<=cv[k]<=7680 and cv[k]%2==0,f'canvas.{k} 需要 16～7680 之间的偶数')
    fps=cv.get('fps')
    need(type(fps) in (int,float) and (fps in NTSC or fps==int(fps) and 1<=fps<=120),f'canvas.fps 需要 1～120 的整数，或 {", ".join(map(str,NTSC))}')
    need(COLOR.fullmatch(cv.get('background','#000000')),'canvas.background 需要 #RRGGBB 颜色')
    media=tl.get('media')
    need(isinstance(media,dict),'media 需要对象，键是素材编号')
    for mid,m in media.items():check_media(mid,m)
    tracks=tl.get('tracks')
    need(isinstance(tracks,list) and len(tracks)<=64,'tracks 需要列表，最多 64 条轨道')
    ids=set();warnings=[]
    for t in tracks:
        need(isinstance(t,dict) and isinstance(t.get('id'),str) and ID.fullmatch(t['id']),'每条轨道需要 id')
        need(t['id'] not in ids,f'轨道编号 {t["id"]} 重复')
        ids.add(t['id'])
        need(t.get('kind') in PREFIX,f'轨道 {t["id"]} 的 kind 只能是 video、audio 或 text')
        need(set(t)<={'id','kind','clips','name','hidden','muted','main'},f'轨道 {t["id"]} 不认识：{", ".join(sorted(set(t)-{"id","kind","clips","name","hidden","muted","main"}))}')
        for k in ('hidden','muted','main'):need(type(t.get(k,False)) is bool,f'轨道 {t["id"]} 的 {k} 需要 true 或 false')
        if t.get('main') is False:t.pop('main')
        need(not t.get('main') or t['kind']=='video',f'轨道 {t["id"]}：只有视频轨能当主轨')
        need(isinstance(t.get('name',''),str) and len(t.get('name',''))<=40,f'轨道 {t["id"]} 的 name 最多 40 字')
        need(isinstance(t.get('clips'),list) and len(t['clips'])<=5000,f'轨道 {t["id"]} 的 clips 需要列表')
        for c in t['clips']:
            need(isinstance(c,dict) and isinstance(c.get('id'),str) and ID.fullmatch(c['id']),f'轨道 {t["id"]} 里有片段缺少有效 id')
            need(c['id'] not in ids,f'编号 {c["id"]} 重复')
            ids.add(c['id'])
            for k in REQUIRED[t['kind']]:need(k in c,f'{c["id"]} 缺少 {k}')
            for k in list(c):
                if k!='id':c[k]=field(t['kind'],k,c[k],c['id'])
            if t['kind']=='text':continue
            m=media.get(c['media'])
            need(m,f'{c["id"]} 引用的素材 {c["media"]} 不在 media 里')
            if t['kind']=='video':need(m['kind']!='audio',f'{c["id"]}：音频素材 {c["media"]} 不能放在视频轨')
            else:need(m['audio'],f'{c["id"]}：素材 {c["media"]} 没有声音，不能放在音频轨')
            need(c['out']>c['in']+EPS,f'{c["id"]} 的 out 需要大于 in')
            if m['kind']!='image':need(c['out']<=m['duration']+0.05,f'{c["id"]} 的 out={c["out"]} 超出素材长度 {m["duration"]} 秒')
            if get(c,'fade_in')+get(c,'fade_out')>length(c)+EPS:warnings.append(f'{c["id"]} 的淡入淡出合计长于片段，出片时会按片段长度截短')
        clips=sorted(t['clips'],key=lambda c:c['at'])
        for a,b in zip(clips,clips[1:]):
            need(end(a)<=b['at']+EPS,f'轨道 {t["id"]} 上 {a["id"]}（{a["at"]:g}～{end(a):g} 秒）和 {b["id"]}（从 {b["at"]:g} 秒起）重叠。同一轨道的片段不能重叠，要叠画面请放到另一条轨道')
        for a,b in zip([None]+clips,clips):
            tr=b.get('transition')
            if not tr:continue
            if a is None or abs(end(a)-b['at'])>0.02:warnings.append(f'{b["id"]} 的转场前面没有紧挨着的片段，这个转场不会生效')
            elif tr['duration']>min(length(a),length(b))+EPS:warnings.append(f'{b["id"]} 的转场比相邻片段长，出片时会缩短到较短片段的长度')
    mains=[t for t in tracks if t.get('main')]
    need(len(mains)<=1,f'只能有一条主轨，现在 {", ".join(t["id"] for t in mains)} 都标了 main')
    videos=[t for t in tracks if t['kind']=='video']
    if videos and not mains:
        videos[0]['main']=True;mains=[videos[0]]
    if mains:
        low=next(t for t in tracks if t['kind'] in VISUAL)
        need(low is mains[0],f'主轨 {mains[0]["id"]} 是最底下的画面层，{low["id"]} 要放到它上面（在 tracks 里排到它后面）')
    marks=tl.get('markers',[])
    need(isinstance(marks,list) and len(marks)<=2000,'markers 需要列表')
    for k in marks:
        need(isinstance(k,dict) and set(k)<={'id','at','label'} and isinstance(k.get('id'),str) and ID.fullmatch(k['id']),'每个标记需要 id、at、label')
        need(k['id'] not in ids,f'编号 {k["id"]} 重复')
        ids.add(k['id'])
        seconds(k.get('at'),k['id']+'.at')
        need(isinstance(k.get('label'),str) and 0<len(k['label'])<=200,f'{k["id"]} 的 label 需要 1～200 字')
    need(isinstance(tl.get('title',''),str) and len(tl.get('title',''))<=80,'title 最多 80 字')
    return warnings

def blank(width=1920,height=1080,fps=30,background='#000000',title=''):
    tl={'schema':SCHEMA,'canvas':{'width':width,'height':height,'fps':fps,'background':background},'media':{},
        'tracks':[{'id':'V1','kind':'video','main':True,'clips':[]},{'id':'T1','kind':'text','clips':[]},{'id':'A1','kind':'audio','clips':[]}],'markers':[]}
    if title:tl['title']=title
    validate(tl)
    return tl

# ---------- 剪辑命令 ----------

class Draft(dict):
    """改到一半的时间线。last 是以前编到过几号，见 last_ids。"""
    last={}

def highest(tl,prefix):
    used=[c['id'] for t in tl['tracks'] for c in t['clips']]+list(tl['media'])+[t['id'] for t in tl['tracks']]+[k['id'] for k in tl.get('markers',[])]
    return max([int(x[len(prefix):]) for x in used if re.fullmatch(re.escape(prefix)+r'\d{1,6}',x)],default=0)

def new_id(tl,prefix):
    return f'{prefix}{max(highest(tl,prefix),tl.last.get(prefix,0))+1}'

def track(tl,tid):
    t=next((t for t in tl['tracks'] if t['id']==tid),None)
    need(t,f'没有轨道 {tid}，现有：{", ".join(t["id"] for t in tl["tracks"]) or "无"}')
    return t

def main_track(tl):
    return next((t for t in tl['tracks'] if t.get('main')),None)

def first_track(tl,kind):
    """视频默认放主轨，文字和声音放同类的第一条轨道。没有就新建。"""
    t=main_track(tl) if kind=='video' else next((t for t in tl['tracks'] if t['kind']==kind),None)
    if not t:
        t={'id':new_id(tl,PREFIX[kind]),'kind':kind,'clips':[]}
        if kind=='video':
            t['main']=True
            tl['tracks'].insert(0,t)
        else:place(tl,t,None,None)
    return t

def place(tl,t,above,below):
    """把轨道放到 above 那条的上面，或 below 那条的下面。都不给时，画面层放最上面，音轨放最下面。"""
    need(not (above and below),'above 和 below 只能给一个')
    tracks=tl['tracks']
    visual=t['kind'] in VISUAL
    ref=above or below
    if ref:
        need(ref!=t['id'],'不能相对自己摆放')
        r=track(tl,ref)
        need((r['kind'] in VISUAL)==visual,'视频轨和文字轨只能相对视频轨或文字轨摆放，音轨只能相对音轨摆放')
        need(not (visual and below and r.get('main')),'主轨是最底下的画面层，下面不能再放视频轨或文字轨')
    if t in tracks:tracks.remove(t)
    if ref:
        i=tracks.index(r)
        # 画面层在列表里越靠后越在上面；音轨在列表里越靠后越往下。
        tracks.insert(i+1 if (above if visual else below) else i,t)
    else:
        # 新视频轨放在最上面一条视频轨的上面，文字仍盖在画面上；新文字轨放最上面；新音轨放最下面。
        kinds=('video',) if t['kind']=='video' else VISUAL if visual else ('audio',)
        same=[k for k,x in enumerate(tracks) if x['kind'] in kinds]
        tracks.insert(same[-1]+1 if same else len(tracks),t)

def find(tl,cid):
    for t in tl['tracks']:
        for c in t['clips']:
            if c['id']==cid:return t,c
    raise ValueError(f'没有片段 {cid}')

def track_end(t):
    return r6(max((end(c) for c in t['clips']),default=0))

def shift(t,after,delta,skip=()):
    for c in t['clips']:
        if c['id'] not in skip and c['at']>=after-EPS:
            c['at']=r6(c['at']+delta)
            need(c['at']>=-EPS,f'整体前移后 {c["id"]} 会跑到 0 秒之前')
            c['at']=max(0,c['at'])

def leftover(op,known=()):
    rest=[k for k in op if k not in known]
    need(not rest,f'不认识的字段：{", ".join(rest)}')

def setprops(c,kind,props):
    for k,v in props.items():
        if v is None:
            need(k not in REQUIRED[kind],f'{k} 不能删除')
            c.pop(k,None)
        else:c[k]=field(kind,k,v)

def op_canvas(tl,op,probe):
    cv=tl['canvas']
    leftover(op,('width','height','fps','background'))
    cv.update(op)
    return {'canvas':dict(cv)}

def op_add_media(tl,op,probe):
    leftover(op,('path','id'))
    need(isinstance(op.get('path'),str),'add_media 需要 path')
    info=probe(op['path'])
    for mid,m in tl['media'].items():
        if m['path'].casefold()==info['path'].casefold():return {'id':mid,**summary(info)}
    mid=op.get('id') or new_id(tl,'m')
    need(isinstance(mid,str) and ID.fullmatch(mid) and mid not in tl['media'],f'素材编号 {mid!r} 无效或已存在')
    tl['media'][mid]={k:info[k] for k in ('path','label','kind','duration','width','height','fps','audio') if info.get(k) is not None}
    return {'id':mid,**summary(info)}

def summary(info):
    return {k:info[k] for k in ('kind','duration','width','height','fps','audio') if info.get(k) is not None}

def op_add_track(tl,op,probe):
    leftover(op,('kind','id','name','above','below'))
    kind=op.get('kind')
    need(kind in PREFIX,'add_track 需要 kind：video、audio 或 text')
    tid=op.get('id') or new_id(tl,PREFIX[kind])
    need(isinstance(tid,str) and ID.fullmatch(tid) and all(t['id']!=tid for t in tl['tracks']),f'轨道编号 {tid!r} 无效或已存在')
    t={'id':tid,'kind':kind,'clips':[]}
    if op.get('name'):t['name']=op['name']
    if kind=='video' and not main_track(tl):t['main']=True;tl['tracks'].insert(0,t)
    else:place(tl,t,op.get('above'),op.get('below'))
    return {'id':tid,'main':bool(t.get('main'))}

def op_remove_track(tl,op,probe):
    leftover(op,('track','force'))
    t=track(tl,op.get('track'))
    need(not t.get('main'),f'{t["id"]} 是主轨，不能删除')
    need(not t['clips'] or op.get('force') is True,f'轨道 {t["id"]} 上还有 {len(t["clips"])} 个片段，确定要连片段一起删请加 "force": true')
    tl['tracks'].remove(t)
    return {}

def op_set_track(tl,op,probe):
    leftover(op,('track','name','hidden','muted','above','below'))
    t=track(tl,op.get('track'))
    for k in ('name','hidden','muted'):
        if k in op:
            if op[k] is None:t.pop(k,None)
            else:t[k]=op[k]
    if op.get('above') or op.get('below'):
        need(not t.get('main'),f'{t["id"]} 是主轨，固定在最底下')
        place(tl,t,op.get('above'),op.get('below'))
    return {}

def op_add_clip(tl,op,probe):
    path=op.pop('path',None);mid=op.pop('media',None)
    need(path or mid,'add_clip 需要 media（素材编号）或 path（素材路径）')
    if path:mid=op_add_media(tl,{'path':path},probe)['id']
    m=tl['media'].get(mid)
    need(m,f'没有素材 {mid}')
    tid=op.pop('track',None)
    t=track(tl,tid) if tid else first_track(tl,'audio' if m['kind']=='audio' else 'video')
    need(t['kind']!='text','文字请用 add_text')
    cid=op.pop('id',None) or new_id(tl,'c')
    need(isinstance(cid,str) and ID.fullmatch(cid),f'片段编号 {cid!r} 无效')
    c={'id':cid,'media':mid,'in':seconds(op.pop('in',0),'in')}
    speed=number(op.get('speed',1),'speed',*NUM['speed'][:2])
    dur=op.pop('duration',None);out=op.pop('out',None)
    if out is None:
        if dur is not None:
            need(type(dur) in (int,float) and dur>0,'duration 需要大于 0 的秒数')
            out=c['in']+dur*speed
        else:out=c['in']+3 if m['kind']=='image' else m['duration']
    c['out']=seconds(out,'out')
    ripple=op.pop('ripple',False)
    at=op.pop('at',None)
    c['at']=track_end(t) if at is None else seconds(at,'at')
    setprops(c,t['kind'],op)
    if ripple is True:shift(t,c['at'],length(c))
    t['clips'].append(c)
    t['clips'].sort(key=lambda x:x['at'])
    return {'id':cid,'track':t['id'],'at':c['at'],'end':r6(end(c))}

def op_add_text(tl,op,probe):
    tid=op.pop('track',None)
    t=track(tl,tid) if tid else first_track(tl,'text')
    need(t['kind']=='text','add_text 只能放在文字轨')
    cid=op.pop('id',None) or new_id(tl,'t')
    need(isinstance(cid,str) and ID.fullmatch(cid),f'片段编号 {cid!r} 无效')
    c={'id':cid,'text':field('text','text',op.pop('text',None)),'duration':field('text','duration',op.pop('duration',3))}
    at=op.pop('at',None)
    c['at']=track_end(t) if at is None else seconds(at,'at')
    setprops(c,'text',op)
    t['clips'].append(c)
    t['clips'].sort(key=lambda x:x['at'])
    return {'id':cid,'track':t['id'],'at':c['at'],'end':r6(end(c))}

def op_set(tl,op,probe):
    t,c=find(tl,op.pop('clip',None))
    ripple=op.pop('ripple',False)
    dest=op.pop('track',None)
    dur=op.pop('duration',None) if 'text' not in c else None
    before=end(c)
    setprops(c,t['kind'],op)
    if dur is not None:
        need(type(dur) in (int,float) and dur>0,'duration 需要大于 0 的秒数')
        c['out']=r6(c['in']+dur*get(c,'speed'))
    if ripple is True and abs(end(c)-before)>EPS:shift(t,before,end(c)-before,skip=(c['id'],))
    if dest and dest!=t['id']:
        d=track(tl,dest)
        need(d['kind']==t['kind'],f'{c["id"]} 是{t["kind"]}片段，只能移到同类轨道')
        t['clips'].remove(c);d['clips'].append(c);t=d
    t['clips'].sort(key=lambda x:x['at'])
    return {'id':c['id'],'track':t['id'],'at':c['at'],'end':r6(end(c))}

def op_move(tl,op,probe):
    leftover(op,('clip','at','track','ripple'))
    return op_set(tl,op,probe)

def op_split(tl,op,probe):
    leftover(op,('clip','at','id'))
    t,c=find(tl,op.get('clip'))
    at=seconds(op.get('at'),'at')
    need(c['at']+EPS<at<end(c)-EPS,f'切分点需要落在 {c["id"]} 内部（{c["at"]:g}～{end(c):g} 秒）')
    right=copy.deepcopy(c)
    right['id']=op.get('id') or new_id(tl,'t' if 'text' in c else 'c')
    need(ID.fullmatch(right['id']),'id 无效')
    if 'text' in c:
        c['duration'],right['duration']=r6(at-c['at']),r6(end(c)-at)
    else:
        cut=r6(c['in']+(at-c['at'])*get(c,'speed'))
        c['out'],right['in']=cut,cut
    right['at']=at
    c.pop('fade_out',None)
    for k in ('fade_in','transition'):right.pop(k,None)
    t['clips'].append(right)
    t['clips'].sort(key=lambda x:x['at'])
    return {'left':c['id'],'right':right['id']}

def op_delete(tl,op,probe):
    leftover(op,('clip','clips','ripple'))
    ids=op.get('clips') or [op.get('clip')]
    need(isinstance(ids,list) and all(isinstance(x,str) for x in ids),'delete 需要 clip 或 clips')
    found=sorted((find(tl,x) for x in ids),key=lambda tc:-tc[1]['at'])
    for t,c in found:
        t['clips'].remove(c)
        if op.get('ripple') is True:shift(t,end(c),-length(c))
    return {'deleted':ids}

def op_marker(tl,op,probe):
    leftover(op,('at','label','id'))
    k={'id':op.get('id') or new_id(tl,'k'),'at':seconds(op.get('at'),'at'),'label':op.get('label')}
    need(isinstance(k['label'],str) and k['label'],'marker 需要 label')
    tl.setdefault('markers',[]).append(k)
    tl['markers'].sort(key=lambda x:x['at'])
    return {'id':k['id']}

def op_unmarker(tl,op,probe):
    leftover(op,('id',))
    marks=tl.get('markers',[])
    need(any(k['id']==op.get('id') for k in marks),f'没有标记 {op.get("id")}')
    tl['markers']=[k for k in marks if k['id']!=op['id']]
    return {}

def op_replace(tl,op,probe):
    leftover(op,('timeline',))
    new=op.get('timeline')
    validate(new)
    tl.clear();tl.update(copy.deepcopy(new))
    return {}

OPS={'add_media':op_add_media,'add_clip':op_add_clip,'add_text':op_add_text,'set':op_set,'move':op_move,'split':op_split,
     'delete':op_delete,'add_track':op_add_track,'set_track':op_set_track,'remove_track':op_remove_track,
     'marker':op_marker,'unmarker':op_unmarker,'canvas':op_canvas,'replace':op_replace}

def apply(tl,ops,probe,last=None):
    """按顺序执行一批命令。任何一条出错，整批都不生效。"""
    need(isinstance(ops,list) and 0<len(ops)<=500,'ops 需要 1～500 条命令')
    tl=Draft(copy.deepcopy(tl));tl.last=last or {}
    results=[]
    for i,op in enumerate(ops,1):
        name=op.get('op') if isinstance(op,dict) else None
        try:
            need(isinstance(name,str),'每条命令需要 op 字段')
            need(name in OPS,f'没有 {name} 这条命令，可用：{", ".join(OPS)}')
            body=dict(op);body.pop('op')
            results.append({'op':name,**(OPS[name](tl,body,probe) or {})})
            validate(tl)
        except ValueError as e:
            raise ValueError(f'第 {i} 条命令（{name or "?"}）：{e}。这一批命令都没有生效') from None
    return dict(tl),results,validate(tl)

# ---------- 工程文件和步骤 ----------

_guard=threading.Lock()
_locks={}

def lock(folder):
    with _guard:return _locks.setdefault(str(folder).casefold(),threading.RLock())

def canon(tl):
    return json.dumps(tl,sort_keys=True,ensure_ascii=False,separators=(',',':'))

def digest(tl):
    return hashlib.sha256(canon(tl).encode()).hexdigest()[:32]

def save(p,obj,pretty=False):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_name(p.name+'.'+secrets.token_hex(4)+'.tmp')
    text=json.dumps(obj,ensure_ascii=False,indent=2) if pretty else json.dumps(obj,ensure_ascii=False,separators=(',',':'))
    tmp.write_text(text+('\n' if pretty else ''),encoding='utf-8')
    for i in range(40):
        try:return os.replace(tmp,p)
        except PermissionError:
            if i==39:tmp.unlink(missing_ok=True);raise
            time.sleep(0.05)

def load(p,default=None):
    try:return json.loads(p.read_text('utf-8-sig'))
    except FileNotFoundError:return default

def home(folder):return folder/'.inking'
def step_file(folder,n):return home(folder)/'steps'/f'{n:06d}.json'

def read_step(folder,n):
    step=load(step_file(folder,n))
    need(step,f'没有第 {n} 步')
    return step

def state(folder):
    return load(home(folder)/'state.json',{'head':0,'paused':False})

def last_ids(folder,st):
    """片段和文字各编到过几号。删掉的编号不再给别的片段：人的意见、「不要动」和对话里写的都是编号，再用就会指到别的片段上。"""
    if 'last' not in st:
        # 以前的工程没记过，翻一遍步骤。
        last={'c':0,'t':0}
        for p in (home(folder)/'steps').glob('*.json'):
            try:
                old=load(p)['timeline']
                for k in last:last[k]=max(last[k],highest(old,k))
            except (ValueError,KeyError,TypeError):pass   # 读不出来的一步跳过，不挡着继续剪
        st['last']=last
    return st['last']

def commit(folder,tl,title,by,ops=(),results=(),warnings=()):
    need(isinstance(title,str) and 0<len(title.strip())<=120,'title 需要 1～120 字，说明这一步做了什么')
    with lock(folder):
        st=state(folder)
        st['last']={k:max(v,highest(tl,k)) for k,v in last_ids(folder,st).items()}
        index=load(home(folder)/'index.json',[])
        n=st['head']+1 if index else 0
        step=dict(n=n,title=title.strip(),by=by,created=STAMP(),hash=digest(tl),duration=total(tl),ops=list(ops),results=list(results),warnings=list(warnings),timeline=tl)
        save(step_file(folder,n),step)
        index.append({k:step[k] for k in ('n','title','by','created','hash','duration')}|{'count':len(ops),'warnings':len(warnings)})
        save(home(folder)/'index.json',index)
        save(folder/'timeline.json',tl,pretty=True)
        st['head']=n
        save(home(folder)/'state.json',st)
        return {k:step[k] for k in ('n','title','by','created','duration','warnings')}

def init(folder,tl,title):
    with lock(folder):
        need(not (home(folder)/'index.json').exists(),'这个工程已经有步骤记录')
        return commit(folder,tl,title,'app')

def current(folder):
    """当前时间线。timeline.json 被直接改过且内容有效，就先记成一步。

    返回 (时间线, 当前步骤号, 文件错误说明或空串)。
    """
    with lock(folder):
        st=state(folder)
        step=read_step(folder,st['head'])
        f=folder/'timeline.json'
        try:raw=f.read_text('utf-8-sig')
        except FileNotFoundError:
            save(f,step['timeline'],pretty=True)
            return step['timeline'],st['head'],''
        try:tl=json.loads(raw)
        except ValueError as e:return step['timeline'],st['head'],f'timeline.json 不是有效的 JSON（{e}）'
        if digest(tl)==step['hash']:return step['timeline'],st['head'],''
        try:warnings=validate(tl)
        except ValueError as e:return step['timeline'],st['head'],f'timeline.json 有误：{e}'
        info=commit(folder,tl,'直接修改 timeline.json','file',warnings=warnings)
        return tl,info['n'],''

def edit(folder,title,ops,probe,by='agent'):
    with lock(folder):
        tl,head,error=current(folder)
        need(not error,error+'。先把文件改对，或用 revert 回到某一步再继续')
        st=state(folder)
        need(not st.get('paused'),'人暂停了剪辑'+(f'：{st["pause_text"]}' if st.get('pause_text') else '')+'。先读完新意见，等人继续后再改')
        new,results,warnings=apply(tl,ops,probe,last_ids(folder,st))
        info=commit(folder,new,title,by,ops,results,warnings)
        return {'step':info,'results':results,'warnings':warnings}

def revert(folder,n,by='agent'):
    with lock(folder):
        tl,head,error=current(folder)
        need(type(n) is int and 0<=n<=head,f'步骤号需要 0～{head}')
        old=read_step(folder,n)
        return {'step':commit(folder,old['timeline'],f'回到第 {n} 步：{old["title"]}'[:120],by,[{'op':'revert','step':n}])}

def steps(folder):
    return load(home(folder)/'index.json',[])

# ---------- 导入成片和历史版本 ----------
# 人在剪辑页导出的成片记成历史版本，按 V1、V2 往下数。导入的成片只记成一步，Agent 导出的只有文件，都不算版本。

def canvas_of(info):
    """画布照成片的尺寸和帧率。"""
    even=lambda v:max(16,min(7680,int(v)//2*2)) if v else None
    fps=info.get('fps') or 30
    fps=next((x for x in NTSC if abs(x-fps)<0.01),None) or max(1,min(120,round(fps)))
    return {'width':even(info.get('width')) or 1920,'height':even(info.get('height')) or 1080,'fps':fps}

def versions(folder):
    """历史版本，旧的在前。旧工程里导入的成片也记在同一个文件里，kind 是 import，这里略过。"""
    return [v for v in load(home(folder)/'versions.json',[]) if v['kind']=='export']

def next_version(folder):
    return max((v['v'] for v in versions(folder)),default=0)+1

def add_version(folder,step,path,quality):
    with lock(folder):
        f=home(folder)/'versions.json'
        v={'v':next_version(folder),'kind':'export','step':step,'path':str(path),'created':STAMP(),'quality':quality}
        save(f,load(f,[])+[v])
        return v

def imports(folder):
    """人导入过哪些成片，按先后列出文件位置。步骤记录坏了的工程也要能删，所以读到哪算哪，不报错。"""
    out=[]
    try:
        for e in steps(folder):
            if e['by']=='import':out+=[op['path'] for op in read_step(folder,e['n'])['ops'] if op['op']=='import']
    except (ValueError,KeyError,TypeError):pass
    return out

def film_step(folder,info,probe,title):
    """把一份成片记成新的一步：时间线换成主轨上只有这一段，画布跟着成片。这是人导入的，Agent 暂停时也能导。"""
    need(info.get('kind')=='video',f'{info.get("label","这个文件")} 不是视频')
    with lock(folder):
        tl,head,error=current(folder)
        fresh=blank(title=tl.get('title',''),background=tl['canvas'].get('background','#000000'),**canvas_of(info))
        new,results,warnings=apply(fresh,[{'op':'add_clip','path':info['path']}],probe,last_ids(folder,state(folder)))
        return commit(folder,new,title,'import',[{'op':'import','path':info['path']}],results,warnings)

def films(folder):
    """文件夹里要导入的成片，按文件名里的版本号排。studio.json 标了不是整片的跳过。"""
    import library, analyze
    skip=set()
    try:
        meta=load(folder/'studio.json',{})
        for a in meta.get('media',[]):
            if isinstance(a,dict) and isinstance(a.get('path'),str) and a.get('full') is False:skip.add(str(Path(a['path'])).casefold())
    except (ValueError,AttributeError,TypeError):pass
    found=[f for f in library.walk(folder) if f.suffix[1:].lower() in analyze.VIDEO and f.stat().st_size and str(f.relative_to(folder)).casefold() not in skip]
    def key(f):
        m=re.search(r'(?i)(?<![a-z])V(\d{1,5})(?!\d)',f.stem)
        return (int(m[1]) if m else 10**6,str(f.relative_to(folder)).casefold())
    return sorted(found,key=key)

def scan_films(s,raw):
    """导入前先看一眼：导进来会有几步、各是哪个文件。"""
    import library
    info=library.inspect(s,raw)
    src=Path(info['path'])
    found=[src] if info['single'] else films(src)
    need(found,'这个文件夹里没有视频')
    need(len(found)<=50,f'这个文件夹里有 {len(found)} 个视频，一次最多导入 50 个。请选只放了成片各版本的文件夹')
    return info,found

def import_project(s,data):
    """导入成片，新建一个剪辑工程：一个视频记成一步；文件夹里的按版本号排成几步，按 V 就能和上一版对比。原件只读。"""
    import library, analyze, render
    extra=set(data)-{'path','name','parent'}
    need(not extra,f'导入不认识：{", ".join(sorted(extra))}')
    info,found=scan_films(s,data.get('path',''))
    probed={}
    for f in found:probed[str(f)]=analyze.probe(s,str(f))
    probe=lambda p:probed.get(p) or analyze.probe(s,p)
    name=data.get('name') or info['name']
    with s.lock:
        made=library.create(s,{'name':name,'parent':data.get('parent')})
        r=library.get(s,made['id'])
        r.update(edit=True,source=info['path'])
        library.write(s,r)
        folder=Path(made['folder'])
        init(folder,blank(title=str(name)[:80],**canvas_of(probed[str(found[0])])),'新建工程')
    for f in found:film_step(folder,probed[str(f)],probe,f'导入 {f.name}'[:120])
    render.schedule(s,folder)
    s.scan(True)
    return {'id':made['id'],'folder':str(folder),'steps':len(found)}

# ---------- 旧的审片工程转成剪辑工程 ----------
# 1.1.2 以前，成片导入后是审片工程，在「工程与审片」页看。现在一律当剪辑工程：每个版本一步，批注变成那一步上的意见。
# 旧记录留在资料库里，标上 merged，素材库还用它；首页只列转好的剪辑工程。转失败的标上 merge_failed，重连原件时再转。

def review_marks(n,t):
    """审片批注里的框、箭头、点和选中的图层，换成意见里的框和箭头。"""
    clamp=lambda v:round(max(-0.5,min(1.5,float(v))),4)
    shapes=[a for a in (n.get('marks') or []) if isinstance(a,dict)]
    o=n.get('object')
    if isinstance(o,dict) and isinstance(o.get('box'),list):shapes.append({'kind':'box','box':o['box']})
    out=[]
    for a in shapes[:20]:
        try:
            x,y,u,v=(float(z) for z in a['box'])
            if a.get('kind')=='arrow':
                if u or v:out.append({'type':'arrow','from':[clamp(x),clamp(y)],'to':[clamp(x+u),clamp(y+v)],'t':t})
            elif a.get('kind')=='point':out.append({'type':'rect','box':[clamp(x-0.02),clamp(y-0.02),0.04,0.04],'t':t})
            else:
                if u<0:x,u=x+u,-u
                if v<0:y,v=y+v,-v
                if clamp(u)>0 and clamp(v)>0:out.append({'type':'rect','box':[clamp(x),clamp(y),clamp(u),clamp(v)],'t':t})
        except (KeyError,TypeError,ValueError):continue
    return number_marks(out)

def review_notes(s,pid,made):
    """审片批注换成意见。made 是 {版本: (步骤号, 文件, 时长)}。标成审片时记的、已读，Agent 不会当新要求去改。"""
    with s.db() as c:row=c.execute('select body from state where id=?',('edit-'+pid,)).fetchone()
    old=json.loads(row[0]).get('notes',[]) if row else []
    out=[]
    last=max(made.values(),default=None)
    for n in old if isinstance(old,list) else []:
        if not isinstance(n,dict):continue
        text=str(n.get('text') or '').strip()[:2000]
        keep=str(n.get('keep') or '').strip()[:300]
        if not (text or keep) or not made:continue
        try:fps=float(n.get('fps') or 0);frame=float(n.get('frame') or 0)
        except (TypeError,ValueError):fps=frame=0
        own=made.get(n.get('v'))
        if own and own[1]==n.get('path') and fps>0:t=frame/fps
        elif isinstance(n.get('full'),(int,float)):t=float(n['full'])
        else:t=frame/fps if fps>0 else 0
        step,_,dur=own or last
        t=round(max(0,min(t,max(0,dur-0.001))),6)
        o=n.get('object')
        if isinstance(o,dict) and o.get('label'):text=f'［{str(o["label"])[:40]}］{text}'
        note={'id':f'n{len(out)+1}','created':STAMP(),'step':step,'text':text,'status':'seen','origin':'审片','t':t}
        if keep:note['keep']=keep
        if n.get('date'):note['review_date']=str(n['date'])[:40]
        marks=review_marks(n,t)
        if marks:note['marks']=marks
        out.append(note)
    return out

def merge_review(s,r,p):
    import library, analyze
    # 每个版本挑一份：先挑整片，再挑快审，再挑大的。有整片的版本只留整片。
    byv={}
    for m in p['media']:byv.setdefault(m['v'],[]).append(m)
    pick={v:min(ms,key=lambda m:(not m['full'],m['kind']!='快审',-Path(m['path']).stat().st_size)) for v,ms in byv.items()}
    if any(m['full'] for m in pick.values()):pick={v:m for v,m in pick.items() if m['full']}
    def order(item):
        v,m=item;k=re.fullmatch(r'V(\d+)',v)
        return (0,int(k[1]),'') if k else (1,0,m['updated'])
    infos=[]
    for v,m in sorted(pick.items(),key=order)[:50]:
        try:infos.append((v,m,analyze.probe(s,m['path'])))
        except ValueError:continue   # 读不出来的版本跳过，不挡着别的
    probe=lambda path:analyze.probe(s,path)
    if r.get('createdHere'):
        # 在本应用新建的工程目录，就地加上时间线
        new=r;folder=Path(r['path'])
    else:
        for k in range(1,40):
            name=r['name'] if k==1 else f'{r["name"][:56]} {k}'
            if not (s.NEW/name).exists():break
        made=library.create(s,{'name':name})
        new=library.get(s,made['id']);folder=Path(made['folder'])
        new['source']=r['path']
    with lock(folder):
        if not (home(folder)/'index.json').is_file():init(folder,blank(title=r['name'][:80],**(canvas_of(infos[0][2]) if infos else {})),'新建工程')
    done={}
    for v,m,info in infos:
        step=film_step(folder,info,probe,f'导入 {Path(m["path"]).name}'[:120])
        done[v]=(step['n'],m['path'],info['duration'])
    notes_=review_notes(s,r['id'],done)
    if notes_:
        with lock(folder):save(home(folder)/'notes.json',notes(folder)+notes_)
    new['edit']=True
    library.write(s,new)
    if new is not r:
        r['merged']=new['id']
        library.write(s,r)
    return new['id']

def merge_reviews(s):
    """资料库里还有没转的审片工程就转掉。原件离线的等重连以后再转。"""
    import library
    for r in library.rowset(s):
        if r.get('edit') or r.get('merged') or r.get('merge_failed'):continue
        try:
            p=library.build(s,r,[])
            if not p['offline']:merge_review(s,r,p)
        except Exception as e:
            r['merge_failed']=STAMP()
            library.write(s,r)
            s.record('service.log',e,'merge')

# ---------- 人的意见和暂停 ----------

def notes(folder):
    return load(home(folder)/'notes.json',[])

# 旧意见里还有 kind、scope、also、want 和最外层的 under，照原样留着，agent.py 的 note_text() 两种都认。
NOTE_FIELDS={'id','step','t','end','ranges','frame','text','keep','box','marks','clips','wants'}

def ratio(v,name):
    need(type(v) in (int,float) and -0.5<=v<=1.5,f'{name} 需要按画面比例写，0～1 之间')
    return round(float(v),4)

def time_ranges(v):
    """几段时间 [[起, 止], …]，按先后排好，碰在一起的并成一段。"""
    need(isinstance(v,list) and 1<=len(v)<=500 and all(isinstance(x,list) and len(x)==2 for x in v),'ranges 需要 [[起, 止], …]，1～500 段')
    out=[]
    for a,b in sorted([seconds(a,'ranges'),seconds(b,'ranges')] for a,b in v):
        need(b>a,'ranges 里每一段的止需要晚于起')
        if out and a<=out[-1][1]:out[-1][1]=max(out[-1][1],b)
        else:out.append([a,b])
    return out

def mark(m,look):
    """画面上的一笔：框 {type: rect, box: [左, 上, 宽, 高]}，或箭头 {type: arrow, from: [x, y], to: [x, y]}，都按画面比例。

    t 是画在哪一刻的画面上，不写就按 look；n 是编号，不写由 number_marks 补。
    """
    need(isinstance(m,dict),'marks 里每一笔需要对象')
    if m.get('type')=='rect':
        need(set(m)<={'type','box','t','n'} and isinstance(m.get('box'),list) and len(m['box'])==4,'框需要 box：[左, 上, 宽, 高]，可选 t、n')
        out={'type':'rect','box':[ratio(v,'box') for v in m['box']]}
        need(out['box'][2]>0 and out['box'][3]>0,'框的宽高需要大于 0')
    else:
        need(m.get('type')=='arrow','每一笔的 type 只能是 rect 或 arrow')
        need(set(m)<={'type','from','to','t','n'} and all(isinstance(m.get(k),list) and len(m[k])==2 for k in ('from','to')),'箭头需要 from、to：[x, y]，可选 t、n')
        out={'type':'arrow','from':[ratio(v,'from') for v in m['from']],'to':[ratio(v,'to') for v in m['to']]}
    t=look if m.get('t') is None else m['t']
    need(t is not None,'框和箭头缺少时间，用 t 写明画在哪一刻的画面上')
    out['t']=seconds(t,'marks.t')
    if m.get('n') is not None:
        need(type(m['n']) is int and 1<=m['n']<=999,'marks.n 需要 1～999 的整数')
        out['n']=m['n']
    return out

def number_marks(marks):
    """框和箭头各编各的号。没写 n 的按先后从 1 数，跳过已经写明的。"""
    for kind,name in (('rect','框'),('arrow','箭头')):
        same=[m for m in marks if m['type']==kind]
        used=[m['n'] for m in same if 'n' in m]
        for k in used:need(used.count(k)==1,f'{name} {k} 写了两笔，同类的编号不能重复')
        free=(k for k in range(1,1000) if k not in used)
        for m in same:
            if 'n' not in m:m['n']=next(free)
    return marks

def hit(e,m):
    x0,y0,w,h=e['box']
    if m['type']=='rect':
        a,b,c,d=m['box']
        return a<x0+w and x0<a+c and b<y0+h and y0<b+d
    x,y=m['from']
    return x0<=x<=x0+w and y0<=y<=y0+h

def add_note(folder,data):
    """人在剪辑页记下的一条意见。可以选中片段、选时间段、在画面上画框和箭头、写明哪些不要动、给出想要的参数。"""
    import render
    extra=set(data)-NOTE_FIELDS
    need(not extra,f'意见不认识：{", ".join(sorted(extra))}')
    text=data.get('text') or ''
    need(isinstance(text,str) and len(text.strip())<=2000,'意见最多 2000 字')
    keep=data.get('keep') or ''
    need(isinstance(keep,str) and len(keep.strip())<=300,'不要动的内容最多 300 字')
    need(text.strip() or keep.strip() or data.get('wants'),'写一句怎么改，或给出想要的参数')
    with lock(folder):
        head=state(folder)['head']
        step=data.get('step',head)
        need(type(step) is int and 0<=step<=head,'步骤号无效')
        tl=read_step(folder,step)['timeline']
        note={'id':'n'+str(len(notes(folder))+1),'created':STAMP(),'step':step,'text':text.strip(),'status':'new'}
        if keep.strip():note['keep']=keep.strip()
        if data.get('t') is not None:note['t']=seconds(data['t'],'t')
        if data.get('end') is not None:
            note['end']=seconds(data['end'],'end')
            need('t' in note and note['end']>note['t'],'end 需要晚于 t')
        # 选了几段时间写在 ranges，t 是第一段的起点；只有一段时写成 t 和 end。
        if data.get('ranges') is not None:
            need(data.get('end') is None,'ranges 和 end 只写一个')
            spans=time_ranges(data['ranges'])
            note['t']=spans[0][0]
            if len(spans)>1:note['ranges']=spans
            else:note['end']=spans[0][1]
        # frame：选了时间段，又选了片段或画了框和箭头时，画面停在哪一秒。它可以和时间段的起点不同。
        if data.get('frame') is not None:note['frame']=seconds(data['frame'],'frame')
        look=note.get('frame',note.get('t'))
        marks=data.get('marks') or []
        need(isinstance(marks,list),'marks 需要列表')
        if data.get('box') is not None:marks=marks+[{'type':'rect','box':data['box']}]
        need(len(marks)<=20,'一条意见最多 20 笔')
        if marks:note['marks']=number_marks([mark(m,look) for m in marks])
        known={c['id']:(t,c) for t in tl['tracks'] for c in t['clips']}
        clips=data.get('clips') or []
        need(isinstance(clips,list) and all(isinstance(x,str) for x in clips),'clips 需要片段编号列表')
        missing=[x for x in clips if x not in known]
        need(not missing,f'第 {step} 步里没有片段：{", ".join(missing)}')
        given=data.get('wants') or []
        need(isinstance(given,list) and all(isinstance(w,dict) and set(w)=={'clip','set'} and isinstance(w['clip'],str) and isinstance(w['set'],dict) and w['set'] for w in given),'wants 里每一项需要 clip 和 set：{"clip": "c3", "set": {"x": 0.1}}')
        wants=[]
        for w in given:
            cid=w['clip']
            t,c=known.get(cid,(None,None))
            need(c,f'第 {step} 步里没有片段 {cid}')
            need(all(x['clip']!=cid for x in wants),f'wants 里 {cid} 写了两次，同一片段的参数写在一项里')
            bad=[k for k in w['set'] if k not in FIELDS[t['kind']] or k=='media']
            need(not bad,f'{cid} 不能设 {", ".join(bad)}')
            wants.append({'clip':cid,'set':{k:field(t['kind'],k,v,cid) for k,v in w['set'].items()},'was':{k:get(c,k) for k in w['set']}})
        clips=list(dict.fromkeys(clips+[w['clip'] for w in wants]))
        need(len(clips)<=500,'一条意见最多选 500 个片段')
        if clips:note['clips']=clips
        if wants:note['wants']=wants
        # 每一笔落在哪些片段上，按它自己那一刻的画面算，Agent 不用再猜。
        # 片段的起止不一定在整帧上，出片时四舍五入到帧，问那一帧的正中间才和画面一样。
        shots={None:{}};fps=render.rate(tl['canvas']['fps'])
        def seen(at):
            if at not in shots:shots[at]={e['id']:e for e in render.layers_at(tl,(round(at*fps)+.5)/fps)}
            return shots[at]
        when={cid:look for cid in clips}
        for m in note.get('marks',[]):
            under=[cid for cid,e in seen(m['t']).items() if hit(e,m)]
            if under:m['under']=under
            for cid in under:when.setdefault(cid,m['t'])
        # 选中的片段按看的那一刻记素材时间和画面位置，只被框或箭头碰到的按那一笔。图片没有素材时间。
        refs={}
        for cid,at in when.items():
            t,c=known[cid];e=seen(at).get(cid)
            if 'text' in c:name=c['text'][:30].replace('\n',' ')
            else:m=tl['media'][c['media']];name=m.get('label') or Path(m['path']).name
            refs[cid]={'track':t['id'],'label':c.get('label') or name,'at':c['at'],'end':r6(end(c))}
            if e and e['kind']=='video':refs[cid]['source']=render.source_time(c,m,at)
            if e:refs[cid]['box']=e['box']
        if refs:note['refs']=refs
        all_=notes(folder);all_.append(note)
        save(home(folder)/'notes.json',all_)
        return note

def take_notes(folder):
    """交给 Agent 的新意见。交出去的标成已读，不会重复给。"""
    with lock(folder):
        all_=notes(folder)
        fresh=[n for n in all_ if n['status']=='new']
        for n in fresh:n.update(status='seen',seen=STAMP())
        if fresh:save(home(folder)/'notes.json',all_)
        return fresh

def take_all(s):
    """所有剪辑工程里还没交出去的新意见，按工程分开。人说「看一下新意见」时 Agent 不一定知道是哪个工程，先查这个。"""
    import library
    out=[]
    for r in library.rowset(s):
        if not (r.get('edit') or r.get('createdHere')):continue
        try:folder=s.local(r['path'])
        except (OSError,ValueError):continue
        if not (home(folder)/'notes.json').is_file():continue
        fresh=take_notes(folder)
        if fresh:out.append({'id':r['id'],'name':r['name'],'notes':fresh})
    return {'projects':out}

def resolve(folder,ids,reply):
    need(isinstance(ids,list) and ids and all(isinstance(x,str) for x in ids),'需要意见编号列表')
    need(isinstance(reply,str) and 0<len(reply.strip())<=2000,'需要 1～2000 字的回复，说明怎么改的')
    with lock(folder):
        all_=notes(folder)
        known={n['id'] for n in all_}
        missing=[x for x in ids if x not in known]
        need(not missing,f'没有这些意见：{", ".join(missing)}')
        head=state(folder)['head']
        for n in all_:
            if n['id'] in ids:n.update(status='done',reply=reply.strip(),done=STAMP(),done_step=head)
        save(home(folder)/'notes.json',all_)
        return {'resolved':ids}

def pause(folder,paused,text=''):
    need(type(paused) is bool,'paused 需要 true 或 false')
    with lock(folder):
        st=state(folder)
        st['paused']=paused
        if paused and text:st['pause_text']=str(text)[:300]
        else:st.pop('pause_text',None)
        save(home(folder)/'state.json',st)
        return {'paused':paused}

# ---------- 接口 ----------

def project(s,pid):
    """工程编号对应的目录。只有本应用新建或打开的剪辑工程能写。"""
    import library
    need(isinstance(pid,str) and pid,'需要工程编号 id')
    r=library.get(s,pid)
    need(r.get('edit') or r.get('createdHere'),'这是导入的审片工程，INKing Studio 不往里写东西。用 create 新建剪辑工程')
    folder=s.local(r['path'])
    if not (home(folder)/'index.json').is_file():
        need((folder/'timeline.json').is_file(),'这个工程还没有时间线。用 create 新建剪辑工程，或用 open 打开带 timeline.json 的目录')
        tl=load(folder/'timeline.json')
        validate(tl)
        init(folder,tl,'打开工程')
    return folder

def create(s,data):
    import library
    canvas={k:data[k] for k in ('width','height','fps','background') if k in data}
    tl=blank(title=str(data.get('name',''))[:80],**canvas)
    with s.lock:
        made=library.create(s,{'name':data.get('name'),'parent':data.get('parent')})
        r=library.get(s,made['id'])
        r['edit']=True
        library.write(s,r)
        folder=Path(made['folder'])
        init(folder,tl,'新建工程')
        s.scan(True)
    return {'id':made['id'],'folder':str(folder)}

def open_project(s,data):
    import library
    folder=s.local(str(data.get('path','')).strip().strip('"').rstrip('\\/'))
    need(folder.is_dir() and (folder/'timeline.json').is_file(),'请给出含 timeline.json 的工程目录')
    library.workspace(s,folder)
    with s.lock:
        r=next((x for x in library.rowset(s) if Path(x['path'])==folder),None)
        if not r:
            validate(load(folder/'timeline.json'))
            r=dict(id='new'+secrets.token_hex(8),name=folder.name[:80],path=str(folder),single=False)
        r['edit']=True
        library.write(s,r)
        s.scan(True)
    project(s,r['id'])
    return {'id':r['id'],'folder':str(folder)}

def projects(s):
    import library
    out=[]
    for r in library.rowset(s):
        if not (r.get('edit') or r.get('createdHere')):continue
        try:
            folder=s.local(r['path'])
            index=steps(folder)
        except (OSError,ValueError):continue
        import render
        ready=render.cover(s,folder,index)
        # 导入过成片的算「导入的成片」，就地转的旧审片工程没有 source 也一样
        if index:out.append({'id':r['id'],'preview':str(ready) if ready else None,'name':r['name'],'folder':str(folder),'head':index[-1]['n'],'duration':index[-1]['duration'],'updated':index[-1]['created'],'versions':versions(folder),'imported':bool(r.get('source')) or any(e['by']=='import' for e in index)})
    return {'projects':out}

def analysis(s,data):
    import analyze
    allowed={'scenes':('threshold','start','end'),'silence':('noise','minimum'),'loudness':(),'beats':()}
    what=data.get('what')
    need(what in allowed,f'what 只能是 {"、".join(allowed)}')
    extra=set(data)-{'what','path','id'}-set(allowed[what])
    need(not extra,f'{what} 不认识：{", ".join(sorted(extra))}')
    return {what:getattr(analyze,what)(s,data.get('path'),**{k:data[k] for k in allowed[what] if k in data})}

def at_step(folder,n):
    if n is None:return current(folder)[0]
    need(type(n) is int,'step 需要步骤号')
    return read_step(folder,n)['timeline']

def route(s,path,qs,data):
    import analyze, render
    name=path[len('/api/timeline/'):]
    post=data is not None
    body=data if post else qs
    if post and name=='create':return create(s,data)
    if post and name=='open':return open_project(s,data)
    if post and name=='import':return import_project(s,data)
    if name=='films':
        info,found=scan_films(s,body.get('path',''))
        src=Path(info['path'])
        return {**{k:info[k] for k in ('path','single','name','bytes')},'films':[f.name if info['single'] else str(f.relative_to(src)) for f in found]}
    if name=='projects':return projects(s)
    if post and name=='hello':return {'version':s.VERSION}
    # 人在设置里发来的软件建议：GET 看有几条在等，POST 取走。
    if name=='suggestions':return {'suggestions':s.suggestions_take()} if post else s.suggestions_waiting()
    if post and name=='show':
        project(s,data.get('id'))
        return {'shown':s.agent_open(data['id'])}
    if name=='probe':return analyze.probe(s,body.get('path'))
    if post and name=='analyze':return analysis(s,data)
    if post and name=='media_sheet':
        extra=set(data)-{'path','count','times','start','end','width','columns'}
        need(not extra,f'不认识：{", ".join(sorted(extra))}')
        return analyze.sheet(s,data.get('path'),count=data.get('count'),at=data.get('times'),start=data.get('start',0),end=data.get('end'),width=data.get('width',320),columns=data.get('columns',4))
    if post and name=='clarity':return render.set_clarity(s,data.get('value'))
    if post and name=='take_all':return take_all(s)
    folder=project(s,body.get('id'))
    if name=='state':
        tl,head,error=current(folder)
        st=state(folder)
        prev,exp=render.status(s,folder,head)
        counts={k:sum(n['status']==k for n in notes(folder)) for k in ('new','seen','done')}
        return dict(id=body['id'],folder=str(folder),head=head,paused=st.get('paused',False),pause_text=st.get('pause_text',''),file_error=error,duration=total(tl),timeline=tl,preview=prev,export=exp,notes=counts)
    if name=='follow':
        # 跟看页每秒问一次：步骤列表（带预览状态）、意见、暂停和导出。
        tl,head,error=current(folder)
        st=state(folder)
        prev,exp=render.status(s,folder)
        index=steps(folder)
        for e in index:
            f=render.preview_file(s,folder,e['n'])
            job=prev.get(str(e['n']),{})
            e['preview']='ready' if f.is_file() else job.get('state','none')
            if f.is_file():e['path']=str(f)
            elif e['preview']=='rendering':e['progress']=[job.get('done',0),job.get('total',0)]
            elif job.get('error'):e['error']=job['error']
        return dict(head=head,agent_idle=s.agent_idle(),paused=st.get('paused',False),pause_text=st.get('pause_text',''),file_error=error,steps=index,notes=notes(folder),export=exp,clarity=render.clarity(s),title=tl.get('title') or folder.name,versions=versions(folder))
    if name=='layers':
        n=body.get('step')
        tl=at_step(folder,None if n in (None,'') else int(n))
        t=seconds(float(body.get('t',0)),'t')
        return {'t':t,'canvas':tl['canvas'],'layers':render.layers_at(tl,t)}
    if name=='clip_frame':
        n=body.get('step')
        tl=at_step(folder,None if n in (None,'') else int(n))
        t=body.get('t')
        return render.clip_frame(s,folder,tl,body.get('clip'),None if t in (None,'') else float(t),int(body.get('width',640)))
    if name=='steps':return {'steps':steps(folder)}
    if name=='step':return read_step(folder,int(body.get('n')))
    if name=='jobs':
        prev,exp=render.status(s,folder)
        return {'preview':prev,'export':exp}
    if name=='notes' and not post:return {'notes':notes(folder)}
    if name=='versions' and not post:return {'versions':[{**v,'exists':Path(v['path']).is_file()} for v in versions(folder)]}
    need(post,'未提供该操作')
    if name=='reveal':
        v=next((x for x in versions(folder) if x['v']==data.get('v')),None)
        need(v and Path(v['path']).is_file(),'这一版的文件不在原来的位置了')
        if s.TEST:return {'ok':True,'path':v['path']}
        import library
        library.explore(s,v['path'],select=True)
        return {'ok':True}
    if name=='version':
        need(set(data)<={'id','path'},'导入新版本只认 id、path')
        info=analyze.probe(s,data.get('path'))
        step=film_step(folder,info,lambda p:analyze.probe(s,p),f'导入新版本 {Path(info["path"]).name}'[:120])
        render.schedule(s,folder,step['n'])
        return {'step':step}
    if name=='edit':
        need(set(data)<={'id','title','ops','by'},'edit 只认 id、title、ops')
        result=edit(folder,data.get('title'),data.get('ops'),lambda p:analyze.probe(s,p),data.get('by','agent'))
        render.schedule(s,folder,result['step']['n'])
        result['notes']=take_notes(folder)
        return result
    if name=='revert':
        result=revert(folder,data.get('step'),data.get('by','agent'))
        render.schedule(s,folder,result['step']['n'])
        result['notes']=take_notes(folder)
        return result
    if name=='frame':
        tl=at_step(folder,data.get('step'))
        width=data.get('width')
        if 'times' in data or 'count' in data:
            try:ts=analyze.times(total(tl),data.get('count'),data.get('times'),data.get('start',0),data.get('end'))
            except AssertionError as e:raise ValueError(str(e))
            p,got=render.sheet(s,folder,tl,ts,width or 480,data.get('columns',4))
            return {'path':str(p),'times':got}
        p,t=render.frame(s,folder,tl,data.get('t',0),width or 960)
        return {'path':str(p),'t':t}
    if name=='preview':
        n=data.get('step')
        if n is None:n=state(folder)['head']
        need(type(n) is int and 0<=n<=state(folder)['head'],'步骤号无效')
        render.schedule(s,folder,n)
        return render.status(s,folder,n)[0]
    if name=='export':
        tl,head,error=current(folder)
        n=data.get('step',head)
        need(type(n) is int and 0<=n<=head,'步骤号无效')
        # 人导出的占一个版本号，记进历史版本。Agent 导出的只留文件，默认写步骤号，不和版本号混在一起。
        by=data.get('by','agent')
        title=re.sub(r'[\x00-\x1f\\/:*?"<>|]+','_',tl.get('title') or folder.name)[:60]
        name=data.get('name') or (f'{title}_V{next_version(folder)}' if by=='human' else f'{title}_第{n}步')
        return render.export(s,folder,n,name,data.get('quality','standard'),by)
    if name=='note':return add_note(folder,data)
    if name=='notes':return resolve(folder,data.get('ids'),data.get('reply'))
    if name=='take':return {'notes':take_notes(folder)}
    if name=='pause':return pause(folder,data.get('paused'),data.get('text',''))
    raise ValueError('未提供该操作')
