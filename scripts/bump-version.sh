#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYPROJECT="$SCRIPT_DIR/pyproject.toml"
PACKAGE="$SCRIPT_DIR/frontend/package.json"

level="${1:-}"
case "$level" in
  patch|minor|major) ;;
  *) echo "Usage: $0 <patch|minor|major>" >&2; exit 1 ;;
esac

current="$(sed -n 's/^version = "\(.*\)"/\1/p' "$PYPROJECT" | head -n1)"
if ! [[ "$current" =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)$ ]]; then
  echo "Cannot parse current version '$current' from $PYPROJECT" >&2
  exit 1
fi
major="${BASH_REMATCH[1]}"
minor="${BASH_REMATCH[2]}"
patch="${BASH_REMATCH[3]}"

case "$level" in
  major) major=$((major + 1)); minor=0; patch=0 ;;
  minor) minor=$((minor + 1)); patch=0 ;;
  patch) patch=$((patch + 1)) ;;
esac
next="$major.$minor.$patch"

sed -i "s/^version = \".*\"/version = \"$next\"/" "$PYPROJECT"
if [ -f "$PACKAGE" ]; then
  sed -i "0,/\"version\": \"[^\"]*\"/s//\"version\": \"$next\"/" "$PACKAGE"
fi

echo "Version bumped: $current -> $next"
echo "Include $PYPROJECT and $PACKAGE in this task's commit."
