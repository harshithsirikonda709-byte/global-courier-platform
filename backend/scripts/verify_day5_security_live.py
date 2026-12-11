"""Live Supabase PostgREST Security Verification Script (Day 5).

Tests real Supabase REST API and PostgreSQL column/RLS/RPC enforcement against the configured live project.
"""

import asyncio
import os
import sys
import uuid
import httpx

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import get_settings


async def register_or_login(client: httpx.AsyncClient, base_url: str, headers: dict, email: str, password: str, name: str):
    res = await client.post(
        f"{base_url}/auth/v1/signup",
        headers=headers,
        json={"email": email, "password": password, "data": {"full_name": name}},
    )
    if res.status_code in (200, 201) and res.json().get("access_token"):
        data = res.json()
        return data["access_token"], data["user"]["id"]

    login_res = await client.post(
        f"{base_url}/auth/v1/token?grant_type=password",
        headers=headers,
        json={"email": email, "password": password},
    )
    if login_res.status_code == 200 and login_res.json().get("access_token"):
        data = login_res.json()
        return data["access_token"], data["user"]["id"]

    return None, None


async def run_live_security_checks():
    settings = get_settings()
    base_url = settings.supabase_url.rstrip("/")
    base_headers = {"apikey": settings.supabase_anon_key, "Content-Type": "application/json"}

    print("=" * 70)
    print("DAY 5: LIVE SUPABASE POSTGRESQL / REST SECURITY VERIFICATION")
    print("=" * 70)
    print(f"Supabase Project: {base_url}")

    async with httpx.AsyncClient(timeout=20) as client:
        uid_suffix = uuid.uuid4().hex[:6]
        email_a = f"sec.custA.{uid_suffix}@gmail.com"
        email_b = f"sec.custB.{uid_suffix}@gmail.com"
        password = "SecurePassword123!"

        token_a, uid_a = await register_or_login(client, base_url, base_headers, email_a, password, "Security Cust A")
        token_b, uid_b = await register_or_login(client, base_url, base_headers, email_b, password, "Security Cust B")

        if not token_a or not token_b:
            print("  [SKIP] Email confirmation is active on this Supabase project; execute SQL scripts in SQL Editor for full role tests.")
            return

        headers_a = {**base_headers, "Authorization": f"Bearer {token_a}", "Prefer": "return=representation"}
        headers_b = {**base_headers, "Authorization": f"Bearer {token_b}", "Prefer": "return=representation"}

        # 1. Create booking as Customer A
        booking_payload = {
            "tracking_number": f"GCP-SEC-{uid_suffix.upper()}",
            "customer_id": uid_a,
            "status": "PENDING_PICKUP",
            "pickup_name": "Cust A",
            "pickup_phone": "+919876543210",
            "pickup_address_line_1": "123 Sec Street",
            "pickup_city": "Hyderabad",
            "pickup_state": "Telangana",
            "pickup_postal_code": "500033",
            "receiver_name": "Recv A",
            "receiver_phone": "+919876543211",
            "receiver_address_line_1": "456 Dest Road",
            "receiver_city": "Bengaluru",
            "receiver_state": "Karnataka",
            "receiver_postal_code": "560038",
            "parcel_category": "electronics",
            "length_cm": 30,
            "width_cm": 20,
            "height_cm": 15,
            "estimated_weight_kg": 2.5,
            "estimated_price": 424.80,
        }
        create_res = await client.post(f"{base_url}/rest/v1/bookings", headers=headers_a, json=booking_payload)
        assert create_res.status_code == 201, f"Booking creation failed: {create_res.text}"
        booking_id = create_res.json()[0]["id"]
        print(f"[PASS] 1. Customer A created booking {booking_id}")

        # 2. Customer B cannot read Customer A's booking
        read_b = await client.get(f"{base_url}/rest/v1/bookings?id=eq.{booking_id}", headers=headers_b)
        assert read_b.status_code == 200 and read_b.json() == [], f"RLS leak! Customer B saw booking: {read_b.text}"
        print("[PASS] 2. Customer B isolated from Customer A booking (RLS SELECT empty)")

        # 3. Protected column updates via PostgREST MUST fail with 401/403 (PostgreSQL 42501)
        protected_attempts = [
            {"status": "DELIVERED"},
            {"assigned_driver_id": uid_a},
            {"actual_weight_kg": 0.5},
            {"packaging_status": "REPACKAGED"},
            {"estimated_price": 1.0},
            {"final_price": 1.0},
        ]
        for attempt in protected_attempts:
            patch_res = await client.patch(
                f"{base_url}/rest/v1/bookings?id=eq.{booking_id}",
                headers=headers_a,
                json=attempt,
            )
            assert patch_res.status_code in (401, 403), (
                f"SECURITY VIOLATION: Customer A updated protected field {attempt} -> {patch_res.status_code} {patch_res.text}"
            )
        print("[PASS] 3. Direct REST PATCH on protected fields (status, driver, actual weight, packaging, pricing) rejected")

        # 4. Permitted column update succeeds
        ok_patch = await client.patch(
            f"{base_url}/rest/v1/bookings?id=eq.{booking_id}",
            headers=headers_a,
            json={"special_instructions": "Verified safe update"},
        )
        assert ok_patch.status_code == 200, f"Permitted field update failed: {ok_patch.text}"
        print("[PASS] 4. Direct REST PATCH on permitted field (special_instructions) succeeded")

        # 5. Customer A cannot invoke privileged RPCs or restricted tables
        rpc_assign = await client.post(
            f"{base_url}/rest/v1/rpc/assign_pickup_executive",
            headers=headers_a,
            json={"p_booking_id": booking_id, "p_driver_id": uid_a},
        )
        assert rpc_assign.status_code in (401, 403, 404), (
            f"SECURITY VIOLATION: Customer A called assign_pickup_executive -> {rpc_assign.status_code} {rpc_assign.text}"
        )
        print("[PASS] 5a. Customer A rejected from assign_pickup_executive RPC")

        rpc_inspect = await client.post(
            f"{base_url}/rest/v1/rpc/inspect_parcel_and_pickup",
            headers=headers_a,
            json={
                "p_booking_id": booking_id,
                "p_driver_id": uid_a,
                "p_actual_weight": 0.5,
                "p_actual_length": 10,
                "p_actual_width": 10,
                "p_actual_height": 10,
                "p_packaging_status": "ORIGINAL",
                "p_final_price": 0.01,
            },
        )
        assert rpc_inspect.status_code in (401, 403, 404), (
            f"SECURITY VIOLATION: Customer A called inspect_parcel_and_pickup -> {rpc_inspect.status_code} {rpc_inspect.text}"
        )
        print("[PASS] 5b. Customer A rejected from inspect_parcel_and_pickup RPC")

        rpc_status = await client.post(
            f"{base_url}/rest/v1/rpc/update_booking_workflow_status",
            headers=headers_a,
            json={"p_booking_id": booking_id, "p_driver_id": uid_a, "p_new_status": "DELIVERED"},
        )
        assert rpc_status.status_code in (401, 403, 404), (
            f"SECURITY VIOLATION: Customer A called update_booking_workflow_status -> {rpc_status.status_code} {rpc_status.text}"
        )
        print("[PASS] 5c. Customer A rejected from update_booking_workflow_status RPC")

        rpc_reg_exec = await client.post(
            f"{base_url}/rest/v1/rpc/register_pickup_executive",
            headers=headers_a,
            json={
                "p_user_id": uid_a,
                "p_employee_code": "EMP-HACK",
                "p_full_name": "Hack",
                "p_phone": "+919999999999",
            },
        )
        assert rpc_reg_exec.status_code in (401, 403, 404), (
            f"SECURITY VIOLATION: Customer A called register_pickup_executive -> {rpc_reg_exec.status_code} {rpc_reg_exec.text}"
        )
        print("[PASS] 5d. Customer A rejected from register_pickup_executive RPC")

        exec_insert = await client.post(
            f"{base_url}/rest/v1/pickup_executives",
            headers=headers_a,
            json={
                "user_id": uid_a,
                "employee_code": "EMP-HACK",
                "full_name": "Hack",
                "phone": "+919999999999",
                "service_city": "Hyderabad",
                "service_state": "Telangana",
            },
        )
        assert exec_insert.status_code in (401, 403, 404), (
            f"SECURITY VIOLATION: Customer A inserted into pickup_executives -> {exec_insert.status_code} {exec_insert.text}"
        )
        print("[PASS] 5e. Customer A rejected from direct pickup_executives INSERT")

        spoof_booking = {**booking_payload, "tracking_number": f"GCP-SPOOF-{uid_suffix.upper()}", "status": "DELIVERED", "assigned_driver_id": uid_a}
        spoof_res = await client.post(f"{base_url}/rest/v1/bookings", headers=headers_a, json=spoof_booking)
        assert spoof_res.status_code in (401, 403), (
            f"SECURITY VIOLATION: Customer A inserted spoofed DELIVERED booking -> {spoof_res.status_code} {spoof_res.text}"
        )
        print("[PASS] 5f. Customer A rejected from inserting spoofed DELIVERED/assigned booking")

        # 6. Customer A can cancel eligible PENDING_PICKUP booking via RPC
        rpc_cancel = await client.post(
            f"{base_url}/rest/v1/rpc/cancel_customer_booking",
            headers=headers_a,
            json={"booking_id": booking_id},
        )
        assert rpc_cancel.status_code == 200 and rpc_cancel.json()["status"] == "CANCELLED", (
            f"Eligible cancel RPC failed: {rpc_cancel.status_code} {rpc_cancel.text}"
        )
        print("[PASS] 6. Customer A cancelled eligible PENDING_PICKUP booking via cancel_customer_booking RPC")

        # 7. FastAPI endpoint authorization check against live staging JWTs
        from app.main import app

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api_client:
            api_headers_a = {"Authorization": f"Bearer {token_a}"}
            r_admin = await api_client.post(
                f"/api/v1/admin/bookings/{booking_id}/assign",
                headers=api_headers_a,
                json={"driver_id": uid_a},
            )
            assert r_admin.status_code == 403, f"Expected 403 for customer calling admin assign, got {r_admin.status_code}"

            r_driver = await api_client.get("/api/v1/driver/bookings", headers=api_headers_a)
            assert r_driver.status_code == 403, f"Expected 403 for customer calling driver bookings, got {r_driver.status_code}"
            print("[PASS] 7. FastAPI staging API rejected Customer A on /admin/bookings/*/assign and /driver/bookings (403)")

            # Optional: If staging executive test credentials are supplied in env, verify unassigned & deactivated rejection
            unassigned_email = os.getenv("STAGING_UNASSIGNED_EXEC_EMAIL")
            unassigned_pass = os.getenv("STAGING_UNASSIGNED_EXEC_PASSWORD")
            if unassigned_email and unassigned_pass:
                tok_u, _ = await register_or_login(client, base_url, base_headers, unassigned_email, unassigned_pass, "Unassigned Exec")
                assert tok_u, "Failed to sign in STAGING_UNASSIGNED_EXEC_EMAIL"
                r_unassigned = await api_client.post(
                    f"/api/v1/driver/bookings/{booking_id}/inspect",
                    headers={"Authorization": f"Bearer {tok_u}"},
                    json={"actual_weight_kg": 2.0, "actual_length_cm": 20, "actual_width_cm": 15, "actual_height_cm": 10, "packaging_status": "ORIGINAL"},
                )
                assert r_unassigned.status_code in (403, 404), f"Expected 403/404 for unassigned exec, got {r_unassigned.status_code}"
                print(f"[PASS] 7b. Staging API rejected unassigned executive inspect ({r_unassigned.status_code})")

            deactivated_email = os.getenv("STAGING_DEACTIVATED_EXEC_EMAIL")
            deactivated_pass = os.getenv("STAGING_DEACTIVATED_EXEC_PASSWORD")
            if deactivated_email and deactivated_pass:
                tok_d, _ = await register_or_login(client, base_url, base_headers, deactivated_email, deactivated_pass, "Deactivated Exec")
                assert tok_d, "Failed to sign in STAGING_DEACTIVATED_EXEC_EMAIL"
                r_deactivated = await api_client.get("/api/v1/driver/bookings", headers={"Authorization": f"Bearer {tok_d}"})
                assert r_deactivated.status_code == 403, f"Expected 403 for deactivated exec, got {r_deactivated.status_code}"
                print("[PASS] 7c. Staging API rejected deactivated executive (403)")

        # 8. Genuine concurrent-session race test via simultaneous PostgREST RPC connections
        service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if service_role_key:
            srv_headers = {
                "apikey": settings.supabase_anon_key,
                "Authorization": f"Bearer {service_role_key}",
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            }
            # Create a fresh booking + active executive + unassigned + deactivated executive
            race_booking_payload = {
                **booking_payload,
                "tracking_number": f"GCP-RACE-{uid_suffix.upper()}",
            }
            c_race = await client.post(f"{base_url}/rest/v1/bookings", headers=headers_a, json=race_booking_payload)
            assert c_race.status_code == 201, f"Race booking setup failed: {c_race.text}"
            race_booking_id = c_race.json()[0]["id"]

            tok_exec1, uid_exec1 = await register_or_login(
                client, base_url, base_headers, f"sec.exec1.{uid_suffix}@gmail.com", password, "Assigned Exec"
            )
            tok_exec2, uid_exec2 = await register_or_login(
                client, base_url, base_headers, f"sec.exec2.{uid_suffix}@gmail.com", password, "Unassigned Exec"
            )
            tok_exec3, uid_exec3 = await register_or_login(
                client, base_url, base_headers, f"sec.exec3.{uid_suffix}@gmail.com", password, "Deactivated Exec"
            )
            assert tok_exec1 and tok_exec2 and tok_exec3, "Failed to create staging executive test users"

            for idx, (e_uid, active_flag) in enumerate([(uid_exec1, True), (uid_exec2, True), (uid_exec3, False)], start=1):
                reg_exec = await client.post(
                    f"{base_url}/rest/v1/pickup_executives",
                    headers=srv_headers,
                    json={
                        "user_id": e_uid,
                        "employee_code": f"EMP-LIVE-{uid_suffix.upper()}-{idx}",
                        "full_name": f"Live Exec {idx}",
                        "phone": f"+91987654000{idx}",
                        "vehicle_type": "BIKE",
                        "service_city": "Hyderabad",
                        "service_state": "Telangana",
                        "is_active": active_flag,
                    },
                )
                assert reg_exec.status_code in (200, 201), f"Failed to register staging executive {idx}: {reg_exec.text}"

            assign_res = await client.post(
                f"{base_url}/rest/v1/rpc/assign_pickup_executive",
                headers=srv_headers,
                json={"p_booking_id": race_booking_id, "p_driver_id": uid_exec1},
            )
            assert assign_res.status_code == 200, f"Service-role assign failed: {assign_res.text}"

            # 8a. Verify unassigned & deactivated executive rejections directly against PostgREST
            r_unassigned_rpc = await client.post(
                f"{base_url}/rest/v1/rpc/inspect_parcel_and_pickup",
                headers={**base_headers, "Authorization": f"Bearer {tok_exec2}"},
                json={
                    "p_booking_id": race_booking_id, "p_driver_id": uid_exec2,
                    "p_actual_weight": 2.5, "p_actual_length": 30, "p_actual_width": 20, "p_actual_height": 15,
                    "p_packaging_status": "ORIGINAL", "p_final_price": 424.80,
                },
            )
            assert r_unassigned_rpc.status_code in (401, 403), f"Unassigned exec was not rejected: {r_unassigned_rpc.status_code} {r_unassigned_rpc.text}"

            r_deactivated_rpc = await client.post(
                f"{base_url}/rest/v1/rpc/inspect_parcel_and_pickup",
                headers={**base_headers, "Authorization": f"Bearer {tok_exec3}"},
                json={
                    "p_booking_id": race_booking_id, "p_driver_id": uid_exec3,
                    "p_actual_weight": 2.5, "p_actual_length": 30, "p_actual_width": 20, "p_actual_height": 15,
                    "p_packaging_status": "ORIGINAL",
                },
            )
            assert r_deactivated_rpc.status_code in (401, 403), f"Deactivated exec was not rejected: {r_deactivated_rpc.status_code} {r_deactivated_rpc.text}"
            print("[PASS] 8a. Live PostgREST rejected unassigned & deactivated executives (401/403)")

            # 8a-2. Verify assigned active executive CANNOT submit a tampered final price directly to RPC
            exec1_headers = {**base_headers, "Authorization": f"Bearer {tok_exec1}"}
            r_tampered_price = await client.post(
                f"{base_url}/rest/v1/rpc/inspect_parcel_and_pickup",
                headers=exec1_headers,
                json={
                    "p_booking_id": race_booking_id,
                    "p_driver_id": uid_exec1,
                    "p_actual_weight": 2.8,
                    "p_actual_length": 32,
                    "p_actual_width": 22,
                    "p_actual_height": 16,
                    "p_packaging_status": "REPACKAGED",
                    "p_final_price": 0.01,
                },
            )
            assert r_tampered_price.status_code in (401, 403), (
                f"Manipulated p_final_price was NOT rejected via direct RPC! Got {r_tampered_price.status_code} {r_tampered_price.text}"
            )
            print("[PASS] 8a-2. Direct PostgREST RPC rejected manipulated final_price (403)")

            # 8b. Fire two simultaneous HTTP sessions to inspect_parcel_and_pickup (server computes canonical final_price)
            inspect_body = {
                "p_booking_id": race_booking_id,
                "p_driver_id": uid_exec1,
                "p_actual_weight": 2.8,
                "p_actual_length": 32,
                "p_actual_width": 22,
                "p_actual_height": 16,
                "p_packaging_status": "REPACKAGED",
                "p_packaging_condition": "MINOR_WEAR",
                "p_inspection_notes": "Concurrent session race test",
            }

            async def call_inspect():
                async with httpx.AsyncClient(timeout=20) as c_sess:
                    return await c_sess.post(
                        f"{base_url}/rest/v1/rpc/inspect_parcel_and_pickup",
                        headers=exec1_headers,
                        json=inspect_body,
                    )

            res_i1, res_i2 = await asyncio.gather(call_inspect(), call_inspect())
            inspect_codes = sorted([res_i1.status_code, res_i2.status_code])
            assert inspect_codes[0] != 200 and inspect_codes[1] == 200, (
                f"Concurrent inspect race failed! Expected 1 success & 1 failure, got {res_i1.status_code}/{res_i2.status_code}"
            )

            insp_rows = await client.get(
                f"{base_url}/rest/v1/parcel_inspections?booking_id=eq.{race_booking_id}&select=id",
                headers=srv_headers,
            )
            assert insp_rows.status_code == 200 and len(insp_rows.json()) == 1, (
                f"Expected exactly 1 inspection row after race, got {insp_rows.text}"
            )
            print("[PASS] 8b. Concurrent-session inspect_parcel_and_pickup: 1 succeeded, 1 rejected, 1 inspection row created")

            # 8c. Fire two simultaneous HTTP sessions to update_booking_workflow_status (PICKED_UP -> IN_TRANSIT)
            async def call_status():
                async with httpx.AsyncClient(timeout=20) as c_sess:
                    return await c_sess.post(
                        f"{base_url}/rest/v1/rpc/update_booking_workflow_status",
                        headers=exec1_headers,
                        json={"p_booking_id": race_booking_id, "p_driver_id": uid_exec1, "p_new_status": "IN_TRANSIT"},
                    )

            res_s1, res_s2 = await asyncio.gather(call_status(), call_status())
            status_codes = sorted([res_s1.status_code, res_s2.status_code])
            assert status_codes[0] != 200 and status_codes[1] == 200, (
                f"Concurrent status update race failed! Expected 1 success & 1 failure, got {res_s1.status_code}/{res_s2.status_code}"
            )
            print("[PASS] 8c. Concurrent-session update_booking_workflow_status: 1 succeeded, 1 rejected cleanly")
        else:
            print("[INFO] 8. Set SUPABASE_SERVICE_ROLE_KEY to also execute automated concurrent-session & executive RPC race checks.")

    print("=" * 70)
    print("ALL LIVE SUPABASE SECURITY CHECKS PASSED!")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(run_live_security_checks())
