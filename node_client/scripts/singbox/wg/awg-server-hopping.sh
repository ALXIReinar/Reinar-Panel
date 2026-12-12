#!/bin/bash

# Адреса самого сервера внутри туннеля (с маской). Передаются из панели.
# Пример: 10.1.0.1/16
IP_ADDR=$1
# Пример: fd00:1::1/64
IP_VERSION=$2

log() { echo -e "$1" >&2; }

if [ -z "$NODE_ID" ] || [ -z "$PROTO_ID" ]; then
    log "\033[31mОшибка: Укажите NODE_ID и PROTO_ID в переменных окружения!\033[0m"
    exit 1
fi

if [ -z "$IP_ADDR" ] || [ -z "$IP_VERSION" ]; then
    log "Ошибка: Необходимы параметры IP_ADDR, IP_VERSION !"
    log "Использование: bash node_client/scripts/sing-box/wg/awg-server-hopping.sh <ip_addr> <ip_version>"
    exit 1
fi

if [[ "$IP_VERSION" != "4" && "$IP_VERSION" != "6" ]]; then
    log "IP_VERSION must be 4 or 6"
    exit 1
fi

# Используем кастомный бинарник!
SINGBOX_BIN="/usr/local/bin/sing-box-awg"
if ! "$SINGBOX_BIN" version 2>/dev/null | grep -q -- "-reinar"; then
    log "\033[33mВНИМАНИЕ: $SINGBOX_BIN не похож на кастомную сборку Reinar (-reinar с awg-peer-metrics.patch). Ванильное ядро может не принять поле peers[].name при добавлении пользователей; пересоберите через node_client/scripts/singbox/wg/install-awg-fork.sh.\033[0m"
fi
CONFIG_DIR="/etc/reinar/configs/sing-box-awg/awg"
PANEL_URL="http://${ADMIN_PANEL_IP:-10.0.0.1}:$ADMIN_PANEL_PORT"
PANEL_CALLBACK_URL="$PANEL_URL/api/v1/server/nodes/protocols/register"
PANEL_CONFIRM_URL="$PANEL_URL/api/v1/server/nodes/protocols/confirm"
IPTABLES_BIN=$(command -v iptables)
IP6TABLES_BIN=$(command -v ip6tables)

mkdir -p "$CONFIG_DIR"

# Функция поиска свободного диапазона портов (размером 100 портов)
find_free_port_range() {
    local range_size=100
    local start_port=20000
    local max_port=60000
    local used_ports
    used_ports=$(ss -Hlntu | awk '{sub(/^.*:/, "", $5); print $5}')

    while [ $start_port -le $max_port ]; do
        local end_port=$((start_port + range_size - 1))
        local busy=0

        for p in $(seq $start_port $end_port); do
            if grep -Fxq "$p" <<< "$used_ports"; then
                busy=1
                break
            fi
        done

        if [ $busy -eq 0 ]; then
            echo "$start_port $end_port"
            return 0
        fi

        start_port=$((start_port + range_size))
    done

    log "Ошибка: нет свободного диапазона портов для hopping."
    return 1
}

# Функция поиска свободного порта
find_free_port() {
    local port=$1
    while [[ -n $(ss -Hlntu "sport = :$port") ]]; do
        port=$((port + 1))
    done
    echo $port
}

AWG_PORT=$(find_free_port 51820)
METRICS_PORT=$(find_free_port 10085)

log "Выделен порт для WireGuard: $AWG_PORT"
log "Выделен порт для Метрик: $METRICS_PORT"

# --- ГЕНЕРАЦИЯ КЛЮЧЕЙ СЕРВЕРА ---
# sing-box выдает вывод вида:
# PrivateKey: <base64>
# PublicKey: <base64>
WG_KEYS=$($SINGBOX_BIN generate wg-keypair)
WG_PRIVATE_KEY=$(echo "$WG_KEYS" | grep PrivateKey | awk '{print $2}')
WG_PUBLIC_KEY=$(echo "$WG_KEYS" | grep PublicKey | awk '{print $2}')
NODE_HASH_SALT=$(openssl rand -base64 12)

# Ищем свободный диапазон для хоппинга
HOP_RANGE=$(find_free_port_range) || exit 1
read -r RANGE_START RANGE_END <<< "$HOP_RANGE"


log "Выделен порт для AmneziaWG: $AWG_PORT"
log "Выделен диапазон портов для Port Hopping: ${RANGE_START}-${RANGE_END}"

REGISTER_BODY=$(jq -n \
    --argjson proto_id "$PROTO_ID" \
    --argjson node_id "$NODE_ID" \
    --argjson proto_port "$AWG_PORT" \
    --argjson metrics_port "$METRICS_PORT" \
    --arg title "$TITLE" \
    --arg subnet_key "node_ipv${IP_VERSION}_subnet" \
    --arg subnet "$IP_ADDR" \
    --arg public_key "$WG_PUBLIC_KEY" \
    --arg salt "$NODE_HASH_SALT" \
    --argjson hop_start "$RANGE_START" \
    --argjson hop_end "$RANGE_END" \
    '{
        proto_id: $proto_id,
        node_id: $node_id,
        proto_port: $proto_port,
        metrics_port: $metrics_port,
        title: $title,
        constant_node_data_obj: {
            ($subnet_key): $subnet,
            node_public_key: $public_key,
            node_hash_salt: $salt,
            node_hop_start: $hop_start,
            node_hop_end: $hop_end
        }
    }')
REG_RESPONSE=$(mktemp)
HTTP_CODE=$(curl -s -w "%{http_code}" -o "$REG_RESPONSE" -X POST "$PANEL_CALLBACK_URL" \
     -H "Content-Type: application/json" \
     -d "$REGISTER_BODY")

if [ "$HTTP_CODE" -ne 200 ]; then
    log "\033[31mОшибка регистрации (HTTP $HTTP_CODE): $(cat "$REG_RESPONSE")\033[0m"
    rm -f "$REG_RESPONSE"
    exit 1
fi

NODE_PROTO_ID=$(jq -r '.node_proto_id' "$REG_RESPONSE")
TITLE=$(jq -r '.title' "$REG_RESPONSE")
rm -f "$REG_RESPONSE"

log "Назначен NODE_PROTO_ID: $NODE_PROTO_ID"


# Семейство публичного адреса независимо от адреса внутри туннеля.
HOP_RULE="-p udp --dport ${RANGE_START}:${RANGE_END} -m addrtype --dst-type LOCAL -j REDIRECT --to-ports $AWG_PORT"

# --- 2. ГЕНЕРАЦИЯ ПАРАМЕТРОВ ОБФУСКАЦИИ (AWG) ---
# Генерируем уникальный профиль маскировки для каждой ноды
JC=$(( RANDOM % 10 + 3 ))           # от 3 до 12
JMIN=$(( RANDOM % 20 + 40 ))        # от 40 до 59
JMAX=$(( RANDOM % 300 + 700 ))      # от 700 до 999
S1=$(( RANDOM % 100 + 15 ))         # от 15 до 114
S2=$(( RANDOM % 100 + 15 ))         # от 15 до 114

# H1-H4 - большие случайные числа (магические заголовки)
# Bash RANDOM генерирует от 0 до 32767, комбинируем для получения больших int
generate_magic() { echo $(( (RANDOM << 15) | RANDOM )); }
H1=$(generate_magic)
H2=$(generate_magic)
H3=$(generate_magic)
H4=$(generate_magic)

# Генерация конфига Sing-box
CONFIG_PATH="$CONFIG_DIR/awg-hopping-${NODE_PROTO_ID}.json" # конфиги не должны совпасть
cat <<EOF > "$CONFIG_PATH"
{
  "log": {
      "level": "warn"
  },
  "experimental": {
    "v2ray_api": {
      "listen": "127.0.0.1:$METRICS_PORT",
      "stats": {
        "enabled": true,
        "inbounds": [
          "awg-in"
        ],
        "users": []
      }
    }
  },
  "endpoints": [
    {
      "type": "awg",
      "tag": "awg-in",
      "listen_port": $AWG_PORT,
      "address": [
        "$IP_ADDR"
      ],
      "private_key": "$WG_PRIVATE_KEY",
      "peers": [],
      "jc": $JC,
      "jmin": $JMIN,
      "jmax": $JMAX,
      "s1": $S1,
      "s2": $S2,
      "h1": "$H1",
      "h2": "$H2",
      "h3": "$H3",
      "h4": "$H4"
    }
  ],
  "outbounds": [
    {
      "type": "direct",
      "tag": "direct"
    }
  ]
}
EOF

# Читаем содержимое конфиг-файла для первого рендеринга config_link
PROTOCOL_CONFIG_CONTENT=$(cat "$CONFIG_PATH" | jq -Rs .)


# Создание systemd сервиса
# 2. Формирование путей с новым ID
SERVICE_NAME="reinar-awg-${NODE_PROTO_ID}"
SERVICE_PATH="/etc/systemd/system/${SERVICE_NAME}.service"
cat <<EOF > "$SERVICE_PATH"
[Unit]
Description=Sing-box AmneziaWG Node Server Hopping (NODE_PROTO_ID: ${NODE_PROTO_ID})
After=network.target nss-lookup.target

[Service]
User=root
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_BIND_SERVICE CAP_NET_RAW
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_BIND_SERVICE CAP_NET_RAW
NoNewPrivileges=true
ExecStart=$SINGBOX_BIN run -c $CONFIG_PATH
ExecStartPre=+${IPTABLES_BIN} -w -t nat -A PREROUTING ${HOP_RULE}
ExecStartPre=+${IP6TABLES_BIN} -w -t nat -A PREROUTING ${HOP_RULE}
ExecStopPost=+-${IPTABLES_BIN} -w -t nat -D PREROUTING ${HOP_RULE}
ExecStopPost=+-${IP6TABLES_BIN} -w -t nat -D PREROUTING ${HOP_RULE}
Restart=on-failure
RestartPreventExitStatus=23
LimitNPROC=10000
LimitNOFILE=1000000

[Install]
WantedBy=multi-user.target
EOF

log "2. Запуск юнита $SERVICE_NAME..."
systemctl daemon-reload
systemctl enable "$SERVICE_NAME" >&2
systemctl restart "$SERVICE_NAME" >&2

sleep 1

if ! systemctl is-active --quiet "$SERVICE_NAME"; then
    log "\033[31mСервис $SERVICE_NAME не смог запуститься! Откат...\033[0m"
    systemctl stop "$SERVICE_NAME" || true
    systemctl disable "$SERVICE_NAME" 2>/dev/null || true
    rm -f "$CONFIG_PATH" "$SERVICE_PATH"
    systemctl daemon-reload

    # Оповещаем панель о фейле
    ROLLBACK_BODY=$(jq -n \
      --argjson node_proto_id "$NODE_PROTO_ID" \
      '{node_proto_id: $node_proto_id, status: 3}')
    
    curl -s -X POST "$PANEL_CONFIRM_URL" \
         -H "Content-Type: application/json" \
         -d "$ROLLBACK_BODY" >/dev/null || true
    exit 1
fi

# 6. Финализация статуса в панели
CONFIRM_BODY=$(jq -n \
  --argjson node_proto_id "$NODE_PROTO_ID" \
  --arg service_name "$SERVICE_NAME" \
  --arg reload_cmd "systemctl restart $SERVICE_NAME" \
  --arg config_path "$CONFIG_PATH" \
  --argjson config_content "$PROTOCOL_CONFIG_CONTENT" \
  '{
    node_proto_id: $node_proto_id,
    status: 2,
    service_name: $service_name,
    reload_core_command: $reload_cmd,
    config_path: $config_path,
    config_content: $config_content
  }')

curl -s -X POST "$PANEL_CONFIRM_URL" \
     -H "Content-Type: application/json" \
     -d "$CONFIRM_BODY" >/dev/null


log "=================================================="
log "✓ Виртуальная нода успешно создана!"
log "AmneziaWG развернут (кастомное Sing-Box ядро)."
log "Node Proto ID: $NODE_PROTO_ID"
log "Config Path: $CONFIG_PATH"
log "Title: $TITLE"
log "Основной Порт: $AWG_PORT | Port Hopping Range: ${RANGE_START}-${RANGE_END}"
log "Public Key: $WG_PUBLIC_KEY"
log "Обфускация: JC=$JC, JMIN=$JMIN, JMAX=$JMAX"
log "=================================================="


# 7. Возврат результата в stdout (JSON) для вызывающего скрипта
jq -n \
  --arg node_proto_id "$NODE_PROTO_ID" \
  --arg service_name "$SERVICE_NAME" \
  '{node_proto_id: $node_proto_id, service_name: $service_name}'
