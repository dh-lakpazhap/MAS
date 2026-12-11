"""Справочник по исследованиям ИИ и фибрилляции предсердий (ФП) по ЭКГ.

Интерфейс рассчитан на врача: без терминов программирования, а любой сбой
объясняется по одной схеме — что произошло, с чем связано, кто исправляет, что делать.
Технические подробности доступны через боковое меню.
"""
from contextlib import contextmanager
from datetime import date
import json
import re
import streamlit as st

import plain_language as pl
from plain_language import Problem

st.set_page_config(page_title='litrack', page_icon='◼',
                   layout='wide', initial_sidebar_state='expanded')

# Небольшая собственная дизайн-система: плотная типографика, ясная иерархия,
# без привязки к внутренней разметке виджетов Streamlit.
st.markdown('''<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=Manrope:wght@400;500;600;700;800&display=swap');
:root { --ink:#171b20; --accent:#aa3024; --paper:#f8f7f3; --line:#c9c4b8; }
html, body, [data-testid="stAppViewContainer"] { font-family:Manrope,Arial,sans-serif; }
[data-testid="stAppViewContainer"] { background:var(--paper); }
[data-testid="stSidebar"] { background:#efede7; border-right:1px solid var(--line); }
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {padding-top:1.2rem;}
[data-testid="stSidebar"] div.stButton > button {
    width:100%; justify-content:flex-start; text-align:left; border-radius:5px;
    min-height:2.55rem; font-weight:650; box-shadow:none;
}
[data-testid="stSidebar"] div.stButton > button[kind="secondary"] {
    background:transparent; border:1px solid transparent; color:var(--ink);
}
[data-testid="stSidebar"] div.stButton > button[kind="secondary"]:hover {
    background:#e4e0d7; border-color:#e4e0d7;
}
[data-testid="stSidebar"] div.stButton > button[kind="primary"] {
    background:#dfe5f8; border:1px solid #dfe5f8; color:#223b87;
}
.side-brand {font-size:1.28rem;font-weight:800;letter-spacing:-.06em;line-height:1.1;
    color:var(--ink);margin:.35rem 0 .1rem;}
.side-sub {font-size:.72rem;color:#656c75;margin-bottom:1.1rem;}
.side-group {font:600 .65rem 'IBM Plex Mono',monospace;letter-spacing:.1em;
    color:#77736e;margin:1.3rem 0 .4rem;}
.block-container { max-width:1250px; padding-top:2rem; padding-bottom:4rem; }
h1,h2,h3 { letter-spacing:-.045em; font-weight:800; color:var(--ink) !important; }
h1 { font-size:clamp(2rem,4vw,3.8rem) !important; line-height:1.04 !important; }
h2,h3 { line-height:1.17 !important; }
div[data-testid="stTabs"] button { font-weight:700; letter-spacing:-.015em; }
div[data-testid="stForm"], div[data-testid="stVerticalBlockBorderWrapper"] > div {
    border-color:var(--line) !important; border-radius:4px !important; }
div[data-testid="stMetric"] { background:#e9e5db; border-left:5px solid var(--accent);
    padding:1.1rem 1.3rem; border-radius:2px; }
div.stButton > button[kind="primary"], div[data-testid="stFormSubmitButton"] button[kind="primary"] {
    border-radius:3px; font-weight:800; }
.kicker { font:600 .72rem 'IBM Plex Mono',monospace; text-transform:uppercase;
    letter-spacing:.11em; color:var(--accent); margin:0 0 .45rem; }
.intro { font-size:1.08rem; line-height:1.65; color:#343b43; max-width:850px; }
.rule { border-top:1px solid var(--line); margin:1.4rem 0 1.1rem; }
.eyebrow { font:600 .73rem 'IBM Plex Mono',monospace; text-transform:uppercase;
    letter-spacing:.08em; color:#3e4752; margin-bottom:.45rem; }
.case-note { background:#e9e5db; border-left:3px solid var(--ink); padding:1rem 1.15rem;
    font-size:.92rem; line-height:1.55; margin:1rem 0; }
.case-note strong { display:block; margin-bottom:.28rem; }
.result-head { font:700 .78rem 'IBM Plex Mono',monospace; color:var(--accent);
    text-transform:uppercase; letter-spacing:.08em; margin:1.8rem 0 .5rem; }
.home-title {font:800 clamp(2.4rem,5vw,5.1rem) Manrope,Arial,sans-serif;
    letter-spacing:-.065em; line-height:1.05; color:var(--ink); margin:.35rem 0 .6rem;}
.home-lead {font-size:1.25rem;line-height:1.5;max-width:800px;color:#343b43;}
.section-label {font:600 .74rem 'IBM Plex Mono',monospace;letter-spacing:.12em;
    text-transform:uppercase;color:var(--accent);}
div[data-testid="stImage"] img {max-height:360px;object-fit:cover;object-position:center;
    border:1px solid var(--line);border-radius:3px;}
</style>''', unsafe_allow_html=True)


# ── Единый вывод проблем ───────────────────────────────────────────────────
def render_problem(problem: Problem, inline: bool = False):
    """Одинаково показывает любую ошибку: что / с чем связано / что делать.

    inline=True — для мест, где уже открыт раскрывающийся блок (вложенные блоки в Streamlit запрещены).
    """
    box = {'error': st.error, 'warning': st.warning, 'info': st.info}.get(problem.level, st.warning)
    parts = [f'**{problem.title}**', f'**Что произошло.** {problem.what}', f'**С чем связано:** {problem.area}']
    if problem.todo:
        parts.append('**Что делать:**\n\n' + '\n'.join(f'{i}. {t}' for i, t in enumerate(problem.todo, 1)))
    if problem.who_text:
        parts.append(f'*{problem.who_text}*')
    box('\n\n'.join(parts), icon=problem.icon)
    if problem.tech and inline:
        st.caption('Для администратора (скопируйте и отправьте):')
        st.code(pl.admin_report(problem), language=None)
        st.download_button('Скачать отчёт об ошибке', pl.admin_report(problem),
                           file_name='error_report.txt', mime='text/plain',
                           key='err_inline_'+str(id(problem)))
    elif problem.tech:
        with st.expander('Для администратора: технические подробности'):
            st.caption('Скачайте отчёт и передайте файл администратору удобным вам способом.')
            st.code(pl.admin_report(problem), language=None)
            st.download_button('Скачать отчёт об ошибке', pl.admin_report(problem),
                               file_name='error_report.txt', mime='text/plain',
                               key='err_'+str(id(problem)))


@contextmanager
def guarded(doing: str, area: str = 'unknown'):
    """Любой непредвиденный сбой внутри блока показывается как понятная карточка, а не трассировка Python."""
    try:
        yield
    except Exception as exc:  # st.rerun()/st.stop() сюда не попадают: это не Exception
        render_problem(pl.from_exception(exc, area, doing))


# ── Загрузка модулей: сбой установки показываем по-человечески ─────────────
try:
    from final_chat.harness import process, execute_skill_script, TRACE
    from final_chat.case_harness import process_case
    from final_chat.retrieval import build_index, index_exists, backend, MODEL_NAME, MODEL_REVISION, documents, chunks
    from final_chat.knowledge_base import add_document, check_document, import_documents, update_document, delete_document
    from final_chat.skills_runtime import catalog, read_skill
    from final_chat.mcp_server import TOOLS as MCP_TOOLS
    from research_pipeline import collect_candidates
    from jev_relevance import score_article, DEFAULT_MODEL
    from final_chat.settings import get_setting
    import diagnostics
except Exception as exc:
    st.subheader('litrack')
    render_problem(pl.from_exception(exc, 'install', 'запуск программы'))
    st.stop()

SOURCE_NAME = {'pubmed': 'PubMed', 'europepmc': 'Europe PMC'}
JEV_LABEL = {'relevant': 'по теме', 'unrelated': 'не по теме', 'unclear': 'неясно'}
EXAMPLES = ['Что изучали Attia по ЭКГ?', 'Что проверяли Gruwez по ЭКГ?',
            'Какой PMID у Cai?', 'Какая AUC у Attia?']

st.session_state.setdefault('dialogue', [])
st.session_state.setdefault('case_result', None)
FORM_DEFAULTS = {'form_title': '', 'form_source': 'PubMed', 'form_url': '', 'form_year': 2023,
                 'form_version': '1.0', 'form_text': '', 'form_reviewed': False}
if st.session_state.pop('reset_form', False):  # после успешного добавления форму очищаем до создания полей
    st.session_state.update(FORM_DEFAULTS)
for key, default in FORM_DEFAULTS.items():
    st.session_state.setdefault(key, default)


def safe_documents():
    try:
        return documents()
    except Exception:
        return []


max_steps = 12  # защитный лимит harness; техническая настройка не нужна посетителю


# ── Боковое меню и диалоги текущей сессии ──────────────────────────────────
PAGES=['Главная','Разбор сценария','Вопросы к исследованиям','Поиск статей',
       'Источники RAG + загрузка','Проверка работы','Журнал шагов',
       'Скиллы и MCP','Модели']
st.session_state.setdefault('page', 'Главная')
if 'dialogues' not in st.session_state:
    st.session_state.dialogues = [{'id':0, 'title':'Новый диалог',
                                   'turns':st.session_state.dialogue}]
    st.session_state.active_dialog_id = 0
    st.session_state.next_dialog_id = 1

def active_dialog():
    return next(d for d in st.session_state.dialogues
                if d['id'] == st.session_state.active_dialog_id)

def new_dialog():
    if not active_dialog()['turns']:
        st.session_state.page = 'Вопросы к исследованиям'
        return
    dialog_id = st.session_state.next_dialog_id
    st.session_state.next_dialog_id += 1
    st.session_state.dialogues.insert(0, {'id':dialog_id, 'title':'Новый диалог', 'turns':[]})
    st.session_state.active_dialog_id = dialog_id
    st.session_state.dialogue = st.session_state.dialogues[0]['turns']
    st.session_state.pop('queued_question', None)
    st.session_state.page = 'Вопросы к исследованиям'

def open_dialog(dialog_id):
    st.session_state.active_dialog_id = dialog_id
    st.session_state.dialogue = active_dialog()['turns']
    st.session_state.pop('queued_question', None)
    st.session_state.page = 'Вопросы к исследованиям'

def navigate(target):
    st.session_state.page=target

st.session_state.dialogue = active_dialog()['turns']
st.sidebar.markdown('<div class="side-brand">litrack</div>'
                    '<div class="side-sub">Исследования ИИ и ФП по ЭКГ</div>',
                    unsafe_allow_html=True)
st.sidebar.button('＋  Новый диалог', key='new_dialog', on_click=new_dialog,
                  type='primary',use_container_width=True)
st.sidebar.markdown('<div class="side-group">РАБОТА</div>',unsafe_allow_html=True)
for target,label in [('Главная','⌂  Главная'),
                     ('Вопросы к исследованиям','▣  Чат'),
                     ('Поиск статей','⌕  Поиск статей'),
                     ('Разбор сценария','▤  Разбор сценария'),
                     ('Источники RAG + загрузка','◫  База знаний')]:
    st.sidebar.button(label,key='nav_'+target,type='primary' if st.session_state.page==target else 'secondary',
                      on_click=navigate,args=(target,),use_container_width=True)
st.sidebar.markdown('<div class="side-group">ИСТОРИЯ ДИАЛОГОВ</div>',unsafe_allow_html=True)
for dialog in st.session_state.dialogues[:10]:
    title=dialog['title'][:29]+'…' if len(dialog['title'])>30 else dialog['title']
    st.sidebar.button('▢  '+title,key='dialog_'+str(dialog['id']),
                      type='primary' if st.session_state.page=='Вопросы к исследованиям'
                      and dialog['id']==st.session_state.active_dialog_id else 'secondary',
                      on_click=open_dialog,args=(dialog['id'],),use_container_width=True)
st.sidebar.caption('История хранится только в текущей сессии браузера.')
st.sidebar.markdown('<div class="side-group">СИСТЕМА</div>',unsafe_allow_html=True)
for target,label in [('Скиллы и MCP','⚙  Скиллы и MCP'),
                     ('Журнал шагов','≡  Шаги выполнения'),
                     ('Проверка работы','◉  Проверка работы'),
                     ('Модели','▧  Модели')]:
    st.sidebar.button(label,key='nav_'+target,type='primary' if st.session_state.page==target else 'secondary',
                      on_click=navigate,args=(target,),use_container_width=True)
page=st.session_state.page

# Streamlit keeps the old scroll offset when sidebar navigation reruns the same
# script. Reset the real browser scroll container only when the page changes.
if st.session_state.get('_previous_page') != page:
    st.session_state._previous_page=page
    import streamlit.components.v1 as components
    components.html(f'''<!-- {page} --><script>
      const selectors=['[data-testid="stMain"]','[data-testid="stAppViewContainer"]',
                       'section.main','html','body'];
      const reset=()=>{{for(const selector of selectors){{
        const element=window.parent.document.querySelector(selector);
        if(element) element.scrollTop=0;
      }} window.parent.scrollTo(0,0);}};
      reset(); window.requestAnimationFrame(reset); setTimeout(reset,120);
    </script>''',height=0,width=0)

PAGE_TITLES={'Разбор сценария':'Разбор сценария',
             'Вопросы к исследованиям':'Вопросы к исследованиям',
             'Поиск статей':'Поиск публикаций',
             'Источники RAG + загрузка':'Источники и база знаний',
             'Проверка работы':'Проверка работы',
             'Журнал шагов':'Журнал шагов',
             'Скиллы и MCP':'Скиллы и MCP-инструменты',
             'Модели':'Модели приложения'}
if page!='Главная':
    st.markdown('<div class="section-label">LITRACK / ИССЛЕДОВАНИЯ</div>',unsafe_allow_html=True)
    st.header(PAGE_TITLES[page])

docs_now = safe_documents()
current_docs = [d for d in docs_now if d.get('status') == 'current']


checks = []  # данные проверки нужны для подсказки первого запуска
with guarded('проверка состояния системы'):
    health = st.session_state.get('health')
    checks = health['checks'] if health else diagnostics.quick_checks(safe_documents, index_exists, backend())
    level, headline = diagnostics.summary(checks)
    required_fail=[c for c in checks if c['status']==diagnostics.FAIL and not c['optional']]
    if required_fail and page in ('Главная','Проверка работы'):
        st.error('Часть поиска пока недоступна. Откройте «Проверка работы» в боковом меню: '
                 'там указано, что исправить. Названия проблем: '
                 + ', '.join(c['label'] for c in required_fail) + '.')

first_run = any(c['key'] == 'index' and c['status'] != diagnostics.OK for c in checks)

if page == 'Главная':
    st.markdown('<div class="section-label">МУЛЬТИАГЕНТНЫЙ СПРАВОЧНИК / 2026</div>',unsafe_allow_html=True)
    st.markdown('<div class="home-title">litrack</div>',unsafe_allow_html=True)
    st.markdown('<p class="home-lead">Исследования ИИ для выявления фибрилляции предсердий по ЭКГ: '
                'проверенные фрагменты, поиск новых публикаций и прозрачные шаги проверки.</p>',unsafe_allow_html=True)
    st.caption('Учебный справочник. Не анализирует запись ЭКГ и не принимает решений о диагнозе или лечении.')
    a,b,c=st.columns(3)
    a.button('Разобрать сценарий →',use_container_width=True,
             on_click=navigate,args=('Разбор сценария',))
    b.button('Задать вопрос →',use_container_width=True,
             on_click=navigate,args=('Вопросы к исследованиям',))
    c.button('Найти статьи →',use_container_width=True,
             on_click=navigate,args=('Поиск статей',))

# ── ③ Вопросы по базе ──────────────────────────────────────────────────────
def render_turn(number: int, turn: dict):
    with st.chat_message('user'):
        st.write(turn['question'])
    with st.chat_message('assistant'):
        if turn.get('stop_reason'):
            render_problem(pl.from_stop(turn, max_steps))
        elif turn['answer'] == 'нет в базе':
            render_problem(pl.from_no_answer(turn, threshold))
        else:
            st.markdown(pl.humanize_citations(turn['answer'], turn['found']))
            cited = set(re.findall(r'\[([a-z0-9_]+-\d{2})\]', turn['answer']))
            used = {f['id']: f for f in turn['found'] if f['id'] in cited}
            for f in used.values():
                st.markdown(f"📄 **Источник:** {pl.short_title(f['title'])} · {f['source']} · {f['year']} · "
                            f"[открыть публикацию ↗]({f['url']})")
            st.caption('Ответ — дословное предложение из проверенной карточки. Числа и коды берутся только из '
                       'таблицы показателей и не вычисляются моделью.')
        steps = pl.describe_steps(turn.get('trace', []))
        if steps:
            with st.expander('Как получен этот результат (шаги проверки)'):
                for s in steps:
                    st.markdown(f"{'✅' if s['ok'] else '⛔'} {s['label']}" + (f" — {s['note']}" if s['note'] else ''))
        if turn.get('found'):
            with st.expander(f"Найденные фрагменты статей · {len(turn['found'])}"):
                st.caption('«Сходство» — косинусная оценка близости текста вопроса и фрагмента от 0 до 1. '
                           'Устаревшие редакции показываются для сравнения, но в ответе не используются.')
                for f in turn['found']:
                    status = 'устарела — не используется в ответе' if f['status'] == 'obsolete' else 'действует'
                    part = f['id'].rsplit('-', 1)[-1].lstrip('0') or '0'
                    st.markdown(f"**{pl.short_title(f['title'])}** · ID `{f['id']}` · фрагмент {part} · "
                                f"версия {f['version']} · сходство {f['similarity']:.2f} · {status}")
                    st.write(f['text'])
                    st.markdown(f"[Открыть публикацию ↗]({f['url']})")
        if turn.get('candidates'):
            cand = turn['candidates']
            with st.expander('Новые статьи по теме из PubMed и Europe PMC (не проверены, в ответах не используются)'):
                st.caption('Это кандидаты для базы знаний. Чтобы чат начал по ним отвечать, их нужно проверить '
                           'и добавить в разделе «Источники RAG + загрузка».')
                for item in cand['items']:
                    st.markdown(f"- {item.get('title', 'Без названия')}" + (f" — [открыть ↗]({item['url']})" if item.get('url') else ''))
                for source, message in cand['errors'].items():
                    render_problem(pl.from_source_error(source, message, (cand.get('error_details') or {}).get(source)), inline=True)


if page == 'Вопросы к исследованиям':
    st.markdown('Задайте вопрос об исследованиях. Ответ даётся **только из проверенных карточек базы знаний** и всегда '
                'указывает источник. Если подходящего источника нет, справочник так и скажет.')
    with st.expander('Как подбираются фрагменты · настройки поиска'):
        st.write('Программа сравнивает **текст вашего вопроса** с **текстом каждого фрагмента статьи**. '
                 'Косинусное сходство — оценка близости этих текстов от 0 до 1. '
                 'Оно не оценивает состояние пациента и не сравнивает ЭКГ.')
        threshold = st.slider('Минимальное сходство текстов', 0.0, 1.0, 0.16, 0.01,
                              help='При 0 будут видны и слабые совпадения. Более высокий порог оставляет меньше фрагментов.')
        top_k = st.slider('Сколько фрагментов показать', 1, 10, 6)
        st.caption('После вопроса откройте «Найденные фрагменты статей»: там видны оценки, ID и версии. '
                   'Устаревшие фрагменты не используются для ответа.')
    st.caption('Примеры — нажмите, чтобы задать вопрос:')
    cols = st.columns(len(EXAMPLES))
    for i, (col, example) in enumerate(zip(cols, EXAMPLES)):
        if col.button(example, key=f'example_{i}', use_container_width=True):
            st.session_state.queued_question = example

    for number, turn in enumerate(st.session_state.dialogue):
        render_turn(number, turn)

    typed = st.chat_input('Вопрос по исследованиям фибрилляции предсердий и ЭКГ')
    question = typed or st.session_state.pop('queued_question', None)
    if question:
        wait = ('Ищем ответ в проверенных карточках…' +
                (' Первый вопрос дольше обычного: программа один раз готовит поиск (нужен интернет).' if first_run else ''))
        with st.spinner(wait):
            try:
                response = process(question, top_k=top_k, min_similarity=threshold, max_steps=max_steps)
            except Exception as exc:  # на случай сбоя вне контролируемых шагов
                response = {'answer': None, 'stop_reason': 'tool_error', 'stop_step': None, 'pending_tool': None,
                            'found': [], 'trace': [], 'error': pl.snapshot(exc), 'failed_tool': ''}
        dialog=active_dialog()
        dialog['turns'].append({'question': question, **response})
        if dialog['title']=='Новый диалог':
            dialog['title']=question.strip() or 'Новый диалог'
        st.rerun()
    if st.session_state.dialogue and st.button('Очистить диалог'):
        active_dialog()['turns'].clear()
        active_dialog()['title']='Новый диалог'
        st.rerun()


# ── Отдельный вымышленный случай, без ввода личности пациента ───────────────
if page == 'Разбор сценария':
    st.markdown('<div class="eyebrow">01 / разбор</div>', unsafe_allow_html=True)
    st.write('Заполните вымышленную карточку. Сервис покажет связанные публикации и сумму факторов '
             'по шкале CHA₂DS₂-VA, если фибрилляция предсердий уже подтверждена.')
    factor_labels = {
        'heart_failure':'Сердечная недостаточность',
        'hypertension':'Артериальная гипертензия',
        'diabetes':'Сахарный диабет',
        'prior_stroke_tia':'Перенесённый инсульт, ТИА или системная эмболия',
        'vascular_disease':'Сосудистое заболевание',
    }
    answers={'Неизвестно':None,'Нет':False,'Да':True}
    with st.form('synthetic_case'):
        st.markdown('#### 1. Контекст')
        left, right = st.columns(2, gap='large')
        with left:
            age=st.number_input('Возраст, лет',min_value=18,max_value=110,value=68,step=1)
            documented=st.checkbox('ФП подтверждена ранее',value=True,
                                   help='Отметьте только если диагноз уже установлен в вымышленном сценарии.')
            ecg=st.selectbox('Что известно об ЭКГ?',
                             ['ЭКГ в синусовом ритме','ФП зарегистрирована на ЭКГ'],
                             help='Влияет на подбор статьи для чтения, но не на балл шкалы.')
        with right:
            symptoms=st.multiselect('Указанные симптомы',
                                    ['Без жалоб','Ощущение перебоев или учащённого сердцебиения','Утомляемость',
                                     'Боль в груди','Обморок','Выраженная одышка'],
                                    default=['Ощущение перебоев или учащённого сердцебиения'],
                                    help='Тревожный признак остановит сценарий до расчёта.')
            symptom_text=st.text_area('Или опишите признаки своими словами',max_chars=300,
                                      help='Только вымышленный случай. Понятные слова станут общими ключевыми словами поиска; исходный текст не отправляется наружу.')
            find_case_articles=st.checkbox('Найти новые статьи по распознанным признакам',value=False,
                                           help='После проверки сценария PubMed и Europe PMC получат только общие ключевые слова на английском; статьи останутся кандидатами.')
            st.markdown('<div class="case-note"><strong>Что произойдёт дальше</strong>'
                        'Поиск подберёт фрагменты публикаций по контексту ЭКГ. '
                        'Сумму рассчитает отдельный инструмент по установленным факторам; '
                        'жалобы и анализы не превращаются в диагноз.</div>',unsafe_allow_html=True)
        st.markdown('<div class="rule"></div>',unsafe_allow_html=True)
        st.markdown('#### 2. Установленные факторы')
        st.caption('Для каждого фактора выберите «Да» только если он уже подтверждён в сценарии. '
                   '«Неизвестно» остановит расчёт.')
        factors={}
        factor_cols=st.columns(2,gap='large')
        for i,(key,label) in enumerate(factor_labels.items()):
            with factor_cols[i%2]:
                choice=st.selectbox(label,list(answers),index=2 if key=='hypertension' else 1,
                                    help='Установленное состояние; не выводится из жалобы или анализа.')
                factors[key]=answers[choice]
        st.markdown('<div class="rule"></div>',unsafe_allow_html=True)
        with st.expander('Добавить лабораторные показатели · только для описания случая'):
            lab_left,lab_right=st.columns(2)
            hba1c=lab_left.number_input('HbA1c, %',min_value=3.0,max_value=20.0,value=5.8,step=0.1)
            egfr=lab_right.number_input('рСКФ, мл/мин/1,73 м²',min_value=1,max_value=150,value=80,step=1)
            st.caption('Эти значения не интерпретируются и не участвуют в расчёте.')
        synthetic=st.checkbox('Подтверждаю: данные полностью вымышлены, сведений реального пациента нет')
        submit_case=st.form_submit_button('Показать разбор',type='primary',use_container_width=True)
    if submit_case:
        payload={'synthetic_confirmed':synthetic,'age':int(age),'af_documented':documented,
                 'ecg_context':'sinus' if ecg.startswith('ЭКГ в синусовом') else 'recorded_af',
                 'symptoms':symptoms,'symptom_text':symptom_text,
                 'find_articles':find_case_articles,**factors}
        with st.spinner('Проверяем сценарий и подбираем источники…'):
            st.session_state.case_result=process_case(payload)
        st.session_state.case_context={'Возраст':int(age),'Контекст ЭКГ':ecg,
                                       'Симптомы':', '.join(symptoms) if symptoms else 'не указаны',
                                       'HbA1c, %':hba1c,'рСКФ, мл/мин/1,73 м²':egfr}
    result=st.session_state.case_result
    if result:
        st.markdown('<div class="result-head">Результат / клинический сценарий</div>',unsafe_allow_html=True)
        if result['stop_reason']:
            reason=result['stop_reason']
            messages={'red_flag':('Обнаружен тревожный признак',
                                  'Разбор остановлен до расчёта; ответ по этому случаю не формируется.'),
                      'outside_scope':('Сценарий вне рамок справочника',
                                       'Нужны полностью вымышленные данные и уже подтверждённая ФП.'),
                      'missing_data':('Не хватает установленных факторов',
                                      'Уточните отмеченные как «Неизвестно» факторы или оставьте сценарий без расчёта.'),
                      'tool_error':('Не удалось получить результат', 'Попробуйте ещё раз или проверьте состояние системы.'),
                      'no_grounding':('Нет проверенной основы для расчёта', 'Проверьте доступность базы знаний.'),
                      'awaiting_human_approval':('Ожидается разрешение', 'Расчёт приостановлен по настройкам доступа.')}
            title,detail=messages.get(reason,('Разбор остановлен','Расчёт не выполнен.'))
            st.warning(f'**{title}.** {detail}')
            st.caption(f"Контрольный шаг: {result['stop_step']} · причина: {reason} · проверка: {result['failed_tool']}.")
        else:
            score_col,explain_col=st.columns([1,2],gap='large')
            score_col.metric('CHA₂DS₂-VA · сумма факторов',result['score']['score'])
            with explain_col:
                st.markdown('**Что означает результат**')
                st.write('Это сумма введённых факторов по таблице ESC/EACTS 2024. '
                         'Она не является диагнозом, индивидуальным прогнозом или решением о лечении.')
                st.caption('Вычислено локальным инструментом. Состав шкалы: ESC/EACTS 2024, таблица 10.')
            with st.expander('Что такое ESC / EACTS и зачем здесь эта таблица?'):
                st.write('ESC — Европейское общество кардиологов; EACTS — Европейская ассоциация кардиоторакальной хирургии. '
                         'В справочнике использована краткая учебная карточка положения рекомендаций 2024 года: '
                         '`esc2024-01` описывает шкалу, `esc2024-02` — её ограничения. Баллы считает MCP-инструмент.')
            normalized=result.get('normalized',{})
            st.caption('Распознаны признаки: '+(', '.join(normalized.get('labels',[])) or 'нет')+
                       ' · поисковые слова: '+(', '.join(normalized.get('terms',[])) or 'нет'))
            if normalized.get('unrecognized'):
                st.info('Часть свободного описания не распознана и не вошла в поисковый запрос.')
            st.markdown('#### Как сложилась сумма')
            rows=[{'Фактор':factor_labels.get(key,'Возрастная группа'), 'Баллы (MCP)':points}
                  for key,points in result['score']['components'].items()]
            st.dataframe(rows,hide_index=True,use_container_width=True)
            st.markdown('#### Что почитать по этому контексту ЭКГ')
            st.markdown(pl.humanize_citations(result['answer'],result['found']))
            with st.expander('Источники: ссылки, редакции и найденные фрагменты'):
                for f in result['found']:
                    st.markdown(f"**{pl.short_title(f['title'])}** · {f['source']} · {f['year']} · "
                                f"[открыть источник ↗]({f['url']})")
                    st.caption(f"Фрагмент {f['id']} · версия {f['version']} · сходство {f['similarity']:.2f}")
                    st.write(f['text'])
            with st.expander('Введённый контекст · без медицинской интерпретации'):
                st.table([{'Поле':key,'Введено':str(value)}
                          for key,value in st.session_state.get('case_context',{}).items()])
            if result.get('candidates'):
                with st.expander('Новые публикации по признакам · ещё не проверены',expanded=True):
                    for item in result['candidates']['items']:
                        st.markdown(f"- {item.get('title','Без названия')} · [открыть ↗]({item.get('url','#')})")
                    for source,message in result['candidates']['errors'].items():
                        render_problem(pl.from_source_error(source,message),inline=True)
                    st.caption('Кандидаты не используются в ответе до ручной проверки и добавления в RAG.')
        with st.expander('Журнал проверок · технические шаги'):
            st.json(result['trace'])


# ── ① Найти статьи ─────────────────────────────────────────────────────────
def prepare_draft(item: dict):
    """Кнопка «Подготовить для базы»: переносит данные статьи в раздел загрузки."""
    source = 'PubMed' if item.get('source') == 'pubmed' else 'Europe PMC'
    year = str(item.get('published') or '')[:4]
    st.session_state.form_title = item.get('title', '')
    st.session_state.form_source = source
    st.session_state.form_url = item.get('url', '')
    if year.isdigit():
        st.session_state.form_year = int(year)
    st.session_state.form_text = item.get('abstract', '')
    st.session_state.form_reviewed = False
    st.session_state.flash_search = 'Статья подготовлена: данные перенесены в раздел «Источники RAG + загрузка».'
    st.session_state.flash_base = ('Данные статьи перенесены в форму ниже. Проверьте год, сократите текст '
                                   'до краткой выжимки и подтвердите сверку с публикацией.')


def render_search_result(result: dict):
    found = result['found']
    stats = found.get('stats', {})
    st.markdown('##### Ответ источников')
    cols = st.columns(2)
    for col, source in zip(cols, ('pubmed', 'europepmc')):
        with col:
            if source in found['errors']:
                render_problem(pl.from_source_error(source, found['errors'][source],
                                                    (found.get('error_details') or {}).get(source),result.get('timeout',30)))
            else:
                received = stats.get(source, {}).get('received', 0)
                st.success(f'{SOURCE_NAME[source]}: ответил, получено публикаций — {received}', icon='✅')
    if not found['items']:
        if not found['errors']:
            render_problem(pl.from_empty_search(found, result['from'], result['to'], result['rows']))
        return
    st.markdown(f"##### Найдено статей с аннотацией: {len(found['items'])}")
    st.caption('Дубликаты из двух источников объединены. Это только кандидаты: в ответах чата они не участвуют, '
               'пока вы не проверите и не добавите их в базу знаний.')
    for idx, item in enumerate(found['items']):
        with st.container(border=True):
            st.markdown(f"**{item.get('title') or 'Без названия'}**")
            meta = [SOURCE_NAME.get(s, s) for s in item.get('found_in', [])]
            line = 'Найдено в: ' + ', '.join(meta)
            if item.get('authors'):
                line += ' · ' + item['authors'][:120] + ('…' if len(item['authors']) > 120 else '')
            if item.get('published'):
                line += ' · ' + str(item['published'])
            st.caption(line)
            if 'jev' in item:
                score = item['jev']
                prob = score['probabilities'].get('relevant')
                st.markdown(f"🤖 **Оценка Jev:** {JEV_LABEL.get(score['choice'], score['choice'])}"
                            + (f' (вероятность «по теме» — {prob:.0%})' if isinstance(prob, (int, float)) else ''))
                st.caption('Это оценка темы статьи, а не клиническая оценка. Статья остаётся в списке при любом результате.')
            if 'jev_error' in item:
                render_problem(item['jev_error'])
            with st.expander('Аннотация'):
                st.write(item.get('abstract', ''))
            link_col, draft_col = st.columns([1, 1])
            if item.get('url'):
                link_col.markdown(f"[Открыть публикацию ↗]({item['url']})")
            draft_col.button('➕ Подготовить для базы знаний', key=f'draft_{idx}', on_click=prepare_draft, args=(item,))


if page == 'Поиск статей':
    st.markdown('Поиск новых статей сразу в **PubMed** и **Europe PMC**. Найденное — это **кандидаты**: сначала их '
                'нужно прочитать и при необходимости добавить в базу знаний в разделе «Источники RAG + загрузка».')
    if st.session_state.get('flash_search'):
        st.toast(st.session_state.pop('flash_search'), icon='➡️')
    has_jev_key = bool(get_setting('TYPESAFE_API_KEY'))
    with st.form('search_form'):
        topic = st.text_input('Ключевые слова (на английском, как в PubMed)', value='atrial fibrillation ECG deep learning',
                              help='Укажите хотя бы «atrial fibrillation» или «ECG». Недостающий термин добавляется автоматически, чтобы поиск оставался в теме.')
        c1, c2, c3 = st.columns(3)
        from_date = c1.date_input('Опубликованы с', date(2020, 1, 1))
        to_date = c2.date_input('по', date.today())
        rows = c3.slider('Статей из каждого источника', 1, 10, 5)
        search_timeout=st.slider('Ожидать каждый источник, секунд',10,60,30,5,
                                 help='Общий предел ожидания двух параллельных источников. Один может ответить, даже если второй превысил лимит.')
        jev_enabled = st.checkbox('Оценить, относятся ли первые 5 статей к теме (Jev)', disabled=not has_jev_key,
                                  help='Необязательная подсказка. Нужен ключ TYPESAFE_API_KEY.')
        if not has_jev_key:
            st.caption('Функция Jev не подключена — это нормально, поиск работает и без неё.')
        go = st.form_submit_button('🔎 Найти статьи', type='primary')

    if go:
        problems = pl.validate_search(topic, from_date, to_date, rows)
        if problems:
            for p in problems:
                render_problem(p)
            st.session_state.pop('search_result', None)
        else:
            with guarded('поиск статей', 'search'):
                # Add the missing fixed-scope term before sending to the two agents.
                scoped=topic.strip()
                if not re.search(r'atrial fibrillation|фибрилляц',scoped,re.I):scoped+=' atrial fibrillation'
                if not re.search(r'ecg|экг|electrocardiogram',scoped,re.I):scoped+=' ECG'
                with st.spinner(f'Ждём ответ PubMed и Europe PMC (до {search_timeout} секунд)…'):
                    found = collect_candidates(scoped, rows=rows, date_from=from_date, date_to=to_date,
                                               timeout=search_timeout)
                if jev_enabled:
                    for item in found['items'][:5]:
                        try:
                            item['jev'] = score_article(item)
                        except Exception as exc:
                            item['jev_error'] = pl.from_exception(exc, 'jev', 'оценка статьи через Jev')
                st.session_state.search_result = {'found': found, 'topic': scoped, 'from': from_date,
                                                  'to': to_date, 'rows': rows,'timeout':search_timeout}
    with guarded('показ результатов поиска', 'search'):
        if st.session_state.get('search_result'):
            res = st.session_state.search_result
            st.caption(f"Запрос: {res['topic']} · {res['from']:%d.%m.%Y} – {res['to']:%d.%m.%Y}")
            render_search_result(res)
    if has_jev_key:
        with st.expander('Дополнительно: проверить подключение Jev'):
            if st.button('Проверить подключение Jev'):
                try:
                    smoke = score_article({'title': 'AI for atrial fibrillation from ECG',
                                           'abstract': 'Synthetic test text about an AI method for ECG rhythm analysis.'})
                    st.success(f"Jev ответил. Модель: {smoke['model']}; выбор: {JEV_LABEL.get(smoke['choice'], smoke['choice'])}")
                    st.caption('Это проверка связи на вымышленном тексте, а не оценка качества на реальных статьях.')
                except Exception as exc:
                    render_problem(pl.from_exception(exc, 'jev', 'проверка подключения Jev'), inline=True)


# ── ② База знаний ──────────────────────────────────────────────────────────
if page == 'Источники RAG + загрузка':
    if st.session_state.get('flash_base'):
        st.success(st.session_state.pop('flash_base'))
    st.write('Здесь лежат фрагменты, по которым отвечает справочный чат. Новые статьи из PubMed и Europe PMC '
             'сами сюда не попадают: проверьте публикацию и добавьте собственную короткую выжимку.')
    active=[doc for doc in docs_now if doc.get('status')=='current']
    obsolete_docs=[doc for doc in docs_now if doc.get('status')=='obsolete']
    st.caption(f'Сейчас доступно: {len(active)} действующих карточек, '
               f'{sum(len(d["sections"]) for d in active)} фрагментов для ответов. '
               f'{len(obsolete_docs)} устаревшая редакция видна только для проверки поиска.')

    st.markdown('### Добавить свой источник в RAG')
    st.info('Загрузите **.txt или .md** с короткой проверенной выжимкой статьи об ИИ, ФП и ЭКГ (до 4000 символов). '
            'Можно также вставить текст ниже. Укажите ссылку на эту статью в PubMed или Europe PMC. '
            'После добавления приложение создаст фрагменты и обновит поиск; они появятся в списке ниже.')
    st.caption('На публичном Streamlit-хостинге добавления хранятся в локальном файле приложения и могут исчезнуть '
               'после перезапуска или пересборки. Для постоянного корпуса внесите проверенную карточку в репозиторий.')
    with st.form('add_document'):
        file = st.file_uploader('Выберите файл с выжимкой · .txt / .md, UTF-8, до 4000 символов', type=['txt', 'md'],
                                help='Если выбран файл, он используется вместо текста в поле ниже.')
        if file:
            st.caption(f'Выбран файл: {file.name} · {len(file.getvalue())} байт. '
                       'Текстовое поле ниже в этом случае не используется.')
        text = st.text_area('Или вставьте краткую выжимку', key='form_text', height=150,
                            help='Упомяните фибрилляцию предсердий и ЭКГ; минимум 80 символов. '
                                 'Не вставляйте данные реального пациента.')
        title = st.text_input('Название публикации', key='form_title')
        source = st.selectbox('Где опубликовано', ['PubMed', 'Europe PMC'], key='form_source')
        url = st.text_input('Ссылка на статью в выбранном источнике', key='form_url',
                            help='Адрес должен начинаться с pubmed.ncbi.nlm.nih.gov или europepmc.org.')
        left, right = st.columns(2)
        year = left.number_input('Год публикации', 1900, 2100, step=1, key='form_year')
        version = right.text_input('Редакция вашей выжимки', key='form_version',
                                   help='Например 1.0. При исправлении текста укажите новую редакцию.')
        reviewed = st.checkbox('Сверила текст со статьёй; данных пациентов в нём нет', key='form_reviewed')
        submitted = st.form_submit_button('Добавить и обновить RAG', type='primary')
    if submitted:
        raw = file.getvalue() if file else text.strip().encode('utf-8')
        filename = file.name if file else 'pasted.txt'
        issues = check_document(raw, filename, title, source, url, int(year), version)
        if not reviewed:
            issues.append('Поставьте отметку о сверке текста с публикацией.')
        if issues:
            st.error('**Материал пока нельзя добавить.** Нужно исправить:\n\n'
                     + '\n'.join(f'- {i}' for i in issues) + '\n\n**С чем связано:** ' + pl.AREA['base'], icon='⛔')
        else:
            with guarded('добавление материала в базу', 'base'):
                with st.spinner('Разбиваем материал на фрагменты и обновляем поиск…'):
                    item = add_document(raw, filename, title, source, url, int(year), version)
                st.session_state.flash_base = (f"Добавлено: {item['title']} · фрагментов: {len(item['sections'])}. "
                                               'Они доступны в этом разделе и в ответах на вопросы по теме.')
                st.session_state.reset_form = True
                st.rerun()

    with st.expander('Сохранить или восстановить мои добавления'):
        additions=[d for d in docs_now if d['id'].startswith('added_')]
        st.write('Если приложение перезапустится на публичном хостинге, локальные добавления могут исчезнуть. '
                 'Сохраните файл у себя и при необходимости загрузите его сюда снова.')
        if additions:
            st.download_button('Скачать мои добавления · JSON',
                               json.dumps(additions,ensure_ascii=False,indent=2),
                               file_name='rag_sources_backup.json',mime='application/json')
        else:st.caption('Пока нет добавленных вами источников.')
        with st.form('restore_sources'):
            backup=st.file_uploader('Восстановить файл rag_sources_backup.json',type=['json'])
            confirmed=st.checkbox('Это мой файл с проверенными публикациями; в нём нет данных пациентов')
            restore=st.form_submit_button('Восстановить источники')
        if restore:
            if not backup:st.warning('Выберите ранее сохранённый JSON-файл.')
            elif not confirmed:st.warning('Подтвердите проверку публикаций и отсутствие данных пациентов.')
            else:
                try:
                    count=import_documents(backup.getvalue())
                    st.session_state.flash_base=f'Восстановлено новых карточек: {count}. Поиск обновлён.'
                    st.rerun()
                except ValueError as exc:st.error(str(exc))
                except Exception as exc:render_problem(pl.from_exception(exc,'base','восстановление источников'))

    st.markdown('### Все фрагменты в RAG')
    st.caption('Нажмите на источник, чтобы увидеть текст каждого фрагмента, его ID и редакцию. '
               'Устаревший фрагмент может находиться поиском, но не используется в ответах.')
    with guarded('показ базы знаний', 'base'):
        for doc in docs_now:
            obsolete = doc['status'] == 'obsolete'
            uploaded = doc['id'].startswith('added_')
            status='устарел' if obsolete else 'добавлен вами' if uploaded else 'включён в базу'
            with st.expander(f"{pl.short_title(doc['title'])} · {doc['year']} · {status} · "
                             f"{len(doc['sections'])} фрагм."):
                st.markdown(f"**Источник:** {doc['source']} · **редакция:** {doc['version']} · "
                            f"[открыть статью ↗]({doc['url']})")
                if obsolete:st.warning('Эта редакция исключена из ответов.')
                for number, section in enumerate(doc['sections'], 1):
                    st.markdown(f"**ID `{doc['id']}-{number:02d}`** · версия {doc['version']}")
                    st.write(section)
                if uploaded:
                    st.caption('Эта карточка редактируется только вами здесь. Сверяйте текст с публикацией: наличие ссылки не доказывает соответствие выжимки статье.')
                    with st.form('edit_'+doc['id']):
                        edited_title=st.text_input('Название',value=doc['title'])
                        edited_source=st.selectbox('Источник',['PubMed','Europe PMC'],
                                                   index=['PubMed','Europe PMC'].index(doc['source']))
                        edited_url=st.text_input('Ссылка',value=doc['url'])
                        edited_year=st.number_input('Год',1900,2100,value=doc['year'])
                        edited_version=st.text_input('Новая версия',value=doc['version']+'.1')
                        edited_text=st.text_area('Исправленная выжимка',value=''.join(doc['sections']),height=150)
                        confirmed_edit=st.checkbox('Сверила исправленный текст со статьёй; данных пациентов нет')
                        save_edit=st.form_submit_button('Сохранить новую редакцию')
                    if save_edit:
                        if not confirmed_edit:st.warning('Подтвердите сверку текста со статьёй.')
                        else:
                            try:
                                update_document(doc['id'],edited_text.encode('utf-8'),edited_title,edited_source,
                                                edited_url,int(edited_year),edited_version)
                                st.session_state.flash_base='Редакция сохранена; фрагменты и поисковый индекс обновлены.'
                                st.rerun()
                            except ValueError as exc:st.error(str(exc))
                            except Exception as exc:render_problem(pl.from_exception(exc,'base','изменение карточки'))
                    with st.form('delete_'+doc['id']):
                        confirmed_delete=st.checkbox('Удалить эту добавленную карточку и её фрагменты из поиска')
                        delete=st.form_submit_button('Удалить карточку')
                    if delete:
                        if not confirmed_delete:st.warning('Подтвердите удаление этой карточки.')
                        else:
                            try:
                                delete_document(doc['id'])
                                st.session_state.flash_base='Карточка удалена из базы и поискового индекса.'
                                st.rerun()
                            except Exception as exc:render_problem(pl.from_exception(exc,'base','удаление карточки'))


# ── Для разработчика ───────────────────────────────────────────────────────
if page in ('Проверка работы','Журнал шагов','Скиллы и MCP','Модели'):
    if page == 'Проверка работы':
        st.write('Проверки показывают конкретную проблему и действие для её устранения. '
                 'Подключение PubMed и Europe PMC проверяется по кнопке; обычный чат по готовой базе может работать без них.')
        if st.button('Проверить интернет и модель ответа'):
            with st.spinner('Проверяем подключения…'):
                st.session_state.health={'checks':diagnostics.full_checks(safe_documents,index_exists,backend())}
            st.rerun()
        if st.button('Создать или обновить поиск по базе',help='Нужно после изменения фрагментов или при ошибке поиска.'):
            with st.spinner('Создаём поисковую базу; при первом запуске загружается модель…'):
                try:st.success(f'Готово: {build_index()["fragments"]} фрагментов.')
                except Exception as exc:render_problem(pl.from_exception(exc,'retrieval','создание поиска'))
        visible_checks=(st.session_state.get('health') or {}).get('checks') or checks
        for check in visible_checks:
            if check['optional'] and check['status'] in (diagnostics.OK,diagnostics.OFF):
                continue
            with st.container(border=True):
                st.markdown(f"**{diagnostics.ICON[check['status']]} {check['label']}**")
                st.write(check['detail'])
                if check['status'] in (diagnostics.WARN,diagnostics.FAIL):
                    for action in check['todo']:st.markdown(f'- **Что сделать:** {action}')
                st.caption(check['purpose'])
    if page == 'Журнал шагов':
        st.write('Журнал показывает, какие шаги выполняла программа. Тексты вопросов и фрагментов в журнал не записываются.')
        if st.session_state.dialogue:
            last = st.session_state.dialogue[-1]
            st.markdown('**Последний вопрос — шаги:**')
            for s in pl.describe_steps(last.get('trace', [])):
                st.markdown(f"{'✅' if s['ok'] else '⛔'} {s['label']}" + (f" — {s['note']}" if s['note'] else ''))
            with st.expander('Сырой журнал последнего вопроса (JSON)'):
                st.json(last['trace'])
        else:
            st.caption('Пока не было вопросов.')
        if st.session_state.case_result:
            with st.expander('Шаги последнего разбора'):
                st.json(st.session_state.case_result['trace'])
        with guarded('чтение журнала', 'unknown'):
            if TRACE.exists():
                lines = TRACE.read_text(encoding='utf-8').splitlines()
                st.caption(f'Записей в локальном журнале: {len(lines)}')
                with st.expander('Последние 30 записей (JSONL)'):
                    st.code('\n'.join(lines[-30:]), language='json')
                st.download_button('Скачать журнал целиком', '\n'.join(lines) + '\n', 'trace.jsonl', 'application/x-ndjson')
    if page == 'Скиллы и MCP':
        st.write('Скилл — инструкция в `SKILL.md`: когда применять навык, какие шаги выполнить и что запрещено. '
                 'MCP — отдельный локальный сервер, который возвращает точные идентификаторы, строки таблиц и баллы. '
                 'Harness разрешает вызовы и показывает их в журнале.')
        st.subheader('Два скилла')
        with guarded('показ справочных скриптов', 'skills'):
            for skill in catalog():
                with st.expander(skill['name'] + ' · инструкция'):
                    st.write('Назначение:', skill['description'])
                    st.code(read_skill(skill['name'], 2), language='markdown')
            st.caption('Детерминированные справочники находятся в scripts/ каждого скилла; '
                       'их запуск требует ручного разрешения по policy.json.')
            if st.button('Запросить запуск справочника показателей'):
                st.session_state.script_result = execute_skill_script('study-metrics', 'types.py', 'auc')
            if 'script_result' in st.session_state:
                info = st.session_state.script_result
                if info['stop_reason'] == 'awaiting_human_approval':
                    st.warning('Ожидается ваше разрешение на запуск.')
                    if st.button('Разрешить один запуск'):
                        st.session_state.script_result = execute_skill_script('study-metrics', 'types.py', 'auc', approved=True)
                        st.rerun()
                elif info['stop_reason']:
                    render_problem(pl.from_stop(info))
                else:
                    st.success('Результат: ' + info['result'])
        st.subheader('Локальный MCP-сервер')
        st.write('`python -m final_chat.mcp_server` обслуживает три инструмента по stdio. '
                 'Значения возвращает сервер из проверенной таблицы; языковая модель их не вычисляет.')
        descriptions={
            'study_identifier':'PMID, DOI и год статьи из карточек Attia, Cai или Gruwez.',
            'study_metric':'Показатель и строка учебной таблицы по выбранной работе.',
            'calculate_cha2ds2_va':'Сумма подтверждённых факторов вымышленного сценария и строка шкалы.',
        }
        st.table([{'Инструмент':name,'Что возвращает':descriptions[name]}
                  for name in MCP_TOOLS])
        st.caption('На экране «Разбор сценария» вызывается calculate_cha2ds2_va. '
                   'Вопросы о PMID и AUC вызывают study_identifier и study_metric; '
                   'их имена видны в «Журнале шагов».')
        if st.button('Показать вызовы двух MCP-инструментов'):
            with st.spinner('Ищем проверенные фрагменты и вызываем сервер через harness…'):
                st.session_state.mcp_demo=[
                    process('Какой PMID у Cai по ЭКГ?',top_k=10,min_similarity=0,max_steps=max_steps),
                    process('Какая AUC у Attia по ЭКГ?',top_k=10,min_similarity=0,max_steps=max_steps),
                ]
        for item in st.session_state.get('mcp_demo',[]):
            if item.get('stop_reason'):
                render_problem(pl.from_stop(item,max_steps))
            else:
                st.write(item['answer'])
                for event in item['trace']:
                    if event['tool'] in MCP_TOOLS:
                        st.json(event)
    if page == 'Модели':
        st.write('**Поиск по смыслу:** Sentence-Transformers, ' + MODEL_NAME + ' @ ' + MODEL_REVISION + '.')
        st.write('**Формулировка ответа:** ' + (f"Ollama {get_setting('OLLAMA_MODEL')} (выбор цитаты)"
                                                if get_setting('OLLAMA_MODEL') else 'без языковой модели: дословное предложение из источника.'))
        st.write('**Оценка статей (необязательно):** Jev ' + get_setting('JEV_MODEL', DEFAULT_MODEL) + '.')
