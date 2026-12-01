const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000/api/v1";

export type ParcelCategory =
  | "document"
  | "electronics"
  | "clothing"
  | "fragile"
  | "perishable"
  | "general";

export interface CustomerProfile {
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

export interface PickupDetails {
  name: string;
  phone: string;
  address_line_1: string;
  address_line_2?: string | null;
  city: string;
  state: string;
  postal_code: string;
  country: string;
  pickup_date?: string | null;
  pickup_time_slot?: string | null;
}

export interface ReceiverDetails {
  name: string;
  phone: string;
  email?: string | null;
  address_line_1: string;
  address_line_2?: string | null;
  city: string;
  state: string;
  postal_code: string;
  country: string;
}

export interface ParcelDetails {
  category: ParcelCategory;
  description?: string | null;
  length_cm: number;
  width_cm: number;
  height_cm: number;
  estimated_weight_kg: number;
}

export interface BookingResponse {
  id: string;
  tracking_number: string;
  customer_id: string;
  status: string;
  pickup: PickupDetails;
  receiver: ReceiverDetails;
  parcel: ParcelDetails;
  special_instructions?: string | null;
  estimated_price?: number | null;
  final_price?: number | null;
  created_at: string;
  updated_at: string;
}

export interface PricingQuote {
  base_fee: number;
  chargeable_weight_kg: number;
  volumetric_weight_kg: number;
  weight_fee: number;
  category_surcharge: number;
  packaging_surcharge: number;
  interstate_fee: number;
  subtotal: number;
  tax_amount: number;
  total_price: number;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function formatErrorDetail(detail: unknown): string {
  if (!detail) return "Request failed";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && "msg" in item) {
          const loc = Array.isArray((item as { loc?: unknown[] }).loc)
            ? (item as { loc: unknown[] }).loc.slice(1).join(".")
            : "";
          return loc ? `${loc}: ${(item as { msg: string }).msg}` : String((item as { msg: string }).msg);
        }
        return JSON.stringify(item);
      })
      .join("; ");
  }
  return "Request failed";
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<{ status: number; data: T }> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  } catch {
    throw new ApiError(
      "Unable to reach the backend server. Ensure FastAPI is running on http://127.0.0.1:8000.",
      0
    );
  }

  const data = await res.json().catch(() => null);

  if (!res.ok) {
    const message = formatErrorDetail(data?.detail);
    throw new ApiError(message, res.status);
  }

  return { status: res.status, data: data as T };
}
