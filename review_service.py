"""Private host-side review service. Run one instance, outside Stash."""
import base64
import hashlib
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

DEFAULT = dict(days=7, auto=False, gain=20, target=0.99, since=0)


def require(ok, code='changed'):
    if not ok:
        raise ValueError(code)


def save(path, data):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
        json.dump(data, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def signature(path):
    p = Path(path)
    require(not p.is_symlink() and p.is_file())
    s = p.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def link_copy(src, dst, report=None):
    size = src.stat().st_size
    if report:
        report(0, size)
    require(not os.path.lexists(dst), 'collision')
    try:
        os.link(src, dst)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        require(shutil.disk_usage(dst.parent).free > src.stat().st_size + 2**31, 'space')
        with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
            stage = Path(tmp.name)
        try:
            last = time.monotonic()
            with src.open('rb') as reader, stage.open('wb') as writer:
                while chunk := reader.read(4 << 20):
                    writer.write(chunk)
                    if report and time.monotonic() - last >= .5:
                        report(writer.tell(), size)
                        last = time.monotonic()
                writer.flush()
                os.fsync(writer.fileno())
            shutil.copystat(src, stage)
            require(stage.stat().st_size == src.stat().st_size)
            os.link(stage, dst)
        finally:
            stage.unlink(missing_ok=True)


class MediaMismatch(ValueError):
    def __init__(self, reason, **info):
        super().__init__('tracks')
        self.detail = dict(reason=reason, **info)


def copy_digest(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk:=f.read(4 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def cover_digest(path,stream):
    # Matroska may store a JPEG cover without the MP4 attached_pic flag.
    raw=subprocess.check_output(['ffprobe','-v','error','-select_streams',str(stream['index']),
        '-show_packets','-show_data_hash','sha256','-show_entries','packet=data_hash',
        '-of','csv=p=0',str(path)], timeout=180, stderr=subprocess.DEVNULL)
    if not re.fullmatch(rb'SHA256:[a-f0-9]{64}',raw.strip()):
        raise MediaMismatch('videoCount',count=2,codecs=['video','mjpeg'])
    return raw.strip()


def compare_media(src, dst):
    probes=[]
    for role, path in [('source',src),('copy',dst)]:
        try:
            probes.append(probe(path))
        except MediaMismatch as exc:
            exc.detail['role']=role
            raise
    a,b=probes
    if b[1]!='hevc':
        raise MediaMismatch('codec', codec=b[1])
    if a[2][:2]!=b[2][:2]:
        raise MediaMismatch('dimensions', original=a[2][:2], encoded=b[2][:2])
    if a[2][2]!=b[2][2]:
        raise MediaMismatch('streams', original=a[2][2], encoded=b[2][2])
    if a[3]!=b[3]:
        raise MediaMismatch('cover')
    if not abs(a[0]-b[0])<0.5:
        raise MediaMismatch('duration', original=a[0], encoded=b[0])


def probe(path):
    raw = subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format',
                                   '-of','json',str(path)], timeout=90, stderr=subprocess.DEVNULL)
    obj = json.loads(raw)
    videos = [x for x in obj['streams'] if x['codec_type']=='video' and not x['disposition']['attached_pic']]
    covers=[]
    if any(v.get('codec_name')!='mjpeg' for v in videos):
        for stream in obj['streams']:
            if stream.get('codec_name')=='mjpeg' and stream.get('codec_type')=='video':
                covers.append(cover_digest(path,stream))
                if stream in videos:
                    videos.remove(stream)
    if len(videos)!=1:
        raise MediaMismatch('videoCount',count=len(videos),codecs=[v.get('codec_name','?') for v in videos])
    v = videos[0]
    other = sorted((x['codec_type'],x.get('codec_name')) for x in obj['streams'] if x is not v)
    return float(obj['format']['duration']), v['codec_name'], (v['width'],v['height'],other), sorted(covers)


class Review:
    def __init__(self, cfg):
        self.cfg = cfg
        self.media = Path(cfg['media']).resolve()
        self.stash = Path(cfg['stash'])
        self.state = Path(cfg['state'])
        self.trash = Path(cfg['trash'])
        self.bus = Path(cfg['local'])/'review'
        for directory in (self.state,self.trash,self.bus):
            directory.mkdir(mode=0o700,exist_ok=True)
            require(not directory.is_symlink())
        self.db = self.state/'records.json'
        self.data = json.loads(self.db.read_bytes()) if self.db.exists() else dict(settings=DEFAULT.copy(),items={})
        self.items = self.data['items']
        self.settings = self.data['settings']
        self.live = None
        if 'history' not in self.data:
            self.data['history'] = []
            for row in self.items.values():
                if row['state'] in ('trash','expired') or row.get('restored'):
                    state = row['state'] if row['state'] in ('trash','expired') else 'restored'
                    self.event(row, state, legacy=True)
            save(self.db,self.data)
        self.key = ''
        if cfg.get('config'):
            import yaml
            self.key = yaml.safe_load(Path(cfg['config']).read_text())['api_key']

    def event(self,row,state,legacy=False):
        history=self.data['history']
        if not legacy and state!='trash':
            for entry in reversed(history):
                if entry['id']==row['id'] and entry['state']=='trash':
                    entry.update(state=state,closed=int(time.time()))
                    return
            return
        history.append(dict(id=row['id'],scene=row['scene'],title=row.get('title',''),
                            old=row['original'][2],size=row['encoded'][2],ssim=row['ssim'],
                            expires=row.get('expires'),state=state,
                            at=None if legacy else int(time.time())))

    def stage(self,phase,done=None,total=None,job=None):
        if not self.live:
            return
        now=time.time()
        if phase!=self.live.get('phase'):
            self.live.update(phase=phase,stepStart=now)
        elapsed=max(.001,now-self.live['stepStart'])
        rate=done/elapsed if done and elapsed>=1 else None
        self.live.update(at=now,done=done,total=total,job=job,rate=rate,
                         eta=round((total-done)/rate) if rate else None)
        save(self.bus/'progress.json',self.live)

    def transfer(self,phase,src,dst):
        link_copy(src,dst,lambda done,total:self.stage(phase,done,total))

    def gql(self, query, **variables):
        headers = {'Content-Type':'application/json'}
        if self.key:
            headers['ApiKey'] = self.key
        req = urllib.request.Request(self.cfg['url'],json.dumps(dict(query=query,variables=variables)).encode(),headers)
        with urllib.request.urlopen(req,timeout=40) as res:
            obj = json.load(res)
        if obj.get('errors'):
            if obj['errors'][0]['message']=='file not found':
                return None
            raise ValueError('stash')
        return next(iter(obj['data'].values()))

    def scene(self, sid):
        return self.gql('query($id:ID!){findScene(id:$id){id title tags{id} performers{id} scene_markers{id} files{id path size}}}',id=sid)

    def path(self, f):
        src = self.media/Path(f['path']).relative_to(self.stash)
        require(src.resolve()==src and src.is_relative_to(self.media))
        return src

    def record(self, key, token, folder, x, match):
        sid,fid = match.groups()
        require(sid==str(x['scene']))
        scene = self.scene(sid)
        require(scene and len(scene['files'])==1 and scene['files'][0]['id']==fid)
        f = scene['files'][0]
        src = self.path(f)
        dst = folder/x['file']
        orig, copy = signature(src),signature(dst)
        require(orig[2]==int(f['size']) and copy[2]==int(x['size']) and orig[3]<=copy[3])
        require(orig[:2]!=copy[:2] and copy[2]>0)
        return dict(id=key,scene=sid,fid=fid,title=scene['title'] or src.name,source=str(src),
                    copy=str(dst),original=orig,encoded=copy,
                    localDigest=copy_digest(dst) if dst.parent.parent==Path(self.cfg['local']) else None,ssim=float(x['ssim']),
                    gain=100*(1-copy[2]/orig[2]),state='pending',token=token)

    def discover(self):
        for root in set([self.cfg['local'],*self.cfg.get('external',[])]):
            for folder in Path(root).glob('?'*32):
                if not re.fullmatch('[a-f0-9]{32}',folder.name) or folder.is_symlink():
                    continue
                try:
                    report=json.loads((folder/'status.json').read_bytes())
                    if report['mode']!='full':
                        continue
                    for x in report['results']:
                        m=re.fullmatch(r'([0-9]+)-([0-9]+)-crf[0-9]+-full\.mkv',x.get('file',''))
                        if not m:
                            continue
                        k=folder.name+'-'+m[1]
                        if k in self.items:
                            continue
                        try:
                            row=self.record(k,folder.name,folder,x,m)
                            self.items[k]=row
                            save(self.db,self.data)
                        except Exception as exc:
                            print('Cannot register',k,type(exc).__name__,flush=True)
                except (OSError,ValueError,KeyError):
                    continue

    def original(self,row):
        scene=self.scene(row['scene'])
        f,=scene['files']
        src=self.path(f)
        dst=Path(row['copy'])
        require(f['id']==row['fid'] and str(src)==row['source'] and signature(src)==row['original'])
        observed=signature(dst)
        if observed!=row['encoded']:
            # Device numbers can change across boots. Never trust inode and timestamps alone.
            require(observed[1:]==row['encoded'][1:] and row.get('localDigest')
                    and dst.parent.parent==Path(self.cfg['local'])
                    and copy_digest(dst)==row['localDigest'] and signature(dst)==observed)
            row['encoded']=observed
            save(self.db,self.data)
        return src,dst

    def preview(self,row,offset):
        src,dst=self.original(row)
        dur=probe(src)[0]
        pos=max(0,min(dur-8,dur*offset/100-4))
        args=['ffmpeg','-nostdin','-v','error','-threads','2','-ss',str(pos),'-i',str(src),
              '-threads','2','-ss',str(pos),'-i',str(dst)]
        filters='fps=20,scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS-STARTPTS'
        args+=['-filter_complex',f'[0:v:0]{filters}[a];[1:v:0]{filters}[b];[a][b]hstack=shortest=1[v]',
               '-map','[v]','-t','8','-an','-c:v','libx264','-threads','2','-pix_fmt','yuv420p',
               '-preset','veryfast','-crf','16','-movflags','frag_keyframe+empty_moov','-f','mp4','-']
        data=subprocess.check_output(args,timeout=120,stderr=subprocess.DEVNULL)
        require(len(data)>1024,'preview')
        return base64.b64encode(data).decode()

    def file(self,path):
        return self.gql('query($p:String!){findFile(path:$p){id ... on VideoFile{scenes{id}}}}',
                        p=str(self.stash/path.relative_to(self.media)))

    def attach(self,sid,path):
        name=str(self.stash/path.relative_to(self.media))
        newest=self.gql('{findScenes(filter:{per_page:1,sort:"id",direction:DESC}){scenes{id}}}')['scenes'][0]['id']
        self.stage('scan')
        job=self.gql('mutation($p:String!){metadataScan(input:{paths:[$p],scanGenerateCovers:false,scanGeneratePreviews:false,scanGenerateSprites:false})}',p=name)
        for _ in range(300):
            time.sleep(1)
            self.stage('scan',job=job)
            state=self.gql('query($id:ID!){findJob(input:{id:$id}){status}}',id=job)
            if state and state['status']=='FINISHED':
                break
            require(not state or state['status'] not in ['FAILED','CANCELLED'],'scan')
        else:
            raise ValueError('scan')
        self.stage('attach')
        entry=self.file(path)
        require(entry is not None,'scan')
        fid=entry['id']
        if entry['scenes']:
            owner,=entry['scenes']
            require(int(owner['id'])>int(newest) and owner['id']!=sid,'collision')
            tmp=self.scene(owner['id'])
            require(len(tmp['files'])==1 and tmp['files'][0]['id']==fid and not any(tmp[k] for k in ('tags','performers','scene_markers')),'collision')
            require(self.gql('mutation($id:ID!){sceneDestroy(input:{id:$id,delete_file:false,delete_generated:false,destroy_file_entry:false})}',id=owner['id']),'stash')
        require(self.gql('mutation($id:ID!,$f:ID!){sceneAssignFile(input:{scene_id:$id,file_id:$f})}',id=sid,f=fid),'stash')
        self.stage('primary')
        self.gql('mutation($id:ID!,$f:ID!){sceneUpdate(input:{id:$id,primary_file_id:$f}){id}}',id=sid,f=fid)
        return fid
    def switch(self,row,restore=False):
        self.live=dict(scene=row['scene'],id=row['id'],start=time.time(),restore=restore)
        try:
            self.stage('check')
            self._switch(row,restore)
        finally:
            self.live=None
            self.publish()
            (self.bus/'progress.json').unlink(missing_ok=True)

    def _switch(self,row,restore):
        sid=row['scene']
        src=Path(row['source'])
        copy=Path(row['copy'])
        binfile=self.trash/(row['id']+src.suffix)
        newpath=src.with_name(src.stem+'.reencode-'+row['token'][:8]+'.mkv')
        require(not self.gql('{jobQueue{id}}'),'busy')
        if restore:
            require(self.active(row) and signature(binfile)==row['binSig'])
            old,new,incoming,oldid=newpath,src,binfile,row['activeId']
        else:
            self.original(row)
            compare_media(src,copy)
            require(not os.path.lexists(binfile),'collision')
            old,new,incoming,oldid=src,newpath,copy,row['fid']
        require(not os.path.lexists(new) and self.file(new) is None,'collision')
        require(self.file(old)==dict(id=oldid,scenes=[dict(id=sid)]))
        before=self.scene(sid)
        oldsig=signature(old)
        row['state']='recover'
        save(self.db,self.data)
        if not restore:
            self.transfer('backup',src,binfile)
            row['binSig']=signature(binfile)
        self.transfer('install',incoming,new)
        newsig=signature(new)
        save(self.db,self.data)
        newId=self.attach(sid,new)
        self.stage('verify')
        after=self.scene(sid)
        require(after['files'][0]['id']==newId and len(after['files'])==2)
        require(all(before[k]==after[k] for k in ('title','tags','performers','scene_markers')))
        require(signature(new)==newsig and signature(old)==oldsig)
        if restore:
            require(not copy.exists(),'collision')
            self.transfer('return',old,copy)
            row['encoded']=signature(copy)
        self.stage('finish')
        require(self.gql('mutation($id:ID!){destroyFiles(ids:[$id])}',id=oldid),'stash')
        require([f['id'] for f in self.scene(sid)['files']]==[newId])
        require(signature(old)==oldsig and signature(new)==newsig)
        if restore:
            require(signature(copy)==row['encoded'] and signature(binfile)==row['binSig'])
            old.unlink()
            binfile.unlink()
            row.update(state='pending',original=newsig,fid=newId,restored=True)
        else:
            require(signature(binfile)==row['binSig'] and signature(copy)==row['encoded'])
            old.unlink()
            copy.unlink()
            row.update(state='trash',activeId=newId,active=str(new),activeSig=newsig,
                       expires=int(time.time())+86400*self.settings['days'])
        self.event(row,'restored' if restore else 'trash')
        save(self.db,self.data)

    def active(self,row):
        f,=self.scene(row['scene'])['files']
        return f['id']==row['activeId'] and str(self.path(f))==row['active'] and signature(self.path(f))==row['activeSig']

    def trash_token(self):
        rows=sorted((r['id'],r['expires'],r['binSig'],r['activeSig'])
                    for r in self.items.values() if r['state']=='trash')
        return hashlib.sha256(json.dumps(rows).encode()).hexdigest() if rows else None

    def purge(self,row,manual=False):
        p=self.trash/(row['id']+Path(row['source']).suffix)
        require(p.parent==self.trash and not p.is_symlink() and row['state']=='trash')
        require(self.active(row) and signature(p)==row['binSig'])
        if manual:
            compare_media(p,Path(row['active']))
            require(self.active(row))
        else:
            require(probe(Path(row['active']))[1]=='hevc','tracks')
        require(not os.path.lexists(row['source']) and signature(p)==row['binSig'])
        p.unlink()
        row.update(state='expired')
        self.event(row,'expired')
        save(self.db,self.data)

    def process(self,req):
        action=req['op']
        if action=='empty':
            require(req.get('confirm')=='EMPTY' and req.get('snapshot')
                    and req['snapshot']==self.trash_token(),'state')
            require(not self.gql('{jobQueue{id}}'),'busy')
            purged=0
            kept=[]
            for row in self.items.values():
                if row['state']!='trash':
                    continue
                try:
                    self.purge(row,manual=True)
                    purged+=1
                except Exception:
                    if row['state']!='trash':
                        raise
                    kept.append(row['scene'])
            return dict(purged=purged,kept=kept)
        if action=='settings':
            days=int(req['days'])
            target=float(req['target'])
            gain=float(req['gain'])
            require(1<=days<=365 and .90<=target<=1 and 0<=gain<=99,'settings')
            auto=req['auto']=='on'
            self.data["excluded"]=[d.name for base in [self.cfg['local'],*self.cfg.get('external',[])]
                                   for d in Path(base).glob('?'*32) if d.is_dir()]
            self.settings.update(days=days,auto=auto,target=target,gain=gain,since=time.time_ns())
            save(self.db,self.data)
            return {}
        row=self.items[req['id']]
        require(row['state']==('trash' if action=='restore' else 'pending'),'state')
        if action=='preview':
            offset=int(req['offset'])
            require(offset in (10,50,90))
            return dict(clip=self.preview(row,offset))
        if action=='reject':
            src,dst=self.original(row)
            require(signature(src)[:2]!=signature(dst)[:2])
            dst.unlink()
            row.update(state='rejected')
        elif action in ('accept','restore'):
            self.switch(row,action=='restore')
        else:
            raise ValueError('action')
        save(self.db,self.data)
        return {}

    def periodic(self):
        for row in list(self.items.values()):
            try:
                if row['state']=='trash' and time.time()>=row['expires']:
                    self.purge(row)
                cfg=self.settings
                if (row['state']=='pending' and cfg['auto'] is True and row['encoded'][3]>cfg['since']
                        and row['token'] not in self.data.get('excluded',[]) and not row.get('restored') and not row.get('error')
                        and row['ssim']>=cfg['target'] and row['gain']>=cfg['gain']):
                    self.switch(row)
            except Exception as e:
                if str(e)!='busy':
                    row['error']=str(e) if str(e) in ('tracks','collision','changed') else 'blocked'
                    save(self.db,self.data)

    def publish(self):
        keys=['id','scene','title','ssim','gain','state','expires','error','restored']
        items=[dict({k:r[k] for k in keys if k in r},size=r['encoded'][2],old=r['original'][2])
               for r in self.items.values() if r['state'] in ('pending','trash','recover')]
        save(self.bus/'view.json',dict(at=int(time.time()),items=items,trashToken=self.trash_token(),settings=self.settings,history=self.data['history']))

    def loop(self):
        with (self.state/'lock').open('w') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            (self.bus/'progress.json').unlink(missing_ok=True)
            next_scan=0
            while True:
                if time.monotonic()>=next_scan:
                    self.discover()
                    self.publish()
                    self.periodic()
                    self.publish()
                    next_scan=time.monotonic()+15
                for path in sorted(self.bus.glob('*.request'),key=lambda p:p.name):
                    if not re.fullmatch('[a-f0-9]{32}',path.stem) or path.is_symlink():
                        continue
                    processing=path.with_suffix('.working')
                    path.rename(processing)
                    try:
                        require(processing.stat().st_size<4096)
                        result=self.process(json.loads(processing.read_bytes()))
                    except Exception as e:
                        result=dict(error=str(e) if str(e) in ('changed','busy','collision','tracks','state','settings','scan','stash') else 'blocked')
                        if isinstance(e, MediaMismatch):
                            result['detail']=e.detail
                        print('Review stopped',type(e).__name__,result,flush=True)
                    self.publish()
                    save(path.with_suffix('.reply'),result)
                    processing.unlink()
                for path in self.bus.glob('*.reply'):
                    if time.time()-path.stat().st_mtime>600:
                        path.unlink(missing_ok=True)
                time.sleep(1)


if __name__=='__main__':
    os.umask(0o077)
    Review(json.loads(Path(sys.argv[1]).read_text())).loop()
