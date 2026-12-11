"""Import reviewed, public, topic-specific notes into the local RAG corpus."""
import hashlib
import json
import re
from urllib.parse import urlparse
from final_chat.retrieval import UPLOADS, documents, build_index
from final_chat.harness import privacy_hook

MAX_NOTE_CHARS=4000

def _sections(text):
    # The app accepts a short reviewed note, not a whole scraped article.
    return [text[i:i+650] for i in range(0,len(text),650)]

def check_document(raw, filename, title, source, url, year, version):
    """Вернуть список ВСЕХ замечаний к материалу (пустой список — можно добавлять).

    Так врач видит сразу весь перечень, а не исправляет ошибки по одной.
    """
    problems=[]
    text=""
    if not raw:
        problems.append("Не выбран файл и не вставлен текст: добавьте краткую выжимку статьи.")
    elif not filename.lower().endswith((".txt", ".md")) or len(raw)>25000:
        problems.append("Нужен небольшой текстовый файл .txt или .md (до 25 КБ).")
    else:
        try:text=raw.decode("utf-8-sig").strip()
        except UnicodeError:problems.append("Сохраните файл в кодировке UTF-8 (в «Блокноте»: «Сохранить как» → кодировка UTF-8).")
    host=urlparse(url).hostname or ""
    if source not in ("PubMed","Europe PMC") or host not in ("pubmed.ncbi.nlm.nih.gov","europepmc.org"):
        problems.append("Укажите ссылку на публикацию в PubMed (pubmed.ncbi.nlm.nih.gov) или Europe PMC (europepmc.org) "
                        "и выберите тот же источник в списке.")
    if len(title.strip())<10:
        problems.append("Название публикации слишком короткое (нужно не менее 10 символов).")
    if not re.fullmatch(r"[\w.-]{1,32}",version):
        problems.append("Версия карточки: только буквы, цифры, точка и дефис (например, 1.0).")
    if not (1900<=year<=2100):
        problems.append("Проверьте год публикации.")
    if text:
        if len(text)>MAX_NOTE_CHARS:
            problems.append(f"Выжимка слишком длинная: {len(text)} символов. Оставьте не более {MAX_NOTE_CHARS} символов "
                            "после сверки с аннотацией; длинную статью не добавляйте целиком.")
        if not re.search(r"фибрилляц|предсерди|аритми|atrial fibrillation|\bAF\b",text,re.I) or not re.search(r"экг|\bECG\b|electrocardiogram",text,re.I):
            problems.append("В тексте не упомянуты фибрилляция предсердий и ЭКГ: справочник принимает только материалы по этой теме.")
        if privacy_hook(text)["pii_detected"]:
            problems.append("В тексте найдены поля, похожие на персональные данные (e-mail, телефон, ФИО, паспорт, СНИЛС). Удалите их.")
        if len(text)<80:
            problems.append("В тексте слишком мало слов для поиска (нужно не менее 80 символов).")
    return problems

def add_document(raw, filename, title, source, url, year, version):
    problems=check_document(raw, filename, title, source, url, year, version)
    if problems:raise ValueError(problems[0])
    text=raw.decode("utf-8-sig").strip()
    # A stable ID keeps citations reproducible across index rebuilds.
    doc_id="added_"+hashlib.sha256((url+version+text).encode()).hexdigest()[:10]
    sections=_sections(text)
    item={"id":doc_id,"title":title.strip(),"source":source,"url":url,"year":year,
          "version":version,"status":"current","sections":sections}
    previous=json.loads(UPLOADS.read_text(encoding="utf-8")) if UPLOADS.exists() else []
    if any(d["id"]==doc_id for d in previous):return item
    previous.append(item)
    _save_and_reindex(previous)
    return item

def _save_and_reindex(items):
    """Keep the old upload file when building the search index fails."""
    old=UPLOADS.read_bytes() if UPLOADS.exists() else None
    try:
        UPLOADS.write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
        build_index()
    except Exception:
        if old is None:UPLOADS.unlink(missing_ok=True)
        else:UPLOADS.write_bytes(old)
        raise

def delete_document(doc_id):
    """Delete one user-added note and rebuild the retrieval index."""
    if not doc_id.startswith('added_') or not UPLOADS.exists():raise ValueError('Можно удалить только добавленную вами карточку.')
    previous=json.loads(UPLOADS.read_text(encoding='utf-8'))
    remaining=[d for d in previous if d['id']!=doc_id]
    if len(remaining)==len(previous):raise ValueError('Карточка не найдена.')
    _save_and_reindex(remaining)

def update_document(doc_id,raw,title,source,url,year,version):
    """Replace a user note with a new revision, without retaining wrong text."""
    if not doc_id.startswith('added_') or not UPLOADS.exists():raise ValueError('Можно изменить только добавленную вами карточку.')
    previous=json.loads(UPLOADS.read_text(encoding='utf-8'))
    old=next((d for d in previous if d['id']==doc_id),None)
    if old is None:raise ValueError('Карточка не найдена.')
    if version==old['version']:raise ValueError('Укажите новую редакцию карточки, например 1.1.')
    issues=check_document(raw,'edited.txt',title,source,url,year,version)
    if issues:raise ValueError(issues[0])
    text=raw.decode('utf-8-sig').strip()
    new_id='added_'+hashlib.sha256((url+version+text).encode()).hexdigest()[:10]
    if any(d['id']==new_id for d in previous):raise ValueError('Такая редакция уже добавлена.')
    replacement={'id':new_id,'title':title.strip(),'source':source,'url':url,'year':year,
                 'version':version,'status':'current','sections':_sections(text)}
    _save_and_reindex([replacement if d['id']==doc_id else d for d in previous])
    return replacement

def import_documents(raw):
    """Restore a small exported collection after revalidating each source and text."""
    if not raw or len(raw)>1_000_000:raise ValueError('Нужен JSON-файл дополнений до 1 МБ.')
    try:incoming=json.loads(raw.decode('utf-8-sig'))
    except (UnicodeError,json.JSONDecodeError) as exc:raise ValueError('Файл должен быть JSON в UTF-8.') from exc
    if not isinstance(incoming,list) or len(incoming)>20:
        raise ValueError('Ожидается список не более чем из 20 карточек.')
    previous=json.loads(UPLOADS.read_text(encoding='utf-8')) if UPLOADS.exists() else []
    known={d['id'] for d in previous}
    additions=[]
    for data in incoming:
        if not isinstance(data,dict) or not isinstance(data.get('sections'),list) or not data['sections']:
            raise ValueError('В файле есть карточка без фрагментов.')
        try:
            text=''.join(data['sections'])
            title,source,url,year,version=(data[k] for k in ('title','source','url','year','version'))
            if not all(isinstance(v,str) for v in (text,title,source,url,version)) or type(year) is not int:
                raise ValueError('Некорректные поля карточки.')
            issues=check_document(text.encode('utf-8'),'import.txt',title,source,url,year,version)
        except (KeyError,TypeError) as exc:raise ValueError('Некорректные поля карточки.') from exc
        if issues:raise ValueError('Карточка не прошла проверку: '+issues[0])
        doc_id='added_'+hashlib.sha256((url+version+text).encode()).hexdigest()[:10]
        if doc_id not in known:
            additions.append({'id':doc_id,'title':title.strip(),'source':source,'url':url,'year':year,
                              'version':version,'status':'current',
                              'sections':_sections(text)})
            known.add(doc_id)
    if additions:_save_and_reindex(previous+additions)
    return len(additions)
