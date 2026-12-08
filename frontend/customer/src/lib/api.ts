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

  const isAuthenticatedRequest =
    Boolean(token) || headers.has("Authorization");

  const response = await fetch(`${API_BASE_URL}/api/v1${endpoint}`, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => ({}));

  // Handle expired sessions only for authenticated requests.
  if (response.status === 401 && isAuthenticatedRequest) {
    if (typeof window !== "undefined") {
      localStorage.removeItem("customer_access_token");

      // Use an absolute URL for the homepage redirect.
      window.location.href = new URL("/", window.location.origin).toString();
    }

    throw new Error("Session expired. Please log in again.");
  }

  // Handle login errors and other API errors normally.
  if (!response.ok) {
    const errorMessage = Array.isArray(data.detail)
      ? data.detail
          .map((item: unknown) => {
            if (
              typeof item === "object" &&
              item !== null &&
              "msg" in item &&
              typeof item.msg === "string"
            ) {
              return item.msg;
            }

            return String(item);
          })
          .join(", ")
      : data.detail || data.message || "Something went wrong";

    throw new Error(errorMessage);
  }

  return data;
}