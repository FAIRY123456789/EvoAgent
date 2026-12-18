#!/usr/bin/env bash
# Run in the checksum-verified release directory on the named EvoSmash host.
set -Eeuo pipefail
# Public template. Configure the host and back up the target before deployment.
if [[ "${1:-}" != canary && "${EVOSMASH_DEPLOY_CONFIGURED:-}" != yes ]]; then echo "Set site, hostname, backups and EVOSMASH_DEPLOY_CONFIGURED=yes first."; exit 2; fi
base=/opt/evosmash
release=$(pwd -P)
test "$(dirname "$release")" = "$base/releases"
cd "$release"
site=/etc/nginx/conf.d/example-site.conf
rates=/etc/nginx/conf.d/evosmash-rates.conf
snippet=/etc/nginx/evosmash-route.conf
unit=/etc/systemd/system/evosmash.service
backup="$base/backups/$(basename "$release")"
python="$base/venv/bin/python"
validate_release(){
    sha256sum -c --quiet checksums.sha256
    if [ ! -e target/training-lab-1.0.0.jar ]; then
        install -d -m 0755 target
        install -m 0644 "$base/incoming/training-lab-1.0.0.jar" target/
    fi
    sha256sum -c deploy/java.sha256
    "$base/jre21/bin/java" -version
    "$python" -m pip check
}
canary(){
    validate_release
    if ss -Hlnt 'sport = :18172' | grep -q .; then exit 1; fi
    runuser -u evosmash -- bash -se <<'SMOKE'
set -eu
set -a
source .env.production.example
set +a
export PYTHONDONTWRITEBYTECODE=1
tmp=$(mktemp -d /opt/evosmash/shared/state/test.XXXXXXXX)
export EVOSMASH_INVITE_DIGEST="$tmp/sha256"
/opt/evosmash/venv/bin/python -c "import hashlib,secrets,sys,pathlib;p=pathlib.Path(sys.argv[1]);s=secrets.token_hex(12).upper();(p/'secret').write_text(s);(p/'sha256').write_text(hashlib.sha256(s.encode()).hexdigest())" "$tmp"
/opt/evosmash/venv/bin/python -X utf8 lab.py serve --built --deepseek --company --port 18172 &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || true; wait "$pid" || true; unlink "$tmp/secret"; unlink "$tmp/sha256"; rmdir "$tmp"' EXIT
for _ in $(seq 1 55); do
    if curl -sf --max-time 1 http://127.0.0.1:18172/mode >/dev/null; then break; fi
    kill -0 "$pid"; sleep 1
done
/opt/evosmash/venv/bin/python -X utf8 deploy/check.py http://127.0.0.1:18172/ "$tmp/secret"
SMOKE
}
check_protected(){
    tail -n +2 "$base/backups/initial/files.sha256" | sha256sum -c -
    for path in /; do
        curl -fsS --max-time 5 -H "Host: example.org" "http://127.0.0.1$path" -o /dev/null
    done
    for path in /evosmash/ /evosmash/studio.js; do
        curl --max-time 6 -fsS --connect-to example.org:443:127.0.0.1:443 "https://example.org$path" -o /dev/null
    done
    echo "Existing sites and HTTPS entry OK"
}
rollback(){
    test -d "$backup"
    systemctl stop evosmash.service || true
    if [ -s "$backup/previous" ]; then
        ln -sfn "$(cat "$backup/previous")" "$base/rollback-link"
        mv -Tf "$base/rollback-link" "$base/current"
    else
        systemctl disable evosmash.service || true
        if [ "$(readlink "$base/current")" = "$release" ]; then unlink "$base/current"; fi
    fi
    for f in "$site" "$unit" "$rates" "$snippet"; do
        if [ -f "$backup/$(basename "$f")" ]; then cp -a "$backup/$(basename "$f")" "$f"
        elif [ -f "$f" ] && [ "$f" != "$site" ]; then unlink "$f"; fi
    done
    nginx -t && systemctl reload nginx
    systemctl daemon-reload
    if [ -s "$backup/previous" ]; then systemctl start evosmash; fi
    echo "Rolled back; budget and credentials preserved."
}
promote(){
    validate_release
    if [ "$(readlink "$base/current" || true)" = "$release" ]; then check_protected; return; fi
    if [ ! -L "$base/current" ]; then
        sha256sum -c "$base/backups/initial/files.sha256"
        test ! -e "$unit" && test ! -e "$rates" && test ! -e "$snippet" || exit 1
        if ss -Hlnt 'sport = :18170' | grep -q .; then exit 1; fi
    fi
    test ! -e "$backup"
    install -d -m 0700 "$backup"
    for f in "$site" "$unit" "$rates" "$snippet"; do
        if [ -f "$f" ]; then cp -a "$f" "$backup/"; fi
    done
    readlink "$base/current" > "$backup/previous" || true
    trap 'trap - ERR; rollback; exit 1' ERR
    ln -sfn "$release" "$base/next-link"
    mv -Tf "$base/next-link" "$base/current"
    install -m 0644 deploy/evosmash.service "$unit"
    systemctl daemon-reload
    systemctl enable evosmash
    systemctl restart evosmash
    for _ in $(seq 1 55); do
        if curl --max-time 1 -sf http://127.0.0.1:18170/mode | grep -q '"company":true'; then break; fi
        sleep 1
    done
    curl --max-time 3 -fsS http://127.0.0.1:18170/mode | grep -q '"company":true'
    install -m 0644 deploy/evosmash-rates.conf "$rates"
    install -m 0644 deploy/evosmash-route.conf "$snippet"
    "$python" - "$site" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
anchor='    server_name example.org;'
line='    include /etc/nginx/evosmash-route.conf;'
assert s.count(anchor)==1
if line not in s:
    assert '/evosmash' not in s
    p.write_text(s.replace(anchor,anchor+'\n'+line))
PY
    nginx -t
    systemctl reload nginx
    systemctl is-active evosmash
    systemctl is-enabled evosmash
    # nginx -s reload returns before workers have taken over the new route.
    for _ in $(seq 1 12); do
        if curl --max-time 3 -fs --connect-to example.org:443:127.0.0.1:443 https://example.org/evosmash/mode | grep -q '"company":true'; then break; fi
        sleep 1
    done
    check_protected
    trap - ERR
    echo "EvoSmash available at https://example.org/evosmash/"
}
case "$1" in
    canary) canary ;;
    promote) promote ;;
    rollback) rollback ;;
    verify) check_protected ;;
    *) exit 2 ;;
esac
