"""DRF APIViews for Cart, Orders, Scheduling, Payments, Razorpay, PDF Invoices, QR, Notifications, Reviews & Referrals."""
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import secrets
from urllib.parse import quote
from django.conf import settings
from django.http import HttpResponse
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core_api.authentication import (
    IsAuthenticatedUser,
    get_razorpay_secret,
    get_razorpay_webhook_secret,
)
from core_api.db import db_transaction, execute_write, query_all, query_one
from core_api.serializers import (
    CartAddSerializer,
    OrderCreateSerializer,
    ReviewCreateSerializer,
    ScheduledOrderCreateSerializer,
)
from core_api.services import (
    build_cart_response,
    check_low_stock_alert,
    dispatch_multi_channel_notification,
    generate_invoice_pdf_bytes,
    generate_payment_qr_svg,
    generate_payment_receipt_pdf_bytes,
    generate_qr_svg,
    get_or_create_cart,
    get_or_create_notification_prefs,
    get_website_settings,
    hydrate_order,
    save_base64_upload,
    sign_qr_token,
    verify_qr_token,
)


# ---------------- CART & COUPON APPLY ----------------
class CartView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        coupon = request.query_params.get('coupon')
        return Response(build_cart_response(request.user.id, coupon))


class CartAddView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        ser = CartAddSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Valid product_id and quantity required.'}, status=status.HTTP_400_BAD_REQUEST)
        prod_id = ser.validated_data['product_id']
        qty = ser.validated_data['quantity']

        product = query_one('SELECT id, name, stock, is_available FROM food_products WHERE id = ?', (prod_id,))
        if not product or not product['is_available'] or int(product['stock']) <= 0:
            return Response({'error': 'This dish is currently out of stock.'}, status=status.HTTP_400_BAD_REQUEST)

        cart_id = get_or_create_cart(request.user.id)
        existing = query_one('SELECT id, quantity FROM cart_items WHERE cart_id = ? AND product_id = ?', (cart_id, prod_id))
        next_qty = (int(existing['quantity']) if existing else 0) + qty
        if next_qty > int(product['stock']):
            return Response({'error': f"Only {product['stock']} unit(s) of {product['name']} available."}, status=status.HTTP_400_BAD_REQUEST)

        if existing:
            execute_write('UPDATE cart_items SET quantity = ? WHERE id = ?', (next_qty, existing['id']))
        else:
            execute_write('INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (?, ?, ?)', (cart_id, prod_id, next_qty))
        return Response(build_cart_response(request.user.id))


class CartItemDetailView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def put(self, request, item_id: int):
        qty = int(request.data.get('quantity') or 0)
        cart_id = get_or_create_cart(request.user.id)
        item = query_one(
            'SELECT ci.id, ci.product_id, p.stock, p.name FROM cart_items ci JOIN food_products p ON p.id = ci.product_id WHERE ci.id = ? AND ci.cart_id = ?',
            (item_id, cart_id),
        )
        if not item:
            return Response({'error': 'Cart item not found.'}, status=status.HTTP_404_NOT_FOUND)
        if qty <= 0:
            execute_write('DELETE FROM cart_items WHERE id = ?', (item_id,))
        elif qty > int(item['stock']):
            return Response({'error': f"Only {item['stock']} unit(s) of {item['name']} available."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            execute_write('UPDATE cart_items SET quantity = ? WHERE id = ?', (qty, item_id))
        return Response(build_cart_response(request.user.id))

    def delete(self, request, item_id: int):
        cart_id = get_or_create_cart(request.user.id)
        execute_write('DELETE FROM cart_items WHERE id = ? AND cart_id = ?', (item_id, cart_id))
        return Response(build_cart_response(request.user.id))


class CouponApplyView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        code = str(request.data.get('code') or '')
        cart = build_cart_response(request.user.id, code)
        if cart.get('coupon_error'):
            return Response({'error': cart['coupon_error'], 'cart': cart}, status=status.HTTP_400_BAD_REQUEST)
        return Response(cart)


# ---------------- ORDERS & CHECKOUT ----------------
class OrderListCreateView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        orders = query_all(
            '''
            SELECT o.*, d.full_name as delivery_staff_name
            FROM orders o
            LEFT JOIN users d ON d.id = o.delivery_staff_id
            WHERE o.user_id = ?
            ORDER BY o.id DESC
            ''',
            (request.user.id,),
        )
        enriched = []
        for o in orders:
            oid = int(o['id'])
            enriched.append(
                {
                    **o,
                    'address': json.loads(str(o.get('address_snapshot_json') or '{}')),
                    'items': query_all('SELECT * FROM order_items WHERE order_id = ?', (oid,)),
                    'history': query_all('SELECT * FROM order_status_history WHERE order_id = ? ORDER BY id ASC', (oid,)),
                    'payment': query_one('SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (oid,)),
                }
            )
        return Response(enriched)

    def post(self, request):
        user_id = request.user.id
        ser = OrderCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Invalid checkout payload.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data

        clean_idem = (d.get('idempotency_key') or '').strip() or None
        if clean_idem:
            existing_order = query_one('SELECT id, qr_token FROM orders WHERE idempotency_key = ? AND user_id = ?', (clean_idem, user_id))
            if existing_order:
                pay_row = query_one('SELECT transaction_ref, qr_payload FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (existing_order['id'],))
                return Response(
                    {
                        'duplicate_prevented': True,
                        'order': hydrate_order(int(existing_order['id'])),
                        'qr_svg': generate_payment_qr_svg(pay_row['qr_payload']) if pay_row and pay_row.get('qr_payload') else None,
                        'qr_payload': pay_row.get('qr_payload') if pay_row else None,
                        'order_qr_svg': generate_qr_svg(existing_order['qr_token'], 'ORD') if existing_order.get('qr_token') else None,
                        'transaction_ref': pay_row.get('transaction_ref', '') if pay_row else '',
                    }
                )

        address_snap = None
        if d.get('address_id'):
            addr = query_one('SELECT * FROM addresses WHERE id = ? AND user_id = ?', (int(d['address_id']), user_id))
            if addr:
                address_snap = {k: addr.get(k, '') for k in ('recipient_name', 'phone', 'street', 'city', 'state', 'postal_code', 'instructions')}
        elif d.get('address_override'):
            ov = d['address_override']
            if all(ov.get(k) for k in ('recipient_name', 'phone', 'street', 'city', 'postal_code')):
                address_snap = ov

        if not address_snap:
            return Response({'error': 'Please select or enter a valid delivery address.'}, status=status.HTTP_400_BAD_REQUEST)

        cart_id = get_or_create_cart(user_id)
        coupon_code = d.get('coupon_code') or ''
        cart_summary = build_cart_response(user_id, coupon_code)
        if not cart_summary['items']:
            return Response({'error': 'Your shopping cart is empty.'}, status=status.HTTP_400_BAD_REQUEST)
        if coupon_code and cart_summary.get('coupon_error'):
            return Response({'error': cart_summary['coupon_error']}, status=status.HTTP_400_BAD_REQUEST)

        cfg = get_website_settings()
        order_number = f"HB-{datetime.now(timezone.utc).year}-{secrets.randbelow(89999) + 10000}"
        txn_ref = f"TXN-{int(datetime.now(timezone.utc).timestamp() * 1000)}-{secrets.randbelow(8999) + 1000}"
        payment_method = d['payment_method']
        qr_payload = (
            f"upi://pay?pa=harvestbasket@upi&pn={quote(cfg['shop_name'])}&am={cart_summary['total_amount']:.2f}&cu=INR&tn={order_number}"
            if payment_method in ('QR', 'UPI')
            else None
        )

        try:
            with db_transaction() as conn:
                for item in cart_summary['items']:
                    fresh = conn.execute('SELECT stock, is_available, name FROM food_products WHERE id = ?', (item['product_id'],)).fetchone()
                    if not fresh or not fresh['is_available'] or int(fresh['stock']) < int(item['quantity']):
                        raise ValueError(f"Insufficient stock for {item['name']}. Available: {fresh['stock'] if fresh else 0}.")

                cur = conn.execute(
                    '''
                    INSERT INTO orders (
                        order_number, user_id, address_snapshot_json, subtotal, discount_amount,
                        coupon_code, taxable_amount, gst_rate, gst_amount, delivery_fee, total_amount,
                        payment_method, payment_status, order_status, delivery_status, notes, idempotency_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', 'PLACED', 'Unassigned', ?, ?)
                    ''',
                    (
                        order_number,
                        user_id,
                        json.dumps(address_snap),
                        cart_summary['subtotal'],
                        cart_summary['discount_amount'],
                        cart_summary['applied_coupon']['code'] if cart_summary['applied_coupon'] else None,
                        cart_summary['taxable_amount'],
                        cart_summary['gst_rate'],
                        cart_summary['gst_amount'],
                        cart_summary['delivery_fee'],
                        cart_summary['total_amount'],
                        payment_method,
                        d.get('notes') or '',
                        clean_idem,
                    ),
                )
                created_order_id = int(cur.lastrowid)
                order_qr_token = sign_qr_token('order', str(created_order_id))
                conn.execute('UPDATE orders SET qr_token = ? WHERE id = ?', (order_qr_token, created_order_id))
                conn.execute(
                    'INSERT OR IGNORE INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?)',
                    ('order', str(created_order_id), order_qr_token, f'/?scan_qr={quote(order_qr_token)}'),
                )

                for item in cart_summary['items']:
                    conn.execute(
                        '''
                        INSERT INTO order_items (order_id, product_id, product_name, product_image, unit_price, quantity, line_total)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ''',
                        (created_order_id, item['product_id'], item['name'], item['image_url'], item['price'], item['quantity'], item['line_total']),
                    )
                    conn.execute(
                        '''
                        UPDATE food_products
                        SET stock = stock - ?,
                            sales_count = sales_count + ?,
                            is_available = CASE WHEN stock - ? <= 0 THEN 0 ELSE is_available END,
                            updated_at = datetime('now')
                        WHERE id = ?
                        ''',
                        (item['quantity'], item['quantity'], item['quantity'], item['product_id']),
                    )

                if cart_summary['applied_coupon']:
                    c_row = conn.execute('SELECT id FROM coupons WHERE code = ?', (cart_summary['applied_coupon']['code'],)).fetchone()
                    conn.execute('UPDATE coupons SET used_count = used_count + 1 WHERE id = ?', (c_row['id'],))
                    conn.execute(
                        'INSERT INTO coupon_usages (coupon_id, user_id, order_id, discount_applied) VALUES (?, ?, ?, ?)',
                        (c_row['id'], user_id, created_order_id, cart_summary['discount_amount']),
                    )

                conn.execute(
                    '''
                    INSERT INTO payments (order_id, user_id, method, amount, status, transaction_ref, qr_payload, provider_verified, idempotency_key, receipt_number)
                    VALUES (?, ?, ?, ?, 'PENDING', ?, ?, 0, ?, ?)
                    ''',
                    (created_order_id, user_id, payment_method, cart_summary['total_amount'], txn_ref, qr_payload, clean_idem, f'RCPT-{order_number}'),
                )
                conn.execute(
                    'INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)',
                    (created_order_id, 'PLACED', f'Order placed via {payment_method}', user_id),
                )

                prior_orders = conn.execute('SELECT COUNT(*) as c FROM orders WHERE user_id = ? AND id != ?', (user_id, created_order_id)).fetchone()['c']
                if int(prior_orders) == 0:
                    ref_row = conn.execute(
                        "SELECT id, referrer_user_id FROM referrals WHERE referred_user_id = ? AND status = 'REGISTERED' LIMIT 1",
                        (user_id,),
                    ).fetchone()
                    if ref_row:
                        conn.execute("UPDATE referrals SET status = 'FIRST_ORDER_COMPLETED', reward_amount = 50 WHERE id = ?", (ref_row['id'],))
                        conn.execute('UPDATE users SET reward_points = reward_points + 50 WHERE id = ?', (ref_row['referrer_user_id'],))

                invoice_data = {
                    'invoice_number': f'INV-{order_number}',
                    'order_number': order_number,
                    'issued_at': datetime.now(timezone.utc).isoformat(),
                    'shop_name': cfg['shop_name'],
                    'shop_address': cfg['shop_address'],
                    'support_phone': cfg['support_phone'],
                    'support_email': cfg['support_email'],
                    'customer_name': request.user.full_name,
                    'customer_email': request.user.email,
                    'address': {**address_snap, 'state': address_snap.get('state') or 'Karnataka'},
                    'items': [{'name': i['name'], 'quantity': i['quantity'], 'unit_price': i['price'], 'line_total': i['line_total']} for i in cart_summary['items']],
                    'subtotal': cart_summary['subtotal'],
                    'discount_amount': cart_summary['discount_amount'],
                    'taxable_amount': cart_summary['taxable_amount'],
                    'gst_rate': cart_summary['gst_rate'],
                    'gst_amount': cart_summary['gst_amount'],
                    'delivery_fee': cart_summary['delivery_fee'],
                    'total_amount': cart_summary['total_amount'],
                    'payment_method': payment_method,
                    'payment_status': 'PENDING',
                }
                conn.execute('INSERT INTO invoices (invoice_number, order_id, data_json) VALUES (?, ?, ?)', (invoice_data['invoice_number'], created_order_id, json.dumps(invoice_data)))
                conn.execute('DELETE FROM cart_items WHERE cart_id = ?', (cart_id,))
        except ValueError as err:
            return Response({'error': str(err)}, status=status.HTTP_400_BAD_REQUEST)

        for item in cart_summary['items']:
            check_low_stock_alert(int(item['product_id']))

        items_summary = ', '.join(f"{it['name']} x{it['quantity']}" for it in cart_summary['items'])
        dispatch_multi_channel_notification(
            user_id=user_id,
            email=request.user.email,
            phone=request.user.phone,
            title=f'Order Confirmation — {order_number}',
            message=f"Thank you {request.user.full_name}! Order {order_number} ({items_summary}) totaling ₹{cart_summary['total_amount']:.2f} via {payment_method} is placed.",
            category='order',
            related_order_id=created_order_id,
            qr_summary=order_qr_token,
        )

        return Response(
            {
                'order': hydrate_order(created_order_id),
                'qr_svg': generate_payment_qr_svg(qr_payload) if qr_payload else None,
                'qr_payload': qr_payload,
                'order_qr_token': order_qr_token,
                'order_qr_svg': generate_qr_svg(order_qr_token, 'ORD'),
                'transaction_ref': txn_ref,
            },
            status=status.HTTP_201_CREATED,
        )


class OrderDetailView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request, order_id: int):
        order = hydrate_order(order_id)
        if not order:
            return Response({'error': 'Order not found.'}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role != 'admin' and int(order['user_id']) != request.user.id and order.get('delivery_staff_id') != request.user.id:
            return Response({'error': 'Not authorized to view this order.'}, status=status.HTTP_403_FORBIDDEN)
        return Response(order)


class OrderCancelView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request, order_id: int):
        order = query_one('SELECT * FROM orders WHERE id = ?', (order_id,))
        if not order:
            return Response({'error': 'Order not found.'}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role != 'admin' and int(order['user_id']) != request.user.id:
            return Response({'error': 'Not authorized to cancel this order.'}, status=status.HTTP_403_FORBIDDEN)
        if order['order_status'] in ('OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED'):
            return Response({'error': f"Order cannot be cancelled once it is {order['order_status'].replace('_', ' ')}."}, status=status.HTTP_400_BAD_REQUEST)

        items = query_all('SELECT product_id, quantity FROM order_items WHERE order_id = ?', (order_id,))
        next_pay = 'REFUNDED' if order['payment_status'] == 'PAID' else order['payment_status']
        with db_transaction() as conn:
            conn.execute("UPDATE orders SET order_status = 'CANCELLED', payment_status = ?, updated_at = datetime('now') WHERE id = ?", (next_pay, order_id))
            conn.execute("UPDATE payments SET status = ?, updated_at = datetime('now') WHERE order_id = ?", (next_pay, order_id))
            for it in items:
                conn.execute("UPDATE food_products SET stock = stock + ?, is_available = 1, updated_at = datetime('now') WHERE id = ?", (it['quantity'], it['product_id']))
            conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (order_id, 'CANCELLED', 'Order cancelled and stock restored', request.user.id))

        owner = query_one('SELECT email, phone FROM users WHERE id = ?', (order['user_id'],))
        dispatch_multi_channel_notification(
            user_id=int(order['user_id']),
            email=owner.get('email') if owner else None,
            phone=owner.get('phone') if owner else None,
            title=f"Order {order['order_number']} Cancelled",
            message='Your order was cancelled and refund has been initiated.' if order['payment_status'] == 'PAID' else 'Your order has been cancelled.',
            category='order',
            related_order_id=order_id,
        )
        return Response(hydrate_order(order_id))


# ---------------- SCHEDULING ----------------
class SchedulingSlotsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        date_str = str(request.query_params.get('date') or datetime.now(timezone.utc).strftime('%Y-%m-%d'))[:10]
        slots = query_all('SELECT * FROM slot_capacities')
        out = []
        for s in slots:
            booked = int(query_one("SELECT COUNT(*) as c FROM scheduled_orders WHERE scheduled_date = ? AND meal_slot = ? AND status NOT IN ('CANCELLED')", (date_str, s['meal_slot']))['c'])
            rem = max(0, int(s['max_orders']) - booked)
            out.append({**s, 'date': date_str, 'booked_count': booked, 'remaining': rem, 'available': rem > 0})
        return Response(out)


class ScheduledOrderListCreateView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        rows = query_all('SELECT * FROM scheduled_orders WHERE user_id = ? ORDER BY scheduled_date ASC, id DESC', (request.user.id,))
        return Response([{**r, 'items': json.loads(str(r.get('items_json') or '[]')), 'address': json.loads(str(r.get('address_snapshot_json') or '{}'))} for r in rows])

    def post(self, request):
        ser = ScheduledOrderCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Valid meal slot and scheduled date are required.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        if d['scheduled_date'] < today:
            return Response({'error': 'Scheduled date cannot be in the past.'}, status=status.HTTP_400_BAD_REQUEST)

        slot_meta = query_one('SELECT * FROM slot_capacities WHERE meal_slot = ?', (d['meal_slot'],))
        if not slot_meta:
            return Response({'error': 'Meal slot not configured.'}, status=status.HTTP_400_BAD_REQUEST)
        booked = int(query_one("SELECT COUNT(*) as c FROM scheduled_orders WHERE scheduled_date = ? AND meal_slot = ? AND status NOT IN ('CANCELLED')", (d['scheduled_date'], d['meal_slot']))['c'])
        if booked >= int(slot_meta['max_orders']):
            return Response({'error': f"{d['meal_slot']} delivery capacity is full for {d['scheduled_date']}."}, status=status.HTTP_409_CONFLICT)

        address_snap = None
        if d.get('address_id'):
            addr = query_one('SELECT * FROM addresses WHERE id = ? AND user_id = ?', (int(d['address_id']), request.user.id))
            if addr:
                address_snap = {k: addr.get(k, '') for k in ('recipient_name', 'phone', 'street', 'city', 'state', 'postal_code')}
        elif d.get('address_override') and d['address_override'].get('street'):
            address_snap = d['address_override']
        if not address_snap:
            fb = query_one('SELECT * FROM addresses WHERE user_id = ? ORDER BY is_default DESC LIMIT 1', (request.user.id,))
            if fb:
                address_snap = {k: fb.get(k, '') for k in ('recipient_name', 'phone', 'street', 'city', 'state', 'postal_code')}
        if not address_snap:
            return Response({'error': 'Please save or enter a delivery address first.'}, status=status.HTTP_400_BAD_REQUEST)

        resolved_items = []
        if d.get('items'):
            for it in d['items']:
                p = query_one('SELECT id, name, price, image_url, stock, is_available FROM food_products WHERE id = ?', (int(it['product_id']),))
                qty = max(1, int(it.get('quantity') or 1))
                if not p or not p['is_available'] or int(p['stock']) < qty:
                    return Response({'error': 'Dish unavailable or insufficient stock for scheduling.'}, status=status.HTTP_400_BAD_REQUEST)
                resolved_items.append({'product_id': p['id'], 'name': p['name'], 'price': p['price'], 'quantity': qty, 'image_url': p['image_url']})
        else:
            cart_row = query_one('SELECT id FROM carts WHERE user_id = ?', (request.user.id,))
            if cart_row:
                c_items = query_all(
                    'SELECT ci.quantity, p.id as product_id, p.name, p.price, p.image_url, p.stock, p.is_available FROM cart_items ci JOIN food_products p ON p.id = ci.product_id WHERE ci.cart_id = ?',
                    (cart_row['id'],),
                )
                for ci in c_items:
                    if not ci['is_available'] or int(ci['stock']) < int(ci['quantity']):
                        return Response({'error': f"{ci['name']} does not have enough stock for scheduling."}, status=status.HTTP_400_BAD_REQUEST)
                    resolved_items.append({'product_id': ci['product_id'], 'name': ci['name'], 'price': ci['price'], 'quantity': ci['quantity'], 'image_url': ci['image_url']})
                if resolved_items:
                    execute_write('DELETE FROM cart_items WHERE cart_id = ?', (cart_row['id'],))

        if not resolved_items:
            return Response({'error': 'Add dishes to your basket before scheduling an order.'}, status=status.HTTP_400_BAD_REQUEST)

        subtotal = sum(float(i['price']) * int(i['quantity']) for i in resolved_items)
        total_amount = round(subtotal * 1.05 + (0 if subtotal >= 499 else 35), 2)
        sched_id = execute_write(
            '''
            INSERT INTO scheduled_orders (
                user_id, meal_slot, scheduled_date, time_window, recurrence, custom_days,
                status, items_json, address_snapshot_json, payment_method, total_amount
            ) VALUES (?, ?, ?, ?, ?, ?, 'SCHEDULED', ?, ?, ?, ?)
            ''',
            (
                request.user.id,
                d['meal_slot'],
                d['scheduled_date'],
                slot_meta['time_window'],
                d['recurrence'],
                d.get('custom_days', ''),
                json.dumps(resolved_items),
                json.dumps(address_snap),
                d.get('payment_method', 'UPI'),
                total_amount,
            ),
        )
        dispatch_multi_channel_notification(
            user_id=request.user.id,
            email=request.user.email,
            phone=request.user.phone,
            title=f"Scheduled {d['meal_slot']} Confirmed",
            message=f"Your {d['recurrence']} {d['meal_slot']} order for {d['scheduled_date']} ({slot_meta['time_window']}) totaling ₹{total_amount:.2f} is scheduled.",
            category='scheduled',
        )
        created = query_one('SELECT * FROM scheduled_orders WHERE id = ?', (sched_id,))
        return Response({**created, 'items': resolved_items, 'address': address_snap}, status=status.HTTP_201_CREATED)


class ScheduledOrderDetailView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def put(self, request, sched_id: int):
        existing = query_one('SELECT * FROM scheduled_orders WHERE id = ?', (sched_id,))
        if not existing or (request.user.role != 'admin' and int(existing['user_id']) != request.user.id):
            return Response({'error': 'Scheduled order not found.'}, status=status.HTTP_404_NOT_FOUND)
        if existing['status'] in ('DISPATCHED', 'CANCELLED'):
            return Response({'error': 'This scheduled order can no longer be modified.'}, status=status.HTTP_400_BAD_REQUEST)
        meal_slot = request.data.get('meal_slot')
        next_slot = meal_slot or existing['meal_slot']
        slot_meta = query_one('SELECT time_window FROM slot_capacities WHERE meal_slot = ?', (next_slot,))
        st = request.data.get('status')
        execute_write(
            '''
            UPDATE scheduled_orders
            SET meal_slot = COALESCE(?, meal_slot),
                time_window = COALESCE(?, time_window),
                scheduled_date = COALESCE(?, scheduled_date),
                recurrence = COALESCE(?, recurrence),
                status = COALESCE(?, status)
            WHERE id = ?
            ''',
            (
                meal_slot,
                slot_meta['time_window'] if slot_meta else None,
                request.data.get('scheduled_date'),
                request.data.get('recurrence'),
                st if st in ('SCHEDULED', 'PAUSED') else None,
                sched_id,
            ),
        )
        return Response({'ok': True})

    def delete(self, request, sched_id: int):
        existing = query_one('SELECT * FROM scheduled_orders WHERE id = ?', (sched_id,))
        if not existing or (request.user.role != 'admin' and int(existing['user_id']) != request.user.id):
            return Response({'error': 'Scheduled order not found.'}, status=status.HTTP_404_NOT_FOUND)
        if existing['status'] == 'DISPATCHED':
            return Response({'error': 'Already dispatched scheduled order cannot be cancelled here.'}, status=status.HTTP_400_BAD_REQUEST)
        execute_write("UPDATE scheduled_orders SET status = 'CANCELLED' WHERE id = ?", (sched_id,))
        return Response({'ok': True})


# ---------------- PAYMENTS, RAZORPAY & PDF INVOICES/RECEIPTS ----------------
class PaymentQrView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request, order_id: int):
        payment = query_one('SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (order_id,))
        if not payment or (request.user.role != 'admin' and int(payment['user_id']) != request.user.id):
            return Response({'error': 'Payment record not found.'}, status=status.HTTP_404_NOT_FOUND)
        payload = payment.get('qr_payload') or f"upi://pay?pa=harvestbasket@upi&am={payment['amount']}&tn={payment['transaction_ref']}"
        return Response({'transaction_ref': payment['transaction_ref'], 'qr_payload': payload, 'qr_svg': generate_payment_qr_svg(payload)})


class PaymentVerifyView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        order_id = int(request.data.get('order_id') or 0)
        txn_ref = request.data.get('transaction_ref')
        utr = str(request.data.get('provider_utr') or '').strip()
        order = query_one('SELECT * FROM orders WHERE id = ?', (order_id,))
        if not order or (request.user.role != 'admin' and int(order['user_id']) != request.user.id):
            return Response({'error': 'Order not found.'}, status=status.HTTP_404_NOT_FOUND)
        payment = query_one('SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (order_id,))
        if not payment:
            return Response({'error': 'Payment record missing.'}, status=status.HTTP_404_NOT_FOUND)
        if order['payment_method'] == 'COD' and request.user.role == 'customer':
            return Response({'error': 'Cash on Delivery payments are collected and verified by delivery staff or admin.'}, status=status.HTTP_400_BAD_REQUEST)
        if txn_ref and txn_ref != payment['transaction_ref']:
            return Response({'error': 'Transaction reference mismatch.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(utr) < 6:
            return Response({'error': 'Enter the 6+ character UPI UTR / Bank Reference ID returned by your payment app to verify.'}, status=status.HTTP_400_BAD_REQUEST)

        verified_ref = f"{payment['transaction_ref']} [UTR:{utr.upper()}]"
        with db_transaction() as conn:
            conn.execute("UPDATE payments SET status = 'PAID', provider_verified = 1, transaction_ref = ?, updated_at = datetime('now') WHERE id = ?", (verified_ref, payment['id']))
            conn.execute("UPDATE orders SET payment_status = 'PAID', order_status = CASE WHEN order_status = 'PLACED' THEN 'CONFIRMED' ELSE order_status END, updated_at = datetime('now') WHERE id = ?", (order_id,))
            conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (order_id, 'CONFIRMED', f'Payment verified (Ref: {utr.upper()})', request.user.id))
        return Response(hydrate_order(order_id))


class RazorpayCreateOrderView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        order_id = int(request.data.get('order_id') or 0)
        order = query_one('SELECT id, order_number, user_id, total_amount, payment_status FROM orders WHERE id = ?', (order_id,))
        if not order or (request.user.role != 'admin' and int(order['user_id']) != request.user.id):
            return Response({'error': 'Order not found.'}, status=status.HTTP_404_NOT_FOUND)
        gw_order_id = f"order_rzp_{order['id']}_{str(int(datetime.now(timezone.utc).timestamp() * 1000))[-6:]}"
        execute_write('UPDATE payments SET gateway_order_id = ? WHERE order_id = ?', (gw_order_id, order['id']))
        is_live = bool(os.environ.get('RAZORPAY_KEY_ID') and os.environ.get('RAZORPAY_KEY_SECRET'))
        sbx_pid = f"pay_sbx_{secrets.token_hex(6)}"
        sbx_sig = None if is_live else hmac.new(get_razorpay_secret().encode('utf-8'), f'{gw_order_id}|{sbx_pid}'.encode('utf-8'), hashlib.sha256).hexdigest()
        return Response(
            {
                'mode': 'live' if is_live else 'sandbox',
                'key_id': os.environ.get('RAZORPAY_KEY_ID') or 'rzp_test_harvestbasket_sandbox',
                'gateway_order_id': gw_order_id,
                'amount_paise': round(float(order['total_amount']) * 100),
                'currency': 'INR',
                'order_number': order['order_number'],
                'sandbox_payment_preview': None if is_live else {'gateway_payment_id': sbx_pid, 'gateway_signature': sbx_sig},
            }
        )


class RazorpayVerifyView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        order_id = int(request.data.get('order_id') or 0)
        gw_order_id = str(request.data.get('gateway_order_id') or '')
        gw_payment_id = str(request.data.get('gateway_payment_id') or '')
        gw_signature = str(request.data.get('gateway_signature') or '').strip()
        channel_label = request.data.get('channel_label')

        order = query_one('SELECT * FROM orders WHERE id = ?', (order_id,))
        if not order or (request.user.role != 'admin' and int(order['user_id']) != request.user.id):
            return Response({'error': 'Order not found.'}, status=status.HTTP_404_NOT_FOUND)
        if not gw_order_id or not gw_payment_id or not gw_signature:
            return Response({'error': 'Complete Razorpay gateway verification fields are required.'}, status=status.HTTP_400_BAD_REQUEST)

        expected = hmac.new(get_razorpay_secret().encode('utf-8'), f'{gw_order_id}|{gw_payment_id}'.encode('utf-8'), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(gw_signature, expected):
            return Response({'error': 'Payment signature verification failed.'}, status=status.HTTP_400_BAD_REQUEST)

        rcpt = f"RCPT-{order['order_number']}"
        txn_label = f"{gw_payment_id}{f' [{channel_label}]' if channel_label else ''}"
        with db_transaction() as conn:
            conn.execute(
                '''
                UPDATE payments
                SET status = 'PAID', provider_verified = 1, gateway_order_id = ?, gateway_payment_id = ?,
                    gateway_signature = ?, receipt_number = ?, transaction_ref = ?, updated_at = datetime('now')
                WHERE order_id = ?
                ''',
                (gw_order_id, gw_payment_id, gw_signature, rcpt, txn_label, order['id']),
            )
            conn.execute("UPDATE orders SET payment_status = 'PAID', order_status = CASE WHEN order_status = 'PLACED' THEN 'CONFIRMED' ELSE order_status END, updated_at = datetime('now') WHERE id = ?", (order['id'],))
            conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (order['id'], 'CONFIRMED', f'Gateway payment verified ({gw_payment_id})', request.user.id))
        return Response({'ok': True, 'receipt_number': rcpt, 'payment_status': 'PAID'})


class RazorpayWebhookView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        sig = str(request.META.get('HTTP_X_RAZORPAY_SIGNATURE') or '')
        raw_body = json.dumps(request.data or {}, separators=(',', ':'))
        expected = hmac.new(get_razorpay_webhook_secret().encode('utf-8'), raw_body.encode('utf-8'), hashlib.sha256).hexdigest()
        if not sig or not hmac.compare_digest(sig, expected):
            return Response({'error': 'Invalid webhook signature.'}, status=status.HTTP_401_UNAUTHORIZED)
        gw_order_id = request.data.get('gateway_order_id')
        event = request.data.get('event')
        if not gw_order_id:
            return Response({'error': 'gateway_order_id missing.'}, status=status.HTTP_400_BAD_REQUEST)
        payment = query_one('SELECT id, order_id, status FROM payments WHERE gateway_order_id = ?', (gw_order_id,))
        if not payment:
            return Response({'error': 'Matching gateway payment not found.'}, status=status.HTTP_404_NOT_FOUND)
        if event == 'payment.captured' and payment['status'] != 'PAID':
            execute_write("UPDATE payments SET status = 'PAID', provider_verified = 1, updated_at = datetime('now') WHERE id = ?", (payment['id'],))
            execute_write("UPDATE orders SET payment_status = 'PAID', order_status = CASE WHEN order_status = 'PLACED' THEN 'CONFIRMED' ELSE order_status END WHERE id = ?", (payment['order_id'],))
        elif event == 'payment.failed':
            execute_write("UPDATE payments SET status = 'FAILED', updated_at = datetime('now') WHERE id = ?", (payment['id'],))
            execute_write("UPDATE orders SET payment_status = 'FAILED' WHERE id = ?", (payment['order_id'],))
        elif event == 'refund.processed':
            execute_write("UPDATE payments SET status = 'REFUNDED', updated_at = datetime('now') WHERE id = ?", (payment['id'],))
            execute_write("UPDATE orders SET payment_status = 'REFUNDED' WHERE id = ?", (payment['order_id'],))
        return Response({'ok': True, 'processed_event': event or 'unknown'})


class PaymentHistoryView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        return Response(
            query_all(
                'SELECT p.*, o.order_number, o.order_status FROM payments p JOIN orders o ON o.id = p.order_id WHERE p.user_id = ? ORDER BY p.id DESC',
                (request.user.id,),
            )
        )


class PaymentReceiptPdfView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request, payment_id: int):
        row = query_one(
            '''
            SELECT p.*, o.order_number, u.full_name as customer_name, u.email as customer_email
            FROM payments p JOIN orders o ON o.id = p.order_id JOIN users u ON u.id = p.user_id
            WHERE p.id = ?
            ''',
            (payment_id,),
        )
        if not row or (request.user.role != 'admin' and int(row['user_id']) != request.user.id):
            return Response({'error': 'Not authorized to download this receipt.'}, status=status.HTTP_403_FORBIDDEN)
        cfg = get_website_settings()
        rcpt = row.get('receipt_number') or f"RCPT-{row['order_number']}"
        pdf_bytes = generate_payment_receipt_pdf_bytes({**row, 'receipt_number': rcpt, 'paid_at': row['updated_at'], 'shop_name': cfg['shop_name']})
        resp = HttpResponse(pdf_bytes, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="{rcpt}.pdf"'
        return resp


class InvoiceJsonView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request, order_id: int):
        order = query_one('SELECT user_id FROM orders WHERE id = ?', (order_id,))
        if not order or (request.user.role != 'admin' and int(order['user_id']) != request.user.id):
            return Response({'error': 'Not authorized to access this invoice.'}, status=status.HTTP_403_FORBIDDEN)
        inv = query_one('SELECT * FROM invoices WHERE order_id = ?', (order_id,))
        if not inv:
            return Response({'error': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response({**inv, 'data': json.loads(inv['data_json'])})


class InvoicePdfView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request, order_id: int):
        order = query_one('SELECT user_id, payment_status FROM orders WHERE id = ?', (order_id,))
        if not order or (request.user.role != 'admin' and int(order['user_id']) != request.user.id):
            return Response({'error': 'Not authorized to download this invoice.'}, status=status.HTTP_403_FORBIDDEN)
        inv = query_one('SELECT * FROM invoices WHERE order_id = ?', (order_id,))
        if not inv:
            return Response({'error': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)
        cfg = get_website_settings()
        data = {
            **json.loads(inv['data_json']),
            'shop_name': cfg['shop_name'],
            'shop_address': cfg['shop_address'],
            'support_phone': cfg['support_phone'],
            'support_email': cfg['support_email'],
            'payment_status': order['payment_status'],
        }
        pdf_bytes = generate_invoice_pdf_bytes(data)
        resp = HttpResponse(pdf_bytes, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="{inv["invoice_number"]}.pdf"'
        return resp


# ---------------- QR CODE ENDPOINTS ----------------
class QrOrderView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request, order_id: int):
        order = query_one('SELECT id, order_number, user_id, delivery_staff_id, order_status, payment_status, total_amount, qr_token FROM orders WHERE id = ?', (order_id,))
        if not order:
            return Response({'error': 'Order not found.'}, status=status.HTTP_404_NOT_FOUND)
        if request.user.role != 'admin' and int(order['user_id']) != request.user.id and order.get('delivery_staff_id') != request.user.id:
            return Response({'error': 'Not authorized to access this order QR code.'}, status=status.HTTP_403_FORBIDDEN)
        token = order['qr_token'] if (order.get('qr_token') or '').startswith('HBQR-ORDER-') else sign_qr_token('order', str(order['id']))
        if order.get('qr_token') != token:
            execute_write('UPDATE orders SET qr_token = ? WHERE id = ?', (token, order['id']))
        payload_url = f'/?scan_qr={quote(token)}'
        execute_write('INSERT OR IGNORE INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?)', ('order', str(order['id']), token, payload_url))
        return Response(
            {
                'order_id': order['id'],
                'order_number': order['order_number'],
                'order_status': order['order_status'],
                'payment_status': order['payment_status'],
                'total_amount': order['total_amount'],
                'qr_token': token,
                'payload_url': payload_url,
                'qr_svg': generate_qr_svg(token, 'ORD'),
            }
        )


class QrMenuView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request):
        rest = query_one('SELECT id, name, address FROM restaurants ORDER BY id ASC LIMIT 1')
        token = sign_qr_token('menu', 'main')
        payload_url = f'/?menu=qr&token={quote(token)}'
        execute_write('INSERT OR IGNORE INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?)', ('menu', 'main-menu', token, payload_url))
        return Response(
            {
                'code_type': 'menu',
                'restaurant_name': rest['name'] if rest else 'HarvestBasket Kitchen',
                'address': rest['address'] if rest else '',
                'qr_token': token,
                'payload_url': payload_url,
                'qr_svg': generate_qr_svg(payload_url, 'MENU'),
            }
        )


class QrTableView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request, table_number: int):
        t_num = max(1, min(50, int(table_number or 1)))
        token = sign_qr_token('table', f'table_{t_num}')
        payload_url = f'/?table={t_num}&token={quote(token)}'
        execute_write('INSERT OR IGNORE INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?)', ('table', f'table-{t_num}', token, payload_url))
        return Response({'code_type': 'table', 'table_number': t_num, 'qr_token': token, 'payload_url': payload_url, 'qr_svg': generate_qr_svg(payload_url, f'T{t_num}')})


class QrScanView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        raw = str(request.data.get('qr_token') or '').strip()
        if not raw:
            return Response({'error': 'QR token is required.'}, status=status.HTTP_400_BAD_REQUEST)
        verified = verify_qr_token(raw)
        if not verified:
            stored = query_one('SELECT * FROM qr_codes WHERE token_hash = ?', (raw,))
            if not stored:
                return Response({'error': 'Invalid or tampered QR code. Verification failed.'}, status=status.HTTP_403_FORBIDDEN)
            verified = {'codeType': stored['code_type'], 'referenceId': stored['reference_id']}
        execute_write("UPDATE qr_codes SET scan_count = scan_count + 1, last_scanned_at = datetime('now') WHERE token_hash = ?", (raw,))

        if verified['codeType'] == 'order':
            ord_row = query_one(
                'SELECT id, order_number, user_id, delivery_staff_id, order_status, payment_status, delivery_status, total_amount, created_at FROM orders WHERE id = ?',
                (int(verified['referenceId']),),
            )
            if not ord_row:
                return Response({'error': 'Order record not found.'}, status=status.HTTP_404_NOT_FOUND)
            can_full = bool(request.user and (request.user.role == 'admin' or int(ord_row['user_id']) == request.user.id or ord_row.get('delivery_staff_id') == request.user.id))
            items = query_all('SELECT product_name, quantity, line_total FROM order_items WHERE order_id = ?', (ord_row['id'],)) if can_full else []
            return Response(
                {
                    'verified': True,
                    'code_type': 'order',
                    'authorized_full_view': can_full,
                    'order': {
                        'id': ord_row['id'],
                        'order_number': ord_row['order_number'],
                        'order_status': ord_row['order_status'],
                        'payment_status': ord_row['payment_status'],
                        'delivery_status': ord_row['delivery_status'],
                        'total_amount': ord_row['total_amount'],
                        'created_at': ord_row['created_at'],
                        'items': items,
                    },
                }
            )
        return Response(
            {
                'verified': True,
                'code_type': verified['codeType'],
                'reference_id': verified['referenceId'],
                'message': f"Verified dining {verified['referenceId'].replace('_', ' ')} for table ordering." if verified['codeType'] == 'table' else 'Verified HarvestBasket live restaurant menu QR.',
            }
        )


# ---------------- NOTIFICATIONS, REVIEWS, REFERRALS & SOCIAL SHARE ----------------
class NotificationsListView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        return Response(query_all('SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 40', (request.user.id,)))


class NotificationsMarkReadView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        execute_write('UPDATE notifications SET is_read = 1 WHERE user_id = ?', (request.user.id,))
        return Response({'ok': True})


class NotificationPreferencesView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        p = get_or_create_notification_prefs(request.user.id)
        return Response({k: bool(p[k]) for k in ('email_enabled', 'sms_enabled', 'whatsapp_enabled', 'push_enabled', 'marketing_consent')})

    def put(self, request):
        d = request.data
        execute_write(
            '''
            INSERT INTO notification_preferences (user_id, email_enabled, sms_enabled, whatsapp_enabled, push_enabled, marketing_consent, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(user_id) DO UPDATE SET
                email_enabled = excluded.email_enabled, sms_enabled = excluded.sms_enabled,
                whatsapp_enabled = excluded.whatsapp_enabled, push_enabled = excluded.push_enabled,
                marketing_consent = excluded.marketing_consent, updated_at = datetime('now')
            ''',
            (
                request.user.id,
                0 if d.get('email_enabled') is False else 1,
                0 if d.get('sms_enabled') is False else 1,
                0 if d.get('whatsapp_enabled') is False else 1,
                0 if d.get('push_enabled') is False else 1,
                1 if d.get('marketing_consent') else 0,
            ),
        )
        return Response({'ok': True})


class NotificationLogsView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        if request.user.role == 'admin':
            return Response(query_all('SELECT l.*, u.full_name as user_name FROM notification_dispatch_logs l LEFT JOIN users u ON u.id = l.user_id ORDER BY l.id DESC LIMIT 100'))
        return Response(query_all('SELECT * FROM notification_dispatch_logs WHERE user_id = ? ORDER BY id DESC LIMIT 40', (request.user.id,)))


class ReviewCreateView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        ser = ReviewCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Please write a short review comment.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        prod_id = d['product_id']
        purchased = query_one(
            "SELECT o.id FROM orders o JOIN order_items oi ON oi.order_id = o.id WHERE o.user_id = ? AND oi.product_id = ? AND o.order_status != 'CANCELLED' LIMIT 1",
            (request.user.id, prod_id),
        )
        if not purchased and request.user.role != 'admin':
            return Response({'error': 'Only customers who have ordered this dish can leave a verified review.'}, status=status.HTTP_403_FORBIDDEN)
        if query_one('SELECT id FROM product_reviews WHERE product_id = ? AND user_id = ?', (prod_id, request.user.id)):
            return Response({'error': 'You have already reviewed this dish.'}, status=status.HTTP_409_CONFLICT)

        photo_url = d.get('photo_url')
        safe_photo = photo_url.strip() if isinstance(photo_url, str) and photo_url.startswith('/media/reviews/') else None
        execute_write(
            "INSERT INTO product_reviews (product_id, user_id, order_id, rating, comment, photo_url, moderation_status) VALUES (?, ?, ?, ?, ?, ?, 'approved')",
            (prod_id, request.user.id, purchased['id'] if purchased else None, d['rating'], d['comment'].strip(), safe_photo),
        )
        stats = query_one('SELECT AVG(rating) as avg_r, COUNT(*) as cnt FROM product_reviews WHERE product_id = ? AND is_approved = 1', (prod_id,))
        execute_write('UPDATE food_products SET rating = ?, review_count = ? WHERE id = ?', (round(float(stats['avg_r'] or 4.5), 1), int(stats['cnt']), prod_id))
        return Response({'ok': True}, status=status.HTTP_201_CREATED)


class ReviewUploadPhotoView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        data_url = request.data.get('data_url')
        filename = request.data.get('filename') or 'review_photo'
        if not data_url:
            return Response({'error': 'Photo file is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            saved = save_base64_upload(
                data_url,
                filename,
                settings.MEDIA_ROOT / 'reviews',
                '/media/reviews',
                {'image/png': 'png', 'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/webp': 'webp'},
            )
            return Response({'photo_url': saved['url']})
        except ValueError as err:
            return Response({'error': str(err)}, status=status.HTTP_400_BAD_REQUEST)


class ReviewReportView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request, review_id: int):
        reason = str(request.data.get('reason') or '').strip() or 'Customer flagged'
        execute_write(
            '''
            UPDATE product_reviews
            SET reported_count = reported_count + 1,
                report_reason = COALESCE(?, report_reason),
                moderation_status = 'flagged'
            WHERE id = ?
            ''',
            (reason, review_id),
        )
        return Response({'ok': True})


class ReferralsView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        user_row = query_one('SELECT id, full_name, referral_code, reward_points FROM users WHERE id = ?', (request.user.id,))
        code = user_row.get('referral_code')
        if not code:
            prefix = (''.join(ch for ch in str(user_row['full_name']).upper() if ch.isalpha()) or 'HB')[:4]
            code = f"{prefix}{100 + int(user_row['id'])}"
            execute_write('UPDATE users SET referral_code = ? WHERE id = ?', (code, user_row['id']))
        referrals = query_all(
            'SELECT r.*, u.full_name as referred_name, u.created_at as joined_at FROM referrals r LEFT JOIN users u ON u.id = r.referred_user_id WHERE r.referrer_user_id = ? ORDER BY r.id DESC',
            (request.user.id,),
        )
        shares = query_all('SELECT platform, COUNT(*) as count FROM social_shares WHERE user_id = ? GROUP BY platform', (request.user.id,))
        return Response({'referral_code': code, 'reward_points': user_row.get('reward_points') or 0, 'share_url': f'/?ref={quote(code)}', 'referrals': referrals, 'shares': shares})


class ReferralTrackView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        clean = str(request.data.get('referral_code') or '').strip().upper()
        if not clean:
            return Response({'error': 'Referral code required.'}, status=status.HTTP_400_BAD_REQUEST)
        referrer = query_one('SELECT id, full_name FROM users WHERE referral_code = ?', (clean,))
        if not referrer:
            return Response({'error': 'Referral code not found.'}, status=status.HTTP_404_NOT_FOUND)
        existing = query_one("SELECT id FROM referrals WHERE referral_code = ? AND status = 'VISITED' AND referred_user_id IS NULL LIMIT 1", (clean,))
        if existing:
            execute_write('UPDATE referrals SET visit_count = visit_count + 1 WHERE id = ?', (existing['id'],))
        else:
            execute_write("INSERT INTO referrals (referrer_user_id, referral_code, visit_count, status) VALUES (?, ?, 1, 'VISITED')", (referrer['id'], clean))
        return Response({'ok': True, 'referrer_name': referrer['full_name']})


class SocialShareView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        target_type = request.data.get('target_type')
        target_id = str(request.data.get('target_id') or '')
        platform = request.data.get('platform')
        if target_type not in ('product', 'menu', 'offer', 'review') or platform not in ('whatsapp', 'facebook', 'instagram', 'telegram', 'x', 'copy'):
            return Response({'error': 'Valid share target and platform required.'}, status=status.HTTP_400_BAD_REQUEST)
        ref_code = ''
        uid = request.user.id if request.user else None
        if uid:
            u = query_one('SELECT referral_code FROM users WHERE id = ?', (uid,))
            ref_code = u.get('referral_code') or '' if u else ''
        slug = f"share-{target_type}-{target_id or 'main'}-{secrets.token_hex(3)}"
        execute_write('INSERT INTO social_shares (user_id, target_type, target_id, platform, share_slug) VALUES (?, ?, ?, ?, ?)', (uid, target_type, target_id, platform, slug))
        ref_param = f'&ref={quote(ref_code)}' if ref_code else ''
        return Response({'ok': True, 'share_url': f'/?share={target_type}&id={quote(target_id)}{ref_param}', 'referral_code': ref_code or None}, status=status.HTTP_201_CREATED)
