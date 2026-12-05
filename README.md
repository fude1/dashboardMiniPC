# aicodelinux status dashboard

Dashboard di stato del mini PC, raggiungibile in LAN.

- URL LAN: `http://192.168.0.191:8787`
- URL Tailscale: `http://100.92.141.111:8787`
- Host: `/` — risorse mini PC
- Casa: `/casa` — luci/presenza (API DashboardGardaTech `/api/home/lan`)
- Aggiornamento metriche: ogni 2s

Credenziali Casa: `.env` con `CASA_API_BASE` / `CASA_API_USER` / `CASA_API_PASSWORD`
(oppure le stesse variabili già in `/home/fulvio/tuya-scan/.env`).

## Avvio manuale

```bash
cd /home/fulvio/minipc-dashboard
.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8787
```

## Servizio systemd

```bash
sudo cp minipc-dashboard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now minipc-dashboard
```
