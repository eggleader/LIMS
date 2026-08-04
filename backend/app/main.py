from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from app.api.admin_routes import router as admin_router
from app.api.auth_routes import router as auth_router
from app.api.brms_routes import router as brms_router
from app.api.conversion_routes import router as conversion_router
from app.api.dcslims_routes import router as dcslims_router
from app.api.hub_routes import router as hub_router
from app.api.project_routes import router as project_router
from app.api.import_log_routes import router as import_log_router
from app.api.labexp_routes import router as labexp_router
from app.api.species_class_routes import router as species_class_router
from app.api.zblims_routes import router as zblims_router
from app.bootstrap import ensure_default_users
from app.bootstrap_grants import ensure_default_grants
from app.db import SessionLocal, init_db
from app.seed import needs_seed, seed_from_excel_files

STATIC_DIR = Path(__file__).resolve().parent / "static"
VENDOR_DIR = STATIC_DIR / "vendor"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    from app.config import settings

    async with SessionLocal() as db:
        await ensure_default_users(db)
        await ensure_default_grants(db)
        await db.commit()
        from app.services.dcs_delivery_time import backfill_dcs_submitted_from_delivery
        from app.services.species_class_seed import seed_species_class_from_brms

        bf = await backfill_dcs_submitted_from_delivery(db)
        if bf.get("updated"):
            print(
                f"[lims] DCS submitted_at 已按交付时间回填: "
                f"updated={bf['updated']} delivery={bf['from_delivery']} "
                f"fallback_upload={bf['from_upload_fallback']}"
            )
        await seed_species_class_from_brms(db, overwrite=False)
        await db.commit()
        if settings.auto_seed and await needs_seed(db):
            await seed_from_excel_files(db)
    yield


app = FastAPI(
    title="实验室数据平台",
    description="BRMS / ZBLIMS / DCSLIMS",
    version="2.0.0",
    lifespan=lifespan,
)


@app.exception_handler(IntegrityError)
async def integrity_error_handler(_request: Request, exc: IntegrityError):
    msg = str(exc.orig) if exc.orig else str(exc)
    if "users.email" in msg or "email" in msg.lower():
        detail = "邮箱已被使用，请填写其他邮箱或留空"
    elif "users.username" in msg or "username" in msg.lower():
        detail = "用户名已存在"
    elif "uq_zblims_derivative_code" in msg or (
        "zblims_extractions" in msg and "derivative_code" in msg
    ):
        detail = (
            "衍生物编号与库内记录冲突（同一衍生物仅允许一条时无法混样）。"
            "请重启平台服务以应用库结构升级，或检查 Excel 是否重复衍生物编号。"
        )
    elif "zblims_extractions" in msg:
        detail = "ZBLIMS 数据与库内记录冲突，请检查客户样本名称与衍生物编号是否重复"
    else:
        detail = "数据冲突，请检查是否重复"
    return JSONResponse(status_code=409, content={"detail": detail})
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(hub_router)
app.include_router(project_router)
app.include_router(brms_router)
app.include_router(labexp_router)
app.include_router(zblims_router)
app.include_router(dcslims_router)
app.include_router(species_class_router)
app.include_router(import_log_router)
app.include_router(conversion_router)

if VENDOR_DIR.is_dir():
    app.mount("/vendor", StaticFiles(directory=VENDOR_DIR), name="vendor")
assets_dir = STATIC_DIR / "assets"
templates_dir = STATIC_DIR / "templates"
if assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")
if templates_dir.is_dir():
    app.mount("/templates", StaticFiles(directory=templates_dir), name="templates")


@app.get("/health")
async def health():
    return {"status": "ok", "modules": ["BRMS", "ZBLIMS", "DCSLIMS", "LABEXP"]}


@app.get("/")
async def index():
    index_file = STATIC_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {"message": "Lab Platform API", "docs": "/docs"}
