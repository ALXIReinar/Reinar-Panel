#!/bin/bash

CERT_PATH=${1:-$CERT_PATH}
KEY_PATH=${2:-$KEY_PATH}
SNI_DOMAIN=${3:-${DOMAIN:-$SNI_DOMAIN}}

log() { echo -e "$1" >&2; }

if [ -z "$NODE_ID" ] || [ -z "$PROTO_ID" ]; then
    log "\033[31mОшибка: Укажите NODE_ID и PROTO_ID в переменных окружения!\033[0m"
    exit 1
fi

if [ -z "$CERT_PATH" ] || [ -z "$KEY_PATH" ] || [ -z "$SNI_DOMAIN" ]; then
    log "Ошибка: Необходимы параметры CERT_PATH, KEY_PATH, DOMAIN!"
    log "Использование: bash node_client/scripts/singbox/tuicv5/tls.sh <cert_path> <key_path> <domain>"
    exit 1
fi

if [ -z "$TITLE" ]; then
    log "Название для виртуальной ноды не указано. Будет использовано составное"
    TITLE="Vnode_PrId-'$PROTO_ID'_NId-'$NODE_ID'"
fi

SINGBOX_BIN="/usr/local/bin/sing-box"
CONFIG_DIR="/etc/reinar/configs/sing-box/tuicv5"
PANEL_URL="http://${ADMIN_PANEL_IP:-10.0.0.1}:$ADMIN_PANEL_PORT"
PANEL_CALLBACK_URL="$PANEL_URL/api/v1/server/nodes/protocols/register"
PANEL_CONFIRM_URL="$PANEL_URL/api/v1/server/nodes/protocols/confirm"

mkdir -p "$CONFIG_DIR"

# Функция поиска свободного порта
find_free_port() {
    local port=$1
    while ss -lntu | awk '{print $4}' | grep -q ":$port$"; do
        port=$((port + 1))
    done
    printf '%s\n' "$port"
}

INTERNAL_PORT=$(find_free_port 8443)
METRICS_PORT=$(find_free_port 10085)

log "Выделен внутренний порт для Sing-box: $INTERNAL_PORT"

log "1. Регистрация ноды в панели и получение node_proto_id..."

REG_RESPONSE=$(mktemp)
HTTP_CODE=$(curl -s -w "%{http_code}" -o "$REG_RESPONSE" -X POST "$PANEL_CALLBACK_URL" \
     -H "Content-Type: application/json" \
     -d '{
           "proto_id": '"$PROTO_ID"',
           "node_id": '"$NODE_ID"',
           "proto_port": '"$INTERNAL_PORT"',
           "metrics_port": '"$METRICS_PORT"',
           "title": "'"$TITLE"'"
         }')

if [ "$HTTP_CODE" -ne 200 ]; then
    log "\033[31mОшибка регистрации (HTTP $HTTP_CODE): $(cat "$REG_RESPONSE")\033[0m"
    rm -f "$REG_RESPONSE"
    exit 1
fi

NODE_PROTO_ID=$(jq -r '.node_proto_id' "$REG_RESPONSE")
TITLE=$(jq -r '.title' "$REG_RESPONSE")
rm -f "$REG_RESPONSE"

log "Назначен NODE_PROTO_ID: $NODE_PROTO_ID"

CONFIG_PATH="$CONFIG_DIR/tuicv5-tls-${NODE_PROTO_ID}.json"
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
          "tuic-in"
        ],
        "users": []
      }
    }
  },
  "inbounds": [
    {
      "type": "tuic",
      "tag": "tuic-in",
      "listen": "::",
      "listen_port": $INTERNAL_PORT,
      "users": [],
      "congestion_control": "bbr",
      "zero_rtt_handshake": true,
      "tls": {
        "enabled": true,
        "server_name": "$SNI_DOMAIN",
        "certificate_path": "$CERT_PATH",
        "key_path": "$KEY_PATH",
        "alpn": ["h3"]
      }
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
SERVICE_NAME="reinar-tuicv5-${NODE_PROTO_ID}"
SERVICE_PATH="/etc/systemd/system/${SERVICE_NAME}.service"
cat <<EOF > "$SERVICE_PATH"
[Unit]
Description=Sing-box TUIC v5 Node (NODE_PROTO_ID: ${NODE_PROTO_ID})
After=network.target nss-lookup.target

[Service]
User=root
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_BIND_SERVICE
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_BIND_SERVICE
NoNewPrivileges=true
ExecStart=$SINGBOX_BIN run -c $CONFIG_PATH
Restart=on-failure
RestartPreventExitStatus=23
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

# Хук на авто-рестарт виртуальной ноды при обновлении сертификата acme.
if [ -n "$SERVICES_LIST" ] && ! grep -Fxq "$SERVICE_NAME" "$SERVICES_LIST" 2>/dev/null; then
    echo "$SERVICE_NAME" >> "$SERVICES_LIST"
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
log "Node Proto ID: $NODE_PROTO_ID"
log "Config Path: $CONFIG_PATH"
log "Title: $TITLE"
log "Основной Порт: $INTERNAL_PORT"
log "=================================================="

# 7. Возврат результата в stdout (JSON) для вызывающего скрипта
jq -n \
  --arg node_proto_id "$NODE_PROTO_ID" \
  --arg service_name "$SERVICE_NAME" \
  '{node_proto_id: $node_proto_id, service_name: $service_name}'
