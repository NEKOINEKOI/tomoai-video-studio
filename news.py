"""Local AI news editor. Files and renders live separately from the V1 drafts."""
import base64, json, mimetypes, os, re, subprocess, sys, uuid, tempfile, hashlib, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import winreg

ROOT = Path(__file__).resolve().parent
DATA = ROOT/'data'
WORK = DATA/'news'
POOL = ThreadPoolExecutor(1)
PREVIEW_POOL = ThreadPoolExecutor(1)
PREVIEW_JOBS = {}
PREVIEW_LOCK = threading.Lock()
JOBS = {}
EXPORT_SETTINGS = DATA/'news-export-settings.json'
import core
DEFAULT_EXPORT_DIR = core.load_config().get('export_dir') or str(Path.home()/'Videos'/'TOMOAI')
EXPORT_SETTINGS_LOCK = threading.Lock()
AUDIO = ROOT/'assets'/'audio'
MEDIA = {'.mp4','.webm','.mov','.mp3','.wav','.m4a','.aac','.png','.jpg','.jpeg','.webp'}
FONTS = {}
for hive, folder in [(winreg.HKEY_LOCAL_MACHINE, Path(os.environ['WINDIR'])/'Fonts'),
                     (winreg.HKEY_CURRENT_USER, Path(os.environ['LOCALAPPDATA'])/'Microsoft/Windows/Fonts')]:
    try:
        key = winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts')
    except FileNotFoundError:
        continue
    with key:
        for i in range(winreg.QueryInfoKey(key)[1]):
            name, file, _ = winreg.EnumValue(key,i)
            if not isinstance(file,str): continue
            path = folder/file
            if path.suffix.lower() in ('.ttf','.otf','.ttc') and path.is_file():
                FONTS[name.split(' (')[0]] = path


def preview_request(key):
    source = media(key)
    if source.suffix.lower() not in ('.mp4', '.mov', '.webm'):
        raise ValueError('该素材不支持生成预览')
    st = source.stat()
    digest = hashlib.sha256((str(source)+'|'+str(st.st_size)+'|'+str(st.st_mtime_ns)+'|v1').encode('utf8')).hexdigest()
    folder = WORK/'_preview_cache'
    target = folder/(digest+'.mp4')
    with PREVIEW_LOCK:
        if target.is_file() and target.stat().st_size:
            return {'state':'ready','file':target.relative_to(ROOT).as_posix()}
        if digest in PREVIEW_JOBS:
            return dict(PREVIEW_JOBS[digest])
        PREVIEW_JOBS[digest] = {'state':'pending'}
        folder.mkdir(parents=True,exist_ok=True)

        def worker():
            temp = folder/(digest+'.'+uuid.uuid4().hex+'.tmp.mp4')
            try:
                flags = getattr(subprocess,'CREATE_NO_WINDOW',0) | getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)
                result = subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(source),'-map','0:v:0','-an',
                    '-vf',"scale=w='min(640,iw)':h='min(640,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                    '-c:v','libx264','-preset','ultrafast','-crf','27','-threads','1','-pix_fmt','yuv420p',
                    '-fps_mode','passthrough','-movflags','+faststart','-y',str(temp)],
                    capture_output=True,timeout=1800,creationflags=flags)
                if result.returncode or not temp.is_file() or not temp.stat().st_size:
                    raise ValueError('预览生成失败')
                current = source.stat()
                if current.st_size != st.st_size or current.st_mtime_ns != st.st_mtime_ns:
                    raise ValueError('素材在生成期间发生变化')
                os.replace(temp,target)
                state={'state':'ready','file':target.relative_to(ROOT).as_posix()}
            except Exception:
                state={'state':'error','error':'流畅预览生成失败，继续使用原视频'}
            finally:
                try:
                    if temp.exists(): temp.unlink()
                except OSError:
                    pass
            with PREVIEW_LOCK:
                PREVIEW_JOBS[digest]=state
        PREVIEW_POOL.submit(worker)
        return {'state':'pending'}

def media(key):
    p = (ROOT/key).resolve()
    if p.suffix.lower() not in MEDIA or not p.is_file() or not any(
        p.is_relative_to(base.resolve()) for base in [ROOT/'assets',WORK,DATA/'voice',DATA/'xvideo']):
        raise ValueError('素材不存在或不在当前工作台')
    return p

def serve(h,p):
    size = p.stat().st_size
    a,b = 0,size-1
    m = re.fullmatch(r'bytes=(\d+)-(\d*)', h.headers.get('Range',''))
    if m:
        a = int(m[1])
        b = min(b,int(m[2] or b))
        if a>b:
            return h.send_error(416)
    h.send_response(206 if m else 200)
    h.send_header('Content-Type',mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
    h.send_header('Accept-Ranges','bytes')
    if m:
        h.send_header('Content-Range',f'bytes {a}-{b}/{size}')
    h.send_header('Content-Length',str(b-a+1))
    h.end_headers()
    with p.open('rb') as f:
        f.seek(a)
        while a<=b:
            buf=f.read(min(262144,b-a+1))
            if not buf: break
            h.wfile.write(buf)
            a+=len(buf)

def export_directory():
    with EXPORT_SETTINGS_LOCK:
        if not EXPORT_SETTINGS.exists():
            return DEFAULT_EXPORT_DIR
        try:
            data=json.loads(EXPORT_SETTINGS.read_text(encoding='utf8'))
            directory=data.get('directory')
            return directory if isinstance(directory,str) and directory else DEFAULT_EXPORT_DIR
        except (OSError,ValueError,AttributeError):
            raise ValueError('导出目录设置无法读取，请在导出设置中重新选择')


def save_export_directory(raw):
    if not isinstance(raw,str) or not raw.strip():
        raise ValueError('请选择导出文件夹')
    directory=Path(raw.strip())
    if not directory.is_absolute() or not directory.is_dir():
        raise ValueError('请选择存在的文件夹')
    with EXPORT_SETTINGS_LOCK:
        EXPORT_SETTINGS.parent.mkdir(parents=True,exist_ok=True)
        tmp=EXPORT_SETTINGS.parent/('news-export-settings.'+uuid.uuid4().hex+'.tmp')
        try:
            tmp.write_text(json.dumps({'directory':str(directory)},ensure_ascii=False,indent=2),encoding='utf8')
            os.replace(tmp,EXPORT_SETTINGS)
        finally:
            if tmp.exists(): tmp.unlink()
    return str(directory)


def choose_export_directory(initial):
    code=('import sys,tkinter as tk;from tkinter import filedialog;'
          'r=tk.Tk();r.withdraw();r.attributes("-topmost",True);'
          'p=filedialog.askdirectory(title="选择默认导出文件夹",initialdir=sys.argv[1],mustexist=True,parent=r);'
          'r.destroy();print(p)')
    py=os.path.join(os.path.dirname(sys.executable),'python.exe')
    if not os.path.isfile(py): py=sys.executable
    result=subprocess.run([py,'-c',code,initial if os.path.isdir(initial) else ''],
                          capture_output=True,text=True,encoding='utf8',errors='replace',
                          env=dict(os.environ,PYTHONIOENCODING='utf8'),timeout=600,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode:
        raise ValueError('无法打开文件夹选择窗口')
    return result.stdout.strip()


def choose_output(title, directory):
    """Windows Save As owns the path and overwrite confirmation, never the HTTP client."""
    import ctypes as ct
    from ctypes import wintypes as w
    class OpenFileName(ct.Structure):
        _fields_ = [
            ('size',w.DWORD),('owner',w.HWND),('instance',w.HINSTANCE),
            ('filters',w.LPCWSTR),('custom',w.LPWSTR),('customSize',w.DWORD),
            ('index',w.DWORD),('file',w.LPWSTR),('capacity',w.DWORD),
            ('shortName',w.LPWSTR),('shortSize',w.DWORD),('directory',w.LPCWSTR),
            ('title',w.LPCWSTR),('flags',w.DWORD),('offset',w.WORD),('extOffset',w.WORD),
            ('ext',w.LPCWSTR),('data',w.LPARAM),('hook',ct.c_void_p),
            ('template',w.LPCWSTR),('reserved',ct.c_void_p),('reservedSize',w.DWORD),
            ('extraFlags',w.DWORD)]
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_',str(title))[:100].strip(' .') or '未命名成片'
    if not os.path.isdir(directory):
        if directory==DEFAULT_EXPORT_DIR:
            os.makedirs(directory,exist_ok=True)
        else:
            raise ValueError('默认导出文件夹不存在，请在导出设置中重新选择')
    buf=ct.create_unicode_buffer(str(Path(directory)/(name+'.mp4')),32768)
    dlg=OpenFileName()
    dlg.size=ct.sizeof(dlg)
    dlg.filters='MP4 视频 (*.mp4)\0*.mp4\0\0'
    dlg.index=1
    dlg.file=ct.cast(buf,w.LPWSTR)
    dlg.capacity=len(buf)
    dlg.directory=directory
    dlg.title='TOMOAI 自动化剪辑工作台 · 另存为'
    dlg.ext='mp4'
    # Explorer, path must exist, no directory changes, confirm overwrite.
    dlg.flags=0x80000|0x800|0x8|0x2
    dialog=ct.windll.comdlg32
    if not dialog.GetSaveFileNameW(ct.byref(dlg)):
        code=dialog.CommDlgExtendedError()
        if code: raise OSError(f'无法打开保存窗口（{code}）')
        return None
    target=Path(buf.value)
    if target.suffix.lower()!='.mp4':
        raise ValueError('请将文件保存为 .mp4 格式')
    return target

def audio_peaks(key):
    """Fallback for large files and codecs the browser cannot decode."""
    from array import array
    args=['ffmpeg','-nostdin','-v','error','-i',str(media(key)),'-map','0:a:0',
          '-t','7200','-ac','2','-ar','8000','-f','s16le','-']
    peaks=[]
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        while chunk:=proc.stdout.read(320*500):
            samples=array('h',chunk)
            for i in range(0,len(samples),160):
                window=samples[i:i+160]
                peaks.append(max(max(window),-min(window)))
    if proc.returncode: raise ValueError('无法读取素材原声波形')
    return peaks

def route(h, path, q, post=False):
    def arg(k): return q.get(k,[''])[0]
    if post and h.headers.get('Origin') and h.headers['Origin']!='http://'+h.headers.get('Host',''):
        return h.send_error(403)
    try:
        if path=='/news': return serve(h, ROOT/'news.html')
        if path=='/news/file': return serve(h,media(arg('file')))
        if path=='/news/font': return serve(h,FONTS[arg('name')])
        if path=='/news/job': return h._send(JOBS.get(arg('key'),{'state':'断开，请检查导出目录'}))
        did=arg('id')
        if not re.fullmatch(r'[\w-]+',did) or not (DATA/'drafts'/(did+'.json')).is_file():
            raise ValueError('请先保存本期草稿')
        folder=WORK/did
        folder.mkdir(exist_ok=True,parents=True)
        plan=folder/'edit.json'
        if not post:
            if path=='/news/peaks':
                return h._send({'peaks':audio_peaks(arg('file'))})
            if path=='/news/export-settings':
                return h._send({'directory':export_directory()})
            return h._send(dict(plan=json.loads(plan.read_text('utf8')) if plan.exists() else None,
                                audioClipExport=True,musicActivity=True,voiceEditExport=True,freeTimelineExport=True,layeredExport=True,fonts=sorted(FONTS),music='',pop=''))
        if path=='/news/upload':
            ext=Path(arg('name')).suffix.lower()
            if ext not in MEDIA: raise ValueError('暂不支持该格式')
            left=int(h.headers['Content-Length'])
            tmp=folder/(uuid.uuid4().hex+ext)
            import hashlib
            digest=hashlib.sha256()
            with tmp.open('xb') as out:
                while left:
                    part=h.rfile.read(min(1048576,left))
                    if not part: raise ValueError('上传中断')
                    digest.update(part)
                    out.write(part)
                    left-=len(part)
            dest=folder/(digest.hexdigest()+ext)
            if dest.exists(): tmp.unlink()
            else: tmp.rename(dest)
            return h._send(dict(file=dest.relative_to(ROOT).as_posix()))
        body=h._body()
        if path=='/news/export-settings':
            return h._send({'directory':save_export_directory(body.get('directory'))})
        if path=='/news/export-folder':
            chosen=choose_export_directory(body.get('directory') or export_directory())
            return h._send({'directory':chosen,'cancelled':not bool(chosen)})
        if path=='/news/preview':
            return h._send(preview_request(body.get('file') or ''))
        if path=='/news/chapters':
            if h.headers.get('Content-Type','').split(';')[0]!='application/json':
                return h.send_error(415)
            from chapters import suggest, fallback_shots
            lines=body.get('lines'); mode=body.get('mode','chapters')
            try:
                return h._send({'chapters':suggest(lines,mode),'source':'model'})
            except (ValueError, OSError) as e:
                if mode!='shots' or not isinstance(lines,list) or not lines or not all(isinstance(x,str) for x in lines):
                    raise
                return h._send({'chapters':fallback_shots(lines),'source':'rules','warning':str(e)})
        if path=='/news/save':
            tmp=folder/(uuid.uuid4().hex+'.tmp')
            tmp.write_text(json.dumps(body,ensure_ascii=False),'utf8')
            tmp.replace(plan)
            return h._send(dict(ok=True))
        if path=='/news/export':
            if h.headers.get('Origin') not in ('http://127.0.0.1:'+str(h.server.server_port),'http://localhost:'+str(h.server.server_port)):
                return h.send_error(403)
            target=choose_output(body.get('title') or '未命名成片',export_directory())
            if target is None:
                return h._send(dict(cancelled=True))
            key=uuid.uuid4().hex[:12]
            JOBS[key]=dict(state='排队中')
            POOL.submit(render,body,target,key)
            return h._send(dict(key=key))
        return h.send_error(404)
    except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
        return
    except Exception as e:
        return h._send({'error':str(e)},400)

def render(b,out,key):
    try:
        JOBS[key]={'state':'合成中'}
        # Render on the destination volume. Leave any previous file intact on failure.
        with tempfile.TemporaryDirectory(dir=out.parent,prefix='.tomoai-') as temp:
            encode(b,Path(temp))
            (Path(temp)/'out.mp4').replace(out)
        JOBS[key]=dict(state='完成',path=str(out))
    except Exception as e:
        JOBS[key]=dict(state='失败',error=str(e)[-800:])

def encode(b,tmp):
    def png(name,raw):
        data=base64.b64decode(raw.split(',',1)[1],validate=True)
        if not data.startswith(b'\x89PNG'): raise ValueError('预览画面格式错误')
        (tmp/name).write_bytes(data)
    t=float(b['duration'])
    if not 0<t<=7200: raise ValueError('请检查配音时长')
    png('base.png',b['base'])
    frames=['ffconcat version 1.0']
    for i,frame in enumerate(b['tops']):
        png(f'{i}.png',frame['image'])
        frames.extend([f'file {i}.png','option framerate 30',f"duration {float(frame['duration']):.7f}"])
    frames.extend([f'file {i}.png','option framerate 30'])
    (tmp/'layers.txt').write_text('\n'.join(frames)+'\n','ascii')
    args=['ffmpeg','-nostdin','-v','error','-filter_complex_threads','3','-loop','1','-framerate','30','-i','base.png',
          '-f','concat','-safe','0','-i','layers.txt']
    if b.get('voice'):
        args+=['-i',str(media(b['voice']))]
    else:
        args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
    def duck(key):
        intervals=[]
        for c in b['clips']:
            if c.get('volume') and c.get(key,key=='quietMusic'):
                start=float(c['start'])
                end=min(t,start+float(c['length']))
                spans=c.get('musicRanges',[]) if key=='quietMusic' else [(start,end)]
                for a,z in spans:
                    a,z=max(start,float(a)),min(end,float(z))
                    if z>a: intervals.append(f"gte(t,{a:.6f})*lt(t,{z:.6f})")
        return ",volume=0:enable='"+"+".join(intervals)+"'" if intervals else ''

    graph=['[0:v]format=yuv420p[v0]']
    parts=(b.get('voiceParts') or []) if b.get('voice') else []
    voice='[2:a]aresample=48000'
    if parts:
        # All offsets reference the same original recording. Insert only the gaps
        # between adjacent edits, then mix the assembled narration as one track.
        labels=''.join(f'[src{i}]' for i in range(len(parts)))
        graph.append(f'{voice},asplit={len(parts)}{labels}')
        cursor=0
        for i,part in enumerate(parts):
            start,offset,length=(round(float(part[k])*48000) for k in ('start','offset','length'))
            if start<cursor-1 or offset<0 or length<=0 or start+length>round(t*48000)+1:
                raise ValueError('配音片段重叠或时间范围无效')
            gap=max(0,start-cursor)
            mute='volume=0,' if part.get('muted') else ''
            graph.append(f'[src{i}]{mute}atrim=start_sample={offset}:end_sample={offset+length},'
                         f'asetpts=PTS-STARTPTS,apad=whole_len={length},adelay={gap}S:all=1[part{i}]')
            cursor=start+length
        inputs=''.join(f'[part{i}]' for i in range(len(parts)))
        voice=f'{inputs}concat=n={len(parts)}:v=0:a=1'
    graph.append(f"{voice},apad,atrim=duration={t}{duck('quietVoice')}[speech]")
    mix=['[speech]']
    idx=3
    for sound in b['sounds']:
        gain=max(0,min(2,float(sound['gain'])))
        if not gain: continue
        if sound.get('loop'): args+=['-stream_loop','-1']
        args+=['-i',str(media(sound['file']))]
        delay=max(0,round(float(sound.get('start',0))*48000))
        trim=''
        ducking=duck('quietMusic')
        if sound.get('clip'):
            offset=max(0,round(float(sound['offset'])*48000))
            length=max(1,round(float(sound['length'])*48000))
            trim=f'atrim=start_sample={offset}:end_sample={offset+length},asetpts=PTS-STARTPTS,'
            ducking=''
        graph.append(f"[{idx}:a]aresample=48000,{trim}volume={gain},adelay={delay}S:all=1,atrim=duration={t}{ducking}[a{idx}]")
        mix.append(f'[a{idx}]')
        idx+=1
    prev='v0'
    for clip in b['clips']:
        a=max(0,float(clip['start']))
        length=min(t-a,float(clip['length']))
        if length<=0: continue
        speed=max(.25,min(4,float(clip['speed'])))
        offset=max(0,float(clip['offset']))
        source=media(clip['file'])
        photo=source.suffix.lower() in ('.png','.jpg','.jpeg','.webp')
        if photo:
            args+=['-loop','1','-framerate','30','-t',str(length),'-i',str(source)]
            speed=1
        else:
            args+=['-threads','2','-ss',str(offset),'-t',str(length*speed),'-i',str(source)]
        volume=min(2,float(clip.get('volume',0))/100)
        if volume>0 and not photo:
            probe=subprocess.run(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=index','-of','csv=p=0',str(source)],
                                 capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
            if not probe.stdout.strip():
                raise ValueError('已开启原声的片段没有音轨，请先关闭该片段原声')
            tempo=f'atempo={speed**.5},atempo={speed**.5}'
            audio=f'[{idx}:a:0]asetpts=PTS-STARTPTS,aresample=48000,{tempo},volume={volume}'
            for key,mode in [('fadeIn','in'),('fadeOut','out')]:
                duration=float(clip.get(key,0))
                if duration>0:
                    start=0 if mode=='in' else max(0,float(clip['length'])-duration)
                    audio+=f',afade=t={mode}:st={start}:d={duration}'
            graph.append(audio+f',atrim=duration={length},adelay={round(a*1000)}:all=1[a{idx}]')
            mix.append(f'[a{idx}]')

        # Interpolate the same two rectangles as the preview, inside a transparent window.
        progress=f"(t/{float(clip['length'])})"
        if not clip.get('linear'):
            progress=f'({progress}*{progress}*(3-2*{progress}))'
        def expr(key):
            first=float(clip[key])
            last=float(clip.get('to',clip)[key])
            if key in ('w','h') and not (0<first<=32768 and 0<last<=32768):
                raise ValueError('素材缩放超出范围')
            return str(first) if first==last else f'({first}+({last-first})*{progress})'
        w,h,x,y=map(expr,'whxy')
        graph.append(f'[{idx}:v]setpts=(PTS-STARTPTS)/{speed},fps=30,format=rgba,scale=w={w}:h={h}:eval=frame,setsar=1[c{idx}]')
        graph.append(f'color=black@0:s=1080x608:r=30:d={length},format=rgba[mask{idx}]')
        graph.append(f'[mask{idx}][c{idx}]overlay=x=-{x}:y=-{y}:format=rgb,setpts=PTS+{a}/TB[area{idx}]')
        graph.append(f"[{prev}][area{idx}]overlay=0:656:enable='gte(t,{a})*lt(t,{a+length})'[v{idx}]")
        prev=f'v{idx}'
        idx+=1
    graph.append(''.join(mix)+f'amix=inputs={len(mix)}:duration=first:normalize=0,alimiter=limit=0.97:latency=1[a]')
    graph.append(f'[{prev}][1:v]overlay=0:0:repeatlast=1[v]')
    args+=['-filter_complex',';'.join(graph),'-map','[v]','-map','[a]','-t',str(t),'-r','30','-c:v','libx264',
           '-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart','out.mp4']
    r=subprocess.run(args,cwd=tmp,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode: raise RuntimeError(r.stderr.decode('utf8','replace'))


