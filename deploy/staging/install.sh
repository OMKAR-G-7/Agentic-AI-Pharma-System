#!/usr/bin/env bash
set -euo pipefail
umask 022

root=/opt/pharmagent-v6-test/staging
user=pharmagent-v6
unit=pharmagent-v6-staging.service
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

if (( EUID != 0 )) || [[ $# != 2 ]]; then
    echo "Usage as root: $0 /opt/pharmagent-v6-test/tools/PYTHON /opt/pharmagent-v6-test/tools/UV" >&2
    exit 2
fi
python=$(realpath -e -- "$1")
uv=$(realpath -e -- "$2")
for executable in "$python" "$uv"; do
    if [[ $executable != /opt/pharmagent-v6-test/tools/* || ! -x $executable || ! -O $executable ]]; then
        echo 'Staging runtimes must be root-owned executables under /opt/pharmagent-v6-test/tools.' >&2
        exit 2
    fi
done

if ! getent passwd "$user" >/dev/null; then
    useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$user"
fi
install -d -m 0755 "$root" "$root/bin" "$root/dependencies"
install -d -m 0700 "$root/backups" "$root/automatic-attempts"
install -d -m 0711 "$root/releases"
install -d -m 0700 -o "$user" -g "$user" "$root/dependency-cache"
if [[ ! -d $root/source.git ]]; then
    git init --bare --quiet "$root/source.git"
    chmod 0700 "$root/source.git"
fi

install -m 0755 "$here/deploy.sh" "$here/start.sh" "$root/bin/"
install -m 0644 "$here/copy_state.py" "$here/auto_deploy.py" "$root/bin/"
ln -sfn -- "$python" "$root/bin/python3.14"
ln -sfn -- "$uv" "$root/bin/uv"

if [[ ! -e $root/staging.env ]]; then
    install -m 0600 /dev/null "$root/staging.env"
    (
        /usr/bin/python3 -c 'import secrets; print("SESSION_SECRET=" + secrets.token_urlsafe(48))'
        printf '%s\n' 'RAZORPAY_KEY_ID=rzp_test_offline' 'RAZORPAY_KEY_SECRET=offline-demo-placeholder'
    ) > "$root/staging.env"
fi
chmod 0600 "$root/staging.env"
install -m 0644 "$here/$unit" "/etc/systemd/system/$unit"
install -m 0644 "$here/pharmagent-v6-staging-deploy.service" \
    "$here/pharmagent-v6-staging-deploy.timer" /etc/systemd/system/
systemctl daemon-reload
echo 'Staging service installed. Deploy an explicit V6 revision to start it.'
