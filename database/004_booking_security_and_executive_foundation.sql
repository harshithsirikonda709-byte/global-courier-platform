-- Migration 004: Booking Security Hardening, Pickup Executive Profiles & Parcel Inspection Records
-- Day 5: Idempotent migration safe for both fresh databases and existing Supabase instances
begin;

-- =========================================================================
-- 1. Re-enforce Booking Security Hardening (Task 1)
-- =========================================================================
alter table public.bookings
  add column if not exists packaging_condition text check (
    packaging_condition is null or packaging_condition in ('INTACT', 'MINOR_WEAR', 'DAMAGED', 'UNSAFE')
  ),
  add column if not exists inspection_notes text;

-- Ensure customer INSERT cannot inject admin/driver/pricing fields
drop policy if exists "Customers create their own bookings" on public.bookings;
create policy "Customers create their own bookings" on public.bookings
  for insert to authenticated
  with check (
    auth.uid() = customer_id
    and status = 'PENDING_PICKUP'
    and assigned_driver_id is null
    and actual_weight_kg is null
    and actual_length_cm is null
    and actual_width_cm is null
    and actual_height_cm is null
    and packaging_status is null
    and packaging_condition is null
    and inspection_notes is null
    and final_price is null
  );

-- Ensure customer UPDATE only applies to own editable bookings
drop policy if exists "Customers update their own bookings" on public.bookings;
create policy "Customers update their own bookings" on public.bookings
  for update to authenticated
  using (auth.uid() = customer_id and status in ('PENDING_PICKUP', 'PICKUP_ASSIGNED'))
  with check (auth.uid() = customer_id and status in ('PENDING_PICKUP', 'PICKUP_ASSIGNED'));

-- Re-apply strict column-level grants on public.bookings
revoke all on public.bookings from public, anon, authenticated;
grant select, insert on public.bookings to authenticated;
grant update (
  pickup_name,
  pickup_phone,
  pickup_address_line_1,
  pickup_address_line_2,
  pickup_city,
  pickup_state,
  pickup_postal_code,
  pickup_country,
  pickup_date,
  pickup_time_slot,
  receiver_name,
  receiver_phone,
  receiver_email,
  receiver_address_line_1,
  receiver_address_line_2,
  receiver_city,
  receiver_state,
  receiver_postal_code,
  receiver_country,
  parcel_description,
  special_instructions
) on public.bookings to authenticated;
grant all on public.bookings to service_role;

-- =========================================================================
-- 2. Pickup Executive Profiles Table (Task 3)
-- =========================================================================
create table if not exists public.pickup_executives (
  user_id uuid primary key references auth.users(id) on delete cascade,
  employee_code text not null unique,
  full_name text not null,
  phone text not null,
  vehicle_type text not null default 'BIKE' check (vehicle_type in ('BIKE', 'SCOOTER', 'VAN', 'TRUCK')),
  vehicle_number text,
  service_city text not null,
  service_state text not null,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_pickup_executives_city_active
  on public.pickup_executives(service_city, is_active);

alter table public.pickup_executives enable row level security;

drop trigger if exists set_pickup_executive_updated_at on public.pickup_executives;
create trigger set_pickup_executive_updated_at
  before update on public.pickup_executives
  for each row
  execute function public.handle_booking_updated_at();

-- RLS Policies for pickup_executives
drop policy if exists "Pickup executives read own profile" on public.pickup_executives;
drop policy if exists "Admins view all pickup executives" on public.pickup_executives;
drop policy if exists "Pickup executives update own contact and vehicle" on public.pickup_executives;
drop policy if exists "Admins manage pickup executives" on public.pickup_executives;

create policy "Pickup executives read own profile" on public.pickup_executives
  for select to authenticated
  using (auth.uid() = user_id);

create policy "Admins view all pickup executives" on public.pickup_executives
  for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

create policy "Pickup executives update own contact and vehicle" on public.pickup_executives
  for update to authenticated
  using (auth.uid() = user_id and is_active = true)
  with check (auth.uid() = user_id and is_active = true);

create policy "Admins manage pickup executives" on public.pickup_executives
  for all to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin')
  with check (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

revoke all on public.pickup_executives from public, anon, authenticated;
grant select on public.pickup_executives to authenticated;
grant update (phone, vehicle_type, vehicle_number) on public.pickup_executives to authenticated;
grant all on public.pickup_executives to service_role;

-- =========================================================================
-- 3. Parcel Inspection Records Table (Task 3 & Task 4)
-- =========================================================================
create table if not exists public.parcel_inspections (
  id uuid primary key default gen_random_uuid(),
  booking_id uuid not null references public.bookings(id) on delete cascade,
  inspector_id uuid not null references auth.users(id) on delete restrict,
  actual_weight_kg numeric(8, 2) not null check (actual_weight_kg > 0),
  actual_length_cm numeric(8, 2) not null check (actual_length_cm > 0),
  actual_width_cm numeric(8, 2) not null check (actual_width_cm > 0),
  actual_height_cm numeric(8, 2) not null check (actual_height_cm > 0),
  packaging_condition text not null check (packaging_condition in ('INTACT', 'MINOR_WEAR', 'DAMAGED', 'UNSAFE')),
  packaging_status text not null check (packaging_status in ('ORIGINAL', 'REPACKAGED', 'CUSTOM_CRATING', 'DAMAGED')),
  inspection_notes text,
  calculated_final_price numeric(10, 2) not null check (calculated_final_price >= 0),
  inspected_at timestamptz not null default now(),
  created_at timestamptz not null default now()
);

create unique index if not exists uq_parcel_inspections_booking_id on public.parcel_inspections(booking_id);
create index if not exists idx_parcel_inspections_inspector_id on public.parcel_inspections(inspector_id);

alter table public.parcel_inspections enable row level security;

drop policy if exists "Customers read inspections of own bookings" on public.parcel_inspections;
drop policy if exists "Executives read inspections of assigned bookings" on public.parcel_inspections;
drop policy if exists "Admins read all parcel inspections" on public.parcel_inspections;

create policy "Customers read inspections of own bookings" on public.parcel_inspections
  for select to authenticated
  using (
    exists (
      select 1 from public.bookings b
      where b.id = booking_id and b.customer_id = auth.uid()
    )
  );

create policy "Executives read inspections of assigned bookings" on public.parcel_inspections
  for select to authenticated
  using (
    exists (
      select 1 from public.pickup_executives pe
      where pe.user_id = auth.uid() and pe.is_active = true
    )
    and (
      inspector_id = auth.uid()
      or exists (
        select 1 from public.bookings b
        where b.id = booking_id and b.assigned_driver_id = auth.uid()
      )
    )
  );

create policy "Admins read all parcel inspections" on public.parcel_inspections
  for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

-- Customers cannot insert/update/delete inspection records directly
revoke all on public.parcel_inspections from public, anon, authenticated;
grant select on public.parcel_inspections to authenticated;
grant all on public.parcel_inspections to service_role;

-- =========================================================================
-- 4. Hardened Authorization & Executive / Inspection RPCs
-- =========================================================================
-- Helper: Identify trusted admin or service_role caller using JWT claims (never current_user)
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

-- Parameterless executive check uses auth.uid() directly (prevents UUID probing
-- and strictly blocks deactivated executives even with stale JWT claims).
create or replace function public.is_authorized_executive()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select auth.uid() is not null
    and exists (
      select 1 from public.pickup_executives
      where user_id = auth.uid() and is_active = true
    );
$$;

revoke all on function public.is_authorized_executive() from public, anon;
grant execute on function public.is_authorized_executive() to authenticated, service_role;

-- Restrict booking select policy for drivers so only active executives view assigned rows
drop policy if exists "Drivers view assigned bookings" on public.bookings;
create policy "Drivers view assigned bookings" on public.bookings
  for select to authenticated
  using (auth.uid() = assigned_driver_id and public.is_authorized_executive());

drop policy if exists "Admins view all bookings" on public.bookings;
create policy "Admins view all bookings" on public.bookings
  for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

drop function if exists public.is_authorized_executive(uuid);

-- RPC: Admin registers or reactivates a pickup executive profile
create or replace function public.register_pickup_executive(
  p_user_id uuid,
  p_employee_code text,
  p_full_name text,
  p_phone text,
  p_vehicle_type text default 'BIKE',
  p_vehicle_number text default null,
  p_service_city text default '',
  p_service_state text default ''
)
returns public.pickup_executives
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_exec public.pickup_executives;
begin
  if not public.is_privileged_caller() then
    raise exception 'Forbidden: Administrator or service_role authorization required to register pickup executives'
      using errcode = '42501';
  end if;

  if p_vehicle_type not in ('BIKE', 'SCOOTER', 'VAN', 'TRUCK') then
    raise exception 'Invalid vehicle type: %', p_vehicle_type;
  end if;

  insert into public.pickup_executives (
    user_id, employee_code, full_name, phone, vehicle_type, vehicle_number, service_city, service_state, is_active
  ) values (
    p_user_id, p_employee_code, p_full_name, p_phone, p_vehicle_type, p_vehicle_number, p_service_city, p_service_state, true
  )
  on conflict (user_id) do update
  set employee_code = excluded.employee_code,
      full_name = excluded.full_name,
      phone = excluded.phone,
      vehicle_type = excluded.vehicle_type,
      vehicle_number = excluded.vehicle_number,
      service_city = excluded.service_city,
      service_state = excluded.service_state,
      is_active = true,
      updated_at = now()
  returning * into v_exec;

  return v_exec;
end;
$$;

-- Hardened assign_pickup_executive: verifies caller via trusted JWT claims, locks row FOR UPDATE, and verifies executive is active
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

  if not exists (
    select 1 from public.pickup_executives
    where user_id = p_driver_id and is_active = true
  ) then
    raise exception 'Target user is not an active pickup executive';
  end if;

  select * into v_booking
  from public.bookings
  where id = p_booking_id
  for update;

  if not found then
    raise exception 'Booking not found';
  end if;

  if v_booking.status not in ('PENDING_PICKUP', 'PICKUP_ASSIGNED') then
    raise exception 'Booking cannot be assigned in status %', v_booking.status;
  end if;

  update public.bookings
  set assigned_driver_id = p_driver_id,
      status = 'PICKUP_ASSIGNED',
      updated_at = now()
  where id = p_booking_id
    and status = v_booking.status
  returning * into v_booking;

  if not found then
    raise exception 'Concurrent update detected: Booking status changed during assignment';
  end if;

  return v_booking;
end;
$$;

-- Hardened inspect_parcel_and_pickup: verifies JWT caller, active executive ownership, and assignment independently
create or replace function public.inspect_parcel_and_pickup(
  p_booking_id uuid,
  p_driver_id uuid,
  p_actual_weight numeric,
  p_actual_length numeric,
  p_actual_width numeric,
  p_actual_height numeric,
  p_packaging_status text,
  p_final_price numeric,
  p_special_instructions text default null,
  p_packaging_condition text default 'INTACT',
  p_inspection_notes text default null
)
returns public.bookings
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_booking public.bookings;
  v_caller_uid uuid := auth.uid();
  v_is_privileged boolean := public.is_privileged_caller();
  v_is_driver boolean := public.is_authorized_executive();
begin
  if not v_is_privileged and not v_is_driver then
    raise exception 'Forbidden: Authorized pickup executive or administrator required'
      using errcode = '42501';
  end if;

  if not v_is_privileged and (v_caller_uid is null or p_driver_id <> v_caller_uid) then
    raise exception 'Forbidden: Cannot inspect parcel on behalf of another executive'
      using errcode = '42501';
  end if;

  if p_packaging_status not in ('ORIGINAL', 'REPACKAGED', 'CUSTOM_CRATING', 'DAMAGED') then
    raise exception 'Invalid packaging status: %', p_packaging_status;
  end if;

  if p_packaging_condition not in ('INTACT', 'MINOR_WEAR', 'DAMAGED', 'UNSAFE') then
    raise exception 'Invalid packaging condition: %', p_packaging_condition;
  end if;

  if p_actual_weight <= 0 or p_actual_length <= 0 or p_actual_width <= 0 or p_actual_height <= 0 then
    raise exception 'Actual weight and dimensions must be greater than zero';
  end if;

  if p_final_price < 0 then
    raise exception 'Final price cannot be negative';
  end if;

  -- Lock booking row FOR UPDATE to prevent concurrent inspection races under READ COMMITTED
  select * into v_booking
  from public.bookings
  where id = p_booking_id
  for update;
  if not found then
    raise exception 'Booking not found';
  end if;

  if v_booking.assigned_driver_id is null then
    raise exception 'Forbidden: Booking has no assigned pickup executive'
      using errcode = '42501';
  end if;

  if not v_is_privileged and v_booking.assigned_driver_id <> v_caller_uid then
    raise exception 'Forbidden: Booking is not assigned to caller'
      using errcode = '42501';
  end if;

  if v_is_privileged and v_booking.assigned_driver_id <> p_driver_id then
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
      packaging_condition = p_packaging_condition,
      inspection_notes = p_inspection_notes,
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

  insert into public.parcel_inspections (
    booking_id,
    inspector_id,
    actual_weight_kg,
    actual_length_cm,
    actual_width_cm,
    actual_height_cm,
    packaging_condition,
    packaging_status,
    inspection_notes,
    calculated_final_price
  ) values (
    v_booking.id,
    coalesce(v_caller_uid, v_booking.assigned_driver_id),
    p_actual_weight,
    p_actual_length,
    p_actual_width,
    p_actual_height,
    p_packaging_condition,
    p_packaging_status,
    p_inspection_notes,
    p_final_price
  );

  return v_booking;
end;
$$;

-- Drop old 9-arg signature of inspect_parcel_and_pickup so PostgREST has no overloaded ambiguity
drop function if exists public.inspect_parcel_and_pickup(uuid, uuid, numeric, numeric, numeric, numeric, text, numeric, text);

-- Hardened update_booking_workflow_status: verifies JWT caller, executive ownership, and strict transitions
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
  v_caller_uid uuid := auth.uid();
  v_is_privileged boolean := public.is_privileged_caller();
  v_is_driver boolean := public.is_authorized_executive();
begin
  if not v_is_privileged and not v_is_driver then
    raise exception 'Forbidden: Authorized pickup executive or administrator required'
      using errcode = '42501';
  end if;

  if not v_is_privileged and (v_caller_uid is null or p_driver_id <> v_caller_uid) then
    raise exception 'Forbidden: Cannot update booking status on behalf of another executive'
      using errcode = '42501';
  end if;

  if p_new_status not in ('PENDING_PICKUP', 'PICKUP_ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED') then
    raise exception 'Invalid target booking status: %', p_new_status;
  end if;

  -- Only administrators / service_role can cancel post-pickup shipments
  if p_new_status = 'CANCELLED' and not v_is_privileged then
    raise exception 'Forbidden: Only administrators can cancel post-pickup shipments'
      using errcode = '42501';
  end if;

  -- Lock booking row FOR UPDATE so concurrent workflow updates serialize cleanly
  select * into v_booking
  from public.bookings
  where id = p_booking_id
  for update;
  if not found then
    raise exception 'Booking not found';
  end if;

  if v_booking.assigned_driver_id is null then
    raise exception 'Forbidden: Booking has no assigned pickup executive'
      using errcode = '42501';
  end if;

  if not v_is_privileged and v_booking.assigned_driver_id <> v_caller_uid then
    raise exception 'Forbidden: Booking is not assigned to caller'
      using errcode = '42501';
  end if;

  if v_is_privileged and p_driver_id is not null and v_booking.assigned_driver_id <> p_driver_id then
    raise exception 'Booking is not assigned to driver %', p_driver_id;
  end if;

  v_current_status := v_booking.status;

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

revoke all on function public.register_pickup_executive(uuid, text, text, text, text, text, text, text) from public, anon;
revoke all on function public.assign_pickup_executive(uuid, uuid) from public, anon;
revoke all on function public.inspect_parcel_and_pickup(uuid, uuid, numeric, numeric, numeric, numeric, text, numeric, text, text, text) from public, anon;
revoke all on function public.update_booking_workflow_status(uuid, uuid, text) from public, anon;

grant execute on function public.register_pickup_executive(uuid, text, text, text, text, text, text, text) to authenticated, service_role;
grant execute on function public.assign_pickup_executive(uuid, uuid) to authenticated, service_role;
grant execute on function public.inspect_parcel_and_pickup(uuid, uuid, numeric, numeric, numeric, numeric, text, numeric, text, text, text) to authenticated, service_role;
grant execute on function public.update_booking_workflow_status(uuid, uuid, text) to authenticated, service_role;

commit;
