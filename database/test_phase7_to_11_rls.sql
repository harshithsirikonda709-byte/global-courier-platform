-- Verification script for Phases 7-11 (Migration 006):
--   * courier_partners & booking_handovers RLS and admin-only RPCs
--   * record_partner_handover transition (PICKED_UP -> IN_TRANSIT) & customer tracking visibility
--   * Admin workflow progression & booking_status_history notes
--   * Admin customer_profiles read policy isolation
-- Run in Supabase SQL Editor after applying migrations 001 through 006.
begin;

insert into auth.users (id, email, raw_user_meta_data) values
  ('c0ca0187-87ef-44a6-9761-546340000001', 'p711_cust1@example.invalid', '{"full_name":"Phase711 Customer 1"}'),
  ('c0ca0187-87ef-44a6-9761-546340000002', 'p711_cust2@example.invalid', '{"full_name":"Phase711 Customer 2"}'),
  ('c0ca0187-87ef-44a6-9761-546340000003', 'p711_exec1@example.invalid', '{"full_name":"Phase711 Driver 1"}'),
  ('c0ca0187-87ef-44a6-9761-546340000004', 'p711_admin@example.invalid', '{"full_name":"Phase711 Admin"}');

insert into public.pickup_executives (
  user_id, employee_code, full_name, phone, vehicle_type, service_city, service_state, is_active
) values (
  'c0ca0187-87ef-44a6-9761-546340000003', 'EMP-P711-01', 'Phase711 Driver 1', '+919876500111', 'VAN', 'Hyderabad', 'Telangana', true
);

insert into public.bookings (
  id, tracking_number, customer_id, status, assigned_driver_id,
  pickup_name, pickup_phone, pickup_address_line_1, pickup_city, pickup_state, pickup_postal_code,
  receiver_name, receiver_phone, receiver_address_line_1, receiver_city, receiver_state, receiver_postal_code,
  parcel_category, length_cm, width_cm, height_cm, estimated_weight_kg, estimated_price
) values (
  'c1ca0187-87ef-44a6-9761-546340000001', 'GCP-P711-000001', 'c0ca0187-87ef-44a6-9761-546340000001', 'PICKUP_ASSIGNED',
  'c0ca0187-87ef-44a6-9761-546340000003',
  'Customer 1', '+919876543210', '10 Road No 1', 'Hyderabad', 'Telangana', '500001',
  'Receiver 1', '+919876543211', '20 MG Road', 'Bengaluru', 'Karnataka', '560001',
  'fragile', 30.0, 20.0, 15.0, 3.0, 520.00
);

-- Executive inspects parcel -> PICKED_UP
set local role authenticated;
select set_config('request.jwt.claim.sub', 'c0ca0187-87ef-44a6-9761-546340000003', true);
select set_config('request.jwt.claims', '{"sub":"c0ca0187-87ef-44a6-9761-546340000003","role":"authenticated","app_metadata":{"role":"driver"}}', true);

do $$
begin
  perform public.inspect_parcel_and_pickup(
    'c1ca0187-87ef-44a6-9761-546340000001',
    'c0ca0187-87ef-44a6-9761-546340000003',
    3.2, 30.0, 20.0, 15.0, 'CUSTOM_CRATING', null,
    null, 'INTACT', 'Crated safely', 'GOOD', 'Collected and sealed'
  );
end;
$$;

-- Non-admin executive CANNOT register partners or record partner handovers
do $$
declare
  v_caught boolean := false;
begin
  begin
    perform public.register_courier_partner('BAD-PT', 'Unauthorized Partner');
  exception when insufficient_privilege then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 1 FAILED: Driver registered courier partner';
  end if;
end;
$$;

-- Admin registers partner, records handover, progresses workflow
select set_config('request.jwt.claim.sub', 'c0ca0187-87ef-44a6-9761-546340000004', true);
select set_config('request.jwt.claims', '{"sub":"c0ca0187-87ef-44a6-9761-546340000004","role":"authenticated","app_metadata":{"role":"admin"}}', true);

do $$
declare
  v_partner public.courier_partners;
  v_partner2 public.courier_partners;
  v_handover public.booking_handovers;
  v_booking public.bookings;
  v_cust_count int;
  v_handover_count int;
  v_overwrite_blocked boolean := false;
begin
  select count(*) into v_cust_count
  from public.customer_profiles
  where user_id in ('c0ca0187-87ef-44a6-9761-546340000001', 'c0ca0187-87ef-44a6-9761-546340000002');
  if v_cust_count != 2 then
    raise exception 'TEST 2a FAILED: Admin could not list customer_profiles under RLS';
  end if;

  v_partner := public.register_courier_partner(
    'DHL-PILOT', 'DHL Express Pilot', 'Hub Desk', '+919876540999', 'hub@partner.invalid', array['IN-SG','IN-AE'], true
  );
  v_partner2 := public.register_courier_partner(
    'FEDEX-ALT', 'FedEx Alt Pilot', 'Alt Desk', '+919876540888', 'alt@partner.invalid', array['IN-US'], true
  );

  v_handover := public.record_partner_handover(
    'c1ca0187-87ef-44a6-9761-546340000001',
    v_partner.id,
    'AWB-99887766',
    now(),
    'RCPT-2026-001',
    'Handed over at Hyderabad hub',
    true,
    false
  );

  select * into v_booking from public.bookings where id = 'c1ca0187-87ef-44a6-9761-546340000001';
  if v_booking.status != 'IN_TRANSIT' or v_booking.partner_consignment_number != 'AWB-99887766' then
    raise exception 'TEST 2b FAILED: Partner handover did not transition booking or persist consignment number';
  end if;

  -- Implicit overwrite of active handover MUST fail unless p_allow_rehandover=true
  begin
    perform public.record_partner_handover(
      'c1ca0187-87ef-44a6-9761-546340000001',
      v_partner2.id,
      'AWB-OVERWRITE-000',
      now(),
      'RCPT-BAD',
      'Accidental overwrite',
      false,
      false
    );
  exception when others then
    v_overwrite_blocked := true;
  end;
  if not v_overwrite_blocked then
    raise exception 'TEST 2b-audit FAILED: Implicit handover overwrite succeeded';
  end if;

  -- Explicit re-handover preserves previous record (is_current=false) and appends new row (is_current=true)
  perform public.record_partner_handover(
    'c1ca0187-87ef-44a6-9761-546340000001',
    v_partner2.id,
    'AWB-77665544',
    now(),
    'RCPT-2026-002',
    'Re-routed to alternate partner',
    false,
    true
  );

  select count(*) into v_handover_count
  from public.booking_handovers
  where booking_id = 'c1ca0187-87ef-44a6-9761-546340000001';
  if v_handover_count != 2 then
    raise exception 'TEST 2b-audit FAILED: Expected 2 preserved handover rows, found %', v_handover_count;
  end if;

  if not exists (
    select 1 from public.booking_handovers
    where booking_id = 'c1ca0187-87ef-44a6-9761-546340000001'
      and consignment_number = 'AWB-99887766'
      and is_current = false
      and superseded_at is not null
  ) then
    raise exception 'TEST 2b-audit FAILED: Original handover record was overwritten or lost';
  end if;

  -- Admin progresses workflow without needing driver session
  v_booking := public.update_booking_workflow_status(
    'c1ca0187-87ef-44a6-9761-546340000001',
    null,
    'OUT_FOR_DELIVERY',
    'Partner out for final mile'
  );
  v_booking := public.update_booking_workflow_status(
    'c1ca0187-87ef-44a6-9761-546340000001',
    null,
    'DELIVERED',
    'Signed by recipient'
  );
  if v_booking.status != 'DELIVERED' then
    raise exception 'TEST 2c FAILED: Admin could not complete workflow to DELIVERED';
  end if;
end;
$$;

-- Customer 1 reads own handover; Customer 2 is blocked by RLS and cannot modify partners
select set_config('request.jwt.claim.sub', 'c0ca0187-87ef-44a6-9761-546340000001', true);
select set_config('request.jwt.claims', '{"sub":"c0ca0187-87ef-44a6-9761-546340000001","role":"authenticated"}', true);

do $$
begin
  if not exists (select 1 from public.booking_handovers where booking_id = 'c1ca0187-87ef-44a6-9761-546340000001') then
    raise exception 'TEST 3a FAILED: Customer 1 cannot read own booking handover';
  end if;
end;
$$;

select set_config('request.jwt.claim.sub', 'c0ca0187-87ef-44a6-9761-546340000002', true);
select set_config('request.jwt.claims', '{"sub":"c0ca0187-87ef-44a6-9761-546340000002","role":"authenticated"}', true);

do $$
declare
  v_caught boolean := false;
begin
  if exists (select 1 from public.booking_handovers where booking_id = 'c1ca0187-87ef-44a6-9761-546340000001') then
    raise exception 'TEST 3b FAILED: Customer 2 viewed Customer 1 handover record';
  end if;

  begin
    insert into public.courier_partners (partner_code, name) values ('HACK', 'Hack Courier');
  exception when insufficient_privilege then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 3c FAILED: Customer inserted into courier_partners';
  end if;
end;
$$;

reset role;
rollback;

select 'SUCCESS: All Phases 7-11 partner handover, workflow, and admin RLS checks passed.' as result;
