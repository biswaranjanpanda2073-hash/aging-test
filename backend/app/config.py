import os
import re
from pathlib import Path
from dotenv import load_dotenv, dotenv_values  # type: ignore

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / 'backend' / '.env')
FILE = Path(os.getenv('EXCEL_FILE_PATH', str(ROOT / 'data' / 'aging_test.xlsx'))).resolve()
SERIAL_REGEX = os.getenv('SERIAL_NUMBER_REGEX', r'^T[0-9]{3}R[0-9][A-Z]{3}[0-9]{5}$')
re.compile(SERIAL_REGEX)
CAPTURE_TTL = int(os.getenv('CAPTURE_TTL_SECONDS', '180'))
CHECKPOINT_SECONDS = int(os.getenv('CHECKPOINT_INTERVAL_SECONDS', '3600'))

# Host and origin configuration
ENV_HOSTS = os.getenv('ALLOWED_HOSTS', '')
if ENV_HOSTS:
    ALLOWED_HOSTS = [h.strip() for h in ENV_HOSTS.split(',') if h.strip()]
elif os.getenv('RENDER') or os.getenv('ENVIRONMENT') == 'production':
    ALLOWED_HOSTS = ['*']
else:
    LAN_IP = dotenv_values(ROOT / 'frontend' / '.env').get('LAN_IP', '')
    EXTRA_IPS = [ip for ip in [LAN_IP, '192.168.137.1'] if ip]
    ALLOWED_HOSTS = list(dict.fromkeys(['localhost', '127.0.0.1'] + EXTRA_IPS))

ENV_ORIGINS = os.getenv('ALLOWED_ORIGINS', '')
if ENV_ORIGINS:
    ALLOWED_ORIGINS = [o.strip() for o in ENV_ORIGINS.split(',') if o.strip()]
elif os.getenv('RENDER') or os.getenv('ENVIRONMENT') == 'production':
    ALLOWED_ORIGINS = ['*']
else:
    LAN_IP = dotenv_values(ROOT / 'frontend' / '.env').get('LAN_IP', '')
    EXTRA_IPS = [ip for ip in [LAN_IP, '192.168.137.1'] if ip]
    ALLOWED_ORIGINS = list(dict.fromkeys(['https://localhost:5173', 'https://127.0.0.1:5173'] + [f'https://{ip}:5173' for ip in EXTRA_IPS]))

if not 30 <= CAPTURE_TTL <= 600 or not 0 <= CHECKPOINT_SECONDS <= 86400:
    raise ValueError('Capture TTL must be 30–600 seconds and checkpoint interval 0–86400 seconds.')

# Database synchronization (Neon PostgreSQL & Supabase fallback)
DATABASE_URL = os.getenv('DATABASE_URL', os.getenv('NEON_DATABASE_URL', ''))
NEON_API_KEY = os.getenv('NEON_API_KEY', '')

SUPABASE_URL = os.getenv('SUPABASE_URL', 'https://nufzfmkplcspwhwnarbc.supabase.co')
SUPABASE_KEY = os.getenv(
    'SUPABASE_KEY',
    os.getenv(
        'SUPABASE_SERVICE_ROLE_KEY',
        os.getenv(
            'SUPABASE_ANON_KEY',
            'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im51ZnpmbWtwbGNzcHdod25hcmJjIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTA4NDU1OTIsImV4cCI6MjEwNjQyMTU5Mn0.3gZJWDJwGy7QVirYaiW_erpXlsx2TohKrqRieLqT9c8'
        )
    )
)
import sys

def is_db_enabled() -> bool:
    if 'pytest' in sys.modules or os.getenv('ENVIRONMENT') == 'test' or os.getenv('PYTEST_CURRENT_TEST'):
        return False
    return os.getenv('DB_SYNC_ENABLED', os.getenv('SUPABASE_SYNC_ENABLED', 'true')).lower() in ('true', '1', 'yes')

def is_supabase_enabled() -> bool:
    return is_db_enabled()

SUPABASE_SYNC_ENABLED = is_supabase_enabled()
DB_SYNC_ENABLED = is_db_enabled()

# RBAC & Authentication settings
def is_rbac_enabled() -> bool:
    if 'pytest' in sys.modules or os.getenv('ENVIRONMENT') == 'test' or os.getenv('PYTEST_CURRENT_TEST'):
        return False
    return os.getenv('RBAC_ENABLED', 'true').lower() in ('true', '1', 'yes')

RBAC_ENABLED = is_rbac_enabled()
AUTH_SECRET = os.getenv('AUTH_SECRET', 'tohands-aging-dev-secret-change-in-render')
TOKEN_TTL_SECONDS = int(os.getenv('TOKEN_TTL_SECONDS', '43200'))  # 12 hours
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', 'admin')
ADMIN_PIN = os.getenv('ADMIN_PIN', '123456')
