from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import bearer_token, current_user_id, get_user_role, require_driver, validate_uuid
from app.api.routes.bookings import to_booking_response
from app.core.config import get_settings
from app.schemas.booking import (
    BookingListResponse,
    BookingResponse,
    BookingStatus,
    BookingStatusUpdateRequest,
    BookingStatusUpdateResponse,
    ParcelCategory,
    ParcelInspectionRecordResponse,
    ParcelInspectRequest,
    ParcelInspectResponse,
    PickupAcceptResponse,
    PickupExecutiveResponse,
    PickupExecutiveUpdateRequest,
)
from app.services.pricing import calculate_pricing
from app.services.supabase import SupabaseClient, SupabaseError

router = APIRouter(prefix="/driver", tags=["Pickup Executive & Driver Operations"])


async def _verify_active_executive_or_admin(
    client: SupabaseClient,
    token: str,
    driver_id: str,
    driver_claims: dict[str, Any],
) -> tuple[bool, dict[str, Any] | None]:
    """Verify non-admin executives hold an active record in public.pickup_executives."""
    caller_role = get_user_role(driver_claims)
    is_admin = caller_role in ("admin", "service_role")
    if is_admin:
        return True, None

    exec_profile = await client.get_executive_profile(token, driver_id)
    if not exec_profile or not exec_profile.get("is_active"):
        raise HTTPException(
            status_code=403,
            detail="Forbidden: Pickup executive account is inactive or unregistered",
        )
    return False, exec_profile


@router.get("/bookings", response_model=BookingListResponse)
async def list_assigned_bookings(
    status_filter: BookingStatus | None = Query(default=None, alias="status", description="Filter by booking status"),
    token: str = Depends(bearer_token),
    driver_id: str = Depends(current_user_id),
    driver_claims: dict[str, Any] = Depends(require_driver),
) -> BookingListResponse:
    """List all courier bookings assigned to the authenticated active pickup executive."""
    try:
        client = SupabaseClient(get_settings())
        await _verify_active_executive_or_admin(client, token, driver_id, driver_claims)
        rows = await client.list_driver_bookings(
            token, driver_id, status=status_filter.value if status_filter else None
        )
        items = [to_booking_response(row) for row in rows]
        return BookingListResponse(items=items, total=len(items))
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/bookings/{booking_id}", response_model=BookingResponse)
async def get_assigned_booking_details(
    booking_id: str,
    token: str = Depends(bearer_token),
    driver_id: str = Depends(current_user_id),
    driver_claims: dict[str, Any] = Depends(require_driver),
) -> BookingResponse:
    """Retrieve details of a specific booking assigned to the authenticated active pickup executive."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        is_admin, _ = await _verify_active_executive_or_admin(client, token, driver_id, driver_claims)
        booking = await client.get_booking_admin(token, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")
        if not is_admin and str(booking.get("assigned_driver_id")) != driver_id:
            raise HTTPException(status_code=403, detail="Forbidden: Booking is not assigned to you")
        return to_booking_response(booking)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.post("/bookings/{booking_id}/accept", response_model=PickupAcceptResponse)
async def accept_assigned_pickup(
    booking_id: str,
    token: str = Depends(bearer_token),
    driver_id: str = Depends(current_user_id),
    driver_claims: dict[str, Any] = Depends(require_driver),
) -> PickupAcceptResponse:
    """Confirm that the assigned active pickup executive has accepted the pickup task."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        is_admin, _ = await _verify_active_executive_or_admin(client, token, driver_id, driver_claims)
        booking = await client.get_booking_admin(token, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")

        assigned_driver = booking.get("assigned_driver_id")
        if not assigned_driver:
            raise HTTPException(status_code=403, detail="Forbidden: Booking has no assigned pickup executive")
        if not is_admin and str(assigned_driver) != driver_id:
            raise HTTPException(status_code=403, detail="Forbidden: Booking is not assigned to you")
        if booking.get("status") != BookingStatus.PICKUP_ASSIGNED.value:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Cannot accept pickup in status '{booking.get('status')}'. "
                    f"Status must be '{BookingStatus.PICKUP_ASSIGNED.value}'."
                ),
            )

        updated_row = await client.accept_pickup_assignment(
            access_token=token,
            booking_id=booking_id,
            driver_id=str(assigned_driver) if is_admin else driver_id,
        )
        return PickupAcceptResponse(
            id=str(updated_row["id"]),
            tracking_number=updated_row["tracking_number"],
            status=BookingStatus(updated_row["status"]),
            assigned_driver_id=str(updated_row["assigned_driver_id"]),
            pickup_accepted_at=updated_row.get("pickup_accepted_at"),
        )
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to accept pickup assignment: {exc}")


@router.post("/bookings/{booking_id}/inspect", response_model=ParcelInspectResponse)
async def inspect_parcel(
    booking_id: str,
    data: ParcelInspectRequest,
    token: str = Depends(bearer_token),
    driver_id: str = Depends(current_user_id),
    driver_claims: dict[str, Any] = Depends(require_driver),
) -> ParcelInspectResponse:
    """Record physical parcel inspection measurements upon pickup and calculate final price.

    Updates actual weight, dimensions, and packaging condition. Automatically calculates
    final price through the pricing engine and transitions status to PICKED_UP.
    """
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        is_admin, _ = await _verify_active_executive_or_admin(client, token, driver_id, driver_claims)

        # Retrieve booking to inspect current state, category, and locations
        booking = await client.get_booking_admin(token, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")

        assigned_driver = booking.get("assigned_driver_id")
        if not assigned_driver:
            raise HTTPException(status_code=403, detail="Forbidden: Booking has no assigned pickup executive")
        if not is_admin and str(assigned_driver) != driver_id:
            raise HTTPException(status_code=403, detail="Forbidden: Booking is not assigned to you")

        current_status = booking.get("status")
        if current_status != BookingStatus.PICKUP_ASSIGNED.value:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot inspect booking with status '{current_status}'. Status must be '{BookingStatus.PICKUP_ASSIGNED.value}'.",
            )

        # Calculate final price using actual inspected measurements
        category = ParcelCategory(booking["parcel_category"])
        pickup_state = booking.get("pickup_state") or ""
        receiver_state = booking.get("receiver_state") or ""

        pricing = calculate_pricing(
            weight_kg=data.actual_weight_kg,
            length_cm=data.actual_length_cm,
            width_cm=data.actual_width_cm,
            height_cm=data.actual_height_cm,
            category=category,
            packaging_status=data.packaging_status.value,
            pickup_state=pickup_state,
            receiver_state=receiver_state,
        )

        # Call concurrency-safe database RPC
        updated_row = await client.inspect_parcel_and_pickup(
            access_token=token,
            booking_id=booking_id,
            driver_id=str(assigned_driver) if is_admin else driver_id,
            actual_weight=data.actual_weight_kg,
            actual_length=data.actual_length_cm,
            actual_width=data.actual_width_cm,
            actual_height=data.actual_height_cm,
            packaging_status=data.packaging_status.value,
            final_price=pricing.total_price,
            special_instructions=data.special_instructions,
            packaging_condition=data.packaging_condition.value,
            inspection_notes=data.inspection_notes,
            parcel_condition=data.parcel_condition.value,
            pickup_completion_notes=data.pickup_completion_notes,
        )

        return ParcelInspectResponse(
            id=str(updated_row["id"]),
            tracking_number=updated_row["tracking_number"],
            status=BookingStatus(updated_row["status"]),
            actual_weight_kg=float(updated_row["actual_weight_kg"]),
            actual_length_cm=float(updated_row["actual_length_cm"]),
            actual_width_cm=float(updated_row["actual_width_cm"]),
            actual_height_cm=float(updated_row["actual_height_cm"]),
            packaging_status=str(updated_row["packaging_status"]),
            packaging_condition=str(updated_row.get("packaging_condition") or data.packaging_condition.value),
            parcel_condition=str(updated_row.get("parcel_condition") or data.parcel_condition.value),
            inspection_notes=updated_row.get("inspection_notes", data.inspection_notes),
            pickup_completed_at=updated_row.get("pickup_completed_at"),
            pickup_completion_notes=updated_row.get("pickup_completion_notes", data.pickup_completion_notes),
            final_price=float(updated_row["final_price"]),
            pricing_breakdown=pricing.to_dict(),
            message="Parcel inspection completed and final price computed successfully",
        )
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to record parcel inspection: {exc}")


@router.patch("/bookings/{booking_id}/status", response_model=BookingStatusUpdateResponse)
async def update_delivery_status(
    booking_id: str,
    data: BookingStatusUpdateRequest,
    token: str = Depends(bearer_token),
    driver_id: str = Depends(current_user_id),
    driver_claims: dict[str, Any] = Depends(require_driver),
) -> BookingStatusUpdateResponse:
    """Transition courier booking delivery status along the delivery lifecycle.

    Supported transitions for pickup executives:
    - PICKED_UP -> IN_TRANSIT
    - IN_TRANSIT -> OUT_FOR_DELIVERY
    - OUT_FOR_DELIVERY -> DELIVERED

    Only administrators can transition post-pickup bookings to CANCELLED.
    """
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        is_admin, _ = await _verify_active_executive_or_admin(client, token, driver_id, driver_claims)

        if data.status == BookingStatus.CANCELLED and not is_admin:
            raise HTTPException(
                status_code=403,
                detail="Forbidden: Only administrators can cancel post-pickup shipments",
            )

        booking = await client.get_booking_admin(token, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")

        if not is_admin and str(booking.get("assigned_driver_id")) != driver_id:
            raise HTTPException(status_code=403, detail="Forbidden: Booking is not assigned to you")

        current_status = booking.get("status")

        # Validate workflow transitions strictly by role
        executive_transitions = {
            BookingStatus.PICKED_UP.value: [BookingStatus.IN_TRANSIT.value],
            BookingStatus.IN_TRANSIT.value: [BookingStatus.OUT_FOR_DELIVERY.value],
            BookingStatus.OUT_FOR_DELIVERY.value: [BookingStatus.DELIVERED.value],
        }
        admin_transitions = {
            BookingStatus.PICKUP_ASSIGNED.value: [BookingStatus.CANCELLED.value],
            BookingStatus.PICKED_UP.value: [BookingStatus.IN_TRANSIT.value, BookingStatus.CANCELLED.value],
            BookingStatus.IN_TRANSIT.value: [BookingStatus.OUT_FOR_DELIVERY.value, BookingStatus.CANCELLED.value],
            BookingStatus.OUT_FOR_DELIVERY.value: [BookingStatus.DELIVERED.value, BookingStatus.CANCELLED.value],
        }

        allowed_map = admin_transitions if is_admin else executive_transitions
        allowed_next = allowed_map.get(current_status, [])
        if data.status.value not in allowed_next:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status transition from '{current_status}' to '{data.status.value}'. Allowed: {allowed_next}",
            )

        target_driver_id = str(booking.get("assigned_driver_id") or driver_id)
        updated_row = await client.update_booking_workflow_status(
            access_token=token,
            booking_id=booking_id,
            driver_id=target_driver_id,
            new_status=data.status.value,
            notes=data.notes,
        )

        return BookingStatusUpdateResponse(
            id=str(updated_row["id"]),
            tracking_number=updated_row["tracking_number"],
            status=BookingStatus(updated_row["status"]),
            updated_at=updated_row["updated_at"],
            message=f"Booking status transitioned to {data.status.value}",
        )
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to update booking status: {exc}")


@router.get("/profile", response_model=PickupExecutiveResponse)
async def get_driver_profile(
    token: str = Depends(bearer_token),
    driver_id: str = Depends(current_user_id),
    driver_claims: dict[str, Any] = Depends(require_driver),
) -> PickupExecutiveResponse:
    """Retrieve the authenticated pickup executive's profile."""
    try:
        client = SupabaseClient(get_settings())
        is_admin, exec_profile = await _verify_active_executive_or_admin(client, token, driver_id, driver_claims)
        row = await client.get_executive_profile(token, driver_id) if is_admin else exec_profile
        if not row:
            raise HTTPException(status_code=404, detail="Pickup executive profile not found")
        return PickupExecutiveResponse(**row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.put("/profile", response_model=PickupExecutiveResponse)
async def update_driver_profile(
    data: PickupExecutiveUpdateRequest,
    token: str = Depends(bearer_token),
    driver_id: str = Depends(current_user_id),
    driver_claims: dict[str, Any] = Depends(require_driver),
) -> PickupExecutiveResponse:
    """Update permitted contact and vehicle details of the authenticated active pickup executive."""
    try:
        client = SupabaseClient(get_settings())
        await _verify_active_executive_or_admin(client, token, driver_id, driver_claims)
        row = await client.update_executive_profile(
            token,
            driver_id,
            {
                "phone": data.phone,
                "vehicle_type": data.vehicle_type.value,
                "vehicle_number": data.vehicle_number,
            },
        )
        if not row:
            raise HTTPException(status_code=404, detail="Pickup executive profile not found or inactive")
        return PickupExecutiveResponse(**row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to update pickup executive profile: {exc}")


@router.get("/bookings/{booking_id}/inspections", response_model=list[ParcelInspectionRecordResponse])
async def get_driver_booking_inspections(
    booking_id: str,
    token: str = Depends(bearer_token),
    driver_id: str = Depends(current_user_id),
    driver_claims: dict[str, Any] = Depends(require_driver),
) -> list[ParcelInspectionRecordResponse]:
    """Retrieve parcel inspection records for a booking assigned to the executive."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        is_admin, _ = await _verify_active_executive_or_admin(client, token, driver_id, driver_claims)
        booking = await client.get_booking_admin(token, booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")
        if not is_admin and str(booking.get("assigned_driver_id")) != driver_id:
            raise HTTPException(status_code=403, detail="Forbidden: Booking is not assigned to you")
        rows = await client.list_parcel_inspections(token, booking_id)
        return [ParcelInspectionRecordResponse(**row) for row in rows]
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")
