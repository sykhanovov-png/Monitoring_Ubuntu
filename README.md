# system-monitor

Веб-дашборд мониторинга локальной машины: CPU, RAM, диски, сеть, процессы
и интегральный **health-score 0–100**. Бэкенд на FastAPI + psutil, фронт —
один HTML + Chart.js (CDN), без сборщиков.

Доступ по адресу: **http://10.100.30.222:8000**

---

## Возможности

- **CPU**: общая загрузка, по ядрам, load average (1/5/15), температура.
- **RAM**: total / used / free / available / cached.
- **Swap**: total / used / free / процент использования (отдельная карточка).
- **Диск**: использование по всем точкам монтирования + суммарный I/O read/write.
- **Здоровье**: uptime, число процессов, топ-5 по CPU/RAM, статус сети.
- **Запущенные приложения**: процессы, сгруппированные по имени, с суммарными CPU/RAM.
- **Health-score 0–100** с цветом (green / yellow / red).
- Дашборд обновляется каждые **2 секунды**; графики CPU% и RAM% хранят
  последние **60 точек**.

---

## Стек

- Python 3.12+, `psutil`, `fastapi`, `uvicorn`, `jinja2`, `pydantic`, `pydantic-settings`, `python-dotenv`
- Фронт: `app/templates/index.html` + `app/static/app.js` + Chart.js (CDN)

---

## Структура проекта

```
system-monitor/
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI: роуты + lifespan (прогрев psutil)
│   ├── config.py                # настройки из .env (pydantic-settings)
│   ├── collectors/
│   │   ├── __init__.py
│   │   ├── cpu.py               # collect() -> dict
│   │   ├── memory.py            # collect() -> dict
│   │   ├── disk.py              # collect() -> dict
│   │   └── system.py            # collect() -> dict
│   ├── services/
│   │   ├── __init__.py
│   │   └── health.py            # health-score + checks[]
│   ├── templates/
│   │   └── index.html           # тёмный адаптивный дашборд
│   └── static/
│       └── app.js               # fetch('api/metrics') каждые 2с + Chart.js
├── tests/
│   ├── test_collectors.py       # pytest с mock psutil
│   ├── test_resilience.py       # отказоустойчивость коллекторов
│   └── test_security.py         # заголовки, токен, валидация
├── deploy/
│   ├── system-monitor.service   # systemd-unit (0.0.0.0:8000)
│   ├── system-monitor.desktop   # иконка в меню приложений (launcher)
│   └── system-monitor.svg       # сама иконка
├── run.sh                       # запуск одной командой (venv + deps + .env + uvicorn)
├── install.sh                   # авто-подготовка окружения + установка иконки
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 1. Установка

```bash
# из каталога проекта
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

# создаём .env из шаблона
cp .env.example .env
```

Отредактируй `.env` при необходимости:

```dotenv
HOST=0.0.0.0
PORT=8000
PUBLIC_URL=http://10.100.30.222:8000
LOG_LEVEL=INFO
DISK_EXCLUDE_FSTYPES=tmpfs,devtmpfs,overlay,squashfs,ramfs,autofs
DISK_EXCLUDE_MOUNTPOINTS=/boot/efi,/snap,/var/lib/docker
TOP_PROCESSES=5
TOP_APPS=15
```

---

## 2. Локальный запуск

```bash
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Открыть в браузере: <http://127.0.0.1:8000>

> `--host 0.0.0.0` обязателен — иначе сервис будет слушать только localhost
> и не будет доступен по IP машины.

---

## 3. Доступ по сети (http://10.100.30.222:8000)

### 3.1. Узнать / зафиксировать IP

```bash
ip -4 addr show
# либо короче:
hostname -I
```

Найди адрес нужного интерфейса (например, `10.100.30.222/24`) и, если нужно,
зафиксируй статический IP через netplan/NetworkManager. Публичный адрес
пропиши в `.env` (`PUBLIC_URL`).

### 3.2. Открыть порт в firewall (ufw)

```bash
sudo ufw allow 8000/tcp
sudo ufw status
```

### 3.3. Проверка локально и с другой машины

```bash
# на самой машине
curl http://10.100.30.222:8000/api/health

# с другой машины в той же сети
curl http://10.100.30.222:8000/api/health
```

Ожидаемый ответ — JSON вида:

```json
{
  "status": "green",
  "score": 100,
  "checks": [
    {"name": "cpu", "value": 4.2, "threshold": 90.0, "ok": true, "penalty": 0}
  ]
}
```

> Во фронтенде **не хардкодится IP**: все запросы идут по относительным путям
> (`api/metrics`), поэтому дашборд одинаково работает и по `localhost:8000`,
> и по `10.100.30.222:8000`. Фактический хост виден в шапке страницы
> (`window.location.host`).

---

## 4. Автозапуск через systemd

1. Скопируй проект в `/opt/system-monitor` и подставь путь/пользователя
   в `deploy/system-monitor.service` (`User`, `Group`, `WorkingDirectory`,
   `ExecStart`, `EnvironmentFile`).

2. Установи unit:

```bash
sudo cp deploy/system-monitor.service /etc/systemd/system/system-monitor.service
sudo systemctl daemon-reload
sudo systemctl enable --now system-monitor
```

3. Проверь статус и логи:

```bash
systemctl status system-monitor
journalctl -u system-monitor -f
```

После перезагрузки сервис поднимется автоматически и продолжит слушать
`0.0.0.0:8000`.

---

## 5. Проверка, что порт слушается

```bash
ss -tlnp | grep 8000
```

Ожидаемо (важно, чтобы адрес был `0.0.0.0:8000`, а не `127.0.0.1:8000`):

```
LISTEN 0  ...  0.0.0.0:8000  0.0.0.0:*  users:(("uvicorn",pid=...,fd=...))
```

---

## 6. Если недоступно с других машин

Проверяй по порядку:

1. **Firewall**
   - `sudo ufw status` — должен быть разрешён `8000/tcp`.
   - Проверь также nftables/iptables, если ufw не используется.
2. **Адрес прослушивания**
   - `ss -tlnp | grep 8000` — должно быть `0.0.0.0:8000`, а не `127.0.0.1:8000`.
   - Убедись, что запуск с `--host 0.0.0.0` и в `.env` `HOST=0.0.0.0`.
3. **IP-адрес и маршрутизация**
   - `ip -4 addr show` — есть ли `10.100.30.222` на интерфейсе.
   - `ping 10.100.30.222` с клиента; проверь VLAN/подсеть и MAC-фильтры.
4. **SELinux / AppArmor**
   - `getenforce` (если `Enforcing`) — разреши привязку к порту:
     `sudo semanage port -a -t http_port_t -p tcp 8000`
     или временно `sudo setenforce 0` для диагностики.
   - AppArmor: `sudo aa-status` — проверь профили, блокирующие сеть/чтение `/sys`.
5. **IP forwarding** (если трафик идёт через эту машину как шлюз):
   - `sysctl net.ipv4.ip_forward` (должно быть `1`), включить:
     `sudo sysctl -w net.ipv4.ip_forward=1`
     и закрепить в `/etc/sysctl.d/99-forward.conf`.
6. **Прочее**: облачные security-groups, прокси/обратный прокси, дублирующийся IP.

---

## 7. Перенос проекта на другую машину

Проект самодостаточный: достаточно скопировать исходники и пересоздать
виртуальное окружение. Переносить `.venv` между машинами **нельзя** — он
привязан к путям и версии Python.

### 7.1. Что копировать

Копируй только исходники, исключая окружение, кэши и секреты:

```bash
# вариант 1: rsync с исключениями
rsync -av --exclude '.venv' --exclude '__pycache__' --exclude '.env' \
      --exclude '.pytest_cache' \
      ./ user@newhost:/opt/system-monitor/

# вариант 2: через git
git clone <repo-url> /opt/system-monitor
```

> `.env` не переносим — на новой машине он свой (другой IP, возможно другие
> диски). Он создаётся из `.env.example`.

### 7.2. Требования на новой машине

- Python 3.12+ (`python3 --version`).
- Системные пакеты для сборки `psutil`, если нет готового wheel:
  `sudo apt install -y python3-venv python3-dev gcc` (Ubuntu/Debian).
- При желании — `ufw` для открытия порта.

### 7.3. Установка и запуск

```bash
cd /opt/system-monitor
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

cp .env.example .env
# узнай IP новой машины и поправь PUBLIC_URL:
ip -4 addr show
# HOST=0.0.0.0 и PORT=8000 оставляем как есть

# проверка
pytest -q

# запуск
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Открой в браузере `http://<IP-новой-машины>:8000`.

### 7.4. Сеть на новой машине

```bash
sudo ufw allow 8000/tcp
ss -tlnp | grep 8000                 # должно быть 0.0.0.0:8000
curl http://<IP-новой-машины>:8000/api/health
```

### 7.5. Автозапуск на новой машине

```bash
# при необходимости подправь User/Group и пути в unit-файле
sudo cp deploy/system-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now system-monitor
systemctl status system-monitor
```

### 7.6. На что обратить внимание при переносе

- **IP в `.env`**: `PUBLIC_URL` должен указывать на адрес новой машины.
  Во фронтенде IP не хардкодится (относительные пути), поэтому дашборд
  открывается по любому адресу автоматически.
- **Диски**: при необходимости скорректируй `DISK_EXCLUDE_FSTYPES` и
  `DISK_EXCLUDE_MOUNTPOINTS` под разметку новой машины.
- **Температура**: если нет `/sys/class/thermal`, значение будет `null` —
  это нормально (graceful fallback).
- **Права**: для топа процессов по всем пользователям сервису лучше
  запускаться под пользователем с достаточными правами.
- **Порт занят**: смени `PORT` в `.env` и в `ExecStart` unit-файла.
- **Обратный прокси** (nginx/caddy): проксируй на `127.0.0.1:8000`, тогда
  наружу можно отдавать 80/443, а uvicorn держать на loopback.

---

## 8. Запуск одной командой и иконка в меню приложений

### 8.1. Одна команда

```bash
./run.sh            # подготовит .venv, поставит зависимости, создаст .env и запустит сервер
./run.sh --open     # то же + автоматически откроет браузер
```

[`run.sh`](run.sh:1) идемпотентен: при повторных запусках venv и зависимости
не переустанавливаются (пока `requirements.txt` не изменился). Адрес и порт
берутся из `.env` (`HOST`, `PORT`). Скрипт сам создаёт `.venv`, ставит
зависимости и копирует `.env` из `.env.example`, если его ещё нет.

### 8.2. Иконка в меню приложений

```bash
./install.sh
```

[`install.sh`](install.sh:1) подготовит окружение и установит desktop-иконку
**System Monitor** в меню приложений текущего пользователя
(`~/.local/share/applications/system-monitor.desktop`). **Клик по иконке**
запускает сервер и открывает браузер.

Файлы лаунчера:

- [`deploy/system-monitor.desktop`](deploy/system-monitor.desktop:1) — описание иконки
  (`Exec=.../run.sh --open`, `Icon=.../deploy/system-monitor.svg`);
- [`deploy/system-monitor.svg`](deploy/system-monitor.svg:1) — сама иконка.

Установка иконки **всем** пользователям (нужен root):

```bash
sudo cp deploy/system-monitor.desktop /usr/share/applications/
sudo cp deploy/system-monitor.svg /usr/share/icons/hicolor/scalable/apps/
```

> Если иконка не появилась сразу — выйди и зайди в сессию заново либо выполни
> `update-desktop-database ~/.local/share/applications`.

### 8.3. Автозапуск при старте системы (без кликов)

Чтобы сервис поднимался сам после ребута (в т.ч. без графической сессии),
используй systemd — см. раздел 4:

```bash
sudo cp deploy/system-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now system-monitor
```

---

## 9. Безопасность и отказоустойчивость

### 9.1. Что проверено и исправлено

| Область | Находка | Исправление |
|---------|---------|-------------|
| Блокировка event loop | эндпоинты `async def` вызывали psutil синхронно | эндпоинты сделаны `def` — выполняются в threadpool |
| Заголовки безопасности | отсутствовали | CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` |
| Доступ без аутентификации | порт `0.0.0.0` открыт всем в сети | опциональный `AUTH_TOKEN` (Bearer или `?token=`) |
| Утечка стектрейсов | возможен `500` с деталями | глобальный обработчик → аккуратный JSON `500` |
| Сбои psutil | `psutil.Error` не перехватывался | перехват `psutil.Error` в коллекторах (метрики → нули/`null`) |
| Валидация ввода | — | `top` ограничен (`ge=1, le=50/200`) → `422` |
| `run.sh` исполнял `.env` | возможен произвольный shell-код | `HOST`/`PORT` читаются без `source` |
| XSS | вывод через `innerHTML` | таблицы строятся DOM-узлами (`textContent`) |

### 9.2. Аутентификация (AUTH_TOKEN)

По умолчанию выключена (ок для доверенной локальной сети). Включить:

```bash
TOKEN=$(openssl rand -hex 24)      # сгенерировать токен
echo "AUTH_TOKEN=${TOKEN}" >> .env # прописать в .env
# перезапустить сервис (./run.sh или systemctl restart system-monitor)
```

После этого API требует токен:

```bash
# заголовком
curl -H "Authorization: Bearer ${TOKEN}" http://10.100.30.222:8000/api/health
# или в query
curl "http://10.100.30.222:8000/api/health?token=${TOKEN}"
```

Дашборд в браузере: открой `http://10.100.30.222:8000/?token=<TOKEN>` —
фронтенд сам подставит токен в запросы. Страница `/` остаётся публичной
(отдаёт только HTML), защищены именно эндпоинты `/api/*`. Сравнение токена —
constant-time (`secrets.compare_digest`).

### 9.3. Отказоустойчивость

- Любой сбой psutil (`OSError`, `psutil.Error`, `PermissionError`) не роняет
  сервер: метрика отдаётся как `0`/`null`, ошибка пишется в лог.
- Необработанные исключения перехватываются глобальным обработчиком → `500`
  с телом `{"detail": "Internal Server Error"}` (без стектрейса клиенту).
- Блокирующие вызовы psutil вынесены в threadpool (sync-эндпоинты) — сервер
  остаётся отзывчивым под нагрузкой.
- systemd-unit использует `Restart=on-failure` — сервис перезапустится при падении.

### 9.4. Тесты

```bash
pytest -q
```

- [`tests/test_resilience.py`](tests/test_resilience.py:1) — сбои psutil не ломают коллекторы;
- [`tests/test_security.py`](tests/test_security.py:1) — заголовки, токен, валидация.

### 9.5. Рекомендации для продакшена

- Держи сервис за обратным прокси (nginx/caddy) с TLS, а uvicorn — на loopback.
- Обязательно задай `AUTH_TOKEN`, если порт доступен из сети.
- Ограничь доступ на уровне firewall (только доверенные подсети).
- Регулярно обновляй зависимости (`pip install -U -r requirements.txt`).

---

## API

| Метод | Путь | Описание |
|-------|------|----------|
| GET | `/` | HTML-дашборд |
| GET | `/api/health` | `{status, score, checks[]}` |
| GET | `/api/metrics` | Полный снимок метрик + health |
| GET | `/api/metrics/cpu` | Метрики CPU |
| GET | `/api/metrics/memory` | Метрики памяти |
| GET | `/api/metrics/disk` | Метрики дисков |
| GET | `/api/metrics/system` | uptime, процессы, приложения, сеть |
| GET | `/api/metrics/processes?top=5` | Топ процессов по CPU/RAM |
| GET | `/api/metrics/apps?top=15` | Запущенные приложения (процессы по имени) |
| GET | `/api/metrics/swap` | Метрики swap-памяти |

---

## Health-score

Старт с 100, затем вычитаются штрафы:

| Проверка | Порог | Штраф |
|----------|-------|-------|
| CPU | `> 90%` / `> 70%` | `-30` / `-15` |
| RAM | `> 90%` / `> 75%` | `-25` / `-10` |
| Диск (макс. раздел) | `> 90%` / `> 80%` | `-25` / `-10` |
| load_avg(1) | `> 2 * cpu_count` | `-10` |

Итог ограничивается диапазоном `0..100`. Цвет: `green` (≥85), `yellow` (≥60),
`red` (<60). Ответ содержит `checks[]` с полями `{name, value, threshold, ok, penalty}`.

---

## Тесты

```bash
source .venv/bin/activate
pytest -q
```

Тесты полностью мокают `psutil`, поэтому не зависят от реального железа.

---

## Graceful fallback

Приложение устойчиво к отсутствию отдельных интерфейсов psutil/ядра:

- Температура: `/sys/class/thermal/thermal_zone*/temp` → затем
  `psutil.sensors_temperatures()` → иначе `None`.
- `disk_io_counters`, `swap_memory`, `net_io_counters`, `net_if_stats`,
  `getloadavg` — защищённые обращения; при недоступности возвращается `null`
  либо нулевые значения, ошибки пишутся в лог (никаких `except: pass`).

---

## .gitignore

> Примечание: файл `.gitignore` в этом рабочем окружении заблокирован
> правилами ignore. Если он отсутствует — создай его вручную с содержимым:

```gitignore
# --- Python ---
__pycache__/
*.py[cod]
*$py.class
*.egg-info/
.eggs/
build/
dist/

# --- Виртуальные окружения ---
.venv/
venv/
env/
ENV/

# --- Переменные окружения (секреты не коммитим) ---
.env
.env.local

# --- Тесты / покрытие ---
.pytest_cache/
.coverage
.coverage.*
htmlcov/
.tox/

# --- Логи ---
*.log

# --- IDE / OS ---
.vscode/
.idea/
*.swp
.DS_Store
```
