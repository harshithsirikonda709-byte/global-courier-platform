-- Migration 003: Pickup Assignment, Parcel Inspection, & Status Transitions
-- Hardened so caller identity uses trusted JWT claims (never current_user inside SECURITY DEFINER).
begin;

-- 1. Driver RLS Policy: Assigned pickup executives can view bookings assigned to them
drop policy if exists "Drivers view assigned bookings" on public.bookings;
create policy "Drivers view assigned bookings" on public.bookings
  for select to authenticated
  using (auth.uid() = assigned_driver_id);

-- Helper: Verify caller is service_role or authenticated admin via trusted JWT claims
create or replace function public.is_privileged_caller()
returns boolean
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_claims jsonb := coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb;
  v_active_role text := coalesce(nullif(current_setting('role', true), ''), 'none');
  v_jwt_role text := coalesce(
    nullif(current_setting('request.jwt.claim.role', true), ''),
    nullif(v_claims ->> 'role', ''),
    v_active_role
  );
  v_app_role text := coalesce(v_claims -> 'app_metadata' ->> 'role', '');
begin
  if v_jwt_role = 'service_role' and v_active_role <> 'authenticated' then
    return true;
  end if;

  if v_jwt_role = 'authenticated' and v_app_role = 'admin' then
    return true;
  end if;

  return false;
end;
$$;

revoke all on function public.is_privileged_caller() from public, anon;
grant execute on function public.is_privileged_caller() to authenticated, service_role;

-- 2. RPC: Admin assigns pickup executive to a booking
create or replace function public.assign_pickup_executive(
  p_booking_id uuid,
  p_driver_id uuid
)
returns public.bookings
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_booking public.bookings;
begin
  if not public.is_privileged_caller() then
    raise exception 'Forbidden: Administrator or service_role authorization required to assign pickup executives'
      using errcode = '42501';
  end if;

  update public.bookings
  set assigned_driver_id = p_driver_id,
      status = 'PICKUP_ASSIGNED',
      updated_at = now()
  where id = p_booking_id
    and status in ('PENDING_PICKUP', 'PICKUP_ASSIGNED')
  returning * into v_booking;

  if not found then
    raise exception 'Booking not found or cannot be assigned in its current status';
  end if;

  return v_booking;
end;
$$;

-- 3. RPC: Pickup executive records inspection details and marks parcel as PICKED_UP
create or replace function public.inspect_parcel_and_pickup(
  p_booking_id uuid,
  p_driver_id uuid,
  p_actual_weight numeric,
  p_actual_length numeric,
  p_actual_width numeric,
  p_actual_height numeric,
  p_packaging_status text,
  p_final_price numeric,
  p_special_instructions text default null
)
returns public.bookings
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_booking public.bookings;
  v_claims jsonb := coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb;
  v_app_role text := coalesce(v_claims -> 'app_metadata' ->> 'role', '');
  v_caller_uid uuid := auth.uid();
  v_is_privileged boolean := public.is_privileged_caller();
  v_is_driver boolean := (v_app_role in ('driver', 'pickup_executive') and v_caller_uid is not null);
begin
  if not v_is_privileged and not v_is_driver then
    raise exception 'Forbidden: Authorized pickup executive or administrator required'
      using errcode = '42501';
  end if;

  if not v_is_privileged and p_driver_id <> v_caller_uid then
    raise exception 'Forbidden: Cannot inspect parcel on behalf of another executive'
      using errcode = '42501';
  end if;

  -- Validate packaging status
  if p_packaging_status not in ('ORIGINAL', 'REPACKAGED', 'CUSTOM_CRATING', 'DAMAGED') then
    raise exception 'Invalid packaging status: %', p_packaging_status;
  end if;

  -- Validate measurements and price
  if p_actual_weight <= 0 or p_actual_length <= 0 or p_actual_width <= 0 or p_actual_height <= 0 then
    raise exception 'Actual weight and dimensions must be greater than zero';
  end if;

  if p_final_price < 0 then
    raise exception 'Final price cannot be negative';
  end if;

  select * into v_booking from public.bookings where id = p_booking_id for update;
  if not found then
    raise exception 'Booking not found';
  end if;

  if not v_is_privileged and (v_booking.assigned_driver_id is null or v_booking.assigned_driver_id <> v_caller_uid) then
    raise exception 'Forbidden: Booking is not assigned to caller'
      using errcode = '42501';
  end if;

  if v_is_privileged and v_booking.assigned_driver_id is distinct from p_driver_id then
    raise exception 'Booking is not assigned to driver %', p_driver_id;
  end if;

  if v_booking.status <> 'PICKUP_ASSIGNED' then
    raise exception 'Booking must be in PICKUP_ASSIGNED status to inspect (current: %)', v_booking.status;
  end if;

  update public.bookings
  set actual_weight_kg = p_actual_weight,
      actual_length_cm = p_actual_length,
      actual_width_cm = p_actual_width,
      actual_height_cm = p_actual_height,
      packaging_status = p_packaging_status,
      final_price = p_final_price,
      special_instructions = coalesce(p_special_instructions, special_instructions),
      status = 'PICKED_UP',
      updated_at = now()
  where id = p_booking_id
    and status = 'PICKUP_ASSIGNED'
  returning * into v_booking;

  if not found then
    raise exception 'Concurrent update detected: Booking is no longer in PICKUP_ASSIGNED status';
  end if;

  return v_booking;
end;
$$;

-- 4. RPC: Driver or Admin updates booking workflow status
create or replace function public.update_booking_workflow_status(
  p_booking_id uuid,
  p_driver_id uuid,
  p_new_status text
)
returns public.bookings
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_booking public.bookings;
  v_current_status text;
  v_claims jsonb := coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb;
  v_app_role text := coalesce(v_claims -> 'app_metadata' ->> 'role', '');
  v_caller_uid uuid := auth.uid();
  v_is_privileged boolean := public.is_privileged_caller();
  v_is_driver boolean := (v_app_role in ('driver', 'pickup_executive') and v_caller_uid is not null);
begin
  if not v_is_privileged and not v_is_driver then
    raise exception 'Forbidden: Authorized pickup executive or administrator required'
      using errcode = '42501';
  end if;

  if not v_is_privileged and p_driver_id <> v_caller_uid then
    raise exception 'Forbidden: Cannot update booking status on behalf of another executive'
      using errcode = '42501';
  end if;

  select * into v_booking from public.bookings where id = p_booking_id for update;
  if not found then
    raise exception 'Booking not found';
  end if;

  if not v_is_privileged and (v_booking.assigned_driver_id is null or v_booking.assigned_driver_id <> v_caller_uid) then
    raise exception 'Forbidden: Booking is not assigned to caller'
      using errcode = '42501';
  end if;

  if v_is_privileged and v_booking.assigned_driver_id is distinct from p_driver_id then
    raise exception 'Booking is not assigned to driver %', p_driver_id;
  end if;

  v_current_status := v_booking.status;

  -- Validate target status & workflow state transitions
  if p_new_status not in ('PENDING_PICKUP', 'PICKUP_ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED') then
    raise exception 'Invalid target booking status: %', p_new_status;
  end if;

  if p_new_status = 'CANCELLED' and not v_is_privileged then
    raise exception 'Forbidden: Only administrators can cancel post-pickup shipments'
      using errcode = '42501';
  end if;

  if v_current_status = 'PICKED_UP' and p_new_status not in ('IN_TRANSIT', 'CANCELLED') then
    raise exception 'Cannot transition from PICKED_UP to %', p_new_status;
  elsif v_current_status = 'IN_TRANSIT' and p_new_status not in ('OUT_FOR_DELIVERY', 'CANCELLED') then
    raise exception 'Cannot transition from IN_TRANSIT to %', p_new_status;
  elsif v_current_status = 'OUT_FOR_DELIVERY' and p_new_status not in ('DELIVERED', 'CANCELLED') then
    raise exception 'Cannot transition from OUT_FOR_DELIVERY to %', p_new_status;
  elsif v_current_status = 'PICKUP_ASSIGNED' and not (v_is_privileged and p_new_status = 'CANCELLED') then
    raise exception 'Cannot transition from PICKUP_ASSIGNED to % via workflow updater', p_new_status;
  elsif v_current_status in ('PENDING_PICKUP', 'DELIVERED', 'CANCELLED') then
    raise exception 'Cannot transition booking from status % via workflow updater', v_current_status;
  end if;

  update public.bookings
  set status = p_new_status,
      updated_at = now()
  where id = p_booking_id
    and status = v_current_status
  returning * into v_booking;

  if not found then
    raise exception 'Concurrent update detected: Booking status changed from %', v_current_status;
  end if;

  return v_booking;
end;
$$;

-- Revoke PUBLIC & anon defaults, grant execute only to authenticated (verified internally) & service_role
revoke all on function public.assign_pickup_executive(uuid, uuid) from public, anon;
revoke all on function public.inspect_parcel_and_pickup(uuid, uuid, numeric, numeric, numeric, numeric, text, numeric, text) from public, anon;
revoke all on function public.update_booking_workflow_status(uuid, uuid, text) from public, anon;

grant execute on function public.assign_pickup_executive(uuid, uuid) to authenticated, service_role;
grant execute on function public.inspect_parcel_and_pickup(uuid, uuid, numeric, numeric, numeric, numeric, text, numeric, text) to authenticated, service_role;
grant execute on function public.update_booking_workflow_status(uuid, uuid, text) to authenticated, service_role;

commit;
