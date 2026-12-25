#!/usr/bin/env bash
# Run after the academic domain resolves publicly to the production VPS.
set -Eeuo pipefail
umask 077

domain=academic.jeeneetprep.in
server_ip=62.72.56.140
webroot=/var/www/letsencrypt
lineage="/etc/letsencrypt/live/$domain"
hook=/etc/letsencrypt/renewal-hooks/deploy/omr-academic-nginx

if [[ $EUID != 0 ]]; then
    echo 'Run this script from the VPS root terminal.' >&2
    exit 1
fi
systemctl is-active --quiet nginx
nginx -t
resolved=$(getent ahostsv4 "$domain" | awk '{print $1}' | sort -u) || resolved=''
if [[ $resolved != "$server_ip" ]]; then
    echo 'The academic domain must resolve to the VPS before setting up renewal.' >&2
    exit 1
fi
for file in fullchain.pem privkey.pem; do
    test -f "/etc/nginx/omr-tls/$file"
done

install -d -m 755 "$webroot/.well-known/acme-challenge"
probe=$(mktemp "$webroot/.well-known/acme-challenge/omr-renewal.XXXXXXXX")
trap 'rm -f -- "$probe"' EXIT
printf '%s\n' 'omr renewal preflight' > "$probe"
chmod 644 "$probe"
if [[ $(curl --noproxy '*' --fail --silent --show-error --max-time 15 \
    "http://$domain/.well-known/acme-challenge/${probe##*/}") != 'omr renewal preflight' ]]; then
    echo 'Nginx is not serving the certificate challenge webroot publicly.' >&2
    exit 1
fi

if ! dpkg-query -W -f='${db:Status-Status}' certbot 2>/dev/null | grep -Fxq installed; then
    apt-get update
    apt-get install -y certbot
fi

install -d -m 755 /etc/letsencrypt/renewal-hooks/deploy
hook_temp=$(mktemp /etc/letsencrypt/renewal-hooks/deploy/.omr-academic-nginx.XXXXXXXX)
trap 'rm -f -- "$probe" "$hook_temp"' EXIT
cat > "$hook_temp" <<'HOOK'
#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
domain=academic.jeeneetprep.in
lineage="/etc/letsencrypt/live/$domain"
tls=/etc/nginx/omr-tls
[[ ${RENEWED_LINEAGE:-} == "$lineage" ]] || exit 0

staging=$(mktemp -d "$tls/.renew.XXXXXXXX")
changed=0
cleanup() {
    local status=$?
    if (( status != 0 && changed )); then
        mv -f -- "$staging/old-fullchain.pem" "$tls/fullchain.pem"
        mv -f -- "$staging/old-privkey.pem" "$tls/privkey.pem"
        nginx -t && systemctl reload nginx || true
    fi
    rm -f -- "$staging"/{old-fullchain.pem,old-privkey.pem,fullchain.pem,privkey.pem}
    rmdir -- "$staging"
}
trap cleanup EXIT

install -m 644 "$tls/fullchain.pem" "$staging/old-fullchain.pem"
install -m 600 "$tls/privkey.pem" "$staging/old-privkey.pem"
install -m 644 "$lineage/fullchain.pem" "$staging/fullchain.pem"
install -m 600 "$lineage/privkey.pem" "$staging/privkey.pem"
openssl x509 -in "$staging/fullchain.pem" -noout -checkend 0 -checkhost "$domain" >/dev/null
changed=1
mv -f -- "$staging/fullchain.pem" "$tls/fullchain.pem"
mv -f -- "$staging/privkey.pem" "$tls/privkey.pem"
nginx -t
systemctl reload nginx
HOOK
bash -n "$hook_temp"
chmod 755 "$hook_temp"
mv -f -- "$hook_temp" "$hook"

/usr/bin/certbot certonly --webroot --webroot-path "$webroot" --cert-name "$domain" \
    --non-interactive --agree-tos --register-unsafely-without-email --keep-until-expiring -d "$domain"
# Also install the certificate if Certbot reused an existing, current lineage.
RENEWED_LINEAGE="$lineage" "$hook"
if ! grep -Eq '^authenticator[[:space:]]*=[[:space:]]*webroot[[:space:]]*$' \
    "/etc/letsencrypt/renewal/$domain.conf"; then
    echo 'The certificate lineage does not use webroot renewal.' >&2
    exit 1
fi
/usr/bin/certbot renew --cert-name "$domain" --dry-run --run-deploy-hooks
systemctl enable --now certbot.timer
systemctl is-active --quiet certbot.timer
curl --noproxy '*' --fail --silent --show-error --max-time 15 "https://$domain/api/ready"
printf '\nAutomatic certificate renewal verified for %s.\n' "$domain"
