-- Verification script for bookings schema, column-level security, & Row Level Security policies
-- Run in Supabase SQL Editor after applying migrations 001, 002, 003, and 004.
begin;

-- Create temporary customer and driver users
insert into auth.users (id, email, raw_user_meta_data) values
  ('a0ca0187-87ef-44a6-9761-546340000001', 'booking_user1@example.invalid', '{"full_name":"Customer One"}'),
  ('a0ca0187-87ef-44a6-9761-546340000002', 'booking_user2@example.invalid', '{"full_name":"Customer Two"}'),
  ('a0ca0187-87ef-44a6-9761-546340000003', 'driver_user@example.invalid', '{"full_name":"Pickup Driver"}');

-- Register an active pickup executive (as postgres/admin)
insert into public.pickup_executives (
  user_id, employee_code, full_name, phone, vehicle_type, service_city, service_state, is_active
) values (
  'a0ca0187-87ef-44a6-9761-546340000003', 'EMP-TEST-001', 'Pickup Driver', '+919876500001', 'BIKE', 'Hyderabad', 'Telangana', true
);

-- Create two bookings for Customer 1:
--   b0ca...001 -> PENDING_PICKUP (eligible for cancellation)
--   b0ca...002 -> PICKUP_ASSIGNED (NOT eligible for direct customer cancellation)
insert into public.bookings (
  id, tracking_number, customer_id, status, assigned_driver_id,
  pickup_name, pickup_phone, pickup_address_line_1, pickup_city, pickup_state, pickup_postal_code,
  receiver_name, receiver_phone, receiver_address_line_1, receiver_city, receiver_state, receiver_postal_code,
  parcel_category, length_cm, width_cm, height_cm, estimated_weight_kg, estimated_price
) values
(
  'b0ca0187-87ef-44a6-9761-546340000001', 'GCP-TEST-000001', 'a0ca0187-87ef-44a6-9761-546340000001', 'PENDING_PICKUP', null,
  'Customer One', '+919876543210', '123 Main St', 'Hyderabad', 'Telangana', '500001',
  'Receiver One', '+919876543211', '456 Cross St', 'Bengaluru', 'Karnataka', '560001',
  'electronics', 30.0, 20.0, 15.0, 2.5, 450.00
),
(
  'b0ca0187-87ef-44a6-9761-546340000002', 'GCP-TEST-000002', 'a0ca0187-87ef-44a6-9761-546340000001', 'PICKUP_ASSIGNED', 'a0ca0187-87ef-44a6-9761-546340000003',
  'Customer One', '+919876543210', '123 Main St', 'Hyderabad', 'Telangana', '500001',
  'Receiver One', '+919876543211', '456 Cross St', 'Bengaluru', 'Karnataka', '560001',
  'general', 20.0, 15.0, 10.0, 1.5, 220.00
);

-- =========================================================================
-- TEST 1: Cross-customer isolation (Customer 2 cannot access/modify Customer 1)
-- =========================================================================
set local role authenticated;
select set_config('request.jwt.claim.sub', 'a0ca0187-87ef-44a6-9761-546340000002', true);
select set_config('request.jwt.claims', '{"sub":"a0ca0187-87ef-44a6-9761-546340000002","role":"authenticated"}', true);

do $$
begin
  if exists (select from public.bookings where customer_id = 'a0ca0187-87ef-44a6-9761-546340000001') then
    raise exception 'SECURITY VIOLATION: Customer 2 can view Customer 1 bookings';
  end if;

  update public.bookings
  set special_instructions = 'Attempted overwrite by Customer 2'
  where id = 'b0ca0187-87ef-44a6-9761-546340000001';

  if found then
    raise exception 'SECURITY VIOLATION: Customer 2 modified Customer 1 booking';
  end if;
end;
$$;

-- Test 1b: Customer 2 cannot cancel Customer 1's booking via RPC
do $$
declare
  v_caught boolean := false;
begin
  begin
    perform public.cancel_customer_booking('b0ca0187-87ef-44a6-9761-546340000001');
  exception when others then
    v_caught := true;
  end;

  if not v_caught then
    raise exception 'SECURITY VIOLATION: Customer 2 cancelled Customer 1 booking via RPC';
  end if;
end;
$$;

-- =========================================================================
-- TEST 2: Customer permitted column updates succeed
-- =========================================================================
select set_config('request.jwt.claim.sub', 'a0ca0187-87ef-44a6-9761-546340000001', true);
select set_config('request.jwt.claims', '{"sub":"a0ca0187-87ef-44a6-9761-546340000001","role":"authenticated"}', true);

do $$
begin
  if not exists (select from public.bookings where id = 'b0ca0187-87ef-44a6-9761-546340000001') then
    raise exception 'Customer 1 cannot view own booking';
  end if;

  update public.bookings
  set special_instructions = 'Please call before arrival',
      pickup_phone = '+919876543299'
  where id = 'b0ca0187-87ef-44a6-9761-546340000001';

  if not found then
    raise exception 'Customer 1 permitted field update failed';
  end if;
end;
$$;

-- =========================================================================
-- TEST 3: Protected booking columns CANNOT be modified directly by customers
-- =========================================================================
do $$
declare
  v_stmt text;
  v_statements text[] := array[
    'update public.bookings set status = ''DELIVERED'' where id = ''b0ca0187-87ef-44a6-9761-546340000001''',
    'update public.bookings set assigned_driver_id = ''a0ca0187-87ef-44a6-9761-546340000003'' where id = ''b0ca0187-87ef-44a6-9761-546340000001''',
    'update public.bookings set actual_weight_kg = 1.00 where id = ''b0ca0187-87ef-44a6-9761-546340000001''',
    'update public.bookings set actual_length_cm = 10.00 where id = ''b0ca0187-87ef-44a6-9761-546340000001''',
    'update public.bookings set packaging_status = ''REPACKAGED'' where id = ''b0ca0187-87ef-44a6-9761-546340000001''',
    'update public.bookings set packaging_condition = ''DAMAGED'' where id = ''b0ca0187-87ef-44a6-9761-546340000001''',
    'update public.bookings set estimated_price = 1.00 where id = ''b0ca0187-87ef-44a6-9761-546340000001''',
    'update public.bookings set final_price = 1.00 where id = ''b0ca0187-87ef-44a6-9761-546340000001'''
  ];
  v_denied boolean;
begin
  foreach v_stmt in array v_statements loop
    v_denied := false;
    begin
      execute v_stmt;
    exception when insufficient_privilege then
      v_denied := true;
    end;

    if not v_denied then
      raise exception 'SECURITY VIOLATION: Customer 1 executed restricted statement: %', v_stmt;
    end if;
  end loop;
end;
$$;

-- Test 3b: Customer CANNOT insert a booking with pre-assigned driver, DELIVERED status, or final_price
do $$
declare
  v_caught boolean := false;
begin
  begin
    insert into public.bookings (
      tracking_number, customer_id, status, assigned_driver_id, final_price,
      pickup_name, pickup_phone, pickup_address_line_1, pickup_city, pickup_state, pickup_postal_code,
      receiver_name, receiver_phone, receiver_address_line_1, receiver_city, receiver_state, receiver_postal_code,
      parcel_category, length_cm, width_cm, height_cm, estimated_weight_kg
    ) values (
      'GCP-SPOOF-000001', 'a0ca0187-87ef-44a6-9761-546340000001', 'DELIVERED', 'a0ca0187-87ef-44a6-9761-546340000001', 0.00,
      'X', '9999999999', 'Addr', 'City', 'State', '500001',
      'Y', '8888888888', 'Addr2', 'City2', 'State2', '560001',
      'general', 10, 10, 10, 1
    );
  exception when others then
    v_caught := true;
  end;

  if not v_caught then
    raise exception 'SECURITY VIOLATION: Customer inserted booking with spoofed status/driver/final_price';
  end if;
end;
$$;

-- =========================================================================
-- TEST 4: Customers CANNOT invoke privileged admin or executive RPCs
-- =========================================================================
do $$
declare
  v_denied boolean;
begin
  -- 4a. Customer cannot self-assign pickup executive
  v_denied := false;
  begin
    perform public.assign_pickup_executive(
      'b0ca0187-87ef-44a6-9761-546340000001',
      'a0ca0187-87ef-44a6-9761-546340000001'
    );
  exception when insufficient_privilege then
    v_denied := true;
  end;
  if not v_denied then
    raise exception 'SECURITY VIOLATION: Customer assigned themselves as pickup executive';
  end if;

  -- 4b. Customer cannot call inspect_parcel_and_pickup to modify final pricing
  v_denied := false;
  begin
    perform public.inspect_parcel_and_pickup(
      'b0ca0187-87ef-44a6-9761-546340000001',
      'a0ca0187-87ef-44a6-9761-546340000001',
      1.0, 10.0, 10.0, 10.0, 'ORIGINAL', 0.01, null, 'INTACT', 'Spoofed inspection'
    );
  exception when insufficient_privilege then
    v_denied := true;
  end;
  if not v_denied then
    raise exception 'SECURITY VIOLATION: Customer executed parcel inspection RPC';
  end if;

  -- 4c. Customer cannot call update_booking_workflow_status to change shipment status
  v_denied := false;
  begin
    perform public.update_booking_workflow_status(
      'b0ca0187-87ef-44a6-9761-546340000001',
      'a0ca0187-87ef-44a6-9761-546340000001',
      'DELIVERED'
    );
  exception when insufficient_privilege then
    v_denied := true;
  end;
  if not v_denied then
    raise exception 'SECURITY VIOLATION: Customer changed shipment status via workflow RPC';
  end if;

  -- 4d. Customer cannot insert into pickup_executives or parcel_inspections
  v_denied := false;
  begin
    insert into public.pickup_executives (user_id, employee_code, full_name, phone, service_city, service_state)
    values ('a0ca0187-87ef-44a6-9761-546340000001', 'EMP-HACK', 'Hack', '9999999999', 'Hyd', 'TS');
  exception when insufficient_privilege then
    v_denied := true;
  end;
  if not v_denied then
    raise exception 'SECURITY VIOLATION: Customer inserted into pickup_executives';
  end if;

  -- 4e. Customer cannot register themselves as executive via register_pickup_executive RPC
  v_denied := false;
  begin
    perform public.register_pickup_executive(
      'a0ca0187-87ef-44a6-9761-546340000001',
      'EMP-HACK', 'Hack Driver', '+919999999999', 'BIKE', 'TS09XX0000', 'Hyderabad', 'Telangana'
    );
  exception when insufficient_privilege then
    v_denied := true;
  end;
  if not v_denied then
    raise exception 'SECURITY VIOLATION: Customer registered as pickup executive via RPC';
  end if;

  -- 4e-2. Customer passing real assigned driver UUID on b0ca...002 STILL cannot inspect or update workflow
  v_denied := false;
  begin
    perform public.inspect_parcel_and_pickup(
      'b0ca0187-87ef-44a6-9761-546340000002',
      'a0ca0187-87ef-44a6-9761-546340000003',
      1.0, 10.0, 10.0, 10.0, 'ORIGINAL', 0.01
    );
  exception when insufficient_privilege then
    v_denied := true;
  end;
  if not v_denied then
    raise exception 'SECURITY VIOLATION: Customer inspected booking using real driver UUID';
  end if;

  -- 4e-3. Customer with spoofed user_metadata.role='admin' STILL cannot invoke privileged RPCs
  perform set_config('request.jwt.claims', '{"sub":"a0ca0187-87ef-44a6-9761-546340000001","role":"authenticated","user_metadata":{"role":"admin"}}', true);
  v_denied := false;
  begin
    perform public.assign_pickup_executive(
      'b0ca0187-87ef-44a6-9761-546340000001',
      'a0ca0187-87ef-44a6-9761-546340000003'
    );
  exception when insufficient_privilege then
    v_denied := true;
  end;
  if not v_denied then
    raise exception 'SECURITY VIOLATION: Customer with spoofed user_metadata invoked assign_pickup_executive';
  end if;
end;
$$;

-- =========================================================================
-- TEST 4f: Deactivated executive CANNOT access or inspect assigned bookings
-- =========================================================================
reset role;
update public.pickup_executives
set is_active = false
where user_id = 'a0ca0187-87ef-44a6-9761-546340000003';

set local role authenticated;
select set_config('request.jwt.claim.sub', 'a0ca0187-87ef-44a6-9761-546340000003', true);
select set_config('request.jwt.claims', '{"sub":"a0ca0187-87ef-44a6-9761-546340000003","role":"authenticated","app_metadata":{"role":"driver"}}', true);

do $$
declare
  v_denied boolean := false;
begin
  if exists (select from public.bookings where id = 'b0ca0187-87ef-44a6-9761-546340000002') then
    raise exception 'SECURITY VIOLATION: Deactivated executive can view assigned booking';
  end if;

  begin
    perform public.inspect_parcel_and_pickup(
      'b0ca0187-87ef-44a6-9761-546340000002',
      'a0ca0187-87ef-44a6-9761-546340000003',
      2.0, 20.0, 15.0, 10.0, 'ORIGINAL', 250.00
    );
  exception when insufficient_privilege then
    v_denied := true;
  end;

  if not v_denied then
    raise exception 'SECURITY VIOLATION: Deactivated executive inspected booking';
  end if;
end;
$$;

-- Switch back to Customer 1 for cancellation checks
select set_config('request.jwt.claim.sub', 'a0ca0187-87ef-44a6-9761-546340000001', true);
select set_config('request.jwt.claims', '{"sub":"a0ca0187-87ef-44a6-9761-546340000001","role":"authenticated"}', true);

-- =========================================================================
-- TEST 5: Customers can cancel ONLY eligible bookings (PENDING_PICKUP)
-- =========================================================================
do $$
declare
  v_res public.bookings;
  v_ineligible_caught boolean := false;
begin
  -- 5a. Eligible booking (PENDING_PICKUP) can be cancelled
  v_res := public.cancel_customer_booking('b0ca0187-87ef-44a6-9761-546340000001');
  if v_res.status != 'CANCELLED' then
    raise exception 'cancel_customer_booking failed on eligible PENDING_PICKUP booking';
  end if;

  -- 5b. Ineligible booking (PICKUP_ASSIGNED) CANNOT be cancelled via customer RPC
  begin
    perform public.cancel_customer_booking('b0ca0187-87ef-44a6-9761-546340000002');
  exception when others then
    v_ineligible_caught := true;
  end;

  if not v_ineligible_caught then
    raise exception 'SECURITY VIOLATION: Customer cancelled PICKUP_ASSIGNED booking via RPC';
  end if;
end;
$$;

reset role;
rollback;

-- If script reaches here without exceptions, all security assertions passed!
select 'SUCCESS: All booking RLS, column-level security, and authorization checks passed.' as result;
