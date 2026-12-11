from datetime import date, datetime
from enum import Enum
from typing import Any
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.validators import OptionalPhoneNumber, PhoneNumber


class BookingStatus(str, Enum):
    PENDING_PICKUP = "PENDING_PICKUP"
    PICKUP_ASSIGNED = "PICKUP_ASSIGNED"
    PICKED_UP = "PICKED_UP"
    IN_TRANSIT = "IN_TRANSIT"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class ParcelCategory(str, Enum):
    DOCUMENT = "document"
    ELECTRONICS = "electronics"
    CLOTHING = "clothing"
    FRAGILE = "fragile"
    PERISHABLE = "perishable"
    GENERAL = "general"


class PickupDetails(BaseModel):
    name: str = Field(min_length=2, max_length=120, description="Contact name at pickup location")
    phone: PhoneNumber = Field(description="Contact phone at pickup location (7-15 digits, no letters)")
    address_line_1: str = Field(min_length=3, max_length=200, description="Pickup street address line 1")
    address_line_2: str | None = Field(default=None, max_length=200, description="Pickup address line 2 (apartment/suite)")
    city: str = Field(min_length=2, max_length=100, description="Pickup city")
    state: str = Field(min_length=2, max_length=100, description="Pickup state or province")
    postal_code: str = Field(min_length=3, max_length=20, description="Pickup postal or PIN code")
    country: str = Field(default="India", max_length=100, description="Pickup country")
    pickup_date: date | None = Field(default=None, description="Requested pickup date")
    pickup_time_slot: str | None = Field(default=None, description="Preferred time slot (e.g. 09:00 - 12:00)")


class ReceiverDetails(BaseModel):
    name: str = Field(min_length=2, max_length=120, description="Recipient full name")
    phone: PhoneNumber = Field(description="Recipient phone number (7-15 digits, no letters)")
    email: EmailStr | None = Field(default=None, description="Recipient email for delivery notifications")
    address_line_1: str = Field(min_length=3, max_length=200, description="Delivery street address line 1")
    address_line_2: str | None = Field(default=None, max_length=200, description="Delivery address line 2")
    city: str = Field(min_length=2, max_length=100, description="Delivery city")
    state: str = Field(min_length=2, max_length=100, description="Delivery state or province")
    postal_code: str = Field(min_length=3, max_length=20, description="Delivery postal or PIN code")
    country: str = Field(default="India", max_length=100, description="Delivery country")


class ParcelDetails(BaseModel):
    category: ParcelCategory = Field(description="Category of the parcel")
    description: str | None = Field(default=None, max_length=500, description="Brief description of parcel contents")
    length_cm: float = Field(gt=0, le=500, description="Package length in centimeters")
    width_cm: float = Field(gt=0, le=500, description="Package width in centimeters")
    height_cm: float = Field(gt=0, le=500, description="Package height in centimeters")
    estimated_weight_kg: float = Field(gt=0, le=1000, description="Estimated parcel weight in kilograms")


class BookingCreateRequest(BaseModel):
    pickup: PickupDetails
    receiver: ReceiverDetails
    parcel: ParcelDetails
    special_instructions: str | None = Field(default=None, max_length=1000, description="Special handling or delivery notes")


class BookingUpdateRequest(BaseModel):
    """Permitted editable fields for customer-owned bookings prior to parcel collection."""

    pickup_name: str | None = Field(default=None, min_length=2, max_length=120)
    pickup_phone: OptionalPhoneNumber = Field(default=None, description="Updated pickup phone (7-15 digits, no letters)")
    pickup_address_line_1: str | None = Field(default=None, min_length=3, max_length=200)
    pickup_address_line_2: str | None = Field(default=None, max_length=200)
    pickup_city: str | None = Field(default=None, min_length=2, max_length=100)
    pickup_state: str | None = Field(default=None, min_length=2, max_length=100)
    pickup_postal_code: str | None = Field(default=None, min_length=3, max_length=20)
    pickup_country: str | None = Field(default=None, max_length=100)
    pickup_date: date | None = Field(default=None)
    pickup_time_slot: str | None = Field(default=None, max_length=100)
    receiver_name: str | None = Field(default=None, min_length=2, max_length=120)
    receiver_phone: OptionalPhoneNumber = Field(default=None, description="Updated receiver phone (7-15 digits, no letters)")
    receiver_email: EmailStr | None = Field(default=None)
    receiver_address_line_1: str | None = Field(default=None, min_length=3, max_length=200)
    receiver_address_line_2: str | None = Field(default=None, max_length=200)
    receiver_city: str | None = Field(default=None, min_length=2, max_length=100)
    receiver_state: str | None = Field(default=None, min_length=2, max_length=100)
    receiver_postal_code: str | None = Field(default=None, min_length=3, max_length=20)
    receiver_country: str | None = Field(default=None, max_length=100)
    parcel_description: str | None = Field(default=None, max_length=500)
    special_instructions: str | None = Field(default=None, max_length=1000)


class BookingResponse(BaseModel):
    id: str
    tracking_number: str
    customer_id: str
    status: BookingStatus
    pickup: PickupDetails
    receiver: ReceiverDetails
    parcel: ParcelDetails
    special_instructions: str | None = None

    # Day 4 / Day 5 / Phase 5-6 fields
    assigned_driver_id: str | None = None
    actual_weight_kg: float | None = None
    actual_length_cm: float | None = None
    actual_width_cm: float | None = None
    actual_height_cm: float | None = None
    packaging_status: str | None = None
    packaging_condition: str | None = None
    parcel_condition: str | None = None
    inspection_notes: str | None = None
    pickup_accepted_at: datetime | None = None
    pickup_completed_at: datetime | None = None
    pickup_completion_notes: str | None = None
    courier_partner_id: str | None = None
    partner_consignment_number: str | None = None
    handed_over_at: datetime | None = None
    estimated_price: float | None = None
    final_price: float | None = None

    created_at: datetime
    updated_at: datetime


class BookingListResponse(BaseModel):
    items: list[BookingResponse]
    total: int


class BookingCancelResponse(BaseModel):
    id: str
    tracking_number: str
    status: BookingStatus = BookingStatus.CANCELLED
    message: str = "Booking cancelled successfully"


class PackagingStatus(str, Enum):
    ORIGINAL = "ORIGINAL"
    REPACKAGED = "REPACKAGED"
    CUSTOM_CRATING = "CUSTOM_CRATING"
    DAMAGED = "DAMAGED"


class PackagingCondition(str, Enum):
    INTACT = "INTACT"
    MINOR_WEAR = "MINOR_WEAR"
    DAMAGED = "DAMAGED"
    UNSAFE = "UNSAFE"


class ParcelCondition(str, Enum):
    GOOD = "GOOD"
    MINOR_DAMAGE = "MINOR_DAMAGE"
    DAMAGED = "DAMAGED"
    TAMPERED = "TAMPERED"


class VehicleType(str, Enum):
    BIKE = "BIKE"
    SCOOTER = "SCOOTER"
    VAN = "VAN"
    TRUCK = "TRUCK"


class PickupExecutiveCreateRequest(BaseModel):
    user_id: str = Field(min_length=36, max_length=36, description="Supabase Auth user UUID")
    employee_code: str = Field(min_length=3, max_length=32, description="Unique executive employee code")
    full_name: str = Field(min_length=2, max_length=120)
    phone: PhoneNumber = Field(description="Executive phone number (7-15 digits, no letters)")
    vehicle_type: VehicleType = VehicleType.BIKE
    vehicle_number: str | None = Field(default=None, max_length=32)
    service_city: str = Field(min_length=2, max_length=100)
    service_state: str = Field(min_length=2, max_length=100)


class PickupExecutiveUpdateRequest(BaseModel):
    phone: PhoneNumber = Field(description="Executive phone number (7-15 digits, no letters)")
    vehicle_type: VehicleType = VehicleType.BIKE
    vehicle_number: str | None = Field(default=None, max_length=32)


class PickupExecutiveResponse(BaseModel):
    user_id: str
    employee_code: str
    full_name: str
    phone: str
    vehicle_type: VehicleType
    vehicle_number: str | None = None
    service_city: str
    service_state: str
    is_active: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PickupExecutiveListResponse(BaseModel):
    items: list[PickupExecutiveResponse]
    total: int


class PickupExecutiveStatusUpdateRequest(BaseModel):
    is_active: bool = Field(description="Whether the pickup executive account is active for assignments")


class PickupAssignRequest(BaseModel):
    driver_id: str = Field(min_length=36, max_length=36, description="UUID of the assigned pickup executive")


class PickupAssignResponse(BaseModel):
    id: str
    tracking_number: str
    status: BookingStatus
    assigned_driver_id: str
    message: str = "Pickup executive assigned successfully"


class PickupAcceptResponse(BaseModel):
    id: str
    tracking_number: str
    status: BookingStatus
    assigned_driver_id: str
    pickup_accepted_at: datetime | None = None
    message: str = "Pickup assignment accepted successfully"


class ParcelInspectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actual_weight_kg: float = Field(gt=0, le=1000, description="Inspected dead weight in kilograms")
    actual_length_cm: float = Field(gt=0, le=500, description="Inspected length in centimeters")
    actual_width_cm: float = Field(gt=0, le=500, description="Inspected width in centimeters")
    actual_height_cm: float = Field(gt=0, le=500, description="Inspected height in centimeters")
    packaging_status: PackagingStatus = Field(description="Packaging status determined during inspection")
    packaging_condition: PackagingCondition = Field(default=PackagingCondition.INTACT, description="Physical packaging condition")
    parcel_condition: ParcelCondition = Field(default=ParcelCondition.GOOD, description="Physical parcel content condition")
    inspection_notes: str | None = Field(default=None, max_length=1000, description="Detailed inspection observations")
    pickup_completion_notes: str | None = Field(default=None, max_length=1000, description="Pickup completion summary or handover note")
    special_instructions: str | None = Field(default=None, max_length=1000, description="Updated handling instructions")


class ParcelInspectResponse(BaseModel):
    id: str
    tracking_number: str
    status: BookingStatus
    actual_weight_kg: float
    actual_length_cm: float
    actual_width_cm: float
    actual_height_cm: float
    packaging_status: str
    packaging_condition: str
    parcel_condition: str = ParcelCondition.GOOD.value
    inspection_notes: str | None = None
    pickup_completed_at: datetime | None = None
    pickup_completion_notes: str | None = None
    final_price: float
    pricing_breakdown: dict[str, Any] | None = None
    message: str = "Parcel inspection completed and final price computed successfully"


class ParcelInspectionRecordResponse(BaseModel):
    id: str
    booking_id: str
    inspector_id: str
    actual_weight_kg: float
    actual_length_cm: float
    actual_width_cm: float
    actual_height_cm: float
    parcel_condition: ParcelCondition = ParcelCondition.GOOD
    packaging_condition: PackagingCondition
    packaging_status: PackagingStatus
    inspection_notes: str | None = None
    calculated_final_price: float
    inspected_at: datetime


class BookingStatusHistoryItem(BaseModel):
    id: str | None = None
    previous_status: BookingStatus | None = None
    new_status: BookingStatus
    changed_by: str | None = None
    actor_role: str = "system"
    notes: str | None = None
    created_at: datetime


class CourierPartnerCreateRequest(BaseModel):
    partner_code: str = Field(min_length=2, max_length=32, description="Unique partner code (e.g. DHL-INT)")
    name: str = Field(min_length=2, max_length=120, description="Authorized courier partner name")
    contact_name: str | None = Field(default=None, max_length=120)
    contact_phone: OptionalPhoneNumber = Field(default=None, description="Optional contact phone (7-15 digits)")
    contact_email: EmailStr | None = Field(default=None)
    service_regions: list[str] = Field(default_factory=list, description="Supported cities/countries/corridors")
    is_active: bool = True


class CourierPartnerStatusUpdateRequest(BaseModel):
    is_active: bool


class CourierPartnerResponse(BaseModel):
    id: str
    partner_code: str
    name: str
    contact_name: str | None = None
    contact_phone: str | None = None
    contact_email: str | None = None
    service_regions: list[str] = Field(default_factory=list)
    is_active: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CourierPartnerListResponse(BaseModel):
    items: list[CourierPartnerResponse]
    total: int


class PartnerHandoverRequest(BaseModel):
    partner_id: str = Field(min_length=36, max_length=36, description="UUID of an active courier partner")
    consignment_number: str = Field(min_length=3, max_length=64, description="Partner airway bill / consignment number")
    handed_over_at: datetime | None = Field(default=None, description="UTC timestamp of physical parcel handover")
    receipt_reference: str | None = Field(default=None, max_length=120, description="Partner handover receipt or manifest ID")
    handover_notes: str | None = Field(default=None, max_length=1000)
    transition_to_in_transit: bool = Field(
        default=True,
        description="Transition PICKED_UP booking to IN_TRANSIT upon partner handover",
    )
    allow_rehandover: bool = Field(
        default=False,
        description="Set true only to supersede an existing handover while preserving prior audit history",
    )


class PartnerHandoverResponse(BaseModel):
    id: str
    booking_id: str
    partner_id: str
    partner_code: str | None = None
    partner_name: str | None = None
    consignment_number: str
    handed_over_at: datetime
    handed_over_by: str | None = None
    receipt_reference: str | None = None
    handover_notes: str | None = None
    is_current: bool = True
    superseded_at: datetime | None = None
    tracking_mode: str = "INTERMEDIARY_HANDOVER"
    created_at: datetime | None = None
    updated_at: datetime | None = None


class BookingTrackingResponse(BaseModel):
    id: str
    tracking_number: str
    status: BookingStatus
    pickup_city: str
    pickup_state: str
    receiver_city: str
    receiver_state: str
    assigned_driver_id: str | None = None
    pickup_accepted_at: datetime | None = None
    pickup_completed_at: datetime | None = None
    courier_partner_id: str | None = None
    partner_consignment_number: str | None = None
    handed_over_at: datetime | None = None
    estimated_price: float | None = None
    final_price: float | None = None
    history: list[BookingStatusHistoryItem] = Field(default_factory=list)
    inspection: ParcelInspectionRecordResponse | None = None
    handover: PartnerHandoverResponse | None = None
    handover_history: list[PartnerHandoverResponse] = Field(default_factory=list)
    pricing_breakdown: dict[str, Any] | None = None
    tracking_source_note: str = (
        "Tracking reflects internal courier workflow states and recorded authorized partner handover details."
    )
    created_at: datetime
    updated_at: datetime


class BookingStatusUpdateRequest(BaseModel):
    status: BookingStatus = Field(description="Target booking status")
    notes: str | None = Field(default=None, max_length=500, description="Status update or delivery notes")


class BookingStatusUpdateResponse(BaseModel):
    id: str
    tracking_number: str
    status: BookingStatus
    updated_at: datetime
    message: str = "Booking status updated successfully"


class AdminInspectionListResponse(BaseModel):
    items: list[ParcelInspectionRecordResponse]
    total: int


class AdminStatsResponse(BaseModel):
    total_customers: int
    total_bookings: int
    bookings_by_status: dict[str, int]
    active_executives: int
    total_executives: int
    active_partners: int
    total_partners: int
    inspected_bookings: int
    handed_over_bookings: int
    total_estimated_revenue: float
    total_final_revenue: float
    delivered_revenue: float
