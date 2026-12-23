import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.api.allocation import router as allocation_router
from app.api.auth import router as auth_router
from app.api.category import router as category_router
from app.api.health import router as health_router
from app.api.material import router as material_router
from app.api.order import router as order_router
from app.api.price import router as price_router
from app.api.price_ingestion import router as price_ingestion_router
from app.api.price_matrix import router as price_matrix_router
from app.api.project import router as project_router
from app.api.purchase_record import router as purchase_record_router
from app.api.supplier import router as supplier_router
from app.api.template import router as template_router
from app.api.user import router as user_router
from app.auth.service import bootstrap_admin
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.rate_limit import limiter, rate_limit_exceeded_handler
from app.gantt.flags import GanttFlags
from app.measurements.flags import MeasurementsFlags

app = FastAPI(title="procurement-allocator")

# Frontend runs on Vite's dev server (localhost:5173, falls back to the next
# free port if taken) on a different origin than this API — browsers block
# cross-origin fetch without this even for local dev. Regex covers the whole
# ephemeral range Vite walks through rather than one hardcoded port.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):5\d{3}",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Per-IP sliding-window limit on the two OAuth endpoints (ADR-0024 §10).
# app.state.limiter is slowapi's documented handle for the instance; the
# @limiter.limit decorators use their own closure, but keeping it set means a
# later switch to slowapi's own handler or middleware does not break.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

app.state.enabled_modules = ["procurement", "users"]
app.include_router(health_router)
if os.getenv("INSTALLATION_ENABLED") == "1":
    from app.installation.router import router as installation_router

    app.include_router(
        installation_router, include_in_schema=os.getenv("INSTALLATION_PUBLISHED") == "1"
    )
    app.state.enabled_modules.append("installation")
app.include_router(auth_router)
app.include_router(user_router)
app.include_router(project_router)
app.include_router(allocation_router)
app.include_router(order_router)
app.include_router(purchase_record_router)
app.include_router(template_router)
app.include_router(supplier_router)
app.include_router(material_router)
app.include_router(category_router)
# price_matrix до price: "/prices/matrix" не должен попасть в "/prices/{price_id}"
app.include_router(price_matrix_router)
app.include_router(price_router)
app.include_router(price_ingestion_router)

# Imported inside the condition so that the module's code stays unloaded while
# the flag is off (ADR-0051 §1).
if MeasurementsFlags().enabled:
    from app.measurements.report_router import router as measurements_report_router
    from app.measurements.router import router as measurements_router

    app.include_router(measurements_router)
    app.state.enabled_modules.append("measurements")
    # Token-guarded report for the reporting bot, outside /measurements (ADR-0058).
    app.include_router(measurements_report_router)

# Same rule for the gantt module (ADR-0065): its code loads only when enabled.
if GanttFlags().enabled:
    from app.gantt.router import router as gantt_router
    from app.gantt.settings_router import settings_router as gantt_settings_router

    public_gantt = os.getenv("GANTT_PUBLISHED") == "1"
    app.include_router(gantt_router, include_in_schema=public_gantt)
    app.state.enabled_modules.append("gantt")
    app.include_router(gantt_settings_router, include_in_schema=public_gantt)

# «Контроль PM» (ADR-0091): reads the pm_data SQLite filled by pm-worker.
if os.getenv("PM_ENABLED") == "1":
    from app.pm.router import router as pm_router

    app.include_router(pm_router, include_in_schema=False)
    app.state.enabled_modules.append("pm")


@app.on_event("startup")
def _bootstrap_admin_on_startup() -> None:
    if not settings.bootstrap_admin_email:
        return
    db = SessionLocal()
    try:
        bootstrap_admin(db, settings.bootstrap_admin_email)
    finally:
        db.close()
