# Specs INDEX

Короткая карта: что читать перед изменением.

| Область | Читать |
|---|---|
| Понять систему целиком | `architecture/layers.md` |
| API: форма запросов, ответов, параметров | `contracts/openapi.json` |
| API: поведение, ошибки, jobs, SSE | `contracts/api-behavior.md` |
| PURL resolution, resolvers, source archive | `domains/purl-resolution.md` |
| Web UI, страницы, i18n, layout | `domains/web-ui.md` |
| SBOM fixing: правила и инварианты | `domains/sbom-fixing.md` |
| История решений | `decisions/README.md` |
| Правила ведения specs | `META.md`, `WORKFLOW.md` |

## Границы

- `specs/` описывает контракты, границы слоёв и инварианты; детали реализации — в коде, docstring и README.
- API-форма генерируется из FastAPI в `contracts/openapi.json`; файл не редактируется вручную.
- ADR — историческая запись. Актуальное поведение ищи в core-спеках, а не в ADR.
