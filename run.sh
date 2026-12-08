#!/usr/bin/env bash
#
# run.sh — запуск system-monitor ОДНОЙ командой.
#
# Что делает автоматически:
#   1. создаёт виртуальное окружение .venv (если его нет);
#   2. ставит зависимости из requirements.txt (если файл новее маркера);
#   3. создаёт .env из .env.example (если .env ещё нет);
#   4. запускает uvicorn на HOST:PORT, взятых из .env.
#
# Использование:
#   ./run.sh          # просто запустить сервер
#   ./run.sh --open   # запустить сервер и открыть браузер
#
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

# --- 1. Виртуальное окружение ---------------------------------------------
if [ ! -d .venv ]; then
  echo "[run] создаю виртуальное окружение .venv ..."
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
. .venv/bin/activate

# --- 2. Зависимости --------------------------------------------------------
# Переустанавливаем только если requirements.txt новее маркера установки.
DEPS_MARKER=".venv/.deps-installed"
if [ ! -f "$DEPS_MARKER" ] || [ requirements.txt -nt "$DEPS_MARKER" ]; then
  echo "[run] устанавливаю зависимости ..."
  pip install -q --upgrade pip
  pip install -q -r requirements.txt
  touch "$DEPS_MARKER"
fi

# --- 3. Конфигурация -------------------------------------------------------
if [ ! -f .env ]; then
  echo "[run] создаю .env из .env.example"
  cp .env.example .env
fi
# Читаем HOST/PORT из .env БЕЗ исполнения файла (безопаснее, чем `source`:
# .env не может выполнить произвольный shell-код).
read_env() {
  [ -f .env ] || return 0
  grep -E "^[[:space:]]*$1=" .env | tail -n1 | cut -d= -f2- \
    | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//'
}

HOST="${HOST:-$(read_env HOST)}"
PORT="${PORT:-$(read_env PORT)}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"

echo "[run] system-monitor слушает ${HOST}:${PORT}"
echo "[run] открой в браузере: http://localhost:${PORT}  (или http://<IP-машины>:${PORT})"

# --- 4. Необязательно: открыть браузер -------------------------------------
if [ "${1:-}" = "--open" ]; then
  ( sleep 2; xdg-open "http://localhost:${PORT}" >/dev/null 2>&1 || true ) &
fi

exec uvicorn app.main:app --host "$HOST" --port "$PORT"
