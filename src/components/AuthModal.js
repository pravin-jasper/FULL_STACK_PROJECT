import React, { useState } from 'react';
import { Fingerprint, KeyRound, Shield, Truck, User as UserIcon, X } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest } from '../services/api';

function bufferToBase64Url(buf) {
  const bytes = new Uint8Array(buf);
  let binary = '';
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=/g, '');
}

function base64UrlToBuffer(str) {
  let b64 = str.replace(/-/g, '+').replace(/_/g, '/');
  while (b64.length % 4) b64 += '=';
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

export const AuthModal = () => {
  const { authModalOpen, setAuthModalOpen, loginWithSession, switchSandboxRole, notifyToast, pendingReferralCode } =
    useApp();
  const [tab, setTab] = useState('login');
  const [loading, setLoading] = useState(false);

  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');

  const [regForm, setRegForm] = useState({
    full_name: '',
    email: '',
    phone: '',
    password: '',
    confirm_password: '',
    referral_code: pendingReferralCode || '',
  });

  const [forgotEmail, setForgotEmail] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [tokenIssued, setTokenIssued] = useState(null);

  if (!authModalOpen) return null;

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await apiRequest('/api/accounts/login/', {
        method: 'POST',
        body: JSON.stringify({ email: loginEmail, password: loginPassword }),
      });
      loginWithSession(res.access, res.refresh, res.user);
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Login failed', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await apiRequest('/api/accounts/register/', {
        method: 'POST',
        body: JSON.stringify({
          ...regForm,
          referral_code: regForm.referral_code || pendingReferralCode || undefined,
        }),
      });
      loginWithSession(res.access, res.refresh, res.user);
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Registration failed', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handlePasskeyLogin = async () => {
    if (!window.PublicKeyCredential || !navigator.credentials) {
      notifyToast('WebAuthn Passkeys are not supported in this browser context.', 'error');
      return;
    }
    setLoading(true);
    try {
      const opts = await apiRequest('/api/biometric/login/options/', {
        method: 'POST',
        body: JSON.stringify({ email: loginEmail || undefined }),
      });

      const assertion = await navigator.credentials.get({
        publicKey: {
          challenge: base64UrlToBuffer(opts.challenge),
          allowCredentials: opts.allowCredentials.map((c) => ({
            type: 'public-key',
            id: base64UrlToBuffer(c.id),
          })),
          userVerification: 'preferred',
          timeout: 60000,
        },
      });

      if (!assertion) throw new Error('Passkey authentication cancelled.');
      const resp = assertion.response;
      const verified = await apiRequest('/api/biometric/login/verify/', {
        method: 'POST',
        body: JSON.stringify({
          challenge: opts.challenge,
          credential_id: bufferToBase64Url(assertion.rawId),
          client_data_json: bufferToBase64Url(resp.clientDataJSON),
          authenticator_data: bufferToBase64Url(resp.authenticatorData),
          signature: bufferToBase64Url(resp.signature),
        }),
      });
      loginWithSession(verified.access, verified.refresh, verified.user);
    } catch (err) {
      notifyToast(
        err instanceof Error
          ? err.message
          : 'No registered passkey found for this origin. Register a passkey inside Profile first.',
        'error',
      );
    } finally {
      setLoading(false);
    }
  };

  const handleRequestReset = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await apiRequest('/api/accounts/forgot-password/', {
        method: 'POST',
        body: JSON.stringify({ email: forgotEmail }),
      });
      notifyToast(res.message, 'info');
      if (res.preview_reset_token) {
        setTokenIssued(res.preview_reset_token);
        setResetToken(res.preview_reset_token);
      }
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Request failed', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleCompleteReset = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      await apiRequest('/api/accounts/reset-password/', {
        method: 'POST',
        body: JSON.stringify({ token: resetToken, new_password: newPassword }),
      });
      notifyToast('Password updated! Please sign in.', 'success');
      setTab('login');
      setTokenIssued(null);
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Reset failed', 'error');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#263238]/60 p-4 backdrop-blur-xs">
      <div className="relative w-full max-w-md rounded-3xl bg-[#FFF8ED] p-6 shadow-2xl sm:p-8">
        <button
          type="button"
          aria-label="Close authentication modal"
          onClick={() => setAuthModalOpen(false)}
          className="absolute right-4 top-4 flex h-9 w-9 items-center justify-center rounded-full bg-white text-[#263238]"
        >
          <X className="h-4 w-4" />
        </button>

        <h2 className="font-display text-2xl font-bold text-[#263238]">
          {tab === 'login' ? 'Welcome Back' : tab === 'register' ? 'Create Account' : 'Reset Password'}
        </h2>
        <p className="mt-1 text-xs text-[#263238]/70">
          Secure JWT &amp; WebAuthn Passkey authentication for Customer, Admin, and Delivery portals.
        </p>

        {/* Tabs */}
        <div className="mt-4 flex gap-1 rounded-xl bg-white p-1 border border-[#263238]/10">
          {[
            { id: 'login', label: 'Sign In' },
            { id: 'register', label: 'Register' },
            { id: 'forgot', label: 'Reset Password' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`flex-1 rounded-lg py-2 text-xs font-semibold transition-colors ${
                tab === t.id ? 'bg-[#2E8B57] text-white' : 'text-[#263238]/70 hover:text-[#263238]'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab === 'login' && (
          <form onSubmit={handleLogin} className="mt-5 space-y-3">
            <input
              type="email"
              required
              placeholder="Email address"
              value={loginEmail}
              onChange={(e) => setLoginEmail(e.target.value)}
              className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-sm focus:border-[#2E8B57] focus:outline-none"
            />
            <input
              type="password"
              required
              placeholder="Password"
              value={loginPassword}
              onChange={(e) => setLoginPassword(e.target.value)}
              className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-sm focus:border-[#2E8B57] focus:outline-none"
            />
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-xl bg-[#2E8B57] py-3 text-sm font-semibold text-white hover:bg-[#247246] disabled:opacity-50"
            >
              {loading ? 'Signing in...' : 'Sign In'}
            </button>

            <button
              type="button"
              onClick={handlePasskeyLogin}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#263238]/15 bg-white py-2.5 text-xs font-semibold text-[#263238] hover:border-[#2E8B57]"
            >
              <Fingerprint className="h-4 w-4 text-[#2E8B57]" /> Sign In with Biometric Passkey
            </button>
          </form>
        )}

        {tab === 'register' && (
          <form onSubmit={handleRegister} className="mt-5 space-y-2.5">
            <input
              required
              placeholder="Full Name"
              value={regForm.full_name}
              onChange={(e) => setRegForm({ ...regForm, full_name: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-sm"
            />
            <input
              type="email"
              required
              placeholder="Email Address"
              value={regForm.email}
              onChange={(e) => setRegForm({ ...regForm, email: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-sm"
            />
            <input
              required
              placeholder="Phone Number (+91...)"
              value={regForm.phone}
              onChange={(e) => setRegForm({ ...regForm, phone: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-sm"
            />
            <input
              type="password"
              required
              minLength={8}
              placeholder="Password (8+ characters)"
              value={regForm.password}
              onChange={(e) => setRegForm({ ...regForm, password: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-sm"
            />
            <input
              type="password"
              required
              minLength={8}
              placeholder="Confirm Password"
              value={regForm.confirm_password}
              onChange={(e) => setRegForm({ ...regForm, confirm_password: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-sm"
            />
            <input
              placeholder="Referral Code (optional, e.g. ANAN101)"
              value={regForm.referral_code}
              onChange={(e) => setRegForm({ ...regForm, referral_code: e.target.value.toUpperCase() })}
              className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2 text-xs font-mono uppercase"
            />
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-xl bg-[#2E8B57] py-3 text-sm font-semibold text-white hover:bg-[#247246]"
            >
              {loading ? 'Creating Account...' : 'Create Customer Account'}
            </button>
          </form>
        )}

        {tab === 'forgot' && (
          <div className="mt-5 space-y-4">
            <form onSubmit={handleRequestReset} className="space-y-2.5">
              <input
                type="email"
                required
                placeholder="Account email address"
                value={forgotEmail}
                onChange={(e) => setForgotEmail(e.target.value)}
                className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-sm"
              />
              <button
                type="submit"
                disabled={loading}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#263238] py-2.5 text-xs font-semibold text-white"
              >
                <KeyRound className="h-3.5 w-3.5" /> Request 15-min Reset Token
              </button>
            </form>

            {tokenIssued && (
              <div className="rounded-xl bg-white p-3 text-xs border border-[#2E8B57]/30">
                <p className="font-semibold text-[#2E8B57]">Local Sandbox Reset Token Generated:</p>
                <p className="mt-1 break-all font-mono text-[11px] text-[#263238]">{tokenIssued}</p>
              </div>
            )}

            <form onSubmit={handleCompleteReset} className="space-y-2.5 border-t border-[#263238]/10 pt-3">
              <input
                required
                placeholder="Paste Reset Token"
                value={resetToken}
                onChange={(e) => setResetToken(e.target.value)}
                className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2 text-xs font-mono"
              />
              <input
                type="password"
                required
                minLength={8}
                placeholder="New Password (8+ chars)"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2 text-xs"
              />
              <button
                type="submit"
                disabled={loading}
                className="w-full rounded-xl bg-[#FF8C42] py-2.5 text-xs font-semibold text-white"
              >
                Update Password
              </button>
            </form>
          </div>
        )}

        {/* Role Portal Quick Sandbox Access (Server-issued JWT, no client passwords) */}
        <div className="mt-6 border-t border-[#263238]/10 pt-4">
          <p className="text-[11px] font-semibold text-[#263238]/65">
            Instant Portal Testing (Server-Issued Sandbox Session)
          </p>
          <div className="mt-2.5 grid grid-cols-3 gap-2">
            <button
              type="button"
              onClick={() => switchSandboxRole('customer')}
              className="flex flex-col items-center gap-1 rounded-xl border border-[#263238]/12 bg-white py-2.5 text-[11px] font-semibold text-[#263238] hover:border-[#2E8B57]"
            >
              <UserIcon className="h-4 w-4 text-[#2E8B57]" />
              Customer
            </button>
            <button
              type="button"
              onClick={() => switchSandboxRole('admin')}
              className="flex flex-col items-center gap-1 rounded-xl border border-[#263238]/12 bg-white py-2.5 text-[11px] font-semibold text-[#263238] hover:border-[#2E8B57]"
            >
              <Shield className="h-4 w-4 text-[#263238]" />
              Admin
            </button>
            <button
              type="button"
              onClick={() => switchSandboxRole('delivery')}
              className="flex flex-col items-center gap-1 rounded-xl border border-[#263238]/12 bg-white py-2.5 text-[11px] font-semibold text-[#263238] hover:border-[#FF8C42]"
            >
              <Truck className="h-4 w-4 text-[#FF8C42]" />
              Rider
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
