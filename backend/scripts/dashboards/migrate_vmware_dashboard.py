#!/usr/bin/env python3
"""One-off migration: production-harden VMware Grafana dashboard JSON."""
from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

DS_STR = "${DS_PROMETHEUS}"

# Scope by dc/host only — never vm_name=~"$vm" (avoids unbounded VM series).
SCOPE = '{dc_name=~"$dc", host_name=~"$host"}'


def ts_panel(
    uid: int,
    title: str,
    expr: str,
    unit: str,
    legend: str = "{{vm_name}}",
    thresholds: Optional[List] = None,
    grid: tuple = (0, 0, 12, 8),
    y_min: Optional[str] = "0",
) -> dict:
    x, y, w, h = grid
    if thresholds is None:
        thresholds = [{"color": "green", "value": None}]
    defaults = {
        "color": {"mode": "palette-classic"},
        "custom": {
            "axisBorderShow": False,
            "drawStyle": "line",
            "fillOpacity": 10,
            "lineInterpolation": "smooth",
            "lineWidth": 1,
            "showPoints": "never",
            "spanNulls": False,
        },
        "decimals": 2,
        "thresholds": {"mode": "absolute", "steps": thresholds},
        "unit": unit,
    }
    if y_min is not None:
        defaults["min"] = y_min
    return {
        "datasource": DS_STR,
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "id": uid,
        "maxDataPoints": 1000,
        "options": {
            "legend": {
                "calcs": ["mean", "max"],
                "displayMode": "table",
                "placement": "bottom",
                "showLegend": True,
            },
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
        "pluginVersion": "10.0.0",
        "targets": [
            {
                "datasource": DS_STR,
                "editorMode": "code",
                "expr": expr,
                "legendFormat": legend,
                "range": True,
                "refId": "A",
            }
        ],
        "title": title,
        "transparent": True,
        "type": "timeseries",
    }


def main() -> None:
    path = Path(__file__).resolve().parent / "vmware-vsphere-overview.json"
    data = json.loads(path.read_text(encoding="utf-8"))

    data["refresh"] = "30s"
    data["schemaVersion"] = 39
    data["description"] = (
        "VMware vSphere / pryorda vmware_exporter. "
        "Large-environment safe: Top-N VM series, scoped by dc/host; "
        "do not rely on vm_name=~$vm for broad queries. "
        "Network/disk use avg_over_time on gauges (exporter has no *_total counters for VM disk IOPS)."
    )

    data["templating"] = {
        "list": [
            {
                "allValue": ".*",
                "current": {},
                "datasource": DS_STR,
                "definition": "label_values(vmware_host_connection_state, dc_name)",
                "hide": 0,
                "includeAll": True,
                "label": "datacenter",
                "multi": False,
                "name": "dc",
                "options": [],
                "query": "label_values(vmware_host_connection_state, dc_name)",
                "refresh": 1,
                "regex": "",
                "skipUrlSync": False,
                "sort": 1,
                "type": "query",
            },
            {
                "allValue": ".*",
                "current": {},
                "datasource": DS_STR,
                "definition": "label_values(vmware_host_connection_state, host_name)",
                "hide": 0,
                "includeAll": True,
                "label": "host",
                "multi": True,
                "name": "host",
                "options": [],
                "query": "label_values(vmware_host_connection_state, host_name)",
                "refresh": 1,
                "regex": "",
                "skipUrlSync": False,
                "sort": 1,
                "type": "query",
            },
            {
                "allValue": ".*",
                "current": {},
                "datasource": DS_STR,
                "definition": "label_values(vmware_vm_power_state, vm_name)",
                "hide": 0,
                "includeAll": True,
                "label": "vm",
                "multi": True,
                "name": "vm",
                "options": [],
                "query": "label_values(vmware_vm_power_state, vm_name)",
                "refresh": 2,
                "regex": "",
                "skipUrlSync": False,
                "sort": 1,
                "type": "query",
            },
            {
                "allValue": ".*",
                "current": {},
                "datasource": DS_STR,
                "definition": "label_values(vmware_datastore_capacity_size, ds_name)",
                "hide": 0,
                "includeAll": True,
                "label": "datastore",
                "multi": True,
                "name": "ds",
                "options": [],
                "query": "label_values(vmware_datastore_capacity_size, ds_name)",
                "refresh": 1,
                "regex": "",
                "skipUrlSync": False,
                "sort": 1,
                "type": "query",
            },
        ]
    }

    def walk(pls):
        for p in pls:
            if p.get("type") == "row":
                p["collapsed"] = False
                if p.get("panels"):
                    walk(p["panels"])
            if p.get("type") == "singlestat":
                for t in p.get("targets", []):
                    ex = t.get("expr", "")
                    if "sum_over_time" in ex and "count_over_time" in ex:
                        if "vmware_vm_num_cpu" in ex:
                            t["expr"] = "avg(vmware_vm_num_cpu)"
                        elif "vmware_vm_memory_max" in ex:
                            t["expr"] = "avg(vmware_vm_memory_max)"

    walk(data["panels"])

    # VM stats row: Top-N + timeseries, legend {{vm_name}}
    for p in data["panels"]:
        if p.get("type") == "row" and p.get("title") == "VM stats" and p.get("id") == 38:
            p["collapsed"] = False
            p["panels"] = [
                ts_panel(
                    36,
                    "VM CPU demand (Top 10, scoped)",
                    f"topk(10, vmware_vm_cpu_demand_average{SCOPE}) * 1000000",
                    "hertz",
                    "{{vm_name}}",
                    [{"color": "green", "value": None}, {"color": "red", "value": 8e9}],
                    (0, 25, 12, 8),
                ),
                ts_panel(
                    47,
                    "VM memory consumed (Top 10, scoped)",
                    f"topk(10, vmware_vm_mem_consumed_average{SCOPE})",
                    "deckbytes",
                    "{{vm_name}}",
                    None,
                    (12, 25, 12, 8),
                ),
                ts_panel(
                    46,
                    "Maximum VM disk latency (Top 10, scoped)",
                    f"topk(10, vmware_vm_disk_maxTotalLatency_latest{SCOPE})",
                    "ms",
                    "{{vm_name}}",
                    [{"color": "green", "value": None}, {"color": "orange", "value": 20}, {"color": "red", "value": 21}],
                    (0, 33, 12, 8),
                ),
                ts_panel(
                    44,
                    "VM swap (Top 10, scoped)",
                    f"topk(10, vmware_vm_mem_swapped_average{SCOPE})",
                    "deckbytes",
                    "{{vm_name}}",
                    None,
                    (12, 33, 12, 8),
                ),
            ]
            if p["panels"][-1].get("fieldConfig", {}).get("defaults", {}).get("thresholds"):
                pass  # swap panel: no red threshold at 85 for bytes
            break

    base_y = 42
    new_row = {
        "collapsed": False,
        "datasource": DS_STR,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": base_y},
        "id": 9000,
        "panels": [
            ts_panel(
                9001,
                "Top 10 — vmware_vm_cpu_usage_average",
                f"topk(10, vmware_vm_cpu_usage_average{SCOPE})",
                "percent",
                "{{vm_name}}",
                [{"color": "green", "value": None}, {"color": "red", "value": 80}],
                (0, base_y + 1, 12, 8),
            ),
            ts_panel(
                9002,
                "Top 10 — vmware_vm_mem_consumed_average",
                f"topk(10, vmware_vm_mem_consumed_average{SCOPE})",
                "deckbytes",
                "{{vm_name}}",
                None,
                (12, base_y + 1, 12, 8),
            ),
            ts_panel(
                9003,
                "VM CPU % (usagemhz / max_cpu_usage × 100, Top 10)",
                f"topk(10, (vmware_vm_cpu_usagemhz_average{SCOPE} / clamp_min(vmware_vm_max_cpu_usage{SCOPE}, 1)) * 100)",
                "percent",
                "{{vm_name}}",
                [{"color": "green", "value": None}, {"color": "red", "value": 80}],
                (0, base_y + 9, 12, 8),
            ),
            ts_panel(
                9004,
                "VM memory % (consumed / memory_max × 100, Top 10)",
                f"topk(10, (vmware_vm_mem_consumed_average{SCOPE} / clamp_min(vmware_vm_memory_max{SCOPE}, 1)) * 100)",
                "percent",
                "{{vm_name}}",
                [{"color": "green", "value": None}, {"color": "red", "value": 85}],
                (12, base_y + 9, 12, 8),
            ),
            ts_panel(
                9005,
                "Top 10 — vmware_vm_cpu_ready_summation",
                f"topk(10, vmware_vm_cpu_ready_summation{SCOPE})",
                "short",
                "{{vm_name}}",
                None,
                (0, base_y + 17, 12, 8),
                y_min=None,
            ),
            ts_panel(
                9006,
                "Top 10 — vmware_vm_disk_maxTotalLatency_latest",
                f"topk(10, vmware_vm_disk_maxTotalLatency_latest{SCOPE})",
                "ms",
                "{{vm_name}}",
                [{"color": "green", "value": None}, {"color": "orange", "value": 20}, {"color": "red", "value": 21}],
                (12, base_y + 17, 12, 8),
            ),
            ts_panel(
                9007,
                "Network RX — Top 10 (5m avg, gauge-safe)",
                f"topk(10, avg_over_time(vmware_vm_net_received_average{SCOPE}[5m]))",
                "KBs",
                "{{vm_name}}",
                None,
                (0, base_y + 25, 12, 8),
                y_min=None,
            ),
            ts_panel(
                9008,
                "Network TX — Top 10 (5m avg, gauge-safe)",
                f"topk(10, avg_over_time(vmware_vm_net_transmitted_average{SCOPE}[5m]))",
                "KBs",
                "{{vm_name}}",
                None,
                (12, base_y + 25, 12, 8),
                y_min=None,
            ),
            ts_panel(
                9009,
                "Disk read KB/s — Top 10 (5m avg)",
                f"topk(10, avg_over_time(vmware_vm_disk_read_average{SCOPE}[5m]))",
                "KBs",
                "{{vm_name}}",
                None,
                (0, base_y + 33, 12, 8),
            ),
            ts_panel(
                9010,
                "Disk write KB/s — Top 10 (5m avg)",
                f"topk(10, avg_over_time(vmware_vm_disk_write_average{SCOPE}[5m]))",
                "KBs",
                "{{vm_name}}",
                None,
                (12, base_y + 33, 12, 8),
            ),
            ts_panel(
                9011,
                "Datastore used % (scoped to $ds)",
                f"((vmware_datastore_capacity_size{{ds_name=~\"$ds\"}} - vmware_datastore_freespace_size{{ds_name=~\"$ds\"}}) / vmware_datastore_capacity_size{{ds_name=~\"$ds\"}}) * 100",
                "percent",
                "{{ds_name}}",
                None,
                (0, base_y + 41, 12, 6),
            ),
            {
                "datasource": DS_STR,
                "fieldConfig": {"defaults": {"custom": {"align": "auto"}}, "overrides": []},
                "gridPos": {"h": 8, "w": 12, "x": 12, "y": base_y + 41},
                "id": 9012,
                "maxDataPoints": 1000,
                "options": {"showHeader": True},
                "pluginVersion": "10.0.0",
                "targets": [
                    {
                        "datasource": DS_STR,
                        "editorMode": "code",
                        "expr": f"topk(10, vmware_vm_cpu_ready_summation{SCOPE})",
                        "format": "table",
                        "instant": True,
                        "refId": "A",
                    }
                ],
                "title": "Instant: Top 10 CPU Ready (for triage)",
                "transformations": [{"id": "organize", "options": {"renameByName": {"Value": "cpu_ready"}}}],
                "type": "table",
            },
            {
                "datasource": DS_STR,
                "fieldConfig": {"defaults": {"custom": {"align": "auto"}}, "overrides": []},
                "gridPos": {"h": 8, "w": 24, "x": 0, "y": base_y + 48},
                "id": 9013,
                "maxDataPoints": 1000,
                "options": {"showHeader": True},
                "pluginVersion": "10.0.0",
                "targets": [
                    {
                        "datasource": DS_STR,
                        "editorMode": "code",
                        "expr": f"topk(10, vmware_vm_disk_maxTotalLatency_latest{SCOPE})",
                        "format": "table",
                        "instant": True,
                        "refId": "A",
                    }
                ],
                "title": "Instant: Top 10 Disk latency (for triage)",
                "transformations": [{"id": "organize", "options": {"renameByName": {"Value": "disk_latency_ms"}}}],
                "type": "table",
            },
        ],
        "title": "Production — Top-N & triage",
        "type": "row",
    }

    data["panels"].append(new_row)

    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("OK", path)


if __name__ == "__main__":
    main()
