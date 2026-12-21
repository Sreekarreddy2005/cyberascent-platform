#!/bin/sh
# Run on the LAPTOP, from the platform repository. Sends one thing to the hosted server over SSH.
# Nothing secret is printed. Guide: docs/hosting-oracle-cloud.md
#
#   sh scripts/hosted/send_to_server.sh HOST KEYFILE code      the code (tracked + new, never ignored files)
#   sh scripts/hosted/send_to_server.sh HOST KEYFILE secrets   2FA key, Google key, research API keys
#   sh scripts/hosted/send_to_server.sh HOST KEYFILE data      a fresh database dump, for the first start only
#
# HOST is ubuntu@<server public IP>; KEYFILE is the SSH private key saved when the server was created.
# Optional for "secrets": GOOGLE_KEY=/path/to/new-key.json to send a server-only Google key instead of the laptop's.
set -eu
cd "$(dirname "$0")/../.."
[ $# -eq 3 ] || { sed -n '2,11p' "$0"; exit 1; }
HOST=$1; KEY=$2; WHAT=$3
SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new"
DEST=ca-platform

case "$WHAT" in
code)
  # .env, secrets/, data/, backups/, release/ are git-ignored, so they never travel
  COPYFILE_DISABLE=1 git ls-files -z --cached --others --exclude-standard \
    | COPYFILE_DISABLE=1 tar --null -T - -czf - \
    | $SSH "$HOST" "mkdir -p $DEST && tar --warning=no-unknown-keyword -xzf - -C $DEST"
  echo "code sent ($(git rev-parse --short HEAD)$(git diff --quiet HEAD -- . || echo ', with uncommitted changes'))"
  ;;
secrets)
  G=${GOOGLE_KEY:-secrets/google-service-account.json}
  for f in secrets/totp-keys.json "$G"; do [ -f "$f" ] || { echo "missing $f"; exit 1; }; done
  # owned by uid 1001, the user the app containers run as (Dockerfile); readable by nobody else
  $SSH "$HOST" "sudo install -d -m 700 -o 1001 -g 1001 $DEST/secrets"
  # 2FA key: the copied database's 2FA seeds are encrypted with it (rotated on the server afterwards)
  $SSH "$HOST" "sudo sh -c 'umask 077; cat > $DEST/secrets/totp-keys.json; chown 1001:1001 $DEST/secrets/totp-keys.json'" < secrets/totp-keys.json
  $SSH "$HOST" "sudo sh -c 'umask 077; cat > $DEST/secrets/google-service-account.json; chown 1001:1001 $DEST/secrets/google-service-account.json'" < "$G"
  # research keys: only these names, straight from .env into a private file on the server
  grep -E '^(CA_BING_WEBMASTER_API_KEY|CA_PAGESPEED_API_KEY|CA_STACKEXCHANGE_KEY|CA_BLS_API_KEY|CA_USAJOBS_API_KEY|CA_ONET_API_KEY|CA_RESEARCH_CONTACT_EMAIL)=.' .env \
    | $SSH "$HOST" "umask 077; cat > $DEST/.env.keys"
  $SSH "$HOST" "chmod 600 $DEST/.env.keys"
  echo "secrets sent: 2FA key, Google key, $(grep -cE '^(CA_BING_WEBMASTER_API_KEY|CA_PAGESPEED_API_KEY|CA_STACKEXCHANGE_KEY|CA_BLS_API_KEY|CA_USAJOBS_API_KEY|CA_ONET_API_KEY|CA_RESEARCH_CONTACT_EMAIL)=.' .env) API key line(s)"
  ;;
data)
  sh scripts/backup_platform.sh
  f=$(ls -1t backups/ca_platform-*.dump | head -1)
  $SSH "$HOST" "umask 077; mkdir -p $DEST/backups"
  $SSH "$HOST" "umask 077; cat > $DEST/$f" < "$f"
  $SSH "$HOST" "umask 077; cat > $DEST/$f.sha256" < "$f.sha256"
  echo "sent $f"
  ;;
*) echo "unknown: $WHAT (code | secrets | data)"; exit 1 ;;
esac
