# Changelog

## [1.1.0] — 2026-04-18

### Version

- Application version set to **1.1.0** (`APP_VERSION`, `frontend/package.json`, Help/About).

### VM Monitoring

- **Customer** panel: VM Monitoring menu and route removed.
- **Admin** panel: VM Monitoring retained with a **paged** authorized-VM list (search/query), **admin-only** monitoring APIs (`get_current_admin`), and **batch** metrics requests to reduce N×HTTP load.

### Admin Dashboard

- Top stat cards row order: **vCenters** → **Total ESXi Hosts** → **Total VM** → **Powered On VMs** → **Powered Off VMs** (`frontend/src/pages/admin/Dashboard.tsx`).

### VM Performance (Grafana)

- VMware Grafana iframe URLs no longer force template variables `var-dc/host/vm/ds=$__all__`; lighter default load when opening the dashboard.

### Vulnerability scanning (removed)

- DevTools **Vulnerability Scanning** tab, related backend routes, Celery `run_vulnerability_scan` task and Beat entries, **`owasp-zap`** Docker service (and related env/setup scripts), and scanning adapters (OWASP ZAP, Nuclei, Trivy, SQLMap) removed.
- Database: **`vulnerability_scans`** table dropped via Alembic migration (`20260418_drop_vuln`).

### Documentation

- `.cursorrules` updated for v1.1 behavior.

### Release

- After merge: create tag **`v1.1.0`** and publish a GitHub Release using this changelog as the description.
