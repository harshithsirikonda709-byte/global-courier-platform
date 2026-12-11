-- Verification script for Day 4/5 Pickup Executive Profiles, Assignment, Parcel Inspection & Workflow
-- Run in Supabase SQL Editor after applying migrations 001 through 004.
begin;

-- Create temporary customer, active driver, and unassigned driver users
insert into auth.users (id, email, raw_user_meta_data) values
  ('d0ca0187-87ef-44a6-9761-546340000001', 'customer_day5@example.invalid', '{"full_name":"Customer Day 5"}'),
  ('d0ca0187-87ef-44a6-9761-546340000002', 'driver_assigned@example.invalid', '{"full_name":"Driver One"}'),
  ('d0ca0187-87ef-44a6-9761-546340000003', 'driver_unassigned@example.invalid', '{"full_name":"Driver Two"}'),
  ('d0ca0187-87ef-44a6-9761-546340000004', 'admin_day5@example.invalid', '{"full_name":"Admin User"}');

-- Register active pickup executive profiles
insert into public.pickup_executives (
  user_id, employee_code, full_name, phone, vehicle_type, vehicle_number, service_city, service_state, is_active
) values
  ('d0ca0187-87ef-44a6-9761-546340000002', 'EMP-D5-001', 'Driver One', '+919876540001', 'BIKE', 'TS09AB1234', 'Hyderabad', 'Telangana', true),
  ('d0ca0187-87ef-44a6-9761-546340000003', 'EMP-D5-002', 'Driver Two', '+919876540002', 'VAN', 'TS09CD5678', 'Hyderabad', 'Telangana', true);

-- Create a pending booking
insert into public.bookings (
  id, tracking_number, customer_id, status,
  pickup_name, pickup_phone, pickup_address_line_1, pickup_city, pickup_state, pickup_postal_code,
  receiver_name, receiver_phone, receiver_address_line_1, receiver_city, receiver_state, receiver_postal_code,
  parcel_category, length_cm, width_cm, height_cm, estimated_weight_kg, estimated_price
) values (
  'e0ca0187-87ef-44a6-9761-546340000001', 'GCP-DAY5-000001', 'd0ca0187-87ef-44a6-9761-546340000001', 'PENDING_PICKUP',
  'Customer Day 5', '+919876543210', '123 Main St', 'Hyderabad', 'Telangana', '500001',
  'Receiver Day 5', '+919876543211', '456 Cross St', 'Bengaluru', 'Karnataka', '560001',
  'electronics', 30.0, 20.0, 15.0, 2.5, 450.00
);

-- =========================================================================
-- TEST 1: Customer CANNOT assign pickup executive (even with spoofed user_metadata)
-- =========================================================================
set local role authenticated;
select set_config('request.jwt.claim.sub', 'd0ca0187-87ef-44a6-9761-546340000001', true);
select set_config('request.jwt.claims', '{"sub":"d0ca0187-87ef-44a6-9761-546340000001","role":"authenticated","user_metadata":{"role":"admin"}}', true);

do $$
declare
  v_denied boolean := false;
begin
  begin
    perform public.assign_pickup_executive(
      'e0ca0187-87ef-44a6-9761-546340000001',
      'd0ca0187-87ef-44a6-9761-546340000002'
    );
  exception when insufficient_privilege then
    v_denied := true;
  end;

  if not v_denied then
    raise exception 'TEST 1 FAILED: Non-admin user assigned pickup executive';
  end if;
end;
$$;

-- =========================================================================
-- TEST 2: Authorized Admin registers executive & assigns pickup executive
-- =========================================================================
select set_config('request.jwt.claim.sub', 'd0ca0187-87ef-44a6-9761-546340000004', true);
select set_config('request.jwt.claims', '{"sub":"d0ca0187-87ef-44a6-9761-546340000004","role":"authenticated","app_metadata":{"role":"admin"}}', true);

do $$
declare
  v_assigned public.bookings;
  v_exec public.pickup_executives;
begin
  v_exec := public.register_pickup_executive(
    'd0ca0187-87ef-44a6-9761-546340000002',
    'EMP-D5-001', 'Driver One', '+919876540001', 'BIKE', 'TS09AB1234', 'Hyderabad', 'Telangana'
  );
  if not v_exec.is_active then
    raise exception 'TEST 2a FAILED: Admin executive registration failed';
  end if;

  v_assigned := public.assign_pickup_executive(
    'e0ca0187-87ef-44a6-9761-546340000001',
    'd0ca0187-87ef-44a6-9761-546340000002'
  );

  if v_assigned.status != 'PICKUP_ASSIGNED' or v_assigned.assigned_driver_id != 'd0ca0187-87ef-44a6-9761-546340000002' then
    raise exception 'TEST 2b FAILED: Admin driver assignment failed';
  end if;
end;
$$;

-- =========================================================================
-- TEST 3: Driver RLS view policy (Assigned vs Unassigned executive)
-- =========================================================================
select set_config('request.jwt.claim.sub', 'd0ca0187-87ef-44a6-9761-546340000002', true);
select set_config('request.jwt.claims', '{"sub":"d0ca0187-87ef-44a6-9761-546340000002","role":"authenticated","app_metadata":{"role":"driver"}}', true);

do $$
begin
  if not exists (select from public.bookings where id = 'e0ca0187-87ef-44a6-9761-546340000001') then
    raise exception 'TEST 3 FAILED: Assigned driver cannot view assigned booking';
  end if;
end;
$$;

-- Unassigned driver
select set_config('request.jwt.claim.sub', 'd0ca0187-87ef-44a6-9761-546340000003', true);
select set_config('request.jwt.claims', '{"sub":"d0ca0187-87ef-44a6-9761-546340000003","role":"authenticated","app_metadata":{"role":"driver"}}', true);

do $$
begin
  if exists (select from public.bookings where id = 'e0ca0187-87ef-44a6-9761-546340000001') then
    raise exception 'TEST 3 FAILED: Unassigned driver can view booking';
  end if;
end;
$$;

-- =========================================================================
-- TEST 4: Unassigned driver CANNOT inspect parcel (even with spoofed p_driver_id)
-- =========================================================================
do $$
declare
  v_caught boolean := false;
begin
  begin
    perform public.inspect_parcel_and_pickup(
      'e0ca0187-87ef-44a6-9761-546340000001',
      'd0ca0187-87ef-44a6-9761-546340000003',
      2.80, 32.0, 22.0, 16.0, 'REPACKAGED', 510.00, null, 'MINOR_WEAR', 'Attempt by wrong driver'
    );
  exception when insufficient_privilege then
    v_caught := true;
  end;

  if not v_caught then
    raise exception 'TEST 4a FAILED: Unassigned driver inspected parcel';
  end if;

  v_caught := false;
  begin
    perform public.inspect_parcel_and_pickup(
      'e0ca0187-87ef-44a6-9761-546340000001',
      'd0ca0187-87ef-44a6-9761-546340000002',
      2.80, 32.0, 22.0, 16.0, 'REPACKAGED', 510.00, null, 'MINOR_WEAR', 'Attempt spoofing p_driver_id'
    );
  exception when insufficient_privilege then
    v_caught := true;
  end;

  if not v_caught then
    raise exception 'TEST 4b FAILED: Unassigned driver spoofed p_driver_id to inspect parcel';
  end if;
end;
$$;

-- =========================================================================
-- TEST 5: Assigned driver records parcel inspection & audit log
-- =========================================================================
select set_config('request.jwt.claim.sub', 'd0ca0187-87ef-44a6-9761-546340000002', true);
select set_config('request.jwt.claims', '{"sub":"d0ca0187-87ef-44a6-9761-546340000002","role":"authenticated","app_metadata":{"role":"driver"}}', true);

do $$
declare
  v_inspected public.bookings;
  v_audit_count integer;
  v_dup_rejected boolean := false;
  v_price_tamper_rejected boolean := false;
begin
  -- 5-pre. Authorized assigned executive CANNOT submit a manipulated/incorrect p_final_price directly via RPC
  begin
    perform public.inspect_parcel_and_pickup(
      'e0ca0187-87ef-44a6-9761-546340000001',
      'd0ca0187-87ef-44a6-9761-546340000002',
      2.80, 32.0, 22.0, 16.0, 'REPACKAGED', 1.00, 'Tampered price attempt', 'MINOR_WEAR', 'Should be rejected'
    );
  exception when insufficient_privilege then
    v_price_tamper_rejected := true;
  end;

  if not v_price_tamper_rejected then
    raise exception 'SECURITY VIOLATION: Assigned executive manipulated final_price directly via inspect_parcel_and_pickup RPC';
  end if;

  -- 5. Valid inspection computes canonical server-side final_price (438.96 INR)
  v_inspected := public.inspect_parcel_and_pickup(
    'e0ca0187-87ef-44a6-9761-546340000001',
    'd0ca0187-87ef-44a6-9761-546340000002',
    2.80, 32.0, 22.0, 16.0, 'REPACKAGED', null, 'Carefully re-taped', 'MINOR_WEAR', 'Outer box slightly dented, repackaged safely'
  );

  if v_inspected.status != 'PICKED_UP'
     or v_inspected.actual_weight_kg != 2.80
     or v_inspected.packaging_status != 'REPACKAGED'
     or v_inspected.packaging_condition != 'MINOR_WEAR'
     or v_inspected.final_price != 438.96 then
    raise exception 'TEST 5 FAILED: Parcel inspection values or server-calculated price (expected 438.96, got %) mismatch', v_inspected.final_price;
  end if;

  select count(*) into v_audit_count
  from public.parcel_inspections
  where booking_id = 'e0ca0187-87ef-44a6-9761-546340000001';

  if v_audit_count <> 1 then
    raise exception 'TEST 5a FAILED: Expected 1 audit row in parcel_inspections, found %', v_audit_count;
  end if;

  -- 5b. Duplicate inspection on already PICKED_UP booking MUST fail (boolean flag outside WHEN OTHERS)
  begin
    perform public.inspect_parcel_and_pickup(
      'e0ca0187-87ef-44a6-9761-546340000001',
      'd0ca0187-87ef-44a6-9761-546340000002',
      2.90, 32.0, 22.0, 16.0, 'REPACKAGED', null, null, 'INTACT', 'Duplicate inspection attempt'
    );
  exception when others then
    v_dup_rejected := true;
  end;

  if not v_dup_rejected then
    raise exception 'TEST 5b FAILED: Duplicate parcel inspection succeeded on PICKED_UP booking';
  end if;

  -- Independently verify that exactly 1 inspection record remains
  select count(*) into v_audit_count
  from public.parcel_inspections
  where booking_id = 'e0ca0187-87ef-44a6-9761-546340000001';
  if v_audit_count <> 1 then
    raise exception 'TEST 5b FAILED: Expected exactly 1 inspection row, found %', v_audit_count;
  end if;
end;
$$;

-- =========================================================================
-- TEST 6: Executive profile column security & workflow state transition rules
-- =========================================================================
do $$
declare
  v_booking public.bookings;
  v_caught boolean := false;
begin
  -- 6a. Executive cannot self-modify protected executive fields (is_active, employee_code)
  begin
    update public.pickup_executives
    set is_active = false
    where user_id = 'd0ca0187-87ef-44a6-9761-546340000002';
  exception when insufficient_privilege then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 6a FAILED: Executive updated protected is_active field directly';
  end if;

  -- 6b. Executive CANNOT cancel a PICKED_UP booking (only admin can cancel post-pickup)
  v_caught := false;
  begin
    perform public.update_booking_workflow_status(
      'e0ca0187-87ef-44a6-9761-546340000001',
      'd0ca0187-87ef-44a6-9761-546340000002',
      'CANCELLED'
    );
  exception when insufficient_privilege then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 6b FAILED: Executive cancelled post-pickup booking';
  end if;

  -- 6c. Executive CANNOT skip from PICKED_UP directly to DELIVERED
  v_caught := false;
  begin
    perform public.update_booking_workflow_status(
      'e0ca0187-87ef-44a6-9761-546340000001',
      'd0ca0187-87ef-44a6-9761-546340000002',
      'DELIVERED'
    );
  exception when others then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 6c FAILED: Executive skipped delivery states PICKED_UP -> DELIVERED';
  end if;

  -- 6d. Valid linear transitions: PICKED_UP -> IN_TRANSIT -> OUT_FOR_DELIVERY -> DELIVERED
  v_booking := public.update_booking_workflow_status(
    'e0ca0187-87ef-44a6-9761-546340000001',
    'd0ca0187-87ef-44a6-9761-546340000002',
    'IN_TRANSIT'
  );
  if v_booking.status != 'IN_TRANSIT' then
    raise exception 'TEST 6d FAILED: Could not transition to IN_TRANSIT';
  end if;

  v_booking := public.update_booking_workflow_status(
    'e0ca0187-87ef-44a6-9761-546340000001',
    'd0ca0187-87ef-44a6-9761-546340000002',
    'OUT_FOR_DELIVERY'
  );
  if v_booking.status != 'OUT_FOR_DELIVERY' then
    raise exception 'TEST 6e FAILED: Could not transition to OUT_FOR_DELIVERY';
  end if;

  v_booking := public.update_booking_workflow_status(
    'e0ca0187-87ef-44a6-9761-546340000001',
    'd0ca0187-87ef-44a6-9761-546340000002',
    'DELIVERED'
  );
  if v_booking.status != 'DELIVERED' then
    raise exception 'TEST 6f FAILED: Could not transition to DELIVERED';
  end if;

  -- 6g. Terminal DELIVERED status cannot be mutated again
  v_caught := false;
  begin
    perform public.update_booking_workflow_status(
      'e0ca0187-87ef-44a6-9761-546340000001',
      'd0ca0187-87ef-44a6-9761-546340000002',
      'IN_TRANSIT'
    );
  exception when others then
    v_caught := true;
  end;
  if not v_caught then
    raise exception 'TEST 6g FAILED: Mutated terminal DELIVERED booking status';
  end if;
end;
$$;

reset role;
rollback;

select 'SUCCESS: All Day 5 pickup executive, inspection & workflow tests passed.' as result;
