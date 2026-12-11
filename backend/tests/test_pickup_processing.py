import asyncio
import time
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import jwt

from app.core.config import Settings
from app.main import app
from app.schemas.booking import BookingStatus
from app.services.supabase import SupabaseClient


class PickupProcessingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        self.settings = Settings(
            _env_file=None,
            supabase_url="https://test.example",
            supabase_anon_key="public-anon-key",
            supabase_jwt_algorithm="HS256",
            supabase_jwt_secret="b" * 32,
            cors_allowed_origins=["http://localhost:3000"],
        )

        patch_deps = patch("app.api.deps.get_settings", return_value=self.settings)
        patch_admin = patch("app.api.routes.admin.get_settings", return_value=self.settings)
        patch_driver = patch("app.api.routes.driver.get_settings", return_value=self.settings)
        patch_supabase = patch.object(SupabaseClient, "_request", new_callable=AsyncMock)

        self.deps_mock = patch_deps.start()
        self.admin_mock = patch_admin.start()
        self.driver_mock = patch_driver.start()
        self.request = patch_supabase.start()

        self.addCleanup(patch_deps.stop)
        self.addCleanup(patch_admin.stop)
        self.addCleanup(patch_driver.stop)
        self.addCleanup(patch_supabase.stop)
        self.addAsyncCleanup(self.client.aclose)

        # Users & tokens
        self.admin_id = str(uuid4())
        self.driver_id = str(uuid4())
        self.other_driver_id = str(uuid4())
        self.customer_id = str(uuid4())
        self.booking_id = str(uuid4())

        self.active_exec_row = {
            "user_id": self.driver_id,
            "employee_code": "EMP-101",
            "full_name": "Ravi Kumar",
            "phone": "+919876543210",
            "vehicle_type": "SCOOTER",
            "vehicle_number": "TS09XY9999",
            "service_city": "Hyderabad",
            "service_state": "Telangana",
            "is_active": True,
            "created_at": "2026-11-30T10:00:00Z",
            "updated_at": "2026-11-30T10:00:00Z",
        }

        self.admin_token = jwt.encode(
            {"sub": self.admin_id, "aud": "authenticated", "exp": int(time.time()) + 300, "iss": "https://test.example/auth/v1", "app_metadata": {"role": "admin"}},
            self.settings.supabase_jwt_secret,
            algorithm="HS256",
        )
        self.admin_headers = {"Authorization": f"Bearer {self.admin_token}"}

        self.driver_token = jwt.encode(
            {"sub": self.driver_id, "aud": "authenticated", "exp": int(time.time()) + 300, "iss": "https://test.example/auth/v1", "app_metadata": {"role": "driver"}},
            self.settings.supabase_jwt_secret,
            algorithm="HS256",
        )
        self.driver_headers = {"Authorization": f"Bearer {self.driver_token}"}

        self.customer_token = jwt.encode(
            {"sub": self.customer_id, "aud": "authenticated", "exp": int(time.time()) + 300, "iss": "https://test.example/auth/v1", "app_metadata": {"role": "customer"}},
            self.settings.supabase_jwt_secret,
            algorithm="HS256",
        )
        self.customer_headers = {"Authorization": f"Bearer {self.customer_token}"}

        self.base_booking_row = {
            "id": self.booking_id,
            "tracking_number": "GCP-20261128-DAY401",
            "customer_id": self.customer_id,
            "status": "PENDING_PICKUP",
            "pickup_name": "Charan Teja",
            "pickup_phone": "+919876543210",
            "pickup_address_line_1": "123 Jubilee Hills",
            "pickup_address_line_2": None,
            "pickup_city": "Hyderabad",
            "pickup_state": "Telangana",
            "pickup_postal_code": "500033",
            "pickup_country": "India",
            "pickup_date": "2026-11-28",
            "pickup_time_slot": "09:00 - 12:00",
            "receiver_name": "Uma Sharma",
            "receiver_phone": "+919876543211",
            "receiver_email": "uma@example.com",
            "receiver_address_line_1": "456 Indiranagar",
            "receiver_address_line_2": None,
            "receiver_city": "Bengaluru",
            "receiver_state": "Karnataka",
            "receiver_postal_code": "560038",
            "receiver_country": "India",
            "parcel_category": "electronics",
            "parcel_description": "Laptop and accessories",
            "length_cm": 35.0,
            "width_cm": 25.0,
            "height_cm": 10.0,
            "estimated_weight_kg": 2.5,
            "special_instructions": "Handle with care",
            "assigned_driver_id": None,
            "actual_weight_kg": None,
            "actual_length_cm": None,
            "actual_width_cm": None,
            "actual_height_cm": None,
            "packaging_status": None,
            "estimated_price": 450.0,
            "final_price": None,
            "created_at": "2026-11-28T10:00:00Z",
            "updated_at": "2026-11-28T10:00:00Z",
        }

    # =========================================================================
    # Admin Assignment Tests
    # =========================================================================
    async def test_admin_assign_pickup_executive_success(self):
        # 1. get_booking_admin -> returns PENDING_PICKUP row
        # 2. assign_pickup_executive RPC -> returns updated row
        assigned_row = {
            **self.base_booking_row,
            "status": "PICKUP_ASSIGNED",
            "assigned_driver_id": self.driver_id,
        }
        self.request.side_effect = [[self.base_booking_row], assigned_row]

        response = await self.client.post(
            f"/api/v1/admin/bookings/{self.booking_id}/assign",
            headers=self.admin_headers,
            json={"driver_id": self.driver_id},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "PICKUP_ASSIGNED")
        self.assertEqual(data["assigned_driver_id"], self.driver_id)
        self.assertEqual(data["id"], self.booking_id)

    async def test_admin_assign_requires_admin_role(self):
        # Customer attempting to call admin assignment endpoint must be rejected with 403
        response = await self.client.post(
            f"/api/v1/admin/bookings/{self.booking_id}/assign",
            headers=self.customer_headers,
            json={"driver_id": self.driver_id},
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn("Admin access required", response.json()["detail"])

    async def test_admin_assign_invalid_status_rejected(self):
        delivered_row = {**self.base_booking_row, "status": "DELIVERED"}
        self.request.return_value = [delivered_row]

        response = await self.client.post(
            f"/api/v1/admin/bookings/{self.booking_id}/assign",
            headers=self.admin_headers,
            json={"driver_id": self.driver_id},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Cannot assign pickup executive", response.json()["detail"])

    async def test_admin_list_bookings_success(self):
        self.request.return_value = [self.base_booking_row]
        response = await self.client.get("/api/v1/admin/bookings?status=PENDING_PICKUP", headers=self.admin_headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)

    # =========================================================================
    # Driver Operations Tests
    # =========================================================================
    async def test_driver_list_assigned_bookings(self):
        assigned_row = {**self.base_booking_row, "status": "PICKUP_ASSIGNED", "assigned_driver_id": self.driver_id}
        self.request.side_effect = [[self.active_exec_row], [assigned_row]]

        response = await self.client.get("/api/v1/driver/bookings", headers=self.driver_headers)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["assigned_driver_id"], self.driver_id)

    async def test_driver_operations_forbidden_for_customer(self):
        response = await self.client.get("/api/v1/driver/bookings", headers=self.customer_headers)
        self.assertEqual(response.status_code, 403)
        self.assertIn("Pickup executive access required", response.json()["detail"])

    async def test_driver_inspect_parcel_success(self):
        # Booking currently in PICKUP_ASSIGNED status with this driver
        assigned_row = {
            **self.base_booking_row,
            "status": "PICKUP_ASSIGNED",
            "assigned_driver_id": self.driver_id,
        }
        inspected_row = {
            **assigned_row,
            "status": "PICKED_UP",
            "actual_weight_kg": 2.8,
            "actual_length_cm": 36.0,
            "actual_width_cm": 26.0,
            "actual_height_cm": 12.0,
            "packaging_status": "REPACKAGED",
            "final_price": 530.0,
        }
        # 1. get_executive_profile -> active_exec_row
        # 2. get_booking_admin -> assigned_row
        # 3. inspect_parcel_and_pickup RPC -> inspected_row
        self.request.side_effect = [[self.active_exec_row], [assigned_row], inspected_row]

        payload = {
            "actual_weight_kg": 2.8,
            "actual_length_cm": 36.0,
            "actual_width_cm": 26.0,
            "actual_height_cm": 12.0,
            "packaging_status": "REPACKAGED",
            "special_instructions": "Repackaged with reinforced corners",
        }
        response = await self.client.post(
            f"/api/v1/driver/bookings/{self.booking_id}/inspect",
            headers=self.driver_headers,
            json=payload,
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "PICKED_UP")
        self.assertEqual(data["actual_weight_kg"], 2.8)
        self.assertEqual(data["packaging_status"], "REPACKAGED")
        self.assertGreater(data["final_price"], 0)

    async def test_driver_inspect_unassigned_booking_forbidden(self):
        # Booking assigned to another driver
        other_driver_booking = {
            **self.base_booking_row,
            "status": "PICKUP_ASSIGNED",
            "assigned_driver_id": self.other_driver_id,
        }
        self.request.side_effect = [[self.active_exec_row], [other_driver_booking]]

        payload = {
            "actual_weight_kg": 2.8,
            "actual_length_cm": 36.0,
            "actual_width_cm": 26.0,
            "actual_height_cm": 12.0,
            "packaging_status": "ORIGINAL",
        }
        response = await self.client.post(
            f"/api/v1/driver/bookings/{self.booking_id}/inspect",
            headers=self.driver_headers,
            json=payload,
        )
        self.assertEqual(response.status_code, 403)
        self.assertIn("not assigned to you", response.json()["detail"])

    async def test_driver_update_delivery_status_chain(self):
        # Test transition: PICKED_UP -> IN_TRANSIT
        picked_up_row = {
            **self.base_booking_row,
            "status": "PICKED_UP",
            "assigned_driver_id": self.driver_id,
        }
        in_transit_row = {**picked_up_row, "status": "IN_TRANSIT"}
        self.request.side_effect = [[self.active_exec_row], [picked_up_row], in_transit_row]

        response = await self.client.patch(
            f"/api/v1/driver/bookings/{self.booking_id}/status",
            headers=self.driver_headers,
            json={"status": "IN_TRANSIT", "notes": "Departed Hyderabad hub"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "IN_TRANSIT")

    async def test_driver_update_status_invalid_transition(self):
        # Cannot transition directly from PICKED_UP to DELIVERED
        picked_up_row = {
            **self.base_booking_row,
            "status": "PICKED_UP",
            "assigned_driver_id": self.driver_id,
        }
        self.request.side_effect = [[self.active_exec_row], [picked_up_row]]

        response = await self.client.patch(
            f"/api/v1/driver/bookings/{self.booking_id}/status",
            headers=self.driver_headers,
            json={"status": "DELIVERED"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Invalid status transition", response.json()["detail"])

    # =========================================================================
    # Day 5 Security Hardening & Executive Foundation Tests
    # =========================================================================
    async def test_role_spoofing_via_header_rejected(self):
        """Customers cannot escalate privileges using X-User-Role header."""
        spoof_headers = {**self.customer_headers, "X-User-Role": "admin"}
        res_admin = await self.client.post(
            f"/api/v1/admin/bookings/{self.booking_id}/assign",
            headers=spoof_headers,
            json={"driver_id": self.driver_id},
        )
        self.assertEqual(res_admin.status_code, 403)

        spoof_driver_headers = {**self.customer_headers, "X-User-Role": "driver"}
        res_driver = await self.client.get("/api/v1/driver/bookings", headers=spoof_driver_headers)
        self.assertEqual(res_driver.status_code, 403)

    async def test_role_spoofing_via_user_metadata_rejected(self):
        """Editable user_metadata.role claim cannot grant admin or driver access."""
        spoofed_token = jwt.encode(
            {
                "sub": self.customer_id,
                "aud": "authenticated",
                "exp": int(time.time()) + 300,
                "iss": "https://test.example/auth/v1",
                "user_metadata": {"role": "admin"},
            },
            self.settings.supabase_jwt_secret,
            algorithm="HS256",
        )
        headers = {"Authorization": f"Bearer {spoofed_token}"}
        res_admin = await self.client.get("/api/v1/admin/bookings", headers=headers)
        self.assertEqual(res_admin.status_code, 403)

        res_driver = await self.client.get("/api/v1/driver/bookings", headers=headers)
        self.assertEqual(res_driver.status_code, 403)

    async def test_admin_create_and_list_pickup_executives(self):
        exec_row = {
            "user_id": self.driver_id,
            "employee_code": "EMP-101",
            "full_name": "Ravi Kumar",
            "phone": "+919876543210",
            "vehicle_type": "BIKE",
            "vehicle_number": "TS09AB1234",
            "service_city": "Hyderabad",
            "service_state": "Telangana",
            "is_active": True,
            "created_at": "2026-11-30T10:00:00Z",
            "updated_at": "2026-11-30T10:00:00Z",
        }
        self.request.side_effect = [exec_row, [exec_row]]

        create_res = await self.client.post(
            "/api/v1/admin/executives",
            headers=self.admin_headers,
            json={
                "user_id": self.driver_id,
                "employee_code": "EMP-101",
                "full_name": "Ravi Kumar",
                "phone": "+919876543210",
                "vehicle_type": "BIKE",
                "vehicle_number": "TS09AB1234",
                "service_city": "Hyderabad",
                "service_state": "Telangana",
            },
        )
        self.assertEqual(create_res.status_code, 201)
        self.assertEqual(create_res.json()["employee_code"], "EMP-101")

        list_res = await self.client.get("/api/v1/admin/executives", headers=self.admin_headers)
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.json()["total"], 1)

    async def test_driver_profile_and_inspection_records(self):
        exec_row = {
            "user_id": self.driver_id,
            "employee_code": "EMP-101",
            "full_name": "Ravi Kumar",
            "phone": "+919876543210",
            "vehicle_type": "SCOOTER",
            "vehicle_number": "TS09XY9999",
            "service_city": "Hyderabad",
            "service_state": "Telangana",
            "is_active": True,
            "created_at": "2026-11-30T10:00:00Z",
            "updated_at": "2026-11-30T10:00:00Z",
        }
        inspection_row = {
            "id": str(uuid4()),
            "booking_id": self.booking_id,
            "inspector_id": self.driver_id,
            "actual_weight_kg": 2.8,
            "actual_length_cm": 36.0,
            "actual_width_cm": 26.0,
            "actual_height_cm": 12.0,
            "packaging_condition": "MINOR_WEAR",
            "packaging_status": "REPACKAGED",
            "inspection_notes": "Corner reinforced with tape",
            "calculated_final_price": 530.0,
            "inspected_at": "2026-11-30T11:00:00Z",
        }
        assigned_row = {
            **self.base_booking_row,
            "status": "PICKED_UP",
            "assigned_driver_id": self.driver_id,
        }
        # 1. GET /profile -> get_executive_profile (exec_row)
        # 2. GET /inspections -> get_executive_profile (exec_row), get_booking_admin ([assigned_row]), list_parcel_inspections ([inspection_row])
        self.request.side_effect = [[exec_row], [exec_row], [assigned_row], [inspection_row]]

        prof_res = await self.client.get("/api/v1/driver/profile", headers=self.driver_headers)
        self.assertEqual(prof_res.status_code, 200)
        self.assertEqual(prof_res.json()["vehicle_type"], "SCOOTER")

        insp_res = await self.client.get(
            f"/api/v1/driver/bookings/{self.booking_id}/inspections",
            headers=self.driver_headers,
        )
        self.assertEqual(insp_res.status_code, 200)
        self.assertEqual(insp_res.json()[0]["packaging_condition"], "MINOR_WEAR")
        self.assertEqual(insp_res.json()[0]["inspection_notes"], "Corner reinforced with tape")

    async def test_driver_cannot_cancel_post_pickup_booking(self):
        """Non-admin pickup executives cannot cancel post-pickup bookings."""
        self.request.return_value = [self.active_exec_row]
        res = await self.client.patch(
            f"/api/v1/driver/bookings/{self.booking_id}/status",
            headers=self.driver_headers,
            json={"status": "CANCELLED"},
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("Only administrators can cancel post-pickup shipments", res.json()["detail"])

    async def test_admin_can_cancel_in_transit_booking(self):
        in_transit_row = {
            **self.base_booking_row,
            "status": "IN_TRANSIT",
            "assigned_driver_id": self.driver_id,
        }
        cancelled_row = {**in_transit_row, "status": "CANCELLED"}
        self.request.side_effect = [[in_transit_row], cancelled_row]

        res = await self.client.patch(
            f"/api/v1/driver/bookings/{self.booking_id}/status",
            headers=self.admin_headers,
            json={"status": "CANCELLED"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "CANCELLED")

    async def test_driver_update_executive_profile_success(self):
        updated_exec = {
            **self.active_exec_row,
            "phone": "+919876543299",
            "vehicle_type": "VAN",
            "vehicle_number": "TS09VAN001",
            "updated_at": "2026-12-01T10:00:00Z",
        }
        self.request.side_effect = [[self.active_exec_row], [updated_exec]]

        res = await self.client.put(
            "/api/v1/driver/profile",
            headers=self.driver_headers,
            json={"phone": "+919876543299", "vehicle_type": "VAN", "vehicle_number": "TS09VAN001"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["vehicle_type"], "VAN")
        self.assertEqual(res.json()["phone"], "+919876543299")

    async def test_concurrent_inspect_and_status_requests_serialize_cleanly(self):
        """Simultaneous inspection calls only allow one winner when DB rejects the racing request."""
        from app.services.supabase import SupabaseError

        assigned_row = {
            **self.base_booking_row,
            "status": "PICKUP_ASSIGNED",
            "assigned_driver_id": self.driver_id,
        }
        inspected_row = {
            **assigned_row,
            "status": "PICKED_UP",
            "actual_weight_kg": 2.8,
            "actual_length_cm": 36.0,
            "actual_width_cm": 26.0,
            "actual_height_cm": 12.0,
            "packaging_status": "ORIGINAL",
            "packaging_condition": "INTACT",
            "final_price": 450.0,
        }
        inspect_rpc_calls = 0

        async def concurrent_request(method, path, body=None, access_token=None, extra_headers=None):
            nonlocal inspect_rpc_calls
            if path.startswith("/rest/v1/pickup_executives"):
                return [self.active_exec_row]
            if path.startswith("/rest/v1/bookings"):
                return [assigned_row]
            if path == "/rest/v1/rpc/inspect_parcel_and_pickup":
                inspect_rpc_calls += 1
                if inspect_rpc_calls == 1:
                    return inspected_row
                raise SupabaseError("Concurrent update detected: Booking is no longer in PICKUP_ASSIGNED status")
            raise AssertionError(f"Unexpected path: {path}")

        self.request.side_effect = concurrent_request

        payload = {
            "actual_weight_kg": 2.8,
            "actual_length_cm": 36.0,
            "actual_width_cm": 26.0,
            "actual_height_cm": 12.0,
            "packaging_status": "ORIGINAL",
        }
        r1, r2 = await asyncio.gather(
            self.client.post(f"/api/v1/driver/bookings/{self.booking_id}/inspect", headers=self.driver_headers, json=payload),
            self.client.post(f"/api/v1/driver/bookings/{self.booking_id}/inspect", headers=self.driver_headers, json=payload),
        )
        self.assertEqual(sorted([r1.status_code, r2.status_code]), [200, 502])

    async def test_deactivated_executive_rejected_across_driver_endpoints(self):
        """Deactivated executives (is_active=False) are rejected with 403 Forbidden even with valid driver JWT."""
        inactive_exec = {**self.active_exec_row, "is_active": False}
        self.request.return_value = [inactive_exec]

        res_list = await self.client.get("/api/v1/driver/bookings", headers=self.driver_headers)
        self.assertEqual(res_list.status_code, 403)
        self.assertIn("inactive or unregistered", res_list.json()["detail"])

        res_inspect = await self.client.post(
            f"/api/v1/driver/bookings/{self.booking_id}/inspect",
            headers=self.driver_headers,
            json={
                "actual_weight_kg": 2.0,
                "actual_length_cm": 20.0,
                "actual_width_cm": 15.0,
                "actual_height_cm": 10.0,
                "packaging_status": "ORIGINAL",
            },
        )
        self.assertEqual(res_inspect.status_code, 403)

        res_status = await self.client.patch(
            f"/api/v1/driver/bookings/{self.booking_id}/status",
            headers=self.driver_headers,
            json={"status": "IN_TRANSIT"},
        )
        self.assertEqual(res_status.status_code, 403)

        res_profile = await self.client.get("/api/v1/driver/profile", headers=self.driver_headers)
        self.assertEqual(res_profile.status_code, 403)

    async def test_invalid_uuid_rejected_across_admin_and_driver_endpoints(self):
        """Malformed UUID identifiers are rejected with 422 before PostgREST queries run."""
        r1 = await self.client.get("/api/v1/admin/bookings?driver_id=not-a-uuid", headers=self.admin_headers)
        self.assertEqual(r1.status_code, 422)

        r2 = await self.client.post(
            "/api/v1/admin/bookings/bad-uuid/assign",
            headers=self.admin_headers,
            json={"driver_id": self.driver_id},
        )
        self.assertEqual(r2.status_code, 422)

        r3 = await self.client.post(
            "/api/v1/driver/bookings/bad-uuid/inspect",
            headers=self.driver_headers,
            json={
                "actual_weight_kg": 2.0,
                "actual_length_cm": 20.0,
                "actual_width_cm": 15.0,
                "actual_height_cm": 10.0,
                "packaging_status": "ORIGINAL",
            },
        )
        self.assertEqual(r3.status_code, 422)

        r4 = await self.client.patch(
            "/api/v1/driver/bookings/bad-uuid/status",
            headers=self.driver_headers,
            json={"status": "IN_TRANSIT"},
        )
        self.assertEqual(r4.status_code, 422)
        self.request.assert_not_called()

    async def test_admin_get_and_toggle_executive_status(self):
        deactivated_exec = {**self.active_exec_row, "is_active": False}
        self.request.side_effect = [[self.active_exec_row], deactivated_exec]

        res_get = await self.client.get(
            f"/api/v1/admin/executives/{self.driver_id}", headers=self.admin_headers
        )
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.json()["employee_code"], "EMP-101")

        res_toggle = await self.client.patch(
            f"/api/v1/admin/executives/{self.driver_id}/status",
            headers=self.admin_headers,
            json={"is_active": False},
        )
        self.assertEqual(res_toggle.status_code, 200)
        self.assertFalse(res_toggle.json()["is_active"])

        res_cust = await self.client.patch(
            f"/api/v1/admin/executives/{self.driver_id}/status",
            headers=self.customer_headers,
            json={"is_active": True},
        )
        self.assertEqual(res_cust.status_code, 403)

    async def test_driver_single_booking_and_accept_pickup_flow(self):
        assigned_row = {
            **self.base_booking_row,
            "status": "PICKUP_ASSIGNED",
            "assigned_driver_id": self.driver_id,
        }
        accepted_row = {
            **assigned_row,
            "pickup_accepted_at": "2026-11-30T10:15:00Z",
        }
        self.request.side_effect = [
            [self.active_exec_row],
            [assigned_row],
            [self.active_exec_row],
            [assigned_row],
            accepted_row,
        ]

        res_detail = await self.client.get(
            f"/api/v1/driver/bookings/{self.booking_id}", headers=self.driver_headers
        )
        self.assertEqual(res_detail.status_code, 200)
        self.assertEqual(res_detail.json()["tracking_number"], self.base_booking_row["tracking_number"])

        res_accept = await self.client.post(
            f"/api/v1/driver/bookings/{self.booking_id}/accept", headers=self.driver_headers
        )
        self.assertEqual(res_accept.status_code, 200)
        self.assertIsNotNone(res_accept.json()["pickup_accepted_at"])

        other_driver_token = jwt.encode(
            {
                "sub": self.other_driver_id,
                "aud": "authenticated",
                "exp": int(time.time()) + 300,
                "iss": "https://test.example/auth/v1",
                "app_metadata": {"role": "driver"},
            },
            self.settings.supabase_jwt_secret,
            algorithm="HS256",
        )
        self.request.side_effect = [[{**self.active_exec_row, "user_id": self.other_driver_id}], [assigned_row]]
        res_forbidden = await self.client.post(
            f"/api/v1/driver/bookings/{self.booking_id}/accept",
            headers={"Authorization": f"Bearer {other_driver_token}"},
        )
        self.assertEqual(res_forbidden.status_code, 403)

    async def test_inspect_records_parcel_condition_completion_notes_and_breakdown(self):
        assigned_row = {
            **self.base_booking_row,
            "status": "PICKUP_ASSIGNED",
            "assigned_driver_id": self.driver_id,
        }
        inspected_row = {
            **assigned_row,
            "status": "PICKED_UP",
            "actual_weight_kg": 2.5,
            "actual_length_cm": 35.0,
            "actual_width_cm": 25.0,
            "actual_height_cm": 10.0,
            "packaging_status": "REPACKAGED",
            "packaging_condition": "MINOR_WEAR",
            "parcel_condition": "GOOD",
            "inspection_notes": "Verified at doorstep",
            "pickup_completed_at": "2026-11-30T10:30:00Z",
            "pickup_completion_notes": "Collected from sender with signed receipt",
            "final_price": 472.0,
        }
        self.request.side_effect = [[self.active_exec_row], [assigned_row], inspected_row]

        res = await self.client.post(
            f"/api/v1/driver/bookings/{self.booking_id}/inspect",
            headers=self.driver_headers,
            json={
                "actual_weight_kg": 2.5,
                "actual_length_cm": 35.0,
                "actual_width_cm": 25.0,
                "actual_height_cm": 10.0,
                "packaging_status": "REPACKAGED",
                "packaging_condition": "MINOR_WEAR",
                "parcel_condition": "GOOD",
                "inspection_notes": "Verified at doorstep",
                "pickup_completion_notes": "Collected from sender with signed receipt",
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["parcel_condition"], "GOOD")
        self.assertEqual(data["pickup_completion_notes"], "Collected from sender with signed receipt")
        self.assertIsNotNone(data["pricing_breakdown"])
        self.assertIn("total_price", data["pricing_breakdown"])
        rpc_body = self.request.call_args_list[-1][0][2]
        self.assertEqual(rpc_body["p_parcel_condition"], "GOOD")
        self.assertEqual(rpc_body["p_pickup_completion_notes"], "Collected from sender with signed receipt")

    async def test_client_cannot_inject_final_price_in_inspect_api(self):
        """Inspection API rejects any client-supplied final_price override (422) before RPC runs."""
        res = await self.client.post(
            f"/api/v1/driver/bookings/{self.booking_id}/inspect",
            headers=self.driver_headers,
            json={
                "actual_weight_kg": 2.5,
                "actual_length_cm": 35.0,
                "actual_width_cm": 25.0,
                "actual_height_cm": 10.0,
                "packaging_status": "ORIGINAL",
                "final_price": 0.01,
            },
        )
        self.assertEqual(res.status_code, 422)
        self.request.assert_not_called()


class SupabaseClientHardeningTests(unittest.IsolatedAsyncioTestCase):
    async def test_supabase_client_non_json_error_handled_cleanly(self):
        """Non-JSON upstream error responses raise SupabaseError cleanly instead of JSONDecodeError."""
        from app.services.supabase import SupabaseError

        settings = Settings(
            _env_file=None,
            supabase_url="https://test.example",
            supabase_anon_key="public-anon-key",
            supabase_jwt_algorithm="HS256",
            supabase_jwt_secret="b" * 32,
        )

        class FakeResponse:
            is_error = True
            content = b"<html>Bad Gateway</html>"
            text = "<html>Bad Gateway</html>"

            def json(self):
                raise ValueError("Expecting value")

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def request(self, *args, **kwargs):
                return FakeResponse()

        client = SupabaseClient(settings)
        with patch("app.services.supabase.httpx.AsyncClient", FakeAsyncClient):
            with self.assertRaises(SupabaseError) as ctx:
                await client._request("GET", "/rest/v1/bookings", None)
        self.assertIn("Bad Gateway", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
