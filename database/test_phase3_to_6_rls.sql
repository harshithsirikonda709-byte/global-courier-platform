-- Verification script for Phases 3-6 (Migration 005):
--   * booking_status_history audit trigger and RLS
--   * set_pickup_executive_status (admin-only activation/deactivation)
--   * accept_pickup_assignment (active assigned executive only)
--   * inspect_parcel_and_pickup parcel_condition and pickup_completion_notes
-- Run in Supabase SQL Editor after applying migrations 001 through 005.
begin;

insert into auth.users (id, email, raw_user_meta_data) values
  ('f0ca0187-87ef-44a6-9761-546340000001', 'p36_customer1@example.invalid', '{"full_name":"Phase36 Customer 1"}'),
  ('f0ca0187-87ef-44a6-9761-546340000002', 'p36_customer2@example.invalid', '{"full_name":"Phase36 Customer 2"}'),
  ('f0ca0187-87ef-44a6-9761-546340000003', 'p36_driver1@example.invalid', '{"full_name":"Phase36 Driver 1"}'),
  ('f0ca0187-87ef-44a6-9761-546340000004', 'p36_admin@example.invalid', '{"full_name":"Phase36 Admin"}');

insert into public.pickup_executives (
  user_id, employee_code, full_name, phone, vehicle_type, service_city, service_state, is_active
) values (
  'f0ca0187-87ef-44a6-9761-546340000003', 'EMP-P36-001', 'Phase36 Driver 1', '+919876543200', 'BIKE', 'Hyderabad', 'Telangana', true
);

insert into public.bookings (
  id, tracking_number, customer_id, status,
  pickup_name, pickup_phone, pickup_address_line_1, pickup_city, pickup_state, pickup_postal_code,
  receiver_name, receiver_phone, receiver_address_line_1, receiver_city, receiver_state, receiver_postal_code,
  parcel_category, length_cm, width_cm, height_cm, estimated_weight_kg, estimated_price
) values (
  'f1ca0187-87ef-44a6-9761-546340000001', 'GCP-P36-000001', 'f0ca0187-87ef-44a6-9761-546340000001', 'PENDING_PICKUP',
  'Phase36 Customer 1', '+919876543210', '10 Road No 1', 'Hyderabad', 'Telangana', '500001',
  'Receiver 1', '+919876543211', '20 MG Road', 'Bengaluru', 'Karnataka', '560001',
  'electronics', 30.0, 20.0, 15.0, 2.5, 450.00
);

-- =========================================================================
-- TEST 1: Initial PENDING_PICKUP history record created & isolated by RLS
-- =========================================================================
set local role authenticated;
select set_config('request.jwt.claim.sub', 'f0ca0187-87ef-44a6-9761-546340000001', true);
select set_config('request.jwt.claims', '{"sub":"f0ca0187-87ef-44a6-9761-546340000001","role":"authenticated"}', true);

do $$
begin
  if not exists (
    select 1 from public.booking_status_history
    where booking_id = 'f1ca0187-87ef-44a6-9761-546340000001'
      and new_status = 'PENDING_PICKUP'
  ) then
    raise exception 'TEST 1a FAILED: Customer 1 cannot see initial booking_status_history row';
  end if;
end;
$$;

-- Customer 1 cannot directly update parcel_condition or insert into booking_status_history
do $$
declare
  v_caught boolean := false;
begin
  begin
    update public.bookings set parcel_condition = 'TAMPERED' where id = 'f1ca0187-87ef-44a6-9761-546340000001';
  exception when insufficient_privilege then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 1b FAILED: Customer modified protected parcel_condition';
  end if;

  v_caught := false;
  begin
    insert into public.booking_status_history (booking_id, new_status) values ('f1ca0187-87ef-44a6-9761-546340000001', 'DELIVERED');
  exception when insufficient_privilege then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 1c FAILED: Customer inserted directly into booking_status_history';
  end if;

  v_caught := false;
  begin
    perform public.set_pickup_executive_status('f0ca0187-87ef-44a6-9761-546340000003', false);
  exception when insufficient_privilege then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 1d FAILED: Customer deactivated pickup executive';
  end if;
end;
$$;

-- Customer 2 cannot read Customer 1's status history
select set_config('request.jwt.claim.sub', 'f0ca0187-87ef-44a6-9761-546340000002', true);
select set_config('request.jwt.claims', '{"sub":"f0ca0187-87ef-44a6-9761-546340000002","role":"authenticated"}', true);

do $$
begin
  if exists (select 1 from public.booking_status_history where booking_id = 'f1ca0187-87ef-44a6-9761-546340000001') then
    raise exception 'TEST 1e FAILED: Customer 2 read Customer 1 booking_status_history';
  end if;
end;
$$;

-- =========================================================================
-- TEST 2: Admin assigns, executive accepts, inspects with parcel_condition
-- =========================================================================
select set_config('request.jwt.claim.sub', 'f0ca0187-87ef-44a6-9761-546340000004', true);
select set_config('request.jwt.claims', '{"sub":"f0ca0187-87ef-44a6-9761-546340000004","role":"authenticated","app_metadata":{"role":"admin"}}', true);

do $$
declare
  v_assigned public.bookings;
begin
  v_assigned := public.assign_pickup_executive(
    'f1ca0187-87ef-44a6-9761-546340000001',
    'f0ca0187-87ef-44a6-9761-546340000003'
  );
  if v_assigned.status != 'PICKUP_ASSIGNED' then
    raise exception 'TEST 2a FAILED: Admin assign did not move booking to PICKUP_ASSIGNED';
  end if;
end;
$$;

-- Executive accepts and inspects
select set_config('request.jwt.claim.sub', 'f0ca0187-87ef-44a6-9761-546340000003', true);
select set_config('request.jwt.claims', '{"sub":"f0ca0187-87ef-44a6-9761-546340000003","role":"authenticated","app_metadata":{"role":"driver"}}', true);

do $$
declare
  v_accepted public.bookings;
  v_inspected public.bookings;
  v_cond text;
  v_price_tamper_rejected boolean := false;
begin
  v_accepted := public.accept_pickup_assignment(
    'f1ca0187-87ef-44a6-9761-546340000001',
    'f0ca0187-87ef-44a6-9761-546340000003'
  );
  if v_accepted.pickup_accepted_at is null then
    raise exception 'TEST 2b FAILED: pickup_accepted_at not recorded';
  end if;

  -- Assigned executive CANNOT submit a tampered final price via direct RPC call
  begin
    perform public.inspect_parcel_and_pickup(
      'f1ca0187-87ef-44a6-9761-546340000001',
      'f0ca0187-87ef-44a6-9761-546340000003',
      2.75, 31.0, 21.0, 15.0, 'REPACKAGED', 1.00,
      null, 'MINOR_WEAR', 'Tampered price', 'GOOD', 'Signed pickup receipt'
    );
  exception when insufficient_privilege then
    v_price_tamper_rejected := true;
  end;
  if not v_price_tamper_rejected then
    raise exception 'TEST 2b2 FAILED: Direct RPC allowed manipulated p_final_price';
  end if;

  v_inspected := public.inspect_parcel_and_pickup(
    'f1ca0187-87ef-44a6-9761-546340000001',
    'f0ca0187-87ef-44a6-9761-546340000003',
    2.75, 31.0, 21.0, 15.0, 'REPACKAGED', null,
    null, 'MINOR_WEAR', 'Edge reinforced', 'GOOD', 'Signed pickup receipt'
  );
  if v_inspected.status != 'PICKED_UP' or v_inspected.parcel_condition != 'GOOD' or v_inspected.pickup_completed_at is null or v_inspected.final_price != 436.60 then
    raise exception 'TEST 2c FAILED: Inspect did not persist parcel_condition, pickup_completed_at, or canonical final_price (got %)', v_inspected.final_price;
  end if;

  select parcel_condition into v_cond
  from public.parcel_inspections
  where booking_id = 'f1ca0187-87ef-44a6-9761-546340000001';
  if v_cond != 'GOOD' then
    raise exception 'TEST 2d FAILED: parcel_inspections.parcel_condition mismatch';
  end if;
end;
$$;

-- Admin deactivates executive via set_pickup_executive_status
select set_config('request.jwt.claim.sub', 'f0ca0187-87ef-44a6-9761-546340000004', true);
select set_config('request.jwt.claims', '{"sub":"f0ca0187-87ef-44a6-9761-546340000004","role":"authenticated","app_metadata":{"role":"admin"}}', true);

do $$
declare
  v_exec public.pickup_executives;
  v_hist_count int;
begin
  v_exec := public.set_pickup_executive_status('f0ca0187-87ef-44a6-9761-546340000003', false);
  if v_exec.is_active then
    raise exception 'TEST 3a FAILED: Admin deactivation failed';
  end if;

  select count(*) into v_hist_count
  from public.booking_status_history
  where booking_id = 'f1ca0187-87ef-44a6-9761-546340000001';
  if v_hist_count != 3 then
    raise exception 'TEST 3b FAILED: Expected 3 status history rows (PENDING_PICKUP -> PICKUP_ASSIGNED -> PICKED_UP), got %', v_hist_count;
  end if;
end;
$$;

reset role;
rollback;

select 'SUCCESS: All Phases 3-6 SQL migration 005 & RLS checks passed.' as result;
