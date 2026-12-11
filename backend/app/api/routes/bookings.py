import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import bearer_token, current_user_id, validate_uuid
from app.core.config import get_settings
from app.schemas.booking import (
    BookingCancelResponse,
    BookingCreateRequest,
    BookingListResponse,
    BookingResponse,
    BookingStatus,
    BookingStatusHistoryItem,
    BookingTrackingResponse,
    BookingUpdateRequest,
    ParcelCategory,
    ParcelDetails,
    ParcelInspectionRecordResponse,
    PartnerHandoverResponse,
    PickupDetails,
    ReceiverDetails,
)
from app.services.pricing import calculate_pricing
from app.services.supabase import SupabaseClient, SupabaseError

router = APIRouter(prefix="/bookings", tags=["Courier Bookings"])


def generate_tracking_number() -> str:
    """Generate a human-readable unique tracking identifier."""
    date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    random_suffix = uuid.uuid4().hex[:6].upper()
    return f"GCP-{date_str}-{random_suffix}"


def to_db_record(data: BookingCreateRequest, customer_id: str, tracking_number: str) -> dict[str, Any]:
    """Map the nested request model into flat database columns."""
    return {
        "tracking_number": tracking_number,
        "customer_id": customer_id,
        "status": BookingStatus.PENDING_PICKUP.value,
        "pickup_name": data.pickup.name,
        "pickup_phone": data.pickup.phone,
        "pickup_address_line_1": data.pickup.address_line_1,
        "pickup_address_line_2": data.pickup.address_line_2,
        "pickup_city": data.pickup.city,
        "pickup_state": data.pickup.state,
        "pickup_postal_code": data.pickup.postal_code,
        "pickup_country": data.pickup.country,
        "pickup_date": data.pickup.pickup_date.isoformat() if data.pickup.pickup_date else None,
        "pickup_time_slot": data.pickup.pickup_time_slot,
        "receiver_name": data.receiver.name,
        "receiver_phone": data.receiver.phone,
        "receiver_email": data.receiver.email,
        "receiver_address_line_1": data.receiver.address_line_1,
        "receiver_address_line_2": data.receiver.address_line_2,
        "receiver_city": data.receiver.city,
        "receiver_state": data.receiver.state,
        "receiver_postal_code": data.receiver.postal_code,
        "receiver_country": data.receiver.country,
        "parcel_category": data.parcel.category.value,
        "parcel_description": data.parcel.description,
        "length_cm": data.parcel.length_cm,
        "width_cm": data.parcel.width_cm,
        "height_cm": data.parcel.height_cm,
        "estimated_weight_kg": data.parcel.estimated_weight_kg,
        "estimated_price": calculate_pricing(
            weight_kg=data.parcel.estimated_weight_kg,
            length_cm=data.parcel.length_cm,
            width_cm=data.parcel.width_cm,
            height_cm=data.parcel.height_cm,
            category=data.parcel.category,
            pickup_state=data.pickup.state,
            receiver_state=data.receiver.state,
        ).total_price,
        "special_instructions": data.special_instructions,
    }


def to_booking_response(row: dict[str, Any]) -> BookingResponse:
    """Map database row into structured response model."""
    return BookingResponse(
        id=str(row["id"]),
        tracking_number=row["tracking_number"],
        customer_id=str(row["customer_id"]),
        status=BookingStatus(row["status"]),
        pickup=PickupDetails(
            name=row["pickup_name"],
            phone=row["pickup_phone"],
            address_line_1=row["pickup_address_line_1"],
            address_line_2=row.get("pickup_address_line_2"),
            city=row["pickup_city"],
            state=row["pickup_state"],
            postal_code=row["pickup_postal_code"],
            country=row.get("pickup_country") or "India",
            pickup_date=row.get("pickup_date"),
            pickup_time_slot=row.get("pickup_time_slot"),
        ),
        receiver=ReceiverDetails(
            name=row["receiver_name"],
            phone=row["receiver_phone"],
            email=row.get("receiver_email"),
            address_line_1=row["receiver_address_line_1"],
            address_line_2=row.get("receiver_address_line_2"),
            city=row["receiver_city"],
            state=row["receiver_state"],
            postal_code=row["receiver_postal_code"],
            country=row.get("receiver_country") or "India",
        ),
        parcel=ParcelDetails(
            category=ParcelCategory(row["parcel_category"]),
            description=row.get("parcel_description"),
            length_cm=float(row["length_cm"]),
            width_cm=float(row["width_cm"]),
            height_cm=float(row["height_cm"]),
            estimated_weight_kg=float(row["estimated_weight_kg"]),
        ),
        special_instructions=row.get("special_instructions"),
        assigned_driver_id=str(row["assigned_driver_id"]) if row.get("assigned_driver_id") else None,
        actual_weight_kg=float(row["actual_weight_kg"]) if row.get("actual_weight_kg") is not None else None,
        actual_length_cm=float(row["actual_length_cm"]) if row.get("actual_length_cm") is not None else None,
        actual_width_cm=float(row["actual_width_cm"]) if row.get("actual_width_cm") is not None else None,
        actual_height_cm=float(row["actual_height_cm"]) if row.get("actual_height_cm") is not None else None,
        packaging_status=row.get("packaging_status"),
        packaging_condition=row.get("packaging_condition"),
        parcel_condition=row.get("parcel_condition"),
        inspection_notes=row.get("inspection_notes"),
        pickup_accepted_at=row.get("pickup_accepted_at"),
        pickup_completed_at=row.get("pickup_completed_at"),
        pickup_completion_notes=row.get("pickup_completion_notes"),
        courier_partner_id=str(row["courier_partner_id"]) if row.get("courier_partner_id") else None,
        partner_consignment_number=row.get("partner_consignment_number"),
        handed_over_at=row.get("handed_over_at"),
        estimated_price=float(row["estimated_price"]) if row.get("estimated_price") is not None else None,
        final_price=float(row["final_price"]) if row.get("final_price") is not None else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
async def create_booking(
    data: BookingCreateRequest,
    user_id: str = Depends(current_user_id),
    token: str = Depends(bearer_token),
) -> BookingResponse:
    """Create a new courier booking for the authenticated customer."""
    tracking_number = generate_tracking_number()
    record = to_db_record(data, user_id, tracking_number)
    try:
        created_row = await SupabaseClient(get_settings()).create_booking(token, record)
        return to_booking_response(created_row)
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to create booking: {exc}")


@router.get("", response_model=BookingListResponse)
async def list_customer_bookings(
    status_filter: BookingStatus | None = Query(default=None, alias="status", description="Filter by booking status"),
    user_id: str = Depends(current_user_id),
    token: str = Depends(bearer_token),
) -> BookingListResponse:
    """List all courier bookings for the authenticated customer."""
    try:
        rows = await SupabaseClient(get_settings()).list_bookings(
            token, user_id, status_filter.value if status_filter else None
        )
        items = [to_booking_response(row) for row in rows]
        return BookingListResponse(items=items, total=len(items))
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch bookings: {exc}")


async def _build_tracking_response(
    client: SupabaseClient, token: str, row: dict[str, Any]
) -> BookingTrackingResponse:
    """Assemble tracking status history, inspection record, and itemized pricing breakdown."""
    booking_id = str(row["id"])
    history_rows = await client.list_booking_status_history(token, booking_id)
    inspection_rows = await client.list_parcel_inspections(token, booking_id)

    history = [BookingStatusHistoryItem(**item) for item in history_rows]
    if not history:
        history = [
            BookingStatusHistoryItem(
                previous_status=None,
                new_status=BookingStatus(row["status"]),
                changed_by=str(row["customer_id"]),
                actor_role="customer",
                created_at=row["created_at"],
            )
        ]

    inspection = ParcelInspectionRecordResponse(**inspection_rows[0]) if inspection_rows else None
    handover: PartnerHandoverResponse | None = None
    handover_history: list[PartnerHandoverResponse] = []
    if row.get("courier_partner_id") or row.get("handed_over_at"):
        handover_rows = await client.list_booking_handovers(token, booking_id)
        partner_cache: dict[str, dict[str, Any] | None] = {}
        for h_row in handover_rows:
            pid = str(h_row["partner_id"])
            if pid not in partner_cache:
                partner_cache[pid] = await client.get_courier_partner(token, pid)
            partner_row = partner_cache[pid]
            handover_history.append(
                PartnerHandoverResponse(
                    **h_row,
                    partner_code=partner_row.get("partner_code") if partner_row else None,
                    partner_name=partner_row.get("name") if partner_row else None,
                )
            )
        active = [h for h in handover_history if h.is_current]
        handover = active[-1] if active else (handover_history[-1] if handover_history else None)

    pricing_breakdown: dict[str, Any] | None = None
    if inspection is not None:
        pricing_breakdown = calculate_pricing(
            weight_kg=inspection.actual_weight_kg,
            length_cm=inspection.actual_length_cm,
            width_cm=inspection.actual_width_cm,
            height_cm=inspection.actual_height_cm,
            category=ParcelCategory(row["parcel_category"]),
            packaging_status=inspection.packaging_status.value,
            pickup_state=row.get("pickup_state") or "",
            receiver_state=row.get("receiver_state") or "",
        ).to_dict()

    return BookingTrackingResponse(
        id=booking_id,
        tracking_number=row["tracking_number"],
        status=BookingStatus(row["status"]),
        pickup_city=row["pickup_city"],
        pickup_state=row["pickup_state"],
        receiver_city=row["receiver_city"],
        receiver_state=row["receiver_state"],
        assigned_driver_id=str(row["assigned_driver_id"]) if row.get("assigned_driver_id") else None,
        pickup_accepted_at=row.get("pickup_accepted_at"),
        pickup_completed_at=row.get("pickup_completed_at"),
        courier_partner_id=str(row["courier_partner_id"]) if row.get("courier_partner_id") else None,
        partner_consignment_number=row.get("partner_consignment_number"),
        handed_over_at=row.get("handed_over_at"),
        estimated_price=float(row["estimated_price"]) if row.get("estimated_price") is not None else None,
        final_price=float(row["final_price"]) if row.get("final_price") is not None else None,
        history=history,
        inspection=inspection,
        handover=handover,
        handover_history=handover_history,
        pricing_breakdown=pricing_breakdown,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.get("/track/{tracking_number}", response_model=BookingTrackingResponse)
async def track_booking_by_number(
    tracking_number: str,
    user_id: str = Depends(current_user_id),
    token: str = Depends(bearer_token),
) -> BookingTrackingResponse:
    """Retrieve tracking status timeline and inspection details by tracking number for the booking owner."""
    cleaned = tracking_number.strip().upper()
    if len(cleaned) < 5 or len(cleaned) > 64:
        raise HTTPException(status_code=422, detail="Invalid tracking_number format")
    try:
        client = SupabaseClient(get_settings())
        row = await client.get_booking_by_tracking(token, cleaned, user_id)
        if not row:
            raise HTTPException(status_code=404, detail="Booking not found")
        return await _build_tracking_response(client, token, row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/{booking_id}", response_model=BookingResponse)
async def get_booking_by_id(
    booking_id: str,
    user_id: str = Depends(current_user_id),
    token: str = Depends(bearer_token),
) -> BookingResponse:
    """Retrieve details of a specific booking owned by the authenticated customer."""
    validate_uuid(booking_id, "booking_id")
    try:
        row = await SupabaseClient(get_settings()).get_booking(token, booking_id, user_id)
        if not row:
            raise HTTPException(status_code=404, detail="Booking not found")
        return to_booking_response(row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.patch("/{booking_id}", response_model=BookingResponse)
async def update_my_booking(
    booking_id: str,
    data: BookingUpdateRequest,
    user_id: str = Depends(current_user_id),
    token: str = Depends(bearer_token),
) -> BookingResponse:
    """Update permitted customer-editable booking details prior to pickup collection."""
    validate_uuid(booking_id, "booking_id")
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="At least one editable field must be provided")
    if "pickup_date" in updates and updates["pickup_date"] is not None:
        updates["pickup_date"] = updates["pickup_date"].isoformat()

    try:
        client = SupabaseClient(get_settings())
        existing = await client.get_booking(token, booking_id, user_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Booking not found")
        current_status = existing.get("status")
        if current_status not in (BookingStatus.PENDING_PICKUP.value, BookingStatus.PICKUP_ASSIGNED.value):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Cannot update booking details in status '{current_status}'. "
                    "Updates are only allowed before parcel pickup."
                ),
            )
        updated_row = await client.update_booking(token, booking_id, user_id, updates)
        if not updated_row:
            raise HTTPException(status_code=404, detail="Booking not found or no longer editable")
        return to_booking_response(updated_row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to update booking: {exc}")


@router.get("/{booking_id}/tracking", response_model=BookingTrackingResponse)
async def get_booking_tracking(
    booking_id: str,
    user_id: str = Depends(current_user_id),
    token: str = Depends(bearer_token),
) -> BookingTrackingResponse:
    """Retrieve status timeline and inspection details for a booking owned by the caller."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        row = await client.get_booking(token, booking_id, user_id)
        if not row:
            raise HTTPException(status_code=404, detail="Booking not found")
        return await _build_tracking_response(client, token, row)
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.get("/{booking_id}/inspections", response_model=list[ParcelInspectionRecordResponse])
async def get_booking_inspections_customer(
    booking_id: str,
    user_id: str = Depends(current_user_id),
    token: str = Depends(bearer_token),
) -> list[ParcelInspectionRecordResponse]:
    """Retrieve read-only parcel inspection audit records for a booking owned by the caller."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        row = await client.get_booking(token, booking_id, user_id)
        if not row:
            raise HTTPException(status_code=404, detail="Booking not found")
        rows = await client.list_parcel_inspections(token, booking_id)
        return [ParcelInspectionRecordResponse(**item) for item in rows]
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Database query failed: {exc}")


@router.post("/{booking_id}/cancel", response_model=BookingCancelResponse)
async def cancel_booking(
    booking_id: str,
    user_id: str = Depends(current_user_id),
    token: str = Depends(bearer_token),
) -> BookingCancelResponse:
    """Cancel a booking if it is still pending pickup using secure database RPC."""
    validate_uuid(booking_id, "booking_id")
    try:
        client = SupabaseClient(get_settings())
        row = await client.get_booking(token, booking_id, user_id)
        if not row:
            raise HTTPException(status_code=404, detail="Booking not found")

        current_status = row.get("status")
        if current_status != BookingStatus.PENDING_PICKUP.value:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot cancel booking with status '{current_status}'. Only '{BookingStatus.PENDING_PICKUP.value}' bookings can be cancelled.",
            )

        updated_row = await client.cancel_customer_booking(token, booking_id)
        return BookingCancelResponse(
            id=str(updated_row["id"]),
            tracking_number=updated_row["tracking_number"],
            status=BookingStatus.CANCELLED,
            message="Booking cancelled successfully",
        )
    except HTTPException:
        raise
    except SupabaseError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to cancel booking: {exc}")
