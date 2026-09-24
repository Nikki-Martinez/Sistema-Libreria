import json
import re
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def git(*args):return subprocess.check_output(['git',*args],cwd=ROOT,text=True,stderr=subprocess.DEVNULL).strip()
if '--check' in sys.argv:
    version=(ROOT/'VERSION').read_text().strip()
    assert re.fullmatch(r'\d+\.\d+\.\d+',version)
    assert json.loads((ROOT/'frontend/package.json').read_text())['version']==version
    lock=ROOT/'frontend/package-lock.json'
    if lock.exists():
        data=json.loads(lock.read_text());assert data['version']==data['packages']['']['version']==version
    print('Versión consistente:',version);raise SystemExit
message=Path(sys.argv[1]).read_text()
match=re.match(r'(feat|fix|perf|refactor|security|build|chore|test|docs)(\([\w-]+\))?(!)?:\s+.+',message)
if not match:raise SystemExit('Use un commit convencional con descripción en español.')
try:old=git('show','HEAD:VERSION')
except subprocess.CalledProcessError:old='0.0.0'
changed=git('diff','--cached','--name-only').splitlines()
if not any(p.startswith(('backend/','frontend/','scripts/','deploy/')) or p.startswith('compose') for p in changed):raise SystemExit
major,minor,patch=map(int,old.split('.'))
if match[3] or 'BREAKING CHANGE:' in message:major,minor,patch=major+1,0,0
elif match[1]=='feat':minor,patch=minor+1,0
else:patch+=1
version=f'{major}.{minor}.{patch}'
(ROOT/'VERSION').write_text(version+'\n')
paths=['VERSION']
for name in ['frontend/package.json','frontend/package-lock.json']:
    path=ROOT/name
    if not path.exists():continue
    data=json.loads(path.read_text());data['version']=version
    if 'packages' in data:data['packages']['']['version']=version
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');paths.append(name)
subprocess.run(['git','add',*paths],cwd=ROOT,check=True)
print(f'Versión automática: {old} -> {version}')
