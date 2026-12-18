"""Check this project's gateway, Java and frontend rather than another app's module paths."""
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile
from deliver import RISK

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT/'deploy/release.json').read_text('utf-8'))
BASE = CONFIG['project_name']+'-'+CONFIG['version']
ARCHIVE = ROOT/'.local/release'/(BASE+'.zip')


def verify(archive):
    with ZipFile(archive) as z:
        prefix = BASE+'/'
        names = z.namelist()
        assert z.testzip() is None and len(names) == len(set(names))
        assert all(n.startswith(prefix) and '\\' not in n and '..' not in n.split('/') for n in names)
        files = {n[len(prefix):] for n in names if not n.endswith('/')}
        assert files == set(CONFIG['includes']) | {'manifest.json','checksums.sha256','RELEASE_NOTES.md'}
        manifest = json.loads(z.read(prefix+'manifest.json'))
        assert manifest['version'] == CONFIG['version']
        digests = {f['path']: f['sha256'] for f in manifest['files']}
        assert set(CONFIG['includes']) <= digests.keys()
        for name in files:
            data = z.read(prefix+name)
            text = data.decode('utf-8')
            assert '\r' not in text and not RISK.search(text), name
            if name in digests:
                assert hashlib.sha256(data).hexdigest() == digests[name], name
            if name in CONFIG['includes']:
                assert (ROOT/name).read_text('utf-8') == text, name
        for name in ('gateway/app.py','gateway/meter.py','gateway/deepseek_demo.py',
                     'gateway/academy.py','gateway/nearby.py','gateway/guide.py',
                     'gateway/companion.py','gateway/portrait.js','gateway/portrait.css',
                     'gateway/token_optimizer.py','gateway/001_up.sql','gateway/studio.html',
                     'gateway/studio.js','gateway/studio.css','gateway/shuttle.svg',
                     'deploy/evosmash.service','deploy/check.py','deploy/manage.sh',
                     'fixtures/p7.json','lab.py','.env.production.example'):
            assert name in digests, name
        checksum,jar = z.read(prefix+'deploy/java.sha256').decode('ascii').split()
        assert jar == 'target/training-lab-1.0.0.jar'
        assert hashlib.sha256((ROOT/jar).read_bytes()).hexdigest() == checksum
    print(BASE, 'OK', len(files), 'files, SHA-256', hashlib.sha256(archive.read_bytes()).hexdigest())


if __name__=='__main__':
    verify(Path(sys.argv[1]) if len(sys.argv)>1 else ARCHIVE)
