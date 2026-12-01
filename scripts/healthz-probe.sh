#!/usr/bin/env bash
# Scheduled health probe for the deployed BYOC service.
#
#   scripts/healthz-probe.sh              run the check once (what launchd runs)
#   scripts/healthz-probe.sh --install    install the LaunchAgent (every 30 min)
#   scripts/healthz-probe.sh --uninstall  remove it
#   scripts/healthz-probe.sh --status     is it loaded, and what did it last say
#   scripts/healthz-probe.sh --log        tail the log
#
# WHY THIS EXISTS
# The service verified green on 2026-11-19 and was found dead on 2026-12-01:
# every request had been answering 503 for an unknown part of those 11 days.
# Nothing reported it. The platform's own control plane said "DEPLOYED" and
# "Install complete" the entire time, so `byoc-deploy list` was not merely
# unhelpful, it was actively reassuring. Only an authenticated request to the
# running service tells the truth.
#
# WHAT IT CHECKS
# `byoc-deploy verify`, which authenticates via POST /_open/auth and then
# asserts: the app root serves 200, every asset it references loads, the live
# release equals this repo's version-source, and the pod can reach its database.
#
# An UNAUTHENTICATED probe would be worthless here: the gateway answers 401 to
# every path, including paths that do not exist, so a 401 cannot distinguish a
# healthy service from a missing one. Do not "simplify" this to a bare curl.
#
# --expect-version is the point of the exercise. Without it the version line is
# reported but not judged ("[ -- ] live version"), so a service happily serving
# a months-old build passes. With it, that is a [FAIL].
#
# LOGS LIVE OUTSIDE THE REPO, DELIBERATELY. verify prints the cluster URL, and
# this repository is public. Nothing this writes may land in the working tree.
#
# KNOWN LIMIT: nothing watches the watcher. If this agent is unloaded, or the
# machine is off for a week, silence is indistinguishable from health — the same
# shape as the failure this exists to catch, one level up. `--status` is the
# manual check; treat a long run of no notifications as unproven, not as good.

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="com.arangodb.aga.healthz"
PLIST="${HOME}/Library/LaunchAgents/${LABEL}.plist"
LOG_DIR="${HOME}/Library/Logs"
LOG="${LOG_DIR}/aga-healthz.log"
STATE="${LOG_DIR}/aga-healthz.state"
INTERVAL_SECONDS=1800          # 30 minutes
RENOTIFY_SECONDS=3600          # while still failing, re-alert at most hourly
MAX_LOG_BYTES=$((1024 * 1024))

# launchd hands a job a minimal PATH, so uvx (installed by Homebrew) is not
# found unless we say where to look. A monitor that dies on PATH is worse than
# no monitor: it is a monitor that reports nothing and looks installed.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"

mkdir -p "${LOG_DIR}"

log() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "${LOG}"; }

notify() {   # notify <title> <message>
    /usr/bin/osascript -e "display notification \"${2//\"/}\" with title \"${1//\"/}\"" \
        >/dev/null 2>&1 || true
}

rotate_log() {
    [ -f "${LOG}" ] || return 0
    local size
    size=$(wc -c < "${LOG}" 2>/dev/null | tr -d ' ') || return 0
    [ "${size:-0}" -gt "${MAX_LOG_BYTES}" ] && mv -f "${LOG}" "${LOG}.1"
    return 0
}

# The release this repo says is current — the single source of truth (NFR-20).
# Read from the same file arango-byoc.toml's version-source names, so the probe
# cannot drift from what a deploy would publish.
read_release() {
    sed -n 's/^__version__ = "\(.*\)"/\1/p' "${REPO_ROOT}/graph_analytics_ai/__init__.py" | head -1
}

# Is the cluster reachable at all? Distinguishes "our service is down" from
# "this laptop is on a train". No credentials needed and none read: any HTTP
# response at all, including 401, proves the far end answered.
cluster_reachable() {
    local endpoint
    endpoint=$(sed -n 's/^ARANGO_ENDPOINT=//p' "${REPO_ROOT}/.env" 2>/dev/null \
               | head -1 | tr -d '"'"'"' \r')
    [ -n "${endpoint}" ] || return 0        # cannot tell; assume reachable
    curl -s -o /dev/null --max-time 15 "${endpoint%/}/_api/version" 2>/dev/null
}

run_check() {
    rotate_log
    local release output status prev last_notify now
    release="$(read_release)"

    if [ -z "${release}" ]; then
        log "ERROR could not read __version__ — probe cannot assert a release"
        notify "AGA health probe broken" "Could not read __version__ from the repo."
        return 2
    fi

    if ! cluster_reachable; then
        # Not a service failure. Say so and change no state, so that coming back
        # online does not fire a spurious "recovered".
        log "SKIP  cluster unreachable from this machine (offline?) — no verdict"
        return 0
    fi

    output="$("${REPO_ROOT}/scripts/byoc-deploy" verify \
                --wait-timeout 45 --poll-interval 15 \
                --expect-version "${release}" 2>&1)"
    status=$?

    prev="unknown"; last_notify=0
    if [ -f "${STATE}" ]; then
        prev=$(sed -n '1p' "${STATE}")
        last_notify=$(sed -n '2p' "${STATE}")
    fi
    [ -n "${last_notify}" ] || last_notify=0
    now=$(date +%s)

    if [ ${status} -eq 0 ]; then
        log "OK    ${release} serving"
        if [ "${prev}" = "fail" ]; then
            notify "AGA recovered" "Service is serving ${release} again."
            log "NOTE  recovered (was failing)"
        fi
        printf 'ok\n%s\n' "${now}" > "${STATE}"
        return 0
    fi

    # SAY WHAT ACTUALLY FAILED. Every failure once raised "AGA is DOWN", which is
    # untrue whenever the service is up and merely serving an older build — and
    # that is the common case, reached by bumping __version__ without deploying.
    # An alert that overstates is an alert people stop reading, and a monitor
    # that reports an outage which is not happening has the same defect as the
    # control plane this exists to distrust (NFR-19: a reported outcome is true).
    local title msg live
    if printf '%s\n' "${output}" | grep -q 'never returned 200 within'; then
        title="AGA is DOWN"
        msg="No response from the service."
        log "FAIL  exit ${status} — no response"
    elif printf '%s\n' "${output}" | grep -q '\[FAIL\] live version'; then
        live=$(printf '%s\n' "${output}" \
               | sed -n 's/.*\[FAIL\] live version *\([^ ,]*\).*/\1/p' | head -1)
        title="AGA build mismatch"
        msg="Service is UP, serving ${live:-unknown}; this repo expects ${release}."
        log "FAIL  exit ${status} — build mismatch (live ${live:-unknown}, expected ${release})"
    else
        # Includes a missing or unreadable .env, where verify fails for want of
        # credentials and the service itself may be perfectly healthy. Claim
        # nothing about up or down.
        title="AGA health check failed"
        msg="Could not determine service health. See ~/Library/Logs/aga-healthz.log"
        log "FAIL  exit ${status} — check failed, cause unclassified"
    fi
    printf '%s\n' "${output}" | sed 's/^/      /' >> "${LOG}"

    # Alert on the transition, then at most hourly, so a long outage does not
    # bury every other notification on the machine.
    if [ "${prev}" != "fail" ]; then
        notify "${title}" "${msg}"
        printf 'fail\n%s\n' "${now}" > "${STATE}"
    elif [ $((now - last_notify)) -ge ${RENOTIFY_SECONDS} ]; then
        notify "${title} (still)" "${msg}"
        printf 'fail\n%s\n' "${now}" > "${STATE}"
    else
        printf 'fail\n%s\n' "${last_notify}" > "${STATE}"
    fi
    return 1
}

install_agent() {
    mkdir -p "${HOME}/Library/LaunchAgents"
    cat > "${PLIST}" <<PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>${LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>${REPO_ROOT}/scripts/healthz-probe.sh</string>
    </array>
    <key>StartInterval</key><integer>${INTERVAL_SECONDS}</integer>
    <key>RunAtLoad</key><true/>
    <key>StandardOutPath</key><string>${LOG_DIR}/aga-healthz.launchd.log</string>
    <key>StandardErrorPath</key><string>${LOG_DIR}/aga-healthz.launchd.log</string>
</dict>
</plist>
PLIST_EOF
    launchctl unload "${PLIST}" 2>/dev/null || true
    launchctl load "${PLIST}" || { echo "error: launchctl load failed" >&2; return 1; }
    echo "installed ${LABEL} — every $((INTERVAL_SECONDS / 60)) min"
    echo "  probe  ${REPO_ROOT}/scripts/healthz-probe.sh"
    echo "  log    ${LOG}"
}

uninstall_agent() {
    launchctl unload "${PLIST}" 2>/dev/null || true
    rm -f "${PLIST}"
    echo "removed ${LABEL}"
}

show_status() {
    if launchctl list | grep -q "${LABEL}"; then
        echo "loaded: $(launchctl list | grep "${LABEL}")"
        echo "        (columns: PID Status Label — Status 0 means the last run exited clean)"
    else
        echo "not loaded — run: scripts/healthz-probe.sh --install"
    fi
    [ -f "${STATE}" ] && echo "last verdict: $(sed -n '1p' "${STATE}")"
    [ -f "${LOG}" ] && { echo "--- last 15 log lines ---"; tail -15 "${LOG}"; }
    return 0
}

case "${1:-}" in
    --install)   install_agent ;;
    --uninstall) uninstall_agent ;;
    --status)    show_status ;;
    --log)       tail -40 "${LOG}" 2>/dev/null || echo "no log yet" ;;
    "")          run_check ;;
    *)           echo "usage: $0 [--install|--uninstall|--status|--log]" >&2; exit 2 ;;
esac
