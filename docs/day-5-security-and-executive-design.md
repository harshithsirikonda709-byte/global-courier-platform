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

---

## 5. Finalized Security Architecture Extensions (Phases 2–11, Migrations 005 & 006)

### Database Hardening & Audit Extensions
1. **API Input & Upstream Error Hardening (`backend/app/api/deps.py`, `backend/app/services/supabase.py`):**
   - Added `validate_uuid()` on all path/query `booking_id`, `driver_id`, `user_id`, and `partner_id` parameters before interpolating filters into PostgREST queries (`422` validation failure prior to DB access).
   - Hardened `SupabaseClient._request()` to safely extract upstream errors from JSON/non-JSON responses without unhandled `500` `JSONDecodeError`.
2. **Booking Status Audit Trail (`public.booking_status_history`, Migration `005` & `006`):**
   - Direct `INSERT`/`UPDATE`/`DELETE` revoked from `authenticated`; populated strictly by `SECURITY DEFINER` trigger `record_booking_status_history()` (`set search_path = ''`), capturing `previous_status`, `new_status`, `changed_by`, trusted `actor_role`, `notes`, and timestamp.
3. **Executive Lifecycle, Parcel Condition & Server-Side Price Integrity (`database/005_customer_booking_tracking_executive_inspection.sql`):**
   - Added `set_pickup_executive_status(uuid, boolean)` (`is_privileged_caller()` gated) and `accept_pickup_assignment(uuid, uuid)` (`FOR UPDATE` row-locked, active assigned executive only).
   - Added `public.calculate_courier_price(...)` in PostgreSQL matching `backend/app/services/pricing.py`; `inspect_parcel_and_pickup()` computes the canonical `final_price` server-side from booking route/category and actual measurements, and raises `42501` if any direct caller attempts to pass a mismatched `p_final_price` (`ParcelInspectRequest` also sets `extra="forbid"` to block client price overrides).
   - Extended `bookings` and `parcel_inspections` with `parcel_condition` (`GOOD | MINOR_DAMAGE | DAMAGED | TAMPERED`), `pickup_accepted_at`, `pickup_completed_at`, and `pickup_completion_notes` without granting customer `UPDATE` privileges on any of these fields.
4. **Courier Partner & Append-Only Handover Audit (`database/006_partner_handover_and_workflow.sql`):**
   - Added `public.courier_partners` and `public.booking_handovers` with RLS isolation; customers can only `SELECT` handover records belonging to their own bookings and direct REST writes to `booking_handovers` are blocked even for authenticated admins.
   - `record_partner_handover()` preserves append-only handover audit history (`is_current` / `superseded_at` and partial unique index `uq_booking_handovers_current_booking`): implicit overwrites are rejected unless `p_allow_rehandover=true`, which supersedes the prior row cleanly without overwriting its consignment/receipt history and inserts a new active audit row.
   - Added `register_courier_partner`, `set_courier_partner_status`, extended `update_booking_workflow_status` with optional workflow audit `p_notes` and Admin cancellation of `PENDING_PICKUP` bookings, added `"Admins view all customer profiles"` RLS policy on `customer_profiles`, and added indexes on `bookings(assigned_driver_id)` and `bookings(courier_partner_id)`.
