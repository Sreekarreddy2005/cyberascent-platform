#!/bin/sh
# Run ONCE on the new SERVER (Ubuntu 24.04, Oracle Cloud), as the default "ubuntu" user, after the code was sent:
#
#   sh ~/ca-platform/scripts/hosted/server_setup.sh <server public IP>
#
# 1. Opens ports 80 and 443 in the server's own firewall (Oracle's Ubuntu image blocks everything except SSH).
# 2. Installs Docker Engine + the Compose plugin from Docker's apt repository; starts on boot.
# 3. Creates .env from deploy/hosted.env.example with NEW random database passwords and the API keys sent from the
#    laptop (.env.keys); portal address <ip-with-dashes>.sslip.io until a real name exists. Nothing is printed.
# 4. Nightly database backup at 02:30 UTC (14 kept) and a weekly clean-up of old Docker images.
# Safe to run again: each step checks whether it is already done.
set -eu
[ $# -eq 1 ] || { sed -n '2,12p' "$0"; exit 1; }
IP=$1
cd "$(dirname "$0")/../.."
APP=$(pwd)

echo "== firewall: allow 80 and 443"
for p in 80 443; do
  if ! sudo iptables -C INPUT -p tcp --dport $p -m state --state NEW -j ACCEPT 2>/dev/null; then
    n=$(sudo iptables -L INPUT --line-numbers -n | awk '$2=="REJECT"{print $1; exit}')
    sudo iptables -I INPUT "${n:-1}" -p tcp --dport $p -m state --state NEW -j ACCEPT
  fi
done
sudo iptables -C INPUT -p udp --dport 443 -j ACCEPT 2>/dev/null || {
  n=$(sudo iptables -L INPUT --line-numbers -n | awk '$2=="REJECT"{print $1; exit}')
  sudo iptables -I INPUT "${n:-1}" -p udp --dport 443 -j ACCEPT; }
# saved BEFORE Docker is installed, so Docker's own rules are never written into the saved file
command -v docker >/dev/null || sudo netfilter-persistent save

echo "== Docker"
if ! command -v docker >/dev/null; then
  sudo apt-get update -q
  sudo apt-get install -y -q ca-certificates curl
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
  sudo apt-get update -q
  sudo apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
sudo systemctl enable --now docker >/dev/null
id -nG | grep -qw docker || sudo usermod -aG docker "$USER"

echo "== .env"
umask 077
if [ ! -f .env ]; then
  cp deploy/hosted.env.example .env
  owner=$(openssl rand -hex 24); app=$(openssl rand -hex 24)
  sed -i "s/^CA_OWNER_DB_PASSWORD=.*/CA_OWNER_DB_PASSWORD=$owner/; s/^CA_APP_DB_PASSWORD=.*/CA_APP_DB_PASSWORD=$app/" .env
  unset owner app
  sed -i "s/^CA_PORTAL_DOMAIN=.*/CA_PORTAL_DOMAIN=$(echo "$IP" | tr . -).sslip.io/" .env
fi
if [ -f .env.keys ]; then
  while IFS= read -r line; do
    name=${line%%=*}
    grep -q "^$name=" .env && sed -i "/^$name=/d" .env
    printf '%s\n' "$line" >> .env
  done < .env.keys
  rm -f .env.keys
fi
chmod 600 .env
mkdir -p backups data/media secrets
# the app containers run as uid 1001 (Dockerfile): they must own what they read (secrets/) and write (data/)
sudo chown -R 1001:1001 secrets data
sudo chmod 700 secrets; sudo find secrets -type f -exec chmod 600 {} +

echo "== scheduled jobs"
tmp=$(mktemp)
crontab -l 2>/dev/null | grep -v 'ca-platform-hosted' > "$tmp" || true
cat >> "$tmp" <<EOF
30 2 * * * cd $APP && sh scripts/backup_platform.sh >> backups/backup.log 2>&1 # ca-platform-hosted
15 4 * * 0 docker image prune -f >/dev/null 2>&1 # ca-platform-hosted
EOF
crontab "$tmp"; rm -f "$tmp"

echo
echo "Done. Portal address: https://$(grep '^CA_PORTAL_DOMAIN=' .env | cut -d= -f2)"
echo "Log out and back in once (docker group), then continue with step 7 of docs/hosting-oracle-cloud.md."
