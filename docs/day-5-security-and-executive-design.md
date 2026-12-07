# Day 5 – Booking Security Hardening & Pickup Executive Backend Foundation

**Developer:** Charan  
**Branch:** `fix/booking-security-hardening`  
**Date:** 30 November 2026

---

## 1. Booking Database Security Audit & Hardening (Task 1)

### Vulnerabilities Identified & Fixed
1. **Unrestricted Trigger & Function Defaults (`database/002_bookings_schema.sql`):**
   - Tightened customer `INSERT` RLS policy so customers can only create rows with `status = 'PENDING_PICKUP'` and `NULL` operational/pricing fields (`assigned_driver_id`, `actual_*`, `packaging_*`, `final_price`).
   - Tightened customer `UPDATE` RLS policy so customers can only edit rows while `status in ('PENDING_PICKUP', 'PICKUP_ASSIGNED')`.
   - Enforced column-level `UPDATE` grants exclusively on customer-editable pickup/receiver contact fields, `parcel_description`, and `special_instructions`.
   - Revoked default `PUBLIC` and `anon` execute grants on `cancel_customer_booking(uuid)` and added `auth.uid() IS NOT NULL` verification.
2. **Privileged RPC Self-Assignment / Tampering Hole (`database/003_pickup_processing_schema.sql` & `004`):**
   - **Live Finding:** Before hardening, `assign_pickup_executive`, `inspect_parcel_and_pickup`, and `update_booking_workflow_status` were `SECURITY DEFINER` RPCs granted to `authenticated` without checking caller role. Live testing confirmed a customer could call `/rest/v1/rpc/assign_pickup_executive` directly and assign themselves as driver.
   - **Fix:** Enforced internal `app_metadata.role` / `service_role` / `public.pickup_executives` authorization checks inside every privileged RPC, raising PostgreSQL `42501 (insufficient_privilege)` for unauthorized callers.
3. **API Role-Spoofing Vulnerability (`backend/app/api/deps.py`):**
   - **Fix:** Removed `X-User-Role` header trust and editable `user_metadata.role` trust from `get_user_role()`. Roles are now resolved strictly from verified JWT `role` or `app_metadata.role` claims.

### Protected vs. Editable Columns on `public.bookings`

| Column Group | Customer `authenticated` Access | Admin / Executive Authorized Operation |
|---|---|---|
| `pickup_*` / `receiver_*` / `parcel_description` / `special_instructions` | `SELECT`, column-level `UPDATE` (pre-pickup only) | Read & inspect |
| `status` | `SELECT` only (cancelled solely via `cancel_customer_booking` when `PENDING_PICKUP`) | `assign_pickup_executive`, `inspect_parcel_and_pickup`, `update_booking_workflow_status` |
| `assigned_driver_id` | `SELECT` only | `assign_pickup_executive` (admin / `service_role` only) |
| `actual_weight_kg`, `actual_length_cm`, `actual_width_cm`, `actual_height_cm`, `packaging_status`, `packaging_condition`, `inspection_notes` | `SELECT` only | `inspect_parcel_and_pickup` (active assigned executive / admin only) |
| `estimated_price`, `final_price` | `SELECT` only | Server-side pricing engine on create / inspection |

---

## 2. Database & Backend Security Tests (Task 2)

| Test Artifact | Coverage |
|---|---|
| `database/test_bookings_rls.sql` | Cross-customer isolation (`SELECT`/`UPDATE`/cancel RPC), `42501` column-level `UPDATE` rejection across all protected fields, spoofed `INSERT` rejection, rejection of customer calls to `assign_pickup_executive` / `inspect_parcel_and_pickup` / `update_booking_workflow_status` / `pickup_executives`, eligible vs. ineligible cancellation checks. |
| `database/test_pickup_processing_rls.sql` | Rejects customer (`user_metadata` spoof) from assigning drivers, validates `app_metadata.role = 'admin'` assignment to active executive, enforces executive RLS isolation, verifies deactivated executive denial, blocks executive post-pickup cancellation & state skipping, records `parcel_inspections` audit row, validates workflow state transitions. |
| `backend/tests/test_pickup_processing.py` | 17 unit/integration tests including `test_role_spoofing_via_header_rejected`, `test_role_spoofing_via_user_metadata_rejected`, `test_driver_cannot_cancel_post_pickup_booking`, `test_admin_can_cancel_in_transit_booking`, and executive profile tests. |
| `backend/scripts/verify_day5_security_live.py` | Live Supabase PostgREST verification hitting `auth/v1` + `rest/v1/bookings` + `rest/v1/pickup_executives` + `rest/v1/rpc/...`. |

---

## 3. Pickup Executive Backend Foundation (Task 3)

### Database Table: `public.pickup_executives` (`database/004_booking_security_and_executive_foundation.sql`)
- `user_id` (`uuid`, PK, FK $\rightarrow$ `auth.users.id`)
- `employee_code` (`text`, unique)
- `full_name`, `phone`, `vehicle_type` (`BIKE | SCOOTER | VAN | TRUCK`), `vehicle_number`
- `service_city`, `service_state`, `is_active` (`boolean`)
- **RLS & Authorization:** Executives can read their own profile and update only `(phone, vehicle_type, vehicle_number)` when `is_active = true`. Registration uses `public.register_pickup_executive` (`SECURITY DEFINER`), restricted strictly to admins (`app_metadata.role = 'admin'`) and `service_role`. Parameterless `public.is_authorized_executive()` verifies `auth.uid()` is active (`is_active = true`), immediately blocking deactivated executives even if JWT claims are cached.

### Implemented Endpoints
| Method | Endpoint | Authorization | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/admin/executives` | Admin (`app_metadata.role = admin`) | List active/all pickup executives |
| `POST` | `/api/v1/admin/executives` | Admin | Register a new pickup executive via `register_pickup_executive` RPC |
| `POST` | `/api/v1/admin/bookings/{id}/assign` | Admin | Assign an active executive (`PENDING_PICKUP` $\rightarrow$ `PICKUP_ASSIGNED`) |
| `GET` | `/api/v1/driver/profile` | Executive / Admin | Get own pickup executive profile |
| `PUT` | `/api/v1/driver/profile` | Executive / Admin | Update own phone and vehicle info |
| `GET` | `/api/v1/driver/bookings` | Executive / Admin | Retrieve bookings assigned to caller |
| `PATCH` | `/api/v1/driver/bookings/{id}/status` | Executive (assigned) / Admin | Executives advance forward (`PICKED_UP` $\rightarrow$ `IN_TRANSIT` $\rightarrow$ `OUT_FOR_DELIVERY` $\rightarrow$ `DELIVERED`); only Admin can cancel post-pickup shipments |

---

## 4. Parcel Inspection Schema & API Design (Task 4)

### Database Table: `public.parcel_inspections`
Records an immutable audit trail each time a parcel is physically inspected at pickup:
- `id` (`uuid`, PK)
- `booking_id` (`uuid`, FK $\rightarrow$ `public.bookings.id`)
- `inspector_id` (`uuid`, FK $\rightarrow$ `auth.users.id`)
- `actual_weight_kg`, `actual_length_cm`, `actual_width_cm`, `actual_height_cm` (`numeric(8,2) > 0`)
- `packaging_condition` (`INTACT | MINOR_WEAR | DAMAGED | UNSAFE`)
- `packaging_status` (`ORIGINAL | REPACKAGED | CUSTOM_CRATING | DAMAGED`)
- `inspection_notes` (`text`)
- `calculated_final_price` (`numeric(10,2) >= 0`)
- `inspected_at`, `created_at` (`timestamptz`)
- **RLS & Concurrency:** `INSERT`/`UPDATE`/`DELETE` revoked from `authenticated` customers; written atomically only by `inspect_parcel_and_pickup` RPC. Enforces a unique index (`uq_parcel_inspections_booking_id`) on `booking_id` plus `SELECT ... FOR UPDATE` row locking and conditional status updates (`WHERE status = ...`) across `assign_pickup_executive`, `inspect_parcel_and_pickup`, and `update_booking_workflow_status` to prevent stale-status races and duplicate inspection records. Customers can read inspection records only for their own bookings; active executives can read records for assigned bookings.

### Implemented Inspection Endpoints
| Method | Endpoint | Authorization | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/driver/bookings/{id}/inspect` | Active Executive (assigned) / Admin | Validates measurements, packaging condition & status, computes `final_price`, transitions booking to `PICKED_UP`, and logs row in `parcel_inspections`. |
| `GET` | `/api/v1/driver/bookings/{id}/inspections` | Active Executive (assigned) / Admin | View inspection history for an assigned booking. |
| `GET` | `/api/v1/admin/bookings/{id}/inspections` | Admin | View inspection history for any booking. |
