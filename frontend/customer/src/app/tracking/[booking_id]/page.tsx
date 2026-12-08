'use client';

import React, { useEffect, useState, Suspense } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { apiRequest } from '@/lib/api';

interface Booking {
  id: string;
  tracking_number: string;
  status: string;

  pickup: {
    name: string;
    phone: string;
    address_line_1: string;
    address_line_2: string;
    city: string;
    state: string;
    postal_code: string;
    country: string;
    pickup_date: string;
    pickup_time_slot: string;
  };

  receiver: {
    name: string;
    phone: string;
    email: string;
    address_line_1: string;
    address_line_2: string;
    city: string;
    state: string;
    postal_code: string;
    country: string;
  };

  parcel: {
    category: string;
    description: string;
    length_cm: number;
    width_cm: number;
    height_cm: number;
    estimated_weight_kg: number;
  };

  estimated_price: number;
  final_price: number;
  created_at: string;
  updated_at: string;
  special_instructions?: string;
}

// Detail component is now outside BookingDetailsContent.
function Detail({
  label,
  value,
}: {
  label: string;
  value: string | number | undefined | null;
}) {
  return (
    <div className="mb-3">
      <p className="text-sm text-slate-500">{label}</p>

      <p className="font-semibold text-slate-800">
        {value === null || value === undefined || value === ''
          ? 'Not available'
          : value}
      </p>
    </div>
  );
}

function BookingDetailsContent() {
  const params = useParams();
  const router = useRouter();

  const bookingId = params.booking_id as string;

  const [booking, setBooking] = useState<Booking | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');

  useEffect(() => {
    async function loadBooking() {
      const token = localStorage.getItem('customer_access_token');

      if (!token) {
        router.replace('/');
        return;
      }

      try {
        const data = await apiRequest(
          `/bookings/${encodeURIComponent(bookingId)}`,
          {},
          token
        );

        setBooking(data);
      } catch (error) {
        const errorMessage =
          error instanceof Error
            ? error.message
            : 'Unable to load booking details.';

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

    if (bookingId) {
      loadBooking();
    }
  }, [bookingId, router]);

  function formatDate(value?: string) {
    if (!value) return 'Not available';

    const date = new Date(value);

    return Number.isNaN(date.getTime())
      ? value
      : date.toLocaleString();
  }

  if (loading) {
    return (
      <p className="p-10 text-center">
        Loading booking details...
      </p>
    );
  }

  if (!booking) {
    return (
      <main className="min-h-screen bg-slate-100 p-8 text-center">
        <h1 className="text-2xl font-bold">
          Booking Details
        </h1>

        <p className="mt-4 text-red-600">
          {message || 'Booking not found.'}
        </p>

        <button
          onClick={() => router.push('/dashboard')}
          className="mt-6 rounded-lg bg-[#0B1F3A] px-5 py-3 text-white"
        >
          Back to Dashboard
        </button>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-slate-100 p-6">
      <div className="mx-auto max-w-5xl">

        <div className="mb-6 rounded-2xl bg-[#0B1F3A] p-6 text-white">
          <h1 className="text-3xl font-bold">
            Booking Details & Tracking
          </h1>

          <p className="mt-3 text-slate-200">
            Tracking Number: {booking.tracking_number}
          </p>
        </div>

        <section className="mb-6 rounded-2xl bg-white p-6 shadow">
          <h2 className="mb-3 text-xl font-bold">
            Current Booking Status
          </h2>

          <span className="inline-block rounded-full bg-blue-100 px-4 py-2 font-bold text-blue-800">
            {booking.status}
          </span>

          <p className="mt-4 text-sm text-slate-600">
            Booking Created: {formatDate(booking.created_at)}
          </p>

          <p className="mt-2 text-sm text-slate-600">
            Last Updated: {formatDate(booking.updated_at)}
          </p>
        </section>

        <div className="grid gap-6 md:grid-cols-2">

          <section className="rounded-2xl bg-white p-6 shadow">
            <h2 className="mb-4 text-xl font-bold">
              Pickup Information
            </h2>

            <Detail label="Name" value={booking.pickup?.name} />
            <Detail label="Phone" value={booking.pickup?.phone} />

            <Detail
              label="Address"
              value={[
                booking.pickup?.address_line_1,
                booking.pickup?.address_line_2,
                booking.pickup?.city,
                booking.pickup?.state,
                booking.pickup?.postal_code,
                booking.pickup?.country,
              ].filter(Boolean).join(', ')}
            />

            <Detail
              label="Pickup Date"
              value={booking.pickup?.pickup_date}
            />

            <Detail
              label="Pickup Time Slot"
              value={booking.pickup?.pickup_time_slot}
            />
          </section>

          <section className="rounded-2xl bg-white p-6 shadow">
            <h2 className="mb-4 text-xl font-bold">
              Receiver Information
            </h2>

            <Detail label="Name" value={booking.receiver?.name} />
            <Detail label="Phone" value={booking.receiver?.phone} />
            <Detail label="Email" value={booking.receiver?.email} />

            <Detail
              label="Address"
              value={[
                booking.receiver?.address_line_1,
                booking.receiver?.address_line_2,
                booking.receiver?.city,
                booking.receiver?.state,
                booking.receiver?.postal_code,
                booking.receiver?.country,
              ].filter(Boolean).join(', ')}
            />
          </section>

          <section className="rounded-2xl bg-white p-6 shadow">
            <h2 className="mb-4 text-xl font-bold">
              Parcel Information
            </h2>

            <Detail
              label="Category"
              value={booking.parcel?.category}
            />

            <Detail
              label="Description"
              value={booking.parcel?.description}
            />

            <Detail
              label="Estimated Weight"
              value={
                booking.parcel?.estimated_weight_kg != null
                  ? `${booking.parcel.estimated_weight_kg} kg`
                  : null
              }
            />

            <Detail
              label="Dimensions"
              value={
                booking.parcel
                  ? `${booking.parcel.length_cm} × ${booking.parcel.width_cm} × ${booking.parcel.height_cm} cm`
                  : null
              }
            />
          </section>

          <section className="rounded-2xl bg-white p-6 shadow">
            <h2 className="mb-4 text-xl font-bold">
              Price Information
            </h2>

            <Detail
              label="Estimated Price"
              value={
                booking.estimated_price != null
                  ? `₹${booking.estimated_price}`
                  : null
              }
            />

            <Detail
              label="Final Price"
              value={
                booking.final_price != null
                  ? `₹${booking.final_price}`
                  : null
              }
            />

            <Detail
              label="Special Instructions"
              value={booking.special_instructions}
            />
          </section>

        </div>

        <div className="mt-6">
          <button
            onClick={() => router.push('/dashboard')}
            className="rounded-lg bg-[#0B1F3A] px-6 py-3 font-bold text-white hover:bg-[#132d52]"
          >
            Back to Dashboard
          </button>
        </div>

      </div>
    </main>
  );
}

export default function BookingDetailsPage() {
  return (
    <Suspense
      fallback={
        <p className="p-10 text-center">
          Loading booking page...
        </p>
      }
    >
      <BookingDetailsContent />
    </Suspense>
  );
}