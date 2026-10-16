"""Create local secrets without printing them or replacing an existing .env."""
from pathlib import Path
import secrets

if Path('.env').exists():
    print('.env already exists; left unchanged.')
else:
    text = Path('.env.example').read_text()
    for key in ('SUPPORT_OPERATOR_TOKEN','SUPPORT_REVIEWER_TOKEN'):
        text = text.replace(key+'=\n',key+'='+secrets.token_urlsafe(32)+'\n')
    Path('.env').write_text(text)
    print('Created .env. Open it locally to add Gemini credentials and obtain your console tokens.')
