"""界面测试用的审片素材：12 秒无声几何动画《纸月》，两个版本、一段局部短片和分层清单。不用任何外部素材。
用法：python tests/make_media.py <ffmpeg.exe>，结果写进 tests/media。"""
from PIL import Image, ImageDraw
from pathlib import Path
import json,sys,math,subprocess,random
out=Path(__file__).resolve().parent/'media'
out.mkdir(parents=True,exist_ok=True)
ff=sys.argv[1]
W,H=1280,720
rand=random.Random(4096)
dust=[(rand.randrange(W),rand.randrange(H),rand.randrange(1,4)) for i in range(380)]
data=dict(schema=1,fps=60,name='纸月',latest='V2',base='V1',media=[],objects=[],tracks=[],points=[])
def xy(t,v):
    return 76+t*94,390-(64 if v==2 else 132)*math.sin(t*math.pi/4.9)-t*9
for v in (1,2):
    vname='V'+str(v)
    name='PaperMoon_'+vname+'.mp4'
    data['media'].append(dict(path=name,version=vname,full=True,kind='快审'))
    data['objects'].extend([dict(id='moon',label='朱砂月轮',box=[420/W,90/H,440/W,440/H],track='背景',version=vname,start=0,end=12,detail='月轮固定在画面中上方，和纸飞机相交时可切换选层。'),dict(id='plane',label='折纸飞机',track='物件',version=vname,start=0,end=12,box=[0,0,.1,.1],keyboxes=[dict(time=i/10,box=[(xy(i/10,v)[0]-69)/W,(xy(i/10,v)[1]-28)/H,139/W,83/H]) for i in range(121)],detail='每 0.1 秒取一次轨迹框。试着锁定折痕，标记需要调整的飞行位置。')])
    for i,(label,line) in enumerate(zip(['从岸边起飞','穿过红月','越过山脊'],['练习一　按方向键逐帧','练习二　在月前选择纸飞机','练习三　标出落点'])):
        data['tracks'].append(dict(version=vname,start=i*4,end=i*4+4,shot=i+1,label=label,track='镜头'))
        data['tracks'].append(dict(version=vname,start=i*4,end=i*4+4,label=line,track='提示'))
    data['points'].append(dict(version=vname,start=5.6,end=6.6,label='月轮与飞机重叠',track='复核点'))
    proc=subprocess.Popen([ff,'-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1280x720','-r','60','-i','-','-an','-c:v','libx264','-threads','3','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-movflags','faststart',str(out/name)],stdin=subprocess.PIPE)
    sky=Image.new('RGB',(W,H),'#ede4cd')
    g=ImageDraw.Draw(sky)
    g.ellipse([420,90,860,530],'#bf3326')
    for i in range(0,720,5):g.line((0,i,1280,i),fill=('#e7dfc8' if i<90 or i>530 else '#e1d5bb'),width=1)
    for x,y,r in dust:g.rectangle((x,y,x+r,y+1),'#c1ac8d')
    for i in range(720):
        im=sky.copy(); d=ImageDraw.Draw(im); t=i/60
        for j,(color,h,speed) in enumerate([('#a8a293',478,6),('#484849',556,14),('#232429',644,21)]):
            coords=[(x,h-math.sin((x+speed*t+80*j)/100)*64-math.cos((x+speed*t)/30)*18) for x in range(-80,1380,70)]
            d.polygon([(0,720)]+coords+[(1280,720)],color)
        for k in range(5):
            x=(80+291*k+t*(15+k*4))%1580-150;y=184+46*k
            d.line((x,y,x+180,y),fill='#fff4d9',width=2)
        x,y=xy(t,v)
        for k in range(9,0,-1):
            a,b=xy(t-k*.13,v);d.line((a-64,b+10,a-57,b+10),fill='#252328',width=2)
        d.polygon([(x-69,y-15),(x+68,y-28),(x-38,y+28)],'#fff8e2','#27242a',3)
        d.polygon([(x-38,y+28),(x+68,y-28),(x-24,y+54)],'#383638','#17181c',2)
        d.polygon([(x-51,y+12),(x+68,y-28),(x-8,y+49)],'#fff6df','#27242a',3)
        d.line((60,661,1220,661),'#535150',1);d.line((60,661,60+1160*i/719,661),'#e24a32',3)
        proc.stdin.write(im.tobytes())
    proc.stdin.close();assert proc.wait()==0
    if v==2:
        subprocess.run([ff,'-loglevel','error','-y','-ss','3','-i',str(out/name),'-t','4','-an','-c:v','libx264','-threads','3','-crf','18','-pix_fmt','yuv420p',str(out/'Close_V2.mp4')],check=True)
data['media'].append(dict(version='V2',path='Close_V2.mp4',kind='直审',full=False,map=[dict(start=0,end=4,fullStart=3,label='月前选段')]))
(out/'studio.json').write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding='utf-8')
