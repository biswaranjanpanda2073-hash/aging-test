import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def rbac_client(tmp_path):
    app = create_app(tmp_path / 'rbac.xlsx', interval=0, require_auth=True)
    return TestClient(app, base_url='http://localhost')


def login(client: TestClient, username: str, pin: str):
    return client.post('/api/auth/login', json={'username': username, 'pin': pin})


def auth_headers(token: str) -> dict[str, str]:
    return {'Authorization': f'Bearer {token}'}


def test_unauthenticated_requests_rejected(rbac_client):
    assert rbac_client.get('/api/health').status_code == 200
    assert rbac_client.get('/api/config').status_code == 401
    assert rbac_client.get('/api/admin/users').status_code == 401


def test_admin_login_and_user_management_lifecycle(rbac_client):
    res = login(rbac_client, 'admin', '123456')
    assert res.status_code == 200
    admin_token = res.json()['token']
    assert res.json()['user']['role'] == 'admin'

    # Create operator, quality, supervisor users
    for uname, name, role, pin in [
        ('op1', 'Operator One', 'operator', '1111'),
        ('qc1', 'Quality One', 'quality', '2222'),
        ('sup1', 'Supervisor One', 'supervisor', '3333'),
    ]:
        created = rbac_client.post(
            '/api/admin/users',
            json={'username': uname, 'full_name': name, 'role': role, 'pin': pin},
            headers=auth_headers(admin_token),
        )
        assert created.status_code == 200
        assert created.json()['user']['role'] == role

    # List users
    users_res = rbac_client.get('/api/admin/users', headers=auth_headers(admin_token))
    assert users_res.status_code == 200
    assert len(users_res.json()['users']) == 4

    # Prevent admin self-deactivation or self-demotion
    admin_id = res.json()['user']['id']
    assert rbac_client.patch(
        f'/api/admin/users/{admin_id}',
        json={'is_active': False},
        headers=auth_headers(admin_token),
    ).status_code == 400
    assert rbac_client.patch(
        f'/api/admin/users/{admin_id}',
        json={'role': 'operator'},
        headers=auth_headers(admin_token),
    ).status_code == 400


def test_role_permissions_enforced(rbac_client):
    admin_token = login(rbac_client, 'admin', '123456').json()['token']
    rbac_client.post(
        '/api/admin/users',
        json={'username': 'op1', 'full_name': 'Op One', 'role': 'operator', 'pin': '1111'},
        headers=auth_headers(admin_token),
    )
    rbac_client.post(
        '/api/admin/users',
        json={'username': 'qc1', 'full_name': 'QC One', 'role': 'quality', 'pin': '2222'},
        headers=auth_headers(admin_token),
    )
    rbac_client.post(
        '/api/admin/users',
        json={'username': 'sup1', 'full_name': 'Sup One', 'role': 'supervisor', 'pin': '3333'},
        headers=auth_headers(admin_token),
    )

    op_token = login(rbac_client, 'op1', '1111').json()['token']
    qc_token = login(rbac_client, 'qc1', '2222').json()['token']
    sup_token = login(rbac_client, 'sup1', '3333').json()['token']

    # Operator can access config, cannot export excel, restart, delete, or manage users
    assert rbac_client.get('/api/config', headers=auth_headers(op_token)).status_code == 200
    assert rbac_client.get('/api/admin/export-excel', headers=auth_headers(op_token)).status_code == 403
    assert rbac_client.delete('/api/devices/T130R4CIK54677', headers=auth_headers(op_token)).status_code == 403
    assert rbac_client.get('/api/admin/users', headers=auth_headers(op_token)).status_code == 403

    # Quality can export excel (404 because file not created yet, not 403), cannot delete device or manage users
    assert rbac_client.get('/api/admin/export-excel', headers=auth_headers(qc_token)).status_code == 404
    assert rbac_client.delete('/api/devices/T130R4CIK54677', headers=auth_headers(qc_token)).status_code == 403
    assert rbac_client.get('/api/admin/users', headers=auth_headers(qc_token)).status_code == 403

    # Supervisor can delete (404 if device doesn't exist, not 403), cannot manage users
    assert rbac_client.delete('/api/devices/T130R4CIK54677', headers=auth_headers(sup_token)).status_code == 404
    assert rbac_client.get('/api/admin/users', headers=auth_headers(sup_token)).status_code == 403
