#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export LC_ALL=C
MODE=${1:-auto}
case "$MODE" in auto|install|check) ;; -h|--help) echo 'Usage: xray-install [auto|install|check]'; exit 0;; *) echo 'Unknown mode' >&2; exit 2;; esac
[[ $EUID -eq 0 ]] || { echo 'Run as root' >&2; exit 1; }
. /etc/os-release
[[ ${ID:-} == ubuntu && -d /run/systemd/system ]] || { echo 'Ubuntu with systemd required' >&2; exit 1; }
export XRAY_VERSION=${XRAY_VERSION:-v26.11.9}
export SNI=${SNI:-www.apple.com}
export PORT=${PORT:-23356}
export SERVICE_NAME=${SERVICE_NAME:-api}
export REMARK=${REMARK:-HVOROST}
export SERVER_ADDR=${SERVER_ADDR:-}
export TEST_URL=${TEST_URL:-https://example.com/}
XRAY=/usr/local/bin/xray
CONFIG=/usr/local/etc/xray/config.json
if [[ $MODE == auto ]]; then
  if [[ -x $XRAY && -f $CONFIG ]]; then MODE=check; else MODE=install; fi
fi
if [[ $MODE == install && ( -e $XRAY || -e $CONFIG || -e /etc/systemd/system/xray.service ) ]]; then
  echo 'Existing installation found; use check. No files overwritten.' >&2; exit 1
fi
if [[ $MODE == check && ( ! -x $XRAY || ! -f $CONFIG ) ]]; then
  echo 'Existing Xray installation required.' >&2; exit 1
fi
if [[ $MODE == install ]]; then
  [[ $PORT =~ ^[0-9]{1,5}$ ]] && (( 10#$PORT >= 1 && 10#$PORT <= 65535 )) || { echo 'Invalid PORT' >&2; exit 1; }
  [[ $SNI =~ ^[A-Za-z0-9.-]+$ && $SNI == *.* && $SERVICE_NAME =~ ^[A-Za-z0-9_-]+$ && $XRAY_VERSION =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Invalid installation parameters' >&2; exit 1; }
fi
missing=()
for pair in 'curl:curl' 'openssl:openssl' 'qrencode:qrencode' 'python3:python3' 'ss:iproute2'; do
  command -v "${pair%:*}" >/dev/null || missing+=("${pair#*:}")
done
if ((${#missing[@]})); then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates "${missing[@]}"
fi
if [[ $MODE == install ]]; then
  PORT=$((10#$PORT)); export PORT
  [[ -z $(ss -H -ltn "sport = :$PORT") ]] || { echo 'Port already in use' >&2; exit 1; }
  WORK=$(mktemp -d)
  trap 'rm -rf -- "$WORK"' EXIT
  echo "[+] Checking TLS target $SNI"
  if ! timeout 20 openssl s_client -connect "$SNI:443" -servername "$SNI" -verify_hostname "$SNI" -verify_return_error -tls1_3 -alpn h2 </dev/null >"$WORK/tls" 2>&1 || ! grep -q 'ALPN protocol: h2' "$WORK/tls"; then
    echo 'TLS target check failed; Xray not installed.' >&2; exit 1
  fi
  echo "[+] Installing pinned Xray $XRAY_VERSION"
  curl -fsSL --retry 3 https://raw.githubusercontent.com/XTLS/Xray-install/main/install-release.sh -o "$WORK/install.sh"
  bash "$WORK/install.sh" install --version "$XRAY_VERSION"
fi
python3 - "$MODE" <<'HVOROST_PY'
