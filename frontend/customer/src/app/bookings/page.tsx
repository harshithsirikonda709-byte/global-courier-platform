'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { apiRequest } from '@/lib/api';

interface Booking {
  id: string;
  tracking_number: string;
  status: string;
  pickup: {
    name: string;
    city: string;
    state: string;
    address_line_1: string;
  };
  receiver: {
    name: string;
    city: string;
    state: string;
    address_line_1: string;
  };
  estimated_price: number | null;
  created_at: string;
}

interface BookingListResponse {
  items: Booking[];
  total: number;
}

export default function BookingsPage() {
  const router = useRouter();

  const [bookings, setBookings] = useState<Booking[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');
  const [cancellingId, setCancellingId] = useState<string | null>(null);

  async function loadBookings() {
    const token = localStorage.getItem('customer_access_token');

    if (!token) {
      router.replace('/');
      return;
    }

    try {
      const data: BookingListResponse = await apiRequest(
        '/bookings',
        {},
        token
      );

      setBookings(data.items || []);
      setMessage('');
    } catch (error) {
      setMessage(
        error instanceof Error ? error.message : 'Unable to load bookings.'
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadBookings();
    }, 0);

    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function cancelBooking(bookingId: string) {
    const confirmed = window.confirm(
      'Are you sure you want to cancel this booking?'
    );

    if (!confirmed) return;

    const token = localStorage.getItem('customer_access_token');

    if (!token) {
      router.replace('/');
      return;
    }

    setCancellingId(bookingId);
    setMessage('');

    try {
      await apiRequest(
        `/bookings/${bookingId}/cancel`,
        { method: 'POST' },
        token
      );

      setMessage('Booking cancelled successfully!');
      await loadBookings();
    } catch (error) {
      setMessage(
        error instanceof Error ? error.message : 'Unable to cancel booking.'
      );
    } finally {
      setCancellingId(null);
    }
  }

  if (loading) {
    return (
      <p className="p-10 text-center text-lg">
        Loading your bookings...
      </p>
    );
  }

  return (
    <main className="min-h-screen bg-slate-100 p-6">
      <div className="mx-auto max-w-5xl">
        <div className="mb-6 rounded-2xl bg-[#0B1F3A] p-6 text-white">
          <h1 className="text-3xl font-bold">My Bookings</h1>
          <p className="mt-2 text-slate-200">
            View and manage your courier bookings.
          </p>
        </div>

        <div className="mb-6 flex items-center justify-between rounded-xl bg-white p-5 shadow">
          <div>
            <p className="text-sm text-slate-500">Total Bookings</p>
            <p className="text-3xl font-bold text-slate-900">
              {bookings.length}
            </p>
          </div>

          <button
            type="button"
            onClick={() => {
              setLoading(true);
              void loadBookings();
            }}
            className="rounded-lg bg-blue-600 px-5 py-2 font-semibold text-white hover:bg-blue-700"
          >
            Refresh
          </button>
        </div>

        {message && (
          <div className="mb-5 rounded-lg bg-blue-50 p-4 text-blue-700">
            {message}
          </div>
        )}

        {bookings.length === 0 ? (
          <div className="rounded-xl bg-white p-10 text-center shadow">
            <h2 className="text-xl font-bold text-slate-800">
              No bookings yet
            </h2>
            <p className="mt-2 text-slate-500">
              Your courier bookings will appear here.
            </p>
          </div>
        ) : (
          <div className="space-y-5">
            {bookings.map((booking) => (
              <div
                key={booking.id}
                className="rounded-xl bg-white p-6 shadow"
              >
                <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-4">
                  <div>
                    <p className="text-sm text-slate-500">
                      Tracking Number
                    </p>
                    <h2 className="text-lg font-bold text-blue-700">
                      {booking.tracking_number}
                    </h2>
                  </div>

                  <span className="rounded-full bg-blue-100 px-4 py-2 text-sm font-semibold text-blue-800">
                    {booking.status.replaceAll('_', ' ')}
                  </span>
                </div>

                <div className="grid gap-5 py-5 md:grid-cols-2">
                  <div>
                    <h3 className="mb-2 font-bold text-slate-800">
                      Pickup Details
                    </h3>
                    <p className="text-slate-600">{booking.pickup.name}</p>
                    <p className="text-sm text-slate-500">
                      {booking.pickup.address_line_1}
                    </p>
                    <p className="text-sm text-slate-500">
                      {booking.pickup.city}, {booking.pickup.state}
                    </p>
                  </div>

                  <div>
                    <h3 className="mb-2 font-bold text-slate-800">
                      Receiver Details
                    </h3>
                    <p className="text-slate-600">{booking.receiver.name}</p>
                    <p className="text-sm text-slate-500">
                      {booking.receiver.address_line_1}
                    </p>
                    <p className="text-sm text-slate-500">
                      {booking.receiver.city}, {booking.receiver.state}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
                  <div>
                    <p className="text-sm text-slate-500">
                      Estimated Price
                    </p>
                    <p className="text-lg font-bold text-slate-900">
                      {booking.estimated_price !== null
                        ? `₹${booking.estimated_price.toFixed(2)}`
                        : 'Not available'}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-3">
                    <button
                      type="button"
                      onClick={() => {
                        // eslint-disable-next-line @next/next/no-location-assign-relative-destination
                        window.location.assign(`/tracking/${booking.id}`);
                      }}
                      className="rounded-lg bg-blue-600 px-5 py-2 font-semibold text-white hover:bg-blue-700"
                    >
                      Track Details
                    </button>

                    {booking.status.toUpperCase() === 'PENDING_PICKUP' && (
                      <button
                        type="button"
                        onClick={() => cancelBooking(booking.id)}
                        disabled={cancellingId === booking.id}
                        className="rounded-lg bg-red-600 px-5 py-2 font-semibold text-white hover:bg-red-700 disabled:opacity-50"
                      >
                        {cancellingId === booking.id
                          ? 'Cancelling...'
                          : 'Cancel Booking'}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        <Link
          href="/dashboard"
          className="mt-6 inline-block text-blue-600 underline"
        >
          Back to Dashboard
        </Link>
      </div>
    </main>
  );
}
