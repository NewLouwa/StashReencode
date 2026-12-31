import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import shutil
import tempfile
import time
import urllib.request

ROOT = Path("/reencode-output")
if not ROOT.is_dir() and Path("/localtmp/reencode-output").is_dir():
    ROOT = Path("/localtmp/reencode-output")
FF = "ffmpeg"


def lookup(sc, scene):
    cookie = sc.get("SessionCookie") or {}
    headers = {"Content-Type": "application/json"}
    if cookie.get("Name"):
        headers["Cookie"] = cookie["Name"] + "=" + cookie["Value"]
    body = dict(query="query($id:ID!){findScene(id:$id){files{id path size duration}}}",
                variables={"id": scene})
    url = sc.get("Scheme", "http") + "://127.0.0.1:" + str(int(sc["Port"])) + "/graphql"
    req = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=30) as r:
        return json.load(r)["data"]["findScene"]["files"][0]


def check_space(folder):
    if shutil.disk_usage(folder).free <= 2 * 1024**3:
        raise ValueError("space")


def ff(*args):
    cmd = [FF, "-nostdin", "-n", "-hide_banner", "-nostats", "-xerror", *map(str, args)]
    if not isinstance(args[-1], Path) or args[-1].name != "candidate.mkv":
        return subprocess.run(cmd, check=True, capture_output=True)
    folder = args[-1].parent
    check_space(folder)
    with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as proc:
        try:
            while True:
                try:
                    _, log = proc.communicate(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    check_space(folder)
        except BaseException:
            proc.kill()
            proc.communicate()
            raise
        check_space(folder)
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, cmd, stderr=log)


def frame(path, pos):
    data = ff("-ss", pos, "-i", path, "-frames:v", 1, "-vf", "scale=640:-2",
              "-c:v", "mjpeg", "-q:v", 2, "-f", "image2pipe", "-").stdout
    if not data:
        raise ValueError("frame")
    return base64.b64encode(data).decode()


def measure(src, duration, tmp, sample, crf):
    start = max(0, (duration-10)/2) if sample else 0
    seek = ["-ss", start] if sample else []
    mapping = ["-map", "0:v:0"] if sample else ["-map", "0", "-map_metadata", "0", "-map_chapters", "0"]
    ff(*seek, "-i", src, *(["-t", 10] if sample else []), *mapping,
       "-c", "copy", "-c:v:0", "libx265", "-preset", "medium", "-crf:v:0", crf,
       "-x265-params", "pools=2", "-fps_mode:v:0", "passthrough", "-enc_time_base:v:0", "demux", tmp)
    log = ff(*seek, "-i", src, "-i", tmp, "-filter_complex",
             "[0:v:0]setpts=PTS-STARTPTS[a];[1:v:0]setpts=PTS-STARTPTS[b];[a][b]ssim=shortest=1",
             "-an", "-sn", "-f", "null", "-").stderr
    score = float(re.findall(rb"All:([0-9.]+)", log)[-1])
    return score, start


def encode(folder, item, sample, crf, sc, minimum=None, target=None):
    scene, fid, size = item
    if not all(re.fullmatch("[0-9]+", str(v)) for v in item):
        raise ValueError("selection")
    f = lookup(sc, scene)
    try:
        src = Path(f["path"]).resolve(strict=True)
    except FileNotFoundError:
        return dict(scene=scene, error="missing")
    stat = src.stat()
    duration = float(f["duration"])
    if (not src.is_file() or ROOT.resolve() in src.parents or duration <= 0
            or str(f["id"]) != str(fid) or int(size) != int(f["size"]) or stat.st_size != int(size)):
        raise ValueError("source")
    check_space(folder)
    trials = []
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        tmp = Path(scratch) / "candidate.mkv"
        if target is not None:
            for crf in range(30, 17, -2):
                score, start = measure(src, duration, tmp, True, crf)
                trials.append(dict(crf=crf, ssim=score))
                if score >= target:
                    break
                tmp.unlink()
            else:
                return dict(scene=scene, skipped="sample", trials=trials, ssim=score, crf=crf)
            if not sample:
                tmp.unlink()
        if target is None or not sample:
            score, start = measure(src, duration, tmp, sample, crf)
        name = f"{scene}-{fid}-crf{crf}-" + ("sample" if sample else "full") + ".mkv"
        actual = tmp.stat().st_size
        result = dict(scene=scene, size=actual, ssim=score, crf=crf, trials=trials)
        if not sample:
            result["saving"] = round(100 * (stat.st_size - actual) / stat.st_size, 3)
            if target is not None and score < target:
                return dict(result, skipped="quality")
            if minimum is not None and actual * 100 > stat.st_size * (100 - minimum):
                return dict(result, skipped="saving")
        pos = min(duration, 10)/2 if sample else duration/2
        result.update(file=name, before=frame(src, start+pos), after=frame(tmp, pos))
        if src.stat().st_mtime_ns != stat.st_mtime_ns or src.stat().st_size != stat.st_size:
            raise ValueError("changed")
        if (folder / name).exists():
            raise FileExistsError(name)
        tmp.rename(folder / name)
        return result


def review(args):
    import secrets
    bus = ROOT / 'review'
    view = bus / 'view.json'
    if not view.is_file() or view.is_symlink() or bus.is_symlink():
        return dict(enabled=False)
    op = args.get('op')
    if op in ('list','progress'):
        now=time.time()
        try:
            progress=json.loads((bus/'progress.json').read_bytes())
        except FileNotFoundError:
            progress=None
        if op=='progress':
            return dict(progress=progress,now=now)

        data = json.loads(view.read_bytes())
        return dict(data, enabled=True, progress=progress, now=now, stale=now-max(data['at'],(progress or {}).get('at',0))>180)
    if op=='result':
        request = args['request']
        if not re.fullmatch('[a-f0-9]{32}',request):
            raise ValueError('request')
        reply = bus/(request+'.reply')
        if not reply.is_file() or reply.is_symlink():
            return dict(wait=True, **review({'op':'progress'}))
        return json.loads(reply.read_bytes())
    if op not in ('accept','reject','restore','settings','preview','empty') or time.time()-view.stat().st_mtime>180:
        raise ValueError('offline')
    request = secrets.token_hex(16)
    payload = {k:args[k] for k in ('op','id','offset','days','target','gain','auto','snapshot','confirm') if k in args}
    if len(json.dumps(payload))>2048:
        raise ValueError('options')
    with tempfile.NamedTemporaryFile('w',dir=bus,delete=False) as tmp:
        json.dump(payload,tmp)
    os.replace(tmp.name,bus/(request+'.request'))
    return dict(request=request)


def run(args, sc):
    if args.get("action") == "review":
        return review(args)
    if args.get("action") == "containers":
        feed = ROOT / "containers.json"
        if not feed.is_file() or feed.is_symlink() or feed.stat().st_size > 1_000_000:
            return dict(batches=[])
        return dict(now=int(time.time()), batches=json.loads(feed.read_bytes())["batches"])
    token = args["token"]
    if not re.fullmatch("[a-f0-9]{32}", token) or not ROOT.is_dir():
        raise ValueError("output")
    folder = ROOT / token
    status = folder / "status.json"
    if args["action"] == "status":
        return json.loads(status.read_text()) if status.exists() else {"state": "waiting"}
    items = json.loads(args["selection"])
    crf = int(args["crf"])
    mode = args["mode"]
    if (args["action"] != "encode" or mode not in ("sample", "full")
            or not 18 <= crf <= 30 or not 1 <= len(items) <= 20):
        raise ValueError("options")
    # Stash Map fields can be strings. Only an explicit mode enables probing.
    strategy = args.get("strategy", "manual")
    if strategy not in ("manual", "auto"):
        raise ValueError("strategy")
    target = float(args["target"]) if strategy == "auto" else None
    if target is not None and not 0.9 <= target <= 1:
        raise ValueError("target")
    value = str(args.get("minimum", ""))
    if value and not re.fullmatch(r"[0-9]{1,2}", value):
        raise ValueError("minimum")
    minimum = int(value) if value else None
    folder.mkdir(mode=0o700)
    results = []
    for item in [*items, None]:
        temp = folder / "status.tmp"
        temp.write_text(json.dumps(dict(state="done" if item is None else "running",
                                        folder=str(folder), results=results, mode=mode, crf=crf,
                                        strategy=strategy, minimum=minimum, target=target)))
        os.replace(temp, status)
        if item is None:
            break
        try:
            results.append(encode(folder, item, mode == "sample", crf, sc, minimum, target))
        except Exception as exc:
            if str(exc) == "space":
                results.append(dict(scene=item[0], error="space", free=shutil.disk_usage(folder).free))
            else:
                results.append(dict(scene=item[0], error="source" if str(exc) in ("source", "changed") else type(exc).__name__))
    return {"failed": sum("error" in x for x in results)}


if __name__ == "__main__":
    try:
        if hasattr(os, "nice"):
            os.nice(8)
        payload = json.load(sys.stdin)
        print(json.dumps({"output": run(payload["args"], payload["server_connection"])}))
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__}))
        sys.exit(1)
