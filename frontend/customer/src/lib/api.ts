const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

export async function apiRequest(
  endpoint: string,
  options: RequestInit = {},
  token?: string
) {
  const headers = new Headers(options.headers);

  headers.set("Content-Type", "application/json");

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE_URL}/api/v1${endpoint}`, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => ({}));

  if (response.status === 401) {
    if (typeof window !== "undefined") {
      localStorage.removeItem("customer_access_token");
      window.location.href = "/";
    }

    throw new Error("Session expired. Please log in again.");
  }

  if (!response.ok) {
    const errorMessage = Array.isArray(data.detail)
      ? data.detail.map((item: any) => item.msg).join(", ")
      : data.detail || data.message || "Something went wrong";

    throw new Error(errorMessage);
  }

  return data;
}