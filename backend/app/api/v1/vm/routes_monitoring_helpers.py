"""Shared helpers for VM Prometheus monitoring queries."""
from __future__ import annotations

import asyncio
import os
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.models.vm import VM

logger = get_logger(__name__)

_prom_query_sem: Optional[asyncio.Semaphore] = None


def _prometheus_query_semaphore() -> asyncio.Semaphore:
    global _prom_query_sem
    if _prom_query_sem is None:
        _prom_query_sem = asyncio.Semaphore(settings.PROMETHEUS_QUERY_MAX_CONCURRENCY)
    return _prom_query_sem


def get_metric_unit(metric_type: str) -> str:
    units = {
        "cpu_usage": "%",
        "cpu_usage_percent": "%",
        "cpu_usage_mhz": "MHz",
        "cpu_ready": "ms",
        "cpu_scheduler_ready": "",
        "cpu_scheduler_costop": "",
        "cpu_scheduler_limited": "",
        "memory_usage": "MB",
        "memory_usage_percent": "%",
        "swap_usage": "MB",
        "disk_latency_max": "ms",
        "disk_throughput_read": "KB/s",
        "disk_throughput_write": "KB/s",
        "disk_capacity": "GB",
        "disk_free": "GB",
        "network_broadcast": "packets/s",
        "network_multicast": "packets/s",
        "network_in": "KB/s",
        "network_out": "KB/s",
    }
    return units.get(metric_type, "")


def time_range_to_window(time_range: str) -> Tuple[timedelta, str, datetime, datetime]:
    time_ranges = {
        "5m": timedelta(minutes=5),
        "15m": timedelta(minutes=15),
        "30m": timedelta(minutes=30),
        "1h": timedelta(hours=1),
        "3h": timedelta(hours=3),
        "6h": timedelta(hours=6),
        "12h": timedelta(hours=12),
        "24h": timedelta(hours=24),
        "2d": timedelta(days=2),
        "7d": timedelta(days=7),
    }
    delta = time_ranges.get(time_range, timedelta(hours=1))
    end_time = datetime.now()
    start_time = end_time - delta
    if delta.total_seconds() <= 1800:
        step = "15s"
    elif delta.total_seconds() <= 3600:
        step = "30s"
    elif delta.total_seconds() <= 21600:
        step = "1m"
    elif delta.total_seconds() <= 86400:
        step = "5m"
    else:
        step = "15m"
    return delta, step, start_time, end_time


def build_promql_for_vm(
    vm: VM,
    metric_type: str,
    datastores: Optional[str],
    include_vcenter_id: bool = True,
) -> Optional[str]:
    prometheus_vm_name = vm.name
    base_label_filters = [f'vm_name="{prometheus_vm_name}"']
    if include_vcenter_id and vm.vcenter and vm.vcenter.id:
        base_label_filters.append(f'vcenter_id="{vm.vcenter.id}"')
    label_filter_str = "{" + ",".join(base_label_filters) + "}"

    disk_label_filters = base_label_filters.copy()
    if datastores:
        try:
            datastore_list = [ds.strip() for ds in datastores.split(",") if ds.strip()]
            if datastore_list:
                ds_regex = "|".join([f"^{re.escape(ds)}$" for ds in datastore_list])
                disk_label_filters.append(f'ds_name=~"{ds_regex}"')
        except Exception as e:
            logger.warning(f"Datastore filter build failed: {e}")
    disk_label_filter_str = "{" + ",".join(disk_label_filters) + "}"

    queries = {
        "cpu_usage": f"avg(vmware_vm_cpu_usage_average{label_filter_str})",
        "cpu_usage_percent": f"avg(vmware_vm_cpu_usage_average{label_filter_str})",
        "cpu_usage_mhz": f"avg(vmware_vm_cpu_usagemhz_average{label_filter_str})",
        "cpu_ready": f"avg(vmware_vm_cpu_ready_summation{label_filter_str})",
        "cpu_scheduler_ready": f"avg(vmware_vm_cpu_ready_summation{label_filter_str})",
        "cpu_scheduler_costop": f"avg(vmware_vm_cpu_costop_summation{label_filter_str})",
        "cpu_scheduler_limited": f"avg(vmware_vm_cpu_maxlimited_summation{label_filter_str})",
        "memory_usage": f"avg(vmware_vm_mem_consumed_average{label_filter_str})",
        "memory_usage_percent": f"avg(vmware_vm_mem_usage_average{label_filter_str})",
        "swap_usage": f"avg(vmware_vm_mem_swapped_average{label_filter_str})",
        "disk_latency_max": f"max(vmware_vm_disk_maxTotalLatency_latest{disk_label_filter_str})",
        "disk_throughput_read": f"avg(vmware_vm_disk_read_average{disk_label_filter_str})",
        "disk_throughput_write": f"avg(vmware_vm_disk_write_average{disk_label_filter_str})",
        "disk_capacity": f"avg(vmware_vm_guest_disk_capacity{disk_label_filter_str})",
        "disk_free": f"avg(vmware_vm_guest_disk_free{disk_label_filter_str})",
        "network_broadcast": (
            f"sum(vmware_vm_net_broadcastRx_summation{label_filter_str}) + "
            f"sum(vmware_vm_net_broadcastTx_summation{label_filter_str})"
        ),
        "network_multicast": (
            f"sum(vmware_vm_net_multicastRx_summation{label_filter_str}) + "
            f"sum(vmware_vm_net_multicastTx_summation{label_filter_str})"
        ),
        "network_in": f"avg(vmware_vm_net_received_average{label_filter_str})",
        "network_out": f"avg(vmware_vm_net_transmitted_average{label_filter_str})",
    }
    return queries.get(metric_type)


def parse_query_range_result(data: Dict[str, Any], metric_type: str) -> Dict[str, Any]:
    if data.get("status") != "success":
        return {
            "timestamps": [],
            "values": [],
            "unit": get_metric_unit(metric_type),
            "error": data.get("error", "Prometheus query error"),
        }
    result = data.get("data", {}).get("result", [])
    if not result:
        return {
            "timestamps": [],
            "values": [],
            "unit": get_metric_unit(metric_type),
        }
    all_timestamps: List[int] = []
    all_values: List[float] = []
    for series in result:
        values = series.get("values", [])
        for ts, val in values:
            timestamp = int(float(ts)) * 1000
            value = float(val) if val != "NaN" else None
            if value is not None:
                all_timestamps.append(timestamp)
                all_values.append(value)
    sorted_data = sorted(zip(all_timestamps, all_values))
    timestamps = [ts for ts, _ in sorted_data]
    values = [val for _, val in sorted_data]
    return {
        "timestamps": timestamps,
        "values": values,
        "unit": get_metric_unit(metric_type),
    }


async def prometheus_health_check(prometheus_url: str) -> None:
    async with httpx.AsyncClient(timeout=5.0) as test_client:
        health_response = await test_client.get(f"{prometheus_url}/-/healthy")
        if health_response.status_code != 200:
            raise ConnectionError(
                f"Prometheus-vmware unhealthy (status: {health_response.status_code})"
            )


async def fetch_vm_metric_series(
    vm: VM,
    metric_type: str,
    time_range: str,
    datastores: Optional[str],
    client: httpx.AsyncClient,
    prometheus_url: str,
) -> Dict[str, Any]:
    _, step, start_time, end_time = time_range_to_window(time_range)
    query = build_promql_for_vm(vm, metric_type, datastores, include_vcenter_id=True)
    if not query:
        return {
            "metric_type": metric_type,
            "vm_name": vm.name,
            "timestamps": [],
            "values": [],
            "unit": get_metric_unit(metric_type),
            "error": "invalid_metric_type",
        }
    try:
        async def query_range(promql: str) -> Dict[str, Any]:
            async with _prometheus_query_semaphore():
                response = await client.get(
                    f"{prometheus_url}/api/v1/query_range",
                    params={
                        "query": promql,
                        "start": start_time.timestamp(),
                        "end": end_time.timestamp(),
                        "step": step,
                    },
                )
            if response.status_code != 200:
                return {
                    "metric_type": metric_type,
                    "vm_name": vm.name,
                    "timestamps": [],
                    "values": [],
                    "unit": get_metric_unit(metric_type),
                    "error": f"http_{response.status_code}",
                }
            return parse_query_range_result(response.json(), metric_type)

        parsed = await query_range(query)

        # Resilience fallback: stale/mismatched vcenter_id label can hide otherwise valid VM data.
        if (
            not parsed.get("timestamps")
            and vm.vcenter
            and vm.vcenter.id
        ):
            fallback_query = build_promql_for_vm(
                vm,
                metric_type,
                datastores,
                include_vcenter_id=False,
            )
            if fallback_query:
                parsed = await query_range(fallback_query)

        return {
            "metric_type": metric_type,
            "vm_name": vm.name,
            "timestamps": parsed["timestamps"],
            "values": parsed["values"],
            "unit": parsed.get("unit", get_metric_unit(metric_type)),
            "error": parsed.get("error"),
            "time_range": time_range,
        }
    except httpx.TimeoutException:
        return {
            "metric_type": metric_type,
            "vm_name": vm.name,
            "timestamps": [],
            "values": [],
            "unit": get_metric_unit(metric_type),
            "error": "timeout",
        }
