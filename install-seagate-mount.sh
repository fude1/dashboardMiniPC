#!/usr/bin/env bash
# Install persistent mount for the Seagate USB dock volume (survives reboot).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"

sudo mkdir -p /mnt/seagate
sudo cp "${ROOT}/mnt-seagate.mount" /etc/systemd/system/mnt-seagate.mount
sudo systemctl daemon-reload
sudo systemctl enable mnt-seagate.mount

if grep -qF '4f71cda5-17c5-47fc-9646-c79c64e1c331' /etc/fstab 2>/dev/null; then
  echo "Note: UUID already present in /etc/fstab — remove that line to avoid conflicts with mnt-seagate.mount."
fi

# Start only if not already mounted (avoid forced remount on a flaky USB dock).
if findmnt /mnt/seagate >/dev/null 2>&1; then
  echo "Already mounted:"
  findmnt /mnt/seagate
else
  sudo systemctl start mnt-seagate.mount || true
  findmnt /mnt/seagate || echo "Mount not active (power on the docking station, then: sudo systemctl start mnt-seagate.mount)."
fi

echo "Enabled at boot: $(systemctl is-enabled mnt-seagate.mount)"
