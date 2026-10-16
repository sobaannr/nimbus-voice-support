"""Append missing voice settings, preserving existing keys and credentials."""
from pathlib import Path

target=Path('.env')
if not target.exists():
    raise SystemExit('Run python scripts/setup_env.py first.')
existing=target.read_text(encoding='utf-8')
keys={line.split('=',1)[0].strip() for line in existing.splitlines() if '=' in line and not line.lstrip().startswith('#')}
example=Path('.env.example').read_text(encoding='utf-8').split('# Real-time voice:',1)[1]
missing=[line for line in example.splitlines() if '=' in line and not line.lstrip().startswith('#') and line.split('=',1)[0].strip() not in keys]
if missing:
    with target.open('a',encoding='utf-8') as f:f.write('\n# Voice settings (see VOICE.md)\n'+'\n'.join(missing)+'\n')
print(f'Added {len(missing)} missing voice settings. Existing values were preserved.')
