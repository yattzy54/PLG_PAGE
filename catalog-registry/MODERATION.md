# Модерация предложений в онлайн-каталог

Раз в неделю агент (см. [docs/catalog-update-prompt.md](../docs/catalog-update-prompt.md)) забирает открытые Issue с меткой `catalog-proposal` и вносит подтверждённые записи в `catalog-registry/data/catalog.json`.

Проверяется:
- происхождение точных ключей (`au:` и `bundle:`): ключи берутся из предложения или подтверждаются Info.plist, страницей вендора, документацией;
- принадлежность `subcategory` к `category` по `data/taxonomy.json`;
- `productURL` / `docsURL` только `https://`.

Формат и правила проверки заданы в `scripts/build_catalog.py`; CI запускает `python3 -m unittest discover -s catalog-registry/tests` и сборку.
