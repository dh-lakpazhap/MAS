"""Optional local LLM: selects a verbatim sourced sentence; host checks it."""
import json
import re
from urllib.request import Request,urlopen
from final_chat.settings import get_setting

def choose_sentence(question,fragment,fallback):
    model=get_setting('OLLAMA_MODEL').strip()
    if not model:
        return fallback  # Safe extractive mode when no local generative model is installed.
    sentences=re.split(r'(?<=[.!?])\s+',fragment['text'])
    prompt=("Ты помощник учебного архива. Ответ только из предложенных предложений. "
            "Выбери одно предложение дословно и допиши ссылку вида [ID]. "
            "Запрещено добавлять сведения, числа и коды. Если подходящего нет, ответь 'нет в базе'.\n"
            f"Вопрос: {question}\nID: {fragment['id']}\nПредложения: {json.dumps(sentences,ensure_ascii=False)}")
    try:
        body=json.dumps({'model':model,'prompt':prompt,'stream':False,'options':{'temperature':0}}).encode()
        headers={'Content-Type':'application/json'}
        key=get_setting('OLLAMA_API_KEY')
        if key:headers['Authorization']='Bearer '+key
        req=Request(get_setting('OLLAMA_URL','http://127.0.0.1:11434/api/generate'),body,headers)
        with urlopen(req,timeout=12) as res: output=json.load(res)['response'].strip()
        match=re.fullmatch(r'(.+?)\s+\[([a-z0-9_]+-\d{2})\]',output,re.S)
        if match and match.group(2)==fragment['id'] and match.group(1).strip() in sentences:
            return match.group(1).strip()
        # A model can miss the constrained format; the host then uses its
        # source-backed extractive selection instead of displaying invented text.
        return fallback
    except (OSError,ValueError,KeyError,TimeoutError) as exc:
        raise RuntimeError('model_unavailable') from exc
