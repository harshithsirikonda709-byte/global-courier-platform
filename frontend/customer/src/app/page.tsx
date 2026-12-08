"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ApiError,
  apiFetch,
  type BookingResponse,
  type CustomerProfile,
  type ParcelCategory,
  type PricingQuote,
} from "@/lib/api";

type Page = "dashboard" | "booking" | "tracking" | "shipments" | "profile";

const STATUS_LABELS: Record<string, string> = {
  PENDING_PICKUP: "Pending Pickup",
  PICKUP_ASSIGNED: "Pickup Assigned",
  PICKED_UP: "Picked Up",
  IN_TRANSIT: "In Transit",
  OUT_FOR_DELIVERY: "Out for Delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

function statusBadgeClass(status: string): string {
  switch (status) {
    case "DELIVERED":
      return "bg-green-100 text-green-800";
    case "CANCELLED":
      return "bg-red-100 text-red-700";
    case "IN_TRANSIT":
    case "OUT_FOR_DELIVERY":
      return "bg-blue-100 text-blue-800";
    default:
      return "bg-amber-100 text-amber-800";
  }
}

function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString("en-IN", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    });
  } catch {
    return iso;
  }
}

const PHONE_PATTERN = "^\\+?[0-9\\s\\-()]{7,20}$";
const PHONE_TITLE = "Enter 7 to 15 digits (optional leading +, no letters)";

function sanitizePhoneInput(value: string): string {
  const cleaned = value.replace(/[^0-9+\-\s()]/g, "");
  return cleaned.startsWith("+")
    ? "+" + cleaned.slice(1).replace(/\+/g, "")
    : cleaned.replace(/\+/g, "");
}

function isValidPhone(value: string): boolean {
  const trimmed = value.trim();
  if (!/^\+?[0-9\s\-()]+$/.test(trimmed) || trimmed.length > 20) {
    return false;
  }
  const digitCount = (trimmed.match(/[0-9]/g) || []).length;
  return digitCount >= 7 && digitCount <= 15;
}

export default function Home() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [customerName, setCustomerName] = useState("");
  const [phone, setPhone] = useState("");

  const [token, setToken] = useState<string | null>(null);
  const [loggedIn, setLoggedIn] = useState(false);
  const [initializing, setInitializing] = useState(true);
  const [registerMode, setRegisterMode] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [activePage, setActivePage] = useState<Page>("dashboard");
  const [message, setMessage] = useState("");
  const [messageError, setMessageError] = useState(false);

  const [profile, setProfile] = useState<CustomerProfile | null>(null);
  const [shipments, setShipments] = useState<BookingResponse[]>([]);
  const [trackingId, setTrackingId] = useState("");
  const [trackingResult, setTrackingResult] = useState<BookingResponse | null>(null);
  const [priceQuote, setPriceQuote] = useState<PricingQuote | null>(null);

  // Booking form controlled values needed for live price calculation + defaults from profile
  const [pickupState, setPickupState] = useState("Telangana");
  const [receiverState, setReceiverState] = useState("Karnataka");
  const [parcelCategory, setParcelCategory] = useState<ParcelCategory>("general");
  const [parcelWeight, setParcelWeight] = useState("2");
  const [parcelLength, setParcelLength] = useState("30");
  const [parcelWidth, setParcelWidth] = useState("20");
  const [parcelHeight, setParcelHeight] = useState("15");

  // Editable profile fields
  const [profileForm, setProfileForm] = useState({
    full_name: "",
    phone: "",
    address_line_1: "",
    address_line_2: "",
    city: "",
    state: "",
    postal_code: "",
    country: "India",
  });

  function showMessage(text: string, error = false) {
    setMessage(text);
    setMessageError(error);
  }

  const clearSession = useCallback(() => {
    localStorage.removeItem("accessToken");
    setToken(null);
    setLoggedIn(false);
    setProfile(null);
    setShipments([]);
    setTrackingResult(null);
    setPassword("");
    setActivePage("dashboard");
  }, []);

  const loadAccountData = useCallback(
    async (authToken: string) => {
      const [profileRes, bookingsRes] = await Promise.all([
        apiFetch<CustomerProfile>("/customers/me", {}, authToken),
        apiFetch<{ items: BookingResponse[]; total: number }>("/bookings", {}, authToken),
      ]);

      const prof = profileRes.data;
      setProfile(prof);
      setCustomerName(prof.full_name);
      setEmail(prof.email);
      setPhone(prof.phone || "");
      setProfileForm({
        full_name: prof.full_name || "",
        phone: prof.phone || "",
        address_line_1: prof.address_line_1 || "",
        address_line_2: prof.address_line_2 || "",
        city: prof.city || "",
        state: prof.state || "",
        postal_code: prof.postal_code || "",
        country: prof.country || "India",
      });
      if (prof.state) {
        setPickupState(prof.state);
      }
      setShipments(bookingsRes.data.items || []);
    },
    []
  );

  useEffect(() => {
    let active = true;

    async function initSession() {
      const savedToken = localStorage.getItem("accessToken");
      if (!savedToken) {
        await Promise.resolve();
        if (active) setInitializing(false);
        return;
      }

      try {
        await loadAccountData(savedToken);
        if (active) {
          setToken(savedToken);
          setLoggedIn(true);
        }
      } catch {
        if (active) clearSession();
      } finally {
        if (active) setInitializing(false);
      }
    }

    void initSession();
    return () => {
      active = false;
    };
  }, [loadAccountData, clearSession]);

  const processingCount = shipments.filter(
    (s) => s.status !== "DELIVERED" && s.status !== "CANCELLED"
  ).length;

  const deliveredCount = shipments.filter(
    (s) => s.status === "DELIVERED"
  ).length;

  async function handleLogin(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setMessage("");
    setSubmitting(true);

    try {
      const { data } = await apiFetch<{
        access_token: string;
        user_id: string;
      }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: email.trim(),
          password,
        }),
      });

      localStorage.setItem("accessToken", data.access_token);
      setToken(data.access_token);
      await loadAccountData(data.access_token);
      setLoggedIn(true);
      setPassword("");
      setMessage("");
    } catch (err) {
      showMessage(
        err instanceof Error ? err.message : "Invalid email or password.",
        true
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRegister(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setMessage("");

    if (!customerName.trim() || password.length < 8 || !email.includes("@")) {
      showMessage(
        "Enter a valid name, email, and password of at least 8 characters.",
        true
      );
      return;
    }

    if (phone.trim() && !isValidPhone(phone)) {
      showMessage(PHONE_TITLE, true);
      return;
    }

    setSubmitting(true);
    try {
      const { status, data } = await apiFetch<{
        access_token?: string;
        confirmation_required?: boolean;
        message?: string;
      }>("/auth/register", {
        method: "POST",
        body: JSON.stringify({
          email: email.trim(),
          password,
          full_name: customerName.trim(),
          phone: phone.trim() || null,
        }),
      });

      if (status === 202 || data.confirmation_required || !data.access_token) {
        setRegisterMode(false);
        setPassword("");
        showMessage(
          data.message ||
            "Account created! Check your email to confirm before signing in."
        );
        return;
      }

      localStorage.setItem("accessToken", data.access_token);
      setToken(data.access_token);
      await loadAccountData(data.access_token);
      setLoggedIn(true);
      setRegisterMode(false);
      setPassword("");
      showMessage("Your account was created and synced with Supabase!");
    } catch (err) {
      showMessage(
        err instanceof Error ? err.message : "Registration failed.",
        true
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleEstimatePrice() {
    setMessage("");
    try {
      const { data } = await apiFetch<PricingQuote>("/pricing/calculate", {
        method: "POST",
        body: JSON.stringify({
          weight_kg: Number(parcelWeight) || 1,
          length_cm: Number(parcelLength) || 10,
          width_cm: Number(parcelWidth) || 10,
          height_cm: Number(parcelHeight) || 10,
          category: parcelCategory,
          pickup_state: pickupState,
          receiver_state: receiverState,
        }),
      });
      setPriceQuote(data);
    } catch (err) {
      showMessage(
        err instanceof Error ? err.message : "Could not calculate estimate.",
        true
      );
    }
  }

  async function handleBooking(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!token) return;

    const form = e.currentTarget;
    const formData = new FormData(form);
    setMessage("");
    setSubmitting(true);

    const payload = {
      pickup: {
        name: String(formData.get("sender")).trim(),
        phone: String(formData.get("senderPhone")).trim(),
        address_line_1: String(formData.get("pickupAddress")).trim(),
        city: String(formData.get("pickupCity")).trim(),
        state: String(formData.get("pickupState")).trim(),
        postal_code: String(formData.get("pickupPostalCode")).trim(),
        country: "India",
        pickup_date: String(formData.get("pickupDate") || "").trim() || null,
        pickup_time_slot:
          String(formData.get("pickupTimeSlot") || "").trim() || null,
      },
      receiver: {
        name: String(formData.get("receiver")).trim(),
        phone: String(formData.get("receiverPhone")).trim(),
        email: String(formData.get("receiverEmail") || "").trim() || null,
        address_line_1: String(formData.get("deliveryAddress")).trim(),
        city: String(formData.get("deliveryCity")).trim(),
        state: String(formData.get("deliveryState")).trim(),
        postal_code: String(formData.get("deliveryPostalCode")).trim(),
        country: "India",
      },
      parcel: {
        category: parcelCategory,
        description: String(formData.get("description")).trim(),
        length_cm: Number(parcelLength),
        width_cm: Number(parcelWidth),
        height_cm: Number(parcelHeight),
        estimated_weight_kg: Number(parcelWeight),
      },
      special_instructions:
        String(formData.get("specialInstructions") || "").trim() || null,
    };

    try {
      const { data: created } = await apiFetch<BookingResponse>(
        "/bookings",
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        token
      );

      setShipments((prev) => [created, ...prev]);
      setPriceQuote(null);
      showMessage(
        `Courier booked successfully! Your tracking ID is ${created.tracking_number}`
      );
      form.reset();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearSession();
        showMessage("Your session expired. Please log in again.", true);
        return;
      }
      showMessage(
        err instanceof Error ? err.message : "Failed to create booking.",
        true
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCancelBooking(bookingId: string) {
    if (!token) return;
    setMessage("");
    setSubmitting(true);
    try {
      const { data } = await apiFetch<{
        id: string;
        tracking_number: string;
        status: string;
        message: string;
      }>(
        `/bookings/${bookingId}/cancel`,
        { method: "POST" },
        token
      );
      setShipments((prev) =>
        prev.map((item) =>
          item.id === bookingId ? { ...item, status: data.status } : item
        )
      );
      if (trackingResult?.id === bookingId) {
        setTrackingResult((prev) =>
          prev ? { ...prev, status: data.status } : null
        );
      }
      showMessage(`Booking ${data.tracking_number} cancelled.`);
    } catch (err) {
      showMessage(
        err instanceof Error ? err.message : "Could not cancel booking.",
        true
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleTracking(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!token) return;

    setMessage("");
    setSubmitting(true);
    try {
      const { data } = await apiFetch<{ items: BookingResponse[]; total: number }>(
        "/bookings",
        {},
        token
      );
      const latest = data.items || [];
      setShipments(latest);

      const query = trackingId.trim().toLowerCase();
      const found = latest.find(
        (b) =>
          b.tracking_number.toLowerCase() === query ||
          b.id.toLowerCase() === query
      );

      setTrackingResult(found || null);
      if (found) {
        showMessage("Shipment found successfully!");
      } else {
        showMessage("Shipment not found. Please check your tracking ID.", true);
      }
    } catch (err) {
      showMessage(
        err instanceof Error ? err.message : "Failed to look up shipment.",
        true
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleProfileUpdate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!token) return;
    setMessage("");
    if (profileForm.phone.trim() && !isValidPhone(profileForm.phone)) {
      showMessage(PHONE_TITLE, true);
      return;
    }

    setSubmitting(true);

    try {
      const { data: updated } = await apiFetch<CustomerProfile>(
        "/customers/me",
        {
          method: "PUT",
          body: JSON.stringify({
            full_name: profileForm.full_name.trim(),
            phone: profileForm.phone.trim() || null,
            address_line_1: profileForm.address_line_1.trim() || null,
            address_line_2: profileForm.address_line_2.trim() || null,
            city: profileForm.city.trim() || null,
            state: profileForm.state.trim() || null,
            postal_code: profileForm.postal_code.trim() || null,
            country: profileForm.country.trim() || "India",
          }),
        },
        token
      );
      setProfile(updated);
      setCustomerName(updated.full_name);
      setPhone(updated.phone || "");
      showMessage("Profile saved to Supabase!");
    } catch (err) {
      showMessage(
        err instanceof Error ? err.message : "Failed to update profile.",
        true
      );
    } finally {
      setSubmitting(false);
    }
  }

  function logout() {
    clearSession();
    setMessage("");
  }

  const navigation: { id: Page; label: string; icon: string }[] = [
    { id: "dashboard", label: "Dashboard", icon: "⌂" },
    { id: "booking", label: "Book a Courier", icon: "＋" },
    { id: "tracking", label: "Track Shipment", icon: "⌕" },
    { id: "shipments", label: "My Shipments", icon: "▤" },
    { id: "profile", label: "My Profile", icon: "♙" },
  ];

  if (initializing) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-gradient-to-br from-blue-100 to-slate-200 p-5">
        <div className="rounded-2xl bg-white px-8 py-6 text-gray-600 shadow-lg">
          Connecting to QuickCourier backend...
        </div>
      </main>
    );
  }

  if (!loggedIn) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-gradient-to-br from-blue-100 to-slate-200 p-5">
        <div className="w-full max-w-md rounded-2xl bg-white p-8 shadow-xl">
          <div className="mb-7 text-center">
            <div className="mb-3 text-5xl">📦</div>
            <h1 className="text-3xl font-extrabold text-blue-800">
              QuickCourier
            </h1>
            <p className="mt-2 text-gray-500">Customer Portal</p>
          </div>

          <h2 className="mb-5 text-xl font-bold text-gray-800">
            {registerMode ? "Create Your Account" : "Customer Login"}
          </h2>

          <form
            onSubmit={registerMode ? handleRegister : handleLogin}
            className="space-y-4"
          >
            {registerMode && (
              <>
                <div>
                  <label className="mb-1 block text-sm font-medium text-gray-700">
                    Full Name
                  </label>
                  <input
                    required
                    minLength={2}
                    value={customerName}
                    onChange={(e) => setCustomerName(e.target.value)}
                    className="w-full rounded-lg border p-3 text-gray-800"
                    placeholder="Enter your full name"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-sm font-medium text-gray-700">
                    Phone Number
                  </label>
                  <input
                    type="tel"
                    inputMode="tel"
                    pattern={PHONE_PATTERN}
                    title={PHONE_TITLE}
                    value={phone}
                    onChange={(e) => setPhone(sanitizePhoneInput(e.target.value))}
                    className="w-full rounded-lg border p-3 text-gray-800"
                    placeholder="+919876543210"
                  />
                </div>
              </>
            )}

            <div>
              <label className="mb-1 block text-sm font-medium text-gray-700">
                Email Address
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border p-3 text-gray-800"
                placeholder="Enter your email"
              />
            </div>

            <div>
              <label className="mb-1 block text-sm font-medium text-gray-700">
                Password
              </label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-lg border p-3 text-gray-800"
                placeholder="Minimum 8 characters"
              />
            </div>

            {message && (
              <p
                className={`text-sm ${
                  messageError ? "text-red-600" : "text-green-700"
                }`}
              >
                {message}
              </p>
            )}

            <button
              disabled={submitting}
              className="w-full rounded-lg bg-blue-700 p-3 font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
            >
              {submitting
                ? "Please wait..."
                : registerMode
                  ? "Create Account"
                  : "Login"}
            </button>
          </form>

          <button
            onClick={() => {
              setRegisterMode(!registerMode);
              setMessage("");
            }}
            className="mt-5 w-full text-sm font-medium text-blue-700 hover:underline"
          >
            {registerMode
              ? "Already have an account? Login"
              : "New customer? Create an account"}
          </button>

          <div className="mt-6 rounded-lg bg-blue-50 p-3 text-center text-xs text-gray-600">
            Connected to FastAPI &amp; Supabase Auth
          </div>
        </div>
      </main>
    );
  }

  return (
    <div className="min-h-screen bg-slate-100">
      <header className="flex flex-wrap items-center justify-between gap-3 bg-blue-800 px-5 py-4 text-white shadow">
        <div>
          <h1 className="text-2xl font-extrabold">📦 QuickCourier</h1>
          <p className="text-xs text-blue-100">Customer Portal</p>
        </div>
        <div className="flex items-center gap-4">
          <span className="hidden text-sm sm:block">
            {profile?.email || email}
          </span>
          <button
            onClick={logout}
            className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-blue-800 hover:bg-blue-100"
          >
            Logout
          </button>
        </div>
      </header>

      <div className="flex min-h-[88vh] flex-col md:flex-row">
        <aside className="w-full bg-white p-4 shadow md:w-64">
          <p className="mb-4 px-3 text-xs font-bold uppercase tracking-wider text-gray-400">
            Main Menu
          </p>
          <nav className="grid grid-cols-2 gap-2 md:grid-cols-1">
            {navigation.map((item) => (
              <button
                key={item.id}
                onClick={() => {
                  setActivePage(item.id);
                  setMessage("");
                  setTrackingResult(null);
                }}
                className={`rounded-lg p-3 text-left font-medium transition ${
                  activePage === item.id
                    ? "bg-blue-700 text-white"
                    : "text-gray-700 hover:bg-blue-50"
                }`}
              >
                <span className="mr-2">{item.icon}</span>
                {item.label}
              </button>
            ))}
          </nav>
          <div className="mt-8 hidden rounded-xl bg-blue-50 p-4 md:block">
            <p className="font-semibold text-blue-800">Need help?</p>
            <p className="mt-1 text-sm text-gray-600">
              Contact our customer support for assistance with your shipment.
            </p>
          </div>
        </aside>

        <main className="min-w-0 flex-1 p-5 md:p-8">
          {activePage === "dashboard" && (
            <>
              <div className="mb-7">
                <h2 className="text-3xl font-bold text-gray-800">
                  Welcome, {profile?.full_name || customerName || "Customer"}!
                </h2>
                <p className="mt-2 text-gray-500">
                  Manage your courier bookings and deliveries from here.
                </p>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {[
                  { title: "Total Shipments", value: shipments.length, icon: "📦" },
                  { title: "Active / Processing", value: processingCount, icon: "🚚" },
                  { title: "Delivered", value: deliveredCount, icon: "✅" },
                ].map((item) => (
                  <div key={item.title} className="rounded-xl bg-white p-6 shadow-sm">
                    <div className="flex items-center justify-between">
                      <p className="font-medium text-gray-500">{item.title}</p>
                      <span className="text-2xl">{item.icon}</span>
                    </div>
                    <p className="mt-4 text-4xl font-bold text-blue-700">
                      {item.value}
                    </p>
                  </div>
                ))}
              </div>

              <h3 className="mb-4 mt-9 text-xl font-bold text-gray-800">
                Quick Actions
              </h3>
              <div className="grid gap-5 md:grid-cols-2">
                <button
                  onClick={() => setActivePage("booking")}
                  className="rounded-xl border border-gray-100 bg-white p-7 text-left shadow-sm transition hover:-translate-y-1 hover:shadow-md"
                >
                  <span className="text-3xl">📦</span>
                  <h4 className="mt-3 text-xl font-bold text-blue-800">
                    Book a Courier
                  </h4>
                  <p className="mt-2 text-gray-500">
                    Schedule a new parcel pickup and delivery.
                  </p>
                </button>
                <button
                  onClick={() => setActivePage("tracking")}
                  className="rounded-xl border border-gray-100 bg-white p-7 text-left shadow-sm transition hover:-translate-y-1 hover:shadow-md"
                >
                  <span className="text-3xl">🔍</span>
                  <h4 className="mt-3 text-xl font-bold text-blue-800">
                    Track Shipment
                  </h4>
                  <p className="mt-2 text-gray-500">
                    Check the current status of your parcel.
                  </p>
                </button>
              </div>

              <div className="mt-8 rounded-xl bg-white p-5 shadow-sm">
                <h3 className="mb-3 text-lg font-bold text-gray-800">
                  Recent Shipments
                </h3>
                {shipments.length === 0 ? (
                  <p className="text-gray-500">You have no shipments yet.</p>
                ) : (
                  <div className="space-y-3">
                    {shipments.slice(0, 3).map((s) => (
                      <div
                        key={s.id}
                        className="flex flex-wrap justify-between gap-2 border-b pb-3"
                      >
                        <div>
                          <p className="font-semibold text-gray-800">
                            {s.tracking_number}
                          </p>
                          <p className="text-sm text-gray-500">
                            To: {s.receiver.name} ({s.receiver.city})
                          </p>
                        </div>
                        <span
                          className={`h-fit rounded-full px-3 py-1 text-sm ${statusBadgeClass(s.status)}`}
                        >
                          {STATUS_LABELS[s.status] || s.status}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}

          {activePage === "booking" && (
            <>
              <h2 className="mb-2 text-3xl font-bold text-gray-800">
                Book a Courier
              </h2>
              <p className="mb-6 text-gray-500">
                Enter the sender, receiver and parcel information.
              </p>

              <form onSubmit={handleBooking} className="max-w-4xl space-y-6">
                <section className="rounded-xl bg-white p-5 shadow-sm md:p-7">
                  <h3 className="mb-5 border-b pb-3 text-lg font-bold text-blue-800">
                    Pickup Details
                  </h3>
                  <div className="grid gap-4 md:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Sender Name *
                      </label>
                      <input
                        name="sender"
                        required
                        defaultValue={profile?.full_name || ""}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Sender full name"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Sender Phone *
                      </label>
                      <input
                        name="senderPhone"
                        type="tel"
                        inputMode="tel"
                        required
                        minLength={7}
                        pattern={PHONE_PATTERN}
                        title={PHONE_TITLE}
                        onInput={(e) => {
                          e.currentTarget.value = sanitizePhoneInput(e.currentTarget.value);
                        }}
                        defaultValue={profile?.phone || ""}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="+919876543210"
                      />
                    </div>
                    <div className="md:col-span-2">
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Pickup Street Address *
                      </label>
                      <input
                        name="pickupAddress"
                        required
                        minLength={3}
                        defaultValue={profile?.address_line_1 || ""}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="House no, street, locality"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Pickup City *
                      </label>
                      <input
                        name="pickupCity"
                        required
                        defaultValue={profile?.city || ""}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Hyderabad"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Pickup State *
                      </label>
                      <input
                        name="pickupState"
                        required
                        value={pickupState}
                        onChange={(e) => setPickupState(e.target.value)}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Telangana"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Pickup PIN / Postal Code *
                      </label>
                      <input
                        name="pickupPostalCode"
                        required
                        minLength={3}
                        defaultValue={profile?.postal_code || ""}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="500033"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Preferred Pickup Date
                      </label>
                      <input
                        name="pickupDate"
                        type="date"
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div className="md:col-span-2">
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Pickup Time Slot
                      </label>
                      <select
                        name="pickupTimeSlot"
                        className="w-full rounded-lg border p-3 text-gray-800"
                      >
                        <option value="09:00 - 12:00">09:00 - 12:00</option>
                        <option value="12:00 - 15:00">12:00 - 15:00</option>
                        <option value="15:00 - 18:00">15:00 - 18:00</option>
                      </select>
                    </div>
                  </div>
                </section>

                <section className="rounded-xl bg-white p-5 shadow-sm md:p-7">
                  <h3 className="mb-5 border-b pb-3 text-lg font-bold text-blue-800">
                    Receiver Details
                  </h3>
                  <div className="grid gap-4 md:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Receiver Name *
                      </label>
                      <input
                        name="receiver"
                        required
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Receiver full name"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Receiver Phone *
                      </label>
                      <input
                        name="receiverPhone"
                        type="tel"
                        inputMode="tel"
                        required
                        minLength={7}
                        pattern={PHONE_PATTERN}
                        title={PHONE_TITLE}
                        onInput={(e) => {
                          e.currentTarget.value = sanitizePhoneInput(e.currentTarget.value);
                        }}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="+919876543211"
                      />
                    </div>
                    <div className="md:col-span-2">
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Receiver Email (optional)
                      </label>
                      <input
                        name="receiverEmail"
                        type="email"
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="receiver@example.com"
                      />
                    </div>
                    <div className="md:col-span-2">
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Delivery Street Address *
                      </label>
                      <input
                        name="deliveryAddress"
                        required
                        minLength={3}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Complete delivery street address"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Delivery City *
                      </label>
                      <input
                        name="deliveryCity"
                        required
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Bengaluru"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Delivery State *
                      </label>
                      <input
                        name="deliveryState"
                        required
                        value={receiverState}
                        onChange={(e) => setReceiverState(e.target.value)}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Karnataka"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Delivery PIN / Postal Code *
                      </label>
                      <input
                        name="deliveryPostalCode"
                        required
                        minLength={3}
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="560038"
                      />
                    </div>
                  </div>
                </section>

                <section className="rounded-xl bg-white p-5 shadow-sm md:p-7">
                  <h3 className="mb-5 border-b pb-3 text-lg font-bold text-blue-800">
                    Parcel Details &amp; Dimensions
                  </h3>
                  <div className="grid gap-4 md:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Parcel Category *
                      </label>
                      <select
                        value={parcelCategory}
                        onChange={(e) =>
                          setParcelCategory(e.target.value as ParcelCategory)
                        }
                        className="w-full rounded-lg border p-3 text-gray-800"
                      >
                        <option value="general">General</option>
                        <option value="document">Document</option>
                        <option value="electronics">Electronics</option>
                        <option value="clothing">Clothing</option>
                        <option value="fragile">Fragile</option>
                        <option value="perishable">Perishable</option>
                      </select>
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Parcel Description *
                      </label>
                      <input
                        name="description"
                        required
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Example: Books, laptop, clothes"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Estimated Weight (kg) *
                      </label>
                      <input
                        type="number"
                        min="0.1"
                        max="1000"
                        step="0.1"
                        required
                        value={parcelWeight}
                        onChange={(e) => setParcelWeight(e.target.value)}
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Length (cm) *
                      </label>
                      <input
                        type="number"
                        min="1"
                        max="500"
                        step="0.5"
                        required
                        value={parcelLength}
                        onChange={(e) => setParcelLength(e.target.value)}
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Width (cm) *
                      </label>
                      <input
                        type="number"
                        min="1"
                        max="500"
                        step="0.5"
                        required
                        value={parcelWidth}
                        onChange={(e) => setParcelWidth(e.target.value)}
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Height (cm) *
                      </label>
                      <input
                        type="number"
                        min="1"
                        max="500"
                        step="0.5"
                        required
                        value={parcelHeight}
                        onChange={(e) => setParcelHeight(e.target.value)}
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div className="md:col-span-2">
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Special Instructions (optional)
                      </label>
                      <input
                        name="specialInstructions"
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="Handle with care, call on arrival, etc."
                      />
                    </div>
                  </div>

                  <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-blue-50 p-4 text-sm text-blue-900">
                    <div>
                      {priceQuote ? (
                        <>
                          <strong>Estimated Total: ₹{priceQuote.total_price}</strong>{" "}
                          <span className="text-blue-700">
                            (Chargeable {priceQuote.chargeable_weight_kg} kg •
                            Subtotal ₹{priceQuote.subtotal} + 18% GST ₹
                            {priceQuote.tax_amount})
                          </span>
                        </>
                      ) : (
                        <span>
                          Click <strong>Calculate Estimate</strong> to preview
                          live backend pricing (including volumetric weight &amp;
                          GST).
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={handleEstimatePrice}
                      className="rounded-lg border border-blue-700 bg-white px-4 py-2 font-semibold text-blue-700 hover:bg-blue-100"
                    >
                      Calculate Estimate
                    </button>
                  </div>
                </section>

                <button
                  disabled={submitting}
                  className="w-full rounded-lg bg-blue-700 px-6 py-4 font-bold text-white shadow hover:bg-blue-800 disabled:opacity-60 md:w-auto"
                >
                  {submitting ? "Booking..." : "Confirm Courier Booking"}
                </button>
              </form>
            </>
          )}

          {activePage === "tracking" && (
            <>
              <h2 className="mb-2 text-3xl font-bold text-gray-800">
                Track Shipment
              </h2>
              <p className="mb-6 text-gray-500">
                Enter your tracking ID to check your parcel status.
              </p>
              <form
                onSubmit={handleTracking}
                className="max-w-xl rounded-xl bg-white p-6 shadow-sm"
              >
                <label className="mb-2 block font-medium text-gray-700">
                  Tracking ID
                </label>
                <input
                  value={trackingId}
                  onChange={(e) => setTrackingId(e.target.value)}
                  required
                  className="mb-4 w-full rounded-lg border p-3 text-gray-800"
                  placeholder="Example: GCP-20261201-ABC123"
                />
                <button
                  disabled={submitting}
                  className="rounded-lg bg-blue-700 px-6 py-3 font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
                >
                  {submitting ? "Searching..." : "Track Now"}
                </button>
              </form>

              {trackingResult && (
                <div className="mt-6 max-w-xl rounded-xl bg-white p-6 shadow-sm">
                  <h3 className="mb-4 text-xl font-bold text-blue-800">
                    Shipment Details
                  </h3>
                  <p className="mb-2 text-gray-700">
                    <strong>Tracking ID:</strong> {trackingResult.tracking_number}
                  </p>
                  <p className="mb-2 text-gray-700">
                    <strong>Receiver:</strong> {trackingResult.receiver.name}
                  </p>
                  <p className="mb-2 text-gray-700">
                    <strong>Delivery Address:</strong>{" "}
                    {trackingResult.receiver.address_line_1},{" "}
                    {trackingResult.receiver.city},{" "}
                    {trackingResult.receiver.state}
                  </p>
                  <p className="mb-2 text-gray-700">
                    <strong>Category:</strong> {trackingResult.parcel.category}
                  </p>
                  <p className="mb-2 text-gray-700">
                    <strong>Estimated / Final Price:</strong> ₹
                    {trackingResult.final_price ??
                      trackingResult.estimated_price ??
                      "—"}
                  </p>
                  <p className="mb-2 text-gray-700">
                    <strong>Booking Date:</strong>{" "}
                    {formatDate(trackingResult.created_at)}
                  </p>
                  <p
                    className={`mt-4 inline-block rounded-full px-4 py-2 font-semibold ${statusBadgeClass(trackingResult.status)}`}
                  >
                    Status:{" "}
                    {STATUS_LABELS[trackingResult.status] ||
                      trackingResult.status}
                  </p>
                </div>
              )}
            </>
          )}

          {activePage === "shipments" && (
            <>
              <h2 className="mb-2 text-3xl font-bold text-gray-800">
                My Shipments
              </h2>
              <p className="mb-6 text-gray-500">
                View all your courier bookings stored in Supabase.
              </p>
              <div className="overflow-x-auto rounded-xl bg-white p-5 shadow-sm">
                {shipments.length === 0 ? (
                  <p className="py-5 text-gray-500">No shipments booked yet.</p>
                ) : (
                  <table className="w-full min-w-[780px] text-left text-sm">
                    <thead>
                      <tr className="border-b text-gray-500">
                        <th className="p-3">Tracking ID</th>
                        <th className="p-3">Receiver</th>
                        <th className="p-3">Category</th>
                        <th className="p-3">Price</th>
                        <th className="p-3">Date</th>
                        <th className="p-3">Status</th>
                        <th className="p-3">Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shipments.map((s) => (
                        <tr key={s.id} className="border-b text-gray-700">
                          <td className="p-3 font-semibold">
                            {s.tracking_number}
                          </td>
                          <td className="p-3">
                            {s.receiver.name} ({s.receiver.city})
                          </td>
                          <td className="p-3 capitalize">
                            {s.parcel.category}
                          </td>
                          <td className="p-3">
                            ₹{s.final_price ?? s.estimated_price ?? "—"}
                          </td>
                          <td className="p-3">{formatDate(s.created_at)}</td>
                          <td className="p-3">
                            <span
                              className={`rounded-full px-3 py-1 ${statusBadgeClass(s.status)}`}
                            >
                              {STATUS_LABELS[s.status] || s.status}
                            </span>
                          </td>
                          <td className="p-3">
                            {s.status === "PENDING_PICKUP" && (
                              <button
                                onClick={() => handleCancelBooking(s.id)}
                                disabled={submitting}
                                className="rounded border border-red-600 px-3 py-1 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-50"
                              >
                                Cancel
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </>
          )}

          {activePage === "profile" && (
            <>
              <h2 className="mb-6 text-3xl font-bold text-gray-800">
                My Profile
              </h2>
              <div className="max-w-2xl rounded-xl bg-white p-7 shadow-sm">
                <div className="mb-5 flex items-center gap-4">
                  <div className="text-5xl">👤</div>
                  <div>
                    <p className="font-bold text-gray-800">
                      {profile?.email || email}
                    </p>
                    <p className="text-sm text-gray-500">
                      Total Bookings: {shipments.length} • Synced with Supabase
                    </p>
                  </div>
                </div>

                <form onSubmit={handleProfileUpdate} className="space-y-4">
                  <div className="grid gap-4 md:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Full Name *
                      </label>
                      <input
                        required
                        minLength={2}
                        value={profileForm.full_name}
                        onChange={(e) =>
                          setProfileForm({
                            ...profileForm,
                            full_name: e.target.value,
                          })
                        }
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Phone Number
                      </label>
                      <input
                        type="tel"
                        inputMode="tel"
                        pattern={PHONE_PATTERN}
                        title={PHONE_TITLE}
                        value={profileForm.phone}
                        onChange={(e) =>
                          setProfileForm({
                            ...profileForm,
                            phone: sanitizePhoneInput(e.target.value),
                          })
                        }
                        className="w-full rounded-lg border p-3 text-gray-800"
                        placeholder="+919876543210"
                      />
                    </div>
                    <div className="md:col-span-2">
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Address Line 1
                      </label>
                      <input
                        value={profileForm.address_line_1}
                        onChange={(e) =>
                          setProfileForm({
                            ...profileForm,
                            address_line_1: e.target.value,
                          })
                        }
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        City
                      </label>
                      <input
                        value={profileForm.city}
                        onChange={(e) =>
                          setProfileForm({
                            ...profileForm,
                            city: e.target.value,
                          })
                        }
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        State
                      </label>
                      <input
                        value={profileForm.state}
                        onChange={(e) =>
                          setProfileForm({
                            ...profileForm,
                            state: e.target.value,
                          })
                        }
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Postal Code
                      </label>
                      <input
                        value={profileForm.postal_code}
                        onChange={(e) =>
                          setProfileForm({
                            ...profileForm,
                            postal_code: e.target.value,
                          })
                        }
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-sm font-medium text-gray-700">
                        Country
                      </label>
                      <input
                        value={profileForm.country}
                        onChange={(e) =>
                          setProfileForm({
                            ...profileForm,
                            country: e.target.value,
                          })
                        }
                        className="w-full rounded-lg border p-3 text-gray-800"
                      />
                    </div>
                  </div>
                  <button
                    disabled={submitting}
                    className="rounded-lg bg-blue-700 px-6 py-3 font-semibold text-white hover:bg-blue-800 disabled:opacity-60"
                  >
                    {submitting ? "Saving..." : "Save Profile"}
                  </button>
                </form>
              </div>
            </>
          )}

          {message && (
            <div
              className={`mt-6 max-w-4xl rounded-lg p-4 font-medium ${
                messageError
                  ? "bg-red-50 text-red-700"
                  : "bg-green-50 text-green-800"
              }`}
            >
              {message}
            </div>
          )}

          <footer className="mt-10 border-t pt-5 text-center text-sm text-gray-400">
            © 2026 QuickCourier Customer Portal
          </footer>
        </main>
      </div>
    </div>
  );
}
