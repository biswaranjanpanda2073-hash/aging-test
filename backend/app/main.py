import functools
import os
from zipfile import BadZipFile
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from filelock import Timeout  # type: ignore
from . import config
from .auth import UserStore, create_token, require_roles
from .schemas import Capture, Reading, Restart, Device
from .storage import Store
from .workflow import Workflow
from .security import SecurityGuard
from .battery_ocr import run_battery_ocr


class LoginRequest(BaseModel):
    username: str
    pin: str


class CreateUserRequest(BaseModel):
    username: str
    full_name: str
    role: str
    pin: str


class UpdateUserRequest(BaseModel):
    full_name: str | None = None
    role: str | None = None
    is_active: bool | None = None
    pin: str | None = None


class ChangePinRequest(BaseModel):
    current_pin: str
    new_pin: str


ALL_ROLES = ('admin', 'supervisor', 'quality', 'operator')
QUALITY_PLUS = ('admin', 'supervisor', 'quality')
SUPERVISOR_PLUS = ('admin', 'supervisor')
ADMIN_ONLY = ('admin',)


def create_app(path=config.FILE, interval=config.CHECKPOINT_SECONDS, hosts=None, origins=None, rate_limit=600, require_auth=config.RBAC_ENABLED):
    app = FastAPI(title='Production Aging Test', docs_url=None, redoc_url=None, openapi_url=None)
    workflow = Workflow(Store(path), interval)
    user_store = UserStore()
    app.state.workflow = workflow
    app.state.user_store = user_store
    app.state.require_auth = require_auth

    @app.exception_handler(RequestValidationError)
    async def invalid(_request, _error):
        return JSONResponse({'detail': 'Device information could not be validated. Check serial, battery and device time.'}, 422)

    @app.exception_handler(ValueError)
    async def workbook_error(_request, _error):
        return JSONResponse({'detail': 'Workbook format or workflow metadata is invalid. Existing data was preserved; ask your supervisor to inspect it.'}, 503)

    @app.exception_handler(PermissionError)
    async def locked(_request, _error):
        return JSONResponse({'detail': 'Close the workbook in Excel and retry. Nothing was saved.'}, 503)

    @app.exception_handler(OSError)
    @app.exception_handler(BadZipFile)
    async def storage_error(_request, _error):
        return JSONResponse({'detail': 'Workbook could not be accessed or saved. Check disk space, file permissions and workbook integrity.'}, 503)

    @app.exception_handler(Timeout)
    async def busy(_request, _error):
        return JSONResponse({'detail': 'Workbook busy. Please retry.'}, 503)

    @app.get('/api/health')
    def health():
        workflow.store.transaction(lambda book: None, False)
        return {'status': 'ok'}

    @app.post('/api/auth/login')
    def login(body: LoginRequest):
        user = user_store.authenticate(body.username, body.pin)
        token = create_token(user)
        return {'token': token, 'user': user}

    @app.get('/api/auth/me')
    def me(current_user: dict = require_roles(*ALL_ROLES)):
        return {
            'id': current_user.get('sub'),
            'username': current_user.get('username'),
            'full_name': current_user.get('full_name'),
            'role': current_user.get('role'),
        }

    @app.post('/api/auth/change-pin')
    def change_pin(body: ChangePinRequest, current_user: dict = require_roles(*ALL_ROLES)):
        user_store.change_own_pin(int(current_user['sub']), body.current_pin, body.new_pin)
        return {'status': 'ok'}

    @app.get('/api/admin/users')
    def list_users(_admin: dict = require_roles(*ADMIN_ONLY)):
        return {'users': user_store.list_users()}

    @app.post('/api/admin/users')
    def create_user(body: CreateUserRequest, _admin: dict = require_roles(*ADMIN_ONLY)):
        user = user_store.create_user(body.username, body.full_name, body.role, body.pin)
        return {'user': user}

    @app.patch('/api/admin/users/{user_id}')
    def update_user(user_id: int, body: UpdateUserRequest, admin: dict = require_roles(*ADMIN_ONLY)):
        user = user_store.update_user(
            user_id=user_id,
            actor_id=int(admin['sub']),
            full_name=body.full_name,
            role=body.role,
            is_active=body.is_active,
            pin=body.pin,
        )
        return {'user': user}

    @app.post('/api/battery-ocr')
    async def battery_ocr(
        image: UploadFile = File(...),
        crop_x: float | None = Form(default=None),
        crop_y: float | None = Form(default=None),
        crop_w: float | None = Form(default=None),
        crop_h: float | None = Form(default=None),
        mode: str | None = Form(default=None),
        _user: dict = require_roles(*ALL_ROLES),
    ):
        """OCR a battery percentage from an uploaded image.

        Accepts multipart/form-data with fields:
          image   – JPEG or PNG file (required)
          crop_x, crop_y, crop_w, crop_h – fractional crop coordinates (optional)
          mode    – "guide" or "photo" (optional)
        """
        if image.content_type not in ('image/jpeg', 'image/png', 'image/webp'):
            raise HTTPException(415, 'Only JPEG, PNG or WebP images are accepted.')
        data = await image.read(8 * 1024 * 1024)  # 8 MB cap
        if len(data) > 8 * 1024 * 1024:
            raise HTTPException(413, 'Image exceeds 8 MB limit.')
        # Fix 6: run_battery_ocr is CPU-bound (ONNX inference + OpenCV).
        # Offload to the default thread-pool so we don't block the event loop.
        fn = functools.partial(
            run_battery_ocr,
            data,
            crop_x=crop_x,
            crop_y=crop_y,
            crop_w=crop_w,
            crop_h=crop_h,
            mode=mode,
        )
        result = await run_in_threadpool(fn)
        return result

    @app.get('/api/config')
    def settings(_user: dict = require_roles(*ALL_ROLES)):
        return {'serial_regex': config.SERIAL_REGEX, 'checkpoint_interval_seconds': interval}

    @app.post('/api/captures')
    def capture(request: Capture, _user: dict = require_roles(*ALL_ROLES)):
        return workflow.capture(request)

    @app.post('/api/devices/register', response_model=Device)
    def register(reading: Reading, _user: dict = require_roles(*ALL_ROLES)):
        return workflow.reading('register', reading)

    @app.get('/api/devices/{serial}', response_model=Device)
    @app.get('/api/devices/{serial}/status', response_model=Device)
    def device(serial: str, _user: dict = require_roles(*ALL_ROLES)):
        return workflow.get(serial)

    @app.delete('/api/devices/{serial}')
    @app.post('/api/devices/{serial}/delete')
    def delete_device(serial: str, _user: dict = require_roles(*SUPERVISOR_PLUS)):
        return workflow.delete(serial)

    @app.post('/api/devices/{serial}/restart', response_model=Device)
    def restart(serial: str, request: Restart, _user: dict = require_roles(*QUALITY_PLUS)):
        return workflow.restart(serial, request)

    @app.post('/api/devices/{serial}/aging/{checkpoint}', response_model=Device)
    def checkpoint(serial: str, checkpoint: str, reading: Reading, _user: dict = require_roles(*ALL_ROLES)):
        if checkpoint not in ['h1', 'h2', 'h3', 'h4']:
            raise HTTPException(404, 'Unknown checkpoint.')
        return workflow.reading(checkpoint, reading, serial)

    @app.post('/api/devices/{serial}/{action}', response_model=Device)
    def reading(serial: str, action: str, reading: Reading, _user: dict = require_roles(*ALL_ROLES)):
        if action not in ['start-aging', 'post-aging']:
            raise HTTPException(404, 'Unknown action.')
        return workflow.reading(action, reading, serial)

    @app.post('/api/readings/{action}', response_model=Device)
    def submit_reading(action: str, reading: Reading, _user: dict = require_roles(*ALL_ROLES)):
        if action not in ['register', 'start-aging', 'post-aging', 'h1', 'h2', 'h3', 'h4']:
            raise HTTPException(404, 'Unknown action.')
        target = None if action == 'register' else reading.serial_number
        return workflow.reading(action, reading, target)

    @app.get('/api/admin/export-excel')
    def export_excel(_user: dict = require_roles(*QUALITY_PLUS)):
        """Export the current live Excel workbook containing all collected aging test records."""
        if not path.exists():
            raise HTTPException(404, 'Workbook does not exist yet.')
        return FileResponse(
            str(path),
            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            filename='aging_test_backup.xlsx'
        )

    @app.get('/api/admin/resync-to-db')
    @app.post('/api/admin/resync-to-db')
    def resync_to_db(_user: dict = require_roles(*ADMIN_ONLY)):
        """Resync all devices stored in Excel into Neon PostgreSQL / Supabase."""
        try:
            return workflow.resync_all_to_db()
        except Exception as e:
            return JSONResponse({'status': 'error', 'detail': str(e)}, 500)

    @app.post('/api/readings/bulk')
    def bulk_submit_readings(items: list[dict], _user: dict = require_roles(*ALL_ROLES)):
        """Batch ingestion for offline-queued readings from operators."""
        results = []
        errors = []
        for item in items:
            action = item.get('action')
            reading_data = item.get('reading')
            target = item.get('target')
            if not action or not reading_data:
                continue
            try:
                reading_obj = Reading(**reading_data)
                dev = workflow.reading(action, reading_obj, target)
                results.append({'serial_number': dev.serial_number, 'status': 'synced'})
            except Exception as e:
                errors.append({'serial_number': reading_data.get('serial_number'), 'error': str(e)})
        return {'processed': len(results), 'errors': errors, 'results': results}


    active_origins = origins or config.ALLOWED_ORIGINS
    if os.getenv('RENDER') or os.getenv('ENVIRONMENT') == 'production' or os.getenv('ENABLE_CORS'):
        app.add_middleware(
            CORSMiddleware,
            allow_origins=['*'] if '*' in active_origins else active_origins,
            allow_credentials=True,
            allow_methods=['*'],
            allow_headers=['*'],
        )
    app.add_middleware(SecurityGuard, hosts=hosts or config.ALLOWED_HOSTS, origins=active_origins, limit=rate_limit)
    return app

app = create_app()
