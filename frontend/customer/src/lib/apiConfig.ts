/**
 * Frontend Architecture Configuration for FastAPI & Supabase Integration
 */

export interface PlatformEnvironmentConfig {
  fastApiBaseUrl: string | null;
  supabaseUrl: string | null;
  supabaseAnonKey: string | null;
  isBackendConfigured: boolean;
}

export function getPlatformEnvironmentConfig(): PlatformEnvironmentConfig {
  const fastApiBaseUrl =
    process.env.NEXT_PUBLIC_API_BASE_URL || null;

  const supabaseUrl =
    process.env.NEXT_PUBLIC_SUPABASE_URL || null;

  const supabaseAnonKey =
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || null;

  return {
    fastApiBaseUrl,
    supabaseUrl,
    supabaseAnonKey,
    isBackendConfigured: Boolean(
      fastApiBaseUrl && supabaseUrl && supabaseAnonKey
    ),
  };
}

export const FASTAPI_ENDPOINTS = {
  bookings: '/api/v1/bookings',
  trackShipment: (trackingNumber: string) =>
    `/api/v1/shipments/track/${encodeURIComponent(trackingNumber)}`,
  authProfile: '/api/v1/customers/me',
} as const;