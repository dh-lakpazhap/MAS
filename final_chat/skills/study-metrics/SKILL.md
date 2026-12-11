---
name: study-metrics
description: Use only for numeric rows of the curated Attia, Cai or Gruwez papers on AI and atrial fibrillation ECG signals. Do not trigger for newly uploaded texts, individual risk estimates or treatment decisions.
---
# Метрики исследований

1. Назвать исследование и условия измерения.
2. Вызвать MCP `study_metric` с кодом показателя.
3. Сослаться на действующий фрагмент; не объединять результаты двух работ.

## Нельзя

- Вычислять показатели моделью.
- Брать текст из устаревшей редакции.
- Делать вывод о диагнозе конкретного человека.

Детерминированный список показателей находится в `scripts/types.py`.
