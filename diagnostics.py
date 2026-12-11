"""Проверка готовности системы простым языком (без Streamlit).

Каждая проверка отвечает: «что это за часть», «зачем она нужна», «в порядке ли»
и, если нет, «что делать». Интернет проверяется только по кнопке.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from final_chat.settings import get_setting

OK, WARN, FAIL, OFF = "ok", "warn", "fail", "off"
ICON = {OK: "✅", WARN: "⚠️", FAIL: "⛔", OFF: "➖"}

HF_CACHE = Path.home() / ".cache" / "huggingface" / "hub" / "models--sentence-transformers--paraphrase-multilingual-MiniLM-L12-v2"

REQUIRED = [
    ("streamlit", "Интерфейс"),
    ("chromadb", "Хранилище поискового индекса"),
    ("sentence_transformers", "Модель поиска по смыслу"),
    ("sklearn", "Вспомогательный поиск по словам"),
    ("requests", "Запросы к PubMed и Europe PMC"),
]


def _check(key, label, purpose, status, detail, todo=None, optional=False):
    return {"key": key, "label": label, "purpose": purpose, "status": status,
            "detail": detail, "todo": todo or [], "optional": optional}


def check_libraries(find_spec=importlib.util.find_spec, backend: str = "dense") -> dict:
    dense_only = {"chromadb", "sentence_transformers"}
    missing = [label for module, label in REQUIRED
               if find_spec(module) is None and not (backend == "tfidf" and module in dense_only)]
    if not missing:
        return _check("libs", "Программные компоненты", "Всё, что нужно программе для работы.",
                      OK, "Все необходимые компоненты установлены.")
    return _check("libs", "Программные компоненты", "Всё, что нужно программе для работы.",
                  FAIL, "Не установлено: " + "; ".join(missing) + ".",
                  ["Это вопрос установки: передайте администратору.",
                   "Администратору: «pip install -r requirements.txt»."])


def check_knowledge_base(documents) -> dict:
    purpose = "Проверенные карточки публикаций, по которым отвечает чат."
    try:
        docs = documents()
        current = [d for d in docs if d.get("status") == "current"]
        obsolete = len(docs) - len(current)
        detail = f"Действующих публикаций: {len(current)}."
        if obsolete:
            detail += f" Устаревших (не используются в ответах): {obsolete}."
        if not current:
            return _check("base", "База знаний", purpose, FAIL, "В базе нет ни одной действующей публикации.",
                          ["Откройте «Источники RAG + загрузка» и добавьте проверенную выжимку статьи."])
        return _check("base", "База знаний", purpose, OK, detail)
    except Exception as exc:  # повреждённый JSON и т.п.
        return _check("base", "База знаний", purpose, FAIL,
                      f"Не удалось прочитать файлы базы ({type(exc).__name__}).",
                      ["Передайте администратору: файл final_chat/data/documents.json повреждён или отсутствует."])


def check_index(index_exists, backend: str, cache_dir: Path = HF_CACHE, libs_ok: bool = True) -> dict:
    purpose = "«Карта» базы знаний: по ней программа находит фрагменты, близкие по смыслу к вопросу."
    if not libs_ok and backend == "dense":
        return _check("index", "Поисковый индекс", purpose, FAIL,
                      "Не может быть создан: не установлены нужные компоненты (см. выше).")
    try:
        ready = index_exists()
    except Exception as exc:
        return _check("index", "Поисковый индекс", purpose, WARN,
                      f"Состояние индекса определить не удалось ({type(exc).__name__}).",
                      ["Откройте «Как устроено» → «Проверка работы» → «Создать или обновить поиск по базе»."])
    if ready:
        return _check("index", "Поисковый индекс", purpose, OK, "Создан и соответствует текущей базе знаний.")
    if backend == "dense" and not cache_dir.exists():
        return _check("index", "Поисковый индекс", purpose, WARN,
                      "Ещё не создан. При первом вопросе программа один раз скачает модель поиска (около 0,5 ГБ) — "
                      "потребуется интернет, это займёт несколько минут.",
                      ["Откройте «Как устроено» → «Проверка работы» → «Создать или обновить поиск по базе». Нужен интернет для первой загрузки модели."])
    return _check("index", "Поисковый индекс", purpose, WARN,
                  "Нужно создать или обновить (создастся автоматически при первом вопросе).",
                  ["Откройте «Как устроено» → «Проверка работы» → «Создать или обновить поиск по базе»."])


def _ping(url: str, timeout: float, opener=urlopen) -> tuple[bool, str]:
    try:
        opener(Request(url, headers={"User-Agent": "MAS-health-check"}), timeout=timeout).close()
        return True, ""
    except HTTPError as exc:
        # сервер ответил — значит, он доступен
        return (exc.code < 500), f"HTTP {exc.code}"
    except (URLError, OSError, TimeoutError) as exc:
        return False, type(exc).__name__


def check_sources(opener=urlopen, timeout: float = 5.0) -> list[dict]:
    targets = [
        ("pubmed", "PubMed", "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/einfo.fcgi?db=pubmed&retmode=json"),
        ("europepmc", "Europe PMC", "https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=ecg&format=json&pageSize=1"),
    ]
    out = []
    for key, name, url in targets:
        ok, why = _ping(url, timeout, opener)
        purpose = f"Источник новых статей ({name}) для вкладки «Поиск статей»."
        if ok:
            out.append(_check(key, name, purpose, OK, "Доступен."))
        else:
            out.append(_check(key, name, purpose, FAIL, "Не отвечает с этого компьютера"
                              + (f" ({why})." if why else "."),
                              ["Проверьте интернет или VPN.", "Чат по готовой базе знаний продолжит работать без интернета."]))
    return out


def check_answer_model(setting=get_setting, opener=urlopen, online: bool = False) -> dict:
    model = (setting("OLLAMA_MODEL") or "").strip()
    purpose = "Формулировка ответа."
    if not model:
        return _check("answer", "Модель для ответа", purpose, OK,
                      "Языковая модель не подключена — ответ собирается как дословное предложение из проверенного источника. "
                      "Это штатный и самый надёжный режим.", optional=True)
    if not online:
        return _check("answer", "Модель для ответа", purpose, WARN,
                      f"Включена локальная модель «{model}». Нажмите «Проверить подключения», чтобы убедиться, что она запущена.",
                      optional=True)
    base = (setting("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")).split("/api/")[0]
    try:
        with opener(Request(base + "/api/tags"), timeout=3) as response:
            names = [m.get("name") for m in json.load(response).get("models", [])]
    except Exception:
        return _check("answer", "Модель для ответа", purpose, FAIL,
                      f"Включена модель «{model}», но программа Ollama не отвечает. Без неё чат не сможет ответить.",
                      ["Запустите Ollama.", "Либо администратор может очистить настройку OLLAMA_MODEL — тогда ответы собираются без модели."],
                      optional=True)
    if model not in names:
        return _check("answer", "Модель для ответа", purpose, FAIL,
                      f"Ollama работает, но модель «{model}» не загружена.",
                      [f"Администратору: «ollama pull {model}»."], optional=True)
    return _check("answer", "Модель для ответа", purpose, OK, f"Модель «{model}» запущена.", optional=True)


def check_jev(setting=get_setting) -> dict:
    purpose = "Необязательная подсказка, относится ли найденная статья к теме."
    if setting("TYPESAFE_API_KEY"):
        return _check("jev", "Оценка релевантности статей (Jev)", purpose, OK, "Ключ задан, функция доступна.", optional=True)
    return _check("jev", "Оценка релевантности статей (Jev)", purpose, OFF,
                  "Не подключена. Это нормально: поиск статей работает и без неё.", optional=True)


def summary(checks: list[dict]) -> tuple[str, str]:
    """(уровень, одна строка для шапки)."""
    required_fail = [c for c in checks if c["status"] == FAIL and not c["optional"]]
    any_fail = [c for c in checks if c["status"] == FAIL]
    warns = [c for c in checks if c["status"] == WARN]
    if required_fail:
        return FAIL, "Есть проблема, из-за которой часть функций не работает: " + "; ".join(c["label"] for c in required_fail)
    if any_fail:
        return WARN, "Работает, но недоступно: " + "; ".join(c["label"] for c in any_fail)
    if warns:
        return WARN, "Работает. Есть замечания: " + "; ".join(c["label"] for c in warns)
    return OK, "Всё готово к работе."


def quick_checks(documents, index_exists, backend: str) -> list[dict]:
    """Быстрые проверки без интернета."""
    libs = check_libraries(backend=backend)
    return [libs, check_knowledge_base(documents),
            check_index(index_exists, backend, libs_ok=libs["status"] == OK),
            check_answer_model(), check_jev()]


def full_checks(documents, index_exists, backend: str, opener=urlopen) -> list[dict]:
    checks = quick_checks(documents, index_exists, backend)
    checks[3] = check_answer_model(opener=opener, online=True)
    return checks + check_sources(opener)
