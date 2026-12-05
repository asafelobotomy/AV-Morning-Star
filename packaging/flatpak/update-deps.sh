#!/usr/bin/env bash
# Writes python3-deps.yaml again from requirements-lock.txt (without PyQt6, which the PyQt base
# app brings). Run after changing the lock; needs flatpak, org.kde.Sdk//6.11 and
# flatpak-builder-tools' pip generator (FLATPAK_PIP_GENERATOR=/path/flatpak-pip-generator.py).
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d "$PWD/.deps.XXXXXX"); trap 'rm -rf "$tmp"' EXIT
grep -v -iE '^#|^PyQt6' ../../requirements-lock.txt > "$tmp/req.txt"
TMPDIR=$tmp python3 "${FLATPAK_PIP_GENERATOR:?}" --runtime org.kde.Sdk//6.11 \
    --requirements-file "$tmp/req.txt" --prefer-wheels rapidfuzz --yaml -o python3-deps
