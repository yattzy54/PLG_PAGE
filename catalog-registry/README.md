# PlugKeeper Remote Catalog Registry

Статический реестр онлайн-каталога PlugKeeper v1.

## Структура
- `data/vendors.json` — справочник вендоров и однозначных `auManufacturerCodes`
- `data/vendor_aliases.json` — алиасы производителей
- `data/taxonomy.json` — срез встроенной таксономии `TaxonomyCatalog`
- `data/plugins.json` — записи плагинов с точными ключами `au:` и `bundle:`
- `scripts/build_registry.py` — детерминированный генератор и валидатор
- `schema/` — JSON-схемы контракта v1
- `fixtures/` — общие тестовые фикстуры RC-00

## Сборка
```bash
python3 catalog-registry/scripts/build_registry.py \
  --data-dir catalog-registry/data \
  --out-dir catalog-registry/dist \
  --version 2026.11.26-1 \
  --generated-at 2026-11-26T12:00:00Z
```

## Тесты
```bash
python3 -m unittest discover -s catalog-registry/tests -v
```

## Сохранение выпусков и откат
```bash
python3 catalog-registry/scripts/retain_releases.py --site-url https://<owner>.github.io/<repo> --out-dir catalog-registry/dist
python3 catalog-registry/scripts/build_registry.py --data-dir catalog-registry/data --out-dir catalog-registry/dist --rollback-to <версия>
```

## Обновление данных
Промт для агента: [docs/catalog-update-prompt.md](../docs/catalog-update-prompt.md).

## Публикация
Pages включён в публичном репозитории `yattzy54/PLG_PAGE` (Settings → Pages → Source: GitHub Actions). Файлы для него лежат в `publish/`; копирует их скрипт:
```bash
catalog-registry/scripts/export_to_publish_repo.sh <путь к клону PLG_PAGE>
```
Скрипт ничего не коммитит и не пушит. Затем в клоне: `git add -A && git commit && git push`.
