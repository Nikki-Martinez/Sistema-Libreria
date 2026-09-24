from pathlib import Path
import secrets
import subprocess
import argparse
root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--sqlite',action='store_true');args=parser.parse_args()
path=root/'.env'
if not path.exists():
    text=(root/'.env.example').read_text()
    for key in ['SECRET_KEY','DB_PASSWORD','DB_ROOT_PASSWORD']:
        text=text.replace(f'{key}=\n',f'{key}={secrets.token_urlsafe(48)}\n')
    if args.sqlite:text=text.replace('DB_ENGINE=mysql','DB_ENGINE=sqlite')
    path.write_text(text);path.chmod(0o600);print('Configuración local creada con secretos aleatorios.')
else:print('Se conserva .env existente.')
subprocess.run(['git','config','core.hooksPath','.githooks'],cwd=root,check=True)
print('Versionado automático activado.')
