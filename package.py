from pathlib import Path
import datetime,hashlib,zipfile
version=next(x.split()[1] for x in Path('reencode.yml').read_text().splitlines() if x.startswith('version:'))
out=Path('dist')
out.mkdir(exist_ok=True)
archive=out/f'reencode-{version}.zip'
with zipfile.ZipFile(archive,'w') as z:
    for name in ['reencode.yml','reencode.js','worker.py']:
        z.writestr(zipfile.ZipInfo(name),Path(name).read_bytes().replace(b'\r\n',b'\n'),compress_type=zipfile.ZIP_DEFLATED)
date=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
hashval=hashlib.sha256(archive.read_bytes()).hexdigest()
Path('index.yml').write_text(f'''- id: reencode
  name: Reencode
  version: "{version}"
  date: "{date}"
  path: {archive.as_posix()}
  sha256: {hashval}
''',encoding='utf8',newline='\n')
print(date,hashval)
