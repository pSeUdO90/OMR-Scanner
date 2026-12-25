#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $EUID == 0 ]] || { echo 'Run as root.'; exit 1; }
ref=${1:?Pass approved full commit}
[[ $ref =~ ^[0-9a-f]{40}$ ]] || exit 2
source=/home/gvadmin/apps/omr-staging
base=/home/gvadmin/omr-production
config=/etc/omr-production/production.env
git config --global --add safe.directory $source
[[ -z $(git -C $source status --porcelain) ]] || { echo 'Preserve source edits first.'; exit 1; }
git -C $source fetch origin main
git -C $source merge-base --is-ancestor $ref origin/main
git -C $source checkout --detach $ref
stamp=$(date -u +%Y%m%dT%H%M%SZ)
rollback=$base/backups/deploy-$stamp
install -d -m 700 $rollback
cp -a $config $rollback/production.env
cp -a $base/proxy/compose.yaml $rollback/compose.yaml
cp -a $source/hosting/production/compose.yaml $base/proxy/compose.yaml
sed -i s/^OMR_RELEASE_REF=.*/OMR_RELEASE_REF=$ref/ $config
python3 $source/hosting/production/provision-reset-key.py
compose=(docker compose --project-name omr-production --env-file $config -f $base/proxy/compose.yaml)
${compose[@]} config --quiet
${compose[@]} build app
bash $source/hosting/production/setup-renewal.sh
backup_ready=0
restore_old() {
    echo 'Restoring previous app and data.' >&2
    ${compose[@]} stop app || true
    if [[ $backup_ready == 1 ]]; then
        mv -- $base/data $base/data-failed-$stamp
        mv -- $rollback/data $base/data
    fi
    cp -a $rollback/production.env $config
    cp -a $rollback/compose.yaml $base/proxy/compose.yaml
    ${compose[@]} up -d --no-build --no-deps app
}
${compose[@]} stop app
trap 'restore_old; exit 1' ERR
python3 $source/hosting/production/backup.py $base/data $rollback/data
chown -R 10001:10001 $rollback/data
backup_ready=1
${compose[@]} up -d --no-build --no-deps app
ready=0
for attempt in $(seq 1 60); do
    if curl --fail --silent http://127.0.0.1:18001/api/ready >/dev/null; then ready=1; break; fi
    sleep 2
done
[[ $ready == 1 ]]
curl --fail --silent https://academic.jeeneetprep.in/api/ready
curl --fail --silent https://academic.jeeneetprep.in/api/branding/version
trap - ERR
echo DEPLOYMENT_READY commit=$ref backup=$rollback
systemctl is-active certbot.timer
${compose[@]} ps
