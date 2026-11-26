#!/usr/bin/env bash
# Копирует каталог и файлы публикации в локальную копию публичного репозитория каталога.
# Ничего не коммитит и не пушит. Использование: export_to_publish_repo.sh <путь к клону репозитория каталога>
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "Использование: $0 <путь к клону публичного репозитория каталога>" >&2
  exit 2
fi

SRC_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TARGET="$1"

if [ ! -d "$TARGET/.git" ]; then
  echo "Ошибка: $TARGET не является клоном git-репозитория" >&2
  exit 1
fi
if [ "$(cd "$TARGET" && pwd)" = "$SRC_ROOT" ]; then
  echo "Ошибка: целевой каталог совпадает с репозиторием приложения" >&2
  exit 1
fi

mkdir -p "$TARGET/catalog-registry" "$TARGET/.github/workflows" "$TARGET/.github/ISSUE_TEMPLATE"
rsync -a --delete \
  --exclude 'dist/' --exclude '__pycache__/' --exclude 'publish/' \
  "$SRC_ROOT/catalog-registry/" "$TARGET/catalog-registry/"
cp "$SRC_ROOT/catalog-registry/publish/catalog-registry.yml" "$TARGET/.github/workflows/catalog-registry.yml"
cp "$SRC_ROOT/catalog-registry/publish/catalog_proposal.yml" "$TARGET/.github/ISSUE_TEMPLATE/catalog_proposal.yml"
echo "Готово. Проверьте 'git status' в $TARGET, закоммитьте и отправьте сами."
