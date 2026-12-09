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
INSTALL_DIR="$INSTALL_BASE/web"
SUB_DIR="$INSTALL_DIR/sub"
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
TEMPLATE_SRC="$(dirname "$(dirname "$(dirname "$SCRIPT_DIR")")")/template_runner"
TEMPLATE_INSTALL="$INSTALL_BASE/template_runner"

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  VPN Sub Service - Установка${NC}"
echo -e "${BLUE}========================================${NC}\n"

# Проверка прав root
if [[ $EUID -ne 0 ]]; then
   echo -e "${RED}Ошибка: Скрипт должен быть запущен с правами root${NC}"
   echo "Используйте: sudo bash install.sh"
   exit 1
fi

echo -e "${GREEN}✓${NC} Права root подтверждены"

# Определение режима развертывания
echo -e "\n${YELLOW}Определение режима развертывания...${NC}"
if [ -d "$INSTALL_DIR" ]; then
    DEPLOYMENT_MODE="shared"
    echo -e "${GREEN}✓${NC} Обнаружена Admin Panel на том же сервере (shared mode)"
    echo -e "${BLUE}  Sub Service будет использовать локальные БД и Redis через WireGuard${NC}"
else
    DEPLOYMENT_MODE="standalone"
    echo -e "${GREEN}✓${NC} Standalone развертывание (отдельный сервер)"
    echo -e "${BLUE}  Требуется подключение к приватной сети для доступа к БД и Redis${NC}"
fi

# Проверка Docker Compose
echo -e "\n${YELLOW}Проверка Docker Compose...${NC}"
if ! command -v docker compose &> /dev/null && ! docker compose version &> /dev/null; then
    echo -e "${RED}✗${NC} Docker Compose не найден"
    exit 1
fi
echo -e "${GREEN}✓${NC} Docker Compose найден"

# Интерактивный выбор порта для sub сервиса
echo -e "\n${YELLOW}Настройка порта для Sub Service${NC}"
DEFAULT_PORT=8080

# Если переменная SUB_PORT задана (например, в CI), используем её
if [ -z "$SUB_PORT" ]; then
    while true; do
        read -p "Введите порт для Sub Service (по умолчанию $DEFAULT_PORT): " USER_PORT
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
    
    SUB_PORT=$USER_PORT
else
    echo -e "${GREEN}✓${NC} Используется порт из переменной окружения: $SUB_PORT"
fi

# Запрос Robokassa credentials
echo -e "\n${YELLOW}Настройка Robokassa${NC}"

# Если переменные заданы (например, в CI), используем их
if [ -z "$ROBO_SHOP_LOGIN" ]; then
    echo -e "${BLUE}Хотите настроить платёжную систему Robokassa?${NC}"
    echo -e "  ${GREEN}y${NC} - Настроить сейчас"
    echo -e "  ${YELLOW}n${NC} - Пропустить (можно настроить позже в .env.sub.prod)\n"
    
    read -p "Настроить Robokassa? (y/N): " -n 1 -r
    echo
    
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        read -p "Введите Robokassa Shop Login: " ROBO_SHOP_LOGIN
        read -p "Введите Robokassa Password 1: " ROBO_PASSW_1
        read -p "Введите Robokassa Password 2: " ROBO_PASSW_2
        echo -e "${GREEN}✓${NC} Robokassa настроена"
    else
        # Заглушки
        ROBO_SHOP_LOGIN="your_shop_login_here"
        ROBO_PASSW_1="your_password_1_here"
        ROBO_PASSW_2="your_password_2_here"
        echo -e "${YELLOW}⚠${NC}  Robokassa не настроена. Отредактируйте $SUB_DIR/.env.sub.prod позже"
    fi
else
    echo -e "${GREEN}✓${NC} Используются данные Robokassa из переменных окружения"
fi


# Настройка приватной сети и определение хостов БД/Redis
echo -e "\n${YELLOW}Настройка доступа к БД и Redis${NC}"

if [ "$DEPLOYMENT_MODE" = "shared" ]; then
    # Shared mode: используем 10.0.0.1 (локальный WireGuard) или 127.0.0.1 (CI без WireGuard)
    echo -e "${BLUE}Shared mode: используются локальные сервисы${NC}"
    
    # В CI или при отсутствии WireGuard используем localhost
    if [ -n "$CI" ] || ! systemctl is-active --quiet wg-quick@wg0 2>/dev/null; then
        echo -e "${YELLOW}WireGuard не обнаружен, используем localhost${NC}"
        PG_HOST="127.0.0.1"
        REDIS_HOST="127.0.0.1"
    else
        echo -e "${GREEN}WireGuard обнаружен, используем приватную сеть${NC}"
        PG_HOST="10.0.0.1"
        REDIS_HOST="10.0.0.1"
    fi
    
    PG_PORT=5432
    REDIS_PORT=6379
    
    # ПРОВЕРКА ДОСТУПНОСТИ в shared mode
    echo -e "\n${YELLOW}Проверка доступности сервисов (${PG_HOST})...${NC}"
    
    # Проверка PostgreSQL
    echo -e "${BLUE}Проверка PostgreSQL...${NC}"
    if timeout 3 bash -c "cat < /dev/null > /dev/tcp/$PG_HOST/$PG_PORT" 2>/dev/null; then
        echo -e "${GREEN}✓${NC} PostgreSQL доступен: ${PG_HOST}:${PG_PORT}"
    else
        echo -e "${RED}✗${NC} PostgreSQL недоступен на ${PG_HOST}:${PG_PORT}"
        echo -e "${YELLOW}Проверьте что Admin Panel запущен${NC}"
        echo -e "${YELLOW}Логи Admin Panel:${NC}"
        docker compose -f "$INSTALL_DIR/docker-compose.admin.yml" ps || true
        exit 1
    fi
    
    # Проверка Redis
    echo -e "${BLUE}Проверка Redis...${NC}"
    if timeout 3 bash -c "cat < /dev/null > /dev/tcp/$REDIS_HOST/$REDIS_PORT" 2>/dev/null; then
        echo -e "${GREEN}✓${NC} Redis доступен: ${REDIS_HOST}:${REDIS_PORT}"
    else
        echo -e "${RED}✗${NC} Redis недоступен на ${REDIS_HOST}:${REDIS_PORT}"
        echo -e "${YELLOW}Проверьте что Admin Panel запущен${NC}"
        exit 1
    fi
    
    echo -e "${GREEN}✓${NC} Все сервисы доступны"
    
elif [ "$DEPLOYMENT_MODE" = "standalone" ]; then
    # Standalone mode: ПРИНУДИТЕЛЬНАЯ настройка WireGuard
    echo -e "${YELLOW}Standalone режим требует настройки приватной сети${NC}"
    echo -e "${BLUE}Sub Service должен подключиться к Admin Panel через WireGuard для доступа к БД${NC}\n"
    
    # Проверка WireGuard
    if ! command -v wg &> /dev/null; then
        echo -e "${YELLOW}WireGuard не установлен. Установка...${NC}"
        apt update && apt install -y wireguard wireguard-tools
        echo -e "${GREEN}✓${NC} WireGuard установлен"
    else
        echo -e "${GREEN}✓${NC} WireGuard уже установлен"
    fi
    
    # Проверка, настроен ли уже WireGuard
    if systemctl is-active --quiet wg-quick@wg0 2>/dev/null; then
        echo -e "${GREEN}✓${NC} WireGuard уже запущен"
        echo -e "${BLUE}Используется существующая конфигурация${NC}\n"
    else
        # Запуск скрипта установки клиента
        WG_CLIENT_SCRIPT="/opt/vpn-panel/wireguard_setup/install_wg_client.sh"
        
        if [ -f "$WG_CLIENT_SCRIPT" ]; then
            echo -e "${YELLOW}Запуск настройки WireGuard клиента...${NC}\n"
            bash "$WG_CLIENT_SCRIPT"
            
            if systemctl is-active --quiet wg-quick@wg0 2>/dev/null; then
                echo -e "\n${GREEN}✓${NC} WireGuard успешно настроен и запущен"
            else
                echo -e "${RED}✗${NC} Ошибка настройки WireGuard"
                echo -e "${RED}Невозможно продолжить без подключения к приватной сети${NC}"
                exit 1
            fi
        else
            echo -e "${RED}✗${NC} Скрипт $WG_CLIENT_SCRIPT не найден"
            echo -e "${RED}Невозможно продолжить без настройки WireGuard${NC}"
            exit 1
        fi
    fi
    
    # Определение хостов БД и Redis
    echo -e "\n${YELLOW}Определение хостов PostgreSQL и Redis...${NC}"
    ADMIN_PRIVATE_IP="10.0.0.1"  # Админка всегда на этом IP
    
    # Проверка PostgreSQL
    echo -e "${BLUE}Проверка доступности PostgreSQL...${NC}"
    PG_PORT=5432
    
    if timeout 3 bash -c "cat < /dev/null > /dev/tcp/$ADMIN_PRIVATE_IP/$PG_PORT" 2>/dev/null; then
        echo -e "${GREEN}✓${NC} PostgreSQL доступен на ${ADMIN_PRIVATE_IP}:${PG_PORT}"
        PG_HOST="$ADMIN_PRIVATE_IP"
    else
        echo -e "${YELLOW}⚠${NC}  PostgreSQL недоступен на стандартном порту $PG_PORT"
        
        while true; do
            read -p "Введите порт PostgreSQL на Admin сервере: " CUSTOM_PG_PORT
            
            if ! [[ "$CUSTOM_PG_PORT" =~ ^[0-9]+$ ]]; then
                echo -e "${RED}✗${NC} Порт должен быть числом"
                continue
            fi
            
            if timeout 3 bash -c "cat < /dev/null > /dev/tcp/$ADMIN_PRIVATE_IP/$CUSTOM_PG_PORT" 2>/dev/null; then
                echo -e "${GREEN}✓${NC} PostgreSQL доступен на ${ADMIN_PRIVATE_IP}:${CUSTOM_PG_PORT}"
                PG_HOST="$ADMIN_PRIVATE_IP"
                PG_PORT="$CUSTOM_PG_PORT"
                break
            else
                echo -e "${RED}✗${NC} PostgreSQL недоступен на порту $CUSTOM_PG_PORT"
                read -p "Попробовать другой порт? (y/N): " -n 1 -r
                echo
                if [[ ! $REPLY =~ ^[Yy]$ ]]; then
                    echo -e "${RED}Невозможно продолжить без доступа к PostgreSQL${NC}"
                    exit 1
                fi
            fi
        done
    fi
    
    # Проверка Redis
    echo -e "\n${BLUE}Проверка доступности Redis...${NC}"
    REDIS_PORT=6379
    
    if timeout 3 bash -c "cat < /dev/null > /dev/tcp/$ADMIN_PRIVATE_IP/$REDIS_PORT" 2>/dev/null; then
        echo -e "${GREEN}✓${NC} Redis доступен на ${ADMIN_PRIVATE_IP}:${REDIS_PORT}"
        REDIS_HOST="$ADMIN_PRIVATE_IP"
    else
        echo -e "${YELLOW}⚠${NC}  Redis недоступен на стандартном порту $REDIS_PORT"
        
        while true; do
            read -p "Введите порт Redis на Admin сервере: " CUSTOM_REDIS_PORT
            
            if ! [[ "$CUSTOM_REDIS_PORT" =~ ^[0-9]+$ ]]; then
                echo -e "${RED}✗${NC} Порт должен быть числом"
                continue
            fi
            
            if timeout 3 bash -c "cat < /dev/null > /dev/tcp/$ADMIN_PRIVATE_IP/$CUSTOM_REDIS_PORT" 2>/dev/null; then
                echo -e "${GREEN}✓${NC} Redis доступен на ${ADMIN_PRIVATE_IP}:${CUSTOM_REDIS_PORT}"
                REDIS_HOST="$ADMIN_PRIVATE_IP"
                REDIS_PORT="$CUSTOM_REDIS_PORT"
                break
            else
                echo -e "${RED}✗${NC} Redis недоступен на порту $CUSTOM_REDIS_PORT"
                read -p "Попробовать другой порт? (y/N): " -n 1 -r
                echo
                if [[ ! $REPLY =~ ^[Yy]$ ]]; then
                    echo -e "${RED}Невозможно продолжить без доступа к Redis${NC}"
                    exit 1
                fi
            fi
        done
    fi
    
    echo -e "\n${GREEN}✓${NC} Все сервисы доступны:"
    echo -e "  PostgreSQL: ${BLUE}${PG_HOST}:${PG_PORT}${NC}"
    echo -e "  Redis: ${BLUE}${REDIS_HOST}:${REDIS_PORT}${NC}"
fi

# Получение пароля PostgreSQL CRUD пользователя
echo -e "\n${YELLOW}Настройка пароля PostgreSQL${NC}"

if [ -z "$PG_CRUD_PASSWORD" ]; then
    # Интерактивный режим
    if [ "$DEPLOYMENT_MODE" = "shared" ]; then
        echo -e "${BLUE}Введите пароль пользователя reinar_crud_user из Admin Panel${NC}"
        echo -e "${BLUE}Найти можно в файле: /opt/vpn-panel/web/.env.api.prod${NC}"
        echo -e "${BLUE}Строка: PG_PASSWORD=...${NC}"
    else
        echo -e "${BLUE}Введите пароль пользователя reinar_crud_user с Admin сервера${NC}"
        echo -e "${BLUE}Пароль должен совпадать с паролем на Admin Panel${NC}"
    fi
    
    read -sp "Пароль PostgreSQL CRUD пользователя: " PG_CRUD_PASSWORD
    echo
    
    if [ -z "$PG_CRUD_PASSWORD" ]; then
        echo -e "${RED}✗${NC} Пароль не может быть пустым"
        exit 1
    fi
    
    echo -e "${GREEN}✓${NC} Пароль PostgreSQL получен"
else
    echo -e "${GREEN}✓${NC} Используется пароль PostgreSQL из переменной окружения"
fi

# Получение пароля Redis
echo -e "\n${YELLOW}Настройка пароля Redis${NC}"

if [ -z "$REDIS_PASSWORD" ]; then
    # Интерактивный режим
    if [ "$DEPLOYMENT_MODE" = "shared" ]; then
        echo -e "${BLUE}Введите пароль Redis из Admin Panel${NC}"
        echo -e "${BLUE}Найти можно в файле: /opt/vpn-panel/web/.env.api.prod${NC}"
        echo -e "${BLUE}Строка: REDIS_PASSWORD=...${NC}"
    else
        echo -e "${BLUE}Введите пароль Redis с Admin сервера${NC}"
        echo -e "${BLUE}Пароль должен совпадать с паролем на Admin Panel${NC}"
    fi
    
    read -sp "Пароль Redis: " REDIS_PASSWORD
    echo
    
    if [ -z "$REDIS_PASSWORD" ]; then
        echo -e "${RED}✗${NC} Пароль не может быть пустым"
        exit 1
    fi
    
    echo -e "${GREEN}✓${NC} Пароль Redis получен"
else
    echo -e "${GREEN}✓${NC} Используется пароль Redis из переменной окружения"
fi

# Интерактивный выбор домена для Sub Service
echo -e "\n${YELLOW}Настройка домена для Sub Service${NC}"
echo -e "${BLUE}Caddy будет использовать этот домен для HTTPS${NC}\n"

echo -e "${YELLOW}Варианты настройки:${NC}"
echo -e "  ${GREEN}1. localhost${NC} - для локального доступа (самоподписанный сертификат)"
echo -e "     Доступ: https://localhost"
echo -e "     ${YELLOW}⚠ Недоступно из интернета${NC}\n"

echo -e "  ${GREEN}2. Реальный домен${NC} - для доступа из интернета (Let's Encrypt сертификат)"
echo -e "     Пример: sub.example.com"
echo -e "     ${YELLOW}⚠ Требуется настройка DNS A-записи на IP этого сервера${NC}\n"

DEFAULT_SUB_DOMAIN="localhost"

# Если переменная SUB_DOMAIN задана (например, в CI), используем её
if [ -z "$SUB_DOMAIN" ]; then
    read -p "Введите домен для Sub Service (по умолчанию $DEFAULT_SUB_DOMAIN): " USER_DOMAIN
    SUB_DOMAIN=${USER_DOMAIN:-$DEFAULT_SUB_DOMAIN}
    
    # Валидация домена
    if [[ "$SUB_DOMAIN" =~ ^[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?)*$ ]] || [ "$SUB_DOMAIN" = "localhost" ]; then
        if [ "$SUB_DOMAIN" = "localhost" ]; then
            echo -e "${GREEN}✓${NC} Будет использован localhost (самоподписанный сертификат)"
            echo -e "${YELLOW}  Доступ только локально: https://localhost${NC}"
        else
            echo -e "${GREEN}✓${NC} Будет использован домен: $SUB_DOMAIN"
            echo -e "${YELLOW}  Убедитесь что DNS A-запись указывает на IP этого сервера${NC}"
            echo -e "${YELLOW}  Caddy автоматически получит Let's Encrypt сертификат${NC}"
        fi
    else
        echo -e "${RED}✗${NC} Некорректный домен"
        echo -e "${YELLOW}Установка отменена${NC}"
        exit 1
    fi
else
    echo -e "${GREEN}✓${NC} Используется домен из переменной окружения: $SUB_DOMAIN"
fi

# Режим Caddy: общий с Admin Panel (caddy-admin уже запущен на этом сервере) или отдельный (caddy-sub)
CADDY_MODE="standalone"
CADDY_CONTAINER="caddy-sub"

# Порты Caddy. Значение из переменной окружения (например, в CI) принимается без вопроса, иначе спрашиваем.
# $1 — имя переменной, $2 — порт по умолчанию, $3 — подпись для вопроса
ask_caddy_port() {
    local var_name=$1 default_port=$2 label=$3 from_env=${!1} port
    while true; do
        if [ -n "$from_env" ]; then
            port=$from_env
        else
            read -p "Введите $label порт Caddy (по умолчанию $default_port): " port
            port=${port:-$default_port}
        fi

        if ! [[ "$port" =~ ^[0-9]+$ ]] || [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
            echo -e "${RED}✗${NC} Ошибка: порт должен быть числом от 1 до 65535: '$port'"
        elif ! docker ps --format '{{.Names}}' | grep -q "^${CADDY_CONTAINER}$" && lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
            # Занятость проверяем, только если наш Caddy ещё не запущен: при повторной установке порт занят им самим
            echo -e "${RED}✗${NC} Порт $port уже занят:"
            lsof -Pi :$port -sTCP:LISTEN | head -5
        else
            printf -v "$var_name" '%s' "$port"
            echo -e "${GREEN}✓${NC} Caddy, $label порт: $port"
            return 0
        fi

        # Значение из окружения исправить нечем — выходим, а не спрашиваем по кругу
        if [ -n "$from_env" ]; then
            echo -e "${YELLOW}Установка отменена: исправьте переменную $var_name${NC}"
            exit 1
        fi
    done
}

ask_caddy_ports() {
    echo -e "\n${YELLOW}Настройка портов Caddy${NC}"
    ask_caddy_port CADDY_HTTP_PORT 80 "HTTP"
    ask_caddy_port CADDY_HTTPS_PORT 443 "HTTPS"
    if [ "$CADDY_HTTP_PORT" = "$CADDY_HTTPS_PORT" ]; then
        echo -e "${RED}✗${NC} HTTP и HTTPS порты Caddy не могут совпадать ($CADDY_HTTP_PORT)"
        echo -e "${YELLOW}Установка отменена${NC}"
        exit 1
    fi
    if [ "$CADDY_HTTP_PORT" != "80" ] || [ "$CADDY_HTTPS_PORT" != "443" ]; then
        echo -e "${YELLOW}⚠  Let's Encrypt проверяет домен только через внешние порты 80 и 443.${NC}"
        echo -e "${YELLOW}   С другими портами сертификат для реального домена выпустится, только если${NC}"
        echo -e "${YELLOW}   80/443 проброшены на них снаружи (NAT, балансировщик)${NC}"
    fi
}

if docker ps --format '{{.Names}}' | grep -q '^caddy-admin$'; then
    CADDY_MODE="shared"
    echo -e "\n${GREEN}✓${NC} Найден Caddy от Admin Panel (caddy-admin)"
    echo -e "${BLUE}  Sub Service будет использовать общий Caddy${NC}"
    # Порты общего Caddy задаёт установка Admin Panel — берём HTTPS-порт оттуда, он нужен для адреса сервиса
    CADDY_HTTPS_PORT=$(grep -s "^CADDY_HTTPS_PORT=" "$INSTALL_DIR/.env" | cut -d= -f2)
    CADDY_HTTPS_PORT=${CADDY_HTTPS_PORT:-443}
else
    echo -e "\n${BLUE}Sub Service будет использовать отдельный Caddy${NC}"
    # Занятый порт здесь — ошибка: ask_caddy_port покажет, кем он занят
    ask_caddy_ports
fi

# Нестандартный HTTPS-порт нужно указывать в адресе явно
SUB_URL_PORT=""
if [ "$CADDY_HTTPS_PORT" != "443" ]; then
    SUB_URL_PORT=":${CADDY_HTTPS_PORT}"
fi

# Путь к .env файлу
ENV_SUB_FILE="$SUB_DIR/.env.sub.prod"

# Создание .env.sub.prod
echo -e "\n${YELLOW}Создание конфигурации Sub Service...${NC}"

cat > "$ENV_SUB_FILE" <<ENVEOF
# PostgreSQL (используется из web admin через WireGuard)
PG_USER=reinar_crud_user
PG_PASSWORD=${PG_CRUD_PASSWORD}
PG_DB=reinar_db
PG_HOST=${PG_HOST}
PG_PORT=${PG_PORT}
PG_MAX_CONNECTIONS=50

# Redis (используется из web admin через WireGuard)
REDIS_PASSWORD=${REDIS_PASSWORD}
REDIS_MAX_CONNECTIONS=50
REDIS_HOST=${REDIS_HOST}
REDIS_PORT=${REDIS_PORT}

# Application
UVICORN_WORKERS=1
POST_PROCESSING_RESPONSES=1
UVICORN_PORT=${SUB_PORT}
TRUSTED_PROXIES=127.0.0.1,10.0.0.1
DOMAIN=https://${SUB_DOMAIN}${SUB_URL_PORT}

# Robokassa
ROBO_SHOP_LOGIN=${ROBO_SHOP_LOGIN}
ROBO_CRYPT_ALGORITHM=sha256
ROBO_PASSW_1=${ROBO_PASSW_1}
ROBO_PASSW_2=${ROBO_PASSW_2}

# ARQ Settings (должны совпадать с web admin)
ARQ_QUEUE_NAME=arq:cron_background_queue
ARQ_MAX_JOBS=10
ARQ_JOB_TIMEOUT=300
ACTION_ON_CORE_PROTO_LIMIT=10

# Subscription settings
# Длина строки для подписок. Увеличить, если новые пользователи вставляются с 3-4 раза. Макс 64
SUB_LINK_BYTES=32
# Указывать только числа в часах
SUBSCRIPTION_UPDATE_INTERVAL=12

# Telegram Bot
TG_BOT_LINK=https://t.me/BotFather
TG_BOT_SERVICE_PRIVATE_IP=10.0.0.2,127.0.0.1
# TG_BOT_TOKEN можно настроить позже
# TG_BOT_TOKEN=your_bot_token_here

# App Mode
APP_MODE=prod
PAY_MODE=test
ENVEOF

echo -e "${GREEN}✓${NC} Конфигурация создана: $ENV_SUB_FILE"


# Обновление .env для docker-compose (добавление SUB_PORT и SUB_DOMAIN)
echo -e "\n${YELLOW}Обновление .env для Docker Compose...${NC}"
ENV_FILE="$INSTALL_DIR/.env"

if grep -q "^SUB_PORT=" "$ENV_FILE"; then
    sed -i "s/^SUB_PORT=.*/SUB_PORT=${SUB_PORT}/" "$ENV_FILE"
else
    echo "SUB_PORT=${SUB_PORT}" >> "$ENV_FILE"
fi

if grep -q "^SUB_DOMAIN=" "$ENV_FILE"; then
    sed -i "s/^SUB_DOMAIN=.*/SUB_DOMAIN=${SUB_DOMAIN}/" "$ENV_FILE"
else
    echo "SUB_DOMAIN=${SUB_DOMAIN}" >> "$ENV_FILE"
fi

echo -e "${GREEN}✓${NC} .env обновлён"

# Подготовка директорий логов для sub-сервиса
echo -e "\n${YELLOW}Подготовка директорий логов...${NC}"
mkdir -p "$SUB_DIR/sub_logs"
chmod -R 777 "$SUB_DIR/sub_logs"
echo -e "${GREEN}✓${NC} Директории логов подготовлены"

# Создание .env для docker-compose в зависимости от режима
if [ "$CADDY_MODE" = "standalone" ]; then
    echo -e "\n${YELLOW}Создание .env для Docker Compose (standalone mode)...${NC}"
    ENV_COMPOSE_FILE="$SUB_DIR/.env"
    
    cat > "$ENV_COMPOSE_FILE" <<ENVEOF
SUB_DOMAIN=${SUB_DOMAIN}
SUB_PORT=${SUB_PORT}
REDIS_PASSWORD=${REDIS_PASSWORD}
# Порты, на которых Caddy принимает соединения
CADDY_HTTP_PORT=${CADDY_HTTP_PORT}
CADDY_HTTPS_PORT=${CADDY_HTTPS_PORT}
ENVEOF
    
    echo -e "${GREEN}✓${NC} .env создан: $ENV_COMPOSE_FILE"
else
    # Shared mode - только SUB_PORT для healthcheck
    echo -e "\n${YELLOW}Создание .env для Docker Compose (shared mode)...${NC}"
    ENV_COMPOSE_FILE="$SUB_DIR/.env"
    
    cat > "$ENV_COMPOSE_FILE" <<ENVEOF
SUB_PORT=${SUB_PORT}
REDIS_PASSWORD=${REDIS_PASSWORD}
ENVEOF
    
    echo -e "${GREEN}✓${NC} .env создан: $ENV_COMPOSE_FILE"
fi

# Настройка Caddy в зависимости от режима
if [ "$CADDY_MODE" = "shared" ]; then
    echo -e "\n${YELLOW}Настройка общего Caddy (shared mode)...${NC}"
    
    # Проверяем что домены не совпадают
    ADMIN_DOMAIN=$(grep "^ADMIN_DOMAIN=" "$ENV_FILE" | cut -d'=' -f2)
    
    if [ -n "$ADMIN_DOMAIN" ] && [ "$SUB_DOMAIN" = "$ADMIN_DOMAIN" ]; then
        echo -e "${RED}✗${NC} Ошибка: В shared mode нельзя использовать одинаковый домен для Admin и Sub Service"
        echo -e "${YELLOW}  Admin Panel использует домен: ${ADMIN_DOMAIN}${NC}"
        echo -e "${YELLOW}  Caddy не поддерживает дублирующие директивы доменов${NC}"
        echo -e "${YELLOW}  Укажите другой домен для Sub Service${NC}"
        echo -e "${YELLOW}Установка отменена${NC}"
        exit 1
    fi
    
    echo -e "${GREEN}✓${NC} Домены не конфликтуют (Admin: ${ADMIN_DOMAIN}, Sub: ${SUB_DOMAIN})"
    
    # Раскомментируем строку с sub.caddy в docker-compose.admin.yml
    ADMIN_COMPOSE="$INSTALL_DIR/docker-compose.admin.yml"
    
    if grep -q "^#      - ./sub/sub.caddy:/etc/caddy/conf.d/sub.caddy" "$ADMIN_COMPOSE"; then
        sed -i 's|^#      - ./sub/sub.caddy:/etc/caddy/conf.d/sub.caddy|      - ./sub/sub.caddy:/etc/caddy/conf.d/sub.caddy|' "$ADMIN_COMPOSE"
        echo -e "${GREEN}✓${NC} Конфигурация sub.caddy добавлена в caddy-admin"
    else
        echo -e "${YELLOW}⚠${NC}  Конфигурация sub.caddy уже активна"
    fi
    
    echo -e "${GREEN}✓${NC} Caddy настроен в shared mode"
fi

# Проверка доступности Admin Panel сервисов перед запуском Sub Service
if [ "$DEPLOYMENT_MODE" = "shared" ]; then
    echo -e "\n${YELLOW}Проверка доступности Admin Panel сервисов...${NC}"
    
    # Выводим логи redis-main и pg_db
    echo -e "\n${RED}========== Логи Redis (redis-main) ==========${NC}"
    docker compose -f "$INSTALL_DIR/docker-compose.admin.yml" logs --tail=50 redis-main || echo -e "${RED}Контейнер redis-main не найден${NC}"
    
    echo -e "\n${RED}========== Логи PostgreSQL (pg_db) ==========${NC}"
    docker compose -f "$INSTALL_DIR/docker-compose.admin.yml" logs --tail=50 pg_db || echo -e "${RED}Контейнер pg_db не найден${NC}"
    
    # Выводим конфиги
    echo -e "\n${BLUE}========== Конфигурация web/.env ==========${NC}"
    cat "$INSTALL_DIR/.env" || echo -e "${RED}Файл $INSTALL_DIR/.env не найден${NC}"
    
    echo -e "\n${BLUE}========== Конфигурация web/.env.api.prod ==========${NC}"
    cat "$INSTALL_DIR/.env.api.prod" || echo -e "${RED}Файл $INSTALL_DIR/.env.api.prod не найден${NC}"
    
    echo -e "\n${BLUE}========== Конфигурация web/sub/.env ==========${NC}"
    cat "$SUB_DIR/.env" || echo -e "${RED}Файл $SUB_DIR/.env не найден${NC}"
    
    echo -e "\n${BLUE}========== Конфигурация web/sub/.env.sub.prod ==========${NC}"
    cat "$ENV_SUB_FILE" || echo -e "${RED}Файл $ENV_SUB_FILE не найден${NC}"
    
    echo -e "\n${YELLOW}Проверка завершена. Продолжаем запуск Sub Service...${NC}"
fi

# Подготовка кода исполнителя шаблонов для сборки контейнеров sub-service и template-runner
if [ -f "$TEMPLATE_SRC/Dockerfile" ] && [ "$TEMPLATE_SRC" != "$TEMPLATE_INSTALL" ]; then
    install -d "$TEMPLATE_INSTALL"
    install -m 0644 "$TEMPLATE_SRC/.dockerignore" "$TEMPLATE_INSTALL/.dockerignore"
    install -m 0644 "$TEMPLATE_SRC/"*.py "$TEMPLATE_SRC/Dockerfile" "$TEMPLATE_INSTALL/"
elif [ ! -f "$TEMPLATE_INSTALL/Dockerfile" ]; then
    echo -e "${RED}✗${NC} Не найден код template_runner ($TEMPLATE_SRC или $TEMPLATE_INSTALL)"
    exit 1
fi

# Перезапуск Docker Compose
echo -e "\n${YELLOW}Запуск Sub Service...${NC}"
cd "$SUB_DIR"

# Запускаем sub-service
if [ "$CADDY_MODE" = "standalone" ]; then
    # Запускаем с отдельным Caddy
    docker compose -f docker-compose.caddy.yml up -d --build
    echo -e "${GREEN}✓${NC} Sub Service запущен с отдельным Caddy"
else
    # Запускаем только sub-service (без Caddy)
    docker compose -f docker-compose.yml up -d --build
    echo -e "${GREEN}✓${NC} Sub Service запущен"
    
    # Перезапускаем caddy-admin для применения новой конфигурации
    echo -e "\n${YELLOW}Перезапуск Caddy для применения конфигурации...${NC}"
    cd "$INSTALL_DIR"
    docker compose -f docker-compose.admin.yml up -d caddy
    echo -e "${GREEN}✓${NC} Caddy перезапущен с новыми переменными окружения"
fi

# Финальное сообщение
echo -e "\n${BLUE}========================================${NC}"
echo -e "${GREEN}  Установка завершена успешно!${NC}"
echo -e "${BLUE}========================================${NC}\n"

# Формируем URL в зависимости от домена
if [ "$SUB_DOMAIN" = "localhost" ]; then
    SERVICE_URL="https://localhost${SUB_URL_PORT}"
    echo -e "${YELLOW}⚠  Используется самоподписанный сертификат${NC}"
    echo -e "${YELLOW}   Браузер покажет предупреждение о безопасности - это нормально${NC}"
    echo -e "${YELLOW}   Сервис доступен только локально${NC}\n"
else
    SERVICE_URL="https://${SUB_DOMAIN}${SUB_URL_PORT}"
    echo -e "${GREEN}✓${NC} Let's Encrypt сертификат будет получен автоматически"
    echo -e "${YELLOW}  Убедитесь что DNS A-запись для ${SUB_DOMAIN} указывает на IP этого сервера${NC}\n"
fi

echo -e "Sub Service доступен по адресу: ${GREEN}${SERVICE_URL}${NC}"

if [ "$CADDY_MODE" = "shared" ]; then
    echo -e "${BLUE}Режим: Shared Caddy (использует caddy-admin)${NC}\n"
    
    echo -e "${YELLOW}Управление сервисами:${NC}"
    echo -e "  Sub Service:"
    echo -e "    Директория:  ${BLUE}cd $SUB_DIR${NC}"
    echo -e "    Статус:      ${BLUE}docker compose ps${NC}"
    echo -e "    Остановка:   ${BLUE}docker compose down${NC}"
    echo -e "    Запуск:      ${BLUE}docker compose up -d${NC}"
    echo -e "    Перезапуск:  ${BLUE}docker compose restart sub-service${NC}"
    echo -e "    Логи:        ${BLUE}docker compose logs -f sub-service${NC}\n"
    
    echo -e "  Caddy (управляется через Admin Panel):"
    echo -e "    Директория:  ${BLUE}cd $INSTALL_DIR${NC}"
    echo -e "    Перезапуск:  ${BLUE}docker compose -f docker-compose.admin.yml restart caddy${NC}"
    echo -e "    Логи:        ${BLUE}docker compose -f docker-compose.admin.yml logs -f caddy${NC}\n"
else
    echo -e "${BLUE}Режим: Standalone Caddy (отдельный контейнер caddy-sub)${NC}\n"
    
    echo -e "${YELLOW}Управление сервисами:${NC}"
    echo -e "  Директория:  ${BLUE}cd $SUB_DIR${NC}"
    echo -e "  Статус:      ${BLUE}docker compose -f docker-compose.caddy.yml ps${NC}"
    echo -e "  Остановка:   ${BLUE}docker compose -f docker-compose.caddy.yml down${NC}"
    echo -e "  Запуск:      ${BLUE}docker compose -f docker-compose.caddy.yml up -d${NC}"
    echo -e "  Перезапуск Sub:   ${BLUE}docker compose -f docker-compose.caddy.yml restart sub-service${NC}"
    echo -e "  Перезапуск Caddy: ${BLUE}docker compose -f docker-compose.caddy.yml restart caddy${NC}"
    echo -e "  Логи Sub:    ${BLUE}docker compose -f docker-compose.caddy.yml logs -f sub-service${NC}"
    echo -e "  Логи Caddy:  ${BLUE}docker compose -f docker-compose.caddy.yml logs -f caddy${NC}\n"
fi

echo -e "${YELLOW}Конфигурация:${NC}"
echo -e "  Sub Service:    ${BLUE}$ENV_SUB_FILE${NC}"
echo -e "  Docker Compose: ${BLUE}$INSTALL_DIR/.env${NC}\n"

echo -e "${YELLOW}Следующие шаги:${NC}"
echo -e "  1.1. Настройте Robokassa в личном кабинете (https://login.robokassa.ru/)"
echo -e "  1.2. Подставьте логин и пароли в ROBO переменные (/opt/reinar_panel/web/sub/.env.sub.prod)"
echo -e "  2. Настройте Telegram бота. Получите токен в @BotFather, подключите бота"

