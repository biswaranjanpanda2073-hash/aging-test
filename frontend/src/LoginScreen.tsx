import { useState, type FormEvent } from 'react';
import { loginWithPin, ApiError } from './api';
import { saveAuthSession } from './authStore';
import type { AuthUser } from './types';

interface LoginScreenProps {
  onSuccess: (user: AuthUser) => void;
}

export function LoginScreen({ onSuccess }: LoginScreenProps) {
  const [username, setUsername] = useState('');
  const [pin, setPin] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const uname = username.trim();
    const cleanedPin = pin.trim();
    if (!uname) {
      setError('Enter your username.');
      return;
    }
    if (!/^\d{4,6}$/.test(cleanedPin)) {
      setError('PIN must be 4 to 6 digits.');
      return;
    }

    setBusy(true);
    setError('');
    try {
      const { token, user } = await loginWithPin(uname, cleanedPin);
      saveAuthSession(token, user);
      onSuccess(user);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError('Unable to reach server. Connect to internet to sign in.');
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: '#f5f7f6',
        padding: '20px',
      }}
    >
      <div
        style={{
          width: '100%',
          maxWidth: '400px',
          background: '#ffffff',
          borderRadius: '18px',
          padding: '28px 24px',
          boxShadow: '0 10px 30px rgba(24, 54, 44, 0.08)',
          border: '1px solid #e2e8e5',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '18px' }}>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              width: '36px',
              height: '36px',
              borderRadius: '10px',
              background: '#a3e635',
              color: '#18362c',
              fontWeight: 800,
              fontSize: '18px',
            }}
          >
            t.
          </span>
          <div>
            <div style={{ fontSize: '12px', fontWeight: 700, letterSpacing: '0.08em', color: '#4b6358' }}>
              TOHANDS QC
            </div>
            <h1 style={{ margin: 0, fontSize: '20px', color: '#18362c' }}>Production Aging Test</h1>
          </div>
        </div>

        <p style={{ margin: '0 0 18px', fontSize: '14px', color: '#5b6e65' }}>
          Sign in with your username and 4–6 digit PIN to continue.
        </p>

        {error && (
          <div
            role="alert"
            style={{
              background: '#fef2f2',
              color: '#b91c1c',
              border: '1px solid #fecaca',
              borderRadius: '10px',
              padding: '10px 12px',
              fontSize: '13px',
              marginBottom: '14px',
            }}
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '13px', fontWeight: 600, color: '#18362c' }}>
            Username
            <input
              type="text"
              autoComplete="username"
              autoCapitalize="none"
              placeholder="e.g. admin or op1"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={busy}
              style={{
                padding: '12px 14px',
                borderRadius: '10px',
                border: '1px solid #cbd5e1',
                fontSize: '16px',
              }}
            />
          </label>

          <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '13px', fontWeight: 600, color: '#18362c' }}>
            4–6 Digit PIN
            <input
              type="password"
              inputMode="numeric"
              pattern="\d{4,6}"
              maxLength={6}
              autoComplete="current-password"
              placeholder="••••"
              value={pin}
              onChange={(e) => setPin(e.target.value.replace(/\D/g, '').slice(0, 6))}
              disabled={busy}
              style={{
                padding: '12px 14px',
                borderRadius: '10px',
                border: '1px solid #cbd5e1',
                fontSize: '18px',
                letterSpacing: '0.25em',
              }}
            />
          </label>

          <button
            type="submit"
            disabled={busy}
            style={{
              marginTop: '6px',
              padding: '13px 16px',
              borderRadius: '12px',
              border: 'none',
              background: busy ? '#94a3b8' : '#18362c',
              color: '#ffffff',
              fontSize: '15px',
              fontWeight: 700,
              cursor: busy ? 'not-allowed' : 'pointer',
            }}
          >
            {busy ? 'Signing in...' : 'Sign In'}
          </button>
        </form>
      </div>
    </div>
  );
}
