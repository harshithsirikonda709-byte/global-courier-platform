'use client';

import React, { useEffect, useState } from 'react';
import { apiRequest } from '@/lib/api';

interface CustomerProfile {
  user_id: string;
  email: string;
  full_name: string;
  phone: string | null;
  address_line_1: string | null;
  address_line_2: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  country: string;
}

export default function CustomerDashboard() {
  const [profile, setProfile] = useState<CustomerProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    async function loadProfile() {
      const token = localStorage.getItem('customer_access_token');

      if (!token) {
        setMessage('Please log in first.');
        setLoading(false);
        return;
      }

      try {
        const data = await apiRequest('/customers/me', {}, token);
        setProfile(data);
      } catch (error) {
        setMessage(
          error instanceof Error ? error.message : 'Unable to load profile.'
        );
      } finally {
        setLoading(false);
      }
    }

    loadProfile();
  }, []);

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const { name, value } = e.target;

    setProfile((previous) =>
      previous ? { ...previous, [name]: value } : previous
    );
  }

  async function handleSave(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();

    const token = localStorage.getItem('customer_access_token');

    if (!token || !profile) {
      setMessage('Please log in first.');
      return;
    }

    setSaving(true);
    setMessage('');

    try {
      const updated = await apiRequest(
        '/customers/me',
        {
          method: 'PUT',
          body: JSON.stringify({
            full_name: profile.full_name,
            phone: profile.phone,
            address_line_1: profile.address_line_1,
            address_line_2: profile.address_line_2,
            city: profile.city,
            state: profile.state,
            postal_code: profile.postal_code,
            country: profile.country,
          }),
        },
        token
      );

      setProfile(updated);
      setMessage('Profile updated successfully!');
    } catch (error) {
      setMessage(
        error instanceof Error ? error.message : 'Unable to update profile.'
      );
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return <p className="p-10 text-center">Loading your profile...</p>;
  }

  if (!profile) {
    return (
      <div className="min-h-screen p-10 text-center">
        <h1 className="text-2xl font-bold">Customer Dashboard</h1>
        <p className="mt-4 text-red-600">{message}</p>
        <a href="/" className="mt-4 inline-block text-blue-600 underline">
          Return to Home
        </a>
      </div>
    );
  }

  const fields = [
    { name: 'full_name', label: 'Full Name' },
    { name: 'phone', label: 'Phone Number' },
    { name: 'address_line_1', label: 'Address Line 1' },
    { name: 'address_line_2', label: 'Address Line 2' },
    { name: 'city', label: 'City' },
    { name: 'state', label: 'State' },
    { name: 'postal_code', label: 'Postal Code' },
    { name: 'country', label: 'Country' },
  ];

  return (
    <main className="min-h-screen bg-slate-100 p-6">
      <div className="mx-auto max-w-3xl">
        <div className="mb-6 rounded-2xl bg-[#0B1F3A] p-6 text-white">
          <h1 className="text-3xl font-bold">Customer Dashboard</h1>
          <p className="mt-2 text-slate-200">
            Manage your Global Courier customer profile.
          </p>
        </div>

        <form
          onSubmit={handleSave}
          className="space-y-5 rounded-2xl bg-white p-6 shadow"
        >
          <div>
            <h2 className="text-xl font-bold text-slate-800">My Profile</h2>
            <p className="mt-1 text-sm text-slate-500">
              Your registered email: {profile.email}
            </p>
          </div>

          {fields.map((field) => (
            <div key={field.name}>
              <label className="mb-2 block text-sm font-semibold text-slate-700">
                {field.label}
              </label>

              <input
                type="text"
                name={field.name}
                value={
                  (profile[field.name as keyof CustomerProfile] as string) || ''
                }
                onChange={handleChange}
                required={field.name === 'full_name'}
                className="w-full rounded-lg border border-slate-300 px-4 py-3 text-slate-900 outline-none focus:border-blue-600"
              />
            </div>
          ))}

          {message && (
            <p className="rounded-lg bg-blue-50 p-3 text-sm text-blue-700">
              {message}
            </p>
          )}

          <button
            type="submit"
            disabled={saving}
            className="w-full rounded-lg bg-[#0B1F3A] px-6 py-3 font-bold text-white hover:bg-[#132d52] disabled:opacity-50"
          >
            {saving ? 'Saving...' : 'Save Profile'}
          </button>

          <a
            href="/"
            className="block text-center text-sm text-blue-600 underline"
          >
            Back to Home
          </a>
        </form>
      </div>
    </main>
  );
}