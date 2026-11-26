# Модерация предложений в онлайн-каталог

1. Пользователь формирует JSON в приложении (без локальных путей, пользовательских имён, заметок, тегов и лицензий) и открывает Issue по шаблону `catalog_proposal.yml`.
2. Модератор проверяет:
   - происхождение точных `CatalogKey` (`au:` и `bundle:`);
   - соответствие `vendorId` из `catalog-registry/data/vendors.json`;
   - принадлежность `subcategory` к `category` по `catalog-registry/data/taxonomy.json`;
   - корректность `productURL` / `docsURL` (только `https://`).
3. После проверки модератор добавляет запись в `catalog-registry/data/plugins.json` и открывает PR.
4. CI запускает `python3 -m unittest discover -s catalog-registry/tests -v` и `build_registry.py` перед публикацией.
