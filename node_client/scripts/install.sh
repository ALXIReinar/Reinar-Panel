#!/bin/bash

set -e  # Выход при ошибке

# Цвета для вывода
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Константы
INSTALL_BASE="/opt/reinar_panel"
INSTALL_DIR="$INSTALL_BASE/node"
# Версия Python нод-клиента. Системный python3 не используется: в Ubuntu 22.04 он 3.10,
# поэтому интерпретатор ставит uv — в каталог установки, не трогая систему
PYTHON_VERSION="3.12"
UV_DIR="$INSTALL_DIR/uv"
SERVICE_NAME="reinar-node"
TEMPLATE_SERVICE_NAME="reinar-node-templates"
DEFAULT_TEMPLATE_RUNNER_SOCKET="/run/reinar-template/runner.sock"

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  Reinar Node Client - Установка${NC}"
echo -e "${BLUE}========================================${NC}\n"

# Проверка прав root
if [[ $EUID -ne 0 ]]; then
   echo -e "${RED}Ошибка: Скрипт должен быть запущен с правами root${NC}"
   echo "Используйте: sudo bash install.sh"
   exit 1
fi

echo -e "${GREEN}✓${NC} Права root подтверждены"

# Определение директории скрипта
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

NODE_CLIENT_DIR="$(dirname "$SCRIPT_DIR")"
TEMPLATE_RUNNER_DIR="$(dirname "$NODE_CLIENT_DIR")/template_runner"


# Проверка наличия необходимых файлов
echo -e "\n${YELLOW}Проверка исходных файлов...${NC}"
REQUIRED_FILES=("requirements.txt" "main.py" "config.py")
REQUIRED_DIRS=("api" "schemas")

for file in "${REQUIRED_FILES[@]}"; do
    if [ ! -f "$NODE_CLIENT_DIR/$file" ]; then
        echo -e "${RED}✗${NC} Файл не найден: $file"
        echo "Убедитесь, что скрипт запущен из директории node_client/"
        exit 1
    fi
done

for dir in "${REQUIRED_DIRS[@]}"; do
    if [ ! -d "$NODE_CLIENT_DIR/$dir" ]; then
        echo -e "${RED}✗${NC} Директория не найдена: $dir"
        echo "Убедитесь, что скрипт запущен из директории node_client/"
        exit 1
    fi
done

if [ ! -f "$TEMPLATE_RUNNER_DIR/server.py" ]; then
    echo -e "${RED}✗${NC} Не найден пакет template_runner рядом с каталогом node_client/"
    exit 1
fi

echo -e "${GREEN}✓${NC} Все необходимые файлы найдены"

# Единый путь Unix-сокета для юнита исполнителя, .env.node.prod (нод-клиента) и проверки готовности.
# Разрешаем и проверяем до любых изменений системы и остановки сервисов, чтобы ошибочный путь не оставил ноду выключенной.
if [ -z "$TEMPLATE_RUNNER_SOCKET" ] && [ -f "$INSTALL_DIR/.env.node.prod" ]; then
    TEMPLATE_RUNNER_SOCKET="$(grep -E '^TEMPLATE_RUNNER_SOCKET=' "$INSTALL_DIR/.env.node.prod" | tail -n 1 | cut -d= -f2- | sed -E "s/^[[:space:]]*['\"]?//; s/['\"]?[[:space:]]*$//" || true)"
fi
if [ -z "$TEMPLATE_RUNNER_SOCKET" ] && [ -f /etc/reinar-template-runner ]; then
    TEMPLATE_RUNNER_SOCKET="$(grep -E '^TEMPLATE_RUNNER_SOCKET=' /etc/reinar-template-runner | tail -n 1 | cut -d= -f2- | sed -E "s/^[[:space:]]*['\"]?//; s/['\"]?[[:space:]]*$//" || true)"
fi
TEMPLATE_RUNNER_SOCKET="${TEMPLATE_RUNNER_SOCKET:-$DEFAULT_TEMPLATE_RUNNER_SOCKET}"
if [[ "$TEMPLATE_RUNNER_SOCKET" == /var/run/* ]]; then
    TEMPLATE_RUNNER_SOCKET="/run/${TEMPLATE_RUNNER_SOCKET#/var/run/}"
fi
if ! [[ "$TEMPLATE_RUNNER_SOCKET" =~ ^/run/reinar-template/([A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+$ ]] \
    || [[ "${TEMPLATE_RUNNER_SOCKET}/" == */./* ]] \
    || [[ "${TEMPLATE_RUNNER_SOCKET}/" == */../* ]]; then
    echo -e "${RED}✗${NC} Некорректный путь TEMPLATE_RUNNER_SOCKET: '${TEMPLATE_RUNNER_SOCKET}'"
    echo -e "${YELLOW}  Поддерживаются только пути в зарезервированном каталоге /run/reinar-template/ (RuntimeDirectory для DynamicUser), например ${DEFAULT_TEMPLATE_RUNNER_SOCKET}${NC}"
    exit 1
fi
SOCKET_DIR="$(dirname "$TEMPLATE_RUNNER_SOCKET")"
PROXY_SOCKET_EXAMPLE="${SOCKET_DIR}/core-0123456789abcdef.sock"
if [ "${#TEMPLATE_RUNNER_SOCKET}" -gt 107 ] || [ "${#PROXY_SOCKET_EXAMPLE}" -gt 107 ]; then
    echo -e "${RED}✗${NC} Слишком длинный путь сокета (лимит AF_UNIX — 107 байт; runner=${#TEMPLATE_RUNNER_SOCKET}, прокси ядра=${#PROXY_SOCKET_EXAMPLE}): '${TEMPLATE_RUNNER_SOCKET}'"
    exit 1
fi
RUNTIME_DIR_NAME="${SOCKET_DIR#/run/}"
echo -e "${GREEN}✓${NC} Сокет исполнителя шаблонов: ${TEMPLATE_RUNNER_SOCKET}"

if [ -z "$CI" ]; then
    echo -e "\nОбновление системы"
    apt install uuid-runtime jq unzip curl ca-certificates
    apt-get update -y && apt-get upgrade -y
fi

echo -e "\nНастройка имени Ноды"

# NODE_TITLE должен совпадать с названием физической ноды в админке (nodes.title):
# по нему нод-клиент при старте запрашивает свои виртуальные ноды (/startup).
# NODE_NAME — устаревшее имя переменной, принимаем его для совместимости.
NODE_TITLE=${NODE_TITLE:-$NODE_NAME}
# Те же правила, что у админки (web/schemas/node_schema.py): до 64 символов, без символов, ломающих URL и sed
node_title_problem() {
    if [ -z "$NODE_TITLE" ]; then
        echo "пустое"
    elif [ ${#NODE_TITLE} -gt 64 ]; then
        echo "длиннее 64 символов"
    elif [[ "$NODE_TITLE" == *[\/\\\&\#\?%\'\"]* ]]; then
        echo "содержит недопустимые символы (разрешены буквы, цифры, пробел, _ . -)"
    fi
}
while [ -n "$(node_title_problem)" ]; do
    if [ -n "$NODE_TITLE" ]; then
        echo -e "${RED}✗${NC} Имя ноды $(node_title_problem)"
    fi
    read -p "Введите имя ноды (как физическая нода называется в админ панели, до 64 символов): " NODE_TITLE
done

# Интерактивный выбор порта
echo -e "\n${YELLOW}Настройка порта для Node Client${NC}"
DEFAULT_PORT=8100
if [ -z "$NODE_PORT" ]; then
    while true; do
        read -p "Введите порт для API (по умолчанию $DEFAULT_PORT): " USER_PORT
        USER_PORT=${USER_PORT:-$DEFAULT_PORT}

        # Проверка что порт - число
        if ! [[ "$USER_PORT" =~ ^[0-9]+$ ]]; then
            echo -e "${RED}✗${NC} Ошибка: Порт должен быть числом"
            continue
        fi

        # Проверка диапазона портов
        if [ "$USER_PORT" -lt 1024 ] || [ "$USER_PORT" -gt 65535 ]; then
            echo -e "${RED}✗${NC} Ошибка: Порт должен быть в диапазоне 1024-65535"
            continue
        fi

        # Проверка занятости порта
        if lsof -Pi :$USER_PORT -sTCP:LISTEN -t >/dev/null 2>&1; then
            echo -e "${RED}✗${NC} Порт $USER_PORT уже занят"
            echo -e "${YELLOW}Процесс использующий порт:${NC}"
            lsof -Pi :$USER_PORT -sTCP:LISTEN
            read -p "Выбрать другой порт? (y/N): " -n 1 -r
            echo
            if [[ ! $REPLY =~ ^[Yy]$ ]]; then
                echo -e "${YELLOW}Установка отменена${NC}"
                exit 1
            fi
            continue
        fi

        echo -e "${GREEN}✓${NC} Порт $USER_PORT доступен"
        break
    done

    NODE_PORT=$USER_PORT
fi

if [ -z "$CI" ]; then
  echo -e "${YELLOW} Настройка пересылки пакетов (Необходимо для работы xray, sing-box, e.t.c)"

  echo "net.ipv4.ip_forward=1" > /etc/sysctl.d/99-custom-forwarding.conf
  echo "net.ipv6.conf.all.forwarding=1" >> /etc/sysctl.d/99-custom-forwarding.conf
fi

sysctl --system > /dev/null

# Запрос приватного IP админки
echo -e "\n${YELLOW}Настройка приватной сети${NC}"
DEFAULT_ADMIN_IP="10.0.0.1"

if [ -z "$ADMIN_PANEL_PRIVATE_IP" ]; then
    read -p "Введите приватный IP админ-панели (по умолчанию $DEFAULT_ADMIN_IP): " ADMIN_PANEL_PRIVATE_IP
fi
ADMIN_PANEL_PRIVATE_IP=${ADMIN_PANEL_PRIVATE_IP:-$DEFAULT_ADMIN_IP}

echo -e "${GREEN}✓${NC} Приватный IP админки: $ADMIN_PANEL_PRIVATE_IP"

# Приватный IP для бинда нод-клиента (не 0.0.0.0 в prod)
if [ -z "$NODE_BIND_HOST" ] && [ -f "$INSTALL_DIR/.env.node.prod" ]; then
    NODE_BIND_HOST="$(grep -E '^NODE_BIND_HOST=' "$INSTALL_DIR/.env.node.prod" | tail -n 1 | cut -d= -f2- || true)"
fi
if [ -z "$NODE_BIND_HOST" ]; then
    if [ -n "$CI" ]; then
        NODE_BIND_HOST="127.0.0.1"
    else
        read -p "Введите приватный IP этой ноды для бинда API (например 10.0.0.2, не 0.0.0.0): " NODE_BIND_HOST
    fi
fi
if [ -z "$NODE_BIND_HOST" ] || [ "$NODE_BIND_HOST" = "0.0.0.0" ]; then
    echo -e "${RED}✗${NC} NODE_BIND_HOST не может быть пустым или 0.0.0.0"
    exit 1
fi
echo -e "${GREEN}✓${NC} Хост бинда нод-клиента: $NODE_BIND_HOST"

# Общий секрет X-Node-Secret для авторизации запросов от админки
if [ -z "$NODE_CLIENT_SECRET" ] && [ -f "$INSTALL_DIR/.env.node.prod" ]; then
    NODE_CLIENT_SECRET="$(grep -E '^NODE_CLIENT_SECRET=' "$INSTALL_DIR/.env.node.prod" | tail -n 1 | cut -d= -f2- || true)"
fi
if [ -z "$NODE_CLIENT_SECRET" ]; then
    if [ -n "$CI" ]; then
        NODE_CLIENT_SECRET="$(openssl rand -hex 32 2>/dev/null || python3 -c 'import secrets; print(secrets.token_hex(32))')"
    else
        read -p "Введите NODE_CLIENT_SECRET (оставьте пустым для автогенерации): " NODE_CLIENT_SECRET
        if [ -z "$NODE_CLIENT_SECRET" ]; then
            NODE_CLIENT_SECRET="$(openssl rand -hex 32 2>/dev/null || python3 -c 'import secrets; print(secrets.token_hex(32))')"
        fi
    fi
fi
echo -e "${GREEN}✓${NC} Секрет NODE_CLIENT_SECRET настроен"

# Порт админки: нод-клиент при старте запрашивает у неё свои виртуальные ноды (/startup).
# Значения по умолчанию нет намеренно — ошибочный порт тихо оставил бы ноду без инициализации
while ! [[ "$ADMIN_PANEL_PORT" =~ ^[0-9]+$ ]] || [ "$ADMIN_PANEL_PORT" -lt 1 ] || [ "$ADMIN_PANEL_PORT" -gt 65535 ]; do
    if [ -n "$CI" ]; then
        echo -e "${RED}✗${NC} ADMIN_PANEL_PORT не задан или неверен: '${ADMIN_PANEL_PORT}'"
        exit 1
    fi
    if [ -n "$ADMIN_PANEL_PORT" ]; then
        echo -e "${RED}✗${NC} Порт должен быть числом от 1 до 65535"
    fi
    read -p "Введите порт админ-панели: " ADMIN_PANEL_PORT
done
echo -e "${GREEN}✓${NC} Порт админки: $ADMIN_PANEL_PORT"

# Остановка существующих сервисов перед обновлением кода и виртуального окружения
for unit in "$SERVICE_NAME" "$TEMPLATE_SERVICE_NAME"; do
    unit_state="$(systemctl is-active "$unit" 2>/dev/null || true)"
    if [ -n "$unit_state" ] && [ "$unit_state" != "inactive" ] && [ "$unit_state" != "unknown" ] && [ "$unit_state" != "not-found" ]; then
        echo -e "\n${YELLOW}Остановка существующего сервиса ${unit}...${NC}"
        systemctl stop "$unit"
        echo -e "${GREEN}✓${NC} Сервис ${unit} остановлен"
    fi
done

# Создание директории установки и защищённого каталога бэкапов
echo -e "\n${YELLOW}Создание директории ${INSTALL_DIR}...${NC}"
mkdir -p "$INSTALL_DIR"
mkdir -p /var/lib/reinar_panel/backups
chmod 0700 /var/lib/reinar_panel /var/lib/reinar_panel/backups
echo -e "${GREEN}✓${NC} Директория создана"

# Копирование файлов
echo -e "\n${YELLOW}Копирование файлов приложения...${NC}"

# Копируем папку node_client и пакет template_runner, удаляя устаревшие модули прежней установки
if [ "$NODE_CLIENT_DIR" != "$INSTALL_DIR/node_client" ]; then
    rm -rf "$INSTALL_DIR/node_client/template_runtime"
    rm -f "$INSTALL_DIR/node_client/api/sandbox/ast_validator.py" "$INSTALL_DIR/node_client/api/sandbox/compiler.py"
    mkdir -p "$INSTALL_DIR/node_client"
    cp -r "$NODE_CLIENT_DIR"/* "$INSTALL_DIR/node_client"
fi
if [ "$TEMPLATE_RUNNER_DIR" != "$INSTALL_DIR/template_runner" ]; then
    rm -rf "$INSTALL_DIR/template_runner"
    mkdir -p "$INSTALL_DIR/template_runner/core" "$INSTALL_DIR/template_runner/runtime"
    install -m 0644 "$TEMPLATE_RUNNER_DIR/"*.py "$INSTALL_DIR/template_runner/"
    install -m 0644 "$TEMPLATE_RUNNER_DIR/core/"*.py "$TEMPLATE_RUNNER_DIR/core/library_policy.yaml" "$INSTALL_DIR/template_runner/core/"
    install -m 0644 "$TEMPLATE_RUNNER_DIR/runtime/"*.py "$INSTALL_DIR/template_runner/runtime/"
fi


echo -e "${GREEN}✓${NC} Файлы скопированы"

# uv: ставит Python нужной версии и зависимости. Всё лежит в $UV_DIR — uninstall.sh удаляет его вместе с установкой.
# UV_UNMANAGED_INSTALL — установка в указанный каталог без правки PATH и профилей оболочки
echo -e "\n${YELLOW}Установка uv...${NC}"
if [ ! -x "$UV_DIR/uv" ]; then
    curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$UV_DIR" sh
fi
echo -e "${GREEN}✓${NC} $($UV_DIR/uv --version)"

# Python — тоже в каталоге установки, а не в домашнем каталоге того, кто запустил скрипт; кеш пакетов на ноде не нужен
export UV_PYTHON_INSTALL_DIR="$UV_DIR/python"
export UV_NO_CACHE=1

# Создание виртуального окружения. Старое удаляем: оно могло быть собрано на системном Python 3.10
echo -e "\n${YELLOW}Создание виртуального окружения (Python ${PYTHON_VERSION})...${NC}"
cd $INSTALL_DIR
rm -rf $INSTALL_DIR/venv
# --managed-python: только Python от uv, даже если в системе есть подходящий — одинаковая сборка на всех нодах
$UV_DIR/uv venv --managed-python --python $PYTHON_VERSION $INSTALL_DIR/venv
echo -e "${GREEN}✓${NC} Виртуальное окружение создано: $($INSTALL_DIR/venv/bin/python --version)"

# Установка зависимостей
echo -e "\n${YELLOW}Установка зависимостей...${NC}"
$UV_DIR/uv pip install --python $INSTALL_DIR/venv/bin/python -r $INSTALL_DIR/node_client/requirements.txt
echo -e "${GREEN}✓${NC} Зависимости установлены"

# Сервис работает от root — владельцем кода тоже должен быть root, иначе другой пользователь
# мог бы подменить код, который исполняется с правами root
chown -R root:root "$INSTALL_DIR"
# Непривилегированный reinar-node-templates (DynamicUser=true) должен читать venv, Python и template_runner
# даже при строгой umask 077 у root. Файл .env.node.prod оставляем доступным только root.
chmod a+rx "$INSTALL_BASE" "$INSTALL_DIR" "$UV_DIR"
chmod -R a+rX "$INSTALL_DIR/venv" "$UV_DIR/python" "$INSTALL_DIR/template_runner"

# Создание .env файла если его нет
if [ ! -f "$INSTALL_DIR/.env.node.prod" ]; then
    echo -e "\n${YELLOW}Создание конфигурационного файла...${NC}"
    cat > "$INSTALL_DIR/.env.node.prod" <<ENVEOF
# Node Client Configuration
NODE_PORT=${NODE_PORT}
NODE_BIND_HOST=${NODE_BIND_HOST}
NODE_CLIENT_SECRET=${NODE_CLIENT_SECRET}
NODE_TITLE=${NODE_TITLE}
COMMAND_TIMEOUT=30

PYTHONUNBUFFERED=1

# Write Buffer Settings (батчинг записи конфигов)
WRITE_BUFFER_INTERVAL=10
WRITE_BUFFER_SIZE=5

# Сокет изолированного исполнителя шаблонов
TEMPLATE_RUNNER_SOCKET=${TEMPLATE_RUNNER_SOCKET}

# Приватный IP и порт админ-панели
ADMIN_PANEL_PRIVATE_IP=${ADMIN_PANEL_PRIVATE_IP}
ADMIN_PANEL_PORT=${ADMIN_PANEL_PORT}
ENVEOF
    echo -e "${GREEN}✓${NC} Конфигурация создана: $INSTALL_DIR/.env.node.prod"
else
    echo -e "\n${YELLOW}Обновление конфигурационного файла...${NC}"
    # Обновляем порт в существующем файле
    sed -i "s/^NODE_PORT=.*/NODE_PORT=$NODE_PORT/" $INSTALL_DIR/.env.node.prod

    # Обновляем хост бинда
    if grep -q "^NODE_BIND_HOST=" "$INSTALL_DIR/.env.node.prod"; then
        sed -i "s/^NODE_BIND_HOST=.*/NODE_BIND_HOST=$NODE_BIND_HOST/" "$INSTALL_DIR/.env.node.prod"
    else
        echo "NODE_BIND_HOST=$NODE_BIND_HOST" >> "$INSTALL_DIR/.env.node.prod"
    fi

    # Обновляем секрет X-Node-Secret
    if grep -q "^NODE_CLIENT_SECRET=" "$INSTALL_DIR/.env.node.prod"; then
        sed -i "s/^NODE_CLIENT_SECRET=.*/NODE_CLIENT_SECRET=$NODE_CLIENT_SECRET/" "$INSTALL_DIR/.env.node.prod"
    else
        echo "NODE_CLIENT_SECRET=$NODE_CLIENT_SECRET" >> "$INSTALL_DIR/.env.node.prod"
    fi
    
    # Обновляем имя ноды. Старое имя переменной NODE_NAME переименовываем в NODE_TITLE
    if grep -q "^NODE_TITLE=" $INSTALL_DIR/.env.node.prod; then
        sed -i "s/^NODE_TITLE=.*/NODE_TITLE=$NODE_TITLE/" $INSTALL_DIR/.env.node.prod
        sed -i "/^NODE_NAME=/d" $INSTALL_DIR/.env.node.prod
    elif grep -q "^NODE_NAME=" $INSTALL_DIR/.env.node.prod; then
        sed -i "s/^NODE_NAME=.*/NODE_TITLE=$NODE_TITLE/" $INSTALL_DIR/.env.node.prod
    else
        echo "NODE_TITLE=$NODE_TITLE" >> $INSTALL_DIR/.env.node.prod
    fi
    
    # Добавляем ADMIN_PANEL_PRIVATE_IP если его нет
    if ! grep -q "ADMIN_PANEL_PRIVATE_IP" $INSTALL_DIR/.env.node.prod; then
        echo "" >> $INSTALL_DIR/.env.node.prod
        echo "# Приватный IP админ-панели" >> $INSTALL_DIR/.env.node.prod
        echo "ADMIN_PANEL_PRIVATE_IP=$ADMIN_PANEL_PRIVATE_IP" >> $INSTALL_DIR/.env.node.prod
    else
        sed -i "s/^ADMIN_PANEL_PRIVATE_IP=.*/ADMIN_PANEL_PRIVATE_IP=$ADMIN_PANEL_PRIVATE_IP/" $INSTALL_DIR/.env.node.prod
    fi

    # Порт админки: без него нод-клиент не стартует
    if grep -q "^ADMIN_PANEL_PORT=" $INSTALL_DIR/.env.node.prod; then
        sed -i "s/^ADMIN_PANEL_PORT=.*/ADMIN_PANEL_PORT=$ADMIN_PANEL_PORT/" $INSTALL_DIR/.env.node.prod
    else
        echo "ADMIN_PANEL_PORT=$ADMIN_PANEL_PORT" >> $INSTALL_DIR/.env.node.prod
    fi
    
    # Добавляем Write Buffer настройки если их нет
    if ! grep -q "WRITE_BUFFER_INTERVAL" $INSTALL_DIR/.env.node.prod; then
        echo "" >> $INSTALL_DIR/.env.node.prod
        echo "# Write Buffer Settings (батчинг записи конфигов)" >> $INSTALL_DIR/.env.node.prod
        echo "WRITE_BUFFER_INTERVAL=10" >> $INSTALL_DIR/.env.node.prod
        echo "WRITE_BUFFER_SIZE=5" >> $INSTALL_DIR/.env.node.prod
    fi

    # Синхронизируем путь сокета исполнителя с юнитом reinar-node-templates и проверкой готовности
    if grep -q "^TEMPLATE_RUNNER_SOCKET=" "$INSTALL_DIR/.env.node.prod"; then
        sed -i "s|^TEMPLATE_RUNNER_SOCKET=.*|TEMPLATE_RUNNER_SOCKET=$TEMPLATE_RUNNER_SOCKET|" "$INSTALL_DIR/.env.node.prod"
    else
        echo "TEMPLATE_RUNNER_SOCKET=$TEMPLATE_RUNNER_SOCKET" >> "$INSTALL_DIR/.env.node.prod"
    fi
    
    echo -e "${GREEN}✓${NC} Конфигурация обновлена"
fi
chmod 0600 "$INSTALL_DIR/.env.node.prod"

# Создание systemd unit
echo -e "\n${YELLOW}Создание systemd service...${NC}"
cat > /etc/systemd/system/$TEMPLATE_SERVICE_NAME.service << EOF
[Unit]
Description=Reinar Node Template Runner
PartOf=$SERVICE_NAME.service

[Service]
Type=notify
NotifyAccess=main
DynamicUser=true
RuntimeDirectory=$RUNTIME_DIR_NAME
RuntimeDirectoryMode=0750
WorkingDirectory=$INSTALL_DIR
Environment="PYTHONPATH=$INSTALL_DIR"
Environment="PYTHONDONTWRITEBYTECODE=1"
EnvironmentFile=-/etc/reinar-template-runner
ExecStart=$INSTALL_DIR/venv/bin/python -m template_runner.server --role node \$TEMPLATE_RUNNER_EXTRA_ARGS --socket "$TEMPLATE_RUNNER_SOCKET"
PrivateNetwork=true
PrivateTmp=true
PrivateDevices=true
ProtectHome=true
ProtectSystem=strict
NoNewPrivileges=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
RestrictNamespaces=true
TemporaryFileSystem=/opt/reinar_panel:ro
BindReadOnlyPaths=$INSTALL_DIR/venv $UV_DIR/python $INSTALL_DIR/template_runner
MemoryMax=256M
TasksMax=96
Restart=on-failure
TimeoutStartSec=20
EOF

cat > /etc/systemd/system/$SERVICE_NAME.service << EOF
[Unit]
Description=Reinar Panel Node Client
Requires=$TEMPLATE_SERVICE_NAME.service
After=network.target $TEMPLATE_SERVICE_NAME.service

[Service]
Type=simple
User=root
WorkingDirectory=$INSTALL_DIR
Environment="PATH=$INSTALL_DIR/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
Environment="PYTHONPATH=$INSTALL_DIR"
Environment="ENV_FILE=$INSTALL_DIR/.env.node.prod"
ExecStart=$INSTALL_DIR/venv/bin/python -m node_client.main
Restart=always
RestartSec=10

# Логирование
StandardOutput=journal
StandardError=journal
SyslogIdentifier=$SERVICE_NAME

[Install]
WantedBy=multi-user.target
EOF
echo -e "${GREEN}✓${NC} Systemd unit создан"

# Перезагрузка systemd
echo -e "\n${YELLOW}Перезагрузка systemd...${NC}"
systemctl daemon-reload
echo -e "${GREEN}✓${NC} Systemd перезагружен"

# Включение автозапуска
echo -e "\n${YELLOW}Включение автозапуска...${NC}"
systemctl enable $SERVICE_NAME
echo -e "${GREEN}✓${NC} Автозапуск включен"

# Перезапуск сервисов с новыми unit-файлами и кодом (restart заменяет работающие процессы при обновлении)
echo -e "\n${YELLOW}Перезапуск сервисов ${TEMPLATE_SERVICE_NAME} и ${SERVICE_NAME}...${NC}"
START_OK=true
if ! systemctl restart "$TEMPLATE_SERVICE_NAME" "$SERVICE_NAME"; then
    START_OK=false
fi

if [ "$START_OK" = true ]; then
    sleep 3
fi

# Проверка готовности нового исполнителя шаблонов и нод-клиента
RUNNER_READY=false
if [ "$START_OK" = true ] && systemctl is-active --quiet "$TEMPLATE_SERVICE_NAME"; then
    echo -e "${YELLOW}Проверка готовности исполнителя шаблонов (${TEMPLATE_RUNNER_SOCKET})...${NC}"
    for _ in 1 2 3 4 5; do
        if PYTHONPATH="$INSTALL_DIR" "$INSTALL_DIR/venv/bin/python" -B -m template_runner.client --check "$TEMPLATE_RUNNER_SOCKET"; then
            RUNNER_READY=true
            break
        fi
        sleep 1
    done
fi

# Проверка статуса с выводом логов обоих сервисов при ошибке
if [ "$START_OK" = true ] && [ "$RUNNER_READY" = true ] && systemctl is-active --quiet "$TEMPLATE_SERVICE_NAME" && systemctl is-active --quiet "$SERVICE_NAME"; then
    echo -e "${GREEN}✓${NC} Исполнитель шаблонов и сервис нод-клиента успешно запущены"
else
    echo -e "${RED}✗${NC} Ошибка запуска сервисов"
    echo -e "\n${RED}========== Логи ${TEMPLATE_SERVICE_NAME} (последние 50 строк) ==========${NC}"
    journalctl -u "$TEMPLATE_SERVICE_NAME" -n 50 --no-pager || true
    echo -e "\n${RED}========== Статус ${TEMPLATE_SERVICE_NAME} ==========${NC}"
    systemctl status "$TEMPLATE_SERVICE_NAME" --no-pager || true
    echo -e "\n${RED}========== Логи ${SERVICE_NAME} (последние 50 строк) ==========${NC}"
    journalctl -u "$SERVICE_NAME" -n 50 --no-pager || true
    echo -e "\n${RED}========== Статус ${SERVICE_NAME} ==========${NC}"
    systemctl status "$SERVICE_NAME" --no-pager || true
    echo -e "\n${BLUE}========== Конфигурация .env.node.prod ==========${NC}"
    cat "$INSTALL_DIR/.env.node.prod" || true
    echo -e "\n${BLUE}========== Структура $INSTALL_DIR ==========${NC}"
    ls -la "$INSTALL_DIR/" || true
    ls -la "$INSTALL_DIR/node_client/" || true
    ls -la "$INSTALL_DIR/template_runner/" || true
    exit 1
fi

# Финальное сообщение
echo -e "\n${BLUE}========================================${NC}"
echo -e "${GREEN}  Установка завершена успешно!${NC}"
echo -e "${BLUE}========================================${NC}\n"

echo -e "Сервис установлен и запущен на порту: ${GREEN}$NODE_PORT${NC}"
echo -e "API доступен по адресу: ${GREEN}http://localhost:$NODE_PORT${NC}"
echo -e "Swagger документация: ${GREEN}http://localhost:$NODE_PORT/docs${NC}\n"

echo -e "${YELLOW}Управление сервисом:${NC}"
echo -e "  Статус:      ${BLUE}systemctl status $SERVICE_NAME${NC}"
echo -e "  Остановка:   ${BLUE}systemctl stop $SERVICE_NAME${NC}"
echo -e "  Запуск:      ${BLUE}systemctl start $SERVICE_NAME${NC}"
echo -e "  Перезапуск:  ${BLUE}systemctl restart $SERVICE_NAME${NC}"
echo -e "  Логи:        ${BLUE}journalctl -u $SERVICE_NAME -f${NC}\n"

echo -e "${YELLOW}Конфигурация:${NC}"
echo -e "  Файл: ${BLUE}$INSTALL_DIR/.env.node.prod${NC}\n"

echo -e "${YELLOW}Деинсталляция:${NC}"
echo -e "  Скрипт: ${BLUE}bash $INSTALL_DIR/node_client/scripts/uninstall.sh${NC}\n"
