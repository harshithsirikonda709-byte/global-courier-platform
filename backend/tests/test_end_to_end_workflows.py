import asyncio
import time
import unittest
from copy import deepcopy
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import jwt

from app.core.config import Settings
from app.main import app
from app.schemas.booking import ParcelCategory
from app.services.pricing import calculate_pricing
from app.services.supabase import SupabaseClient, SupabaseError


class InMemorySupabaseBackend:
    """Stateful in-memory backend enforcing role, ownership, workflow, and lock invariants for E2E tests."""

    def __init__(self, uid_cust_a: str, uid_cust_b: str, uid_exec1: str, uid_exec2: str, uid_admin: str):
        self.uid_cust_a = uid_cust_a
        self.uid_cust_b = uid_cust_b
        self.uid_exec1 = uid_exec1
        self.uid_exec2 = uid_exec2
        self.uid_admin = uid_admin

        self.now = "2026-12-10T10:00:00Z"
        self.profiles: dict[str, dict] = {
            uid_cust_a: {
                "user_id": uid_cust_a,
                "email": "cust_a@example.com",
                "full_name": "Customer Alpha",
                "phone": "+919876543210",
                "country": "India",
                "created_at": self.now,
                "updated_at": self.now,
            },
            uid_cust_b: {
                "user_id": uid_cust_b,
                "email": "cust_b@example.com",
                "full_name": "Customer Beta",
                "phone": "+919876543219",
                "country": "India",
                "created_at": self.now,
                "updated_at": self.now,
            },
        }
        self.executives: dict[str, dict] = {}
        self.bookings: dict[str, dict] = {}
        self.inspections: dict[str, dict] = {}
        self.partners: dict[str, dict] = {}
        self.handovers: dict[str, list[dict]] = {}
        self.history: list[dict] = []

    def _caller_context(self, token: str | None) -> tuple[str, str]:
        if not token:
            return "", "anon"
        claims = jwt.decode(token, options={"verify_signature": False})
        sub = str(claims.get("sub", ""))
        app_role = (claims.get("app_metadata") or {}).get("role")
        if app_role == "admin":
            return sub, "admin"
        if app_role == "driver":
            return sub, "driver"
        return sub, "customer"

    def _record_history(self, booking_id: str, prev_st: str | None, new_st: str, actor: str, role: str, notes: str | None = None):
        self.history.append(
            {
                "id": str(uuid4()),
                "booking_id": booking_id,
                "previous_status": prev_st,
                "new_status": new_st,
                "changed_by": actor or None,
                "actor_role": role,
                "notes": notes,
                "created_at": self.now,
            }
        )

    async def handle_request(
        self,
        method: str,
        path: str,
        body: dict | None,
        access_token: str | None = None,
        extra_headers: dict | None = None,
    ):
        caller_uid, caller_role = self._caller_context(access_token)

        # Auth endpoints
        if path == "/auth/v1/signup":
            token = jwt.encode(
                {"sub": self.uid_cust_a, "aud": "authenticated", "exp": int(time.time()) + 300, "iss": "https://test.example/auth/v1"},
                "c" * 32,
                algorithm="HS256",
            )
            return {"access_token": token, "refresh_token": "r1", "expires_in": 3600, "user": {"id": self.uid_cust_a}}

        if path == "/auth/v1/token?grant_type=password":
            token = jwt.encode(
                {"sub": self.uid_cust_a, "aud": "authenticated", "exp": int(time.time()) + 300, "iss": "https://test.example/auth/v1"},
                "c" * 32,
                algorithm="HS256",
            )
            return {"access_token": token, "refresh_token": "r1", "expires_in": 3600, "user": {"id": self.uid_cust_a}}

        # Customer profiles
        if path.startswith("/rest/v1/customer_profiles"):
            qs = parse_qs(urlparse(path).query)
            if "user_id" in qs:
                uid = qs["user_id"][0].removeprefix("eq.")
                if caller_role != "admin" and caller_uid != uid:
                    return []
                row = self.profiles.get(uid)
                return [deepcopy(row)] if row else []
            if caller_role != "admin":
                raise SupabaseError("Forbidden")
            return [deepcopy(p) for p in self.profiles.values()]

        # Bookings CRUD
        if path == "/rest/v1/bookings" and method == "POST":
            bid = str(uuid4())
            row = {
                "id": bid,
                "assigned_driver_id": None,
                "actual_weight_kg": None,
                "actual_length_cm": None,
                "actual_width_cm": None,
                "actual_height_cm": None,
                "packaging_status": None,
                "packaging_condition": None,
                "parcel_condition": None,
                "inspection_notes": None,
                "pickup_accepted_at": None,
                "pickup_completed_at": None,
                "pickup_completion_notes": None,
                "courier_partner_id": None,
                "partner_consignment_number": None,
                "handed_over_at": None,
                "final_price": None,
                "created_at": self.now,
                "updated_at": self.now,
                **(body or {}),
            }
            self.bookings[bid] = row
            self._record_history(bid, None, row["status"], caller_uid, caller_role)
            return [deepcopy(row)]

        if path.startswith("/rest/v1/bookings?") and method == "GET":
            qs = parse_qs(urlparse(path).query)
            rows = list(self.bookings.values())
            if "id" in qs:
                bid = qs["id"][0].removeprefix("eq.")
                rows = [r for r in rows if r["id"] == bid]
            if "tracking_number" in qs:
                tn = qs["tracking_number"][0].removeprefix("eq.")
                rows = [r for r in rows if r["tracking_number"] == tn]
            if "customer_id" in qs:
                cid = qs["customer_id"][0].removeprefix("eq.")
                if caller_role != "admin" and cid != caller_uid:
                    return []
                rows = [r for r in rows if r["customer_id"] == cid]
            if "assigned_driver_id" in qs:
                did = qs["assigned_driver_id"][0].removeprefix("eq.")
                rows = [r for r in rows if r.get("assigned_driver_id") == did]
            if "status" in qs:
                st = qs["status"][0].removeprefix("eq.")
                rows = [r for r in rows if r["status"] == st]
            return [deepcopy(r) for r in rows]

        if path.startswith("/rest/v1/bookings?") and method == "PATCH":
            qs = parse_qs(urlparse(path).query)
            bid = qs["id"][0].removeprefix("eq.")
            row = self.bookings.get(bid)
            if not row or row["customer_id"] != caller_uid:
                return []
            row.update(body or {})
            row["updated_at"] = self.now
            return [deepcopy(row)]

        # Booking history
        if path.startswith("/rest/v1/booking_status_history"):
            qs = parse_qs(urlparse(path).query)
            bid = qs["booking_id"][0].removeprefix("eq.")
            return [deepcopy(h) for h in self.history if h["booking_id"] == bid]

        # Parcel inspections
        if path.startswith("/rest/v1/parcel_inspections"):
            qs = parse_qs(urlparse(path).query)
            if "booking_id" in qs:
                bid = qs["booking_id"][0].removeprefix("eq.")
                insp = self.inspections.get(bid)
                return [deepcopy(insp)] if insp else []
            return [deepcopy(v) for v in self.inspections.values()]

        # Pickup executives
        if path.startswith("/rest/v1/pickup_executives"):
            qs = parse_qs(urlparse(path).query)
            if "user_id" in qs:
                uid = qs["user_id"][0].removeprefix("eq.")
                row = self.executives.get(uid)
                return [deepcopy(row)] if row else []
            rows = list(self.executives.values())
            if qs.get("is_active") == ["eq.true"]:
                rows = [r for r in rows if r["is_active"]]
            return [deepcopy(r) for r in rows]

        # Courier partners & handovers
        if path.startswith("/rest/v1/courier_partners"):
            qs = parse_qs(urlparse(path).query)
            if "id" in qs:
                pid = qs["id"][0].removeprefix("eq.")
                row = self.partners.get(pid)
                return [deepcopy(row)] if row else []
            rows = list(self.partners.values())
            if qs.get("is_active") == ["eq.true"]:
                rows = [r for r in rows if r["is_active"]]
            return [deepcopy(r) for r in rows]

        if path.startswith("/rest/v1/booking_handovers"):
            qs = parse_qs(urlparse(path).query)
            bid = qs["booking_id"][0].removeprefix("eq.")
            rows = self.handovers.get(bid, [])
            if qs.get("is_current") == ["eq.true"]:
                rows = [h for h in rows if h.get("is_current", True)]
            return [deepcopy(h) for h in rows]

        # RPCs
        if path == "/rest/v1/rpc/cancel_customer_booking":
            bid = (body or {})["booking_id"]
            row = self.bookings.get(bid)
            if not row or row["customer_id"] != caller_uid or row["status"] != "PENDING_PICKUP":
                raise SupabaseError("Booking not found or cannot be cancelled")
            row["status"] = "CANCELLED"
            self._record_history(bid, "PENDING_PICKUP", "CANCELLED", caller_uid, caller_role)
            return deepcopy(row)

        if path == "/rest/v1/rpc/register_pickup_executive":
            if caller_role != "admin":
                raise SupabaseError("Forbidden")
            uid = (body or {})["p_user_id"]
            rec = {
                "user_id": uid,
                "employee_code": body["p_employee_code"],
                "full_name": body["p_full_name"],
                "phone": body["p_phone"],
                "vehicle_type": body["p_vehicle_type"],
                "vehicle_number": body.get("p_vehicle_number"),
                "service_city": body["p_service_city"],
                "service_state": body["p_service_state"],
                "is_active": True,
                "created_at": self.now,
                "updated_at": self.now,
            }
            self.executives[uid] = rec
            return deepcopy(rec)

        if path == "/rest/v1/rpc/set_pickup_executive_status":
            if caller_role != "admin":
                raise SupabaseError("Forbidden")
            uid = (body or {})["p_user_id"]
            rec = self.executives.get(uid)
            if not rec:
                raise SupabaseError("Pickup executive not found")
            rec["is_active"] = body["p_is_active"]
            return deepcopy(rec)

        if path == "/rest/v1/rpc/assign_pickup_executive":
            if caller_role != "admin":
                raise SupabaseError("Forbidden")
            bid = body["p_booking_id"]
            did = body["p_driver_id"]
            exec_rec = self.executives.get(did)
            if not exec_rec or not exec_rec["is_active"]:
                raise SupabaseError("Target user is not an active pickup executive")
            row = self.bookings[bid]
            prev = row["status"]
            row["assigned_driver_id"] = did
            row["status"] = "PICKUP_ASSIGNED"
            self._record_history(bid, prev, "PICKUP_ASSIGNED", caller_uid, "admin")
            return deepcopy(row)

        if path == "/rest/v1/rpc/accept_pickup_assignment":
            bid = body["p_booking_id"]
            row = self.bookings[bid]
            if row["status"] != "PICKUP_ASSIGNED":
                raise SupabaseError("Must be PICKUP_ASSIGNED")
            row["pickup_accepted_at"] = self.now
            return deepcopy(row)

        if path == "/rest/v1/rpc/inspect_parcel_and_pickup":
            bid = body["p_booking_id"]
            row = self.bookings[bid]
            if row["status"] != "PICKUP_ASSIGNED" or bid in self.inspections:
                raise SupabaseError("Duplicate or invalid inspection state")
            server_price = calculate_pricing(
                weight_kg=body["p_actual_weight"],
                length_cm=body["p_actual_length"],
                width_cm=body["p_actual_width"],
                height_cm=body["p_actual_height"],
                category=ParcelCategory(row["parcel_category"]),
                packaging_status=body["p_packaging_status"],
                pickup_state=row.get("pickup_state") or "",
                receiver_state=row.get("receiver_state") or "",
            ).total_price
            submitted_price = body.get("p_final_price")
            if submitted_price is not None and (submitted_price < 0 or abs(submitted_price - server_price) > 0.01):
                raise SupabaseError(
                    f"Forbidden: Submitted final price ({submitted_price}) does not match server pricing rules ({server_price})"
                )
            row.update(
                {
                    "actual_weight_kg": body["p_actual_weight"],
                    "actual_length_cm": body["p_actual_length"],
                    "actual_width_cm": body["p_actual_width"],
                    "actual_height_cm": body["p_actual_height"],
                    "packaging_status": body["p_packaging_status"],
                    "packaging_condition": body["p_packaging_condition"],
                    "parcel_condition": body["p_parcel_condition"],
                    "inspection_notes": body.get("p_inspection_notes"),
                    "pickup_completion_notes": body.get("p_pickup_completion_notes"),
                    "pickup_completed_at": self.now,
                    "final_price": server_price,
                    "status": "PICKED_UP",
                }
            )
            self.inspections[bid] = {
                "id": str(uuid4()),
                "booking_id": bid,
                "inspector_id": caller_uid,
                "actual_weight_kg": body["p_actual_weight"],
                "actual_length_cm": body["p_actual_length"],
                "actual_width_cm": body["p_actual_width"],
                "actual_height_cm": body["p_actual_height"],
                "parcel_condition": body["p_parcel_condition"],
                "packaging_condition": body["p_packaging_condition"],
                "packaging_status": body["p_packaging_status"],
                "inspection_notes": body.get("p_inspection_notes"),
                "calculated_final_price": server_price,
                "inspected_at": self.now,
            }
            self._record_history(bid, "PICKUP_ASSIGNED", "PICKED_UP", caller_uid, caller_role)
            return deepcopy(row)

        if path == "/rest/v1/rpc/register_courier_partner":
            if caller_role != "admin":
                raise SupabaseError("Forbidden")
            pid = str(uuid4())
            rec = {
                "id": pid,
                "partner_code": body["p_partner_code"].upper(),
                "name": body["p_name"],
                "contact_name": body.get("p_contact_name"),
                "contact_phone": body.get("p_contact_phone"),
                "contact_email": body.get("p_contact_email"),
                "service_regions": body.get("p_service_regions", []),
                "is_active": body.get("p_is_active", True),
                "created_at": self.now,
                "updated_at": self.now,
            }
            self.partners[pid] = rec
            return deepcopy(rec)

        if path == "/rest/v1/rpc/record_partner_handover":
            if caller_role != "admin":
                raise SupabaseError("Forbidden")
            bid = body["p_booking_id"]
            pid = body["p_partner_id"]
            row = self.bookings[bid]
            prev = row["status"]
            existing_rows = self.handovers.setdefault(bid, [])
            active_rows = [h for h in existing_rows if h.get("is_current", True)]
            if active_rows:
                if not body.get("p_allow_rehandover", False):
                    raise SupabaseError("Booking already has an active partner handover record")
                for h in active_rows:
                    h["is_current"] = False
                    h["superseded_at"] = self.now
            next_st = "IN_TRANSIT" if body.get("p_transition_to_in_transit", True) and prev == "PICKED_UP" else prev
            handover = {
                "id": str(uuid4()),
                "booking_id": bid,
                "partner_id": pid,
                "consignment_number": body["p_consignment_number"],
                "handed_over_at": body.get("p_handed_over_at") or self.now,
                "handed_over_by": caller_uid,
                "receipt_reference": body.get("p_receipt_reference"),
                "handover_notes": body.get("p_handover_notes"),
                "is_current": True,
                "superseded_at": None,
                "tracking_mode": "INTERMEDIARY_HANDOVER",
                "created_at": self.now,
                "updated_at": self.now,
            }
            existing_rows.append(handover)
            row["courier_partner_id"] = pid
            row["partner_consignment_number"] = body["p_consignment_number"]
            row["handed_over_at"] = handover["handed_over_at"]
            row["status"] = next_st
            if next_st != prev or active_rows:
                self._record_history(bid, prev, next_st, caller_uid, "admin", body.get("p_handover_notes"))
            return deepcopy(handover)

        if path == "/rest/v1/rpc/update_booking_workflow_status":
            bid = body["p_booking_id"]
            new_st = body["p_new_status"]
            row = self.bookings[bid]
            prev = row["status"]
            allowed = {
                "PICKED_UP": ("IN_TRANSIT", "CANCELLED"),
                "IN_TRANSIT": ("OUT_FOR_DELIVERY", "CANCELLED"),
                "OUT_FOR_DELIVERY": ("DELIVERED", "CANCELLED"),
            }
            if new_st not in allowed.get(prev, ()):
                raise SupabaseError(f"Invalid transition {prev} -> {new_st}")
            row["status"] = new_st
            self._record_history(bid, prev, new_st, caller_uid, caller_role, body.get("p_notes"))
            return deepcopy(row)

        raise AssertionError(f"Unhandled mock endpoint: {method} {path}")


class EndToEndBackendScenarioTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        self.settings = Settings(
            _env_file=None,
            supabase_url="https://test.example",
            supabase_anon_key="public-anon-key",
            supabase_jwt_algorithm="HS256",
            supabase_jwt_secret="c" * 32,
            cors_allowed_origins=["http://localhost:3000"],
        )
        self.uid_cust_a = str(uuid4())
        self.uid_cust_b = str(uuid4())
        self.uid_exec1 = str(uuid4())
        self.uid_exec2 = str(uuid4())
        self.uid_admin = str(uuid4())

        self.backend = InMemorySupabaseBackend(
            self.uid_cust_a, self.uid_cust_b, self.uid_exec1, self.uid_exec2, self.uid_admin
        )

        for mod in (
            "app.api.deps.get_settings",
            "app.api.routes.auth.get_settings",
            "app.api.routes.customers.get_settings",
            "app.api.routes.bookings.get_settings",
            "app.api.routes.admin.get_settings",
            "app.api.routes.driver.get_settings",
        ):
            p = patch(mod, return_value=self.settings)
            p.start()
            self.addCleanup(p.stop)

        p_req = patch.object(SupabaseClient, "_request", side_effect=self.backend.handle_request)
        p_req.start()
        self.addCleanup(p_req.stop)
        self.addAsyncCleanup(self.client.aclose)

        self.cust_a_headers = self._auth_headers(self.uid_cust_a, "customer")
        self.cust_b_headers = self._auth_headers(self.uid_cust_b, "customer")
        self.exec1_headers = self._auth_headers(self.uid_exec1, "driver")
        self.exec2_headers = self._auth_headers(self.uid_exec2, "driver")
        self.admin_headers = self._auth_headers(self.uid_admin, "admin")

    def _auth_headers(self, sub: str, role: str) -> dict[str, str]:
        token = jwt.encode(
            {
                "sub": sub,
                "aud": "authenticated",
                "exp": int(time.time()) + 600,
                "iss": "https://test.example/auth/v1",
                "app_metadata": {"role": role},
            },
            self.settings.supabase_jwt_secret,
            algorithm="HS256",
        )
        return {"Authorization": f"Bearer {token}"}

    def _sample_booking_payload(self) -> dict:
        return {
            "pickup": {
                "name": "Customer Alpha",
                "phone": "+919876543210",
                "address_line_1": "12 Jubilee Hills",
                "city": "Hyderabad",
                "state": "Telangana",
                "postal_code": "500033",
                "country": "India",
            },
            "receiver": {
                "name": "Priya Nair",
                "phone": "+919876543211",
                "address_line_1": "45 Indiranagar",
                "city": "Bengaluru",
                "state": "Karnataka",
                "postal_code": "560038",
                "country": "India",
            },
            "parcel": {
                "category": "electronics",
                "description": "Laptop",
                "length_cm": 35.0,
                "width_cm": 25.0,
                "height_cm": 10.0,
                "estimated_weight_kg": 2.5,
            },
        }

    async def test_complete_end_to_end_courier_lifecycle_scenarios_a_to_g(self):
        # Scenario A: Customer register, login, create booking, view, track, cancel eligible booking
        res_reg = await self.client.post(
            "/api/v1/auth/register",
            json={
                "email": "cust_a@example.com",
                "password": "password123",
                "full_name": "Customer Alpha",
                "phone": "+919876543210",
            },
        )
        self.assertEqual(res_reg.status_code, 201)

        res_login = await self.client.post(
            "/api/v1/auth/login",
            json={"email": "cust_a@example.com", "password": "password123"},
        )
        self.assertEqual(res_login.status_code, 200)

        res_b1 = await self.client.post("/api/v1/bookings", headers=self.cust_a_headers, json=self._sample_booking_payload())
        self.assertEqual(res_b1.status_code, 201)
        b1_id = res_b1.json()["id"]
        b1_tracking = res_b1.json()["tracking_number"]

        res_track1 = await self.client.get(f"/api/v1/bookings/track/{b1_tracking}", headers=self.cust_a_headers)
        self.assertEqual(res_track1.status_code, 200)
        self.assertEqual(res_track1.json()["status"], "PENDING_PICKUP")

        res_cancel1 = await self.client.post(f"/api/v1/bookings/{b1_id}/cancel", headers=self.cust_a_headers)
        self.assertEqual(res_cancel1.status_code, 200)
        self.assertEqual(res_cancel1.json()["status"], "CANCELLED")

        # Create primary booking b2 for full lifecycle B -> G
        res_b2 = await self.client.post("/api/v1/bookings", headers=self.cust_a_headers, json=self._sample_booking_payload())
        self.assertEqual(res_b2.status_code, 201)
        b2_id = res_b2.json()["id"]

        # Scenario F (Isolation): Customer B cannot view Customer A's booking
        self.assertEqual((await self.client.get(f"/api/v1/bookings/{b2_id}", headers=self.cust_b_headers)).status_code, 404)

        # Scenario B: Admin registers two executives and assigns Exec 1; Exec 2 is rejected
        for uid, code, name in ((self.uid_exec1, "EMP-1", "Ravi"), (self.uid_exec2, "EMP-2", "Suresh")):
            r_ex = await self.client.post(
                "/api/v1/admin/executives",
                headers=self.admin_headers,
                json={
                    "user_id": uid,
                    "employee_code": code,
                    "full_name": name,
                    "phone": "+919876543210",
                    "vehicle_type": "VAN",
                    "service_city": "Hyderabad",
                    "service_state": "Telangana",
                },
            )
            self.assertEqual(r_ex.status_code, 201)

        r_assign = await self.client.post(
            f"/api/v1/admin/bookings/{b2_id}/assign",
            headers=self.admin_headers,
            json={"driver_id": self.uid_exec1},
        )
        self.assertEqual(r_assign.status_code, 200)

        self.assertEqual((await self.client.get(f"/api/v1/driver/bookings/{b2_id}", headers=self.exec1_headers)).status_code, 200)
        self.assertEqual((await self.client.get(f"/api/v1/driver/bookings/{b2_id}", headers=self.exec2_headers)).status_code, 403)

        # Exec 1 accepts assignment
        r_acc = await self.client.post(f"/api/v1/driver/bookings/{b2_id}/accept", headers=self.exec1_headers)
        self.assertEqual(r_acc.status_code, 200)

        # Direct RPC security check: assigned executive CANNOT pass manipulated final_price directly
        with self.assertRaises(SupabaseError):
            await SupabaseClient(self.settings).inspect_parcel_and_pickup(
                access_token=self.exec1_headers["Authorization"].split(" ")[1],
                booking_id=b2_id,
                driver_id=self.uid_exec1,
                actual_weight=3.0,
                actual_length=35.0,
                actual_width=25.0,
                actual_height=10.0,
                packaging_status="REPACKAGED",
                final_price=0.01,
            )

        # API security check: client cannot submit final_price in /inspect payload
        r_bad_inspect = await self.client.post(
            f"/api/v1/driver/bookings/{b2_id}/inspect",
            headers=self.exec1_headers,
            json={
                "actual_weight_kg": 3.0,
                "actual_length_cm": 35.0,
                "actual_width_cm": 25.0,
                "actual_height_cm": 10.0,
                "packaging_status": "REPACKAGED",
                "final_price": 0.01,
            },
        )
        self.assertEqual(r_bad_inspect.status_code, 422)

        # Scenario C & G: Concurrent inspection requests -> 1 wins, duplicate loses
        inspect_payload = {
            "actual_weight_kg": 3.0,
            "actual_length_cm": 35.0,
            "actual_width_cm": 25.0,
            "actual_height_cm": 10.0,
            "packaging_status": "REPACKAGED",
            "packaging_condition": "MINOR_WEAR",
            "parcel_condition": "GOOD",
            "inspection_notes": "Verified contents",
            "pickup_completion_notes": "Collected from sender",
        }
        ri1, ri2 = await asyncio.gather(
            self.client.post(f"/api/v1/driver/bookings/{b2_id}/inspect", headers=self.exec1_headers, json=inspect_payload),
            self.client.post(f"/api/v1/driver/bookings/{b2_id}/inspect", headers=self.exec1_headers, json=inspect_payload),
        )
        self.assertEqual(sorted([ri1.status_code, ri2.status_code]), [200, 400])
        self.assertEqual(len(self.backend.inspections), 1)

        # Scenario D: Admin registers courier partner & records handover (PICKED_UP -> IN_TRANSIT)
        r_partner = await self.client.post(
            "/api/v1/admin/partners",
            headers=self.admin_headers,
            json={
                "partner_code": "DHL-INT",
                "name": "DHL Express",
                "contact_name": "Ops Lead",
                "contact_phone": "+919876543200",
                "service_regions": ["India", "UAE"],
            },
        )
        self.assertEqual(r_partner.status_code, 201)
        partner_id = r_partner.json()["id"]

        r_handover = await self.client.post(
            f"/api/v1/admin/bookings/{b2_id}/handover",
            headers=self.admin_headers,
            json={
                "partner_id": partner_id,
                "consignment_number": "AWB-2026-112233",
                "receipt_reference": "HUB-RCPT-01",
                "handover_notes": "Dispatched with partner",
            },
        )
        self.assertEqual(r_handover.status_code, 200)
        self.assertEqual(r_handover.json()["consignment_number"], "AWB-2026-112233")

        # Audit preservation: implicit overwrite fails; explicit re-handover preserves both rows
        r_dup_handover = await self.client.post(
            f"/api/v1/admin/bookings/{b2_id}/handover",
            headers=self.admin_headers,
            json={
                "partner_id": partner_id,
                "consignment_number": "AWB-OVERWRITE",
            },
        )
        self.assertEqual(r_dup_handover.status_code, 502)

        r_rehandover = await self.client.post(
            f"/api/v1/admin/bookings/{b2_id}/handover",
            headers=self.admin_headers,
            json={
                "partner_id": partner_id,
                "consignment_number": "AWB-2026-998877",
                "receipt_reference": "HUB-RCPT-02",
                "handover_notes": "Re-assigned airway bill",
                "allow_rehandover": True,
            },
        )
        self.assertEqual(r_rehandover.status_code, 200)
        r_hist_handovers = await self.client.get(
            f"/api/v1/admin/bookings/{b2_id}/handovers", headers=self.admin_headers
        )
        self.assertEqual(r_hist_handovers.status_code, 200)
        self.assertEqual(len(r_hist_handovers.json()), 2)
        self.assertFalse(r_hist_handovers.json()[0]["is_current"])
        self.assertTrue(r_hist_handovers.json()[1]["is_current"])

        # Customer sees handover + inspection in tracking API
        r_track2 = await self.client.get(f"/api/v1/bookings/{b2_id}/tracking", headers=self.cust_a_headers)
        self.assertEqual(r_track2.status_code, 200)
        track2 = r_track2.json()
        self.assertEqual(track2["status"], "IN_TRANSIT")
        self.assertEqual(track2["handover"]["consignment_number"], "AWB-2026-998877")
        self.assertEqual(len(track2["handover_history"]), 2)
        self.assertEqual(track2["handover"]["partner_name"], "DHL Express")
        self.assertIsNotNone(track2["pricing_breakdown"])

        # Scenario E & G: Concurrent status update IN_TRANSIT -> OUT_FOR_DELIVERY -> 1 wins, 1 loses
        rs1, rs2 = await asyncio.gather(
            self.client.patch(
                f"/api/v1/admin/bookings/{b2_id}/status",
                headers=self.admin_headers,
                json={"status": "OUT_FOR_DELIVERY", "notes": "Partner final mile"},
            ),
            self.client.patch(
                f"/api/v1/admin/bookings/{b2_id}/status",
                headers=self.admin_headers,
                json={"status": "OUT_FOR_DELIVERY", "notes": "Duplicate push"},
            ),
        )
        self.assertEqual(sorted([rs1.status_code, rs2.status_code]), [200, 400])

        # Complete delivery and check invalid terminal mutation rejected
        r_deliv = await self.client.patch(
            f"/api/v1/admin/bookings/{b2_id}/status",
            headers=self.admin_headers,
            json={"status": "DELIVERED", "notes": "Recipient signed"},
        )
        self.assertEqual(r_deliv.status_code, 200)
        r_bad_term = await self.client.patch(
            f"/api/v1/admin/bookings/{b2_id}/status",
            headers=self.admin_headers,
            json={"status": "IN_TRANSIT"},
        )
        self.assertEqual(r_bad_term.status_code, 400)

        # Scenario F & Phase 9 Admin stats & RBAC isolation
        self.assertEqual((await self.client.get("/api/v1/admin/stats", headers=self.cust_a_headers)).status_code, 403)
        self.assertEqual((await self.client.get("/api/v1/admin/stats", headers=self.exec1_headers)).status_code, 403)
        self.assertEqual((await self.client.get("/api/v1/admin/customers", headers=self.exec1_headers)).status_code, 403)

        r_stats = await self.client.get("/api/v1/admin/stats", headers=self.admin_headers)
        self.assertEqual(r_stats.status_code, 200)
        stats = r_stats.json()
        self.assertEqual(stats["total_customers"], 2)
        self.assertEqual(stats["total_bookings"], 2)
        self.assertEqual(stats["bookings_by_status"]["CANCELLED"], 1)
        self.assertEqual(stats["bookings_by_status"]["DELIVERED"], 1)
        self.assertEqual(stats["inspected_bookings"], 1)
        self.assertEqual(stats["handed_over_bookings"], 1)
        self.assertEqual(stats["active_partners"], 1)


if __name__ == "__main__":
    unittest.main()
