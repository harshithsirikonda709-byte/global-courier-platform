"""HTTP client for Supabase Auth, customer_profiles, and bookings tables."""

from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import Settings


class SupabaseError(Exception):
    pass


class SupabaseClient:
    def __init__(self, settings: Settings):
        if not settings.supabase_configured:
            raise SupabaseError("Supabase is not configured. Copy .env.example to .env and add project keys.")
        self.base_url = settings.supabase_url.rstrip("/")
        self.anon_key = settings.supabase_anon_key

    def _headers(self, access_token: str | None = None) -> dict[str, str]:
        return {
            "apikey": self.anon_key,
            "Authorization": f"Bearer {access_token or self.anon_key}",
            "Content-Type": "application/json",
        }

    # Authentication
    async def sign_up(self, email: str, password: str, metadata: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/auth/v1/signup", {"email": email, "password": password, "data": metadata})

    async def sign_in(self, email: str, password: str) -> dict[str, Any]:
        return await self._request("POST", "/auth/v1/token?grant_type=password", {"email": email, "password": password})

    async def refresh_session(self, refresh_token: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/auth/v1/token?grant_type=refresh_token",
            {"refresh_token": refresh_token},
        )

    async def sign_out(self, access_token: str) -> None:
        await self._request("POST", "/auth/v1/logout", None, access_token)

    # Customer profiles
    async def profile(self, access_token: str, user_id: str) -> dict[str, Any] | None:
        rows = await self._request("GET", f"/rest/v1/customer_profiles?user_id=eq.{user_id}&select=*", None, access_token)
        return rows[0] if rows else None

    async def update_profile(self, access_token: str, user_id: str, values: dict[str, Any]) -> dict[str, Any] | None:
        rows = await self._request(
            "PATCH", f"/rest/v1/customer_profiles?user_id=eq.{user_id}", values, access_token,
            {"Prefer": "return=representation"},
        )
        return rows[0] if rows else None

    # Courier Bookings
    async def create_booking(self, access_token: str, record: dict[str, Any]) -> dict[str, Any]:
        rows = await self._request(
            "POST", "/rest/v1/bookings", record, access_token, {"Prefer": "return=representation"}
        )
        if not rows:
            raise SupabaseError("Failed to create booking in database")
        return rows[0]

    async def list_bookings(
        self, access_token: str, customer_id: str, status: str | None = None
    ) -> list[dict[str, Any]]:
        path = f"/rest/v1/bookings?customer_id=eq.{customer_id}&order=created_at.desc&select=*"
        if status:
            path += f"&status=eq.{status}"
        rows = await self._request("GET", path, None, access_token)
        return rows or []

    async def get_booking(self, access_token: str, booking_id: str, customer_id: str) -> dict[str, Any] | None:
        rows = await self._request(
            "GET", f"/rest/v1/bookings?id=eq.{booking_id}&customer_id=eq.{customer_id}&select=*", None, access_token
        )
        return rows[0] if rows else None

    async def get_booking_by_tracking(
        self, access_token: str, tracking_number: str, customer_id: str
    ) -> dict[str, Any] | None:
        encoded_tracking = quote(tracking_number, safe="")
        rows = await self._request(
            "GET",
            f"/rest/v1/bookings?tracking_number=eq.{encoded_tracking}&customer_id=eq.{customer_id}&select=*",
            None,
            access_token,
        )
        return rows[0] if rows else None

    async def list_booking_status_history(self, access_token: str, booking_id: str) -> list[dict[str, Any]]:
        rows = await self._request(
            "GET",
            f"/rest/v1/booking_status_history?booking_id=eq.{booking_id}&select=*&order=created_at.asc",
            None,
            access_token,
        )
        return rows or []

    async def update_booking(
        self, access_token: str, booking_id: str, customer_id: str, values: dict[str, Any]
    ) -> dict[str, Any] | None:
        rows = await self._request(
            "PATCH",
            f"/rest/v1/bookings?id=eq.{booking_id}&customer_id=eq.{customer_id}",
            values,
            access_token,
            {"Prefer": "return=representation"},
        )
        return rows[0] if rows else None

    async def cancel_customer_booking(self, access_token: str, booking_id: str) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/cancel_customer_booking",
            {"booking_id": booking_id},
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to cancel booking")
        return result if isinstance(result, dict) else result[0]

    # Day 4: Administrative and Driver Operations
    async def list_all_bookings(
        self, access_token: str, status: str | None = None, driver_id: str | None = None
    ) -> list[dict[str, Any]]:
        path = "/rest/v1/bookings?select=*&order=created_at.desc"
        if status:
            path += f"&status=eq.{status}"
        if driver_id:
            path += f"&assigned_driver_id=eq.{driver_id}"
        rows = await self._request("GET", path, None, access_token)
        return rows or []

    async def list_driver_bookings(
        self, access_token: str, driver_id: str, status: str | None = None
    ) -> list[dict[str, Any]]:
        path = f"/rest/v1/bookings?assigned_driver_id=eq.{driver_id}&select=*&order=created_at.desc"
        if status:
            path += f"&status=eq.{status}"
        rows = await self._request("GET", path, None, access_token)
        return rows or []

    async def get_booking_admin(self, access_token: str, booking_id: str) -> dict[str, Any] | None:
        rows = await self._request("GET", f"/rest/v1/bookings?id=eq.{booking_id}&select=*", None, access_token)
        return rows[0] if rows else None

    async def assign_pickup_executive(
        self, access_token: str, booking_id: str, driver_id: str
    ) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/assign_pickup_executive",
            {"p_booking_id": booking_id, "p_driver_id": driver_id},
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to assign pickup executive")
        return result if isinstance(result, dict) else result[0]

    async def inspect_parcel_and_pickup(
        self,
        access_token: str,
        booking_id: str,
        driver_id: str,
        actual_weight: float,
        actual_length: float,
        actual_width: float,
        actual_height: float,
        packaging_status: str,
        final_price: float,
        special_instructions: str | None = None,
        packaging_condition: str = "INTACT",
        inspection_notes: str | None = None,
        parcel_condition: str = "GOOD",
        pickup_completion_notes: str | None = None,
    ) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/inspect_parcel_and_pickup",
            {
                "p_booking_id": booking_id,
                "p_driver_id": driver_id,
                "p_actual_weight": actual_weight,
                "p_actual_length": actual_length,
                "p_actual_width": actual_width,
                "p_actual_height": actual_height,
                "p_packaging_status": packaging_status,
                "p_final_price": final_price,
                "p_special_instructions": special_instructions,
                "p_packaging_condition": packaging_condition,
                "p_inspection_notes": inspection_notes,
                "p_parcel_condition": parcel_condition,
                "p_pickup_completion_notes": pickup_completion_notes,
            },
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to record parcel inspection")
        return result if isinstance(result, dict) else result[0]

    # Day 5: Pickup Executive Profiles & Inspection Records
    async def list_pickup_executives(self, access_token: str, active_only: bool = True) -> list[dict[str, Any]]:
        path = "/rest/v1/pickup_executives?select=*&order=created_at.desc"
        if active_only:
            path += "&is_active=eq.true"
        rows = await self._request("GET", path, None, access_token)
        return rows or []

    async def create_pickup_executive(self, access_token: str, record: dict[str, Any]) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/register_pickup_executive",
            {
                "p_user_id": record["user_id"],
                "p_employee_code": record["employee_code"],
                "p_full_name": record["full_name"],
                "p_phone": record["phone"],
                "p_vehicle_type": record["vehicle_type"].value
                if hasattr(record["vehicle_type"], "value")
                else record["vehicle_type"],
                "p_vehicle_number": record.get("vehicle_number"),
                "p_service_city": record["service_city"],
                "p_service_state": record["service_state"],
            },
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to create pickup executive profile")
        return result if isinstance(result, dict) else result[0]

    async def get_executive_profile(self, access_token: str, user_id: str) -> dict[str, Any] | None:
        rows = await self._request(
            "GET", f"/rest/v1/pickup_executives?user_id=eq.{user_id}&select=*", None, access_token
        )
        return rows[0] if rows else None

    async def set_pickup_executive_status(
        self, access_token: str, user_id: str, is_active: bool
    ) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/set_pickup_executive_status",
            {"p_user_id": user_id, "p_is_active": is_active},
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to update pickup executive status")
        return result if isinstance(result, dict) else result[0]

    async def accept_pickup_assignment(
        self, access_token: str, booking_id: str, driver_id: str
    ) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/accept_pickup_assignment",
            {"p_booking_id": booking_id, "p_driver_id": driver_id},
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to accept pickup assignment")
        return result if isinstance(result, dict) else result[0]

    async def update_executive_profile(
        self, access_token: str, user_id: str, values: dict[str, Any]
    ) -> dict[str, Any] | None:
        rows = await self._request(
            "PATCH",
            f"/rest/v1/pickup_executives?user_id=eq.{user_id}",
            values,
            access_token,
            {"Prefer": "return=representation"},
        )
        return rows[0] if rows else None

    async def list_parcel_inspections(self, access_token: str, booking_id: str) -> list[dict[str, Any]]:
        rows = await self._request(
            "GET",
            f"/rest/v1/parcel_inspections?booking_id=eq.{booking_id}&select=*&order=inspected_at.desc",
            None,
            access_token,
        )
        return rows or []

    async def update_booking_workflow_status(
        self,
        access_token: str,
        booking_id: str,
        driver_id: str | None,
        new_status: str,
        notes: str | None = None,
    ) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/update_booking_workflow_status",
            {
                "p_booking_id": booking_id,
                "p_driver_id": driver_id,
                "p_new_status": new_status,
                "p_notes": notes,
            },
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to update booking status")
        return result if isinstance(result, dict) else result[0]

    # Phase 7 & 9: Courier Partners, Handovers & Admin Management
    async def list_courier_partners(self, access_token: str, active_only: bool = False) -> list[dict[str, Any]]:
        path = "/rest/v1/courier_partners?select=*&order=created_at.desc"
        if active_only:
            path += "&is_active=eq.true"
        rows = await self._request("GET", path, None, access_token)
        return rows or []

    async def get_courier_partner(self, access_token: str, partner_id: str) -> dict[str, Any] | None:
        rows = await self._request(
            "GET", f"/rest/v1/courier_partners?id=eq.{partner_id}&select=*", None, access_token
        )
        return rows[0] if rows else None

    async def register_courier_partner(self, access_token: str, record: dict[str, Any]) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/register_courier_partner",
            {
                "p_partner_code": record["partner_code"],
                "p_name": record["name"],
                "p_contact_name": record.get("contact_name"),
                "p_contact_phone": record.get("contact_phone"),
                "p_contact_email": record.get("contact_email"),
                "p_service_regions": record.get("service_regions", []),
                "p_is_active": record.get("is_active", True),
            },
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to register courier partner")
        return result if isinstance(result, dict) else result[0]

    async def set_courier_partner_status(
        self, access_token: str, partner_id: str, is_active: bool
    ) -> dict[str, Any]:
        result = await self._request(
            "POST",
            "/rest/v1/rpc/set_courier_partner_status",
            {"p_partner_id": partner_id, "p_is_active": is_active},
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to update courier partner status")
        return result if isinstance(result, dict) else result[0]

    async def record_partner_handover(
        self, access_token: str, booking_id: str, record: dict[str, Any]
    ) -> dict[str, Any]:
        handed_over_at = record.get("handed_over_at")
        result = await self._request(
            "POST",
            "/rest/v1/rpc/record_partner_handover",
            {
                "p_booking_id": booking_id,
                "p_partner_id": record["partner_id"],
                "p_consignment_number": record["consignment_number"],
                "p_handed_over_at": handed_over_at.isoformat() if hasattr(handed_over_at, "isoformat") else handed_over_at,
                "p_receipt_reference": record.get("receipt_reference"),
                "p_handover_notes": record.get("handover_notes"),
                "p_transition_to_in_transit": record.get("transition_to_in_transit", True),
                "p_allow_rehandover": record.get("allow_rehandover", False),
            },
            access_token,
        )
        if not result:
            raise SupabaseError("Failed to record courier partner handover")
        return result if isinstance(result, dict) else result[0]

    async def get_booking_handover(self, access_token: str, booking_id: str) -> dict[str, Any] | None:
        rows = await self._request(
            "GET",
            f"/rest/v1/booking_handovers?booking_id=eq.{booking_id}&is_current=eq.true&order=handed_over_at.desc&limit=1&select=*",
            None,
            access_token,
        )
        return rows[0] if rows else None

    async def list_booking_handovers(self, access_token: str, booking_id: str) -> list[dict[str, Any]]:
        rows = await self._request(
            "GET",
            f"/rest/v1/booking_handovers?booking_id=eq.{booking_id}&select=*&order=handed_over_at.asc",
            None,
            access_token,
        )
        return rows or []

    async def list_all_customers(self, access_token: str) -> list[dict[str, Any]]:
        rows = await self._request(
            "GET", "/rest/v1/customer_profiles?select=*&order=created_at.desc", None, access_token
        )
        return rows or []

    async def get_customer_profile_admin(self, access_token: str, user_id: str) -> dict[str, Any] | None:
        rows = await self._request(
            "GET", f"/rest/v1/customer_profiles?user_id=eq.{user_id}&select=*", None, access_token
        )
        return rows[0] if rows else None

    async def list_all_inspections(self, access_token: str) -> list[dict[str, Any]]:
        rows = await self._request(
            "GET", "/rest/v1/parcel_inspections?select=*&order=inspected_at.desc", None, access_token
        )
        return rows or []

    # Common request executor
    async def _request(
        self,
        method: str,
        path: str,
        body: Any,
        access_token: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        headers = self._headers(access_token)
        headers.update(extra_headers or {})
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.request(method, f"{self.base_url}{path}", headers=headers, json=body)
        if response.is_error:
            detail = "Supabase request failed"
            if response.content:
                try:
                    payload = response.json()
                    if isinstance(payload, dict):
                        detail = str(
                            payload.get("msg")
                            or payload.get("message")
                            or payload.get("error_description")
                            or payload.get("error")
                            or response.text
                        )
                    else:
                        detail = response.text or detail
                except ValueError:
                    detail = response.text or detail
            raise SupabaseError(detail)
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise SupabaseError("Invalid JSON response received from database service") from exc
