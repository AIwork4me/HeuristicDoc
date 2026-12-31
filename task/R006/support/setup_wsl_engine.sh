#!/usr/bin/env bash
# Only inside a dedicated Ubuntu 22.04 WSL2 environment. No removal or reconfiguration of existing engines.
set -euo pipefail
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 22.04 && "$(dpkg --print-architecture)" == amd64 ]] || {
  echo "Use a dedicated Ubuntu 22.04 amd64 WSL2 distro." >&2
  exit 1
}
grep -qi 'microsoft.*WSL2' /proc/sys/kernel/osrelease || { echo 'WSL2 required.' >&2; exit 1; }
if command -v docker >/dev/null 2>&1; then
  echo 'Existing Docker CLI. Inspect service/context and reuse a local engine.'
  docker version
  exit 0
fi
if [[ "$#" -ne 1 || "$1" != "--install-in-dedicated-distro" ]]; then
  echo 'Inspect-only mode. No installation requested.'
  exit 2
fi
for package in docker.io docker-compose docker-compose-v2 docker-doc docker-buildx podman-docker containerd runc; do
  if dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null | grep -qx installed; then
    echo "Resolve the existing $package without removing user components." >&2
    exit 1
  fi
done
key=/etc/apt/keyrings/docker.asc
src=/etc/apt/sources.list.d/docker.sources
[[ ! -e "$key" && ! -e "$src" && ! -e /etc/apt/sources.list.d/docker.list ]] || {
  echo 'Existing Docker APT configuration. Inspect before continuing.' >&2
  exit 1
}
sudo apt-get update
sudo apt-get install -y --no-remove ca-certificates curl
scratch="$(mktemp -d)"
trap 'rm -f "$scratch/docker.asc" "$scratch/docker.sources"; rmdir "$scratch"' EXIT
curl --proto '=https' -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$scratch/docker.asc"
grep -q 'BEGIN PGP PUBLIC KEY BLOCK' "$scratch/docker.asc"
printf '%s\n' 'Types: deb' 'URIs: https://download.docker.com/linux/ubuntu' \
  'Suites: jammy' 'Components: stable' 'Architectures: amd64' \
  "Signed-By: $key" > "$scratch/docker.sources"
sudo install -d -m 0755 /etc/apt/keyrings
sudo install -m 0644 "$scratch/docker.asc" "$key"
sudo install -m 0644 "$scratch/docker.sources" "$src"
sudo apt-get update
sudo apt-get install --no-remove -y docker-ce docker-ce-cli containerd.io
if [[ "$(ps -p 1 -o comm=)" == systemd ]]; then
  sudo systemctl start docker
else
  sudo service docker start
fi
sudo docker version
echo "Engine installed. Verify unprivileged access separately before S0. No Docker group changes made."
