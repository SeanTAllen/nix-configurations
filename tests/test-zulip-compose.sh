#!/usr/bin/env bash
set -euo pipefail
umask 077

compose=${1:?expected the docker-compose executable}
upstream=${2:?expected the upstream Compose file}
override=${3:?expected the pony-services override}
funnel=${4:?expected the pony-services Funnel overlay}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
project="pony-zulip-ci-$(cat /proc/sys/kernel/random/uuid)"
email=owner@example.com
password="dummy-$project"

for name in POSTGRES_PASSWORD MEMCACHED_PASSWORD RABBITMQ_PASSWORD REDIS_PASSWORD SECRET_KEY; do
  unset "ZULIP__${name}"
  printf 'ZULIP__%s=%s\n' "$name" "$(openssl rand -hex 32)"
done > "$work/fixture.env"
base=(--env-file "$work/fixture.env" -f "$upstream" -f "$override")
source_stack() {
  "$compose" -p "$project" "${base[@]}" -f "$funnel" -f "$work/source.yaml" "$@"
}
recovery() {
  "$compose" -p "$project-restore" "${base[@]}" -f "$work/recover.yaml" "$@"
}
"$compose" -p "$project" "${base[@]}" -f "$funnel" config --format json > "$work/deployment.json"
export ZULIP_FIXTURE_PROXY_IMAGE
ZULIP_FIXTURE_PROXY_IMAGE=$(jq -er '.services.zulip.image' "$work/deployment.json")

cat > "$work/source.yaml" <<'YAML'
services:
  zulip:
    ports: !override
      - target: 80
        host_ip: 127.0.0.1
    environment:
      SETTING_ZULIP_ADMINISTRATOR: owner@example.com
      SETTING_EMAIL_BACKEND: django.core.mail.backends.dummy.EmailBackend
      SETTING_ZULIP_SERVICES_URL: http://127.0.0.1:1
  funnel:
    image: ${ZULIP_FIXTURE_PROXY_IMAGE}
    entrypoint: [nginx]
    command: [-c, /fixture.conf, -e, stderr]
    healthcheck:
      disable: true
    configs:
      - source: fixture_proxy
        target: /fixture.conf
configs:
  fixture_proxy:
    content: |
      user root;
      master_process off;
      daemon off;
      events {}
      http {
        access_log off;
        server {
          listen 127.0.0.1:18080;
          location / {
            proxy_set_header Host $$http_host;
            proxy_set_header X-Forwarded-Proto https;
            proxy_set_header X-Forwarded-For $$remote_addr;
            proxy_pass http://127.0.0.1:80;
          }
        }
      }
volumes:
  funnel_state: !override {}
YAML
cat > "$work/recreate.yaml" <<'YAML'
services:
  zulip:
    labels:
      ci.zulip.recreated: "true"
YAML
cat > "$work/recover.yaml" <<'YAML'
services:
  zulip:
    ports: !reset []
    environment:
      SETTING_ZULIP_SERVICES_URL: http://127.0.0.1:1
networks:
  default:
    internal: true
YAML

jq -e '
  ([.services[].ports[]? | [.host_ip, .published, .target, .protocol]] ==
   [["127.0.0.1", "8080", 80, "tcp"]]) and
  (all(.services[]; .build == null and (.image | test("@sha256:[a-f0-9]{64}$")))) and
  (.volumes.funnel_state == {external: true, name: "pony-zulip-funnel_state"}) and
  (.services.funnel |
    .network_mode == "service:zulip" and
    .depends_on.zulip.condition == "service_healthy" and .depends_on.zulip.restart and
    .entrypoint == ["/usr/local/bin/tailscaled"] and
    .command == ["--tun=userspace-networking", "--statedir=/var/lib/tailscale"] and
    [.volumes[] | [.type, .source, .target]] == [["volume", "funnel_state", "/var/lib/tailscale"]] and
    .cap_drop == ["ALL"] and .cap_add == null and .devices == null and .privileged != true and
    (.security_opt | index("no-new-privileges:true") != null) and .secrets == null) and
  (.services.zulip.environment.TRUST_GATEWAY_IP == "True") and
  (.services.zulip.environment.SETTING_ZULIP_SERVICE_PUSH_NOTIFICATIONS == "True") and
  (.services.zulip.environment.SETTING_ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS == "False") and
  (.services.zulip.environment.SETTING_EXTERNAL_HOST == "zulip.elephant-moth.ts.net")
' "$work/deployment.json" >/dev/null
for fixture in source_stack recovery; do
  "$fixture" config --format json | jq -e --arg fixture "$fixture" '
    .name as $project |
    (.services.zulip.environment.SETTING_ZULIP_SERVICES_URL == "http://127.0.0.1:1") and
    all((.volumes + .networks) | to_entries[];
        .value.name == ($project + "_" + .key) and (.value.external != true)) and
    all(.services | to_entries[];
        .value.container_name == null and all(.value.volumes[]?; .type == "volume") and
        .value.network_mode == (if .key == "funnel" then "service:zulip" else null end)) and
    (if $fixture == "source_stack" then
       .services.funnel.entrypoint == ["nginx"] and .volumes.funnel_state != null
     else
       .services.funnel == null and .volumes.funnel_state == null and
       .networks.default.internal and all(.services[].ports[]?; false)
     end)
  ' >/dev/null
done
cleanup() {
  status=$?
  trap - EXIT
  set +e
  if (( status != 0 )); then
    source_stack ps -a >&2
    recovery ps -a >&2
  fi
  source_stack down --volumes || status=1
  recovery down --volumes || status=1
  rm -rf -- "$work"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

source_stack up -d --no-build --wait --wait-timeout 600
address=$(source_stack port zulip 80)
[[ "$address" == 127.0.0.1:* ]]
host=$(jq -r '.services.zulip.environment.SETTING_EXTERNAL_HOST' "$work/deployment.json")
request() {
  curl --noproxy '*' --fail-with-body --silent --show-error --max-time 60 \
    -H "Host: $host" -H 'X-Forwarded-Proto: https' -H 'X-Forwarded-For: 192.0.2.1' \
    "http://$address$1" "${@:2}"
}
manage=/home/zulip/deployments/current/manage.py
source_stack exec -T -u zulip zulip "$manage" shell -c '
from django.conf import settings
assert settings.ZULIP_SERVICE_PUSH_NOTIFICATIONS is True, settings.ZULIP_SERVICE_PUSH_NOTIFICATIONS
assert settings.ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS is False, settings.ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS
assert settings.ZULIP_SERVICES_URL == "http://127.0.0.1:1", settings.ZULIP_SERVICES_URL
'
source_stack exec -T -u zulip zulip "$manage" create_realm 'Recovery fixture' "$email" 'Fixture Owner' --password "$password"
enrollment=hosts/pony-services/zulip/enrollment
openssl rand -hex 16 > "$work/issuer"
for pass in 1 2; do
  source_stack exec -T -u zulip zulip "$manage" shell -c "$(< "$enrollment/bootstrap.py")" < "$work/issuer"
done
if openssl rand -hex 16 | source_stack exec -T -u zulip zulip "$manage" shell -c "$(< "$enrollment/bootstrap.py")"; then
  echo "Bootstrap accepted a different issuer credential" >&2
  exit 1
fi
python3 tests/check-zulip-enrollment.py "${address##*:}" "$work/issuer"

probe_proxy() {
  local path="/api/v1/server_settings?funnel=$1"
  source_stack exec -T zulip curl --silent --show-error --fail --noproxy '*' \
    --retry-connrefused --retry 3 --max-time 10 --interface 127.0.0.2 \
    -H "Host: $host" -H 'X-Forwarded-For: 192.0.2.123' "http://127.0.0.1:18080$path" |
    jq -e --arg url "https://$host" '.realm_url == $url and .realm_name == "Recovery fixture"' >/dev/null
  source_stack exec -T zulip cat /var/log/nginx/access.log |
    awk -v path="$path" '$1 == "127.0.0.2" && index($0, path) { found=1 } END { exit !found }'
}

probe_proxy before
source_stack exec -T funnel tee /var/lib/tailscale/fixture <<< "$project" >/dev/null
old_zulip=$(source_stack ps -q zulip)
old_funnel=$(source_stack ps -q funnel)
source_stack -f "$work/recreate.yaml" up -d --no-build --wait --wait-timeout 600
[[ $(source_stack ps -q zulip) != "$old_zulip" ]]
[[ $(source_stack ps -q funnel) != "$old_funnel" ]]
probe_proxy after
[[ $(source_stack exec -T funnel cat /var/lib/tailscale/fixture) == "$project" ]]
address=$(source_stack port zulip 80)
[[ "$address" == 127.0.0.1:* ]]
request /api/v1/server_settings |
  jq -e --arg url "https://$host" '.realm_url == $url and .realm_name == "Recovery fixture"' >/dev/null
key=$(request /api/v1/fetch_api_key --data-urlencode "username=$email" --data-urlencode "password=$password" | jq -er .api_key)
printf 'Fixture attachment %s\n' "$project" > "$work/attachment.txt"
upload=$(request /api/v1/user_uploads -u "$email:$key" -F "file=@$work/attachment.txt" | jq -er '.url | select(startswith("/user_uploads/"))')
message="Recovery fixture $project [attachment]($upload)"
id=$(request /api/v1/messages -u "$email:$key" --data-urlencode type=stream \
  --data-urlencode 'to="general"' --data-urlencode topic=recovery --data-urlencode "content=$message" | jq -er '.id | numbers')

age-keygen -o "$work/identity" 2>"$work/keygen.log"
source_stack exec -T zulip /sbin/entrypoint.sh app:backup
dump=$(source_stack exec -T zulip find /data/backups -maxdepth 1 -name 'backup-*.sql' -size +0c -printf '%f\n' | sort | tail -n 1)
[[ -n "$dump" ]]
source_stack exec -T zulip tar czf - -C /data . | age -r "$(age-keygen -y "$work/identity")" -o "$work/backup.age"
source_stack down --volumes

age -d -i "$work/identity" "$work/backup.age" |
  recovery run --rm --no-deps -T --entrypoint tar zulip xzf - -C /data
recovery run --rm -T zulip app:restore "$dump"
recovery up -d --no-build --wait --wait-timeout 600
digest=$(sha256sum "$work/attachment.txt")
recovery exec -T -u zulip -e "MESSAGE_ID=$id" -e "MESSAGE=$message" -e "UPLOAD=$upload" \
  -e "UPLOAD_SHA256=${digest%% *}" zulip "$manage" shell -c '
import hashlib, os
from zerver.lib.upload import attachment_source
from zerver.models import Attachment, Message
message = Message.objects.get(id=int(os.environ["MESSAGE_ID"]))
assert message.content == os.environ["MESSAGE"], message.id
attachment = Attachment.objects.get(messages=message, path_id=os.environ["UPLOAD"].removeprefix("/user_uploads/"))
with attachment_source(attachment.path_id).reader() as data:
    assert hashlib.sha256(data.read()).hexdigest() == os.environ["UPLOAD_SHA256"], attachment.path_id
'
