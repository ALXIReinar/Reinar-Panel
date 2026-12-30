#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    cat <<'EOF'
Использование: scripts/sync-reinar-vds.sh [--dry-run] [--deploy] ЦЕЛЬ ФАЙЛ...
Цели: sub, web, arq_worker, node_client, vnode_checker, frontend.
Файлы указываются относительно корня репозитория. По умолчанию только копирование.
--dry-run показывает число отличающихся файлов. Подробности доступны в логе.
--deploy после копирования применяет код в указанном сервисе, даже если файлы совпали.
EOF
}

reject() {
    printf 'Синхронизация: %s\n' "$1" >&2
    exit 2
}

dry_run=false
deploy=false
while (( $# )); do
    case $1 in
        --dry-run) dry_run=true ;;
        --deploy) deploy=true ;;
        -h|--help) usage; exit 0 ;;
        --*) reject "неизвестный параметр $1" ;;
        *) break ;;
    esac
    shift
done
(( $# >= 2 )) || reject 'нужны цель и хотя бы один файл. Подсказка: --help'

target=$1
shift
case $target in
    sub) prefix=web/sub/; destination=/opt/reinar_panel ;;
    web) prefix=web/; destination=/opt/reinar_panel ;;
    arq_worker) prefix=web/arq_worker/; destination=/opt/reinar_panel ;;
    node_client) prefix=node_client/; destination=/opt/reinar_panel/node ;;
    vnode_checker) prefix=vnode_checker/; destination=/root/Reinar-Panel ;;
    frontend) prefix=frontend/dist/; destination=/opt/reinar_panel ;;
    *) reject "неизвестная цель $target" ;;
esac
if [[ $target == vnode_checker && $deploy == true ]]; then
    reject 'vnode_checker запускается вручную, используйте копирование'
fi

if [[ -n ${SYNC_REPO_ROOT:-} ]]; then
    repo=$(cd -- "$SYNC_REPO_ROOT" && pwd -P)
else
    repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
fi
cd -- "$repo"
for path in "$@"; do
    [[ $path == "$prefix"* && $path =~ ^[a-zA-Z0-9_./+-]+$ ]] ||
        reject "файл должен находиться в $prefix"
    case "/$path/" in
        */.*/*|*//*|*/secrets/*|*/__pycache__/*|*/*_logs/*|*/venv/*|*/*.log/*)
            reject 'служебные файлы, логи и секреты исключены'
            ;;
    esac
    if [[ $target == web && ( $path == web/sub/* || $path == web/arq_worker/* ) ]]; then
        reject "для $path укажите цель sub или arq_worker"
    fi
    [[ -f $path && $(realpath -e -- "$path") == "$repo/$path" ]] ||
        reject "ожидается обычный файл без символических ссылок: $path"
done

for command in ssh rsync; do
    command -v "$command" >/dev/null || reject "не найдена команда $command"
done
mkdir -p .claude/logs
log=$(mktemp "$repo/.claude/logs/reinar-sync.XXXXXX.log")
ssh_opts=(-o BatchMode=yes -o ControlMaster=no -o ControlPath=none -o ConnectTimeout=10
          -o ServerAliveInterval=15 -o ServerAliveCountMax=3)
ssh_vds() { ssh "${ssh_opts[@]}" reinar-vds "$@"; }
rsync_ssh="ssh ${ssh_opts[*]}"
stage=

cleanup() {
    if [[ -n $stage ]]; then
        ssh_vds "flock -n /run/lock/reinar-source-sync.lock rm -rf -- '$stage'" >>"$log" 2>&1 || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

fail() {
    local fallback=$1 detail
    detail=$(sed -n 's/^SYNC_ERROR //p' "$log" | tail -n 1)
    if [[ -z $detail ]]; then
        detail=$(awk '/^(ssh:|rsync:|rsync error:|Connection .*closed|Permission denied)/ { line=$0 } END { print line }' "$log")
        if [[ -n $detail ]]; then
            detail="$fallback ($detail)"
        else
            detail=$fallback
        fi
    fi
    printf 'Синхронизация %s: %.260s. Лог: %s\n' "$target" "$detail" "$log" >&2
    exit 1
}

if [[ $dry_run == true ]]; then
    rsync -rpnci --out-format='%i %n' --relative --no-implied-dirs -e "$rsync_ssh" -- \
        "$@" "reinar-vds:$destination/" >>"$log" 2>&1 || fail 'не удалось сравнить файлы'
    count=$(awk 'substr($1, 2, 1) == "f" {n++} END {print n+0}' "$log")
    printf 'Синхронизация %s: предварительный просмотр, файлов к передаче — %s. Лог: %s\n' "$target" "$count" "$log"
    exit 0
fi

stage=$(ssh_vds 'mktemp -d /tmp/reinar-sync.XXXXXXXX' 2>>"$log") || fail 'не удалось создать staging на VDS'
[[ $stage =~ ^/tmp/reinar-sync\.[a-zA-Z0-9]+$ ]] || { stage=; fail 'VDS вернул неожиданный путь staging'; }
rsync -rp --relative -e "$rsync_ssh" -- "$@" "reinar-vds:$stage/" >>"$log" 2>&1 ||
    fail 'не удалось передать файлы'

if ! ssh_vds bash -s -- "$stage" "$destination" "$target" "$deploy" >>"$log" 2>&1 <<'REMOTE'
set -Eeuo pipefail
stage=$1 destination=$2 target=$3 deploy=$4
phase='не удалось захватить блокировку, идёт другая синхронизация'
backup=
image_backup=
previous_alias=
mutated=false
activation_started=false
node_was_active=false
changed=()
new_files=()

wait_for_node() {
    local deadline=$(( SECONDS + 90 )) pid
    while (( SECONDS < deadline )); do
        pid=$(systemctl show --property MainPID --value reinar-node) || return
        if [[ $pid =~ ^[1-9][0-9]*$ ]] &&
            ss -Hltnp | grep -F "pid=$pid," >/dev/null; then
            return 0
        fi
        sleep 2
    done
    return 1
}

activate() {
    case $target in
        sub)
            docker compose up -d --no-deps --no-build --wait --wait-timeout 90 sub-service
            ;;
        web|arq_worker)
            docker compose restart "$service" &&
                docker compose up -d --no-deps --no-build --no-recreate --wait --wait-timeout 90 "$service"
            ;;
        node_client)
            systemctl restart reinar-node && wait_for_node
            ;;
        frontend)
            docker ps --filter "name=^/caddy-admin$" --filter "status=running" --format '{{.Names}}' |
                grep -Fxq "caddy-admin"
            ;;
    esac
}

finish() {
    local rc=$? restored=true path
    (( rc != 0 )) || return 0
    trap - EXIT
    set +e
    if [[ $mutated == true ]]; then
        for path in "${changed[@]}"; do
            if [[ -f $backup/files/$path ]]; then
                cp -a -- "$backup/files/$path" "$destination/$path" || restored=false
            fi
        done
        for path in "${new_files[@]}"; do
            rm -f -- "$destination/$path" || restored=false
        done
    fi
    if [[ -n $image_backup && $activation_started == true ]]; then
        docker image tag "$image_backup" reinar_panel/web_service || restored=false
    fi
    if [[ $activation_started == true ]]; then
        if [[ $target == node_client && $node_was_active == false ]]; then
            systemctl stop reinar-node || restored=false
        else
            activate || restored=false
        fi
    fi
    if [[ -n $previous_alias ]]; then
        docker image tag "$previous_alias" reinar_panel/web_service || restored=false
    fi
    if [[ $mutated == true || -n $image_backup || $activation_started == true ]]; then
        if [[ $restored == true ]]; then
            phase="$phase. Предыдущее состояние восстановлено"
        else
            phase="$phase. Откат завершился с ошибкой"
        fi
        [[ -z $backup ]] || phase="$phase ($backup)"
    fi
    printf 'SYNC_ERROR %s\n' "$phase"
    exit "$rc"
}
trap finish EXIT

exec 9>/run/lock/reinar-source-sync.lock
flock -w 20 9
phase='не удалось проверить каталог назначения'
cd -- "$destination"
while IFS= read -r -d '' file; do
    path=${file#./}
    [[ $(realpath -m -- "$destination/$path") == "$destination/$path" ]]
    if [[ -e $path ]]; then
        [[ -f $path ]]
        if cmp -s -- "$path" "$stage/$path" &&
            [[ $(stat -c '%a' -- "$path") == "$(stat -c '%a' -- "$stage/$path")" ]]; then
            continue
        fi
    else
        new_files+=("$path")
    fi
    changed+=("$path")
done < <(cd -- "$stage" && find . -type f -print0)

if [[ $deploy == true ]]; then
    phase='сервис или его конфигурация недоступны на VDS'
    case $target in
        sub) compose_dir=$destination/web/sub; service=sub-service ;;
        web) compose_dir=$destination/web; service=web-service ;;
        arq_worker) compose_dir=$destination/web; service=arq-sub-worker ;;
        node_client)
            systemctl cat reinar-node >/dev/null
            if systemctl is-active --quiet reinar-node; then
                node_was_active=true
            fi
            ;;
        frontend)
            docker ps --filter "name=^/caddy-admin$" --filter "status=running" --format '{{.Names}}' |
                grep -Fxq "caddy-admin"
            docker inspect --format '{{range .Mounts}}{{if eq .Destination "/var/www/html"}}{{.Source}}{{end}}{{end}}' caddy-admin |
                grep -Fxq "$destination/frontend/dist"
            ;;
    esac
    if [[ $target != node_client && $target != frontend ]]; then
        (cd -- "$compose_dir" && docker compose ps --status running --services "$service") | grep -Fxq "$service"
        if [[ $target == web || $target == arq_worker ]]; then
            docker inspect --format '{{range .Mounts}}{{if eq .Destination "/app/web"}}{{.Source}}{{end}}{{end}}' "$service" |
                grep -Fxq "$destination/web"
        fi
    fi
fi

if (( ${#changed[@]} )) || [[ $target == sub && $deploy == true ]]; then
    phase='не удалось сохранить резервную копию'
    mkdir -p /var/backups/reinar-sync
    backup=$(mktemp -d /var/backups/reinar-sync/"$target".XXXXXXXX)
    mkdir -- "$backup/files"
    printf 'Резервная копия: %s\n' "$backup"
    for path in "${changed[@]}"; do
        if [[ -f $path ]]; then
            cp -a --parents -- "$path" "$backup/files"
        fi
    done
    printf '%s\n' "${new_files[@]}" > "$backup/new-files"
    if [[ $target == sub && $deploy == true ]]; then
        previous_image=$(docker inspect --format '{{.Image}}' sub-service)
        previous_alias=$(docker image inspect --format '{{.Id}}' reinar_panel/web_service)
        tag=reinar_panel/sub-service-backup:${backup##*.}
        docker image tag "$previous_image" "$tag"
        image_backup=$tag
        printf '%s\n' "$tag" > "$backup/image-tag"
    fi
fi

if (( ${#changed[@]} )); then
    phase='не удалось применить файлы на VDS'
    mutated=true
    printf '%s\0' "${changed[@]}" |
        rsync -rp --delay-updates --from0 --files-from=- -- "$stage/" "$destination/"
fi

if [[ $deploy == true ]]; then
    if [[ $target != node_client && $target != frontend ]]; then
        cd -- "$compose_dir"
    fi
    if [[ $target == sub ]]; then
        phase='сборка образа sub-service завершилась ошибкой'
        docker compose build sub-service
    fi
    phase="не удалось запустить или проверить готовность сервиса $target"
    activation_started=true
    activate
fi
printf 'SYNC_OK изменено файлов — %s' "${#changed[@]}"
[[ $deploy == false ]] || printf ', сервис проверен'
printf '\n'
REMOTE
then
    fail 'VDS не завершил синхронизацию'
fi

summary=$(sed -n 's/^SYNC_OK //p' "$log" | tail -n 1)
[[ -n $summary ]] || fail 'VDS не подтвердил результат'
printf 'Синхронизация %s: %s. Лог: %s\n' "$target" "$summary" "$log"
