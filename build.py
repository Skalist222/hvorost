from pathlib import Path
import json
p=Path(__file__).resolve().parent
head=(p/'src/header.sh').read_text()
body=(p/'src/installer.py').read_text()
embedded='\n'.join(f'{name}_TEMPLATE = {json.loads((p/"templates"/(name.lower()+".json")).read_text())!r}' for name in ('CLIENT','SERVER'))
(p/'xray-install').write_text(head+embedded+'\n'+body+'\nHVOROST_PY\n')
(p/'xray-install').chmod(0o755)
