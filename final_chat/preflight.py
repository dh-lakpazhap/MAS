"""Read-only checks before a live demonstration; does not download models."""
import importlib.util
import json
from pathlib import Path
import shutil
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parent
for package in ('streamlit','chromadb','sentence_transformers'):
    print(f'{package}:', 'OK' if importlib.util.find_spec(package) else 'не установлен')
print('skills-ref:', shutil.which('skills-ref') or 'не установлен')
try:
    with urlopen('http://127.0.0.1:11434/api/tags',timeout=3) as response:
        names=[m.get('name') for m in json.load(response).get('models',[])]
    print('Ollama:', 'OK')
    print('Локальные модели:', ', '.join(names) if names else 'пока не загружены')
except OSError:
    print('Ollama: не отвечает на 127.0.0.1:11434')
print('Индекс Chroma:', 'создан' if (ROOT/'data'/'chroma').exists() else 'ещё не создан')
