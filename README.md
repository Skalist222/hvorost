# HVOROST v2 — Xray для Ubuntu

VLESS + gRPC + REALITY, TCP 23356, SNI www.apple.com, serviceName api. Версия сервера по умолчанию фиксирована: v26.11.9 (та же, что уже установлена у пользователя). gRPC устаревает, но сохранён по запросу. Не выполняется автоматический откат версии, отключение firewall или удаление существующего сервера.

## Загрузка в GitHub

Распакуйте архив и поместите **содержимое** в корень репозитория `Skalist222/hvorost`. `xray-install` уже собран: он самодостаточен, не загружает дополнительные шаблоны из вашего репозитория. Все файлы без реальных ключей. Предпочтительно скачать и изучить код до запуска от root.

На чистой Ubuntu:

```bash
wget -qO- https://raw.githubusercontent.com/Skalist222/hvorost/refs/heads/main/xray-install | bash
```

На сервере с прежней установкой — безопасная проверка, без перезапуска, обновления, замены ключей или редактирования серверного JSON:

```bash
wget -qO- https://raw.githubusercontent.com/Skalist222/hvorost/refs/heads/main/xray-install | bash -s -- check
```

Режим без аргумента автоматически выбирает install/check. Явный `install` отказывается работать поверх существующей установки. В режиме check ожидается один VLESS/gRPC/REALITY inbound и один UUID, как в прежнем установщике. Если первый запуск был прерван до формирования конфигурации, check может завершиться ошибкой; автоматическое удаление не предусмотрено.

Варианты для чистого сервера:

```bash
wget -qO- https://raw.githubusercontent.com/Skalist222/hvorost/main/xray-install | SERVER_ADDR=vpn.example.com PORT=23356 SNI=www.apple.com REMARK=HVOROST bash -s -- install
```

`SERVER_ADDR` — собственный IPv4 или DNS-имя сервера; по умолчанию определяется через api.ipify.org. Для нестандартного NAT задайте адрес явно. `SNI`, `PORT`, `SERVICE_NAME`, `XRAY_VERSION` применяются только при установке. `REMARK`, `SERVER_ADDR`, `TEST_URL` применяются и при check. `TEST_URL` должен возвращать HTTPS 2xx, по умолчанию example.com. В check публичный ключ вычисляется заново из фактического серверного приватного ключа через OpenSSL, не из старой ссылки. Приватный ключ не экспортируется.

## Результат

Новые файлы: `/root/xray-client/v2/`. Старые файлы `/root/xray-client/` и серверные ключи сохраняются.

- `client-original-ios.json` — исходная структура «Латвия», с новым адресом, портом, UUID, ключом, ShortID, SNI, serviceName и названием. Сохранены даже путь iOS, fragment, mode, publicKey и Unicode-тире в исходных regexp. Не рекомендуется импортировать вне исходного окружения iOS.
- `client.json` — та же структура без абсолютного пути логов iOS. Fingerprint edge.
- `client-compatible-edge.json` — исправленные Punycode, правила доменов, multiMode, уровень логирования; нестандартный fragment убран. publicKey сохранён.
- `client-compatible-chrome.json` — тот же совместимый вариант с chrome.
- `client-modern-chrome.json` — chrome и современное имя password вместо publicKey.
- `client-selected.json`, `vless.txt`, `qr.png` — выдаются только если соответствующий профиль прошёл локальный тест HTTPS; при повторном неудачном тесте удаляются прежние выбранные файлы в v2, чтобы не выдавать устаревший результат.
- `status.json`, `*.log` — результаты тестов и журнал сервера.

В терминале тестируются все четыре переносимые конфигурации. Первый прошедший вариант выбирается автоматически; переключение edge → chrome явно отражено в результате. Для проверки временный клиент слушает случайный локальный SOCKS-порт и подключается к 127.0.0.1:серверный_порт. Запрос принудительно идёт через proxy. Проверяются синтаксис экспортируемого профиля, запуск клиента и реальный HTTPS-ответ 2xx через VLESS. Это проверяет связку на VPS, но не гарантирует совместимость версии HAPP и доступность TCP извне. `fragment` не является стандартным полем VLESS outbound, его фактическая поддержка в исходном приложении неизвестна.

QR не содержит полного клиентского JSON и правил DNS/маршрутизации. Для сохранения JSON импортируйте `client-selected.json` как пользовательскую конфигурацию, если клиент поддерживает такой импорт.

## После запуска

```bash
cat /root/xray-client/v2/status.json
cat /root/xray-client/v2/vless.txt
qrencode -t ANSIUTF8 < /root/xray-client/v2/vless.txt
```

Если локальный тест не прошёл:

```bash
cat /root/xray-client/v2/status.json
tail -n 40 /root/xray-client/v2/client-compatible-chrome.json.log
journalctl -u xray -n 50 --no-pager
```

Если локальный тест прошёл, а HAPP не работает, проверьте доступность TCP-порта с внешнего компьютера (PowerShell `Test-NetConnection <IP> -Port 23356`) и firewall в панели VPS. Не отключайте firewall целиком. В режиме install активный UFW получает разрешение только на выбранный TCP-порт. В режиме check firewall не меняется.

Не публикуйте сгенерированные JSON, URI, QR или debug-логи: они содержат данные подключения. При раскрытии UUID замените его на сервере и обновите клиентские профили.

## Разработка

`templates/` — редактируемые шаблоны; `src/` — исходники. После правок выполните `python3 build.py`, затем `bash -n xray-install` и `python3 tests.py`. В GitHub загружайте также пересобранный `xray-install`. Python 3 и OpenSSL нужны для локального теста исходников.

Проверено при сборке: синтаксис Bash/Python, шаблоны, подстановка, тестовый вектор X25519 (RFC 7748), соответствие URI и JSON, отсутствие приватного ключа в клиентах. Реальный VPS/HAPP из среды сборки недоступен. Полный сетевой тест выполняет сам установщик.

Справочные материалы: https://github.com/XTLS/Xray-core/issues/7259 (несовместимость edge с некоторыми новыми версиями REALITY), https://github.com/XTLS/Xray-examples/tree/main/VLESS-gRPC-REALITY , https://github.com/XTLS/Xray-install .
