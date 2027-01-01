"""按授权目录就地编目。只读目录项，不解析或执行模型、设计文件和旧工程。"""
import hashlib, json, os, re, stat, threading, time
from pathlib import Path

TYPES={
    '图片':'png jpg jpeg webp bmp gif avif tif tiff exr heic dds tga hdr jxl',
    '模型':'blend glb gltf fbx obj stl 3ds c4d max ma mb dae ply usd usda usdc usdz abc vrm 3dm 3mf skp ztl zpr lwo lws bvh vox',
    '视频':'mp4 mov mkv m4v webm avi mpg mpeg mxf m2ts mts flv wmv r3d',
    '音频':'wav mp3 m4a flac aac ogg opus aiff aif caf wma mid midi',
    '字体':'otf ttf ttc woff woff2 eot',
    '设计源文件':'psd psb ai eps svg indd afdesign afphoto kra ora clip procreate cdr xd fig xcf',
    '工程与动效':'aep aepx mogrt ffx prproj drp fcpxml veg kdenlive comp nk hip hiplc hipnc toe spro sproj spine',
    '笔刷与材质':'abr tpl pat gbr brush brushset cube look lut 3dl xmp grd ase mtl mat sbs sbsar spsm substance',
    '字幕与文字':'lrc srt ass vtt txt md'
}
FORMATS={ext:k for k,v in TYPES.items() for ext in v.lower().split()}
SKIP={'node_modules','.git','__pycache__','venv','.venv','site-packages','.cache','cache','tmp','temp','cache_hi','.venv-win','__macosx','.svn','bower_components'}
REF=re.compile(r'参考|临摹|拆解|研究|原始参考|^subref$|^references?$|^refs?$',re.I)
PROOF=re.compile(r'核对|核验|验证|检查图|质检|^check|^review|比对图|同帧对照|自检|suspects_|^实帧$',re.I)
DRAFT=re.compile(r'^90_|^06_历史|过程稿|过程图|^frames?$|^renders?|^chunks?|^matte$|^txt$|^depth$|^预渲染|导出|拆帧',re.I)
MAIN=re.compile(r'素材|原画|^assets?|^sprites?|^props?|^bgs?|^贴图|^04_静帧|^插图|^背景',re.I)
SHELF=threading.Lock()
_cache=None
def defaults():
    return dict(rev=0,groups=[],tags={},stars=[])

def meta(s,data=None):
    with s.db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS shelf_meta (id INTEGER PRIMARY KEY, body TEXT NOT NULL)')
        if data is not None:c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT body FROM shelf_meta WHERE id=1').fetchone()
        cfg=json.loads(row[0]) if row else defaults()
        if data is None:return cfg
        s.check(type(data.get('rev')) is int and data['rev']==cfg['rev'],'其他窗口已改动素材分类。请刷新后再试')
        op=data.get('op')
        group=data.get('group')
        groups=cfg['groups']
        ids={g['id'] for g in groups}
        if op=='group':
            label=data['name']
            sources=data['sources']
            s.check(isinstance(label,str) and 1<=len(label.strip())<=32 and not re.search(r'[\x00-\x1f]',label),'请填写 1 至 32 字的风格名')
            label=label.strip()
            s.check(label not in ('全部','全部风格','未分组') and all(g['id']==group or g['name'].casefold()!=label.casefold() for g in groups),'该风格名称已使用')
            s.check(isinstance(sources,list) and len(sources)<=1000 and all(isinstance(k,str) and re.fullmatch('[a-zA-Z0-9_-]{1,72}',k) for k in sources),'来源不正确')
            if group is None:
                s.check(len(ids)<200,'风格已达 200 组')
                import uuid
                group=uuid.uuid4().hex
                groups.append({'id':group})
            s.check(group in {g['id'] for g in groups},'找不到风格')
            next(g for g in groups if g['id']==group).update(name=label,sources=list(dict.fromkeys(sources)))
        elif op=='remove':
            s.check(group in ids,'找不到风格')
            groups[:]=[g for g in groups if g['id']!=group]
            for v in cfg['tags'].values():
                if group in v:v.remove(group)
        else:
            keys=data['keys']
            s.check(isinstance(keys,list) and 0<len(keys)<=1000 and all(isinstance(k,str) and re.fullmatch('[a-f0-9]{24}',k) for k in keys),'请每次选 1 至 1000 件')
            if op=='star':
                fav=set(cfg['stars'])
                if data['value'] is True:fav.update(keys)
                else:fav.difference_update(keys)
                cfg['stars']=sorted(fav)
            elif op=='tag':
                tags=data['tags']
                s.check(tags is None or isinstance(tags,list) and all(isinstance(g,str) and g in ids for g in tags),'风格组已更改')
                for k in keys:
                    if tags is None:cfg['tags'].pop(k,None)
                    else:cfg['tags'][k]=list(dict.fromkeys(tags))
            else:s.check(False,'未知的整理方式')
        cfg['rev']+=1
        c.execute('INSERT OR REPLACE INTO shelf_meta VALUES (1,?)',(s.dumps(cfg),))
        return cfg

def section(name,kind,pathscope,src,nested,important):
    if src in ('personal','shared'):return '素材'
    if src in ('ref','prompts') or pathscope=='参考':return '参考'
    if pathscope=='核验' or PROOF.search(name) or (kind=='图片' and re.search(r'两版同帧|逐帧|^samples?\.|^proof[._]|^verified[._]|^preview[._]|^sheet[._]|^contact[._]|^inspect[._]|^fixedQA[._]',name,re.I)):return '核验'
    if pathscope=='审片':return '审片'
    if kind in ('模型','字体','设计源文件','工程与动效','笔刷与材质'):return '素材'
    if pathscope=='过程':return '过程'
    if kind=='视频' and not important and (not nested or re.search('快审|审片|高清|完整版|成片|母版|压缩|手机|对照|全片',name)):return '审片'
    if kind=='字幕与文字' and not important and not re.search('字幕|台词|文案|脚本|提示词|\\.lrc$|\\.srt$|\\.ass$|\\.vtt$',name,re.I):return '过程'
    if kind=='图片' and re.search('核验|预览拼|检查|回看|对照表|抽帧|对比图|接缝',name):return '核验'
    return '素材'

def walk(s,src,folder,withdrawn,omit,rows,errors):
    root=str(folder)
    if not folder.exists():return
    if folder.resolve()!=folder or not any(folder==r or folder.is_relative_to(r) for r in s.ROOTS):
        errors.append(root)
        return
    denied=[re.compile(r'(?i)(?:^|[\\/_ -]|[^\x00-\x7f])(?:'+re.escape(v)+r'|'+re.escape(v.lstrip('Vv'))+r'(?=_))(?!\d)') for v in withdrawn if v]
    stack=[(root,'',False,False)]
    while stack:
        here,category,important,nested=stack.pop()
        try:
            with os.scandir(here) as children:
                for e in children:
                    name=e.name
                    if name.startswith(('.','~')) or name.casefold() in SKIP:continue
                    try:
                        if e.is_symlink():continue
                        isdir=e.is_dir(follow_symlinks=False)
                        if not isdir:
                            kind=FORMATS.get(os.path.splitext(name)[1][1:].lower())
                            if not kind or not e.is_file(follow_symlinks=False):continue
                        info=e.stat(follow_symlinks=False)
                        if getattr(info,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:continue
                    except OSError:continue
                    if any(rx.search(name) for rx in denied) or e.path.casefold() in omit:continue
                    if isdir:
                        lab=category
                        if REF.search(name):lab='参考'
                        elif lab!='参考':
                            if PROOF.search(name):lab='核验'
                            elif name.startswith('00_当前'):lab='审片'
                            elif not lab and DRAFT.search(name):lab='过程'
                        stack.append((e.path,lab,important or bool(MAIN.search(name)),True))
                        continue
                    if not info.st_size:continue
                    scope=section(name,kind,category,src,nested,important)
                    rel=e.path[len(root)+1:]
                    key=hashlib.sha256((src+'/'+rel.casefold()).encode()).hexdigest()[:24]
                    rank=0 if important and not re.search(r'\\(?:draw|txt)\\',rel,re.I) else 1
                    rows.append([key,src,rel,kind,scope,info.st_size,info.st_mtime_ns//1000000,rank])
        except OSError:errors.append(here)

def shelf(s,refresh):
    global _cache
    with SHELF:
        if not refresh and _cache and time.monotonic()-_cache[0]<90:return _cache[1]
        items=s.scan()['items']
        specs=[(p['id'],p['name'],Path(p['folder']),p['withdrawn'],{m['path'].casefold() for m in p['media'] if m['v'] in p['withdrawn']}) for p in items if not p.get('offline') and not p.get('single')]
        specs.append(('personal','个人素材',s.PERSONAL,[],set()))
        rows=[];errors=[];sources=[]
        for src,name,folder,deny,omit in specs:
            sources.append(dict(id=src,name=name,path=str(folder)))
            try:walk(s,src,folder,deny,omit,rows,errors)
            except OSError:errors.append(str(folder))
        for p in items:
            if not p.get('single') or p.get('offline'):continue
            f=Path(p['entry'])
            if p['media'][0]['v'] in p['withdrawn']:continue
            sources.append(dict(id=p['id'],name=p['name'],path=str(f.parent)))
            rows.append([hashlib.sha256(f'{p["id"]}/{f.name}'.encode()).hexdigest()[:24],p['id'],f.name,'视频','审片',f.stat().st_size,f.stat().st_mtime_ns//1000000,1])
        result=dict(rows=rows,sources=sources,kinds=list(TYPES),time=s.STAMP(),errors=errors[:20])
        _cache=(time.monotonic(),result)
        return result

def route(s,path,qs,data):
    if path=='/api/shelf/meta':return meta(s,data)
    if path=='/api/shelf/items' and data is None:return shelf(s,qs.get('refresh')=='1')
    if path=='/api/shelf/reveal' and data is not None:
        # 按用户单击定位，永远不打开目标文件。仅传入校验过的本机路径。
        folder=data['path']==str(s.PERSONAL)
        p=s.PERSONAL if folder else s.pathcheck(data['path'],set(FORMATS))
        s.check(p.resolve()==p and (not folder or p.is_dir()),'位置已变化，请刷新')
        if not s.TEST:
            import library
            library.explore(s,p,select=not folder)
        return {'path':str(p),'test':s.TEST}
    s.check(False,'没有该接口')
