"""Перевод технических сбоев на язык, понятный врачу, а не программисту.

Модуль ничего не знает про Streamlit и сеть: он получает исключение (или его
«снимок») и возвращает объект ``Problem`` с ответами на четыре вопроса:

* что случилось;
* с какой частью системы это связано;
* кто может это исправить (вы сами, подождать, администратор);
* что именно сделать.

Технический текст ошибки сохраняется отдельно: его можно скопировать и
передать администратору, но он не загромождает основной экран.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

# ── С какой частью системы связана проблема ────────────────────────────────
AREA = {
    "safety": "Проверка безопасности вопроса",
    "scope": "Проверка темы вопроса",
    "retrieval": "Поиск по базе знаний (поисковый индекс)",
    "answer": "Формирование ответа",
    "facts": "Таблица точных показателей (PMID, DOI, AUC и др.)",
    "pubmed": "Поиск новых статей → PubMed",
    "europepmc": "Поиск новых статей → Europe PMC",
    "search": "Поиск новых статей",
    "jev": "Оценка релевантности статьи (Jev, необязательно)",
    "base": "База знаний (добавление материала)",
    "install": "Установка программы",
    "skills": "Справочные скрипты",
    "unknown": "Неопознанная часть программы",
}

SOURCE_TITLE = {"pubmed": "PubMed", "europepmc": "Europe PMC"}

# Человеческие названия внутренних шагов — для блока «Как получен ответ».
STEP_LABEL = {
    "safety_gate": "Проверка вопроса на описание симптомов",
    "scope_gate": "Проверка, что вопрос по теме справочника",
    "scan": "Поиск доступных справочников",
    "catalog": "Чтение списка справочников",
    "search": "Поиск подходящих фрагментов в базе знаний",
    "source_search": "Поиск новых статей в PubMed и Europe PMC",
    "read_skill": "Чтение инструкции справочника",
    "study_identifier": "Получение PMID / DOI из таблицы",
    "study_metric": "Получение точного показателя из таблицы",
    "calculate_cha2ds2_va": "Расчёт суммы учебной шкалы в локальном MCP",
    "input_gate": "Проверка полноты данных учебного случая",
    "generate": "Выбор предложения для ответа",
    "check_citations": "Проверка ссылок на источники",
    "run_script": "Запуск справочного скрипта",
    "human_approval": "Решение человека",
    "build_index": "Обновление поискового индекса",
}

LIBRARY_LABEL = {
    "chromadb": "хранилище поискового индекса (chromadb)",
    "sentence_transformers": "модель поиска по смыслу (sentence-transformers)",
    "sklearn": "библиотека scikit-learn (тестовый поиск по словам)",
    "streamlit": "библиотека интерфейса (streamlit)",
    "requests": "библиотека запросов в интернет (requests)",
    "nltk": "библиотека обработки текста (nltk)",
    "sumy": "библиотека краткого изложения (sumy)",
    "numpy": "библиотека расчётов (numpy)",
    "yaml": "чтение настроек (pyyaml)",
}


@dataclass
class Problem:
    title: str
    area: str
    what: str
    todo: list[str] = field(default_factory=list)
    level: str = "error"          # info | warning | error
    who: str = "you"              # you | wait | admin
    tech: str = ""                # сырой технический текст — только для администратора

    @property
    def icon(self) -> str:
        return {"info": "ℹ️", "warning": "⚠️", "error": "⛔"}.get(self.level, "⚠️")

    @property
    def who_text(self) -> str:
        if self.level == "info" and self.who == "you":
            return "Это не поломка программы — можно попробовать иначе."
        return {
            "you": "Можно исправить самостоятельно: откройте пункт «Что делать» в этом сообщении.",
            "wait": "Обычно проходит само: подождите и повторите.",
            "admin": "Нужен администратор или разработчик — передайте ему текст из блока «Для администратора».",
        }.get(self.who, "")


# ── «Снимок» исключения ────────────────────────────────────────────────────
def snapshot(exc: BaseException) -> dict:
    """Сохраняемое в сеансе описание ошибки (само исключение хранить нельзя)."""
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None) or getattr(exc, "code", None)
    return {
        "type": type(exc).__name__,
        "mro": [c.__name__ for c in type(exc).__mro__],
        "message": str(exc)[:400],
        "module": getattr(exc, "name", None) if isinstance(exc, ImportError) else None,
        "status": status if isinstance(status, int) else None,
    }


def _as_info(error) -> dict:
    if isinstance(error, BaseException):
        return snapshot(error)
    if isinstance(error, dict):
        return {"type": error.get("type", "Exception"), "mro": error.get("mro", [error.get("type", "")]),
                "message": error.get("message", ""), "module": error.get("module"),
                "status": error.get("status")}
    return {"type": "Exception", "mro": ["Exception"], "message": str(error or ""),
            "module": None, "status": None}


def classify(error) -> str:
    """Свести любое исключение к одной из понятных причин."""
    info = _as_info(error)
    names = set(info["mro"])
    text = (info["message"] or "").lower()
    status = info["status"]

    if names & {"ImportError", "ModuleNotFoundError"}:
        return "missing_library"
    if status == 429 or "too many requests" in text or "429" in text and "http" in text:
        return "rate_limit"
    if status in (401, 403):
        return "auth"
    if status == 404:
        return "not_found"
    if status and status >= 500:
        return "server"
    if "huggingface" in text or "hugging face" in text or "snapshot_download" in text \
            or "couldn't connect to 'https://huggingface" in text:
        return "model_download"
    if names & {"Timeout", "ReadTimeout", "ConnectTimeout", "TimeoutError", "timeout"} or "timed out" in text \
            or text.strip() == "timeout":
        return "timeout"
    if names & {"ConnectionError", "URLError", "gaierror", "MaxRetryError", "NewConnectionError",
                "ProxyError", "SSLError", "ConnectionRefusedError", "ConnectionResetError"} \
            or "max retries exceeded" in text or "name or service not known" in text \
            or "temporary failure in name resolution" in text or "connection refused" in text:
        return "no_internet"
    if names & {"JSONDecodeError", "KeyError", "IndexError", "ParseError"} or "неожиданный ответ" in text \
            or "unexpected" in text:
        return "bad_response"
    if names & {"FileNotFoundError"}:
        return "missing_file"
    if names & {"PermissionError"}:
        return "permission"
    if "no space left" in text or names & {"OSError"} and "disk" in text:
        return "disk"
    if names & {"DatabaseError", "OperationalError"} or "chroma" in text and "error" in text:
        return "index_broken"
    return "unknown"


# Общий словарь причин: (кратко о причине, что сделать, кто исправляет)
_KIND = {
    "no_internet": ("не удалось связаться с сайтом — нет интернета или сайт заблокирован",
                    ["Проверьте, открывается ли сайт в обычном браузере (при необходимости включите VPN).",
                     "Повторите попытку через минуту."], "you"),
    "timeout": ("сайт не ответил вовремя",
                ["Подождите 1–2 минуты и повторите.",
                 "Если повторяется — уменьшите «Публикаций на источник» или сузьте период."], "wait"),
    "rate_limit": ("сервис временно ограничил число запросов (слишком частые обращения)",
                   ["Подождите несколько минут и повторите один запрос.",
                    "Не нажимайте кнопку поиска несколько раз подряд."], "wait"),
    "auth": ("сервис не принял ключ доступа (ключ не задан, неверен или истёк)",
             ["Проверьте ключ в настройках (файл secrets.toml или переменная окружения).",
              "Эта функция необязательна — без неё основная часть справочника работает."], "admin"),
    "not_found": ("запрошенный адрес не найден на сервисе",
                  ["Проверьте адрес сервиса в настройках."], "admin"),
    "server": ("сбой на стороне сервиса — это не ошибка вашего компьютера",
               ["Подождите и повторите позже.",
                "Если нужно срочно — воспользуйтесь вторым источником (если он ответил)."], "wait"),
    "bad_response": ("сервис ответил в непредвиденном формате",
                     ["Повторите попытку. Если повторяется — сообщите администратору."], "admin"),
    "missing_file": ("не найден служебный файл программы",
                     ["Проверьте, что архив с программой распакован целиком."], "admin"),
    "permission": ("у программы нет прав на запись или чтение файла",
                   ["Запустите программу из папки, в которую у вас есть право записи."], "admin"),
    "disk": ("на диске не хватает места",
             ["Освободите место на диске и повторите."], "you"),
    "index_broken": ("повреждён или устарел файл поискового индекса",
                     ["В боковой панели → «Дополнительно» нажмите «Пересоздать поисковый индекс»."], "you"),
    "model_download": ("при первом запуске программе нужно один раз скачать модель поиска по смыслу (около 0,5 ГБ), но загрузка не удалась",
                       ["Подключитесь к интернету и повторите вопрос — модель скачается один раз и сохранится.",
                        "Если интернет есть, а ошибка остаётся — сообщите администратору."], "you"),
    "missing_library": ("не установлена необходимая часть программы",
                        ["Передайте администратору текст из блока «Для администратора»."], "admin"),
    "unknown": ("непредвиденный сбой в программе",
                ["Повторите действие.", "Если повторяется — передайте администратору текст из блока «Для администратора»."], "admin"),
}


def _tech_text(area_key: str, info: dict, extra: str = "") -> str:
    lines = [
        f"Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Часть программы: {AREA.get(area_key, area_key)}",
        f"Тип ошибки: {info['type']}",
    ]
    if info.get("status"):
        lines.append(f"HTTP-код: {info['status']}")
    if info.get("module"):
        lines.append(f"Модуль: {info['module']}")
    if info.get("message"):
        lines.append(f"Сообщение: {info['message']}")
    if extra:
        lines.append(extra)
    return "\n".join(lines)


def from_exception(error, area: str, doing: str, *, source: str | None = None) -> Problem:
    """Универсальный перевод исключения.

    area  — ключ из AREA; doing — что пользователь пытался сделать («Найти статьи»).
    """
    info = _as_info(error)
    kind = classify(info)
    why, todo, who = _KIND[kind]
    todo = list(todo)
    title = f"Не удалось выполнить: {doing}"
    level = "error"

    if kind == "missing_library":
        module = (info.get("module") or "").split(".")[0] or "неизвестная"
        label = LIBRARY_LABEL.get(module, module)
        why = f"не установлена необходимая часть программы — {label}"
        todo = ["Это проблема установки, а не ваших действий: передайте администратору текст из блока «Для администратора».",
                f"Администратору: выполнить в папке программы «pip install -r requirements.txt» (нужна часть «{module}»)."]
        who = "admin"
        area = "install"
    elif kind == "model_download":
        area = "retrieval" if area in ("answer", "unknown") else area
    if source in SOURCE_TITLE:
        title = f"{SOURCE_TITLE[source]}: не удалось получить статьи"

    what = f"Причина: {why}."
    return Problem(title=title, area=AREA.get(area, area), what=what, todo=todo, level=level,
                   who=who, tech=_tech_text(area, info))


# ── Остановки справочного чата ─────────────────────────────────────────────
_TOOL_AREA = {
    "search": "retrieval", "build_index": "retrieval", "source_search": "search",
    "generate": "answer", "study_identifier": "facts", "study_metric": "facts",
    "read_skill": "skills", "run_script": "skills", "scan": "skills", "catalog": "skills",
    "safety_gate": "safety", "scope_gate": "scope", "check_citations": "answer",
}
_TOOL_DOING = {
    "search": "поиск по базе знаний", "build_index": "обновление поискового индекса",
    "source_search": "поиск новых статей", "generate": "формирование ответа",
    "study_identifier": "получение PMID/DOI", "study_metric": "получение показателя",
    "read_skill": "чтение справочника", "run_script": "запуск справочного скрипта",
    "scan": "чтение справочников", "catalog": "чтение справочников",
}


def from_stop(turn: dict, max_steps: int | None = None) -> Problem:
    """Объяснить, почему справочный чат не дал ответа."""
    reason = turn.get("stop_reason")
    detail = turn.get("stop_detail") or {}
    failed = turn.get("failed_tool") or ""

    if reason == "red_flag":
        phrase = detail.get("phrase")
        quote = f" В вопросе есть фраза «{phrase}»." if phrase else ""
        return Problem(
            title="Вопрос не принят: похоже на описание симптомов",
            area=AREA["safety"], level="warning", who="you",
            what="Справочник работает только с литературой об исследованиях. Он не оценивает жалобы и состояние "
                 "человека, поэтому ответ намеренно не формировался." + quote,
            todo=["Если речь о срочной ситуации — немедленно вызовите скорую помощь (112 или 103).",
                  "Если вам нужны данные об исследованиях — задайте вопрос в общем виде, "
                  "например: «Какие признаки ФП изучали Attia по ЭКГ?»"])

    if reason == "outside_scope":
        phrase = detail.get("phrase")
        if detail.get("kind") == "clinical":
            return Problem(
                title="Вопрос не принят: он похож на клинический запрос",
                area=AREA["scope"], level="warning", who="you",
                what="Справочник не даёт рекомендаций по диагностике и лечению и не разбирает конкретные случаи."
                     + (f" Сработало слово или фраза «{phrase}»." if phrase else ""),
                todo=["Сформулируйте вопрос об исследовании: «Что изучали Gruwez по ЭКГ?», «Какая AUC у Attia?».",
                      "Избегайте в вопросе слов о собственном состоянии и назначениях («у меня», «лечение», «какую дозу»)."])
        return Problem(
            title="Вопрос не по теме справочника",
            area=AREA["scope"], level="warning", who="you",
            what="В вопросе нет слов по теме: фибрилляция предсердий, аритмия, ЭКГ или фамилия автора "
                 "(Attia, Cai, Gruwez).",
            todo=["Добавьте в вопрос тему, например «ЭКГ» или «фибрилляция предсердий».",
                  "Примеры: «Что изучали Attia?», «Какой PMID у Cai?»."])

    if reason == "step_limit":
        return Problem(
            title="Обработка вопроса прервана: слишком много внутренних шагов",
            area=AREA["unknown"], level="warning", who="you",
            what=f"Сработал защитный лимит шагов{f' ({max_steps})' if max_steps else ''}. Ответ не показан, чтобы не выдать неполный результат.",
            todo=["Задайте вопрос короче и про одно исследование.",
                  "Администратору: лимит можно увеличить в боковой панели → «Дополнительно»."])

    if reason == "awaiting_human_approval":
        tool = turn.get("pending_tool") or "действие"
        return Problem(
            title="Нужно ваше разрешение", area=AREA["skills"], level="info", who="you",
            what=f"Для продолжения требуется ручное подтверждение: «{tool}». Без него шаг не выполняется.",
            todo=["Откройте вкладку «Для разработчика» и подтвердите запуск, если понимаете, что это за действие."])

    if reason == "permission_denied":
        return Problem(
            title="Действие запрещено настройками безопасности", area=AREA["skills"], level="warning", who="admin",
            what="Правила безопасности (файл policy.json) не разрешают этот шаг.",
            todo=["Это защитное ограничение — обычно менять ничего не нужно.",
                  "Если запрет мешает работе — обратитесь к администратору."],
            tech=_tech_text("skills", _as_info(turn.get("error")), f"Шаг: {failed}"))

    if reason == "invalid_citation":
        return Problem(
            title="Ответ не показан: не прошла проверка источников", area=AREA["answer"], level="warning", who="wait",
            what="Каждый ответ обязан ссылаться на найденный действующий фрагмент. Здесь ссылка не совпала, "
                 "поэтому текст скрыт, чтобы не показывать непроверенное.",
            todo=["Повторите вопрос или переформулируйте его.", "Если повторяется — сообщите администратору."])

    if reason == "model_unavailable":
        info = _as_info(turn.get("error"))
        if classify(info) == "missing_library":
            module = (info.get("module") or "").split(".")[0]
            return Problem(
                title="Поиск не запущен: не установлена часть программы",
                area=AREA["install"], level="error", who="admin",
                what=f"Отсутствует {LIBRARY_LABEL.get(module, module or 'необходимая библиотека')}. "
                     "Без неё справочник не может искать по базе знаний.",
                todo=["Передайте администратору текст из блока «Для администратора».",
                      "Администратору: «pip install -r requirements.txt»."],
                tech=_tech_text("install", info))
        if failed == "generate" or classify(info) in ("no_internet", "timeout", "unknown"):
            return Problem(
                title="Ответ не сформирован: языковая модель не отвечает",
                area=AREA["answer"], level="error", who="you",
                what="В настройках включена локальная модель (Ollama), но программа не смогла с ней связаться. "
                     "Ответ намеренно не выдаётся без неё, чтобы не показывать непроверенный текст.",
                todo=["Запустите программу Ollama и убедитесь, что нужная модель загружена.",
                      "Либо попросите администратора очистить настройку OLLAMA_MODEL — тогда ответ "
                      "собирается без языковой модели (дословное предложение из источника)."],
                tech=_tech_text("answer", info, "Шаг: generate"))
        return from_exception(info, "retrieval", "ответ на вопрос")

    # tool_error и всё остальное
    area = _TOOL_AREA.get(failed, "unknown")
    doing = _TOOL_DOING.get(failed, "ответ на вопрос")
    if turn.get("error"):
        problem = from_exception(turn["error"], area, doing)
        problem.tech += f"\nШаг: {failed or '—'}"
        return problem
    return Problem(title="Ответ не получен", area=AREA.get(area, AREA["unknown"]),
                   what="Один из шагов обработки вопроса завершился сбоем.",
                   todo=["Повторите вопрос.", "Если повторяется — передайте администратору журнал из вкладки «Для разработчика»."],
                   who="admin", tech=f"Шаг: {failed or '—'}; причина остановки: {reason}")


def from_no_answer(turn: dict, threshold: float | None = None) -> Problem:
    """«Нет в базе» — это не поломка, а честный ответ: объясняем почему."""
    why = turn.get("no_answer_reason")
    found = turn.get("found") or []
    obsolete_only = bool(found) and all(f.get("status") == "obsolete" for f in found)

    if why == "unsupported_topic":
        return Problem(
            title="В базе нет ответа на этот вопрос", area=AREA["retrieval"], level="info", who="you",
            what="Вопрос касается темы, которая не описана в проверенных карточках (три исследования: Attia, Cai, Gruwez).",
            todo=["Найдите подходящие статьи на вкладке «Найти статьи» и добавьте проверенную выжимку в базу знаний."])
    if why == "need_single_study":
        return Problem(
            title="Нужно уточнить, о каком исследовании речь", area=AREA["facts"], level="info", who="you",
            what="Точные данные (PMID, DOI, показатели) выдаются по одному исследованию, а в вопросе не указано, "
                 "какое именно, или названо несколько.",
            todo=["Назовите одного автора: Attia, Cai или Gruwez.", "Пример: «Какая AUC у Attia?»."])
    if why == "unknown_metric":
        return Problem(
            title="Такого показателя нет в таблице", area=AREA["facts"], level="info", who="you",
            what="Для этого исследования в учебной таблице нет запрошенного показателя. Программа не вычисляет и не "
                 "достраивает числа сама.",
            todo=["Спросите о показателе из списка: AUC (Attia, Gruwez); точность, чувствительность, специфичность (Cai); "
                  "число пациентов или записей ЭКГ."])
    # no_current_fragment и всё прочее
    todo = []
    if threshold is not None and threshold > 0.2:
        todo.append(f"Снизьте «Строгость поиска» в боковой панели (сейчас {threshold:.2f}).")
    todo += ["Назовите автора или тему иначе: «Что изучали Attia?», «ЭКГ при пароксизмальной ФП».",
             "Если в базе нужной работы нет — найдите её на вкладке «Найти статьи» и добавьте."]
    what = ("Среди проверенных карточек нет фрагмента, достаточно близкого к вопросу. "
            "Это не поломка: программа не отвечает, если нет источника.")
    if obsolete_only:
        what = ("Нашлась только устаревшая редакция карточки. Устаревшие карточки показываются для сравнения, "
                "но в ответах не используются.")
    return Problem(title="В базе нет ответа на этот вопрос", area=AREA["retrieval"], what=what,
                   todo=todo, level="info", who="you")


# ── Поиск новых статей ─────────────────────────────────────────────────────
def from_source_error(source: str, message: str, details: dict | None = None, timeout: int = 30) -> Problem:
    """Одна из двух баз (PubMed/Europe PMC) не ответила."""
    info = details or {"type": "Exception", "mro": ["Exception"], "message": message, "module": None, "status": None}
    if message == "timeout":
        info = {**info, "type": "Timeout", "mro": ["Timeout"], "message": "timeout"}
    problem = from_exception(info, source if source in AREA else "search", "поиск статей", source=source)
    if message == "timeout":
        problem.what = f"Причина: {SOURCE_TITLE.get(source, source)} не ответил за отведённое время ({timeout} секунд)."
    return problem


def validate_search(topic: str, date_from, date_to, rows: int | None = None) -> list[Problem]:
    """Проверка формы поиска: возвращает ВСЕ найденные замечания сразу."""
    issues: list[Problem] = []
    area = AREA["search"]
    if not topic.strip():
        issues.append(Problem("Запрос пустой", area, "Не введены ключевые слова для поиска.",
                              ["Введите, например: atrial fibrillation ECG deep learning"], level="warning"))
        return issues
    has_af = re.search(r"atrial fibrillation|фибрилляц", topic, re.I)
    has_ecg = re.search(r"ecg|экг|electrocardiogram", topic, re.I)
    if not has_af and not has_ecg:
        issues.append(Problem(
            "Укажите тему поиска", area,
            "Добавьте хотя бы один термин: «atrial fibrillation» (ФП) или «ECG» (ЭКГ).",
            ["Например: atrial fibrillation deep learning или ECG deep learning."], level="warning"))
    if date_from > date_to:
        issues.append(Problem(
            "Даты указаны в неверном порядке", area,
            f"Начало периода ({date_from:%d.%m.%Y}) позже его конца ({date_to:%d.%m.%Y}).",
            ["Поменяйте даты местами."], level="warning"))
    return issues


def from_empty_search(found: dict, date_from, date_to, rows: int) -> Problem:
    """Поиск прошёл без сбоев, но статей нет."""
    stats = found.get("stats") or {}
    noabs = sum(s.get("no_abstract", 0) for s in stats.values())
    got = sum(s.get("received", 0) for s in stats.values())
    what = "Ни один из источников не вернул подходящих статей за выбранный период."
    if got and noabs:
        what = (f"Источники вернули {got} публ., но у {noabs} из них нет аннотации. Справочник показывает только "
                "статьи с аннотацией, потому что без неё нельзя проверить тему.")
    return Problem("Статьи не найдены", AREA["search"], what,
                   [f"Расширьте период (сейчас {date_from:%d.%m.%Y} – {date_to:%d.%m.%Y}).",
                    "Уберите лишние слова из запроса.",
                    f"Увеличьте «Публикаций на источник» (сейчас {rows})."], level="info")


def from_base_errors(messages: list[str]) -> list[Problem]:
    area = AREA["base"]
    out = []
    for m in messages:
        out.append(Problem("Материал пока нельзя добавить", area, m, level="warning"))
    return out


def admin_report(problem: Problem) -> str:
    return (problem.tech or "Технических подробностей нет.") + f"\nЗаголовок: {problem.title}"


# ── Вспомогательное оформление ответа ──────────────────────────────────────
_REF = re.compile(r"\[([a-z0-9_]+-\d{2})\]")


def short_title(title: str) -> str:
    """«Attia et al., Lancet 2019: …» → «Attia et al., Lancet 2019»."""
    return title.split(":", 1)[0].strip()


def humanize_citations(answer: str, found: list[dict]) -> str:
    """Заменить служебные ссылки вида [attia2019-01] на название источника."""
    names = {f["id"]: short_title(f.get("title", f["id"])) for f in found}
    answer = answer.replace("(MCP)", "(из таблицы показателей)")
    return _REF.sub(lambda m: f" *(источник: {names.get(m.group(1), m.group(1))})*", answer)


def describe_steps(events: list[dict]) -> list[dict]:
    """Журнал шагов → список «что сделано / чем закончилось» на человеческом языке."""
    steps = []
    for e in events:
        tool = e.get("tool", "")
        label = STEP_LABEL.get(tool, tool)
        result = e.get("result")
        stopped = bool(e.get("stop_reason"))
        note = ""
        if tool == "search" and isinstance(result, list):
            note = f"найдено фрагментов: {len(result)}"
        elif tool == "source_search" and isinstance(result, dict):
            note = f"найдено статей-кандидатов: {result.get('candidate_count', 0)}"
        elif tool in ("study_identifier", "study_metric"):
            note = "значение получено из таблицы"
        elif tool == "read_skill":
            continue
        elif stopped:
            note = "остановлено"
        steps.append({"label": label, "ok": not stopped, "note": note})
    return steps
