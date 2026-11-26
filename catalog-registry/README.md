# PlugKeeper Online Catalog

Публичный каталог — один файл `catalog.json`:

```json
{ "version": "2026.11.26-120000", "plugins": [
  { "keys": ["au:aufx.FbQ3.FabF", "bundle:com.fabfilter.Pro-Q.AU.3"], "name": "FabFilter Pro-Q 3", "vendor": "FabFilter",
    "pluginType": "effect", "category": "fx.eq", "subcategory": "fx.eq.parametric",
    "productURL": "https://…", "docsURL": "https://…" } ] }
```

Совпадение с плагином идёт только по `keys`; остальные поля необязательны (кроме `name`). `hardwareModel` — опционально.

- `data/catalog.json` — исходные записи (без `version`).
- `data/taxonomy.json` — срез встроенной таксономии (сверяется тестом `RemoteCatalogTaxonomyParityTests`).
- `scripts/build_catalog.py` — проверка данных и сборка `catalog.json` с версией.

```bash
python3 -m unittest discover -s catalog-registry/tests -v
python3 catalog-registry/scripts/build_catalog.py --out catalog-registry/dist/catalog.json --version 2026.11.26-1
```

## Как данные попадают в каталог
1. Клиент скачивает `catalog.json`, сравнивает с ним свои ручные классификации и по кнопке «Отправить правки…» копирует дифф (JSON-массив записей) и открывает GitHub Issue в `PLG_PAGE`.
2. Раз в неделю агент обрабатывает Issue: [docs/catalog-update-prompt.md](../docs/catalog-update-prompt.md).
3. Публикация: [docs/catalog-publish-prompt.md](../docs/catalog-publish-prompt.md). Файлы для `PLG_PAGE` копирует `scripts/export_to_publish_repo.sh <клон PLG_PAGE>` (ничего не коммитит и не пушит); workflow из `publish/` выкладывает `catalog.json` на GitHub Pages.
