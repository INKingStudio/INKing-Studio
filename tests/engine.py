"""剪辑内核测试：命令、步骤记录、出片画面、预览分段、导出、素材分析和接口权限。

用法：python tests/engine.py --app <app 目录> --tools <含 ffmpeg.exe 的目录>
测试素材用 FFmpeg 现场生成，资料库放在临时目录，跑完删掉。
"""
import argparse, contextlib, copy, http.client, json, os, shutil, socket, subprocess, sys, tempfile, threading, time
from pathlib import Path

ap=argparse.ArgumentParser()
ap.add_argument('--app',required=True)
ap.add_argument('--tools',required=True)
ap.add_argument('--keep',action='store_true',help='保留临时目录，方便看截图')
opt=ap.parse_args()
# CI 的临时目录是 8.3 短路径，studio.py 会拒绝解析后不一致的资料库位置，所以先展开。
TMP=Path(tempfile.mkdtemp(prefix='inking-engine-')).resolve()
os.environ['INK_HOME']=str(TMP/'home')
sys.path.insert(0,str(Path(opt.app).resolve()))
import studio as s
s.FF=Path(opt.tools).resolve()/'ffmpeg.exe'
s.PROBE=Path(opt.tools).resolve()/'ffprobe.exe'
import timeline as T, render as R, analyze as A, library as L
from agent import note_text
from PIL import Image

failures=[]
def ok(cond,msg):
    print(('PASS ' if cond else 'FAIL ')+msg,flush=True)
    if not cond:failures.append(msg)

def raises(fn,part,msg):
    try:fn()
    except ValueError as e:return ok(part in str(e),f'{msg}（{e}）')
    ok(False,msg+'：没有报错')

def ff(*args):
    subprocess.run([str(s.FF),'-nostdin','-v','error','-y',*args],check=True,creationflags=subprocess.CREATE_NO_WINDOW)

def pixel(path,x,y):
    with Image.open(path) as im:
        im=im.convert('RGB')
        return im.getpixel((int(x*im.width),int(y*im.height)))

def near(rgb,want,tol=40):
    return all(abs(a-b)<=tol for a,b in zip(rgb,want))

def probe_out(path):
    r=subprocess.run([str(s.PROBE),'-v','error','-count_frames','-show_entries','stream=codec_type,nb_read_frames,width,height,duration','-of','json',str(path)],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    return {x['codec_type']:x for x in json.loads(r.stdout)['streams']}

def wait(fn,limit=180):
    end=time.time()+limit
    while time.time()<end:
        v=fn()
        if v:return v
        time.sleep(0.2)
    return None

# ---------- 测试素材 ----------
M=TMP/'media';M.mkdir()
ff('-f','lavfi','-i','color=c=red:s=1280x720:r=30:d=4','-f','lavfi','-i','sine=f=440:d=4','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(M/'red.mp4'))
ff('-f','lavfi','-i','color=c=0x00FF00:s=1280x720:r=60:d=4','-f','lavfi','-i','sine=f=880:d=4','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(M/'green.mp4'))
ff('-f','lavfi','-i','color=c=blue:s=320x240','-frames:v','1',str(M/'blue.png'))
ff('-f','lavfi','-i','color=c=white:s=360x640:r=25:d=3','-c:v','libx264','-pix_fmt','yuv420p',str(M/'tall.mp4'))
ff('-f','lavfi','-i','sine=f=220:d=2','-f','lavfi','-i','anullsrc=r=44100:cl=mono:d=1','-f','lavfi','-i','sine=f=220:d=2','-filter_complex','[0][1][2]concat=n=3:v=0:a=1',str(M/'gap.wav'))
ff('-f','lavfi','-i','aevalsrc=if(lt(mod(t\\,0.5)\\,0.03)\\,sin(2*PI*1000*t)\\,0):s=22050:d=12',str(M/'click.wav'))
ff('-f','lavfi','-i','color=c=red:s=320x180:r=30:d=2','-f','lavfi','-i','color=c=blue:s=320x180:r=30:d=2','-filter_complex','[0][1]concat=n=2:v=1:a=0','-c:v','libx264','-pix_fmt','yuv420p',str(M/'cut.mp4'))
RED,GREEN,BLUE,PNG,TALL,GAP,CLICK,CUT=(str(M/n) for n in ('red.mp4','green.mp4','blue.png','blue.png','tall.mp4','gap.wav','click.wav','cut.mp4'))

# ---------- 素材分析 ----------
info=A.probe(s,RED)
ok(info['kind']=='video' and abs(info['duration']-4)<0.1 and info['width']==1280 and info['audio'] and info['fps']==30,'读出视频的时长、尺寸、帧率和声音')
ok(A.probe(s,BLUE)['kind']=='image' and A.probe(s,GAP)['kind']=='audio','区分图片和音频')
cuts=A.scenes(s,CUT)
ok(len(cuts)==1 and abs(cuts[0]['time']-2)<0.1,f'找到红转蓝的镜头切换 {cuts}')
quiet=A.silence(s,GAP)
ok(len(quiet)==1 and abs(quiet[0]['start']-2)<0.15 and abs(quiet[0]['end']-3)<0.15,f'找到中间 1 秒的静音 {quiet}')
loud=A.loudness(s,GAP)
ok(-40<loud['integrated']<0 and loud['peak']<=0.5,f'算出响度 {loud}')
b=A.beats(s,CLICK)
ok(abs(b['tempo']-120)<=3 and len(b['beats'])>=18,f'每 0.5 秒一下的点击估成约 120 BPM（{b["tempo"]}，{len(b["beats"])} 拍）')
gaps=[y-x for x,y in zip(b['beats'],b['beats'][1:])]
ok(gaps and abs(sorted(gaps)[len(gaps)//2]-0.5)<0.03,'拍点间隔约 0.5 秒')
sh=A.sheet(s,CUT,count=4,width=160)
ok(Path(sh['path']).is_file() and len(sh['times'])==4,'素材拼帧出图')
raises(lambda:A.probe(s,str(M/'none.mp4')),'找不到素材','素材不存在时说明原因')

# ---------- 剪辑命令 ----------
probe=lambda p:A.probe(s,p)
tl=T.blank(1280,720,30)
tl,res,warn=T.apply(tl,[{'op':'add_clip','path':RED,'in':0,'out':2},{'op':'add_clip','path':GREEN,'duration':2}],probe)
v1=T.track(tl,'V1')['clips']
ok([c['id'] for c in v1]==['c1','c2'] and v1[1]['at']==2 and v1[1]['out']==2,'add_clip 不给 at 时接在轨道末尾，duration 换算成 out')
ok(list(tl['media'])==['m1','m2'] and res[0]['end']==2,'按路径自动登记素材并编号')
raises(lambda:T.apply(tl,[{'op':'add_clip','media':'m1','at':1,'out':1}],probe),'重叠','同轨重叠会报错并点名片段')
raises(lambda:T.apply(tl,[{'op':'set','clip':'c1','speed':2},{'op':'set','clip':'c9','x':0}],probe),'第 2 条命令','出错时指出第几条命令，整批不生效')
raises(lambda:T.apply(tl,[{'op':'set','clip':'c1','colour':{}}],probe),'没有这个字段','字段写错会列出可用字段')
raises(lambda:T.apply(tl,[{'op':'set','clip':'c1','out':9}],probe),'超出素材长度','out 超出素材长度会报错')
t2,res,_=T.apply(tl,[{'op':'split','clip':'c1','at':1}],probe)
a,b=T.find(t2,'c1')[1],T.find(t2,'c3')[1]
ok(a['out']==1 and b['in']==1 and b['at']==1 and res[0]['right']=='c3','split 在时间点切成两段')
t2,_,_=T.apply(tl,[{'op':'delete','clip':'c1','ripple':True}],probe)
ok(T.find(t2,'c2')[1]['at']==0,'delete 加 ripple 后面的片段前移补位')
t2,_,_=T.apply(tl,[{'op':'set','clip':'c1','speed':2,'ripple':True}],probe)
ok(T.length(T.find(t2,'c1')[1])==1 and T.find(t2,'c2')[1]['at']==1,'变速两倍后片段变短，ripple 让后面跟上')
t2,_,_=T.apply(tl,[{'op':'add_clip','media':'m1','in':0,'out':1,'at':2,'ripple':True}],probe)
ok(T.find(t2,'c2')[1]['at']==3,'add_clip 加 ripple 是插入，后面整体后移')
t2,_,w=T.apply(tl,[{'op':'set','clip':'c2','transition':'dissolve'}],probe)
ok(T.find(t2,'c2')[1]['transition']=={'type':'dissolve','duration':0.5} and not w,'转场可简写成名称，默认半秒')
_,_,w=T.apply(tl,[{'op':'move','clip':'c2','at':3},{'op':'set','clip':'c2','transition':'fade'}],probe)
ok(any('不会生效' in x for x in w),'转场前面不挨着片段时给提醒')
t2,res,_=T.apply(tl,[{'op':'add_text','text':'标题','at':0.5,'duration':1,'size':0.1}],probe)
ok(T.find(t2,'t1')[1]['text']=='标题' and res[0]['track']=='T1','add_text 放进文字轨')
ids=lambda t:[x['id'] for x in t['tracks']]
ok(ids(tl)==['V1','T1','A1'] and T.track(tl,'V1').get('main') is True,'新时间线：V1 是主轨，文字轨在它上面，音轨单独一组')
t2,_,_=T.apply(tl,[{'op':'add_track','kind':'video'},{'op':'add_track','kind':'text'},{'op':'add_track','kind':'audio'}],probe)
ok(ids(t2)==['V1','V2','T1','T2','A1','A2'],f'新视频轨叠在视频最上面、文字下面，新文字轨在最上面，新音轨在最下面 {ids(t2)}')
t2,_,_=T.apply(t2,[{'op':'add_track','kind':'video','id':'V9','above':'T2'},{'op':'add_track','kind':'audio','id':'A9','above':'A1'},{'op':'set_track','track':'T1','below':'V2'}],probe)
ok(ids(t2)==['V1','T1','V2','T2','V9','A9','A1','A2'],f'above、below 按画面层和音轨分别摆放 {ids(t2)}')
raises(lambda:T.apply(tl,[{'op':'remove_track','track':'V1'}],probe),'主轨','主轨不能删除')
raises(lambda:T.apply(tl,[{'op':'add_track','kind':'text','below':'V1'}],probe),'主轨是最底下','主轨下面不能放画面轨')
raises(lambda:T.apply(tl,[{'op':'add_track','kind':'audio','above':'V1'}],probe),'音轨只能相对音轨','音轨不能插进画面层')
raises(lambda:T.apply(tl,[{'op':'set_track','track':'V1','above':'T1'}],probe),'固定在最底下','主轨不能挪')
bad=copy.deepcopy(tl);bad['tracks'][0].pop('main');bad['tracks'].insert(0,bad['tracks'].pop(1))
raises(lambda:T.validate(bad),'要放到它上面','文件里把文字轨排到主轨下面会报错')
old=copy.deepcopy(tl);old['tracks'][0].pop('main')
T.validate(old)
ok(old['tracks'][0].get('main') is True,'没标主轨的旧时间线把第一条视频轨当主轨')
t2,_,_=T.apply(tl,[{'op':'marker','at':1.5,'label':'重音'},{'op':'canvas','fps':25}],probe)
ok(t2['markers'][0]['label']=='重音' and t2['canvas']['fps']==25,'标记和画布设置')
raises(lambda:T.apply(tl,[{'op':'canvas','fps':33.3}],probe),'canvas.fps','不支持的帧率会报错')
t2,_,_=T.apply(tl,[{'op':'replace','timeline':T.blank(640,360,24)}],probe)
ok(t2['canvas']['width']==640 and not T.track(t2,'V1')['clips'],'replace 整体换掉时间线')
raises(lambda:T.apply(tl,[{'op':'add_clip','path':GAP,'track':'V1'}],probe),'不能放在视频轨','音频素材不能放进视频轨')

# ---------- 工程和步骤 ----------
s.setup()
made=T.create(s,{'name':'内核测试','width':1280,'height':720,'fps':30})
pid=made['id'];F=Path(made['folder'])
ok((F/'timeline.json').is_file() and T.steps(F)[0]['n']==0,'新建工程写出 timeline.json 和第 0 步')
r1=T.edit(F,'放两段',[{'op':'add_clip','path':RED,'out':2},{'op':'add_clip','path':GREEN,'duration':2}],probe)
ok(r1['step']['n']==1 and r1['step']['duration']==2*2,'edit 记成第 1 步')
raises(lambda:T.edit(F,'坏命令',[{'op':'nope'}],probe),'没有 nope','未知命令报错')
ok(T.state(F)['head']==1,'报错的命令不留步骤')
raw=json.loads((F/'timeline.json').read_text('utf-8'))
raw['tracks'][0]['clips'][0]['opacity']=0.5
(F/'timeline.json').write_text(json.dumps(raw,ensure_ascii=False),encoding='utf-8')
tl,head,err=T.current(F)
ok(head==2 and not err and T.steps(F)[-1]['by']=='file','直接改 timeline.json 会记成一步')
(F/'timeline.json').write_text('{"schema":"inking.timeline/1"',encoding='utf-8')
tl,head,err=T.current(F)
ok(head==2 and '不是有效的 JSON' in err,'文件改坏时不记步骤并说明')
raises(lambda:T.edit(F,'继续',[{'op':'marker','at':1,'label':'x'}],probe),'先把文件改对','文件有误时拒绝继续 edit')
T.revert(F,1)
tl,head,err=T.current(F)
ok(head==3 and not err and 'opacity' not in T.find(tl,'c1')[1],'revert 回到第 1 步记成新的一步并改回文件')
note=T.add_note(F,{'step':3,'t':1.0,'box':[0.1,0.1,0.3,0.3],'text':'这里转场太硬'})
T.pause(F,True,'等一下')
raises(lambda:T.edit(F,'加转场',[{'op':'set','clip':'c2','transition':'dissolve'}],probe),'等一下','暂停后 edit 被挡住并带上说明')
got=T.take_notes(F)
ok(len(got)==1 and got[0]['text']=='这里转场太硬' and not T.take_notes(F),'新意见只交一次')
T.pause(F,False)
r=T.edit(F,'加转场',[{'op':'set','clip':'c2','transition':{'type':'dissolve','duration':1}}],probe)
T.resolve(F,[note['id']],'改成 1 秒溶解')
ok(T.notes(F)[0]['status']=='done' and T.notes(F)[0]['done_step']==r['step']['n'],'回复意见记下处理时的步骤')
ok(T.notes(F)[0]['marks']==[{'type':'rect','box':[0.1,0.1,0.3,0.3],'t':1,'n':1,'under':['c1']}],'旧写法 box 记成框 1，时间按 t 算')
rect={'type':'rect','box':[0.4,0.4,0.2,0.2]};arrow={'type':'arrow','from':[0.5,0.5],'to':[0.3,0.5]}
full=T.add_note(F,{'t':0.5,'text':'往左挪','keep':'颜色和字幕位置','clips':['c2'],'marks':[rect,{**arrow,'t':3.0},{**rect,'t':3.0}],
    'wants':[{'clip':'c1','set':{'x':-0.2,'scale':0.8}},{'clip':'c2','set':{'opacity':0.5}}]})
ok([(m['type'],m['n'],m['t'],m['under']) for m in full['marks']]==[('rect',1,0.5,['c1']),('arrow',1,3,['c2']),('rect',2,3,['c2'])] and 'under' not in full,'每一笔按自己的时间算碰到哪个片段，框和箭头各编各的号')
ok(full['clips']==['c2','c1'] and full['wants']==[{'clip':'c1','set':{'x':-0.2,'scale':0.8},'was':{'x':0,'scale':1}},{'clip':'c2','set':{'opacity':0.5},'was':{'opacity':1}}] and full['keep']=='颜色和字幕位置','一条意见可以给几个片段想要的参数（含原值），这些片段并进选中的片段')
ok(full['refs']=={'c2':{'track':'V1','label':'green.mp4','at':2,'end':4},'c1':{'track':'V1','label':'red.mp4','at':0,'end':2,'source':0.5,'box':[0,0,1,1]}},'选中的片段记下轨道、名字、起止，和看的那一刻在素材里第几秒、在画面什么位置')
got=T.add_note(F,{'t':0.5,'text':'x','clips':['c1'],'marks':[{**rect,'t':3.5}]})['refs']
ok(got['c1']['source']==0.5 and got['c2']['source']==1.5 and got['c2']['box']==[0,0,1,1],'只被框或箭头碰到的片段，按那一笔的时间算在素材里第几秒')
for k,v in (('kind','画面调整'),('scope','all'),('also',['c2']),('want',{'clip':'c1','set':{'x':0.1}})):
    raises(lambda:T.add_note(F,{'t':0.5,'text':'x',k:v}),f'意见不认识：{k}',f'新意见不再收 {k}')
raises(lambda:T.add_note(F,{'t':0.5,'text':'x','clips':['c9']}),'没有片段','指向不存在的片段会报错')
for w,part,msg in (([{'clip':'c1','set':{'media':'m2'}}],'不能设','想要的参数不能换素材'),([{'clip':'c1','set':{'scale':99}}],'scale','想要的参数超出范围会报错'),
        ([{'clip':'c9','set':{'x':0}}],'没有片段','想要的参数写给不存在的片段会报错'),([{'clip':'c1','set':{'x':0}},{'clip':'c1','set':{'y':0}}],'c1 写了两次','同一片段的参数写两次会报错'),
        ({'clip':'c1','set':{'x':0}},'wants 里每一项','wants 不是列表时说明写法')):
    raises(lambda:T.add_note(F,{'t':0.5,'text':'x','wants':w}),part,msg)
raises(lambda:T.add_note(F,{'t':0.5,'text':' ','keep':' '}),'写一句怎么改','没写文字、不要动，也没给参数时报错')
ok(T.add_note(F,{'t':0.5,'wants':[{'clip':'c1','set':{'x':0.1}}]})['clips']==['c1'] and T.add_note(F,{'t':0.5,'keep':'这一段','clips':['c1']})['text']=='','只给参数、只写不要动都能发')
raises(lambda:T.add_note(F,{'text':'x','marks':[rect]}),'缺少时间','框和箭头不知道画在哪一刻时报错')
ok(T.add_note(F,{'text':'x','marks':[{**rect,'t':3}]})['marks'][0]['under']==['c2'],'意见没有时间，框自己写了也行')
raises(lambda:T.add_note(F,{'t':0.5,'text':'x','marks':[{**rect,'t':-1}]}),'marks.t','框和箭头的时间和别处一样校验')
for k in (0,1000,1.5,True):raises(lambda:T.add_note(F,{'t':0.5,'text':'x','marks':[{**rect,'n':k}]}),'1～999',f'框和箭头的编号不收 {k}')
raises(lambda:T.add_note(F,{'t':0.5,'text':'x','marks':[{**rect,'n':2},{**arrow,'n':2},{**rect,'n':2}]}),'框 2 写了两笔','同类的编号重复会报错')
ok([m['n'] for m in T.add_note(F,{'t':0.5,'text':'x','marks':[rect,{**rect,'n':1},arrow,{**rect,'n':4},rect]})['marks']]==[2,1,1,4,3],'没写编号的按先后补，跳过写明的')
span=T.add_note(F,{'t':0,'end':3.5,'frame':3.0,'text':'这一段节奏慢','marks':[rect]})
ok(span['frame']==3.0 and span['marks'][0]['t']==3 and span['marks'][0]['under']==['c2'] and span['end']==3.5,'选了时间段时，没写时间的框按画面停的那一帧算')
several=T.add_note(F,{'ranges':[[3.0,3.5],[0.5,1.0],[0.9,1.5]],'frame':3.2,'text':'这两段都慢一点'})
ok(several['ranges']==[[0.5,1.5],[3.0,3.5]] and several['t']==0.5 and 'end' not in several and several['frame']==3.2,'一条意见可以选几段时间，按先后排好，碰在一起的并成一段')
ok(T.add_note(F,{'ranges':[[0.5,1.0],[1.0,1.5]],'text':'x'})['end']==1.5 and 'ranges' not in T.notes(F)[-1],'并完只剩一段时写成 t 和 end')
raises(lambda:T.add_note(F,{'ranges':[[1.0,1.0]],'text':'x'}),'晚于起','时间段的止不晚于起会报错')
raises(lambda:T.add_note(F,{'t':0,'end':1,'ranges':[[1.0,2.0]],'text':'x'}),'只写一个','ranges 和 end 不能都写')
raises(lambda:T.add_note(F,{'ranges':[],'text':'x'}),'ranges','空的 ranges 会报错')

# 写给 Agent 的文字：选了什么决定第二行怎么写，只写了不要动时把「只改」换成「说的是」。
one='c1（V1，red.mp4，素材 0.50 秒处）';two='c2（V1，green.mp4）';timed={'end':3,'frame':0.5};wrong=[]
for data,rest in (({'clips':['c1']},f'：{one}'),({'clips':['c1','c2'],'marks':[rect]},f'这 2 段：{one}、{two}'),
        ({'clips':['c1'],**timed},f'这 1 段在上面时间段里的部分：{one}'),({'clips':['c1','c2'],'marks':[rect],**timed},f'这 2 段在上面时间段里的部分：{one}、{two}'),
        ({'marks':[rect]},'框里的地方'),({'marks':[arrow]},'箭头指的地方'),({'marks':[rect,arrow]},'框和箭头指到的地方'),
        ({'marks':[rect],**timed},'上面时间段里、框里的地方'),({'marks':[arrow],**timed},'上面时间段里、箭头指的地方'),({'marks':[rect,arrow],**timed},'上面时间段里、框和箭头指到的地方'),
        ({'end':3},'上面时间段里的画面、文字和声音'),({},None)):
    for said,first,only in (({'text':'往左一点'},'往左一点','只改'),({'keep':'字幕'},'（没写怎么改，只写了不要动的内容）','说的是')):
        lines=note_text(T.add_note(F,{'t':0.5,**said,**data})).split('\n')
        if not lines[0].endswith('）：'+first) or [x for x in lines if '只改' in x or '说的是' in x]!=([f'  {only}{rest}'] if rest else []):wrong.append(lines)
ok(not wrong,f'选了什么就写只改什么，什么都没选时不写，只写了不要动时不出现「只改」 {wrong[:1]}')
text=note_text(T.add_note(F,{'t':0.5,'wants':[{'clip':'c1','set':{'x':-0.2,'scale':0.8}},{'clip':'c2','set':{'opacity':0.5}}]}))
ok(text.split('\n')[0].endswith('：（没写文字，按下面的参数改）') and text.endswith(f'\n  只改这 2 段：{one}、{two}\n  想要的参数：c1 x 从 0 改成 -0.2，scale 从 1 改成 0.8；c2 opacity 从 1 改成 0.5'),'只调了参数时，几个片段的参数都写出来')
text=note_text({'id':'n1','step':1,'text':'字小一点','t':59.996,'clips':[f't{i}' for i in range(1,15)],'refs':{f't{i}':{'track':'T1','label':'字','at':i,'end':i+1} for i in range(1,15)},'marks':[{**rect,'t':60,'n':1,'under':['t1','t14']}]})
ok(text.count('（T1，字）')==12 and '、t12（T1，字）、t13、t14\n' in text and text.endswith('，碰到 t1、t14') and text.startswith('- n1（第 1 步 1:00.00）') and '的画面' not in text,'最多写全 12 段，写过的只写编号；和第一行同一刻的框不重复写时间')
P=Path(T.create(s,{'name':'贴图和字幕','width':640,'height':360,'fps':30})['folder'])
T.edit(P,'放好',[{'op':'add_clip','path':PNG},{'op':'add_text','text':'第一行\n第二行','at':0}],probe)
got=T.add_note(P,{'t':1,'text':'往上一点','clips':['c1','t1']})
ok('box' in got['refs']['c1'] and note_text(got).endswith('\n  只改这 2 段：c1（V1，blue.png）、t1（T1，第一行 第二行）'),'图片不写素材里第几秒，两行的文字写成一行')

# 剪接点不在整帧上时，出片四舍五入到帧：37.4 帧处开始的片段，第 37 帧就看得见；37.6 帧处开始的要到第 38 帧。
for at,cid,color in ((37.4/30,'c2',(0,255,0)),(37.6/30,'c1',(255,0,0))):
    Q=Path(T.create(s,{'name':'剪接点不在整帧上 '+cid,'width':640,'height':360,'fps':30})['folder'])
    T.edit(Q,'放好',[{'op':'add_clip','path':RED,'in':0,'out':round(at,4)},{'op':'add_clip','path':GREEN,'in':1,'out':2,'at':round(at,4)}],probe)
    got=T.add_note(Q,{'t':1.241,'text':'x','clips':[cid],'marks':[rect]})
    ok(near(pixel(R.frame(s,Q,T.current(Q)[0],1.241,320)[0],0.5,0.5),color) and got['marks'][0]['under']==[cid] and got['refs'][cid]['source']==(1 if cid=='c2' else 1.241),f'剪接点在第 {at*30:.1f} 帧，第 37 帧上画的框算在看得见的 {cid} 上')

# 删掉的编号不再给别的片段，回到旧的一步以后也一样。以前的工程没记过编到几号，翻一遍步骤补上。
N=Path(T.create(s,{'name':'编号','width':640,'height':360,'fps':30})['folder'])
more=lambda:[x['id'] for x in T.edit(N,'加一段',[{'op':'add_clip','path':RED,'out':1},{'op':'add_text','text':'字','duration':1}],probe)['results']]
drop=lambda ids:T.edit(N,'删掉',[{'op':'delete','clips':ids}],probe)
got=[more()];drop(got[0]);got.append(more());T.revert(N,1);got.append(more());drop(got[2])
st=T.state(N);del st['last'];T.save(T.home(N)/'state.json',st);got.append(more())
ok(got==[['c1','t1'],['c2','t2'],['c3','t3'],['c4','t4']],f'片段和文字的编号用过就不再给别的片段 {got}')

# 旧版本存下的意见：有 kind、scope、also、want 和最外层的 under，框和箭头没有自己的时间和编号。
legacy={'id':f'n{len(T.notes(F))+1}','created':'2026-01-01T10:00:00','step':4,'text':'往左挪','status':'new','kind':'画面调整','keep':'颜色','t':0.5,'marks':[rect,arrow],'clips':['c1'],'scope':'all','also':['c2'],
    'want':{'clip':'c1','set':{'x':-0.2},'was':{'x':0}},'under':['c1'],'refs':{'c1':{'track':'V1','label':'red.mp4','source':0.5,'box':[0,0,1,1]},'c2':{'track':'V1','label':'green.mp4'}}}
T.save(T.home(F)/'notes.json',T.notes(F)+[legacy])
ok(T.notes(F)[-1]==legacy and note_text(legacy)==f'''- {legacy["id"]}（第 4 步 0:00.50）[画面调整]：往左挪
  指的是：{one}
  画面框 [0.40, 0.40, 0.20, 0.20]（左, 上, 宽, 高，按画面比例）
  箭头从 (0.50, 0.50) 指到 (0.30, 0.50)（按画面比例）
  框和箭头落在：{one}
  不要动：颜色
  范围：勾选的同类一起改：{two}
  想要的参数：{one} x 从 0 改成 -0.2''','旧格式的意见照常读，写给 Agent 的还是原来的样子')
ok(note_text({'id':'n1','step':1,'text':'','kind':'保留此处','t':1})=='- n1（第 1 步 0:01.00）[保留此处]：（没写文字，看下面的参数）'
   and note_text({'id':'n1','step':1,'text':'挪开','t':1,'marks':[rect,rect]}).split('\n')[2:]==['  框 1：[0.40, 0.40, 0.20, 0.20]（左, 上, 宽, 高，按画面比例）','  框 2：[0.40, 0.40, 0.20, 0.20]（左, 上, 宽, 高，按画面比例）'],'旧意见缺哪些字段都能写成文字')
got=T.take_notes(F)
ok(got[-1]=={**legacy,'status':'seen','seen':got[-1]['seen']},'旧格式的意见照常交给 Agent')
T.resolve(F,[legacy['id']],'挪好了')
ok(T.notes(F)[-1]=={**got[-1],'status':'done','reply':'挪好了','done':T.notes(F)[-1]['done'],'done_step':4},'旧格式的意见照常回复，原来的字段都留着')

# ---------- 出片画面 ----------
tl=T.current(F)[0]
def at(t,timeline=None,w=320):
    return R.frame(s,F,timeline or tl,t,w)[0]
ok(near(pixel(at(0.5),0.5,0.5),(255,0,0)),'0.5 秒是红色')
ok(near(pixel(at(3.6),0.5,0.5),(0,255,0)),'3.6 秒是绿色')
mid=pixel(at(2.0),0.5,0.5)
ok(80<mid[0]<180 and 80<mid[1]<180,f'剪接点上溶解转场各占一半 {mid}')
ok(near(pixel(at(1.4),0.5,0.5),(255,0,0)),'转场开始前仍是红色')
ok(near(pixel(at(2.55),0.5,0.5),(0,255,0)),'转场结束后是绿色')
t3,_,_=T.apply(tl,[{'op':'set','clip':'c1','fade_in':1}],probe)
half=pixel(at(0.5,t3),0.5,0.5)
ok(90<half[0]<170 and half[1]<40,f'淡入到一半时亮度约一半 {half}')
t3,_,_=T.apply(tl,[{'op':'add_track','kind':'video'},{'op':'add_clip','path':PNG,'track':'V2','at':0,'duration':4,'scale':0.25,'x':0.3,'y':-0.3}],probe)
ok(near(pixel(at(0.5,t3),0.8,0.2),(0,0,255)) and near(pixel(at(0.5,t3),0.2,0.8),(255,0,0)),'上层图片按 scale、x、y 叠在右上角')
t3,_,_=T.apply(tl,[{'op':'add_clip','path':TALL,'track':'V1','at':4,'duration':1}],probe)
img=at(4.5,t3)
ok(near(pixel(img,0.5,0.5),(255,255,255)) and near(pixel(img,0.1,0.5),(0,0,0)),'竖拍素材默认完整放进画面，两边留黑')
t4,_,_=T.apply(t3,[{'op':'set','clip':'c3','fit':'cover'}],probe)
ok(near(pixel(at(4.5,t4),0.1,0.5),(255,255,255)),'fit=cover 铺满画面')
t3,_,_=T.apply(tl,[{'op':'add_text','text':'测试 ABC','at':0,'duration':2,'size':0.15,'y':0}],probe)
with Image.open(at(1.0,t3,640)) as im:
    box=im.convert('RGB').crop((160,140,480,220))
    white=sum(1 for p in box.get_flattened_data() if min(p)>200)
ok(white>300,f'文字画在画面中央（白色像素 {white}）')
def white_center(t):
    with Image.open(at(1.0,t,640)) as im:
        return sum(1 for p in im.convert('RGB').crop((200,140,440,220)).get_flattened_data() if min(p)>200)
t4,_,_=T.apply(t3,[{'op':'add_track','kind':'video','above':'T1'},{'op':'add_clip','path':BLUE,'track':'V2','at':0,'duration':2,'scale':0.8}],probe)
ok(T.find(t4,'c3')[0]['id']=='V2' and white_center(t4)<20,f'视频轨排在文字轨上面时盖住文字（白色像素 {white_center(t4)}）')
t4,_,_=T.apply(t4,[{'op':'set_track','track':'T1','above':'V2'}],probe)
ok(white_center(t4)>300,'把文字轨挪到上面，文字又露出来')
t3,_,_=T.apply(tl,[{'op':'set','clip':'c1','opacity':0.5}],probe)
p=pixel(at(0.5,t3),0.5,0.5)
ok(100<p[0]<160,f'不透明度 0.5 叠在黑底上 {p}')
t3,_,_=T.apply(tl,[{'op':'set','clip':'c1','color':{'saturation':0}}],probe)
p=pixel(at(0.5,t3),0.5,0.5)
ok(abs(p[0]-p[1])<25 and abs(p[1]-p[2])<25,f'饱和度 0 变灰 {p}')
t3,_,_=T.apply(tl,[{'op':'set','clip':'c1','crop':[0.5,0,0.5,1],'fit':'stretch'}],probe)
ok(near(pixel(at(0.5,t3),0.1,0.5),(255,0,0)),'裁切后拉伸铺满')
got=R.layers_at(tl,0.5)
ok([e['id'] for e in got]==['c1'] and got[0]['box']==[0,0,1,1] and got[0]['main'] and got[0]['source']==0.5,f'画面层查询：0.5 秒只有主轨的 c1，铺满画面 {got}')
ok([e['id'] for e in R.layers_at(tl,2.0)]==['c2','c1'],'转场中前后两段都算，后一段在上')
t4,_,_=T.apply(tl,[{'op':'add_track','kind':'video'},{'op':'add_clip','path':PNG,'track':'V2','at':0,'duration':4,'scale':0.25,'x':0.3,'y':-0.3},{'op':'add_text','text':'标题','at':0,'duration':2,'y':0}],probe)
got=R.layers_at(t4,0.5)
ok([e['id'] for e in got]==['t1','c3','c1'] and got[0]['kind']=='text','画面层从上往下：文字、画中画、主轨')
x,y,w,h=got[1]['box']
ok(abs(x-0.70625)<1e-3 and abs(y-0.075)<1e-3 and abs(w-0.1875)<1e-3 and abs(h-0.25)<1e-3,f'画中画的位置按 scale、x、y 算 {got[1]["box"]}')
ok(abs(got[0]['box'][0]+got[0]['box'][2]/2-0.5)<1e-3 and abs(got[0]['box'][1]+got[0]['box'][3]/2-0.5)<1e-3,'文字的位置按 x、y 估算')
t5,_,_=T.apply(t4,[{'op':'set','clip':'c3','rotate':90}],probe)
w2,h2=R.layers_at(t5,0.5)[1]['box'][2:]
ok(abs(w2-180/1280)<1e-3 and abs(h2-240/720)<1e-3,'旋转 90 度后外框宽高对调')
cf=R.clip_frame(s,F,tl,'c1',0.5,320)
ok(Path(cf['path']).is_file() and cf['source']==0.5 and near(pixel(cf['path'],0.5,0.5),(255,0,0)),'取片段素材的原始画面')
raises(lambda:R.clip_frame(s,F,t4,'t1'),'没有素材画面','文字片段没有素材画面')
sheet,times=R.sheet(s,F,tl,[0.5,2,3.5],200)
ok(Path(sheet).is_file() and times==[0.5,2.0,3.5],'时间线拼帧出图')

# ---------- 预览 ----------
head=T.state(F)['head']
R.schedule(s,F,head)
st=wait(lambda:(lambda x:x if x['state'] in ('ready','error') else None)(R.status(s,F,head)[0]))
ok(st and st['state']=='ready',f'第 {head} 步预览渲染完成 {st}')
info=probe_out(st['path'])
ok(int(info['video']['nb_read_frames'])==120 and 'audio' in info,f'预览帧数等于时间线长度并带声音 {info["video"]["nb_read_frames"]}')
ok(abs(float(info['audio']['duration'])-4)<0.1,'预览的声音和画面一样长')
chunks=set(R.cache(F).glob('chunks/*.mp4'))
r=T.edit(F,'最后一秒加字',[{'op':'add_text','text':'完','at':3.5,'duration':0.5}],probe)
n=r['step']['n']
R.schedule(s,F,n)
st=wait(lambda:(lambda x:x if x['state'] in ('ready','error') else None)(R.status(s,F,n)[0]))
new=set(R.cache(F).glob('chunks/*.mp4'))-chunks
ok(st and st['state']=='ready' and len(new)==1,f'只重渲改到的那一段（新增 {len(new)} 段）')
q=A.silence(s,st['path'],noise=-50,minimum=0.2)
ok(not q,'两段素材的声音都在预览里')

# 同一段文字横跨好几段预览时，几段同时用同一份字幕文件；一段正读着，另一段不能去换掉它。
held=TMP/'字幕.ass';held.write_text('同一份',encoding='utf-8')
with open(held,encoding='utf-8') as reading:
    again=A.part(held);again.write_text('同一份',encoding='utf-8')
    A.publish(again,held)
ok(A.part(held)!=A.part(held) and held.read_text('utf-8')=='同一份' and not again.exists(),'同名文件正被读着时，再生成一份不报错也不留临时文件')
was,R.PARALLEL=R.PARALLEL,4
bad=[]
for i in range(6):
    made=T.create(s,{'name':f'长标题{i}','width':640,'height':360,'fps':30})
    E=Path(made['folder'])
    k=T.edit(E,'长标题',[{'op':'add_clip','path':RED,'out':3},{'op':'add_clip','path':GREEN,'out':3},{'op':'add_text','text':f'标题{i}','at':0,'duration':6}],probe)['step']['n']
    R.schedule(s,E,k)
    got=wait(lambda:(lambda x:x if x['state'] in ('ready','error') else None)(R.status(s,E,k)[0]))
    if not got or got['state']!='ready':bad.append(got)
R.PARALLEL=was
ok(not bad,f'文字横跨多段的预览连渲 6 个工程都成功 {bad[:1]}')

def ready(F,n):
    R.schedule(s,F,n)
    return wait(lambda:(lambda x:x if x['state'] in ('ready','error','empty') else None)(R.status(s,F,n)[0]))
def other(name,fps,ops):
    made=T.create(s,{'name':name,'width':640,'height':360,'fps':fps})
    G=Path(made['folder'])
    r=T.edit(G,name,ops,probe)
    return G,r['step']['n']
# 60 帧下起点落在各种零碎帧上：每一帧都得是该放的那一段，片段末尾和分段交界不能漏出一帧底色。
ops=[];at=0;plan=[]
for i in range(24):
    ln=17+i*7%23
    ops.append({'op':'add_clip','path':(RED,GREEN)[i%2],'track':'V1','in':0.2,'duration':round(ln/60,5),'at':round(at/60,5),**({'fade_in':0.01} if i%5==4 else {})})
    plan+=[i%2]*ln;at+=ln
ops.append({'op':'add_text','text':'字','at':1.23,'duration':at/60-1.5,'size':0.05,'y':0.4})
G,k=other('逐帧',60,ops)
st=ready(G,k)
def frames(path):
    raw=subprocess.run([str(s.FF),'-v','error','-i',str(path),'-vf','crop=iw/4:ih/4,scale=1:1:flags=area','-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return [tuple(raw[i:i+3]) for i in range(0,len(raw),3)]
got=frames(st['path']) if st and st['state']=='ready' else []
black=[i for i,c in enumerate(got) if max(c)<60 and not any(o.get('fade_in') and abs(i/60-o['at'])<0.02 for o in ops if o['op']=='add_clip')]
wrong=[i for i,(c,w) in enumerate(zip(got,plan)) if max(c)>=60 and (c[1]>c[0])!=bool(w)]
ok(len(got)==len(plan) and not black and not wrong,f'60 帧逐帧核对 {len(got)}/{len(plan)} 帧：没有黑帧 {black[:5]}，也没有早一帧或晚一帧 {wrong[:5]}')

# 排在最前面的那段声音不从开头开始时，混音出来的时间戳会丢，编码曾经因此失败。
ff('-f','lavfi','-i','sine=f=220:d=20','-ac','2',str(M/'long.wav'))
LONG=str(M/'long.wav')
ops=[{'op':'add_track','kind':'audio'},{'op':'add_clip','path':LONG,'track':'A2','at':0,'out':19.13333,'fade_in':0.3,'fade_out':2.5,'volume':0.4},{'op':'add_clip','path':RED,'at':0,'out':3.5,'volume':0}]
ops+=[{'op':'add_clip','path':(RED,GREEN)[i%2],'track':'A1','in':0.2,'out':0.95,'at':round(2.43333+i*1.7,5),'volume':0.36,'fade_in':0.03,**({'speed':0.94964} if i%3==0 else {})} for i in range(9)]
G,k=other('很多声音',60,ops)
st=ready(G,k)
info=probe_out(st['path']) if st and st['state']=='ready' else {}
ok('audio' in info and abs(float(info['audio']['duration'])-T.total(T.current(G)[0]))<0.1,f'10 段声音混在一起能编码，长度和时间线一样 {st}')

# 清晰度：竖屏按短边算；换了重新渲染，换回来用原来那份；旧版本留下的预览和缓存清掉。
made=T.create(s,{'name':'竖屏','width':1080,'height':1920,'fps':30})
G=Path(made['folder'])
k=T.edit(G,'竖屏',[{'op':'add_clip','path':RED,'out':1}],probe)['step']['n']
old=T.home(G)/'previews';old.mkdir(exist_ok=True)
(old/'000001.mp4').write_bytes(b'old');(T.home(G)/'cache'/'v2'/'chunks').mkdir(parents=True)
ok(str(R.cover(s,G,T.steps(G)))==str(old/'000001.mp4'),'新预览渲染好以前，工程封面先用旧的')
shape=lambda st:tuple(probe_out(st['path'])['video'][x] for x in ('width','height'))
first=ready(G,k)
ok(first['state']=='ready' and shape(first)==(720,1280),f'竖屏预览默认短边 720 {first}')
ok(not (old/'000001.mp4').exists() and not (T.home(G)/'cache'/'v2').exists(),'旧版本留下的预览和缓存清掉了')
R.set_clarity(s,1080)
ok(R.status(s,G,k)[0]['state']=='none' and str(k) not in R.status(s,G)[0],'换清晰度后这一步要重新渲染')
st=ready(G,k)
ok(st['state']=='ready' and shape(st)==(1080,1920),f'换到 1080 后按新清晰度渲染 {st}')
R._clarity=None
ok(R.clarity(s)==1080,'清晰度记在资料库里，重开软件还在')
R.set_clarity(s,720)
ok(R.status(s,G,k)[0]=={'state':'ready','path':first['path']},'换回 720 直接用原来那份')
raises(lambda:R.set_clarity(s,999),'预览清晰度只能是','没有的清晰度不收')
keep,R.KEEP_PREVIEWS=R.KEEP_PREVIEWS,2
for i in range(3):
    k2=T.edit(G,f'改 {i}',[{'op':'set','clip':'c1','opacity':0.9-i/10}],probe)['step']['n'];ready(G,k2)
ok(R.status(s,G,1)[0]['state']=='none','预览份数超过上限时清掉最早渲染的')
ok(ready(G,1)['state']=='ready' and R.status(s,G,1)[0]['state']=='ready','回头看很早的一步，重新渲好的这份不会马上被清掉')
R.KEEP_PREVIEWS=keep
G,k=other('只有文字',30,[{'op':'add_text','text':'只有字','at':0,'duration':1.5,'size':0.2,'y':0}])
st=ready(G,k)
ok(st and st['state']=='ready' and int(probe_out(st['path'])['video']['nb_read_frames'])==45,f'只有文字的时间线也能出预览 {st}')
with Image.open(R.frame(s,G,T.current(G)[0],0.7,320)[0]) as im:
    white=sum(1 for p in im.convert('RGB').crop((80,60,240,120)).get_flattened_data() if min(p)>200)
ok(white>200,f'只有文字的截图里有字（白色像素 {white}）')
G,k=other('只有声音',30,[{'op':'add_clip','path':GAP,'in':0,'out':2.5}])
st=ready(G,k)
info=probe_out(st['path']) if st and st['state']=='ready' else {}
ok('audio' in info and int(info['video']['nb_read_frames'])==75,'只有声音时画面是底色，长度跟声音走')
G,k=other('NTSC',29.97,[{'op':'add_clip','path':RED,'out':3},{'op':'add_clip','path':GREEN,'in':1,'out':3,'speed':0.5,'transition':{'type':'slideleft','duration':1}}])
st=ready(G,k)
tl2=T.current(G)[0]
want=round((3+4)*30000/1001)
ok(st and st['state']=='ready' and abs(int(probe_out(st['path'])['video']['nb_read_frames'])-want)<=1,f'29.97 帧率预览帧数对（应为 {want}）')
ok(near(pixel(R.frame(s,G,tl2,6.5,320)[0],0.5,0.5),(0,255,0)),'慢放片段放到 0.5 倍后仍铺满后半段')
mid=R.frame(s,G,tl2,3.0,320)[0]
ok(near(pixel(mid,0.25,0.5),(255,0,0)) and near(pixel(mid,0.75,0.5),(0,255,0)),'推出转场在剪接点上左右各半')
H=TMP/'外部工程';H.mkdir()
(H/'timeline.json').write_text(json.dumps(T.current(G)[0],ensure_ascii=False),encoding='utf-8')
o=T.open_project(s,{'path':str(H)})
ok(T.steps(Path(o['folder']))[0]['title']=='打开工程' and o['id'] in [p['id'] for p in T.projects(s)['projects']],'打开带 timeline.json 的目录会登记并记第 0 步')
raises(lambda:T.open_project(s,{'path':str(M)}),'timeline.json','没有 timeline.json 的目录不能打开')

# ---------- 导出 ----------
exported=lambda folder:wait(lambda:(lambda x:x if x and x['state'] in ('ready','error') else None)(R.status(s,folder)[1]),300)
job=R.export(s,F,n,'测试成片','draft')
done=exported(F)
ok(done and done['state']=='ready',f'导出完成 {done}')
if done and done['state']=='ready':
    info=probe_out(done['path'])
    ok(info['video']['width']==1280 and int(info['video']['nb_read_frames'])==120 and 'audio' in info,'成片是画布尺寸，帧数对，带声音')
    ok(Path(done['path']).parent==F/'exports','成片放在工程的 exports 目录')
    ok('v' not in done and T.versions(F)==[],'Agent 导出的只有文件，不记成历史版本')
R.export(s,F,n,'人导的成片','draft','human');done=exported(F)
ok(done['state']=='ready' and done.get('v')==1 and [(v['v'],v['step'],v['path']) for v in T.versions(F)]==[(1,n,done['path'])],'人导出的记成历史版本 V1，记着是第几步')

# ---------- 退出时停掉渲染 ----------
# 导出一段两分钟的成片，刚开始就退出：正在跑的 FFmpeg 结束，排队的片段不再渲染，临时目录删掉，不留成片。
LX=Path(T.create(s,{'name':'退出时在导出','width':1280,'height':720,'fps':30})['folder'])
T.edit(LX,'拼长',[{'op':'add_clip','path':RED if i%2 else GREEN} for i in range(30)],probe)
R.export(s,LX,T.state(LX)['head'],'退出前的成片','high')
wait(lambda:A._live,60)
began=time.time();R.stop()
took=time.time()-began;gone=R.status(s,LX)[1]
ok(took<10 and not A._live and not [t for t in threading.enumerate() if t.name=='export'],f'退出时 {took:.1f} 秒内停下导出，不再开 FFmpeg')
ok(gone['state']=='error' and gone['done']<gone['total']-1 and not Path(gone['path']).exists() and not list(R.cache(LX).glob('export-*')),'导出到一半的不留成片，临时目录删掉')
try:A.run(s,[str(s.FF),'-version']);late=None
except A.Stopped as e:late=str(e)
ok(late=='本机服务已退出','退出以后不再开新的 FFmpeg')
waiter=threading.Thread(target=s.agent_status,args=(s.agent_n,));waiter.start();time.sleep(0.3)
began=time.time();s.closing();waiter.join(5)
ok(not waiter.is_alive() and time.time()-began<2,'等 Agent 状态的请求在退出时马上返回，关服务器不用等 25 秒')
A.STOP.clear();s.shutting=False

# ---------- 没人用了自己退出 ----------
# 时限改短来测：窗口都关了 0.3 秒、Agent 闲了 1 秒就退。每 0.05 秒看一次，下限都放宽一点；上限放得很宽，GitHub 的机器慢起来也不误报。真的开窗口再关的测试在 exit.cjs。
class Door:
    def __init__(self,tickets):self.tickets=tickets;self.at=None
    def shutdown(self):self.at=time.time()
@contextlib.contextmanager
def having(key,value):
    old=getattr(s,key);setattr(s,key,value)
    try:yield
    finally:setattr(s,key,old)
@contextlib.contextmanager
def thread(name,seconds):
    t=threading.Thread(target=time.sleep,args=(seconds,),name=name);t.start()
    try:yield
    finally:t.join()
def lasted(hold=contextlib.nullcontext(),seconds=.6,touch=False,tickets={}):
    """有 hold 这件事撑着 seconds 秒，看本机服务过多少秒退出。"""
    door=Door(tickets);s.agent_last=0;s.page_seen=s.shutting=False;began=time.time()
    with hold:
        threading.Thread(target=s.retire,args=(door,.3,1,.05),daemon=True).start()
        if touch:s.agent_touch()
        time.sleep(seconds)
    wait(lambda:door.at,8);s.shutting=False
    return round((door.at or 9e9)-began,2)
kept=L.still_open;L.still_open=lambda s:False
for took,low,high,msg in (
    (lasted(),.2,3,'窗口都关了、Agent 没在用，很快就退出'),
    (lasted(having('watching',1)),.8,3,'窗口开着就留着，关了再退'),
    (lasted(s.busy('page')),.8,3,'界面上的操作做到一半，做完才退'),
    (lasted(tickets={'x':time.time()+.6}),.8,3,'正在打开窗口时不退'),
    (lasted(touch=True),.9,4,'Agent 用过以后多留一阵'),
    (lasted(s.busy('agent')),1.5,5,'Agent 的一次调用很久没完，从做完开始算'),
    (lasted(thread('export',.6)),1.5,5,'正在导出时不退，导完再多留一阵'),
    (lasted(thread('preview',2.5)),.2,2.4,'人关了窗口，没渲染完的预览不用等'),
    (lasted(thread('preview',1.4),1.4,True),2.3,6,'Agent 改完还在渲染预览，等它渲染完'),
):ok(low<=took<=high,f'{msg}（{took} 秒）')
L.still_open=lambda s:time.time()<until
until=time.time()+.6;took=lasted()
ok(.8<=took<=3,f'网页被浏览器冻结、窗口还在时不退（{took} 秒）')
L.still_open=kept;keep=L.visible;(s.PROFILE/'Browser').mkdir(exist_ok=True)
L.visible=lambda cls:{1:'INKing Studio'};shut=L.still_open(s);(s.PROFILE/'Browser/lockfile').touch();opened=L.still_open(s)
L.visible=lambda cls:{1:'别的网页 - Google Chrome'};other=L.still_open(s);L.visible=keep;(s.PROFILE/'Browser/lockfile').unlink()
ok((shut,opened,other)==(False,True,False),'浏览器开着、有软件的窗口，才算窗口还在')
s.agent_last=None;s.agent_saved=0

# ---------- 导入成片 ----------
V=TMP/'成片';V.mkdir();(TMP/'空文件夹').mkdir()
for src,name in ((GREEN,'片子_V2.mp4'),(RED,'片子_V1.mp4'),(TALL,'花絮.mp4')):shutil.copy(src,V/name)
(V/'studio.json').write_text(json.dumps({'schema':1,'media':[{'path':'花絮.mp4','full':False}]}),encoding='utf-8')
before={f.name:f.stat().st_mtime_ns for f in V.iterdir()}
ok([f.name for f in T.scan_films(s,str(V))[1]]==['片子_V1.mp4','片子_V2.mp4'],'文件夹里的成片按文件名里的版本号排，清单标了不是整片的跳过')
imp=T.import_project(s,{'path':str(V),'name':'导入测试'})
IF=Path(imp['folder']);idx=T.steps(IF)
ok(imp['steps']==2 and [e['title'] for e in idx]==['新建工程','导入 片子_V1.mp4','导入 片子_V2.mp4'] and [e['by'] for e in idx[1:]]==['import','import'],'导入文件夹：一个版本一步，记成人导入的')
tl2=T.read_step(IF,2)['timeline'];main=T.main_track(tl2)
ok(len(main['clips'])==1 and main['clips'][0]['id']=='c2' and tl2['media'][main['clips'][0]['media']]['path']==str(V/'片子_V2.mp4') and tl2['canvas']['fps']==60 and all(not t['clips'] for t in tl2['tracks'] if not t.get('main')),'每一步的主轨上只有这一版，画布跟着成片，片段编号接着往下数')
ok(T.versions(IF)==[] and T.imports(IF)==[str(V/'片子_V1.mp4'),str(V/'片子_V2.mp4')],'导入的成片只记成步骤，不占版本号')
ok({f.name:f.stat().st_mtime_ns for f in V.iterdir()}==before,'原件所在的文件夹里什么都没写')
T.pause(IF,True)
T.film_step(IF,A.probe(s,TALL),probe,'导入新版本 tall.mp4')
tl3=T.current(IF)[0]
ok(T.state(IF)['head']==3 and (tl3['canvas']['width'],tl3['canvas']['height'],tl3['canvas']['fps'])==(360,640,25),'暂停 Agent 时人也能导入新版本，画布换成新版的尺寸')
T.pause(IF,False)
one=T.import_project(s,{'path':RED})
ok(len(T.steps(Path(one['folder'])))==2 and L.get(s,one['id'])['name']=='red' and L.get(s,one['id'])['source']==RED,'导入单个视频记成第 1 步，默认用文件名当工程名，记着原件在哪')
raises(lambda:T.import_project(s,{'path':str(TMP/'空文件夹')}),'没有视频','空文件夹不能导入')

# ---------- 旧的审片工程转成剪辑工程 ----------
W=TMP/'旧审片';W.mkdir()
shutil.copy(RED,W/'旧片_V1.mp4');shutil.copy(GREEN,W/'旧片_V2.mp4')
own=s.NEW/'自建审片';own.mkdir(parents=True);shutil.copy(TALL,own/'花絮.mp4');(own/'studio.json').write_text('{"schema":1}',encoding='utf-8')
L.write(s,{'id':'old1','name':'旧审片','path':str(W),'single':False})
L.write(s,{'id':'old2','name':'自建审片','path':str(own),'single':False,'createdHere':True})
L.write(s,{'id':'old3','name':'离线审片','path':str(TMP/'不在了'),'single':False})
old_notes=[{'id':'u1','no':1,'v':'V2','path':str(W/'旧片_V2.mp4'),'frame':120,'fps':60,'full':None,'text':'飞机提前一点','keep':'月亮','date':'2026-12-01',
    'marks':[{'kind':'box','box':[0.1,0.1,0.2,0.2]},{'kind':'arrow','box':[0.5,0.5,-0.2,0]}],'object':{'label':'纸飞机','box':[0.4,0.4,0.1,0.1]}},
    {'id':'u2','no':2,'v':'V1','path':str(W/'旧片_V1.mp4'),'frame':30,'fps':30,'text':'开头慢','marks':[]},
    {'id':'u3','no':3,'v':'V9','path':'x','frame':0,'fps':30,'full':2.5,'text':'这一版没留下'}]
with s.db() as c:c.execute('insert or replace into state values(?,?,?)',('edit-old1',T.STAMP(),json.dumps({'rev':3,'notes':old_notes},ensure_ascii=False)))
s.scan(True)
rows={r['id']:r for r in L.rowset(s)}
got=rows.get(rows['old1'].get('merged'),{})
GF=Path(got.get('path','.'))
ok(got.get('edit') and got['name']=='旧审片' and got['source']==str(W) and GF.parent==s.NEW and [e['title'] for e in T.steps(GF)]==['新建工程','导入 旧片_V1.mp4','导入 旧片_V2.mp4'],'旧审片工程转成剪辑工程：每个版本一步，原件不动')
conv=T.notes(GF)
ok([(n['step'],n['t'],n['status'],n['origin']) for n in conv]==[(2,2.0,'seen','审片'),(1,1.0,'seen','审片'),(2,2.5,'seen','审片')] and not T.take_notes(GF),'批注变成那一版那一刻的意见，标成审片时记的，Agent 不会当新要求取走')
ok(conv[0]['text']=='［纸飞机］飞机提前一点' and conv[0]['keep']=='月亮' and [(m['type'],m['n']) for m in conv[0]['marks']]==[('rect',1),('arrow',1),('rect',2)] and conv[0]['marks'][1]['to']==[0.3,0.5],'框、箭头和选中的图层换成意见里的框和箭头')
ok(rows['old2'].get('edit') and 'merged' not in rows['old2'] and len(T.steps(own))==2 and (own/'timeline.json').is_file(),'在本应用新建的审片工程就地转，不另建文件夹')
ok(next(x for x in T.projects(s)['projects'] if x['id']=='old2')['imported'],'就地转的也算导入的成片')
ok(not rows['old3'].get('merged') and not rows['old3'].get('merge_failed'),'原件离线的先不转，重连以后再转')
s.scan(True)
ok(len([r for r in L.rowset(s) if r['name'].startswith('旧审片')])==2 and len(T.notes(GF))==3,'再读一遍不会重复转')
ok(any(p['id']=='old1' for p in s.scan()['items']),'旧记录还留在资料库里')
back=TMP/'挪回来';back.mkdir();shutil.copy(RED,back/'回来_V1.mp4')
L.action(s,'register',{'path':str(back),'signature':L.inspect(s,str(back))['signature'],'id':'old3'})
r3=L.get(s,'old3');m3=L.get(s,r3.get('merged','old3'))
ok(r3.get('merged') and m3.get('edit') and [e['title'] for e in T.steps(Path(m3['path']))]==['新建工程','导入 回来_V1.mp4'],'离线的旧工程重新选到原件以后，当场转成剪辑工程')

# ---------- 彻底删除工程 ----------
# 工程文件夹整个删掉，不进回收站，再从项目页移除。删之前停掉这个工程的渲染，别的工程照跑；工程外面的原件不动。
made=T.create(s,{'name':'要删的工程','width':1280,'height':720,'fps':30});DX=Path(made['folder']);dx=made['id']
T.edit(DX,'拼长',[{'op':'add_clip','path':RED if i%2 else GREEN} for i in range(30)],probe)
(DX/'exports').mkdir();shutil.copy(RED,DX/'exports'/'成片.mp4');(DX/'配音.txt').write_text('x',encoding='utf-8')
look=L.action(s,'contents',{'id':dx})
ok(look['exists'] and look['exports']==[str(Path('exports/成片.mp4'))] and look['others']==['配音.txt'] and not look['originals'] and look['files']>=4,'删之前列出导出的成片和别的文件，工程记录不算在里面')
OX=Path(T.create(s,{'name':'别的工程','width':1280,'height':720,'fps':30})['folder'])
T.edit(OX,'拼长',[{'op':'add_clip','path':RED} for i in range(30)],probe)
R.export(s,DX,T.state(DX)['head'],'删时在导出','high');R.export(s,OX,T.state(OX)['head'],'别的在导出','draft')
wait(lambda:len(A._live)>1,60)
(DX/'后来的.txt').write_text('x',encoding='utf-8')
raises(lambda:L.action(s,'delete',{'id':dx,'key':look['key']}),'有变化','看过以后工程文件夹里多了文件，要重新确认')
began=time.time();L.action(s,'delete',{'id':dx,'key':L.action(s,'contents',{'id':dx})['key']});took=time.time()-began
ok(took<10 and not DX.exists() and not any(r['id']==dx for r in L.rowset(s)) and not any(x['id']==dx for x in s.scan()['items']) and str(DX).casefold() not in R._jobs,f'正在导出的工程 {took:.1f} 秒内停下渲染，文件夹删掉，从项目页移除')
wait(lambda:R.status(s,OX)[1]['state']!='rendering',300)
ok(R.status(s,OX)[1]['state']=='ready' and Path(R.status(s,OX)[1]['path']).is_file(),'别的工程的导出没被停，照常导完')
T.create(s,{'name':'要删的工程'})
ok(not R.job(s.NEW/'要删的工程')['halt'].is_set(),'同一个位置再建工程，渲染不受删掉的那个影响')
IMPX=T.import_project(s,{'path':RED,'name':'删导入的'});ix=L.get(s,IMPX['id'])
look=L.action(s,'contents',{'id':ix['id']})
ok(look['source']==RED and not look['originals'],'导入的成片工程：原件在外面，列出来说明不删')
L.action(s,'delete',{'id':ix['id'],'key':look['key']})
ok(not Path(IMPX['folder']).exists() and Path(RED).is_file(),'删掉导入的成片工程，原件还在')
look=L.action(s,'contents',{'id':'old2'})
ok(look['originals']==['花絮.mp4'] and look['source'] is None,'就地转的旧审片工程：原片就在工程文件夹里，删之前点名列出')
raises(lambda:L.action(s,'contents',{'id':'old1'}),'只有剪辑工程','旧审片记录不能彻底删除')
BAD=T.import_project(s,{'path':RED,'name':'记录坏了的'});(T.home(Path(BAD['folder']))/'index.json').write_text('坏的',encoding='utf-8')
L.action(s,'delete',{'id':BAD['id'],'key':L.action(s,'contents',{'id':BAD['id']})['key']})
ok(not Path(BAD['folder']).exists(),'步骤记录读不出来的工程也能删')
L.write(s,{'id':'inner','name':'里面的','path':str(own/'子目录'),'single':False})
raises(lambda:L.action(s,'contents',{'id':'old2'}),'别的工程','工程文件夹里还有别的工程时不删')
with s.db() as c:c.execute("delete from libraries where id='inner'")
L.write(s,{'id':'ghost','name':'没了','path':str(TMP/'早就没了'),'single':False,'edit':True})
look=L.action(s,'contents',{'id':'ghost'})
L.action(s,'delete',{'id':'ghost','key':look['key']})
ok(not look['exists'] and not any(r['id']=='ghost' for r in L.rowset(s)),'工程文件夹已经不在时，只从项目页移除')
L.write(s,{'id':'bad','name':'资料库','path':str(s.HOME),'single':False,'edit':True})
raises(lambda:L.action(s,'contents',{'id':'bad'}),'不像剪辑工程','不是工程文件夹的位置不删')
(TMP/'timeline.json').write_text('{}',encoding='utf-8')
L.write(s,{'id':'bad','name':'外层','path':str(TMP),'single':False,'edit':True})
raises(lambda:L.action(s,'contents',{'id':'bad'}),'资料库','里面装着资料库的文件夹不删')
ok(s.HOME.is_dir() and own.is_dir() and (own/'花絮.mp4').is_file(),'不删的时候什么都没动')
(TMP/'timeline.json').unlink()
with s.db() as c:c.execute("delete from libraries where id='bad'")
# 有文件正被占用时什么都不删；文件夹里的挂接点只删挂接点，指向的文件夹不动；只读文件照样删掉
import _winapi
made=T.create(s,{'name':'带链接的工程'});LK=Path(made['folder'])
OUT=TMP/'链接指向';OUT.mkdir();(OUT/'留着.txt').write_text('x',encoding='utf-8')
_winapi.CreateJunction(str(OUT),str(LK/'链接'));(LK/'只读.txt').write_text('x',encoding='utf-8');os.chmod(LK/'只读.txt',0o444)
look=L.action(s,'contents',{'id':made['id']})
ok('链接' in look['others'] and not any(x.startswith('链接\\') for x in look['others']),'列文件时不进挂接点')
held=open(LK/'timeline.json','rb')
raises(lambda:L.action(s,'delete',{'id':made['id'],'key':look['key']}),'正被占用','有文件正被占用时不删')
held.close()
ok(LK.is_dir() and (LK/'只读.txt').is_file() and (LK/'链接').exists() and any(r['id']==made['id'] for r in L.rowset(s)) and not list(LK.parent.glob('.inking-delete-*')),'没删成时文件夹原样还在，工程也还在项目页上')
got=L.action(s,'delete',{'id':made['id'],'key':look['key']})
ok(got['erased'] and not got['left'] and not LK.exists() and (OUT/'留着.txt').is_file() and not list(LK.parent.glob('.inking-delete-*')),'删掉了只读文件和挂接点，挂接点指向的文件夹还在')

# ---------- 读剪贴板 ----------
# 另起一个进程，换到自己建的窗口站里。每个窗口站有自己的剪贴板，不会动到人正在用的那个。
CLIP='''
import ctypes,json,sys,threading,time
sys.path.insert(0,sys.argv[1])
import library as L
u,k,P=ctypes.windll.user32,ctypes.windll.kernel32,ctypes.c_void_p
for f in (u.CreateWindowStationW,u.CreateDesktopW,u.CreateWindowExW,u.SetClipboardData,k.GlobalAlloc,k.GlobalLock):f.restype=P
station=P(u.CreateWindowStationW(None,0,0x10000000,None));assert u.SetProcessWindowStation(station)
desk=P(u.CreateDesktopW('clip',None,None,0,0x10000000,None));assert u.SetThreadDesktop(desk)
def put(kind=0,raw=b''):
    assert u.OpenClipboard(None) and u.EmptyClipboard()
    if raw:
        h=P(k.GlobalAlloc(2,ctypes.c_size_t(len(raw))));ctypes.memmove(P(k.GlobalLock(h)),raw,len(raw));k.GlobalUnlock(h);assert u.SetClipboardData(kind,h)
    u.CloseClipboard()
def hold(seconds):
    # 别的程序都是带着自己的窗口打开剪贴板的，不带窗口的不算占着。
    ready=threading.Event()
    def work():
        u.SetThreadDesktop(desk);win=P(u.CreateWindowExW(0,'STATIC','',0,0,0,0,0,None,None,None,None))
        assert u.OpenClipboard(win);ready.set();time.sleep(seconds);u.CloseClipboard();u.DestroyWindow(win)
    t=threading.Thread(target=work);t.start();assert ready.wait(5);return t
out={}
put();out['空的']=L.clipboard()
put(8,bytes(64));out['只有图片']=L.clipboard()
put(13,'你好 😀\\r\\n第二行\\0后面是别的程序留下的'.encode('utf-16-le'));out['文字']=L.clipboard()
t=hold(.2);out['等一下']=L.clipboard();t.join()
t=hold(1.5)
try:out['一直占着']=L.clipboard()
except ValueError as e:out['一直占着']=str(e)
t.join();print(json.dumps(out))
'''
r=subprocess.run([sys.executable,'-I','-B','-X','utf8','-c',CLIP,str(Path(opt.app).resolve())],capture_output=True,text=True,encoding='utf-8',creationflags=subprocess.CREATE_NO_WINDOW,timeout=60)
got=json.loads(r.stdout) if r.returncode==0 else r.stderr[-300:]
ok(got=={'空的':'','只有图片':'','文字':'你好 😀\n第二行','等一下':'你好 😀\n第二行','一直占着':'剪贴板正被别的程序占着，请按 Ctrl+V 粘贴'},f'剪贴板里的文字读得对，没有文字时是空的，被别的程序占着时先等，等不到就说明原因 {got}')

# ---------- 接口权限 ----------
srv=s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
s.PORT=srv.server_port;srv.token='t'*64;srv.tickets={};srv.cookie='ink=1'
threading.Thread(target=srv.serve_forever,daemon=True).start()
def call(method,path,body=None,token=True,page=False):
    c=http.client.HTTPConnection('127.0.0.1',s.PORT,timeout=60)
    h={'X-Studio':'INK','Content-Type':'application/json'}
    if token:h['X-Local']=srv.token
    if page:h['Cookie']=srv.cookie
    c.request(method,path,json.dumps(body) if body is not None else None,h)
    r=c.getresponse();data=json.loads(r.read());c.close()
    return r.status,data
code,data=call('GET',f'/api/timeline/state?id={pid}')
ok(code==200 and data['head']==n and data['timeline']['canvas']['width']==1280,'带本机令牌能读工程状态')
code,_=call('GET',f'/api/timeline/state?id={pid}',token=False)
ok(code==403,'不带令牌被拒绝')
code,_=call('GET','/api/catalog')
ok(code==403,'令牌不能用来读其他接口')
page=http.client.HTTPConnection('127.0.0.1',s.PORT,timeout=30);page.request('GET',f'/api/agent/watch?n={s.agent_n}',headers={'Cookie':srv.cookie})
there=wait(lambda:s.watching==1,5);page.close();began=time.time();left=wait(lambda:s.watching==0,20)
ok(there and left and time.time()-began<6,f'网页挂着的请求算一个开着的窗口，断开后 {time.time()-began:.1f} 秒内就知道')
for some in ({'cut.left':200,'cut.snap':False},{'cut.last':'a'},{'cut.left':None}):call('POST','/api/state/prefs?merge=1',some,False,True)
ok(call('GET','/api/state/prefs',None,False,True)[1]=={'cut.left':None,'cut.snap':False,'cut.last':'a'},'界面上调过的只存改了的那几项，两个窗口同时开着也不会互相盖掉')
keep,L.clipboard=L.clipboard,lambda:'剪贴板里的字'
ok(call('POST','/api/clipboard',{},False,True)==(200,{'text':'剪贴板里的字'}) and call('POST','/api/clipboard',{})[0]==403,'界面能读剪贴板，Agent 用本机令牌读不了')
L.clipboard=keep
s.shutting=True;code,_=call('POST','/api/ticket',{});s.shutting=False
ok(code==400 and call('POST','/api/ticket',{})[0]==200,'正在退出时不再发新的入口')
code,_=call('POST','/api/delete',{'id':pid,'key':'x'})
ok(code==403 and pid in [r['id'] for r in L.rowset(s)],'Agent 用本机令牌删不了工程')
code,data=call('POST','/api/timeline/edit',{'id':pid,'title':'接口加标记','ops':[{'op':'marker','at':1,'label':'接口'}]})
ok(code==200 and data['step']['n']==n+1 and data['notes']==[],'通过接口 edit 并带回新意见')
code,data=call('POST','/api/timeline/frame',{'id':pid,'t':1,'width':320})
ok(code==200 and Path(data['path']).is_file(),'通过接口截图')
code,data=call('POST','/api/timeline/edit',{'id':pid,'title':'x','ops':[{'op':'set','clip':'c1','out':99}]})
ok(code==400 and '超出素材长度' in data['error'],'接口把出错原因原样带回')
code,data=call('POST','/api/timeline/note',{'id':pid,'t':0.5,'text':'往左一点','marks':[{'type':'rect','box':[0.2,0.2,0.3,0.4]}],'wants':[{'clip':'c1','set':{'x':-0.2}}]})
ok(code==200 and data['clips']==['c1'] and data['marks'][0]['under']==['c1'] and call('POST','/api/timeline/take',{'id':pid})[1]['notes'][0]['id']==data['id'],'通过接口写意见，再由 Agent 取走')
for k,v in (('marks',5),('clips','c1'),('wants',5),('wants',[{'clip':['c1'],'set':{'x':0}}])):
    code,data=call('POST','/api/timeline/note',{'id':pid,'t':0.5,'text':'x',k:v})
    ok(code==400 and k in data['error'],f'{k} 写错类型时说明原因（{data["error"]}）')
code,data=call('GET',f'/api/timeline/follow?id={pid}')
ok(code==200 and next(x for x in data['notes'] if x['id']==legacy['id'])['want']==legacy['want'],'跟看页能列出旧格式的意见')
code,data=call('POST','/api/timeline/version',{'id':imp['id'],'path':GREEN})
ok(code==200 and data['step']['title']=='导入新版本 green.mp4','通过接口导入新版本')
code,data=call('POST','/api/timeline/export',{'id':imp['id'],'quality':'draft'})
ok(code==200 and Path(data['path']).name=='导入测试_第4步.mp4' and data['by']=='agent','Agent 导出不写名字时写步骤号，不和版本号混在一起')
exported(IF);code,data=call('GET',f'/api/timeline/versions?id={imp["id"]}')
ok(code==200 and data['versions']==[],'导入四版、Agent 导出一次，历史版本还是空的')
code,data=call('POST','/api/timeline/export',{'id':imp['id'],'quality':'draft','by':'human'})
ok(code==200 and Path(data['path']).name=='导入测试_V1.mp4' and data['by']=='human','人导出不写名字时按下一个版本号起名')
exported(IF);code,data=call('GET',f'/api/timeline/versions?id={imp["id"]}')
ok(code==200 and [(v['v'],v['step'],v['exists']) for v in data['versions']]==[(1,4,True)],'历史版本只列人导出的，带上文件还在不在')
# 旧工程里，导入的成片也记在同一个文件里，和导出的混着编号。
T.save(T.home(IF)/'versions.json',[dict(v=i+1,kind=k,step=i+1,path=RED,created=T.STAMP()) for i,k in enumerate(('import','export','import'))])
ok([v['v'] for v in T.versions(IF)]==[2] and T.next_version(IF)==3,'旧记录里导入的略过，版本号接着导出过的往下数')
T.add_version(IF,4,GREEN,'draft')
ok([v['v'] for v in T.versions(IF)]==[2,3] and len(T.load(T.home(IF)/'versions.json'))==4,'旧工程再导出一版，以前的记录都还在')
code,data=call('GET','/api/timeline/films?path='+__import__('urllib.parse').parse.quote(str(V)))
ok(code==200 and data['films']==['片子_V1.mp4','片子_V2.mp4'] and not data['single'],'导入前能先看会排成哪几步')

# ---------- MCP 接入（agent.py 走 stdio，经本机令牌调接口）----------
s.HOME.mkdir(parents=True,exist_ok=True)
(s.HOME/'running.json').write_text(json.dumps({'pid':os.getpid(),'port':s.PORT,'secret':srv.token}),encoding='ascii')
mcp=subprocess.Popen([sys.executable,'-I','-B','-X','utf8',str(Path(opt.app).resolve()/'agent.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
seq=0
def rpc(method,params=None):
    global seq
    seq+=1
    mcp.stdin.write((json.dumps({'jsonrpc':'2.0','id':seq,'method':method,'params':params or {}},ensure_ascii=False)+'\n').encode());mcp.stdin.flush()
    reply=json.loads(mcp.stdout.readline())
    assert reply['id']==seq,reply
    return reply.get('result',reply.get('error'))
def tool(name,**args):
    r=rpc('tools/call',{'name':name,'arguments':args})
    return r['isError'],'\n'.join(c['text'] for c in r['content'] if c['type']=='text'),[c for c in r['content'] if c['type']=='image']
r=rpc('initialize',{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'test','version':'1'}})
ok(r['protocolVersion']=='2025-06-18' and r['serverInfo']['name']=='inking-studio' and 'guide' in r['instructions'],'MCP 握手返回服务名和用法说明')
ok(all(x in r['instructions'] for x in ('别处不动','先不改','写编号')),'用法说明里写了只改哪里、检查别处时先不改、回复写片段编号')
mcp.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
names={t['name'] for t in rpc('tools/list')['tools']}
ok({'guide','edit','view','notes','reply','export','show'}<=names,f'MCP 列出 {len(names)} 个工具')
err,text,_=tool('guide')
ok(not err and '剪辑命令' in text,'guide 返回剪辑指南')
err,text,_=tool('edit',id=pid,title='MCP 加标记',ops=[{'op':'marker','at':0.5,'label':'MCP'}])
ok(not err and f'第 {n+2} 步' in text,'MCP edit 记成新的一步')
note=T.add_note(F,{'step':n+2,'t':0.5,'text':'标记往后挪','keep':'颜色','clips':['c1'],'wants':[{'clip':'c1','set':{'x':0.1}}],
    'marks':[{'type':'rect','box':[0.2,0.2,0.3,0.4]},{'type':'arrow','from':[0.5,0.5],'to':[0.7,0.5],'t':3.4}]})
err,text,img=tool('view',id=pid,t=0.5,width=320)
ok(not err and len(img)==1 and img[0]['mimeType']=='image/jpeg' and '\n人的新意见（先处理这些，只改写明的范围，改完用 reply 回复）：\n- ' in text,'view 返回画面，并顺带交出人的新意见')
ok(text.endswith(f'''
- {note["id"]}（第 {n+2} 步 0:00.50）：标记往后挪
  只改：c1（V1，red.mp4，素材 0.50 秒处）
  框 1：[0.20, 0.20, 0.30, 0.40]（左, 上, 宽, 高，按画面比例），碰到 c1
  箭头 1（0:03.40 的画面）：从 (0.50, 0.50) 指到 (0.70, 0.50)（按画面比例），起点在 c2（V1，green.mp4，素材 1.40 秒处）
  不要动：颜色
  想要的参数：c1 x 从 0 改成 0.1'''),'只改哪里、框和箭头、不要动和想要的参数都写给 Agent')
err,text,_=tool('timeline',id=pid)
ok(not err and '标记往后挪' not in text,'意见只交一次')
err,text,_=tool('edit',id=pid,title='坏命令',ops=[{'op':'nope'}])
ok(err and '没有 nope' in text,'命令出错时返回 isError 和原因')
T.pause(F,True,'先停一下')
err,text,_=tool('edit',id=pid,title='暂停时改',ops=[{'op':'marker','at':1.5,'label':'x'}])
ok(err and '先停一下' in text,'人暂停时 edit 被挡住，带回暂停说明')
# notes 会先交出别的工程里还没交的意见。前面的测试在别的工程里留了几条，先取走，下面才是在等人点继续。
err,text,_=tool('notes')
ok(not err and '工程「贴图和字幕」' in text,'notes 先交出别的工程里还没交的意见')
threading.Timer(1.5,T.pause,(F,False)).start()
began=time.time()
err,text,_=tool('notes',id=pid,wait=20)
ok(not err and '人已点继续' in text and time.time()-began<10,'notes 等到人点继续就返回')
err,text,_=tool('reply',id=pid,ids=[note['id']],text='挪到 1 秒')
ok(not err and T.notes(F)[-1]['status']=='done' and T.notes(F)[-1]['reply']=='挪到 1 秒','reply 把意见标成已处理')
err,text,_=tool('notes',id=pid,all=True)
ok(not err and '已处理' in text and '挪到 1 秒' in text and '[画面调整]：往左挪' in text,'notes all 列出全部意见和状态，旧格式的也在')
T.add_note(F,{'ranges':[[0.5,1.0],[2.0,2.5]],'frame':2.1,'text':'这两段都慢一点'})
err,text,_=tool('notes',id=pid)
ok(not err and '0:00.50～0:01.00、0:02.00～0:02.50，画面停在 0:02.10' in text and '这两段都慢一点' in text,'选了几段时间的意见，每一段的起止都写给 Agent')
# 设置里「提建议」发来的建议：任何工具的结果末尾都带，只交一次，notes 等着时也会返回。
raises(lambda:s.suggest('日志在 C:\\Users\\x\\a.log'),'移除','建议里有本机路径时发不出去')
raises(lambda:s.suggest('  '),'写下','空建议发不出去')
ok(s.suggest('# 工作台建议\n\n## 我希望怎样改\n\n时间线能横着缩放')=={'waiting':1},'建议排队等 Agent 来取')
ok('suggestions' in {t['name'] for t in rpc('tools/list')['tools']},'MCP 列出 suggestions 工具')
err,text,_=tool('steps',id=pid)
ok(not err and '软件建议' in text and 'gh issue create --repo INKingStudio/INKing-Studio' in text and '时间线能横着缩放' in text and s.suggestions_waiting()=={'waiting':0},'工具结果末尾带上建议和提 issue 的做法，取走后不再排队')
err,text,_=tool('timeline',id=pid)
ok(not err and '时间线能横着缩放' not in text,'建议只交一次')
err,text,_=tool('suggestions')
ok(not err and text=='没有新的软件建议','suggestions 没有新建议时照直说')
threading.Timer(1.5,s.suggest,('导出能选文件名',)).start()
began=time.time()
err,text,_=tool('notes',id=pid,wait=20)
ok(not err and '导出能选文件名' in text and time.time()-began<10,'notes 等着时有建议发来就返回，并带上建议')
# 人说「看一下新意见」：notes 每次都查遍所有工程，刚建的工程里写的也马上拿到，不在旧工程上干等。
other=T.create(s,{'name':'刚建的测试工程','width':640,'height':360,'fps':30});OF=Path(other['folder'])
T.add_note(OF,{'t':0,'text':'片头加个标题'})
began=time.time()
err,text,_=tool('notes')
ok(not err and f'工程「刚建的测试工程」（编号 {other["id"]}）的新意见' in text and '片头加个标题' in text and time.time()-began<3,'notes 不带 id 马上查遍所有工程，刚建的工程里写的意见也拿到，写明工程编号')
err,text,_=tool('notes')
ok(not err and text=='所有工程都没有新意见','别的工程的意见也只交一次')
T.add_note(OF,{'t':0,'text':'字幕大一点'})
began=time.time()
err,text,_=tool('notes',id=pid,wait=20)
ok(not err and '字幕大一点' in text and other['id'] in text and time.time()-began<3,'在旧工程上等意见时，别的工程已有的新意见马上返回')
threading.Timer(1.5,T.add_note,(OF,{'t':0,'text':'结尾淡出'})).start()
began=time.time()
err,text,_=tool('notes',wait=20)
ok(not err and '结尾淡出' in text and time.time()-began<10,'不带 id 等意见时，哪个工程来了新意见都返回')
err,text,_=tool('notes',all=True)
ok(err and '要带工程编号' in text,'notes all 要带工程编号')
count=len([p for p in M.iterdir() if p.suffix in ('.mp4','.png','.wav')])
err,text,_=tool('find_media',folder=str(M))
ok(not err and text.startswith(f'{count} 个素材') and '"kind":"video"' in text,f'find_media 列出目录里的 {count} 个素材')
err,text,img=tool('look',path=str(M/'red.mp4'),count=4)
ok(not err and len(img)==1 and '各格时间' in text,'look 返回素材拼图')
err,text,_=tool('timeline',id='nope')
ok(err,'工程编号不存在时返回 isError')
mcp.stdin.close();mcp.wait(10)

# ---------- 命令行接入（接入提示词让 Agent 用的方式）----------
def cli(*words):
    r=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(Path(opt.app).resolve()/'agent.py'),*words],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,timeout=90)
    return r.returncode,r.stdout.decode('utf-8')
with s.db() as c:c.execute("delete from meta where id='agent'")
s.agent_last=None;s.agent_saved=0
before=s.agent_status()
ok(not before['connected'] and before['idle'] is None,'没用过时显示还没有接入')
s.suggest('首页能按时间排序')
code,text=cli('start')
ok(code==0 and '首页能按时间排序' in text and text.index('首页能按时间排序')<text.index('### edit'),'start 开头就交出还在排队的建议')
ok(code==0 and '已接入 INKing Studio' in text and '### edit' in text and '剪辑命令' in text and pid in text,'start 登记接入，一次给出用法、工具、已有工程和剪辑规则')
after=s.agent_status(before['n'])
ok(after['connected'] and after['busy'] and after['n']>before['n'],'接入后状态变成已接入')
s.agent_last=None
ok(s.agent_status()['connected'],'重启服务后仍记得接入过')
ops=TMP/'命令 1.json'
ops.write_text(json.dumps([{'op':'marker','at':1.2,'label':'命令行'}],ensure_ascii=False),encoding='utf-8-sig')
head=T.steps(F)[-1]['n']
code,text=cli('edit',f'id={pid}','title=命令行 加标记','--file',str(ops))
ok(code==0 and f'第 {head+1} 步' in text and T.steps(F)[-1]['title']=='命令行 加标记','edit 从 JSON 文件读命令，标题可以带空格')
code,text=cli('view',f'id={pid}','times=0.5,1.5','width=320')
sheet=next((l.split('：',1)[1] for l in text.splitlines() if l.startswith('拼图文件：')),'')
ok(code==0 and Path(sheet).is_file(),'view 给出图片文件的路径')
T.add_note(OF,{'t':0,'text':'命令行也查得到'})
code,text=cli('notes')
ok(code==0 and '命令行也查得到' in text and other['id'] in text,'命令行 notes 不带 id 也查遍所有工程')
code,text=cli('probe',f'paths={RED}',f'paths={GREEN}')
ok(code==0 and len(json.loads(text))==2,'同一个参数写几遍合成列表')
for words,want in ((('nope',),'没有 nope'),(('edit',f'id={pid}'),'还缺参数：title、ops'),(('view',f'id={pid}','count=三'),'count 的值不对'),(('view',f'id={pid}','--what'),'不认识 --what'),(('timeline','id=nope'),'出错')):
    code,text=cli(*words)
    ok(code==1 and want in text,f'写错时退出码是 1，并说明原因：{want}')
took=[]
def window():
    shown=s.agent_status()['show']
    took.append(shown['id'] if shown and s.agent_take(shown['n']) else None)
threading.Timer(.4,window).start()
code,data=call('POST','/api/timeline/show',{'id':pid})
ok(code==200 and data['shown'] is True and took==[pid],'show 由开着的窗口接下')
began=time.time()
ok(not s.agent_open(pid,.5) and time.time()-began<2 and s.agent_status()['show'] is None and not s.agent_take(s.agent_n),'没有窗口接时返回 False，过期后不能再接')
srv.shutdown()

# ---------- Agent 用到一半，软件退出了 ----------
import agent as G
def cut(live,answers,erased):
    """假的本机服务。answers：接下请求再断开，不然一开始就连不上。erased：running.json 也删了，正常退出是这样，被强行结束的会留着。
    返回 Agent 报的是不是软件退出了，和它去启动了几次服务。"""
    file=s.HOME/'running.json';door=socket.create_server(('127.0.0.1',0));launched=[]
    file.write_text(json.dumps({'pid':0,'port':door.getsockname()[1],'secret':'x'}),encoding='ascii')
    def serve():
        c,_=door.accept();c.recv(4096)
        if erased:file.unlink()
        door.close();c.close()
    svc=G.Service();svc.connect();svc.live=live
    if answers:threading.Thread(target=serve,daemon=True).start()
    else:
        door.close()
        if erased:file.unlink()
    def launch():launched.append(1);raise G.Failure('去启动了')
    svc.launch=launch
    try:svc.call('GET','/api/timeline/projects')
    except G.Failure as e:return isinstance(e,G.Closed),len(launched)
    finally:file.unlink(missing_ok=True)
for got,want,msg in (
    (cut(True,False,True),(True,0),'用着的时候人退出了软件，停下来，不去启动它'),
    (cut(False,True,True),(True,0),'刚发出第一个请求人就退出了，也停下来'),
    (cut(True,False,False),(True,0),'用着的时候服务被强行结束，也停下来'),
    (cut(False,False,True),(False,1),'软件没开着，开始用时启动它'),
    (cut(False,False,False),(False,1),'上次被强行结束，留下的 running.json 不算数，照样启动'),
):ok(got==want,f'{msg} {got}')
# 走 MCP 的接入进程一直开着，中间软件退了又开，端口就换了，原来的端口可能已经归了别的程序。
door=socket.create_server(('127.0.0.1',0));launched=[]
def launch():launched.append(1);raise G.Failure('去启动了')
G.svc.port,G.svc.secret,G.svc.launch=door.getsockname()[1],'x',launch
def stranger():
    with contextlib.suppress(OSError):door.accept()[0].close()
threading.Thread(target=stranger,daemon=True).start()
try:G.call('timeline',{'id':pid});got='没报错'
except G.Failure as e:got=str(e)
door.close()
ok(got=='去启动了' and launched==[1],f'每次用工具都重新读端口，不去连上次的（{got}）')

# 资料库整个换了位置（旧资料搬进安装位置的「资料」，或人把「资料」挪到新安装位置）：
# 服务启动时把库里记的旧路径换成新的。没记过位置的旧库看安装器留下的 moved-from.txt。
import sqlite3, contextlib
def relocated(dest,from_note):
    db=dest/'Profiles/default/studio.sqlite3'
    db.parent.mkdir(parents=True)
    with contextlib.closing(sqlite3.connect(s.DB)) as a,contextlib.closing(sqlite3.connect(db)) as b:a.backup(b)
    if from_note:
        with contextlib.closing(sqlite3.connect(db)) as c:
            with c:c.execute('delete from meta')
        (dest/'moved-from.txt').write_text(str(s.PROFILE),encoding='utf-8')
    keep=s.PROFILE,s.DB
    s.PROFILE,s.DB=dest,db
    try:s.setup()
    finally:s.PROFILE,s.DB=keep
    with contextlib.closing(sqlite3.connect(db)) as c:
        rows=[json.loads(r[0]) for r in c.execute('select body from libraries')]
        home=c.execute("select body from meta where id='home'").fetchone()[0]
        dump='\n'.join(r[0] or '' for t in ('libraries','state','projects') for r in c.execute(f'select body from {t}'))
    return rows,home,dump
with contextlib.closing(sqlite3.connect(s.DB)) as c:before=[json.loads(r[0]) for r in c.execute('select body from libraries')]
inside=[r for r in before if Path(r['path']).is_relative_to(s.PROFILE)]
for dest,from_note,label in ((TMP/'挪过的 资料',False,'库里记着原位置'),(TMP/'旧库 搬过来',True,'旧库没记过位置，按 moved-from.txt')):
    rows,home,dump=relocated(dest,from_note)
    moved=[r for r in rows if r['id'] in {x['id'] for x in inside}]
    ok(inside and len(moved)==len(inside) and all(Path(r['path']).is_relative_to(dest) for r in moved) and home==str(dest)
       and str(s.PROFILE)+'\\' not in dump and json.dumps(str(s.PROFILE)+'\\')[1:-1] not in dump,
       f'资料库换了位置，库里 {len(inside)} 个工程的路径换成新位置（{label}）')

print(f'\n{len(failures)} 项失败' if failures else '\n全部通过')
if not opt.keep:shutil.rmtree(TMP,ignore_errors=True)
else:print('临时目录',TMP)
sys.exit(1 if failures else 0)
