-- Migration 006: Courier Partner Management, Handovers, Complete Workflow, & Production Indexes
-- Phases 7, 8, 9, and 11: Idempotent migration safe for fresh and existing Supabase databases
begin;

-- =========================================================================
-- 1. Production Readiness Indexes & Admin Profile RLS (Phase 9 & Phase 11)
-- =========================================================================
create index if not exists idx_bookings_assigned_driver_id
  on public.bookings(assigned_driver_id)
  where assigned_driver_id is not null;

-- Allow authenticated administrators to view customer profiles (Customer Management module)
drop policy if exists "Admins view all customer profiles" on public.customer_profiles;
create policy "Admins view all customer profiles" on public.customer_profiles
  for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

-- =========================================================================
-- 2. Courier Partners Table (Phase 7)
-- =========================================================================
create table if not exists public.courier_partners (
  id uuid primary key default gen_random_uuid(),
  partner_code text not null unique,
  name text not null,
  contact_name text,
  contact_phone text,
  contact_email text,
  service_regions text[] not null default '{}',
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_courier_partners_active
  on public.courier_partners(is_active, name);

alter table public.courier_partners enable row level security;

drop trigger if exists set_courier_partner_updated_at on public.courier_partners;
create trigger set_courier_partner_updated_at
  before update on public.courier_partners
  for each row
  execute function public.handle_booking_updated_at();

drop policy if exists "Authenticated read active courier partners" on public.courier_partners;
drop policy if exists "Admins view all courier partners" on public.courier_partners;
drop policy if exists "Admins manage courier partners" on public.courier_partners;

create policy "Authenticated read active courier partners" on public.courier_partners
  for select to authenticated
  using (is_active = true);

create policy "Admins view all courier partners" on public.courier_partners
  for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

create policy "Admins manage courier partners" on public.courier_partners
  for all to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin')
  with check (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

revoke all on public.courier_partners from public, anon, authenticated;
grant select on public.courier_partners to authenticated;
grant all on public.courier_partners to service_role;

-- =========================================================================
-- 3. Booking Handovers Table & Bookings Columns (Phase 7)
-- =========================================================================
create table if not exists public.booking_handovers (
  id uuid primary key default gen_random_uuid(),
  booking_id uuid not null references public.bookings(id) on delete cascade,
  partner_id uuid not null references public.courier_partners(id) on delete restrict,
  consignment_number text not null,
  handed_over_at timestamptz not null default now(),
  handed_over_by uuid references auth.users(id) on delete set null,
  receipt_reference text,
  handover_notes text,
  is_current boolean not null default true,
  superseded_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Preserve append-only audit trail if an earlier migration created a table-wide unique constraint
alter table public.booking_handovers
  drop constraint if exists booking_handovers_booking_id_key,
  add column if not exists is_current boolean not null default true,
  add column if not exists superseded_at timestamptz;

create unique index if not exists uq_booking_handovers_current_booking
  on public.booking_handovers(booking_id)
  where is_current = true;
create index if not exists idx_booking_handovers_booking_history
  on public.booking_handovers(booking_id, handed_over_at asc, created_at asc);
create index if not exists idx_booking_handovers_partner_id
  on public.booking_handovers(partner_id);
create index if not exists idx_booking_handovers_consignment
  on public.booking_handovers(consignment_number);

alter table public.booking_handovers enable row level security;

drop trigger if exists set_booking_handover_updated_at on public.booking_handovers;
create trigger set_booking_handover_updated_at
  before update on public.booking_handovers
  for each row
  execute function public.handle_booking_updated_at();

drop policy if exists "Customers read handovers of own bookings" on public.booking_handovers;
drop policy if exists "Executives read handovers of assigned bookings" on public.booking_handovers;
drop policy if exists "Admins manage all booking handovers" on public.booking_handovers;
drop policy if exists "Admins view all booking handovers" on public.booking_handovers;

create policy "Customers read handovers of own bookings" on public.booking_handovers
  for select to authenticated
  using (
    exists (
      select 1 from public.bookings b
      where b.id = booking_id and b.customer_id = auth.uid()
    )
  );

create policy "Executives read handovers of assigned bookings" on public.booking_handovers
  for select to authenticated
  using (
    public.is_authorized_executive()
    and exists (
      select 1 from public.bookings b
      where b.id = booking_id and b.assigned_driver_id = auth.uid()
    )
  );

-- Handover records are strictly append-only audit rows; direct REST writes are blocked even for authenticated admins
create policy "Admins view all booking handovers" on public.booking_handovers
  for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '') = 'admin');

-- Customers cannot directly insert/update/delete handover records
revoke all on public.booking_handovers from public, anon, authenticated;
grant select on public.booking_handovers to authenticated;
grant all on public.booking_handovers to service_role;

-- Extend bookings with partner summary references (never updatable directly by customers)
alter table public.bookings
  add column if not exists courier_partner_id uuid references public.courier_partners(id) on delete set null,
  add column if not exists partner_consignment_number text,
  add column if not exists handed_over_at timestamptz;

create index if not exists idx_bookings_courier_partner_id
  on public.bookings(courier_partner_id)
  where courier_partner_id is not null;

-- Re-enforce customer INSERT policy so customers cannot inject partner handover fields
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
    and courier_partner_id is null
    and partner_consignment_number is null
    and handed_over_at is null
  );

-- =========================================================================
-- 4. Update Status History Trigger to Capture Workflow Notes (Phase 8)
-- =========================================================================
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
  v_notes text := nullif(current_setting('app.status_change_notes', true), '');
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
      actor_role,
      notes
    ) values (
      new.id,
      case when TG_OP = 'INSERT' then null else old.status end,
      new.status,
      coalesce(v_caller_uid, case when TG_OP = 'INSERT' then new.customer_id else null end),
      v_actor_role,
      v_notes
    );
  end if;

  return new;
end;
$$;

revoke all on function public.record_booking_status_history() from public, anon, authenticated;

-- =========================================================================
-- 5. Partner Management & Handover RPCs (Phase 7)
-- =========================================================================
create or replace function public.register_courier_partner(
  p_partner_code text,
  p_name text,
  p_contact_name text default null,
  p_contact_phone text default null,
  p_contact_email text default null,
  p_service_regions text[] default '{}',
  p_is_active boolean default true
)
returns public.courier_partners
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_partner public.courier_partners;
begin
  if not public.is_privileged_caller() then
    raise exception 'Forbidden: Administrator or service_role authorization required to manage courier partners'
      using errcode = '42501';
  end if;

  insert into public.courier_partners (
    partner_code, name, contact_name, contact_phone, contact_email, service_regions, is_active
  ) values (
    upper(trim(p_partner_code)),
    trim(p_name),
    p_contact_name,
    p_contact_phone,
    p_contact_email,
    coalesce(p_service_regions, '{}'),
    coalesce(p_is_active, true)
  )
  on conflict (partner_code) do update
  set name = excluded.name,
      contact_name = excluded.contact_name,
      contact_phone = excluded.contact_phone,
      contact_email = excluded.contact_email,
      service_regions = excluded.service_regions,
      is_active = excluded.is_active,
      updated_at = now()
  returning * into v_partner;

  return v_partner;
end;
$$;

create or replace function public.set_courier_partner_status(
  p_partner_id uuid,
  p_is_active boolean
)
returns public.courier_partners
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_partner public.courier_partners;
begin
  if not public.is_privileged_caller() then
    raise exception 'Forbidden: Administrator or service_role authorization required to update courier partner status'
      using errcode = '42501';
  end if;

  update public.courier_partners
  set is_active = p_is_active,
      updated_at = now()
  where id = p_partner_id
  returning * into v_partner;

  if not found then
    raise exception 'Courier partner not found';
  end if;

  return v_partner;
end;
$$;

drop function if exists public.record_partner_handover(
  uuid, uuid, text, timestamptz, text, text, boolean
);

create or replace function public.record_partner_handover(
  p_booking_id uuid,
  p_partner_id uuid,
  p_consignment_number text,
  p_handed_over_at timestamptz default null,
  p_receipt_reference text default null,
  p_handover_notes text default null,
  p_transition_to_in_transit boolean default true,
  p_allow_rehandover boolean default false
)
returns public.booking_handovers
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_booking public.bookings;
  v_existing public.booking_handovers;
  v_handover public.booking_handovers;
  v_handover_ts timestamptz := coalesce(p_handed_over_at, now());
  v_next_status text;
  v_caller_uid uuid := auth.uid();
begin
  if not public.is_privileged_caller() then
    raise exception 'Forbidden: Administrator or service_role authorization required to record partner handovers'
      using errcode = '42501';
  end if;

  if length(trim(coalesce(p_consignment_number, ''))) < 3 then
    raise exception 'Valid partner consignment/tracking number is required';
  end if;

  if not exists (
    select 1 from public.courier_partners
    where id = p_partner_id and is_active = true
  ) then
    raise exception 'Target courier partner is inactive or does not exist';
  end if;

  select * into v_booking
  from public.bookings
  where id = p_booking_id
  for update;

  if not found then
    raise exception 'Booking not found';
  end if;

  if v_booking.status not in ('PICKED_UP', 'IN_TRANSIT') then
    raise exception 'Booking must be in PICKED_UP or IN_TRANSIT status for partner handover (current: %)', v_booking.status;
  end if;

  -- Preserve existing handover audit records: reject implicit overwrites unless explicit re-handover is requested
  select * into v_existing
  from public.booking_handovers
  where booking_id = p_booking_id
    and is_current = true
  for update;

  if found then
    if not p_allow_rehandover then
      raise exception 'Booking already has an active partner handover record. Set p_allow_rehandover=true to record a superseding handover without losing history.';
    end if;

    update public.booking_handovers
    set is_current = false,
        superseded_at = now(),
        updated_at = now()
    where id = v_existing.id;
  end if;

  v_next_status := case
    when p_transition_to_in_transit and v_booking.status = 'PICKED_UP' then 'IN_TRANSIT'
    else v_booking.status
  end;

  if p_handover_notes is not null then
    perform set_config('app.status_change_notes', p_handover_notes, true);
  end if;

  insert into public.booking_handovers (
    booking_id,
    partner_id,
    consignment_number,
    handed_over_at,
    handed_over_by,
    receipt_reference,
    handover_notes,
    is_current
  ) values (
    p_booking_id,
    p_partner_id,
    trim(p_consignment_number),
    v_handover_ts,
    v_caller_uid,
    p_receipt_reference,
    p_handover_notes,
    true
  )
  returning * into v_handover;

  update public.bookings
  set courier_partner_id = p_partner_id,
      partner_consignment_number = trim(p_consignment_number),
      handed_over_at = v_handover_ts,
      status = v_next_status,
      updated_at = now()
  where id = p_booking_id
    and status = v_booking.status;

  if not found then
    raise exception 'Concurrent update detected during partner handover';
  end if;

  -- If status remained IN_TRANSIT during an explicit re-handover, still append an audit event
  if v_booking.status = v_next_status and v_existing.id is not null then
    insert into public.booking_status_history (
      booking_id,
      previous_status,
      new_status,
      changed_by,
      actor_role,
      notes
    ) values (
      p_booking_id,
      v_booking.status,
      v_next_status,
      v_caller_uid,
      'admin',
      coalesce(p_handover_notes, 'Partner re-handover recorded (consignment: ' || trim(p_consignment_number) || ')')
    );
  end if;

  if p_handover_notes is not null then
    perform set_config('app.status_change_notes', '', true);
  end if;

  return v_handover;
end;
$$;

-- =========================================================================
-- 6. Harden & Extend update_booking_workflow_status (Phase 8 & Phase 9)
-- =========================================================================
create or replace function public.update_booking_workflow_status(
  p_booking_id uuid,
  p_driver_id uuid,
  p_new_status text,
  p_notes text default null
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

  if not v_is_privileged and (v_caller_uid is null or p_driver_id is null or p_driver_id <> v_caller_uid) then
    raise exception 'Forbidden: Cannot update booking status on behalf of another executive'
      using errcode = '42501';
  end if;

  if p_new_status not in ('PENDING_PICKUP', 'PICKUP_ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED') then
    raise exception 'Invalid target booking status: %', p_new_status;
  end if;

  if p_new_status = 'CANCELLED' and not v_is_privileged then
    raise exception 'Forbidden: Only administrators can cancel post-pickup shipments'
      using errcode = '42501';
  end if;

  select * into v_booking
  from public.bookings
  where id = p_booking_id
  for update;
  if not found then
    raise exception 'Booking not found';
  end if;

  if not v_is_privileged then
    if v_booking.assigned_driver_id is null then
      raise exception 'Forbidden: Booking has no assigned pickup executive'
        using errcode = '42501';
    end if;
    if v_booking.assigned_driver_id <> v_caller_uid then
      raise exception 'Forbidden: Booking is not assigned to caller'
        using errcode = '42501';
    end if;
  elsif p_driver_id is not null and v_booking.assigned_driver_id is not null and v_booking.assigned_driver_id <> p_driver_id then
    raise exception 'Booking is not assigned to driver %', p_driver_id;
  end if;

  v_current_status := v_booking.status;

  if v_current_status = 'PICKED_UP' and p_new_status not in ('IN_TRANSIT', 'CANCELLED') then
    raise exception 'Cannot transition from PICKED_UP to %', p_new_status;
  elsif v_current_status = 'IN_TRANSIT' and p_new_status not in ('OUT_FOR_DELIVERY', 'CANCELLED') then
    raise exception 'Cannot transition from IN_TRANSIT to %', p_new_status;
  elsif v_current_status = 'OUT_FOR_DELIVERY' and p_new_status not in ('DELIVERED', 'CANCELLED') then
    raise exception 'Cannot transition from OUT_FOR_DELIVERY to %', p_new_status;
  elsif v_current_status in ('PENDING_PICKUP', 'PICKUP_ASSIGNED') and not (v_is_privileged and p_new_status = 'CANCELLED') then
    raise exception 'Cannot transition from % to % via workflow updater', v_current_status, p_new_status;
  elsif v_current_status in ('DELIVERED', 'CANCELLED') then
    raise exception 'Cannot transition booking from terminal status %', v_current_status;
  end if;

  if p_notes is not null then
    perform set_config('app.status_change_notes', p_notes, true);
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

  if p_notes is not null then
    perform set_config('app.status_change_notes', '', true);
  end if;

  return v_booking;
end;
$$;

drop function if exists public.update_booking_workflow_status(uuid, uuid, text);

revoke all on function public.register_courier_partner(text, text, text, text, text, text[], boolean) from public, anon;
revoke all on function public.set_courier_partner_status(uuid, boolean) from public, anon;
revoke all on function public.record_partner_handover(uuid, uuid, text, timestamptz, text, text, boolean, boolean) from public, anon;
revoke all on function public.update_booking_workflow_status(uuid, uuid, text, text) from public, anon;

grant execute on function public.register_courier_partner(text, text, text, text, text, text[], boolean) to authenticated, service_role;
grant execute on function public.set_courier_partner_status(uuid, boolean) to authenticated, service_role;
grant execute on function public.record_partner_handover(uuid, uuid, text, timestamptz, text, text, boolean, boolean) to authenticated, service_role;
grant execute on function public.update_booking_workflow_status(uuid, uuid, text, text) to authenticated, service_role;

commit;
