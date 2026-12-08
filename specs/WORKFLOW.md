# Spec Workflow

Обязательный шаг каждой задачи — проверить влияние на specs и обновить затронутые core-файлы. Обновление входит в тот же коммит, что и код.

## When to Read

Читай specs перед структурными изменениями:

- новый или изменённый API endpoint → `contracts/openapi.json` и `contracts/api-behavior.md`;
- изменение поведения резолвинга → `domains/purl-resolution.md`;
- изменение web UI → `domains/web-ui.md`;
- изменение границ слоёв или импортов → `architecture/layers.md`;
- изменение SBOM fixing → `domains/sbom-fixing.md`;
- изменение трудно обратимого решения → раздел `## Design Rationale` в затронутой core-спеке;
- изменение Docker/deployment → `architecture/layers.md` (container boundary).

## Spec Impact

| Что изменилось | Что обновлять |
|---|---|
| Публичный API: пути, поля, статусы | `contracts/openapi.json`; `contracts/api-behavior.md` — если изменилась семантика |
| Границы слоёв, импорты, ответственность модулей | `architecture/layers.md` |
| Пользовательское поведение или инвариант | `domains/web-ui.md` или `domains/purl-resolution.md` |
| Конфигурация или дефолт | соответствующий раздел domain-спеки |
| Трудно обратимое архитектурное решение | `## Design Rationale` в затронутой core-спеке |
| Внутренний рефакторинг, багфикс без изменения контракта | `specs: no change` |

## How to Update

1. Прочитай затронутую core-спеку полностью.
2. Обнови только затронутые разделы; не переписывай файл целиком.
3. Для API: перегенерируй `contracts/openapi.json`; обнови `contracts/api-behavior.md`, если изменились кросс-эндпоинтные правила.
4. Не добавляй changelog-записи и «Updated:»-префиксы.
5. Не обновляй `INDEX.md`, если не появилась новая область; это routing table, а не инвентаризация файлов.
6. Если контракт не менялся, зафиксируй `specs: no change` в отчёте задачи и не создавай docs-only коммит.

## Periodic Check

Раз в релиз или перед крупным релизом:

- проверить, что все ссылки и Key Files существуют;
- запустить `.venv/bin/python scripts/check_specs.py` для сверки OpenAPI snapshot;
- запустить `vibespec-check` для core-спек;
- удалить или сократить устаревшие детали, если они больше не используются.

## Review Checklist

- [ ] Затронутые core-спеки обновлены в том же коммите, что и код.
- [ ] Нет новых копий типов, полей или flow из кода.
- [ ] Ссылки и пути существуют.
- [ ] OpenAPI snapshot обновлён, если менялась API-форма.
- [ ] Design Rationale обновлён, если решение менялось; отдельного журнала решений нет.
- [ ] `INDEX.md` не раздут.
