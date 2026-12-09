#!/bin/bash
set -euo pipefail

AWG_VERSION=50-reinar
AWG_COMMIT=c549cd86d65b6df0e90bd47e377898f8aa186da3
AWG_SHA256=8e97adec2bea8dae62e198682ef5144ba33a70546c9f57fa2f900d4f3d5ae5bc
GO_VERSION=1.26.11

case "$(uname -m)" in
    x86_64)
        go_arch=amd64
        go_sha256=9849f4e04ee35303714e34fbc3ac8ab44ea3e448a95aa182f91e3b9b79c710ec
        ;;
    aarch64)
        go_arch=arm64
        go_sha256=6c2f29b458b5add0835f18b776f69c8881a6d88428f1484a6da55755e620757e
        ;;
    *)
        echo "Ошибка: поддерживаются архитектуры x86_64 и aarch64." >&2
        exit 1
        ;;
esac

bin_dir="${DESTDIR:-}/usr/local/bin"
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ -z "${DESTDIR:-}" && "$EUID" -ne 0 ]]; then
    echo "Для установки запустите скрипт с правами root." >&2
    exit 1
fi

work_dir=$(mktemp -d)
staged_binary=
cleanup() {
    if [[ -n "$staged_binary" ]]; then
        rm -f -- "$staged_binary"
    fi
    rm -rf -- "$work_dir"
}
trap cleanup EXIT

echo "ВНИМАНИЕ: собирается кастомное ядро sing-box-awg ($AWG_VERSION) на базе форка awgm-box с патчем awg-peer-metrics.patch." >&2
echo "Кастомная сборка отличается от ванильного sing-box (добавлена поддержка AWG и поле peers[].name для V2Ray API метрик)" >&2
echo "и может вести себя иначе в нестандартных сценариях; ванильный бинарник несовместим с шаблонами singbox-awg-*." >&2
echo "Скачиваем исходники awgm-box $AWG_COMMIT и Go $GO_VERSION ($go_arch)."
curl -fsSL --retry 3 "https://codeload.github.com/hoaxisr/awgm-box/tar.gz/$AWG_COMMIT" \
    -o "$work_dir/awgm-box.tar.gz"
curl -fsSL --retry 3 "https://go.dev/dl/go$GO_VERSION.linux-$go_arch.tar.gz" -o "$work_dir/go.tar.gz"
(
    cd "$work_dir"
    printf '%s  %s\n' "$AWG_SHA256" awgm-box.tar.gz "$go_sha256" go.tar.gz | sha256sum --check --status
)
tar -xzf "$work_dir/awgm-box.tar.gz" -C "$work_dir"
tar -xzf "$work_dir/go.tar.gz" -C "$work_dir"

echo "Собираем AWG с поддержкой пользовательских метрик V2Ray API."
(
    cd "$work_dir/awgm-box-$AWG_COMMIT"
    patch --batch --forward -p1 < "$script_dir/awg-peer-metrics.patch"
    tags=$(cat release/DEFAULT_BUILD_TAGS_OTHERS)
    ldflags=$(cat release/LDFLAGS)
    CGO_ENABLED=0 GOOS=linux GOARCH="$go_arch" GOTOOLCHAIN=local \
        GOCACHE="$work_dir/cache" GOMODCACHE="$work_dir/mod" \
        "$work_dir/go/bin/go" build -p 2 -mod=readonly -modcacherw -trimpath -buildvcs=false \
        -tags "$tags,with_awg,with_gvisor" \
        -ldflags "$ldflags -X github.com/sagernet/sing-box/constant.Version=$AWG_VERSION -s -w" \
        -o "$work_dir/sing-box" ./cmd/sing-box
)

echo 'Проверяем, что бинарник принимает AWG-конфигурацию с V2Ray API.'
"$work_dir/sing-box" check -c /dev/stdin <<'EOF'
{"endpoints":[{"type":"awg","address":["172.31.0.1/16"],"private_key":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="}],"experimental":{"v2ray_api":{"listen":"127.0.0.1:10085","stats":{"enabled":true}}}}
EOF

# Заменяем рабочий бинарник только после успешной сборки и проверки.
mkdir -p -- "$bin_dir"
staged_binary=$(mktemp "$bin_dir/.sing-box-awg.XXXXXXXX")
install -m 0755 -- "$work_dir/sing-box" "$staged_binary"
mv -fT -- "$staged_binary" "$bin_dir/sing-box-awg"
staged_binary=

"$bin_dir/sing-box-awg" version
