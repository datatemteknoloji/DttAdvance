"""
Defaults for admin-writable deployment JSON (resolved_settings_file).

Dashboard / cache code and Celery use the same fallbacks when the file is missing
or a key is absent.

Celery Beat: ``celery_app.conf.beat_schedule`` is built from
``setup_beat_schedule()`` when the Beat (and worker) *process* starts. Changing
``dashboard_refresh_interval_minutes`` in the UI updates the file immediately,
but Beat keeps the old firing interval until the Beat process is restarted
(e.g. ``docker compose restart celery-beat`` or your unit's equivalent). Task
bodies may re-read the file when they run; invocation cadence is what Beat
controls.
"""

DEFAULT_DASHBOARD_REFRESH_INTERVAL_MINUTES = 30
