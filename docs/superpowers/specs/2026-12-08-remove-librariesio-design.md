# Удаление интеграции с libraries.io

## Intent / Зачем

libraries.io вместе с публичным API официально отключён 30 ноября 2026 года.
Запросы к API падают, ключи перестают работать, получить новый ключ нельзя
(логин отдаёт 403). Резолвер `LibrariesIoResolver` не может принести пользы и
создаёт ложные warning'и, лишние поля настроек и технический долг. Интеграцию
нужно убрать целиком.

## Goals / Non-goals / Anti-goals

**Goals**

- Полностью удалить `LibrariesIoResolver`, его регистрацию в цепочке, настройки,
  UI-карточку, i18n-ключи, тесты и документацию, которые описывают текущее
  состояние.
- Удалить `librariesio_enabled` и `librariesio_api_key` из `AppSettings`,
  `GET/PATCH /api/v1/settings`, `token_set` и frontend-типов.
- Обеспечить загрузку старого `data/settings.json` с лишними полями без ошибок
  (Pydantic по умолчанию игнорирует неизвестные ключи).
- Обновить источник истины `specs/`, `README.md` и `CONTEXT.md`, перегенерировать
  `specs/contracts/openapi.json`.
- Повысить версию до `2.0.0` через `scripts/bump-version.sh major`.

**Non-goals**

- Не удалять исторические записи БД, у которых `resolver = "libraries.io"`.
  Это валидные ранее найденные URL; атрибуция сохраняется.
- Не удалять исторические документы `docs/superpowers/specs/2026-06-05-*` и
  `docs/superpowers/plans/2026-06-05-*`: это датированные артефакты прошлых
  сессий, а не описание текущего состояния.
- Не переписывать старые ADR-0006/0007/0008: их исторические формулировки
  остаются, актуальное решение фиксируется новым ADR.
- Не менять поведение остальных резолверов и их порядок относительно друг друга.

**Anti-goals**

- Не оставлять "мёртвые" поля настроек, которые принимаются, но ни на что не
  влияют.
- Не терять пользовательские данные и не выполнять деструктивную миграцию БД.
- Не оставлять в коде и UI ссылки на отключённый сервис.

## Constraints

- Python 3.11+, `from __future__ import annotations`, ruff, строки ≤ 100.
- Backend-тесты запускаются в `.venv`; быстрый прогон — без e2e, финальный — с
  `--run-e2e` (сеть и Docker могут дать skip).
- API-форма генерируется из FastAPI скриптом `scripts/generate_openapi.py`;
  `specs/contracts/openapi.json` вручную не редактируется.
- Версия проекта — источник истины `pyproject.toml`; `frontend/package.json`
  синхронизируется `scripts/bump-version.sh`.
- Спецификации обновляются в том же коммите, что и код.

## Принятые решения

1. **Поля настроек удаляются целиком.** Не оставляем deprecated no-op и не
   добавляем явный 422 на старые поля. Старые клиенты, присылающие
   `librariesio_*`, получают молчаливый no-op, потому что Pydantic игнорирует
   неизвестные поля. Это самый чистый вариант без отдельного цикла деприкации.
2. **Версия — `2.0.0`.** Удаление полей публичного контракта по политике
   проекта является ломающим изменением и требует `major`.
3. **Старые строки БД остаются.** Миграция не нужна; `list_resolvers()` может
   продолжать показывать `libraries.io` для исторических записей. Это
   документируется как ожидаемое поведение.

## Approaches

### 1. Объём удаления контракта настроек

- **Удалить целиком — выбрано.** Убирает технический долг и соответствует
  формулировке «убрать интеграцию целиком». Риск для старых клиентов смягчён
  тем, что Pydantic игнорирует неизвестные поля.
- **Deprecated no-op.** Формально безопаснее для контракта, но оставляет
  мёртвые поля, UI-мусор и вопросы «почему настройка не работает».
- **Удалить и отвергать 422.** Строже, но громко ломает старых клиентов без
  пользы для проекта.

### 2. Версия

- **`2.0.0` — выбрано.** Политика AGENTS.md прямо относит ломающее изменение
  контракта к `major`.
- **`1.1.0`.** Можно было бы объяснить удалением необязательной функции, но
  контракт настроек меняется.
- **`1.0.3`.** Не отражает удаление функции и полей.

### 3. Исторические данные БД

- **Оставить — выбрано.** Не destructively, сохраняет provenance и полезные
  ранее найденные URL.
- **Переименовать/обнулить `resolver`.** Теряет точную атрибуцию.
- **Удалить строки.** Теряет данные.

### 4. Исторические документы

- **Оставить датированные `docs/superpowers/` артефакты — выбрано.**
  Новый design/plan и новый ADR описывают удаление; старые документы остаются
  историей.
- **Удалить или переписать старые документы.** Смешивает историю с текущим
  состоянием и усложняет аудит.

## Design

### Backend

- Удалить `src/purl_resolver/resolver/librariesio.py`.
- `src/purl_resolver/resolver/factory.py`:
  - убрать импорт `LibrariesIoResolver`;
  - убрать ветку `librariesio_enabled and librariesio_api_key`.
  - Итоговый порядок: `purl2repo → deps.dev → ecosyste.ms → apk → llm`
    (каждый после purl2repo — по настройке).
- `src/purl_resolver/settings_store.py`: удалить `librariesio_enabled` и
  `librariesio_api_key`.
- `src/purl_resolver/routes/settings.py`:
  - удалить `httpx`-импорт (использовался только для валидации ключа);
  - удалить `validate_librariesio_key()`;
  - удалить поля из `SettingsUpdate`;
  - удалить поля из ответов `GET`/`PATCH` и из `token_set`;
  - удалить блок валидации `librariesio_api_key`.
- `src/purl_resolver/api_schemas.py`: удалить поля из `TokenSet` и
  `SettingsResponse`.
- `src/purl_resolver/main.py`: убрать `librariesio=%s` и аргумент из лога
  feature flags.
- Секреты/редактирование логов: специальных изменений не требуется —
  `_SECRET_NAME` уже покрывает `api_key` как подстроку. Тестовые примеры с
  `libraries.io` заменяются на нейтральные URL/имена, чтобы не оставлять
  упоминаний сервиса.
- БД: схема и миграции не меняются. `resolver` — свободная строка; старые
  значения `"libraries.io"` остаются валидными историческими данными.

### Совместимость

- Старый `data/settings.json` с `librariesio_enabled`/`librariesio_api_key`
  загружается: Pydantic v2 по умолчанию игнорирует неизвестные ключи. При
  следующем сохранении файл перезапишется уже без этих полей.
- Старый клиент, отправляющий `librariesio_*` в `PATCH /api/v1/settings`,
  получает `200`, поля игнорируются. Это осознанное поведение, а не ошибка.
- `GET /api/v1/settings` больше не содержит `librariesio_enabled` и
  `token_set.librariesio_api_key`.

### Frontend

- `frontend/src/types/api.ts`: удалить поля из `SettingsTokenSet`,
  `SettingsResponse`, `SettingsUpdate`.
- `frontend/src/stores/useSettingsStore.ts`: удалить `librariesioEnabled`,
  `librariesioKey`, поле в `tokenSet`, вклад в `hasAnyToken`, присваивание при
  `load()`, сброс при `save()`, член объединения в `clearToken()`.
- `frontend/src/views/Settings.vue`: удалить карточку libraries.io,
  `librariesioKeyInput`, `onLibrariesIoKeyBlur()`, `clearLibrariesIoKey()`,
  соответствующие destructuring и сброс input'а.
- `frontend/src/i18n/locales/en.json` и `ru.json`: удалить блок
  `settings.librariesio`; в `maxRetriesDesc` заменить «ecosyste.ms and
  libraries.io» на «deps.dev and ecosyste.ms» (и русский аналог).
- Тесты:
  - `Settings.test.ts`, `SbomFixer.test.ts` — убрать `librariesio_*` из фикстур;
  - `DatabaseAdmin.test.ts` — заменить произвольное значение `'libraries.io'`
    в моке `listResolvers` на существующее имя (`'ecosyste.ms'`) и обновить
    ожидание.

### Backend tests

- Удалить `tests/test_librariesio_resolver.py` и
  `tests/test_librariesio_integration.py`.
- `tests/test_api.py`: удалить только libraries.io-тесты из
  `TestLibrariesIoSettings` (`test_get_settings_includes_librariesio`,
  `test_patch_settings_enable_librariesio`,
  `test_patch_settings_with_valid_librariesio_key`,
  `test_patch_settings_with_invalid_librariesio_key`,
  `test_patch_settings_clear_librariesio_key`). Остальные тесты этого класса
  (`batch_max_items`, логирование `log_level`) сохранить, перенеся их в
  подходящий класс или переименовав контейнер. Убрать `librariesio_enabled` из
  `TestResolverChainRebuild` и других payload'ов.
- `tests/test_settings_store.py`: удалить `TestLibrariesIoSettings`.
- `tests/test_main.py`: убрать импорт и три теста регистрации libraries.io.
- `tests/test_depsdev_resolver.py`: убрать аргументы
  `librariesio_enabled`/`librariesio_api_key`; ожидаемая цепочка —
  `["purl2repo", "depsdev", "ecosyste.ms", "apk", "llm"]`.
- `tests/test_apk_resolver.py`, `tests/test_llm_resolver.py`: убрать аргументы
  `librariesio_enabled=False`.
- `tests/test_logging_config.py`, `tests/test_log_buffer.py`: заменить
  libraries.io-примеры на нейтральные (`https://example.com/...`,
  `ecosystems_api_key=...`), сохранив проверки редактирования секретов.
- Добавить регрессионные тесты:
  - `GET /api/v1/settings` не содержит `librariesio_enabled` и
    `token_set.librariesio_api_key`;
  - `PATCH /api/v1/settings` со старыми полями возвращает `200` и не меняет
    состояние;
  - `SettingsStore.load()` читает JSON с legacy-полями и игнорирует их;
  - `build_resolvers()` никогда не добавляет резолвер с именем `libraries.io`.

### Specs и документация

- `specs/domains/purl-resolution.md`: цепочка без libraries.io; удалить bullet
  про `librariesio.py`; убрать `"libraries.io"` из перечня текущих
  resolver-значений и добавить одно предложение, что исторические записи БД
  могут сохранять `resolver = "libraries.io"`; удалить строки
  `librariesio_enabled`/`librariesio_api_key`; обновить описание retry
  (deps.dev и ecosyste.ms).
- `specs/domains/web-ui.md`: убрать Libraries.io из описания Settings и
  удалить bullet про карточку.
- `specs/architecture/layers.md`: убрать `LibrariesIoResolver` из диаграмм и
  текста, упоминание `validate_librariesio_key`, перечисление
  `librariesio/ecosyste.ms/...` в settings store, примеры resolver-имён.
- `specs/contracts/api-behavior.md`: убрать предложение про невалидный
  libraries.io key; зафиксировать, что неизвестные/legacy-поля настроек
  игнорируются.
- `specs/contracts/openapi.json`: перегенерировать
  `.venv/bin/python scripts/generate_openapi.py`.
- `specs/decisions/`: добавить новый ADR
  `0012-remove-librariesio-resolver.md` со ссылкой на отключение сервиса и
  решения выше; обновить `specs/decisions/README.md`. Старые ADR-0006/0007/0008
  не переписывать и не помечать `Superseded`: их основные решения (async-first,
  deps.dev как fallback, LLM последним) остаются в силе; ADR-0012 лишь убирает
  одного участника цепочки. Это фиксируется строкой в README об изменении
  состава цепочки, а актуальный состав живёт в `domains/purl-resolution.md`.
- `README.md`: убрать libraries.io из списка резолверов, колонку из таблицы
  PURL-типов, note и строку настроек.
- `CONTEXT.md`: обновить описание цепочки и удалить термин
  `LibrariesIoResolver`.
- Исторические `docs/superpowers/specs|plans/2026-06-05-*` не трогать.

### Версия и проверки

- `.venv/bin/python -m pytest -q`
- `npm --prefix frontend run test`
- `npm --prefix frontend run build`
- `.venv/bin/python scripts/check_specs.py`
- `.venv/bin/python -m ruff check src tests` (если ruff установлен)
- финально `.venv/bin/python -m pytest -q --run-e2e` (skip из-за сети/Docker
  отделять от падений)
- `grep -ri libraries` по `src/`, `frontend/src/`, `tests/`, `specs/`,
  `README.md`, `CONTEXT.md` не должен находить действующих ссылок (кроме
  исторических документов и допустимого legacy-теста/строки БД).
- `scripts/bump-version.sh major`, изменения `pyproject.toml` и
  `frontend/package.json` входят в коммит задачи.

## What's left to the builder

- Точный набор frontend-тестов и необходимость обновить снапшоты определяются
  по фактическому падению тестов.
- Нужно ли добавлять отдельный legacy-тест для `PATCH` или достаточно теста
  `SettingsStore` — на усмотрение исполнителя, если поведение покрыто.
