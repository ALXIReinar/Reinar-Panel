# Проверка шаблонов виртуальных нод

Запускайте команды от root на dev-стенде из родительского каталога пакета `vnode_checker/`.
Нужны Python 3.12, рабочие админка, саб-сервис, нод-клиент и PostgreSQL.
Checker использует собственную копию компилятора и валидатора конвертеров. С нод-клиентом он общается через HTTP.

```bash
python3.12 -m venv venv-checker
```

На VDS с системным Python 3.10 окружение можно создать на Python 3.12, который уже установлен нод-клиентом.

```bash
/opt/reinar_panel/node/uv/uv venv --seed \
    --python "$(readlink -f /opt/reinar_panel/node/venv/bin/python)" venv-checker
```

После создания окружения установите зависимости и подготовьте настройки.

```bash
venv-checker/bin/python -m pip install -r vnode_checker/requirements.txt
cp -n vnode_checker/checker.example.yaml vnode_checker/checker.yaml
```

В `checker.yaml` укажите физическую ноду, тестовые подписку и план, адреса сервисов,
доступный с хоста адрес PostgreSQL и путь к файлу параметров БД. Соединение с БД работает в режиме
`READ ONLY`. Для OpenAPI и приватных маршрутов админки действует `allowed_ips` или JWT.
Если нужен JWT, передайте `VNODE_CHECKER_ACCESS_TOKEN` и при необходимости
`VNODE_CHECKER_REFRESH_TOKEN` через окружение процесса. Для TLS задайте `domain` и `email`.
Для S2 сверьте `collector_log_args` и интервал коллектора ARQ с настройками стенда.

```bash
venv-checker/bin/python -m vnode_checker manifest generate --no-prompt
venv-checker/bin/python -m vnode_checker manifest lint
venv-checker/bin/python -m vnode_checker manual print xray-vless-reality-xhttp
venv-checker/bin/python -m vnode_checker sweep --only xray-vless-reality-xhttp
venv-checker/bin/python -m vnode_checker verify --template xray-vless-reality-xhttp
venv-checker/bin/python -m vnode_checker report coverage
```

Записи `unresolved` в манифесте сохраняют пропуск до решения владельца. После выбора скрипта
укажите `install_script`, проверьте `tls` и `cdn`, затем очистите `skip` и повторите линт.
`sweep` выполняет S1 и S1.5. Флаг `--interactive` добавляет проверку с телефона.
Перед подключением дождитесь приглашения S2 после базового сбора метрик. После ввода вердикта
проверка может ждать следующий сбор. Для Shadowsocks TCP метод установки задаётся в `args` манифеста.
Для S1.5 параметр `bind_wait_s` должен покрывать ожидание фоновой задачи и интервал записи
конфига на нод-клиенте. По умолчанию чекер ждёт 30 секунд.
`--from` начинает с указанного шаблона в порядке прогона, `--resume` продолжает по ID прогона,
`--continue-on-fail` позволяет перейти к следующему шаблону после сбоя с успешной отвязкой.

Для `verify` можно указать `--node-proto-id` вместо `--template`. Выбранная нода должна иметь
успешный результат S1 в журнале прогонов. Если тестовый план содержит другие локации или на
физической ноде работают другие VPN-unit, прогон останавливается на проверке изоляции.
Перед CDN-прогоном подтвердите готовность DNS и Cloudflare в интерактивном запросе или флагом
`--confirm-cdn-ready`. Для sing-box нужна проверенная сборка с `with_v2ray_api`.

Отчёт сохраняется в `runs/results.jsonl`. Логи и снимки в `runs/` могут содержать конфиги и ссылки
подключения. После прогона инструмент отвязывает проверенную ноду, дожидается применения
удаления пользователя и останавливает юнит. Для
`verify --keep-running` успешно проверенная нода остаётся запущенной до следующего прогона.
Файлы, unit, записи нод и сертификаты остаются для ручной очистки владельцем.
