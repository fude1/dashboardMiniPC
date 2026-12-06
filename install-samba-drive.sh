#!/usr/bin/env bash
# Install Samba share [Drive] for Windows access over LAN/Tailscale.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
CONF_SRC="${ROOT}/samba/smb-drive.conf"
CONF_DST="/etc/samba/smb-drive.conf"
INCLUDE_LINE='include = /etc/samba/smb-drive.conf'

if ! command -v smbd >/dev/null 2>&1; then
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y samba
fi

sudo mkdir -p /mnt/seagate
sudo cp "${CONF_SRC}" "${CONF_DST}"

if ! grep -qF "${INCLUDE_LINE}" /etc/samba/smb.conf; then
  printf '\n# minipc-dashboard Drive share\n%s\n' "${INCLUDE_LINE}" | sudo tee -a /etc/samba/smb.conf >/dev/null
fi

# Harden globals for SMB2/3 (Windows 10/11)
sudo sed -i 's/^\(\s*\)server min protocol\s*=.*/\1server min protocol = SMB2/' /etc/samba/smb.conf || true
if ! grep -qiE '^\s*server min protocol' /etc/samba/smb.conf; then
  sudo sed -i '/^\[global\]/a\   server min protocol = SMB2' /etc/samba/smb.conf
fi
if ! grep -qiE '^\s*map to guest' /etc/samba/smb.conf; then
  sudo sed -i '/^\[global\]/a\   map to guest = Bad User' /etc/samba/smb.conf
fi

# Start Samba after the Seagate volume is mounted.
sudo mkdir -p /etc/systemd/system/smbd.service.d
sudo cp "${ROOT}/samba/smbd-seagate.conf" /etc/systemd/system/smbd.service.d/seagate.conf
sudo systemctl daemon-reload

sudo testparm -s >/dev/null
sudo systemctl enable --now smbd nmbd
sudo systemctl restart smbd nmbd

echo "Share ready:"
echo "  \\\\$(hostname -I | awk '{print $1}')\\Drive"
echo "  \\\\100.92.141.111\\Drive   (Tailscale)"
echo "Guest read-only (LAN 192.168.0.0/24 + Tailscale 100.64/10)."
testparm -s 2>/dev/null | sed -n '/\[Drive\]/,/^\[/p' | head -20
