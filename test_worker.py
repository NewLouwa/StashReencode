import hashlib
import tempfile
from pathlib import Path
import imageio_ffmpeg
import yaml
import worker as w

assert yaml.safe_load(Path("reencode.yml").read_text(encoding="utf8"))["interface"] == "raw"
w.FF = imageio_ffmpeg.get_ffmpeg_exe()
with tempfile.TemporaryDirectory(dir=".") as d:
    src = Path(d).resolve() / "orig é.mkv"
    w.ROOT = src.parent / "out"
    w.ROOT.mkdir()
    w.ff("-f","lavfi","-i","testsrc2=size=320x180:rate=24","-f","lavfi","-i","sine=frequency=400",
         "-t",12,"-map","0:v","-map","1:a","-map","1:a","-c:v","libx264","-crf",14,"-c:a","aac",src)
    digest = lambda: hashlib.sha256(src.read_bytes()).digest()
    original = digest()
    n = src.stat().st_size
    w.lookup = lambda sc,s: dict(id="1",path=str(src),duration=12,size=n)
    for i,mode in enumerate(["sample","full","full"]):
        token = str(i)*32
        args = dict(action="encode",mode=mode,selection=w.json.dumps([["2","1",n],["3","9",n]]),crf=23,token=token)
        assert w.run(args,{})["failed"] == 1
        a,b = w.run(dict(action="status",token=token),{})["results"]
        assert b.get("error") == "source" and 0 < a["ssim"] <= 1 and a["before"] != a["after"]
        log = w.ff("-i",w.ROOT/token/a["file"],"-map","0","-f","null","-").stderr.split(b"Stream mapping")[0]
        assert b"Video: hevc" in log and log.count(b"Audio:")== (0 if not i else 2)
        print(mode,n,a["size"],a["ssim"])
        try:
            w.run(args,{})
            raise AssertionError()
        except FileExistsError:
            pass
        assert original == digest()
    from unittest.mock import patch, Mock
    with patch.object(w.shutil, 'disk_usage', return_value=Mock(free=2**31+n-1)):
        assert w.encode(w.ROOT, ['2','1',n], False, 23, {})['size'] < n
    with patch.object(w.shutil, 'disk_usage', side_effect=[Mock(free=2**32),Mock(free=2**32),Mock(free=2**31),Mock(free=2**31)]):
        task=dict(args,token='f'*32,selection=w.json.dumps([['2','1',n]]))
        assert w.run(task,{})['failed']==1
        assert w.run(dict(action='status',token=task['token']),{})['results'][0]['error']=='space'
        assert not list((w.ROOT/task['token']).glob('*.mkv'))
    assert digest()==original
    # Exercise exact byte boundaries without depending on codec build.
    fixed = src.parent / "fixed"
    fixed.write_bytes(bytes(1000))
    w.lookup = lambda sc,s: dict(id="1",path=str(fixed),duration=12,size=1000)
    w.frame = lambda *a: "preview"
    def fake_measure(source, duration, tmp, sample, crf):
        tmp.write_bytes(bytes(800))
        return (0.999 if sample else 0.980), 0
    w.measure = fake_measure
    for i, (options, reason) in enumerate([
        (dict(minimum="20"), None),
        (dict(minimum="21"), "saving"),
        (dict(strategy="auto", target="0.99"), "quality"),
        (dict(strategy="auto", target="1"), "sample"),
        (dict(target="1"), None),
    ], 3):
        token = str(i)*32
        task = dict(args, token=token, selection="[[2,1,1000]]", **options)
        assert not w.run(task,{})["failed"]
        res = w.run(dict(action="status",token=token),{})["results"][0]
        assert res.get("skipped") == reason
        assert bool(res["trials"]) == (options.get("strategy") == "auto")
        assert len(list((w.ROOT/token).iterdir())) == (1 if reason else 2)
    for opts in [dict(strategy="auto",target="nan"),dict(minimum="100"),dict(strategy="true")]:
        try:
            w.run(dict(args,token="e"*32,**opts),{})
            raise AssertionError("invalid settings accepted")
        except ValueError:
            pass
    print("Threshold, explicit opt-in and SSIM checks passed")
