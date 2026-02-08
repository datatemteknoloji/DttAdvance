"""Celery task helpers to refresh dashboard caches without blocking API requests."""
from app.core.database import SessionLocal
from app.services.dashboard_cache_service import refresh_all_dashboard_caches
from app.core.logging import get_logger

logger = get_logger(__name__)


def refresh_dashboard_caches():
    """Refresh all dashboard-related caches (top talkers, alarms, performance)."""
    db = SessionLocal()
    try:
        results = refresh_all_dashboard_caches(db)
        logger.info(
            "dashboard_cache_refreshed",
            top_talkers=len(results.get("top_talkers", {}).get("data", []) or []),
            critical=len(results.get("critical_alarms", {}).get("data", []) or []),
        )
        return results
    finally:
        db.close()


if __name__ == "__main__":
    refresh_dashboard_caches()







