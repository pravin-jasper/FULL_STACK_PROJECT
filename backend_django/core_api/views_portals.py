"""DRF APIViews for Live Support Chat, Delivery Rider Portal & Admin Management Console."""
from datetime import datetime, timezone
import json
import re
import secrets
import shutil
from urllib.parse import quote
from django.conf import settings
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core_api.authentication import (
    IsAdminRole,
    IsAuthenticatedUser,
    IsDeliveryOrAdminRole,
    IsDeliveryRole,
)
from core_api.db import db_transaction, execute_write, get_db_path, query_all, query_one, resolve_safe_path
from core_api.serializers import (
    BannerCreateSerializer,
    CouponCreateSerializer,
    SupportConversationCreateSerializer,
    SupportMessageCreateSerializer,
)
from core_api.services import (
    check_low_stock_alert,
    create_notification,
    dispatch_multi_channel_notification,
    generate_qr_svg,
    get_website_settings,
    hydrate_order,
    resolve_original_food_photo,
    save_base64_upload,
    sign_qr_token,
)


# ---------------- CUSTOMER SUPPORT CHAT ----------------
class SupportConversationListCreateView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        if request.user.role == 'admin':
            rows = query_all(
                '''
                SELECT sc.*, u.full_name as customer_name, u.email as customer_email
                FROM support_conversations sc
                JOIN users u ON u.id = sc.user_id
                ORDER BY sc.updated_at DESC
                '''
            )
        else:
            rows = query_all('SELECT * FROM support_conversations WHERE user_id = ? ORDER BY updated_at DESC', (request.user.id,))
        return Response(rows)

    def post(self, request):
        ser = SupportConversationCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Subject and initial message are required.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        with db_transaction() as conn:
            cur = conn.execute('INSERT INTO support_conversations (user_id, subject) VALUES (?, ?)', (request.user.id, d['subject'].strip()))
            conv_id = int(cur.lastrowid)
            conn.execute('INSERT INTO support_messages (conversation_id, sender_id, sender_role, message) VALUES (?, ?, ?, ?)', (conv_id, request.user.id, request.user.role, d['message'].strip()))
        return Response({'id': conv_id}, status=status.HTTP_201_CREATED)


class SupportMessagesListView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request, conversation_id: int):
        conv = query_one('SELECT * FROM support_conversations WHERE id = ?', (conversation_id,))
        if not conv or (request.user.role != 'admin' and int(conv['user_id']) != request.user.id):
            return Response({'error': 'Not authorized to view this conversation.'}, status=status.HTTP_403_FORBIDDEN)
        msgs = query_all(
            'SELECT sm.*, u.full_name as sender_name FROM support_messages sm JOIN users u ON u.id = sm.sender_id WHERE sm.conversation_id = ? ORDER BY sm.id ASC',
            (conversation_id,),
        )
        return Response(msgs)


class SupportMessageCreateView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        ser = SupportMessageCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Valid conversation_id required.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        conv_id = d['conversation_id']
        conv = query_one('SELECT * FROM support_conversations WHERE id = ?', (conv_id,))
        if not conv or (request.user.role != 'admin' and int(conv['user_id']) != request.user.id):
            return Response({'error': 'Not authorized.'}, status=status.HTTP_403_FORBIDDEN)
        attach_url = d.get('attachment_url')
        safe_url = attach_url if isinstance(attach_url, str) and attach_url.startswith('/media/support/') else None
        msg = (d.get('message') or '').strip()
        if not msg and not safe_url:
            return Response({'error': 'Message or attachment required.'}, status=status.HTTP_400_BAD_REQUEST)

        msg_id = execute_write(
            '''
            INSERT INTO support_messages (conversation_id, sender_id, sender_role, message, attachment_url, attachment_name, attachment_type, delivery_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'delivered')
            ''',
            (
                conv_id,
                request.user.id,
                request.user.role,
                msg or '[Attachment]',
                safe_url,
                str(d.get('attachment_name') or '')[:120] or None,
                str(d.get('attachment_type') or '')[:60] or None,
            ),
        )
        execute_write("UPDATE support_conversations SET updated_at = datetime('now') WHERE id = ?", (conv_id,))
        return Response({'ok': True, 'id': msg_id}, status=status.HTTP_201_CREATED)


class SupportUploadAttachmentView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        data_url = request.data.get('data_url')
        filename = request.data.get('filename') or 'support_file'
        if not data_url:
            return Response({'error': 'Attachment file is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            saved = save_base64_upload(
                data_url,
                filename,
                settings.MEDIA_ROOT / 'support',
                '/media/support',
                {
                    'image/png': 'png',
                    'image/jpeg': 'jpg',
                    'image/jpg': 'jpg',
                    'image/webp': 'webp',
                    'application/pdf': 'pdf',
                    'text/plain': 'txt',
                },
            )
            return Response({'attachment_url': saved['url'], 'attachment_name': filename, 'attachment_type': saved['mime']})
        except ValueError as err:
            return Response({'error': str(err)}, status=status.HTTP_400_BAD_REQUEST)


class SupportConversationMarkReadView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def post(self, request, conversation_id: int):
        conv = query_one('SELECT id, user_id FROM support_conversations WHERE id = ?', (conversation_id,))
        if not conv or (request.user.role != 'admin' and int(conv['user_id']) != request.user.id):
            return Response({'error': 'Not authorized.'}, status=status.HTTP_403_FORBIDDEN)
        execute_write("UPDATE support_messages SET delivery_status = 'read', read_at = COALESCE(read_at, datetime('now')) WHERE conversation_id = ? AND sender_id != ?", (conversation_id, request.user.id))
        return Response({'ok': True})


# ---------------- DELIVERY STAFF PORTAL ----------------
class DeliveryOrdersView(APIView):
    permission_classes = [IsDeliveryOrAdminRole]

    def get(self, request):
        orders = query_all(
            '''
            SELECT o.*, u.full_name as customer_name, u.phone as customer_phone,
                   da.status as assignment_status, da.assigned_at
            FROM orders o
            JOIN users u ON u.id = o.user_id
            LEFT JOIN delivery_assignments da ON da.order_id = o.id
            WHERE o.delivery_staff_id = ?
            ORDER BY o.id DESC
            ''',
            (request.user.id,),
        )
        return Response(
            [
                {
                    **o,
                    'address': json.loads(str(o.get('address_snapshot_json') or '{}')),
                    'items': query_all('SELECT * FROM order_items WHERE order_id = ?', (o['id'],)),
                }
                for o in orders
            ]
        )


class DeliveryProfileView(APIView):
    permission_classes = [IsDeliveryOrAdminRole]

    def get(self, request):
        return Response(
            query_one(
                'SELECT dp.*, u.full_name, u.email, u.phone FROM users u LEFT JOIN delivery_partners dp ON dp.user_id = u.id WHERE u.id = ?',
                (request.user.id,),
            )
        )

    def put(self, request):
        if request.user.role != 'delivery':
            return Response({'error': 'Only delivery accounts can update rider profile.'}, status=status.HTTP_403_FORBIDDEN)
        d = request.data
        is_avail = d.get('is_available')
        execute_write(
            '''
            UPDATE delivery_partners
            SET vehicle_number = COALESCE(?, vehicle_number),
                zone = COALESCE(?, zone),
                is_available = COALESCE(?, is_available),
                updated_at = datetime('now')
            WHERE user_id = ?
            ''',
            (d.get('vehicle_number'), d.get('zone'), (1 if is_avail else 0) if isinstance(is_avail, bool) else None, request.user.id),
        )
        return Response({'ok': True})


class DeliveryOrderStatusView(APIView):
    permission_classes = [IsDeliveryRole]

    def post(self, request, order_id: int):
        new_status = request.data.get('status')
        allowed = ('Assigned', 'Accepted', 'Preparing for Pickup', 'Picked Up', 'Out for Delivery', 'Delivered', 'Delivery Failed')
        if new_status not in allowed:
            return Response({'error': 'Invalid delivery status.'}, status=status.HTTP_400_BAD_REQUEST)
        order = query_one('SELECT * FROM orders WHERE id = ? AND delivery_staff_id = ?', (order_id, request.user.id))
        if not order:
            return Response({'error': 'Assigned order not found.'}, status=status.HTTP_404_NOT_FOUND)

        next_order_status = order['order_status']
        next_pay_status = order['payment_status']
        if new_status == 'Preparing for Pickup':
            next_order_status = 'PREPARING'
        elif new_status == 'Picked Up':
            next_order_status = 'READY_FOR_PICKUP'
        elif new_status == 'Out for Delivery':
            next_order_status = 'OUT_FOR_DELIVERY'
        elif new_status == 'Delivered':
            next_order_status = 'DELIVERED'
            if order['payment_method'] == 'COD':
                next_pay_status = 'PAID'

        with db_transaction() as conn:
            conn.execute("UPDATE orders SET delivery_status = ?, order_status = ?, payment_status = ?, updated_at = datetime('now') WHERE id = ?", (new_status, next_order_status, next_pay_status, order_id))
            conn.execute("UPDATE delivery_assignments SET status = ?, updated_at = datetime('now') WHERE order_id = ?", (new_status, order_id))
            if new_status == 'Delivered':
                conn.execute("UPDATE payments SET status = ?, updated_at = datetime('now') WHERE order_id = ? AND method = 'COD'", (next_pay_status, order_id))
                conn.execute('UPDATE delivery_partners SET total_deliveries = total_deliveries + 1 WHERE user_id = ?', (request.user.id,))
            conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (order_id, next_order_status, f'Delivery Partner ({request.user.full_name}): {new_status}', request.user.id))

        cust = query_one('SELECT email, phone FROM users WHERE id = ?', (order['user_id'],))
        dispatch_multi_channel_notification(
            user_id=int(order['user_id']),
            email=cust.get('email') if cust else None,
            phone=cust.get('phone') if cust else None,
            title=f"Order {order['order_number']}: {new_status}",
            message=f'Your delivery partner updated status to {new_status}.',
            category='delivery',
            related_order_id=order_id,
        )
        return Response(hydrate_order(order_id))


# ---------------- ADMIN CONSOLE ENDPOINTS ----------------
class AdminDashboardView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        cfg = get_website_settings()
        return Response(
            {
                'stats': {
                    'totalCustomers': int(query_one("SELECT COUNT(*) as c FROM users WHERE role = 'customer'")['c']),
                    'totalProducts': int(query_one('SELECT COUNT(*) as c FROM food_products')['c']),
                    'totalCategories': int(query_one('SELECT COUNT(*) as c FROM categories')['c']),
                    'totalOrders': int(query_one('SELECT COUNT(*) as c FROM orders')['c']),
                    'pendingOrders': int(query_one("SELECT COUNT(*) as c FROM orders WHERE order_status NOT IN ('DELIVERED', 'CANCELLED')")['c']),
                    'completedOrders': int(query_one("SELECT COUNT(*) as c FROM orders WHERE order_status = 'DELIVERED'")['c']),
                    'cancelledOrders': int(query_one("SELECT COUNT(*) as c FROM orders WHERE order_status = 'CANCELLED'")['c']),
                    'totalRevenue': round(float(query_one("SELECT COALESCE(SUM(total_amount), 0) as rev FROM orders WHERE order_status != 'CANCELLED'")['rev']), 2),
                    'deliveryStaffCount': int(query_one("SELECT COUNT(*) as c FROM users WHERE role = 'delivery'")['c']),
                },
                'lowStockProducts': query_all(
                    'SELECT p.id, p.name, p.stock, p.price, p.image_url, c.name as category_name FROM food_products p JOIN categories c ON c.id = p.category_id WHERE p.stock <= ? ORDER BY p.stock ASC',
                    (cfg['low_stock_threshold'],),
                ),
                'recentOrders': query_all(
                    'SELECT o.*, u.full_name as customer_name, d.full_name as delivery_staff_name FROM orders o JOIN users u ON u.id = o.user_id LEFT JOIN users d ON d.id = o.delivery_staff_id ORDER BY o.id DESC LIMIT 12'
                ),
            }
        )


class AdminAnalyticsView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        return Response(
            {
                'dailyRevenue': query_all("SELECT substr(created_at, 1, 10) as date, COUNT(*) as orders_count, COALESCE(SUM(total_amount), 0) as revenue FROM orders WHERE order_status != 'CANCELLED' GROUP BY substr(created_at, 1, 10) ORDER BY date ASC LIMIT 30"),
                'byPaymentMethod': query_all("SELECT payment_method as method, COUNT(*) as count, COALESCE(SUM(total_amount), 0) as revenue FROM orders WHERE order_status != 'CANCELLED' GROUP BY payment_method"),
                'byCategory': query_all("SELECT c.name as category, SUM(oi.quantity) as units_sold, COALESCE(SUM(oi.line_total), 0) as revenue FROM order_items oi JOIN food_products p ON p.id = oi.product_id JOIN categories c ON c.id = p.category_id JOIN orders o ON o.id = oi.order_id WHERE o.order_status != 'CANCELLED' GROUP BY c.id ORDER BY revenue DESC LIMIT 10"),
                'bestSelling': query_all('SELECT p.id, p.name, p.price, p.sales_count, p.stock, c.name as category_name FROM food_products p JOIN categories c ON c.id = p.category_id ORDER BY p.sales_count DESC LIMIT 10'),
                'weeklySummary': query_all("SELECT strftime('%Y-W%W', created_at) as week, COUNT(*) as orders_count, COALESCE(SUM(total_amount), 0) as revenue FROM orders WHERE order_status != 'CANCELLED' GROUP BY week ORDER BY week DESC LIMIT 8"),
                'monthlySummary': query_all("SELECT substr(created_at, 1, 7) as month, COUNT(*) as orders_count, COALESCE(SUM(total_amount), 0) as revenue FROM orders WHERE order_status != 'CANCELLED' GROUP BY month ORDER BY month DESC LIMIT 12"),
            }
        )


class AdminCategoryCreateView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        name = str(request.data.get('name') or '').strip()
        if not name:
            return Response({'error': 'Category name required.'}, status=status.HTTP_400_BAD_REQUEST)
        slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or f'cat-{secrets.token_hex(2)}'
        cat_id = execute_write(
            'INSERT INTO categories (name, slug, description, image_url) VALUES (?, ?, ?, ?)',
            (name, slug, request.data.get('description') or '', request.data.get('image_url') or '/src/assets/images/cat_indian_biryani_1797061010625.jpg'),
        )
        return Response(query_one('SELECT * FROM categories WHERE id = ?', (cat_id,)), status=status.HTTP_201_CREATED)


class AdminCategoryDetailView(APIView):
    permission_classes = [IsAdminRole]

    def put(self, request, cat_id: int):
        execute_write(
            'UPDATE categories SET name = ?, description = ?, image_url = COALESCE(?, image_url) WHERE id = ?',
            (request.data.get('name'), request.data.get('description') or '', request.data.get('image_url'), cat_id),
        )
        return Response({'ok': True})

    def delete(self, _request, cat_id: int):
        count = int(query_one('SELECT COUNT(*) as c FROM food_products WHERE category_id = ?', (cat_id,))['c'])
        if count > 0:
            return Response({'error': f'Cannot delete category with {count} active products.'}, status=status.HTTP_400_BAD_REQUEST)
        execute_write('DELETE FROM categories WHERE id = ?', (cat_id,))
        return Response({'ok': True})


class AdminProductCreateView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        d = request.data
        name = str(d.get('name') or '').strip()
        cat_id = d.get('category_id')
        price = d.get('price')
        if not name or not cat_id or price is None:
            return Response({'error': 'Name, category, and price are required.'}, status=status.HTTP_400_BAD_REQUEST)
        cat = query_one('SELECT slug FROM categories WHERE id = ?', (int(cat_id),))
        if not cat:
            return Response({'error': 'Invalid category.'}, status=status.HTTP_400_BAD_REQUEST)
        slug_base = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'dish'
        slug = f"{slug_base}-{secrets.token_hex(2)}"
        sku = f"HB-{secrets.randbelow(7999) + 2000}"
        stock_num = max(0, int(d.get('stock') if d.get('stock') is not None else 20))
        img = str(d.get('image_url') or '').strip() or resolve_original_food_photo(name, cat['slug'])
        pid = execute_write(
            '''
            INSERT INTO food_products (sku, name, slug, category_id, description, ingredients, price, is_veg, stock, is_available, prep_time_mins, image_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (sku, name, slug, int(cat_id), d.get('description') or '', d.get('ingredients') or '', float(price), 1 if d.get('is_veg') else 0, stock_num, 1 if stock_num > 0 else 0, int(d.get('prep_time_mins') or 20), img),
        )
        return Response(query_one('SELECT * FROM food_products WHERE id = ?', (pid,)), status=status.HTTP_201_CREATED)


class AdminProductDetailView(APIView):
    permission_classes = [IsAdminRole]

    def put(self, request, product_id: int):
        ex = query_one('SELECT * FROM food_products WHERE id = ?', (product_id,))
        if not ex:
            return Response({'error': 'Product not found.'}, status=status.HTTP_404_NOT_FOUND)
        b = request.data
        stock_num = max(0, int(b['stock'])) if 'stock' in b else int(ex['stock'])
        next_avail = 0 if stock_num <= 0 else ((1 if b['is_available'] else 0) if 'is_available' in b else int(ex['is_available']))
        img = b.get('image_url') if isinstance(b.get('image_url'), str) and b.get('image_url').strip() else None
        execute_write(
            '''
            UPDATE food_products
            SET name = ?, category_id = ?, description = ?, ingredients = ?, price = ?,
                is_veg = ?, stock = ?, is_available = ?, prep_time_mins = ?,
                image_url = COALESCE(?, image_url), updated_at = datetime('now')
            WHERE id = ?
            ''',
            (
                b.get('name', ex['name']),
                int(b.get('category_id', ex['category_id'])),
                b.get('description', ex['description']),
                b.get('ingredients', ex['ingredients']),
                float(b.get('price', ex['price'])),
                (1 if b['is_veg'] else 0) if 'is_veg' in b else int(ex['is_veg']),
                stock_num,
                next_avail,
                int(b.get('prep_time_mins', ex['prep_time_mins'])),
                img,
                product_id,
            ),
        )
        check_low_stock_alert(product_id)
        return Response(query_one('SELECT * FROM food_products WHERE id = ?', (product_id,)))

    def delete(self, _request, product_id: int):
        if query_one('SELECT id FROM order_items WHERE product_id = ? LIMIT 1', (product_id,)):
            execute_write("UPDATE food_products SET is_available = 0, stock = 0, updated_at = datetime('now') WHERE id = ?", (product_id,))
            return Response({'archived': True})
        execute_write('DELETE FROM food_products WHERE id = ?', (product_id,))
        return Response({'deleted': True})


class AdminProductUploadImageView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        data_url = request.data.get('data_url')
        filename = request.data.get('filename') or 'dish'
        if not data_url:
            return Response({'error': 'Valid image file (PNG, JPG, WEBP, SVG) required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            saved = save_base64_upload(
                data_url,
                filename,
                settings.MEDIA_ROOT / 'products',
                '/media/products',
                {'image/png': 'png', 'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/webp': 'webp', 'image/svg+xml': 'svg'},
                max_bytes=5 * 1024 * 1024,
            )
            return Response({'image_url': saved['url']})
        except ValueError as err:
            return Response({'error': str(err)}, status=status.HTTP_400_BAD_REQUEST)


class AdminOrdersListView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        st = str(request.query_params.get('status') or '').strip()
        search = str(request.query_params.get('search') or '').strip()
        where = ['1=1']
        params = []
        if st and st != 'ALL':
            where.append('o.order_status = ?')
            params.append(st)
        if search:
            where.append('(o.order_number LIKE ? OR u.full_name LIKE ? OR u.email LIKE ?)')
            pat = f'%{search}%'
            params.extend([pat, pat, pat])
        orders = query_all(
            f'''
            SELECT o.*, u.full_name as customer_name, u.email as customer_email, u.phone as customer_phone, d.full_name as delivery_staff_name
            FROM orders o JOIN users u ON u.id = o.user_id LEFT JOIN users d ON d.id = o.delivery_staff_id
            WHERE {' AND '.join(where)} ORDER BY o.id DESC LIMIT 100
            ''',
            params,
        )
        return Response([{**o, 'address': json.loads(str(o.get('address_snapshot_json') or '{}')), 'items': query_all('SELECT * FROM order_items WHERE order_id = ?', (o['id'],))} for o in orders])


class AdminOrderStatusUpdateView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, order_id: int):
        order = query_one('SELECT * FROM orders WHERE id = ?', (order_id,))
        if not order:
            return Response({'error': 'Order not found.'}, status=status.HTTP_404_NOT_FOUND)
        next_status = request.data.get('order_status') or order['order_status']
        pay_status_in = request.data.get('payment_status')
        next_pay = pay_status_in or order['payment_status']
        rider_id = request.data['delivery_staff_id'] if 'delivery_staff_id' in request.data else order['delivery_staff_id']
        next_deliv = 'Assigned' if request.data.get('delivery_staff_id') and order['delivery_status'] == 'Unassigned' else order['delivery_status']

        with db_transaction() as conn:
            conn.execute("UPDATE orders SET order_status = ?, payment_status = ?, delivery_staff_id = ?, delivery_status = ?, updated_at = datetime('now') WHERE id = ?", (next_status, next_pay, rider_id, next_deliv, order_id))
            if pay_status_in:
                conn.execute("UPDATE payments SET status = ?, updated_at = datetime('now') WHERE order_id = ?", (next_pay, order_id))
            if request.data.get('delivery_staff_id'):
                conn.execute(
                    '''
                    INSERT INTO delivery_assignments (order_id, delivery_user_id, status)
                    VALUES (?, ?, 'Assigned')
                    ON CONFLICT(order_id) DO UPDATE SET delivery_user_id = excluded.delivery_user_id, status = 'Assigned', updated_at = datetime('now')
                    ''',
                    (order_id, rider_id),
                )
            conn.execute('INSERT INTO order_status_history (order_id, status, note, changed_by_user_id) VALUES (?, ?, ?, ?)', (order_id, next_status, 'Updated by Admin', request.user.id))

        if request.data.get('delivery_staff_id'):
            create_notification(int(rider_id), f"New Assignment: {order['order_number']}", 'A fresh order has been assigned to you for pickup and delivery.', 'delivery', order_id)
        cust = query_one('SELECT email, phone FROM users WHERE id = ?', (order['user_id'],))
        dispatch_multi_channel_notification(
            user_id=int(order['user_id']),
            email=cust.get('email') if cust else None,
            phone=cust.get('phone') if cust else None,
            title=f"Order {order['order_number']} Updated",
            message=f"Order status is now {str(next_status).replace('_', ' ')}.",
            category='order',
            related_order_id=order_id,
        )
        return Response(hydrate_order(order_id))


class AdminCustomersView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        return Response(
            query_all(
                '''
                SELECT u.id, u.full_name, u.email, u.phone, u.is_active, u.created_at,
                       COUNT(o.id) as order_count, COALESCE(SUM(o.total_amount), 0) as total_spent
                FROM users u LEFT JOIN orders o ON o.user_id = u.id AND o.order_status != 'CANCELLED'
                WHERE u.role = 'customer' GROUP BY u.id ORDER BY u.id DESC
                '''
            )
        )


class AdminCustomerToggleView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, _request, customer_id: int):
        execute_write('UPDATE users SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ? AND role = ?', (customer_id, 'customer'))
        return Response({'ok': True})


class AdminDeliveryStaffView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        return Response(
            query_all(
                "SELECT u.id, u.full_name, u.email, u.phone, u.is_active, dp.vehicle_number, dp.zone, dp.is_available, dp.total_deliveries FROM users u LEFT JOIN delivery_partners dp ON dp.user_id = u.id WHERE u.role = 'delivery'"
            )
        )


class AdminPaymentsListView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        return Response(query_all('SELECT p.*, o.order_number, u.full_name as customer_name, u.email as customer_email FROM payments p JOIN orders o ON o.id = p.order_id JOIN users u ON u.id = p.user_id ORDER BY p.id DESC'))


class AdminPaymentRefundView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, _request, payment_id: int):
        p = query_one('SELECT order_id, user_id FROM payments WHERE id = ?', (payment_id,))
        if not p:
            return Response({'error': 'Payment not found.'}, status=status.HTTP_404_NOT_FOUND)
        execute_write("UPDATE payments SET status = 'REFUNDED', updated_at = datetime('now') WHERE id = ?", (payment_id,))
        execute_write("UPDATE orders SET payment_status = 'REFUNDED', updated_at = datetime('now') WHERE id = ?", (p['order_id'],))
        create_notification(int(p['user_id']), 'Refund Processed', 'Your order payment refund has been completed.', 'payment', int(p['order_id']))
        return Response({'ok': True})


class AdminCouponsListCreateView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        return Response(query_all('SELECT * FROM coupons ORDER BY id DESC'))

    def post(self, request):
        ser = CouponCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Coupon code and discount value required.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        cid = execute_write(
            'INSERT INTO coupons (code, description, discount_type, discount_value, min_order_amount, max_discount, usage_limit, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (d['code'].strip().upper(), d['description'], d['discount_type'], d['discount_value'], d['min_order_amount'], d['max_discount'], d['usage_limit'], d['expires_at']),
        )
        return Response(query_one('SELECT * FROM coupons WHERE id = ?', (cid,)), status=status.HTTP_201_CREATED)


class AdminCouponToggleView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, _request, coupon_id: int):
        execute_write('UPDATE coupons SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?', (coupon_id,))
        return Response({'ok': True})


class AdminCouponDeleteView(APIView):
    permission_classes = [IsAdminRole]

    def delete(self, _request, coupon_id: int):
        execute_write('DELETE FROM coupons WHERE id = ?', (coupon_id,))
        return Response({'ok': True})


class AdminReviewsListView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        return Response(query_all('SELECT r.*, p.name as product_name, u.full_name as reviewer_name FROM product_reviews r JOIN food_products p ON p.id = r.product_id JOIN users u ON u.id = r.user_id ORDER BY r.id DESC'))


class AdminReviewToggleView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, _request, review_id: int):
        execute_write('UPDATE product_reviews SET is_approved = CASE WHEN is_approved = 1 THEN 0 ELSE 1 END WHERE id = ?', (review_id,))
        return Response({'ok': True})


class AdminReviewModerateView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, review_id: int):
        st = request.data.get('status')
        if st not in ('approved', 'rejected', 'flagged'):
            return Response({'error': 'Valid moderation status required.'}, status=status.HTTP_400_BAD_REQUEST)
        rev = query_one('SELECT product_id FROM product_reviews WHERE id = ?', (review_id,))
        if not rev:
            return Response({'error': 'Review not found.'}, status=status.HTTP_404_NOT_FOUND)
        execute_write('UPDATE product_reviews SET moderation_status = ?, is_approved = ? WHERE id = ?', (st, 1 if st == 'approved' else 0, review_id))
        stats = query_one('SELECT AVG(rating) as avg_r, COUNT(*) as cnt FROM product_reviews WHERE product_id = ? AND is_approved = 1', (rev['product_id'],))
        execute_write('UPDATE food_products SET rating = ?, review_count = ? WHERE id = ?', (round(float(stats['avg_r'] or 4.5), 1), int(stats['cnt']), rev['product_id']))
        return Response({'ok': True})


class AdminReviewDeleteView(APIView):
    permission_classes = [IsAdminRole]

    def delete(self, _request, review_id: int):
        execute_write('DELETE FROM product_reviews WHERE id = ?', (review_id,))
        return Response({'ok': True})


class AdminSettingsUpdateView(APIView):
    permission_classes = [IsAdminRole]

    def put(self, request):
        b = request.data
        execute_write(
            '''
            UPDATE website_settings
            SET shop_name = ?, tagline = ?, support_email = ?, support_phone = ?, shop_address = ?,
                gst_rate = ?, delivery_fee = ?, free_delivery_threshold = ?, low_stock_threshold = ?,
                updated_at = datetime('now')
            WHERE id = 1
            ''',
            (
                str(b.get('shop_name')),
                str(b.get('tagline')),
                str(b.get('support_email')),
                str(b.get('support_phone')),
                str(b.get('shop_address')),
                float(b.get('gst_rate')),
                float(b.get('delivery_fee')),
                float(b.get('free_delivery_threshold')),
                int(b.get('low_stock_threshold')),
            ),
        )
        return Response(get_website_settings())


class AdminQrLogsView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        return Response(query_all('SELECT * FROM qr_codes ORDER BY id DESC LIMIT 100'))


class AdminQrGenerateView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        code_type = request.data.get('code_type')
        ref_id = str(request.data.get('reference_id') or '').strip()
        if code_type not in ('order', 'menu', 'table') or not ref_id:
            return Response({'error': 'Valid code_type and reference_id required.'}, status=status.HTTP_400_BAD_REQUEST)
        token = sign_qr_token(code_type, ref_id)
        if code_type == 'order':
            payload_url = f'/?scan_qr={quote(token)}'
        elif code_type == 'table':
            digits = ''.join(c for c in ref_id if c.isdigit()) or '1'
            payload_url = f'/?table={quote(digits)}&token={quote(token)}'
        else:
            payload_url = f'/?menu=qr&token={quote(token)}'
        execute_write(
            'INSERT INTO qr_codes (code_type, reference_id, token_hash, payload_url) VALUES (?, ?, ?, ?) ON CONFLICT(token_hash) DO UPDATE SET payload_url = excluded.payload_url',
            (code_type, ref_id, token, payload_url),
        )
        if code_type == 'order' and ref_id.isdigit():
            execute_write('UPDATE orders SET qr_token = ? WHERE id = ?', (token, int(ref_id)))
        return Response({'code_type': code_type, 'reference_id': ref_id, 'qr_token': token, 'payload_url': payload_url, 'qr_svg': generate_qr_svg(token if code_type == 'order' else payload_url, code_type[:4])})


class AdminBannersListCreateView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        return Response(query_all('SELECT * FROM promotional_banners ORDER BY sort_order ASC, id DESC'))

    def post(self, request):
        ser = BannerCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'error': 'Banner title and subtitle are required.'}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        bid = execute_write(
            'INSERT INTO promotional_banners (title, subtitle, badge_text, cta_label, target_category_slug, image_url, start_date, end_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (d['title'], d['subtitle'], d['badge_text'], d['cta_label'], d['target_category_slug'], d['image_url'], d['start_date'], d['end_date']),
        )
        return Response(query_one('SELECT * FROM promotional_banners WHERE id = ?', (bid,)), status=status.HTTP_201_CREATED)


class AdminBannerDetailView(APIView):
    permission_classes = [IsAdminRole]

    def put(self, request, banner_id: int):
        b = request.data
        is_act = b.get('is_active')
        execute_write(
            '''
            UPDATE promotional_banners
            SET title = COALESCE(?, title), subtitle = COALESCE(?, subtitle), badge_text = COALESCE(?, badge_text),
                start_date = COALESCE(?, start_date), end_date = COALESCE(?, end_date), is_active = COALESCE(?, is_active)
            WHERE id = ?
            ''',
            (b.get('title'), b.get('subtitle'), b.get('badge_text'), b.get('start_date'), b.get('end_date'), (1 if is_act else 0) if isinstance(is_act, bool) else None, banner_id),
        )
        return Response({'ok': True})

    def delete(self, _request, banner_id: int):
        execute_write('DELETE FROM promotional_banners WHERE id = ?', (banner_id,))
        return Response({'ok': True})


class AdminRotationUpdateView(APIView):
    permission_classes = [IsAdminRole]

    def put(self, request):
        interval = max(3, min(60, int(request.data.get('rotation_interval_sec') or 8)))
        ids = request.data.get('daily_special_ids')
        execute_write(
            "UPDATE website_settings SET rotation_interval_sec = ?, daily_special_ids_json = COALESCE(?, daily_special_ids_json), updated_at = datetime('now') WHERE id = 1",
            (interval, json.dumps([int(x) for x in ids]) if isinstance(ids, list) else None),
        )
        return Response({'ok': True, 'rotation_interval_sec': interval})


class AdminNotificationsBroadcastView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        title = str(request.data.get('title') or '').strip()
        message = str(request.data.get('message') or '').strip()
        category = request.data.get('category') or 'promo'
        if not title or not message:
            return Response({'error': 'Title and message are required.'}, status=status.HTTP_400_BAD_REQUEST)
        customers = query_all("SELECT id, email, phone FROM users WHERE role = 'customer' AND is_active = 1")
        sent_users = 0
        skipped = 0
        for c in customers:
            outcome = dispatch_multi_channel_notification(int(c['id']), title, message, category, c['email'], c['phone'])
            if outcome['skippedPromo']:
                skipped += 1
            elif outcome['deliveredChannels']:
                sent_users += 1
        return Response({'sent_users': sent_users, 'skipped_no_consent': skipped})


class AdminScheduledOrdersView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        rows = query_all('SELECT so.*, u.full_name as customer_name, u.email as customer_email, u.phone as customer_phone FROM scheduled_orders so JOIN users u ON u.id = so.user_id ORDER BY so.scheduled_date ASC, so.id DESC')
        return Response([{**r, 'items': json.loads(str(r.get('items_json') or '[]')), 'address': json.loads(str(r.get('address_snapshot_json') or '{}'))} for r in rows])


class AdminScheduledOrderActionView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, sched_id: int):
        action = request.data.get('action')
        sched = query_one('SELECT so.*, u.email, u.phone, u.full_name FROM scheduled_orders so JOIN users u ON u.id = so.user_id WHERE so.id = ?', (sched_id,))
        if not sched:
            return Response({'error': 'Scheduled order not found.'}, status=status.HTTP_404_NOT_FOUND)
        if action == 'remind':
            execute_write("UPDATE scheduled_orders SET status = 'REMINDED', last_reminded_at = datetime('now') WHERE id = ?", (sched_id,))
            dispatch_multi_channel_notification(int(sched['user_id']), f"Upcoming {sched['meal_slot']} Order Reminder", f"Hi {sched['full_name']}, your scheduled {sched['meal_slot']} delivery is lined up for {sched['scheduled_date']} ({sched['time_window']}).", 'scheduled', sched['email'], sched['phone'])
        elif action == 'dispatch':
            execute_write("UPDATE scheduled_orders SET status = 'DISPATCHED' WHERE id = ?", (sched_id,))
            dispatch_multi_channel_notification(int(sched['user_id']), f"Scheduled {sched['meal_slot']} Dispatched to Kitchen", f"Your scheduled order for {sched['scheduled_date']} is now being prepared fresh in our kitchen!", 'scheduled', sched['email'], sched['phone'])
        elif action == 'cancel':
            execute_write("UPDATE scheduled_orders SET status = 'CANCELLED' WHERE id = ?", (sched_id,))
        return Response({'ok': True})


class AdminReferralsView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        referrals = query_all('SELECT r.*, u1.full_name as referrer_name, u2.full_name as referred_name FROM referrals r JOIN users u1 ON u1.id = r.referrer_user_id LEFT JOIN users u2 ON u2.id = r.referred_user_id ORDER BY r.id DESC LIMIT 100')
        share_stats = query_all('SELECT platform, target_type, COUNT(*) as shares_count FROM social_shares GROUP BY platform, target_type ORDER BY shares_count DESC')
        return Response({'referrals': referrals, 'shareStats': share_stats})


class AdminRestaurantsListCreateView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, _request):
        rests = query_all('SELECT * FROM restaurants ORDER BY id ASC')
        return Response([{**r, 'tables': query_all('SELECT * FROM restaurant_tables WHERE restaurant_id = ? ORDER BY table_number ASC', (r['id'],))} for r in rests])

    def post(self, request):
        b = request.data
        name = str(b.get('name') or '').strip()
        address = str(b.get('address') or '').strip()
        phone = str(b.get('phone') or '').strip()
        if not name or not address or not phone:
            return Response({'error': 'Name, address, and phone are required.'}, status=status.HTTP_400_BAD_REQUEST)
        slug_base = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'kitchen'
        slug = f"{slug_base}-{secrets.token_hex(2)}"
        menu_token = sign_qr_token('menu', slug)
        rest_id = execute_write(
            'INSERT INTO restaurants (name, slug, cuisine, address, phone, menu_qr_token) VALUES (?, ?, ?, ?, ?, ?)',
            (name, slug, str(b.get('cuisine') or 'Multi-Cuisine'), address, phone, menu_token),
        )
        t_count = max(1, min(20, int(b.get('tables_count') or 6)))
        for t in range(1, t_count + 1):
            execute_write('INSERT INTO restaurant_tables (restaurant_id, table_number, qr_token) VALUES (?, ?, ?)', (rest_id, t, sign_qr_token('table', f'{slug}_t{t}')))
        return Response(query_one('SELECT * FROM restaurants WHERE id = ?', (rest_id,)), status=status.HTTP_201_CREATED)


class AdminBackupView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, _request):
        backups_dir = settings.BACKUPS_ROOT
        backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%SZ')
        backup_name = f'foodshop_{stamp}.db'
        dest = resolve_safe_path(backups_dir, backup_name)
        shutil.copy2(get_db_path(), dest)
        existing = sorted([f.name for f in backups_dir.iterdir() if f.name.endswith('.db')], reverse=True)[:10]
        return Response({'ok': True, 'filename': backup_name, 'size_bytes': dest.stat().st_size, 'backups': existing})
