#!/usr/bin/env bash
set -euo pipefail
umask 022

root=/opt/pharmagent-v6-test/staging
repository=https://github.com/OMKAR-G-7/Agentic-AI-Pharma-System.git
branch=refs/heads/v6-system-redesign
unit=pharmagent-v6-staging.service
user=pharmagent-v6
active=$root/active
rollback=0

if [[ ${1:-} == --rollback ]]; then
    rollback=1
    shift
fi
if (( EUID != 0 )) || [[ $# != 1 || ! ${1:-} =~ ^[a-f0-9]{40}$ ]]; then
    echo 'Usage as root: deploy.sh [--rollback] <40-character V6 commit SHA>' >&2
    exit 2
fi
revision=$1

exec 9> "$root/deploy.lock"
if ! flock -n 9; then
    echo 'Another staging deployment is running.' >&2
    exit 75
fi

GIT_TERMINAL_PROMPT=0 git --git-dir="$root/source.git" fetch --no-tags "$repository" "$branch"
tip=$(git --git-dir="$root/source.git" rev-parse FETCH_HEAD)
if (( rollback )); then
    git --git-dir="$root/source.git" merge-base --is-ancestor "$revision" "$tip"
elif [[ $revision != "$tip" ]]; then
    echo 'Deployment revision must match the current V6 development branch tip.' >&2
    exit 1
fi

old_version=
if [[ -d $active ]]; then
    old_attempt=$(<"$active/.attempt")
    if [[ ! $old_attempt =~ ^[a-f0-9]{40}\.[a-zA-Z0-9]{8}$ ]]; then
        echo 'The active staging directory lacks deployment metadata.' >&2
        exit 1
    fi
    old_version=${old_attempt%%.*}
fi

wait_for_health() {
    local expected=$1
    local tries
    for ((tries = 0; tries < 45; tries++)); do
        if curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:8766/health/ready 2>/dev/null |
            /usr/bin/python3 -c 'import json, sys; result = json.load(sys.stdin); sys.exit(result.get("status") != "ready" or result.get("version") != sys.argv[1])' "$expected" 2>/dev/null; then
            return 0
        fi
        sleep 2
    done
    return 1
}

if [[ $old_version == "$revision" ]] && systemctl is-active --quiet "$unit" && wait_for_health "$revision"; then
    printf '{"event":"staging_already_ready","release":"%s"}\n' "$revision"
    exit 0
fi

# Git source is data at this privilege level. The application and dependency
# installation run as the isolated service account.
candidate=$(mktemp -d "$root/releases/$revision.XXXXXXXX")
attempt=${candidate##*/}
chmod 0755 "$candidate"
if ! git --git-dir="$root/source.git" ls-tree -r "$revision" -- app scripts data/demo requirements.txt requirements-lock.txt |
    awk '$1 == "120000" || $1 == "160000" { invalid = 1 } END { exit invalid }'; then
    echo 'Deployment paths contain symbolic links or submodules.' >&2
    exit 1
fi
git --git-dir="$root/source.git" archive "$revision" app scripts data/demo requirements.txt requirements-lock.txt |
    tar --extract --no-same-owner --no-same-permissions -C "$candidate"
printf '%s\n' "$attempt" > "$candidate/.attempt"
printf 'PHARMAGENT_RELEASE=%s\n' "$revision" > "$candidate/release.env"

run_staging() {
    runuser -u "$user" -- env -i PATH=/usr/bin:/bin HOME=/nonexistent \
        UV_CACHE_DIR="$root/dependency-cache" PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 "$@"
}

dependency_key=$(
    cd "$candidate"
    {
        printf '%s\n' 'cpu-wheels-v1'
        sha256sum requirements.txt requirements-lock.txt "$(realpath -e "$root/bin/python3.14")"
        "$root/bin/uv" --version
    } | sha256sum | cut -d ' ' -f 1
)
dependency_link=$root/dependencies/$dependency_key
if [[ ! -d $dependency_link ]]; then
    torch_requirement=$(awk '/^torch==/ { print }' "$candidate/requirements-lock.txt")
    if [[ ! $torch_requirement =~ ^torch==[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        echo 'Staging requires a single pinned PyTorch version for CPU wheels.' >&2
        exit 1
    fi
    dependency_dir=$(mktemp -d "$root/dependencies/$dependency_key.XXXXXXXX")
    chmod 0755 "$dependency_dir"
    install -d -m 0755 -o "$user" -g "$user" "$dependency_dir/venv"
    run_staging "$root/bin/uv" venv --python "$root/bin/python3.14" "$dependency_dir/venv"
    run_staging "$root/bin/uv" pip install --only-binary :all: --link-mode copy \
        --default-index https://download.pytorch.org/whl/cpu \
        --python "$dependency_dir/venv/bin/python" "$torch_requirement"
    run_staging "$root/bin/uv" pip install --only-binary :all: --link-mode copy \
        --python "$dependency_dir/venv/bin/python" \
        -r "$candidate/requirements.txt" -c "$candidate/requirements-lock.txt"
    run_staging "$root/bin/uv" pip check --python "$dependency_dir/venv/bin/python"
    chown -hR root:root "$dependency_dir"
    ln -s "$dependency_dir/venv" "$dependency_link"
fi
ln -s "$dependency_link" "$candidate/.venv"

systemctl is-active --quiet "$unit" && was_running=1 || was_running=0
if (( was_running )) && [[ -z $old_version ]]; then
    echo 'An active staging service has no managed release directory.' >&2
    exit 1
fi

old_archive=
service_stopped=0
activated=0
recover() {
    local result=$?
    trap - EXIT
    if (( result == 0 )); then
        return
    fi
    set +e
    printf '{"event":"staging_deploy_failed","release":"%s"}\n' "$revision" >&2
    if (( activated )); then
        if ! systemctl stop "$unit" || ! mv -T -- "$active" "$candidate"; then
            echo 'Staging could not safely return to its previous directory.' >&2
            exit "$result"
        fi
    fi
    if [[ -n $old_archive && -d $old_archive ]] && ! mv -T -- "$old_archive" "$active"; then
        echo 'Staging could not restore its previous directory.' >&2
        exit "$result"
    fi
    if (( service_stopped && was_running )); then
        if systemctl start "$unit" && wait_for_health "$old_version"; then
            printf '{"event":"staging_rollback_ready","release":"%s"}\n' "$old_version"
        else
            echo 'The previous staging release could not pass readiness after rollback.' >&2
        fi
    fi
    exit "$result"
}
trap recover EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ -n $old_version ]]; then
    service_stopped=1
    systemctl stop "$unit"
    /usr/bin/python3 "$root/bin/copy_state.py" "$active/data" "$candidate/data" "$root/backups/$attempt"
    chown -hR "$user:$user" "$candidate/data"
    chmod 0700 "$candidate/data"
    old_archive=$root/releases/$old_attempt
    mv -T -- "$active" "$old_archive"
else
    chown -hR "$user:$user" "$candidate/data"
    chmod 0700 "$candidate/data"
    (
        cd "$candidate"
        umask 077
        run_staging ./.venv/bin/python -m scripts.setup_demo
    )
fi

mv -T -- "$candidate" "$active"
activated=1
systemctl reset-failed "$unit" 2>/dev/null || true
systemctl start "$unit"
if ! wait_for_health "$revision"; then
    echo 'Staging readiness check did not pass. Check the staging unit journal.' >&2
    exit 1
fi
systemctl enable "$unit"
printf '{"event":"staging_deploy_ready","release":"%s","deployment":"%s"}\n' "$revision" "$attempt"
