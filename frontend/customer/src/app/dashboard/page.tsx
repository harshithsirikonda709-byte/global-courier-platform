'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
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

interface Booking {
  id: string;
  tracking_number: string;
  status: string;
  pickup?: {
    city?: string;
    country?: string;
  };
  receiver?: {
    city?: string;
    country?: string;
  };
  estimated_price?: number;
  created_at?: string;
}

interface BookingResponse {
  items: Booking[];
  total: number;
}

export default function CustomerDashboard() {
  const router = useRouter();

  const [profile, setProfile] = useState<CustomerProfile | null>(null);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [totalBookings, setTotalBookings] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    async function loadDashboard() {
      const token = localStorage.getItem('customer_access_token');

      if (!token) {
        router.replace('/');
        return;
      }

      try {
        const [profileData, bookingData] = await Promise.all([
          apiRequest('/customers/me', {}, token),
          apiRequest('/bookings', {}, token),
        ]);

        setProfile(profileData);

        const result = bookingData as BookingResponse;
        const bookingItems = Array.isArray(result.items)
          ? result.items
          : [];

        setBookings(bookingItems);
        setTotalBookings(result.total ?? bookingItems.length);
      } catch (error) {
        const errorMessage =
          error instanceof Error
            ? error.message
            : 'Unable to load dashboard.';

        if (
          errorMessage.toLowerCase().includes('token') ||
          errorMessage.toLowerCase().includes('unauthorized') ||
          errorMessage.toLowerCase().includes('401') ||
          errorMessage.toLowerCase().includes('expired')
        ) {
          localStorage.removeItem('customer_access_token');
          router.replace('/');
          return;
        }

        setMessage(errorMessage);
      } finally {
        setLoading(false);
      }
    }

    loadDashboard();
  }, [router]);

  function handleLogout() {
    localStorage.removeItem('customer_access_token');
    router.replace('/');
  }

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
      handleLogout();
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
        error instanceof Error
          ? error.message
          : 'Unable to update profile.'
      );
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <p className="p-10 text-center">
        Loading your dashboard...
      </p>
    );
  }

  if (!profile) {
    return (
      <div className="min-h-screen p-10 text-center">
        <h1 className="text-2xl font-bold">
          Customer Dashboard
        </h1>

        <p className="mt-4 text-red-600">{message}</p>

        <Link
          href="/"
          className="mt-4 inline-block text-blue-600 underline"
        >
          Return to Home
        </Link>
      </div>
    );
  }

  const pendingBookings = bookings.filter((booking) =>
    booking.status.toUpperCase().includes('PENDING')
  ).length;

  const completedBookings = bookings.filter((booking) => {
    const status = booking.status.toUpperCase();
    return status.includes('DELIVERED') || status.includes('COMPLETED');
  }).length;

  const cancelledBookings = bookings.filter((booking) =>
    booking.status.toUpperCase().includes('CANCELLED')
  ).length;

  const recentBookings = [...bookings]
    .sort(
      (a, b) =>
        new Date(b.created_at || 0).getTime() -
        new Date(a.created_at || 0).getTime()
    )
    .slice(0, 5);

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

  const statistics = [
    { title: 'Total Bookings', value: totalBookings },
    { title: 'Pending Bookings', value: pendingBookings },
    { title: 'Completed Bookings', value: completedBookings },
    { title: 'Cancelled Bookings', value: cancelledBookings },
  ];

  return (
    <main className="min-h-screen bg-slate-100 p-6">
      <div className="mx-auto max-w-5xl">

        {/* Dashboard Header */}
        <div className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-[#0B1F3A] p-6 text-white">
          <div>
            <h1 className="text-3xl font-bold">
              Customer Dashboard
            </h1>

            <p className="mt-2 text-slate-200">
              Welcome, {profile.full_name}!
            </p>
          </div>

          <button
            onClick={handleLogout}
            className="rounded-lg bg-red-600 px-5 py-3 font-bold text-white hover:bg-red-700"
          >
            Logout
          </button>
        </div>

        {/* Booking Statistics */}
        <section className="mb-6">
          <h2 className="mb-4 text-xl font-bold text-slate-800">
            Booking Overview
          </h2>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {statistics.map((stat) => (
              <div
                key={stat.title}
                className="rounded-xl bg-white p-5 shadow"
              >
                <p className="text-sm font-medium text-slate-500">
                  {stat.title}
                </p>

                <p className="mt-2 text-3xl font-bold text-[#0B1F3A]">
                  {stat.value}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Recent Bookings */}
        <section className="mb-6 rounded-2xl bg-white p-6 shadow">
          <h2 className="mb-4 text-xl font-bold text-slate-800">
            Recent Bookings
          </h2>

          {recentBookings.length === 0 ? (
            <p className="text-slate-500">
              No bookings found. Create your first courier booking!
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b text-slate-500">
                    <th className="p-3">Tracking Number</th>
                    <th className="p-3">Destination</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Estimated Price</th>
                  </tr>
                </thead>

                <tbody>
                  {recentBookings.map((booking) => (
                    <tr key={booking.id} className="border-b">

                      {/* Clickable Tracking Number */}
                      <td className="p-3 font-semibold text-blue-700">
                        <Link
                          href={`/tracking/${booking.id}`}
                          className="underline hover:text-blue-900"
                        >
                          {booking.tracking_number}
                        </Link>
                      </td>

                      <td className="p-3">
                        {booking.receiver?.city || 'Not available'},
                        {' '}
                        {booking.receiver?.country || ''}
                      </td>

                      <td className="p-3">
                        <span className="rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-800">
                          {booking.status}
                        </span>
                      </td>

                      <td className="p-3">
                        {booking.estimated_price != null
                          ? booking.estimated_price
                          : 'Not available'}
                      </td>

                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Customer Profile */}
        <form
          onSubmit={handleSave}
          className="space-y-5 rounded-2xl bg-white p-6 shadow"
        >
          <div>
            <h2 className="text-xl font-bold text-slate-800">
              My Profile
            </h2>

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

          <Link
            href="/"
            className="block text-center text-sm text-blue-600 underline"
          >
            Back to Home
          </Link>
        </form>

      </div>
    </main>
  );
}