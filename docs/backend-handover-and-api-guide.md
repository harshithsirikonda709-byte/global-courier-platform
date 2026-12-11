# Global Courier Platform – Backend Architecture, API & Handover Guide

**Branch:** `feature/charan-backend`  
**Framework:** FastAPI + Supabase (PostgreSQL, Auth, PostgREST, RLS)

---

## 1. Backend Architecture Overview

- **API Layer (`backend/app/main.py`, `backend/app/api/routes/`):**
  - FastAPI application mounted under `/api/v1` plus `GET /health`.
  - Routers:
    - `auth.py`: `/api/v1/auth/*` — registration, password login, refresh, logout, and session summary.
    - `customers.py`: `/api/v1/customers/me` — authenticated customer profile read/update.
    - `pricing.py`: `/api/v1/pricing/calculate` — server-side shipping price estimate engine.
    - `bookings.py`: `/api/v1/bookings/*` — customer booking creation, listing, detail retrieval, permitted pre-pickup edits, tracking timeline, inspection view, and eligible cancellation.
    - `driver.py`: `/api/v1/driver/*` — active pickup executive assigned work, pickup acceptance, parcel inspection & final pricing, workflow status progression, and executive profile management.
    - `admin.py`: `/api/v1/admin/*` — customer management, booking management, executive registration/status/assignment, parcel inspections, courier partner management, partner handovers, workflow status & cancellations, and real database-backed operational statistics.
- **Security & Auth (`backend/app/api/deps.py`):**
  - Verifies Supabase JWT signatures (`HS256`, `ES256`/`RS256` JWKS, or `AUTO` mode) with `iss`, `aud="authenticated"`, `exp`, and UUID `sub` validation.
  - Resolves roles strictly from trusted JWT claims (`role` or `app_metadata.role`); editable `user_metadata.role` and request headers are never trusted.
  - Validates path/query UUIDs via `validate_uuid()` before PostgREST filter queries run.
- **Database Service Client (`backend/app/services/supabase.py`):**
  - Uses caller's bearer JWT (`Authorization: Bearer <token>`) against Supabase Auth & PostgREST so PostgreSQL RLS policies and column-level grants are enforced on every operation.
  - Never exposes `SUPABASE_SERVICE_ROLE_KEY` to clients.
- **Pricing Engine (`backend/app/services/pricing.py`):**
  - Chargeable weight: `max(dead_weight_kg, (L * W * H) / 5000)`.
  - Base fee (`50.00` INR up to `0.5` kg) + `40.00` INR per extra kg.
  - Category surcharges (`document: 0`, `general: 0`, `clothing: 20`, `electronics: 100`, `perishable: 120`, `fragile: 150`), packaging surcharges (`ORIGINAL: 0`, `REPACKAGED: 50`, `CUSTOM_CRATING: 200`, `DAMAGED: 0`), interstate routing surcharge (`80.00` INR when pickup and receiver states differ), and `18%` GST.

---

## 2. Database Schema, RLS & Migration Order

Apply migrations in strict order against your staging/target Supabase SQL Editor:

1. [`database/001_initial_schema.sql`](../database/001_initial_schema.sql) — `public.customer_profiles`, `on_auth_user_created` trigger (`ON CONFLICT DO NOTHING`), customer RLS & column update grants.
2. [`database/002_bookings_schema.sql`](../database/002_bookings_schema.sql) — `public.bookings`, customer ownership RLS, column-level update grants, `cancel_customer_booking(uuid)` RPC.
3. [`database/003_pickup_processing_schema.sql`](../database/003_pickup_processing_schema.sql) — initial pickup assignment, inspection, and workflow RPCs.
4. [`database/004_booking_security_and_executive_foundation.sql`](../database/004_booking_security_and_executive_foundation.sql) — `public.pickup_executives`, `public.parcel_inspections` (unique per booking), JWT-based `is_privileged_caller()`, parameterless `is_authorized_executive()`, `register_pickup_executive()`, hardened `assign_pickup_executive()`, `inspect_parcel_and_pickup()`, and `update_booking_workflow_status()` with `FOR UPDATE` row locks.
5. [`database/005_customer_booking_tracking_executive_inspection.sql`](../database/005_customer_booking_tracking_executive_inspection.sql) — `public.booking_status_history` audit table & `record_booking_status_history()` trigger, `parcel_condition` & pickup acceptance/completion timestamps, `set_pickup_executive_status()`, `accept_pickup_assignment()`, and extended 13-arg `inspect_parcel_and_pickup()`.
6. [`database/006_partner_handover_and_workflow.sql`](../database/006_partner_handover_and_workflow.sql) — `public.courier_partners`, `public.booking_handovers`, admin customer-profile read policy, production foreign-key indexes, `register_courier_partner()`, `set_courier_partner_status()`, `record_partner_handover()`, and updated 4-arg `update_booking_workflow_status()` supporting admin notes & pre-pickup cancellation.

### RLS SQL Verification Scripts (Non-Destructive `BEGIN ... ROLLBACK`)
Run in order after migrations `001`–`006`:
- [`database/test_profile_rls.sql`](../database/test_profile_rls.sql)
- [`database/test_bookings_rls.sql`](../database/test_bookings_rls.sql)
- [`database/test_pickup_processing_rls.sql`](../database/test_pickup_processing_rls.sql)
- [`database/test_phase3_to_6_rls.sql`](../database/test_phase3_to_6_rls.sql)
- [`database/test_phase7_to_11_rls.sql`](../database/test_phase7_to_11_rls.sql)

---

## 3. Booking Status Lifecycle & Intermediary Model

Approved workflow states:
- `PENDING_PICKUP` -> Customer can cancel or edit permitted contact/address fields; Admin can cancel or assign pickup executive (`-> PICKUP_ASSIGNED`).
- `PICKUP_ASSIGNED` -> Executive accepts job; active assigned executive inspects parcel and collects it (`-> PICKED_UP`); customer can edit permitted pre-pickup fields; Admin can reassign or cancel.
- `PICKED_UP` -> Parcel inspected and final price recorded; Admin records courier partner handover (`-> IN_TRANSIT`) or executive/admin advances (`-> IN_TRANSIT`).
- `IN_TRANSIT` -> Physical custody transferred to authorized courier partner (consignment/AWB recorded in `booking_handovers`); Admin/Executive advances `-> OUT_FOR_DELIVERY`.
- `OUT_FOR_DELIVERY` -> Final delivery leg; Admin/Executive marks `-> DELIVERED`.
- `DELIVERED` / `CANCELLED` -> Terminal states (no further workflow transitions permitted).

*Business Rule Note:* AIVA operates as an intermediary; authorized logistics partners handle long-distance carriage. Handover endpoints record consignment references, receipt IDs, and timestamps manually provided by operators; no unverified live external carrier webhook/API integration is claimed.

---

## 4. API Endpoint Reference (`/api/v1`)

All protected endpoints require `Authorization: Bearer <supabase_jwt>`. Standard error payload format: `{ "detail": "<error message or validation list>" }`.

### 4.1 Authentication & Session (`/api/v1/auth`)
- `POST /api/v1/auth/register` (`201` session / `202` email confirmation pending) — `{ email, password, full_name, phone? }`
- `POST /api/v1/auth/login` (`200`) — `{ email, password }` -> `AuthSession`
- `POST /api/v1/auth/refresh` (`200`) — `{ refresh_token }` -> refreshed `AuthSession`
- `POST /api/v1/auth/logout` (`200`, Bearer required) — revokes Supabase session -> `{ "message": "Logged out successfully" }`
- `GET /api/v1/auth/session` (`200`, Bearer required) — returns `{ user_id, role, email, expires_at }`

### 4.2 Customer Profile & Pricing
- `GET /api/v1/customers/me` (`200`, Customer) -> `CustomerProfile`
- `PUT /api/v1/customers/me` (`200`, Customer) -> update `full_name`, `phone`, address fields
- `POST /api/v1/pricing/calculate` (`200`, Public) -> `{ weight_kg, length_cm, width_cm, height_cm, category, packaging_status?, pickup_state, receiver_state }` -> `PricingCalculateResponse`

### 4.3 Customer Bookings & Tracking (`/api/v1/bookings`)
- `POST /api/v1/bookings` (`201`, Customer) -> create booking (`BookingCreateRequest`) -> `BookingResponse`
- `GET /api/v1/bookings` (`200`, Customer, optional `?status=`) -> `BookingListResponse`
- `GET /api/v1/bookings/{booking_id}` (`200`, Owner) -> `BookingResponse`
- `PATCH /api/v1/bookings/{booking_id}` (`200`, Owner while `PENDING_PICKUP` or `PICKUP_ASSIGNED`) -> edit permitted contact/address/slot/description/instructions only (`400` after pickup)
- `POST /api/v1/bookings/{booking_id}/cancel` (`200`, Owner while `PENDING_PICKUP`) -> `BookingCancelResponse`
- `GET /api/v1/bookings/{booking_id}/tracking` (`200`, Owner) -> `BookingTrackingResponse` (timeline `history`, `inspection`, `handover`, `pricing_breakdown`)
- `GET /api/v1/bookings/track/{tracking_number}` (`200`, Owner) -> `BookingTrackingResponse`
- `GET /api/v1/bookings/{booking_id}/inspections` (`200`, Owner) -> `list[ParcelInspectionRecordResponse]`

**Sample `POST /api/v1/bookings` Request:**
```json
{
  "pickup": {
    "name": "Charan Teja",
    "phone": "+919876543210",
    "address_line_1": "123 Jubilee Hills",
    "city": "Hyderabad",
    "state": "Telangana",
    "postal_code": "500033",
    "country": "India",
    "pickup_date": "2026-12-12",
    "pickup_time_slot": "09:00 - 12:00"
  },
  "receiver": {
    "name": "Uma Sharma",
    "phone": "+919876543211",
    "address_line_1": "456 Indiranagar",
    "city": "Bengaluru",
    "state": "Karnataka",
    "postal_code": "560038",
    "country": "India"
  },
  "parcel": {
    "category": "electronics",
    "description": "Laptop",
    "length_cm": 35,
    "width_cm": 25,
    "height_cm": 10,
    "estimated_weight_kg": 2.5
  }
}
```

### 4.4 Pickup Executive Operations (`/api/v1/driver` — Role: `driver` / `pickup_executive` with `is_active=true`, or `admin`)
- `GET /api/v1/driver/profile` (`200`) / `PUT /api/v1/driver/profile` (`200`, updates `phone`, `vehicle_type`, `vehicle_number`)
- `GET /api/v1/driver/bookings` (`200`, optional `?status=`) -> assigned bookings only
- `GET /api/v1/driver/bookings/{booking_id}` (`200`) -> assigned booking detail
- `POST /api/v1/driver/bookings/{booking_id}/accept` (`200`) -> sets `pickup_accepted_at`
- `POST /api/v1/driver/bookings/{booking_id}/inspect` (`200`) -> records `actual_weight_kg`, `actual_length_cm`, `actual_width_cm`, `actual_height_cm`, `packaging_status`, `packaging_condition`, `parcel_condition`, `inspection_notes`, `pickup_completion_notes`; calculates `final_price` + `pricing_breakdown`; marks `PICKED_UP`; inserts `parcel_inspections` row (`400`/`502` on duplicate)
- `GET /api/v1/driver/bookings/{booking_id}/inspections` (`200`) -> read inspection audit records
- `PATCH /api/v1/driver/bookings/{booking_id}/status` (`200`) -> `{ "status": "IN_TRANSIT" | "OUT_FOR_DELIVERY" | "DELIVERED", "notes": "..." }`

### 4.5 Admin Operations & Management (`/api/v1/admin` — Role: `admin` or `service_role`)
- **Customers:** `GET /api/v1/admin/customers`, `GET /api/v1/admin/customers/{user_id}`
- **Bookings & Workflow:** `GET /api/v1/admin/bookings`, `GET /api/v1/admin/bookings/{booking_id}`, `POST /api/v1/admin/bookings/{booking_id}/assign`, `PATCH /api/v1/admin/bookings/{booking_id}/status`, `GET /api/v1/admin/bookings/{booking_id}/tracking`
- **Executives:** `GET /api/v1/admin/executives`, `GET /api/v1/admin/executives/{user_id}`, `POST /api/v1/admin/executives`, `PATCH /api/v1/admin/executives/{user_id}/status`
- **Inspections:** `GET /api/v1/admin/inspections`, `GET /api/v1/admin/bookings/{booking_id}/inspections`
- **Courier Partners & Handovers:**
  - `GET /api/v1/admin/partners` (`?active_only=true|false`)
  - `POST /api/v1/admin/partners` (`CourierPartnerCreateRequest`)
  - `PATCH /api/v1/admin/partners/{partner_id}/status` (`{ "is_active": true|false }`)
  - `POST /api/v1/admin/bookings/{booking_id}/handover` (`{ partner_id, consignment_number, handed_over_at?, receipt_reference?, handover_notes?, transition_to_in_transit?, allow_rehandover? }`)
  - `GET /api/v1/admin/bookings/{booking_id}/handover` (latest active handover)
  - `GET /api/v1/admin/bookings/{booking_id}/handovers` (complete append-only handover audit history)
- **Operational Stats:** `GET /api/v1/admin/stats` -> database-backed customer, booking, status breakdown, executive, partner, inspection, handover, and revenue totals.

---

## 5. Environment Setup, Local Run & Testing

### Required Backend Environment Variables (`backend/.env` — never commit real keys)
- `SUPABASE_URL`: Project URL (`https://<project-ref>.supabase.co`)
- `SUPABASE_ANON_KEY`: Supabase public anon key
- `SUPABASE_JWT_ALGORITHM`: `ES256`, `RS256`, `HS256`, or `AUTO`
- `SUPABASE_JWT_SECRET`: Required when `HS256` or `AUTO` with HS256 tokens is used
- `CORS_ALLOWED_ORIGINS`: e.g. `["http://localhost:3000"]`
- `ENVIRONMENT`: e.g. `development` or `staging`

### Local Backend Commands
```powershell
cd backend
.\.venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```
- Swagger UI: `http://127.0.0.1:8000/docs`
- Complete unit/integration test suite:
```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
- Live Supabase PostgREST + concurrency verification (after setting `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `TEST_EMAIL`, `TEST_PASSWORD`, and `SUPABASE_SERVICE_ROLE_KEY`):
```powershell
cd backend
.\.venv\Scripts\python.exe scripts/verify_day5_security_live.py
```

---

## 6. Known Limitations & External Dependencies
1. **Staging Database Migrations (`004`, `005`, `006`) Pending Manual SQL Execution:** Local development checks against `https://sryqemwoonnwvvlppkyg.supabase.co` previously observed migrations `004`+ not yet applied (`404` on `/rest/v1/pickup_executives`). Apply `004`, `005`, and `006` and execute the 5 RLS verification scripts in Supabase SQL Editor, then run `verify_day5_security_live.py` against staging before production rollout.
2. **External Logistics Partner & Payment Integrations:** Partner handovers store operator-entered consignment numbers and receipt references under AIVA's intermediary model; live external carrier tracking APIs and merchant payment gateway webhooks are deferred to carrier/payment provider onboarding.
3. **Frontend Screens for Admin / Driver:** Customer portal integration (`frontend/customer`) targets existing `/auth/*`, `/customers/me`, `/pricing/calculate`, and `/bookings/*` APIs; admin and pickup executive UI views remain separate frontend workstreams.
