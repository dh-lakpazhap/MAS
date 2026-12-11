---
name: study-identifiers
description: Use only for bibliographic identifiers or publication year of curated Attia, Cai or Gruwez research on AI and atrial fibrillation ECG signals. Do not trigger for newly uploaded texts, diagnosis or treatment.
---
# Идентификаторы исследований

1. Найти действующий фрагмент исследования Attia, Cai или Gruwez.
2. Вызвать MCP `study_identifier` для PMID, DOI или года.
3. Указать ID найденного фрагмента и версию.

## Нельзя

- Выдумывать PMID или DOI.
- Отвечать на вопрос о конкретном пациенте.
- Использовать устаревшую редакцию.

Детерминированный список исследовательских карточек находится в `scripts/types.py`.
