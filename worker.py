import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

ROOT = Path("/reencode-output")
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


def ff(*args):
    return subprocess.run([FF, "-nostdin", "-n", "-hide_banner", "-nostats", "-xerror",
                           *map(str, args)], check=True, capture_output=True)


def frame(path, pos):
    data = ff("-ss", pos, "-i", path, "-frames:v", 1, "-vf", "scale=640:-2",
              "-c:v", "mjpeg", "-q:v", 2, "-f", "image2pipe", "-").stdout
    if not data:
        raise ValueError("frame")
    return base64.b64encode(data).decode()


def encode(folder, item, sample, crf, sc):
    scene, fid, size = item
    if not all(re.fullmatch("[0-9]+", str(v)) for v in item):
        raise ValueError("selection")
    f = lookup(sc, scene)
    src = Path(f["path"]).resolve(strict=True)
    stat = src.stat()
    duration = float(f["duration"])
    if (not src.is_file() or ROOT.resolve() in src.parents or duration <= 0
            or str(f["id"]) != str(fid) or int(size) != int(f["size"]) or stat.st_size != int(size)):
        raise ValueError("source")
    start = max(0, (duration-10)/2) if sample else 0
    seek = ["-ss", start] if sample else []
    name = f"{scene}-{fid}-crf{crf}-" + ("sample" if sample else "full") + ".mkv"
    tmp = folder / (name + ".partial.mkv")
    mapping = ["-map", "0:v:0"] if sample else ["-map", "0", "-map_metadata", "0", "-map_chapters", "0"]
    ff(*seek, "-i", src, *(["-t", 10] if sample else []), *mapping,
       "-c", "copy", "-c:v:0", "libx265", "-preset", "medium", "-crf:v:0", crf,
       "-x265-params", "pools=2", "-fps_mode:v:0", "passthrough", "-enc_time_base:v:0", "demux", tmp)
    log = ff(*seek, "-i", src, "-i", tmp, "-filter_complex",
             "[0:v:0]setpts=PTS-STARTPTS[a];[1:v:0]setpts=PTS-STARTPTS[b];[a][b]ssim=shortest=1",
             "-an", "-sn", "-f", "null", "-").stderr
    score = float(re.findall(rb"All:([0-9.]+)", log)[-1])
    pos = min(duration, 10)/2 if sample else duration/2
    result = dict(scene=scene, file=name, size=tmp.stat().st_size, ssim=score,
                  before=frame(src, start+pos), after=frame(tmp, pos))
    if src.stat().st_mtime_ns != stat.st_mtime_ns or src.stat().st_size != stat.st_size:
        raise ValueError("changed")
    tmp.rename(folder / name)
    return result


def run(args, sc):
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
    folder.mkdir(mode=0o700)
    results = []
    for item in [*items, None]:
        temp = folder / "status.tmp"
        temp.write_text(json.dumps(dict(state="done" if item is None else "running",
                                        results=results, mode=mode, crf=crf)))
        os.replace(temp, status)
        if item is None:
            break
        try:
            results.append(encode(folder, item, mode == "sample", crf, sc))
        except Exception as exc:
            results.append(dict(scene=item[0], error="source" if str(exc) in ("source", "changed") else type(exc).__name__))
    return {"failed": sum("error" in x for x in results)}


if __name__ == "__main__":
    try:
        payload = json.load(sys.stdin)
        print(json.dumps({"output": run(payload["args"], payload["server_connection"])}))
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__}))
        sys.exit(1)
