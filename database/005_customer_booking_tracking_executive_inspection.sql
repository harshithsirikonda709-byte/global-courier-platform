-- Migration 005: Customer Tracking History, Executive Lifecycle, & Parcel Condition Inspection
-- Phases 3-6: Idempotent migration safe for fresh and existing Supabase instances
begin;

-- =========================================================================
-- 1. Extend Bookings & Parcel Inspections Schema for Phases 4, 5, and 6
-- =========================================================================
alter table public.bookings
  add column if not exists parcel_condition text check (
    parcel_condition is null or parcel_condition in ('GOOD', 'MINOR_DAMAGE', 'DAMAGED', 'TAMPERED')
  ),
  add column if not exists pickup_accepted_at timestamptz,
  add column if not exists pickup_completed_at timestamptz,
  add column if not exists pickup_completion_notes text;

alter table public.parcel_inspections
  add column if not exists parcel_condition text not null default 'GOOD' check (
    parcel_condition in ('GOOD', 'MINOR_DAMAGE', 'DAMAGED', 'TAMPERED')
  );

-- Re-enforce customer INSERT policy so customers cannot inject new protected fields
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
    and parcel_condition is null
    and inspection_notes is null
    and pickup_accepted_at is null
    and pickup_completed_at is null
    and pickup_completion_notes is null
    and final_price is null
  );

-- =========================================================================
-- 2. Auditable Booking Status History Table & Trigger (Phase 3 & Phase 4)
-- =========================================================================
create table if not exists public.booking_status_history (
  id uuid primary key default gen_random_uuid(),
  booking_id uuid not null references public.bookings(id) on delete cascade,
  previous_status text,
  new_status text not null check (
    new_status in (
      'PENDING_PICKUP',
      'PICKUP_ASSIGNED',
      'PICKED_UP',
      'IN_TRANSIT',
      'OUT_FOR_DELIVERY',
      'DELIVERED',
      'CANCELLED'
    )
  ),
  changed_by uuid references auth.users(id) on delete set null,
  actor_role text not null default 'system',
  notes text,
  created_at timestamptz not null default now()
);

create index if not exists idx_booking_status_history_booking_id
  on public.booking_status_history(booking_id, created_at asc);

alter table public.booking_status_history enable row level security;

drop policy if exists "Customers read status history of own bookings" on public.booking_status_history;
drop policy if exists "Executives read status history of assigned bookings" on public.booking_status_history;
drop policy if exists "Admins read all booking status history" on public.booking_status_history;

create policy "Customers read status history of own bookings" on public.booking_status_history
  for select to authenticated
  using (
    exists (
      select 1 from public.bookings b
      where b.id = booking_id and b.customer_id = auth.uid()
    )
  );

create policy "Executives read status history of assigned bookings" on public.booking_status_history
  for select to authenticated
  using (
    public.is_authorized_executive()
    and exists (
      select 1 from public.bookings b
      where b.id = booking_id and b.assigned_driver_id = auth.uid()
    )
  );

create policy "Admins read all booking status history" on public.booking_status_history
  for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

-- Strictly read-only to authenticated users; audit trigger / service_role writes only
revoke all on public.booking_status_history from public, anon, authenticated;
grant select on public.booking_status_history to authenticated;
grant all on public.booking_status_history to service_role;

create or replace function public.record_booking_status_history()
returns trigger
language plpgsql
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
  v_caller_uid uuid := auth.uid();
  v_actor_role text := 'system';
begin
  if TG_OP = 'INSERT' or (TG_OP = 'UPDATE' and old.status is distinct from new.status) then
    if public.is_privileged_caller() then
      v_actor_role := case
        when v_jwt_role = 'service_role' and v_active_role <> 'authenticated' then 'service_role'
        else 'admin'
      end;
    elsif v_caller_uid is not null and exists (
      select 1 from public.pickup_executives
      where user_id = v_caller_uid and is_active = true
    ) and new.assigned_driver_id = v_caller_uid then
      v_actor_role := 'driver';
    elsif v_caller_uid is not null then
      v_actor_role := 'customer';
    end if;

    insert into public.booking_status_history (
      booking_id,
      previous_status,
      new_status,
      changed_by,
      actor_role
    ) values (
      new.id,
      case when TG_OP = 'INSERT' then null else old.status end,
      new.status,
      coalesce(v_caller_uid, case when TG_OP = 'INSERT' then new.customer_id else null end),
      v_actor_role
    );
  end if;

  return new;
end;
$$;

revoke all on function public.record_booking_status_history() from public, anon, authenticated;

drop trigger if exists trg_record_booking_status_history on public.bookings;
create trigger trg_record_booking_status_history
  after insert or update of status on public.bookings
  for each row
  execute function public.record_booking_status_history();

-- =========================================================================
-- 3. Admin Executive Status Toggle RPC (Phase 5)
-- =========================================================================
create or replace function public.set_pickup_executive_status(
  p_user_id uuid,
  p_is_active boolean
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
    raise exception 'Forbidden: Administrator or service_role authorization required to update executive status'
      using errcode = '42501';
  end if;

  update public.pickup_executives
  set is_active = p_is_active,
      updated_at = now()
  where user_id = p_user_id
  returning * into v_exec;

  if not found then
    raise exception 'Pickup executive not found';
  end if;

  return v_exec;
end;
$$;

-- =========================================================================
-- 4. Executive Pickup Acceptance RPC (Phase 5)
-- =========================================================================
create or replace function public.accept_pickup_assignment(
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
  v_caller_uid uuid := auth.uid();
  v_is_privileged boolean := public.is_privileged_caller();
  v_is_driver boolean := public.is_authorized_executive();
begin
  if not v_is_privileged and not v_is_driver then
    raise exception 'Forbidden: Authorized pickup executive or administrator required'
      using errcode = '42501';
  end if;

  if not v_is_privileged and (v_caller_uid is null or p_driver_id <> v_caller_uid) then
    raise exception 'Forbidden: Cannot accept assignment on behalf of another executive'
      using errcode = '42501';
  end if;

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
    raise exception 'Booking must be in PICKUP_ASSIGNED status to accept (current: %)', v_booking.status;
  end if;

  update public.bookings
  set pickup_accepted_at = coalesce(pickup_accepted_at, now()),
      updated_at = now()
  where id = p_booking_id
    and status = 'PICKUP_ASSIGNED'
  returning * into v_booking;

  return v_booking;
end;
$$;

-- =========================================================================
-- 5. Update inspect_parcel_and_pickup for Parcel Condition & Completion (Phase 6)
-- =========================================================================
drop function if exists public.inspect_parcel_and_pickup(
  uuid, uuid, numeric, numeric, numeric, numeric, text, numeric, text, text, text
);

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
  p_inspection_notes text default null,
  p_parcel_condition text default 'GOOD',
  p_pickup_completion_notes text default null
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

  if p_parcel_condition not in ('GOOD', 'MINOR_DAMAGE', 'DAMAGED', 'TAMPERED') then
    raise exception 'Invalid parcel condition: %', p_parcel_condition;
  end if;

  if p_actual_weight <= 0 or p_actual_length <= 0 or p_actual_width <= 0 or p_actual_height <= 0 then
    raise exception 'Actual weight and dimensions must be greater than zero';
  end if;

  if p_final_price < 0 then
    raise exception 'Final price cannot be negative';
  end if;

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
      parcel_condition = p_parcel_condition,
      inspection_notes = p_inspection_notes,
      pickup_completed_at = now(),
      pickup_completion_notes = p_pickup_completion_notes,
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
    parcel_condition,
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
    p_parcel_condition,
    p_packaging_condition,
    p_packaging_status,
    p_inspection_notes,
    p_final_price
  );

  return v_booking;
end;
$$;

revoke all on function public.set_pickup_executive_status(uuid, boolean) from public, anon;
revoke all on function public.accept_pickup_assignment(uuid, uuid) from public, anon;
revoke all on function public.inspect_parcel_and_pickup(
  uuid, uuid, numeric, numeric, numeric, numeric, text, numeric, text, text, text, text, text
) from public, anon;

grant execute on function public.set_pickup_executive_status(uuid, boolean) to authenticated, service_role;
grant execute on function public.accept_pickup_assignment(uuid, uuid) to authenticated, service_role;
grant execute on function public.inspect_parcel_and_pickup(
  uuid, uuid, numeric, numeric, numeric, numeric, text, numeric, text, text, text, text, text
) to authenticated, service_role;

commit;
