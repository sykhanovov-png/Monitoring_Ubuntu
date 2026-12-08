#!/usr/bin/env bash
#
# install.sh — подготовка окружения и добавление иконки в меню приложений.
#
# Что делает:
#   1. создаёт .venv и устанавливает зависимости;
#   2. создаёт .env из .env.example (если нет);
#   3. устанавливает desktop-иконку в меню приложений текущего пользователя
#      (клик по иконке → запуск сервера + открытие браузера).
#
# Запуск:  ./install.sh
#
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

echo "[install] проект: ${PROJECT_DIR}"

# --- 1. Окружение и зависимости -------------------------------------------
if [ ! -d .venv ]; then
  echo "[install] создаю .venv ..."
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
. .venv/bin/activate
echo "[install] ставлю зависимости ..."
pip install -q --upgrade pip
pip install -q -r requirements.txt
touch .venv/.deps-installed

# --- 2. Конфигурация -------------------------------------------------------
if [ ! -f .env ]; then
  cp .env.example .env
  echo "[install] создан .env — при необходимости поправь в нём PUBLIC_URL под IP машины"
fi

# --- 3. Иконка в меню приложений (для текущего пользователя) ---------------
chmod +x run.sh install.sh

APPS_DIR="$HOME/.local/share/applications"
mkdir -p "$APPS_DIR"
sed "s#__PROJECT_DIR__#${PROJECT_DIR}#g" deploy/system-monitor.desktop \
  > "$APPS_DIR/system-monitor.desktop"
# Обновляем кэш меню, если утилита доступна.
update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true

echo "[install] готово."
echo "  Запуск одной командой:    ${PROJECT_DIR}/run.sh"
echo "  Иконка в меню приложений: 'System Monitor' (клик → запуск + браузер)"
echo
echo "  Для установки иконки ВСЕМ пользователям (нужен root):"
echo "    sudo cp deploy/system-monitor.desktop /usr/share/applications/"
echo "    sudo cp deploy/system-monitor.svg /usr/share/icons/hicolor/scalable/apps/"
