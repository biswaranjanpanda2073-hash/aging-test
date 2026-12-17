import { useEffect, useState, type FormEvent } from 'react';
import { ApiError, createUser, fetchUsers, updateUser } from './api';
import { formatRoleLabel } from './authStore';
import type { AuthUser, UserRole } from './types';

interface UserManagementProps {
  currentUser: AuthUser;
  onBack: () => void;
}

const ROLES: UserRole[] = ['operator', 'quality', 'supervisor', 'admin'];

export function UserManagement({ currentUser, onBack }: UserManagementProps) {
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [search, setSearch] = useState('');

  // Create user form state
  const [showAdd, setShowAdd] = useState(false);
  const [newUsername, setNewUsername] = useState('');
  const [newFullName, setNewFullName] = useState('');
  const [newRole, setNewRole] = useState<UserRole>('operator');
  const [newPin, setNewPin] = useState('');
  const [creating, setCreating] = useState(false);

  // Reset PIN inline state
  const [resetUserId, setResetUserId] = useState<number | null>(null);
  const [resetPinValue, setResetPinValue] = useState('');

  const loadUsers = async () => {
    setLoading(true);
    setError('');
    try {
      const list = await fetchUsers();
      setUsers(list);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load users. Check your internet connection.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadUsers();
  }, []);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setNotice('');
    if (!newUsername.trim() || !newFullName.trim()) {
      setError('Username and full name are required.');
      return;
    }
    if (!/^\d{4,6}$/.test(newPin.trim())) {
      setError('PIN must be 4 to 6 digits.');
      return;
    }
    setCreating(true);
    try {
      const created = await createUser({
        username: newUsername.trim(),
        full_name: newFullName.trim(),
        role: newRole,
        pin: newPin.trim(),
      });
      setUsers((prev) => [...prev, created]);
      setNewUsername('');
      setNewFullName('');
      setNewRole('operator');
      setNewPin('');
      setShowAdd(false);
      setNotice(`Created user "${created.full_name}" (${formatRoleLabel(created.role)}).`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to create user.');
    } finally {
      setCreating(false);
    }
  };

  const handleRoleChange = async (target: AuthUser, nextRole: UserRole) => {
    if (target.role === nextRole) return;
    setBusyId(target.id);
    setError('');
    setNotice('');
    try {
      const updated = await updateUser(target.id, { role: nextRole });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setNotice(`Updated ${updated.full_name} role to ${formatRoleLabel(updated.role)}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to update role.');
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleActive = async (target: AuthUser) => {
    const nextActive = !target.is_active;
    setBusyId(target.id);
    setError('');
    setNotice('');
    try {
      const updated = await updateUser(target.id, { is_active: nextActive });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setNotice(`${updated.full_name} is now ${updated.is_active ? 'Active' : 'Disabled'}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to update user status.');
    } finally {
      setBusyId(null);
    }
  };

  const handleResetPin = async (userId: number) => {
    if (!/^\d{4,6}$/.test(resetPinValue.trim())) {
      setError('New PIN must be 4 to 6 digits.');
      return;
    }
    setBusyId(userId);
    setError('');
    setNotice('');
    try {
      const updated = await updateUser(userId, { pin: resetPinValue.trim() });
      setResetUserId(null);
      setResetPinValue('');
      setNotice(`PIN reset for ${updated.full_name}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to reset PIN.');
    } finally {
      setBusyId(null);
    }
  };

  const filtered = users.filter((u) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      u.username.toLowerCase().includes(q) ||
      u.full_name.toLowerCase().includes(q) ||
      u.role.toLowerCase().includes(q)
    );
  });

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
        <button type="button" className="secondary" onClick={onBack}>
          ← Back to Stages
        </button>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button type="button" className="secondary" onClick={() => void loadUsers()} disabled={loading}>
            Refresh
          </button>
          <button type="button" onClick={() => setShowAdd((v) => !v)}>
            {showAdd ? 'Close Form' : '+ Add User'}
          </button>
        </div>
      </div>

      <div
        style={{
          background: '#18362c',
          color: '#ffffff',
          borderRadius: '14px',
          padding: '16px 20px',
        }}
      >
        <div style={{ fontSize: '12px', opacity: 0.75, fontWeight: 700, letterSpacing: '0.06em' }}>04 • ADMIN</div>
        <h2 style={{ margin: '4px 0 4px', fontSize: '20px' }}>User Management</h2>
        <p style={{ margin: 0, fontSize: '13px', opacity: 0.85 }}>
          Create operators, quality engineers, supervisors, and admins, manage roles, reset PINs, or disable access.
        </p>
      </div>

      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div
          style={{
            background: '#ecfdf5',
            color: '#065f46',
            border: '1px solid #a7f3d0',
            borderRadius: '10px',
            padding: '10px 14px',
            fontSize: '14px',
          }}
        >
          {notice}
        </div>
      )}

      {showAdd && (
        <form
          onSubmit={handleCreate}
          style={{
            background: '#ffffff',
            border: '1px solid #dbe4e0',
            borderRadius: '14px',
            padding: '16px',
            display: 'grid',
            gap: '12px',
          }}
        >
          <h3 style={{ margin: 0, fontSize: '16px', color: '#18362c' }}>Create New User</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '12px' }}>
            <label style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
              Full Name
              <input
                type="text"
                placeholder="e.g. Ravi Kumar"
                value={newFullName}
                onChange={(e) => setNewFullName(e.target.value)}
                disabled={creating}
              />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
              Username
              <input
                type="text"
                placeholder="e.g. op_ravi"
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                disabled={creating}
              />
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
              Role
              <select value={newRole} onChange={(e) => setNewRole(e.target.value as UserRole)} disabled={creating}>
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {formatRoleLabel(r)}
                  </option>
                ))}
              </select>
            </label>
            <label style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '13px', fontWeight: 600 }}>
              PIN (4–6 digits)
              <input
                type="password"
                inputMode="numeric"
                maxLength={6}
                placeholder="e.g. 1234"
                value={newPin}
                onChange={(e) => setNewPin(e.target.value.replace(/\D/g, '').slice(0, 6))}
                disabled={creating}
              />
            </label>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
            <button type="button" className="secondary" onClick={() => setShowAdd(false)} disabled={creating}>
              Cancel
            </button>
            <button type="submit" disabled={creating}>
              {creating ? 'Creating...' : 'Create User'}
            </button>
          </div>
        </form>
      )}

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '10px', flexWrap: 'wrap' }}>
        <input
          type="search"
          placeholder="Search by name, username, or role..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ flex: '1 1 220px', maxWidth: '360px' }}
        />
        <span style={{ fontSize: '13px', color: '#5b6e65' }}>
          Showing {filtered.length} of {users.length} users
        </span>
      </div>

      {loading ? (
        <div style={{ padding: '24px', textAlign: 'center', color: '#5b6e65' }}>Loading users...</div>
      ) : filtered.length === 0 ? (
        <div style={{ padding: '24px', textAlign: 'center', color: '#5b6e65' }}>No matching users found.</div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          {filtered.map((u) => {
            const isSelf = u.id === currentUser.id;
            const isBusy = busyId === u.id;
            return (
              <div
                key={u.id}
                style={{
                  background: '#ffffff',
                  border: '1px solid #dbe4e0',
                  borderRadius: '12px',
                  padding: '14px 16px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '10px',
                  opacity: u.is_active ? 1 : 0.72,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '15px', color: '#18362c' }}>{u.full_name}</strong>
                      <span style={{ fontSize: '13px', color: '#5b6e65' }}>@{u.username}</span>
                      {isSelf && (
                        <span
                          style={{
                            fontSize: '11px',
                            fontWeight: 700,
                            padding: '2px 8px',
                            borderRadius: '999px',
                            background: '#e0f2fe',
                            color: '#0369a1',
                          }}
                        >
                          You
                        </span>
                      )}
                      <span
                        style={{
                          fontSize: '11px',
                          fontWeight: 700,
                          padding: '2px 8px',
                          borderRadius: '999px',
                          background: u.is_active ? '#dcfce7' : '#fee2e2',
                          color: u.is_active ? '#166534' : '#991b1b',
                        }}
                      >
                        {u.is_active ? 'Active' : 'Disabled'}
                      </span>
                    </div>
                    <div style={{ fontSize: '12px', color: '#64748b', marginTop: '4px' }}>
                      Last login: {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : 'Never'}
                    </div>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <select
                      aria-label={`Role for ${u.username}`}
                      value={u.role}
                      disabled={isSelf || isBusy}
                      onChange={(e) => void handleRoleChange(u, e.target.value as UserRole)}
                      style={{ padding: '6px 10px', borderRadius: '8px', border: '1px solid #cbd5e1', fontSize: '13px' }}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {formatRoleLabel(r)}
                        </option>
                      ))}
                    </select>

                    <button
                      type="button"
                      className="secondary"
                      disabled={isBusy}
                      onClick={() => {
                        setResetUserId(resetUserId === u.id ? null : u.id);
                        setResetPinValue('');
                      }}
                    >
                      Reset PIN
                    </button>

                    <button
                      type="button"
                      className="secondary"
                      disabled={isSelf || isBusy}
                      onClick={() => void handleToggleActive(u)}
                    >
                      {u.is_active ? 'Disable' : 'Enable'}
                    </button>
                  </div>
                </div>

                {resetUserId === u.id && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', paddingTop: '6px', borderTop: '1px solid #eef2f0' }}>
                    <input
                      type="password"
                      inputMode="numeric"
                      maxLength={6}
                      placeholder="New 4–6 digit PIN"
                      value={resetPinValue}
                      onChange={(e) => setResetPinValue(e.target.value.replace(/\D/g, '').slice(0, 6))}
                      style={{ maxWidth: '180px' }}
                    />
                    <button type="button" disabled={isBusy} onClick={() => void handleResetPin(u.id)}>
                      Save PIN
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => {
                        setResetUserId(null);
                        setResetPinValue('');
                      }}
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
