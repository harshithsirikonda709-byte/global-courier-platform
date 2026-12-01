"use client";

import { useState } from "react";
import Link from "next/link";
import { apiRequest } from "@/lib/api";

export default function NewBookingPage() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setLoading(true);
    setError("");
    setSuccess("");

    const token = localStorage.getItem("customer_access_token");

    if (!token) {
      setError("Please log in before creating a booking.");
      setLoading(false);
      return;
    }

    const form = event.currentTarget;
    const formData = new FormData(form);

    const bookingData = {
      pickup: {
        name: formData.get("pickup_name"),
        phone: formData.get("pickup_phone"),
        address_line_1: formData.get("pickup_address"),
        address_line_2: formData.get("pickup_address2") || null,
        city: formData.get("pickup_city"),
        state: formData.get("pickup_state"),
        postal_code: formData.get("pickup_postal_code"),
        country: "India",
        pickup_date: formData.get("pickup_date") || null,
        pickup_time_slot: formData.get("pickup_time_slot") || null,
      },

      receiver: {
        name: formData.get("receiver_name"),
        phone: formData.get("receiver_phone"),
        email: formData.get("receiver_email") || null,
        address_line_1: formData.get("receiver_address"),
        address_line_2: formData.get("receiver_address2") || null,
        city: formData.get("receiver_city"),
        state: formData.get("receiver_state"),
        postal_code: formData.get("receiver_postal_code"),
        country: "India",
      },

      parcel: {
        category: formData.get("category"),
        description: formData.get("description") || null,
        length_cm: Number(formData.get("length_cm")),
        width_cm: Number(formData.get("width_cm")),
        height_cm: Number(formData.get("height_cm")),
        estimated_weight_kg: Number(formData.get("weight")),
      },

      special_instructions:
        formData.get("special_instructions") || null,
    };

    try {
      const result = await apiRequest(
        "/bookings",
        {
          method: "POST",
          body: JSON.stringify(bookingData),
        },
        token
      );

      setSuccess(
        `Booking created successfully! Your tracking number is ${
          result.tracking_number || "available in My Bookings"
        }.`
      );

      form.reset();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to create booking. Please try again."
      );
    } finally {
      setLoading(false);
    }
  }

  const inputClass =
    "w-full rounded-lg border border-gray-300 px-4 py-3 text-gray-800 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100";

  const labelClass = "mb-2 block text-sm font-medium text-gray-700";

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
            Enter pickup, receiver, and parcel details to book your courier.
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
              1. Pickup Details
            </h2>

            <div className="grid gap-5 md:grid-cols-2">
              <div>
                <label className={labelClass}>Pickup Person Name *</label>
                <input
                  name="pickup_name"
                  required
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
                  className={inputClass}
                  placeholder="Enter phone number"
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
                  className={inputClass}
                  placeholder="Enter PIN code"
                />
              </div>

              <div>
                <label className={labelClass}>Pickup Date</label>
                <input
                  name="pickup_date"
                  type="date"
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
              2. Receiver Details
            </h2>

            <div className="grid gap-5 md:grid-cols-2">
              <div>
                <label className={labelClass}>Receiver Name *</label>
                <input
                  name="receiver_name"
                  required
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
                  className={inputClass}
                  placeholder="Enter phone number"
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
                <label className={labelClass}>City *</label>
                <input
                  name="receiver_city"
                  required
                  className={inputClass}
                  placeholder="Enter city"
                />
              </div>

              <div>
                <label className={labelClass}>State *</label>
                <input
                  name="receiver_state"
                  required
                  className={inputClass}
                  placeholder="Enter state"
                />
              </div>

              <div>
                <label className={labelClass}>Postal Code *</label>
                <input
                  name="receiver_postal_code"
                  required
                  className={inputClass}
                  placeholder="Enter PIN code"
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
                  min="1"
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
                  min="1"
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
                  min="1"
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
                <label className={labelClass}>
                  Special Instructions
                </label>
                <textarea
                  name="special_instructions"
                  rows={3}
                  className={inputClass}
                  placeholder="Any special instructions for pickup or delivery?"
                />
              </div>
            </div>
          </section>

          {/* SUBMIT BUTTON */}
          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-blue-600 px-6 py-3 font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {loading ? "Creating Booking..." : "Create Booking"}
          </button>
        </form>
      </div>
    </main>
  );
}