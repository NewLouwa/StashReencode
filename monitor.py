"""Optional read-only observer for sequential Reencode Docker jobs on Linux."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True, timeout=8).strip()


def timestamp(path):
    # Matroska Cluster -> EBML size -> optional CRC -> Timestamp (milliseconds).
    with path.open('rb') as f:
        if bytes.fromhex('2ad7b1830f4240') not in f.read(8192):
            return None
        end = f.seek(0, 2)
        for length in (4 << 20, 32 << 20):
            f.seek(max(0, end-length))
            data = f.read(length)
            i = len(data)
            while True:
                i = data.rfind(b'\x1f\x43\xb6\x75', 0, i)
                if i < 0:
                    break
                head = data[i+4:i+40]
                if not head or not head[0]:
                    continue
                head = head[9-head[0].bit_length():]
                if head.startswith(b'\xbf\x84'):
                    head = head[6:]
                if len(head) > 10 and head[0] == 231 and 129 <= head[1] <= 136:
                    return int.from_bytes(head[2:2+head[1]-128], 'big') / 1000
            if end <= length:
                break
    return None


def current(name, field, folder):
    for line in docker('top', name, '-eo', 'pid,etimes,comm').splitlines()[1:]:
        pid, elapsed, program = line.split()
        if program != 'ffmpeg':
            continue
        proc = Path('/proc') / pid
        argv = (proc/'cmdline').read_bytes().split(b'\0')
        if field['path'].encode() not in argv:
            continue
        if b'libx265' in argv:
            for tmp in folder.glob('*/candidate.mkv'):
                if not tmp.is_symlink() and tmp.resolve().is_relative_to(folder.resolve()):
                    sec = timestamp(tmp)
                    if sec is not None and sec <= field['duration']+2:
                        return 'encode', sec/field['duration'], int(elapsed), 'time'
            phase = 'encode'
        elif b'-filter_complex' in argv:
            phase = 'verify'
        else:
            return 'finalize', 0, 0, 'time'
        for fd in (proc/'fd').iterdir():
            if os.readlink(fd) == field['path']:
                offset = int((proc/'fdinfo'/fd.name).read_text().split()[1])
                return phase, offset/int(field['size']), int(elapsed), 'bytes'
    return 'starting', 0, 0, 'time'


def collect(name, jobs, output, previous):
    info = json.loads(docker('inspect', name, '--format', '{{json .Mounts}}'))
    mounts = {x['Destination']:Path(x['Source']).resolve() for x in info}
    job = mounts['/job']
    if job.parent != jobs or mounts['/reencode-output'] != output:
        raise ValueError('unexpected mounts')
    params, fields = json.loads((job/'batch.json').read_text())
    rates = job/'frame_rates.json'
    if rates.exists():
        for scene, fps in json.loads(rates.read_text()).items():
            fields[scene]['frame_rate'] = fps
    token = params['token']
    if not re.fullmatch('[a-f0-9]{32}',token) or name != 'reencode-'+token[:8]:
        raise ValueError('invalid batch')
    folder = output/token
    status = json.loads((folder/'status.json').read_text())
    ids = [str(x[0]) for x in json.loads(params['selection'])]
    done = status['results']
    running = docker('inspect', name, '--format', '{{.State.Running}}') == 'true'
    rows = []
    rate = previous.get('rate')
    for idx, scene in enumerate(ids):
        f = fields[scene]
        work = f['width']*f['height']*f['duration']*float(f.get('frame_rate') or 30)
        row = dict(id=scene, width=f['width'], height=f['height'], size=int(f['size']),
                   phase='queued' if running else 'stopped', percent=0, work=work)
        if idx < len(done):
            result = done[idx]
            row.update(phase='error' if result.get('error') else 'skipped' if result.get('skipped') else 'done',
                       percent=100, ssim=result.get('ssim'), saving=result.get('saving'))
        elif running and idx == len(done):
            phase, fraction, elapsed, basis = current(name,f,folder)
            frac = max(0,min(.9999,fraction))
            if elapsed >= 20 and frac > .0001:
                row['eta'] = round(elapsed*(1-frac)/frac)
                if phase=='encode':
                    rate = work*frac/elapsed
            row.update(phase=phase,percent=min(99.9,round(frac*100,1)),basis=basis,elapsed=elapsed)
        rows.append(row)
    for row in rows:
        if row['phase']=='queued' and rate:
            row['estimate'] = round(row['work']/rate)
    return dict(name=name, rows=rows, rate=rate, crf=params['crf'], at=int(time.time()))


def main():
    parser = argparse.ArgumentParser()
    for arg in ('jobs','output','feed'):
        parser.add_argument('--'+arg, type=Path, required=True)
    opt = parser.parse_args()
    old = json.loads(opt.feed.read_text()) if opt.feed.exists() else {}
    batches = {b['name']:b for b in old.get('batches',[])}
    names = docker('ps','-a','--filter','name=reencode-','--format','{{.Names}}').splitlines()
    for name in names:
        if not re.fullmatch('reencode-[a-f0-9]{8}',name):
            continue
        try:
            batches[name] = collect(name,opt.jobs.resolve(),opt.output.resolve(),batches.get(name,{}))
        except Exception as exc:
            print(name, type(exc).__name__, flush=True)
    with tempfile.NamedTemporaryFile('w',dir=opt.feed.parent,delete=False) as tmp:
        json.dump(dict(batches=sorted(batches.values(),key=lambda b:b['at'],reverse=True)[:20]),tmp)
    os.replace(tmp.name,opt.feed)


if __name__ == '__main__':
    main()
