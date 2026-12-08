'use client';

import { useState, useEffect } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { apiRequest } from '@/lib/api';

export default function NewBookingPage() {
  const router = useRouter();

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [today, setToday] = useState('');

  useEffect(() => {
    const checkAuthentication = async () => {
      const token = localStorage.getItem('customer_access_token');

      if (!token) {
        window.location.replace('/');
        return;
      }

      try {
        await apiRequest('/customers/me', {}, token);
        setCheckingAuth(false);
      } catch {
        localStorage.removeItem('customer_access_token');
        window.location.replace('/');
      }
    };

    checkAuthentication();
  }, []);

  useEffect(() => {
  const timer = window.setTimeout(() => {
    setToday(new Date().toLocaleDateString('en-CA'));
  }, 0);

  return () => window.clearTimeout(timer);
}, []);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (loading) return;

    setError('');
    setSuccess('');

    const form = event.currentTarget;
    const formData = new FormData(form);

    const token = localStorage.getItem('customer_access_token');

    if (!token) {
      router.replace('/');
      return;
    }

    const pickupPhone = String(
      formData.get('pickup_phone') || ''
    ).trim();

    const receiverPhone = String(
      formData.get('receiver_phone') || ''
    ).trim();

    const pickupPhonePattern = /^[6-9]\d{9}$/;
    const receiverPhonePattern = /^\+?[0-9\s()-]{7,20}$/;

    if (!pickupPhonePattern.test(pickupPhone)) {
      setError('Enter a valid 10-digit Indian pickup mobile number.');
      return;
    }

    if (!receiverPhonePattern.test(receiverPhone)) {
      setError('Enter a valid international receiver phone number.');
      return;
    }

    const pickupPostalCode = String(
      formData.get('pickup_postal_code') || ''
    ).trim();

    const receiverPostalCode = String(
      formData.get('receiver_postal_code') || ''
    ).trim();

    if (!/^\d{6}$/.test(pickupPostalCode)) {
      setError('Pickup PIN code must contain exactly 6 digits.');
      return;
    }

    if (!/^[A-Za-z0-9\s-]{2,12}$/.test(receiverPostalCode)) {
      setError('Enter a valid destination postal code.');
      return;
    }

    const receiverCountry = String(
      formData.get('receiver_country') || ''
    ).trim();

    if (!receiverCountry) {
      setError('Please enter the destination country.');
      return;
    }

    // Receiver state validation (matches FastAPI schema)
    const receiverState = String(
      formData.get('receiver_state') || ''
    ).trim();

    if (receiverState.length < 2 || receiverState.length > 100) {
      setError(
        'Receiver state or province must contain between 2 and 100 characters.'
      );
      return;
    }

    const pickupDate = String(formData.get('pickup_date') || '');

    if (pickupDate) {
      const selectedDate = new Date(pickupDate + 'T00:00:00');
      const todayDate = new Date();

      todayDate.setHours(0, 0, 0, 0);

      if (selectedDate < todayDate) {
        setError('Pickup date cannot be in the past.');
        return;
      }
    }

    const length = Number(formData.get('length_cm'));
    const width = Number(formData.get('width_cm'));
    const height = Number(formData.get('height_cm'));
    const weight = Number(formData.get('weight'));

    if (
      !Number.isFinite(length) ||
      !Number.isFinite(width) ||
      !Number.isFinite(height) ||
      length <= 0 ||
      width <= 0 ||
      height <= 0
    ) {
      setError('Parcel length, width and height must be greater than zero.');
      return;
    }

    if (!Number.isFinite(weight) || weight <= 0) {
      setError('Parcel weight must be greater than zero.');
      return;
    }

    const bookingData = {
      pickup: {
        name: String(formData.get('pickup_name') || '').trim(),
        phone: pickupPhone,
        address_line_1: String(
          formData.get('pickup_address') || ''
        ).trim(),
        address_line_2:
          String(formData.get('pickup_address2') || '').trim() || null,
        city: String(formData.get('pickup_city') || '').trim(),
        state: String(formData.get('pickup_state') || '').trim(),
        postal_code: pickupPostalCode,
        country: 'India',
        pickup_date: pickupDate || null,
        pickup_time_slot: formData.get('pickup_time_slot') || null,
      },

      receiver: {
        name: String(formData.get('receiver_name') || '').trim(),
        phone: receiverPhone,
        email:
          String(formData.get('receiver_email') || '').trim() || null,
        address_line_1: String(
          formData.get('receiver_address') || ''
        ).trim(),
        address_line_2:
          String(formData.get('receiver_address2') || '').trim() || null,
        city: String(formData.get('receiver_city') || '').trim(),
        state: receiverState,
        postal_code: receiverPostalCode,
        country: receiverCountry,
      },

      parcel: {
        category: formData.get('category'),
        description:
          String(formData.get('description') || '').trim() || null,
        length_cm: length,
        width_cm: width,
        height_cm: height,
        estimated_weight_kg: weight,
      },

      special_instructions:
        String(formData.get('special_instructions') || '').trim() || null,
    };

    setLoading(true);

    try {
      const result = await apiRequest(
        '/bookings',
        {
          method: 'POST',
          body: JSON.stringify(bookingData),
        },
        token
      );

      setSuccess(
        'Booking created successfully! Your tracking number is ' +
          (result.tracking_number || 'available in My Bookings') +
          '.'
      );

      form.reset();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to create booking. Please try again.'
      );
    } finally {
      setLoading(false);
    }
  }

  const inputClass =
    'w-full rounded-lg border border-gray-300 px-4 py-3 text-gray-800 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100';

  const labelClass = 'mb-2 block text-sm font-medium text-gray-700';

  if (checkingAuth) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        Checking login...
      </div>
    );
  }

  return (
    <main className="min-h-screen bg-gray-50 px-4 py-10">
      <div className="mx-auto max-w-4xl">
        <div className="mb-8">
          <Link
            href="/"
            className="text-sm font-medium text-blue-600 hover:underline"
          >
            ← Back to Home
          </Link>

          <h1 className="mt-4 text-3xl font-bold text-gray-900">
            Create New Booking
          </h1>

          <p className="mt-2 text-gray-600">
            Send your courier from India to destinations worldwide.
          </p>
        </div>

        {error && (
          <div className="mb-6 rounded-lg border border-red-200 bg-red-50 p-4 text-red-700">
            {error}
          </div>
        )}

        {success && (
          <div className="mb-6 rounded-lg border border-green-200 bg-green-50 p-4 text-green-700">
            <p>{success}</p>

            <Link
              href="/bookings"
              className="mt-2 inline-block font-semibold underline"
            >
              View My Bookings
            </Link>
          </div>
        )}

        <form
          onSubmit={handleSubmit}
          className="space-y-8 rounded-xl bg-white p-6 shadow-sm md:p-8"
        >
          {/* PICKUP DETAILS */}
          <section>
            <h2 className="mb-5 text-xl font-semibold text-gray-900">
              1. Pickup Details (India)
            </h2>

            <div className="grid gap-5 md:grid-cols-2">
              <div>
                <label className={labelClass}>Pickup Person Name *</label>
                <input
                  name="pickup_name"
                  required
                  maxLength={100}
                  className={inputClass}
                  placeholder="Enter pickup person's name"
                />
              </div>

              <div>
                <label className={labelClass}>Pickup Phone *</label>
                <input
                  name="pickup_phone"
                  required
                  type="tel"
                  inputMode="numeric"
                  maxLength={10}
                  pattern="[6-9][0-9]{9}"
                  className={inputClass}
                  placeholder="Enter 10-digit Indian mobile number"
                />
              </div>

              <div className="md:col-span-2">
                <label className={labelClass}>Address Line 1 *</label>
                <input
                  name="pickup_address"
                  required
                  className={inputClass}
                  placeholder="House number, street, area"
                />
              </div>

              <div className="md:col-span-2">
                <label className={labelClass}>Address Line 2</label>
                <input
                  name="pickup_address2"
                  className={inputClass}
                  placeholder="Landmark (optional)"
                />
              </div>

              <div>
                <label className={labelClass}>City *</label>
                <input
                  name="pickup_city"
                  required
                  className={inputClass}
                  placeholder="Enter city"
                />
              </div>

              <div>
                <label className={labelClass}>State *</label>
                <input
                  name="pickup_state"
                  required
                  className={inputClass}
                  placeholder="Enter state"
                />
              </div>

              <div>
                <label className={labelClass}>Postal Code *</label>
                <input
                  name="pickup_postal_code"
                  required
                  inputMode="numeric"
                  maxLength={6}
                  pattern="[0-9]{6}"
                  className={inputClass}
                  placeholder="Enter 6-digit PIN code"
                />
              </div>

              <div>
                <label className={labelClass}>Pickup Country</label>
                <input
                  value="India"
                  disabled
                  className={inputClass + ' bg-gray-100'}
                />
              </div>

              <div>
                <label className={labelClass}>Pickup Date</label>
                <input
                  name="pickup_date"
                  type="date"
                  min={today}
                  className={inputClass}
                />
              </div>

              <div>
                <label className={labelClass}>Pickup Time Slot</label>
                <select name="pickup_time_slot" className={inputClass}>
                  <option value="">Select time slot</option>
                  <option value="Morning">Morning</option>
                  <option value="Afternoon">Afternoon</option>
                  <option value="Evening">Evening</option>
                </select>
              </div>
            </div>
          </section>

          <hr />

          {/* RECEIVER DETAILS */}
          <section>
            <h2 className="mb-5 text-xl font-semibold text-gray-900">
              2. Receiver Details (Worldwide)
            </h2>

            <div className="grid gap-5 md:grid-cols-2">
              <div>
                <label className={labelClass}>Receiver Name *</label>
                <input
                  name="receiver_name"
                  required
                  maxLength={100}
                  className={inputClass}
                  placeholder="Enter receiver's name"
                />
              </div>

              <div>
                <label className={labelClass}>Receiver Phone *</label>
                <input
                  name="receiver_phone"
                  required
                  type="tel"
                  maxLength={20}
                  className={inputClass}
                  placeholder="Include country code, e.g. +64..."
                />
              </div>

              <div className="md:col-span-2">
                <label className={labelClass}>Receiver Email</label>
                <input
                  name="receiver_email"
                  type="email"
                  className={inputClass}
                  placeholder="Enter email (optional)"
                />
              </div>

              <div className="md:col-span-2">
                <label className={labelClass}>Address Line 1 *</label>
                <input
                  name="receiver_address"
                  required
                  className={inputClass}
                  placeholder="House number, street, area"
                />
              </div>

              <div className="md:col-span-2">
                <label className={labelClass}>Address Line 2</label>
                <input
                  name="receiver_address2"
                  className={inputClass}
                  placeholder="Landmark (optional)"
                />
              </div>

              <div>
                <label className={labelClass}>Destination Country *</label>
                <input
                  name="receiver_country"
                  required
                  className={inputClass}
                  placeholder="Enter destination country"
                />
              </div>

              <div>
                <label className={labelClass}>City *</label>
                <input
                  name="receiver_city"
                  required
                  className={inputClass}
                  placeholder="Enter city"
                />
              </div>

              <div>
                <label className={labelClass}>State / Province *</label>
                <input
                  name="receiver_state"
                  required
                  className={inputClass}
                  placeholder="Enter state or province"
                />
              </div>

              <div>
                <label className={labelClass}>Postal Code *</label>
                <input
                  name="receiver_postal_code"
                  required
                  maxLength={12}
                  className={inputClass}
                  placeholder="Enter destination postal code"
                />
              </div>
            </div>
          </section>

          <hr />

          {/* PARCEL DETAILS */}
          <section>
            <h2 className="mb-5 text-xl font-semibold text-gray-900">
              3. Parcel Details
            </h2>

            <div className="grid gap-5 md:grid-cols-2">
              <div>
                <label className={labelClass}>Parcel Category *</label>
                <select
                  name="category"
                  required
                  className={inputClass}
                  defaultValue=""
                >
                  <option value="">Select category</option>
                  <option value="document">Document</option>
                  <option value="electronics">Electronics</option>
                  <option value="clothing">Clothing</option>
                  <option value="fragile">Fragile</option>
                  <option value="perishable">Perishable</option>
                  <option value="general">General</option>
                </select>
              </div>

              <div>
                <label className={labelClass}>Parcel Description</label>
                <input
                  name="description"
                  className={inputClass}
                  placeholder="Describe your parcel"
                />
              </div>

              <div>
                <label className={labelClass}>Length (cm) *</label>
                <input
                  name="length_cm"
                  type="number"
                  min="0.1"
                  step="any"
                  required
                  className={inputClass}
                  placeholder="Length"
                />
              </div>

              <div>
                <label className={labelClass}>Width (cm) *</label>
                <input
                  name="width_cm"
                  type="number"
                  min="0.1"
                  step="any"
                  required
                  className={inputClass}
                  placeholder="Width"
                />
              </div>

              <div>
                <label className={labelClass}>Height (cm) *</label>
                <input
                  name="height_cm"
                  type="number"
                  min="0.1"
                  step="any"
                  required
                  className={inputClass}
                  placeholder="Height"
                />
              </div>

              <div>
                <label className={labelClass}>Weight (kg) *</label>
                <input
                  name="weight"
                  type="number"
                  min="0.1"
                  step="any"
                  required
                  className={inputClass}
                  placeholder="Parcel weight"
                />
              </div>

              <div className="md:col-span-2">
                <label className={labelClass}>Special Instructions</label>
                <textarea
                  name="special_instructions"
                  rows={3}
                  className={inputClass}
                  placeholder="Any special instructions for pickup or delivery?"
                />
              </div>
            </div>
          </section>

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-blue-600 px-6 py-3 font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {loading ? 'Creating Booking...' : 'Create Booking'}
          </button>
        </form>
      </div>
    </main>
  );
}