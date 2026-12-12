'use client';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import { X, Lock, Mail, AlertCircle, User, Phone } from 'lucide-react';
import { apiRequest } from '@/lib/api';

interface AuthReadyModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export default function AuthReadyModal({
  isOpen,
  onClose,
}: AuthReadyModalProps) {
  const router = useRouter();

  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [loading, setLoading] = useState(false);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError('');
    setMessage('');

    const trimmedEmail = email.trim();
    const trimmedName = fullName.trim();
    const trimmedPhone = phone.trim();

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setError('Please enter a valid email address.');
      return;
    }

    if (password.length < 8 || password.length > 72) {
      setError('Password must contain 8 to 72 characters.');
      return;
    }

    if (mode === 'register') {
      if (trimmedName.length < 2 || trimmedName.length > 120) {
        setError('Full name must contain 2 to 120 characters.');
        return;
      }

      if (trimmedPhone.length > 20) {
        setError('Phone number cannot exceed 20 characters.');
        return;
      }
    }

    setLoading(true);

    try {
      if (mode === 'register') {
        const data = await apiRequest('/auth/register', {
          method: 'POST',
          body: JSON.stringify({
            full_name: trimmedName,
            email: trimmedEmail,
            password,
            phone: trimmedPhone || null,
          }),
        });

        if (data.access_token) {
          localStorage.setItem('customer_access_token', data.access_token);
          onClose();
          router.replace('/dashboard');
          return;
        }

        if (data.confirmation_required) {
          setMessage(
            data.message ||
              'Registration successful. Please confirm your email before logging in.'
          );
          setMode('login');
          setPassword('');
          return;
        }

        throw new Error(
          'Registration response did not contain a valid session.'
        );
      } else {
        const data = await apiRequest('/auth/login', {
          method: 'POST',
          body: JSON.stringify({
            email: trimmedEmail,
            password,
          }),
        });

        if (!data.access_token) {
          throw new Error('Login response did not contain an access token.');
        }

        localStorage.setItem('customer_access_token', data.access_token);
        onClose();
        router.replace('/dashboard');
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Something went wrong. Please try again.'
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="customer-login-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-sm"
    >
      <div className="relative w-full max-w-md rounded-3xl bg-white shadow-2xl border border-slate-200 overflow-hidden">
        <div className="bg-[#0B1F3A] px-6 py-5 text-white flex items-center justify-between">
          <div>
            <span className="text-[11px] font-bold uppercase tracking-wider text-orange-400">
              Customer Portal Access
            </span>

            <h3 id="customer-login-title" className="text-lg font-extrabold">
              {mode === 'login'
                ? 'Sign In to Global Courier'
                : 'Create Customer Account'}
            </h3>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close login modal"
            className="p-2 rounded-xl text-slate-300 hover:text-white hover:bg-white/10"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} noValidate className="p-6 space-y-4">
          {error && (
            <div className="flex items-center gap-2 p-3 rounded-xl bg-red-50 border border-red-200 text-xs font-medium text-red-700">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {message && (
            <div className="p-3 rounded-xl bg-green-50 border border-green-200 text-sm text-green-700">
              {message}
            </div>
          )}

          {mode === 'register' && (
            <>
              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-slate-700 mb-1.5">
                  Full Name
                </label>

                <div className="relative">
                  <User className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />

                  <input
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    minLength={2}
                    maxLength={120}
                    required
                    placeholder="Enter your full name"
                    className="w-full pl-10 pr-4 py-3 rounded-xl border border-slate-300 text-sm text-slate-900"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-slate-700 mb-1.5">
                  Phone Number (Optional)
                </label>

                <div className="relative">
                  <Phone className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />

                  <input
                    type="tel"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    maxLength={20}
                    placeholder="Enter phone number"
                    className="w-full pl-10 pr-4 py-3 rounded-xl border border-slate-300 text-sm text-slate-900"
                  />
                </div>
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-bold uppercase tracking-wider text-slate-700 mb-1.5">
              Email Address
            </label>

            <div className="relative">
              <Mail className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />

              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                placeholder="you@example.com"
                className="w-full pl-10 pr-4 py-3 rounded-xl border border-slate-300 text-sm text-slate-900"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold uppercase tracking-wider text-slate-700 mb-1.5">
              Password
            </label>

            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />

              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                minLength={8}
                maxLength={72}
                required
                placeholder="Enter your password"
                className="w-full pl-10 pr-4 py-3 rounded-xl border border-slate-300 text-sm text-slate-900"
              />
            </div>

            <p className="text-xs text-slate-500 mt-1">
              Password must contain 8–72 characters.
            </p>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full py-3.5 px-6 rounded-xl text-sm font-bold text-white bg-[#0B1F3A] hover:bg-[#132d52] disabled:opacity-60"
          >
            {loading
              ? 'Please wait...'
              : mode === 'login'
                ? 'Continue'
                : 'Create Account'}
          </button>

          <div className="text-center text-sm text-slate-600">
            {mode === 'login' ? (
              <>
                Don&apos;t have an account?{' '}
                <button
                  type="button"
                  onClick={() => {
                    setMode('register');
                    setError('');
                    setMessage('');
                  }}
                  className="font-bold text-blue-700 underline"
                >
                  Register here
                </button>
              </>
            ) : (
              <>
                Already have an account?{' '}
                <button
                  type="button"
                  onClick={() => {
                    setMode('login');
                    setError('');
                    setMessage('');
                  }}
                  className="font-bold text-blue-700 underline"
                >
                  Login here
                </button>
              </>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}