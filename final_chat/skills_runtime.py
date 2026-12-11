"""Two-level progressive disclosure with a strict scripts/ boundary."""
from pathlib import Path
import re
import subprocess
import sys
ROOT=Path(__file__).resolve().parent/'skills'

def scan():return [p.name for p in ROOT.iterdir() if p.is_dir() and (p/'SKILL.md').is_file()]
def catalog():
    # Windows defaults to a legacy code page in many PowerShell sessions.
    # SKILL.md is UTF-8 regardless of the operating system's locale.
    return [{'name':name,'description':re.search(r'^description: (.+)$',
            (ROOT/name/'SKILL.md').read_text(encoding='utf-8'),re.M).group(1)} for name in scan()]
def read_skill(name,level):
    if name not in scan() or level not in (1,2):raise ValueError('invalid skill or level')
    if level==1:return next(c for c in catalog() if c['name']==name)
    return (ROOT/name/'SKILL.md').read_text(encoding='utf-8')
def run_script(name,script,value):
    if name not in scan() or script not in ('types.py',) or '/' in script or '\\' in script:raise ValueError('script denied')
    path=(ROOT/name/'scripts'/script).resolve()
    if not path.is_relative_to((ROOT/name/'scripts').resolve()):raise ValueError('script denied')
    return subprocess.run([sys.executable,str(path),value],capture_output=True,text=True,
                          encoding='utf-8',timeout=3,check=True).stdout.strip()
