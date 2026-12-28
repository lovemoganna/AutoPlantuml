#!/usr/bin/env sh
# AutoPlant Zero-Python Standalone Batch Builder (Linux / macOS / WSL / Docker)
# Runs using ONLY Java 11+ and utils/src/plantuml.jar — zero Python required.
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
JAR_PATH="$ROOT_DIR/utils/src/plantuml.jar"
JAVA_SRC="$ROOT_DIR/scripts/AutoPlantStandalone.java"

if ! command -v java >/dev/null 2>&1; then
  echo "[ERROR] Java 11+ runtime ('java') is required in PATH." >&2
  exit 1
fi
if [ ! -f "$JAR_PATH" ]; then
  echo "[ERROR] Missing bundled PlantUML JAR at $JAR_PATH" >&2
  exit 1
fi

cd "$ROOT_DIR"
exec java -Dfile.encoding=UTF-8 -cp "$JAR_PATH" "$JAVA_SRC" "$@"
