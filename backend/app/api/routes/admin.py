from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import bearer_token, require_admin, validate_uuid
from app.api.routes.bookings import _build_tracking_response, to_booking_response
from app.core.config import get_settings
from app.schemas.booking import (
    AdminInspectionListResponse,
    AdminStatsResponse,
    BookingListResponse,
    BookingResponse,
    BookingStatus,
    BookingStatusUpdateRequest,
    BookingStatusUpdateResponse,
    BookingTrackingResponse,
    CourierPartnerCreateRequest,
    CourierPartnerListResponse,
    CourierPartnerResponse,
    CourierPartnerStatusUpdateRequest,
    ParcelInspectionRecordResponse,
    PartnerHandoverRequest,
    PartnerHandoverResponse,
    PickupAssignRequest,
    PickupAssignResponse,
    PickupExecutiveCreateRequest,
    PickupExecutiveListResponse,
    PickupExecutiveResponse,
    PickupExecutiveStatusUpdateRequest,
)
from app.schemas.customer import CustomerProfile
from app.services.supabase import SupabaseClient, SupabaseError

router = APIRouter(prefix="/admin", tags=["Admin Operations & Management"])


@router.get("/bookings", response_model=BookingListResponse)
async def list_all_bookings(
    status_filter: BookingStatus | None = Query(default=None, alias="status", description="Filter by booking status"),
    driver_id: str | None = Query(default=None, description="Filter by assigned pickup executive ID"),
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> BookingListResponse:
    """List all courier bookings in the platform with optional status and driver filtering.

    Requires administrative authorization.
    """
    if driver_id is not None:
        validate_uuid(driver_id, "driver_id")
    try:
        rows = await SupabaseClient(get_settings()).list_all_bookings(
            token,
            status=status_filter.value if status_filter else None,
            driver_id=driver_id,
        )
        items = [to_booking_response(row) for row in rows]
        return BookingListResponse(items=items, total=len(items))
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/bookings/{booking_id}", response_model=BookingResponse)
async def get_booking_details(
    booking_id: str,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> BookingResponse:
    """Retrieve full details of any booking.

    Requires administrative authorization.
    """
    validate_uuid(booking_id, "booking_id")
    try:
        row = await SupabaseClient(get_settings()).get_booking_admin(token, booking_id)
        if not row:
            raise HTTPException(status_code=404, detail="Booking not found")
        return to_booking_response(row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.post("/bookings/{booking_id}/assign", response_model=PickupAssignResponse)
async def assign_pickup_executive(
    booking_id: str,
    data: PickupAssignRequest,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> PickupAssignResponse:
    """Assign a pickup executive to a courier booking.

    Transitions booking status from PENDING_PICKUP to PICKUP_ASSIGNED.
    Requires administrative authorization.
    """
    validate_uuid(booking_id, "booking_id")
    validate_uuid(data.driver_id, "driver_id")

    try:
        client = SupabaseClient(get_settings())
        # Check that booking exists and is in assignable status
        booking = await client.get_booking_admin(token, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")

        current_status = booking.get("status")
        if current_status not in (BookingStatus.PENDING_PICKUP.value, BookingStatus.PICKUP_ASSIGNED.value):
            raise HTTPException(
                status_code=400,
                detail=f"Cannot assign pickup executive to booking with status '{current_status}'. Must be in 'PENDING_PICKUP' or 'PICKUP_ASSIGNED'.",
            )

        updated_row = await client.assign_pickup_executive(token, booking_id, data.driver_id)
        return PickupAssignResponse(
            id=str(updated_row["id"]),
            tracking_number=updated_row["tracking_number"],
            status=BookingStatus(updated_row["status"]),
            assigned_driver_id=str(updated_row["assigned_driver_id"]),
            message="Pickup executive assigned successfully",
        )
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to assign pickup executive: {exc}")


@router.get("/executives", response_model=PickupExecutiveListResponse)
async def list_pickup_executives(
    active_only: bool = Query(default=True, description="Filter by active executives"),
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> PickupExecutiveListResponse:
    """List registered pickup executives."""
    try:
        rows = await SupabaseClient(get_settings()).list_pickup_executives(token, active_only=active_only)
        items = [PickupExecutiveResponse(**row) for row in rows]
        return PickupExecutiveListResponse(items=items, total=len(items))
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.post("/executives", response_model=PickupExecutiveResponse, status_code=status.HTTP_201_CREATED)
async def create_pickup_executive(
    data: PickupExecutiveCreateRequest,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> PickupExecutiveResponse:
    """Register a user as an active pickup executive."""
    validate_uuid(data.user_id, "user_id")

    try:
        row = await SupabaseClient(get_settings()).create_pickup_executive(token, data.model_dump())
        return PickupExecutiveResponse(**row)
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to register pickup executive: {exc}")


@router.get("/executives/{user_id}", response_model=PickupExecutiveResponse)
async def get_pickup_executive_admin(
    user_id: str,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> PickupExecutiveResponse:
    """Retrieve a single pickup executive profile."""
    validate_uuid(user_id, "user_id")
    try:
        row = await SupabaseClient(get_settings()).get_executive_profile(token, user_id)
        if not row:
            raise HTTPException(status_code=404, detail="Pickup executive not found")
        return PickupExecutiveResponse(**row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.patch("/executives/{user_id}/status", response_model=PickupExecutiveResponse)
async def update_pickup_executive_status(
    user_id: str,
    data: PickupExecutiveStatusUpdateRequest,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> PickupExecutiveResponse:
    """Activate or deactivate a pickup executive account."""
    validate_uuid(user_id, "user_id")
    try:
        row = await SupabaseClient(get_settings()).set_pickup_executive_status(token, user_id, data.is_active)
        return PickupExecutiveResponse(**row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to update executive status: {exc}")


@router.get("/bookings/{booking_id}/inspections", response_model=list[ParcelInspectionRecordResponse])
async def get_booking_inspections_admin(
    booking_id: str,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> list[ParcelInspectionRecordResponse]:
    """Retrieve parcel inspection audit records for any booking."""
    validate_uuid(booking_id, "booking_id")
    try:
        rows = await SupabaseClient(get_settings()).list_parcel_inspections(token, booking_id)
        return [ParcelInspectionRecordResponse(**row) for row in rows]
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/bookings/{booking_id}/tracking", response_model=BookingTrackingResponse)
async def get_booking_tracking_admin(
    booking_id: str,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> BookingTrackingResponse:
    """Retrieve full status timeline, inspection audit, and handover record for any booking."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        row = await client.get_booking_admin(token, booking_id)
        if not row:
            raise HTTPException(status_code=404, detail="Booking not found")
        return await _build_tracking_response(client, token, row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.patch("/bookings/{booking_id}/status", response_model=BookingStatusUpdateResponse)
async def admin_update_booking_status(
    booking_id: str,
    data: BookingStatusUpdateRequest,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> BookingStatusUpdateResponse:
    """Admin workflow progression and exception cancellation endpoint."""
    validate_uuid(booking_id, "booking_id")
    admin_transitions = {
        BookingStatus.PENDING_PICKUP.value: [BookingStatus.CANCELLED.value],
        BookingStatus.PICKUP_ASSIGNED.value: [BookingStatus.CANCELLED.value],
        BookingStatus.PICKED_UP.value: [BookingStatus.IN_TRANSIT.value, BookingStatus.CANCELLED.value],
        BookingStatus.IN_TRANSIT.value: [BookingStatus.OUT_FOR_DELIVERY.value, BookingStatus.CANCELLED.value],
        BookingStatus.OUT_FOR_DELIVERY.value: [BookingStatus.DELIVERED.value, BookingStatus.CANCELLED.value],
    }
    try:
        client = SupabaseClient(get_settings())
        booking = await client.get_booking_admin(token, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")

        current_status = booking.get("status")
        allowed_next = admin_transitions.get(current_status, [])
        if data.status.value not in allowed_next:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid admin status transition from '{current_status}' to '{data.status.value}'. Allowed: {allowed_next}",
            )

        updated_row = await client.update_booking_workflow_status(
            access_token=token,
            booking_id=booking_id,
            driver_id=booking.get("assigned_driver_id"),
            new_status=data.status.value,
            notes=data.notes,
        )
        return BookingStatusUpdateResponse(
            id=str(updated_row["id"]),
            tracking_number=updated_row["tracking_number"],
            status=BookingStatus(updated_row["status"]),
            updated_at=updated_row["updated_at"],
            message=f"Booking status updated to {data.status.value}",
        )
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to update booking status: {exc}")


# =========================================================================
# Phase 7: Courier Partner Management & Handover Endpoints
# =========================================================================
@router.get("/partners", response_model=CourierPartnerListResponse)
async def list_courier_partners(
    active_only: bool = Query(default=False, description="Filter to active courier partners only"),
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> CourierPartnerListResponse:
    """List authorized external courier partners registered with AIVA."""
    try:
        rows = await SupabaseClient(get_settings()).list_courier_partners(token, active_only=active_only)
        items = [CourierPartnerResponse(**row) for row in rows]
        return CourierPartnerListResponse(items=items, total=len(items))
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.post("/partners", response_model=CourierPartnerResponse, status_code=status.HTTP_201_CREATED)
async def register_courier_partner(
    data: CourierPartnerCreateRequest,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> CourierPartnerResponse:
    """Register or update an authorized courier partner."""
    try:
        row = await SupabaseClient(get_settings()).register_courier_partner(token, data.model_dump())
        return CourierPartnerResponse(**row)
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to register courier partner: {exc}")


@router.patch("/partners/{partner_id}/status", response_model=CourierPartnerResponse)
async def update_courier_partner_status(
    partner_id: str,
    data: CourierPartnerStatusUpdateRequest,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> CourierPartnerResponse:
    """Activate or deactivate a courier partner."""
    validate_uuid(partner_id, "partner_id")
    try:
        row = await SupabaseClient(get_settings()).set_courier_partner_status(token, partner_id, data.is_active)
        return CourierPartnerResponse(**row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to update courier partner status: {exc}")


@router.post("/bookings/{booking_id}/handover", response_model=PartnerHandoverResponse)
async def record_booking_partner_handover(
    booking_id: str,
    data: PartnerHandoverRequest,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> PartnerHandoverResponse:
    """Record logistics partner assignment and physical handover details for a picked-up booking."""
    validate_uuid(booking_id, "booking_id")
    validate_uuid(data.partner_id, "partner_id")
    try:
        client = SupabaseClient(get_settings())
        booking = await client.get_booking_admin(token, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")

        current_status = booking.get("status")
        if current_status not in (BookingStatus.PICKED_UP.value, BookingStatus.IN_TRANSIT.value):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Cannot record partner handover in status '{current_status}'. "
                    "Parcel must be PICKED_UP or IN_TRANSIT."
                ),
            )

        partner = await client.get_courier_partner(token, data.partner_id)
        if not partner or not partner.get("is_active"):
            raise HTTPException(status_code=400, detail="Courier partner not found or inactive")

        handover_row = await client.record_partner_handover(token, booking_id, data.model_dump())
        return PartnerHandoverResponse(
            **handover_row,
            partner_code=partner.get("partner_code"),
            partner_name=partner.get("name"),
        )
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to record partner handover: {exc}")


@router.get("/bookings/{booking_id}/handover", response_model=PartnerHandoverResponse)
async def get_booking_partner_handover(
    booking_id: str,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> PartnerHandoverResponse:
    """Retrieve the recorded courier partner handover details for a booking."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        handover_row = await client.get_booking_handover(token, booking_id)
        if not handover_row:
            raise HTTPException(status_code=404, detail="Partner handover record not found")
        partner = await client.get_courier_partner(token, str(handover_row["partner_id"]))
        return PartnerHandoverResponse(
            **handover_row,
            partner_code=partner.get("partner_code") if partner else None,
            partner_name=partner.get("name") if partner else None,
        )
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/bookings/{booking_id}/handovers", response_model=list[PartnerHandoverResponse])
async def list_booking_partner_handover_history(
    booking_id: str,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> list[PartnerHandoverResponse]:
    """Retrieve the complete append-only partner handover audit history for a booking."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        rows = await client.list_booking_handovers(token, booking_id)
        partner_cache: dict[str, dict[str, Any] | None] = {}
        results: list[PartnerHandoverResponse] = []
        for h_row in rows:
            pid = str(h_row["partner_id"])
            if pid not in partner_cache:
                partner_cache[pid] = await client.get_courier_partner(token, pid)
            partner = partner_cache[pid]
            results.append(
                PartnerHandoverResponse(
                    **h_row,
                    partner_code=partner.get("partner_code") if partner else None,
                    partner_name=partner.get("name") if partner else None,
                )
            )
        return results
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


# =========================================================================
# Phase 9: Admin Customer, Inspection & Operational Statistics Modules
# =========================================================================
@router.get("/customers", response_model=list[CustomerProfile])
async def list_customers_admin(
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> list[CustomerProfile]:
    """List customer profiles for administrative management."""
    try:
        rows = await SupabaseClient(get_settings()).list_all_customers(token)
        return [CustomerProfile.model_validate(row) for row in rows]
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/customers/{user_id}", response_model=CustomerProfile)
async def get_customer_admin(
    user_id: str,
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> CustomerProfile:
    """Retrieve a single customer profile for administrative review."""
    validate_uuid(user_id, "user_id")
    try:
        row = await SupabaseClient(get_settings()).get_customer_profile_admin(token, user_id)
        if not row:
            raise HTTPException(status_code=404, detail="Customer profile not found")
        return CustomerProfile.model_validate(row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/inspections", response_model=AdminInspectionListResponse)
async def list_all_inspections_admin(
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> AdminInspectionListResponse:
    """List parcel inspection audit records across all bookings."""
    try:
        rows = await SupabaseClient(get_settings()).list_all_inspections(token)
        items = [ParcelInspectionRecordResponse(**row) for row in rows]
        return AdminInspectionListResponse(items=items, total=len(items))
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/stats", response_model=AdminStatsResponse)
async def get_operational_stats(
    token: str = Depends(bearer_token),
    _admin: dict[str, Any] = Depends(require_admin),
) -> AdminStatsResponse:
    """Compute real database-backed operational counts and revenue summaries."""
    try:
        client = SupabaseClient(get_settings())
        customers = await client.list_all_customers(token)
        bookings = await client.list_all_bookings(token)
        executives = await client.list_pickup_executives(token, active_only=False)
        partners = await client.list_courier_partners(token, active_only=False)
        inspections = await client.list_all_inspections(token)

        by_status: dict[str, int] = {status_item.value: 0 for status_item in BookingStatus}
        total_estimated = 0.0
        total_final = 0.0
        delivered_revenue = 0.0
        handed_over_bookings = 0

        for row in bookings:
            st = str(row.get("status") or "")
            by_status[st] = by_status.get(st, 0) + 1
            if row.get("estimated_price") is not None:
                total_estimated += float(row["estimated_price"])
            if row.get("final_price") is not None:
                price_val = float(row["final_price"])
                total_final += price_val
                if st == BookingStatus.DELIVERED.value:
                    delivered_revenue += price_val
            if row.get("courier_partner_id") or row.get("handed_over_at"):
                handed_over_bookings += 1

        return AdminStatsResponse(
            total_customers=len(customers),
            total_bookings=len(bookings),
            bookings_by_status=by_status,
            active_executives=sum(1 for ex in executives if ex.get("is_active")),
            total_executives=len(executives),
            active_partners=sum(1 for pt in partners if pt.get("is_active")),
            total_partners=len(partners),
            inspected_bookings=len(inspections),
            handed_over_bookings=handed_over_bookings,
            total_estimated_revenue=round(total_estimated, 2),
            total_final_revenue=round(total_final, 2),
            delivered_revenue=round(delivered_revenue, 2),
        )
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to compute operational statistics: {exc}")
