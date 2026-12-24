#!/usr/bin/env bash
# Start the image once and check that it behaves like a deployable Filmarr container.
#
#   scripts/smoke-test.sh <image> [container-name]
#
# Safe on a shared Docker host: publishes no host ports and removes exactly the one container
# (and its anonymous volume) that it created, also when a check fails.
set -euo pipefail

image="${1:?usage: smoke-test.sh <image> [container-name]}"
name="${2:-filmarr-smoke-$$}"
puid=4242
pgid=4343

cleanup() {
    docker rm --force --volumes "${name}" >/dev/null 2>&1 || true
}
trap cleanup EXIT

fail() {
    echo "FAILED: $*" >&2
    echo "--- container log ---" >&2
    docker logs "${name}" >&2 || true
    exit 1
}

# The log of the container, read to its end. Search it in a variable (grep <<<"${log}"), never
# in a pipe from `docker logs`: a reader that stops early (grep -q, head) ends `docker logs`
# with SIGPIPE, and with pipefail the check then fails by chance.
container_log() {
    docker logs "${name}" 2>&1
}

# With the same few rights as in docker/compose.example.yaml.
docker run --detach --name "${name}" --env "PUID=${puid}" --env "PGID=${pgid}" \
    --security-opt no-new-privileges:true --cap-drop ALL \
    --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add SETGID --cap-add SETUID \
    --read-only --tmpfs /tmp --pids-limit 512 "${image}" >/dev/null

echo "Waiting for the container to become healthy ..."
status="starting"
for _ in $(seq 1 60); do
    status="$(docker inspect --format '{{.State.Health.Status}}' "${name}")"
    [ "${status}" = "healthy" ] && break
    [ "$(docker inspect --format '{{.State.Running}}' "${name}")" = "true" ] || fail "container exited"
    sleep 1
done
[ "${status}" = "healthy" ] || fail "container did not become healthy (status: ${status})"

ids="$(docker exec "${name}" awk '/^Uid:/ {uid=$2} /^Gid:/ {gid=$2} END {print uid ":" gid}' /proc/1/status)"
[ "${ids}" = "${puid}:${pgid}" ] || fail "application runs as ${ids}, expected ${puid}:${pgid}"
echo "Application runs as ${ids} (not root)"

owner="$(docker exec "${name}" stat -c '%u:%g' /config/filmarr.db)"
[ "${owner}" = "${puid}:${pgid}" ] || fail "the database belongs to ${owner}, expected ${puid}:${pgid}"
echo "The database in /config belongs to ${owner}"

key="$(docker exec "${name}" stat -c '%u:%g %a' /config/secret.key)"
[ "${key}" = "${puid}:${pgid} 600" ] || fail "the key file is ${key}, expected ${puid}:${pgid} 600"
echo "The key file in /config is readable for Filmarr only"

docker exec --interactive "${name}" python - <<'PY' || fail "API or web UI check failed"
import json
import urllib.error
import urllib.request

base = "http://127.0.0.1:8586"

health = json.load(urllib.request.urlopen(f"{base}/healthz", timeout=5))
assert health == {"status": "ok"}, health
print("Health endpoint answers:", health)

for path in ("/", "/login", "/settings/general"):
    page = urllib.request.urlopen(f"{base}{path}", timeout=5)
    assert page.status == 200 and "text/html" in page.headers["content-type"], f"no page at {path}"
    assert page.headers["x-frame-options"] == "DENY", f"security headers are missing at {path}"
print("Web UI is served, also without login")

for path in ("/api/v1/system/status", "/api/v1/settings", "/api/v1/does-not-exist", "/metrics"):
    try:
        urllib.request.urlopen(f"{base}{path}", timeout=5)
    except urllib.error.HTTPError as exc:
        assert exc.code == 401, f"{path} answered {exc.code} without login, expected 401"
        assert "application/json" in exc.headers["content-type"], "API errors must be JSON"
    else:
        raise AssertionError(f"{path} answers without login")
print("API and metrics refuse requests without login")

auth = json.load(urllib.request.urlopen(f"{base}/api/v1/auth/status", timeout=5))
assert auth["setup_required"] and not auth["authenticated"], auth
print("Login status:", auth)
PY

log="$(container_log)"
code="$(sed -En 's/.*setup code: ([A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}).*/\1/p' <<<"${log}")"
[ -n "${code}" ] || fail "the setup code for the first login is not in the log"
[ "$(wc -l <<<"${code}")" = "1" ] || fail "more than one setup code in the log"
echo "Setup code is in the log"

starts="$(grep -c 'Starting Filmarr' <<<"${log}" || true)"
[ "${starts}" = "1" ] || fail "expected one start in the log, found ${starts}"

# First login, a backup and the restart from the web UI: the process replaces itself, the
# container keeps running and the login stays valid.
docker exec --interactive --env "SETUP_CODE=${code}" "${name}" python - <<'PY' \
    || fail "first login, backup or restart from the web UI failed"
import http.client
import http.cookiejar
import json
import os
import time
import urllib.error
import urllib.request

base = "http://127.0.0.1:8586"
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def post(path, body=None, headers=None):
    request = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode() if body is not None else b"",
        method="POST",
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    return opener.open(request, timeout=30)


post(
    "/api/v1/auth/setup",
    {"setup_code": os.environ["SETUP_CODE"], "username": "smoke", "password": "smoke-test-1234"},
)
csrf = {"X-CSRF-Token": next(cookie.value for cookie in jar if cookie.name == "filmarr_csrf")}
status = json.load(opener.open(base + "/api/v1/system/status", timeout=5))
assert status["can_restart"], status
print("First login works, Filmarr", status["version"], "with database revision", status["db_revision"])

try:
    post("/api/v1/system/backups")
except urllib.error.HTTPError as exc:
    assert exc.code == 403, f"a change without the CSRF header answered {exc.code}"
else:
    raise AssertionError("a change without the CSRF header was accepted")
backup = json.load(post("/api/v1/system/backups", headers=csrf))
assert backup["has_key"] and backup["size"] > 0, backup
print("Backup from the web UI:", backup["name"])

started_at = status["started_at"]
assert post("/api/v1/system/restart", headers=csrf).status == 202

# Back means: a new process answers, with the same login. Until then the old one may still
# answer for a moment, or nothing does.
deadline = time.time() + 90
while True:
    try:
        status = json.load(opener.open(base + "/api/v1/system/status", timeout=5))
    except urllib.error.HTTPError as exc:
        if exc.code < 500:
            raise AssertionError(f"after the restart the login answers {exc.code}") from None
    except (OSError, http.client.HTTPException):
        pass
    else:
        if status["started_at"] != started_at:
            break
    if time.time() > deadline:
        raise AssertionError("Filmarr is not back after the restart")
    time.sleep(0.5)
print("Back after the restart, logged in still, up for", status["uptime_seconds"], "s")
PY
starts="$(grep -c 'Starting Filmarr' <<<"$(container_log)" || true)"
[ "${starts}" = "2" ] || fail "expected two starts in the log after the restart, found ${starts}"
[ "$(docker inspect --format '{{.State.Running}}' "${name}")" = "true" ] || fail "container exited"
ids="$(docker exec "${name}" awk '/^Uid:/ {uid=$2} /^Gid:/ {gid=$2} END {print uid ":" gid}' /proc/1/status)"
[ "${ids}" = "${puid}:${pgid}" ] || fail "after the restart the application runs as ${ids}"
echo "Restart from the web UI works, still as ${ids}"

# The command line runs as root here (docker exec). What it writes must still belong to
# Filmarr, or the daily backup could not prune it.
docker exec "${name}" filmarr backup >/dev/null || fail "filmarr backup failed"
backups="$(docker exec "${name}" filmarr backups | wc -l)"
[ "${backups}" = "2" ] || fail "expected two backups in the list, found ${backups}"
foreign="$(docker exec "${name}" find /config ! -user "${puid}" -o ! -group "${pgid}")"
[ -z "${foreign}" ] || fail "files in /config do not belong to ${puid}:${pgid}: ${foreign}"
echo "Backups from the command line belong to Filmarr"

docker stop --time 15 "${name}" >/dev/null
exit_code="$(docker inspect --format '{{.State.ExitCode}}' "${name}")"
[ "${exit_code}" = "0" ] || fail "container did not shut down cleanly (exit code ${exit_code})"
echo "Clean shutdown"
echo "Smoke test passed"
