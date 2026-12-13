"""Business logic services for HarvestBasket Django REST API."""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from core_api.authentication import get_app_hmac_secret
from core_api.db import execute_write, query_all, query_one, resolve_safe_path


def get_website_settings() -> dict:
    row = query_one('SELECT * FROM website_settings WHERE id = 1')
    return row or {
        'id': 1,
        'shop_name': 'HarvestBasket',
        'tagline': 'Fresh 3D Kitchen & Artisan Groceries Delivered Fast',
        'support_email': 'care@harvestbasket.in',
        'support_phone': '+91 80 4120 8899',
        'shop_address': '42 Indiranagar 100 Feet Road, Bengaluru, Karnataka 560038',
        'gst_rate': 5.0,
        'delivery_fee': 35.0,
        'free_delivery_threshold': 499.0,
        'low_stock_threshold': 8,
        'rotation_interval_sec': 8,
        'daily_special_ids_json': '[]',
        'razorpay_mode': 'sandbox',
    }


def serialize_product_row(row: dict) -> dict:
    out = dict(row)
    for bool_key in ('is_veg', 'is_available', 'is_featured', 'is_bestseller'):
        if bool_key in out:
            out[bool_key] = bool(out[bool_key])
    return out


# ---------------- QR CODE GENERATION & HMAC VERIFICATION ----------------
def generate_qr_svg(payload: str, center_label: str = 'HB') -> str:
    size = 25
    digest = hashlib.sha256((payload or '').encode('utf-8')).digest()
    matrix = [[False for _ in range(size)] for _ in range(size)]

    def draw_finder(r0: int, c0: int) -> None:
        for r in range(7):
            for c in range(7):
                is_edge = r in (0, 6) or c in (0, 6)
                is_center = 2 <= r <= 4 and 2 <= c <= 4
                matrix[r0 + r][c0 + c] = is_edge or is_center

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    for i in range(8, size - 8):
        matrix[6][i] = i % 2 == 0
        matrix[i][6] = i % 2 == 0

    bit_idx = 0
    safe_payload = payload or 'harvestbasket'
    for r in range(size):
        for c in range(size):
            in_finder = (r < 8 and c < 8) or (r < 8 and c >= size - 8) or (r >= size - 8 and c < 8)
            if in_finder or r == 6 or c == 6:
                continue
            byte_val = digest[(bit_idx // 8) % len(digest)]
            char_code = ord(safe_payload[bit_idx % len(safe_payload)])
            matrix[r][c] = (((byte_val >> (bit_idx % 8)) ^ char_code) & 1) == 1
            bit_idx += 1

    cell = 8
    pad = 16
    dim = size * cell + pad * 2
    rects = []
    for r in range(size):
        for c in range(size):
            if matrix[r][c]:
                rects.append(f'<rect x="{pad + c * cell}" y="{pad + r * cell}" width="{cell}" height="{cell}" rx="1.5"/>')

    label = (center_label or 'HB')[:4].upper()
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" width="{dim}" height="{dim}">'
        f'<rect width="{dim}" height="{dim}" rx="14" fill="#FFFFFF"/>'
        f'<g fill="#263238">{"".join(rects)}</g>'
        f'<rect x="{dim / 2 - 20}" y="{dim / 2 - 16}" width="40" height="32" rx="8" fill="#2E8B57"/>'
        f'<text x="{dim / 2}" y="{dim / 2 + 5}" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="bold" fill="#FFFFFF">{label}</text>'
        f'</svg>'
    )


def generate_payment_qr_svg(payload: str) -> str:
    return generate_qr_svg(payload, 'UPI')


def sign_qr_token(code_type: str, reference_id: str) -> str:
    clean_ref = re.sub(r'[^a-zA-Z0-9_-]', '', str(reference_id))
    sig = hmac.new(
        get_app_hmac_secret().encode('utf-8'),
        f'{code_type}:{clean_ref}'.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()[:24]
    return f'HBQR-{code_type.upper()}-{clean_ref}-{sig}'


def verify_qr_token(token: str) -> dict | None:
    match = re.match(r'^HBQR-(ORDER|MENU|TABLE)-([a-zA-Z0-9_-]+)-([a-f0-9]{24})$', (token or '').strip())
    if not match:
        return None
    code_type = match.group(1).lower()
    reference_id = match.group(2)
    provided_sig = match.group(3)
    expected_sig = hmac.new(
        get_app_hmac_secret().encode('utf-8'),
        f'{code_type}:{reference_id}'.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()[:24]
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None
    return {'codeType': code_type, 'referenceId': reference_id}


# ---------------- PDF GENERATION ----------------
def _pdf_escape(text: str) -> str:
    cleaned = re.sub(r'[^\x20-\x7E]', ' ', str(text or ''))
    return cleaned.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def _build_pdf_document(lines: list[str]) -> bytes:
    content_stream = '\n'.join(lines)
    content_bytes = content_stream.encode('utf-8')
    objects = [
        b'1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj',
        b'2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj',
        b'3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >> endobj',
        f'4 0 obj << /Length {len(content_bytes)} >> stream\n'.encode('utf-8') + content_bytes + b'\nendstream endobj',
        b'5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj',
        b'6 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> endobj',
    ]
    buf = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj + b'\n')
    xref_offset = len(buf)
    buf.extend(f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode('utf-8'))
    for off in offsets[1:]:
        buf.extend(f'{off:010d} 00000 n \n'.encode('utf-8'))
    buf.extend(f'trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n'.encode('utf-8'))
    return bytes(buf)


def generate_invoice_pdf_bytes(data: dict) -> bytes:
    lines = []
    y = 780

    def draw_text(x: float, y_pos: float, size: float, text: str, bold: bool = False):
        font = 'F2' if bold else 'F1'
        lines.append(f'BT /{font} {size} Tf {x} {y_pos} Td ({_pdf_escape(text)}) Tj ET')

    def draw_line(y_pos: float):
        lines.append(f'0.85 0.85 0.85 RG 1 w 45 {y_pos} m 550 {y_pos} l S')

    shop_name = data.get('shop_name') or 'HarvestBasket'
    issued_date = str(data.get('issued_at') or datetime.now(timezone.utc).isoformat())[:16].replace('T', ' ')

    draw_text(45, y, 20, f'{shop_name} - TAX INVOICE', True)
    y -= 18
    draw_text(45, y, 9, str(data.get('shop_address') or 'Bengaluru, Karnataka'))
    y -= 13
    draw_text(45, y, 9, f"Contact: {data.get('support_phone', '')} | {data.get('support_email', '')}")

    draw_text(380, 780, 10, f"Invoice #: {data.get('invoice_number', '')}", True)
    draw_text(380, 765, 9, f"Order #: {data.get('order_number', '')}")
    draw_text(380, 751, 9, f'Date: {issued_date}')

    y -= 18
    draw_line(y)
    y -= 20

    addr = data.get('address') or {}
    draw_text(45, y, 10, 'Billed & Delivered To:', True)
    y -= 15
    draw_text(45, y, 9.5, f"{addr.get('recipient_name', '')} ({data.get('customer_email', '')})")
    y -= 13
    draw_text(45, y, 9.5, f"Phone: {addr.get('phone', '')}")
    y -= 13
    draw_text(45, y, 9.5, f"{addr.get('street', '')}, {addr.get('city', '')}, {addr.get('state', '')} - {addr.get('postal_code', '')}")

    y -= 18
    draw_line(y)
    y -= 18

    draw_text(45, y, 9.5, 'Item', True)
    draw_text(320, y, 9.5, 'Qty', True)
    draw_text(385, y, 9.5, 'Unit (INR)', True)
    draw_text(475, y, 9.5, 'Amount (INR)', True)
    y -= 8
    draw_line(y)
    y -= 16

    for item in (data.get('items') or [])[:22]:
        draw_text(45, y, 9.5, str(item.get('name', ''))[:44])
        draw_text(325, y, 9.5, str(item.get('quantity', 1)))
        draw_text(388, y, 9.5, f"Rs. {float(item.get('unit_price', 0)):.2f}")
        draw_text(478, y, 9.5, f"Rs. {float(item.get('line_total', 0)):.2f}")
        y -= 16

    y -= 6
    draw_line(y)
    y -= 18

    draw_text(360, y, 9.5, 'Subtotal:')
    draw_text(478, y, 9.5, f"Rs. {float(data.get('subtotal', 0)):.2f}")
    y -= 15

    if float(data.get('discount_amount', 0)) > 0:
        draw_text(360, y, 9.5, 'Coupon Discount:')
        draw_text(478, y, 9.5, f"-Rs. {float(data.get('discount_amount', 0)):.2f}")
        y -= 15

    draw_text(360, y, 9.5, 'Taxable Value:')
    draw_text(478, y, 9.5, f"Rs. {float(data.get('taxable_amount', 0)):.2f}")
    y -= 15

    draw_text(360, y, 9.5, f"GST ({data.get('gst_rate', 5)}%):")
    draw_text(478, y, 9.5, f"Rs. {float(data.get('gst_amount', 0)):.2f}")
    y -= 15

    draw_text(360, y, 9.5, 'Delivery Fee:')
    draw_text(478, y, 9.5, f"Rs. {float(data.get('delivery_fee', 0)):.2f}")
    y -= 18

    draw_line(y + 10)
    draw_text(360, y - 4, 11, 'Total Payable:', True)
    draw_text(475, y - 4, 11, f"Rs. {float(data.get('total_amount', 0)):.2f}", True)
    y -= 28

    draw_text(45, y, 9.5, f"Payment Method: {data.get('payment_method', '')}  |  Payment Status: {data.get('payment_status', '')}", True)
    y -= 18
    draw_text(45, y, 8.5, f'Thank you for ordering fresh food with {shop_name}.')
    return _build_pdf_document(lines)


def generate_payment_receipt_pdf_bytes(params: dict) -> bytes:
    lines = []
    y = 770

    def draw_text(x: float, y_pos: float, size: float, text: str, bold: bool = False):
        font = 'F2' if bold else 'F1'
        lines.append(f'BT /{font} {size} Tf {x} {y_pos} Td ({_pdf_escape(text)}) Tj ET')

    def draw_line(y_pos: float):
        lines.append(f'0.85 0.85 0.85 RG 1 w 45 {y_pos} m 550 {y_pos} l S')

    draw_text(45, y, 18, f"{params.get('shop_name', 'HarvestBasket')} - PAYMENT RECEIPT", True)
    y -= 22
    draw_text(45, y, 10, f"Receipt #: {params.get('receipt_number', '')}")
    y -= 15
    draw_text(45, y, 10, f"Order #: {params.get('order_number', '')}")
    y -= 15
    paid_at = str(params.get('paid_at') or datetime.now(timezone.utc).isoformat())[:19].replace('T', ' ')
    draw_text(45, y, 10, f'Date: {paid_at}')
    y -= 18
    draw_line(y)
    y -= 22

    draw_text(45, y, 10, f"Customer: {params.get('customer_name', '')} ({params.get('customer_email', '')})")
    y -= 16
    draw_text(45, y, 10, f"Payment Method: {params.get('method', '')}")
    y -= 16
    draw_text(45, y, 10, f"Transaction Reference: {params.get('transaction_ref', '')}")
    y -= 16
    draw_text(45, y, 10, f"Verification Status: {params.get('status', '')}", True)
    y -= 24
    draw_line(y)
    y -= 24
    draw_text(45, y, 13, f"Total Amount: Rs. {float(params.get('amount', 0)):.2f}", True)
    y -= 28
    draw_text(45, y, 9, 'This is a computer-generated verified payment receipt.')
    return _build_pdf_document(lines)


# ---------------- NOTIFICATIONS & EMAILS ----------------
def create_notification(user_id: int, title: str, message: str, notif_type: str = 'info', related_order_id: int | None = None) -> int:
    return execute_write(
        'INSERT INTO notifications (user_id, title, message, type, related_order_id) VALUES (?, ?, ?, ?, ?)',
        (user_id, title, message, notif_type, related_order_id),
    )


def queue_email(recipient_email: str, subject: str, body: str) -> None:
    execute_write(
        'INSERT INTO email_outbox (recipient_email, subject, body, status) VALUES (?, ?, ?, ?)',
        (recipient_email, subject, body, 'LOGGED_LOCAL'),
    )


def get_or_create_notification_prefs(user_id: int) -> dict:
    execute_write(
        '''
        INSERT OR IGNORE INTO notification_preferences (
            user_id, email_enabled, sms_enabled, whatsapp_enabled, push_enabled, marketing_consent
        ) VALUES (?, 1, 1, 1, 1, 0)
        ''',
        (user_id,),
    )
    return query_one('SELECT * FROM notification_preferences WHERE user_id = ?', (user_id,)) or {
        'user_id': user_id,
        'email_enabled': 1,
        'sms_enabled': 1,
        'whatsapp_enabled': 1,
        'push_enabled': 1,
        'marketing_consent': 0,
    }


def dispatch_multi_channel_notification(
    user_id: int,
    title: str,
    message: str,
    category: str,
    email: str | None = None,
    phone: str | None = None,
    related_order_id: int | None = None,
    qr_summary: str | None = None,
) -> dict:
    prefs = get_or_create_notification_prefs(user_id)
    if category == 'promo' and not prefs.get('marketing_consent'):
        return {'deliveredChannels': [], 'skippedPromo': True}

    delivered_channels: list[str] = []
    full_body = f'{message}\n\nOrder QR Reference: {qr_summary}' if qr_summary else message

    create_notification(user_id, title, message, category, related_order_id)

    if prefs.get('push_enabled'):
        execute_write(
            'INSERT INTO notification_dispatch_logs (user_id, channel, recipient, subject, body, status) VALUES (?, ?, ?, ?, ?, ?)',
            (user_id, 'push', f'user:{user_id}', title, message, 'PUSH_WS_DELIVERED'),
        )
        delivered_channels.append('push')

    if prefs.get('email_enabled') and email:
        status = 'SMTP_DISPATCHED' if os.environ.get('SMTP_HOST') else 'LOGGED_LOCAL'
        execute_write(
            'INSERT INTO email_outbox (recipient_email, subject, body, status) VALUES (?, ?, ?, ?)',
            (email, title, full_body, status),
        )
        execute_write(
            'INSERT INTO notification_dispatch_logs (user_id, channel, recipient, subject, body, status) VALUES (?, ?, ?, ?, ?, ?)',
            (user_id, 'email', email, title, full_body, status),
        )
        delivered_channels.append('email')

    if prefs.get('sms_enabled') and phone:
        status = 'SMS_GATEWAY_QUEUED' if os.environ.get('SMS_WEBHOOK_URL') else 'LOGGED_LOCAL'
        execute_write(
            'INSERT INTO notification_dispatch_logs (user_id, channel, recipient, subject, body, status) VALUES (?, ?, ?, ?, ?, ?)',
            (user_id, 'sms', phone, title, message, status),
        )
        delivered_channels.append('sms')

    if prefs.get('whatsapp_enabled') and phone:
        status = 'WHATSAPP_API_QUEUED' if os.environ.get('WHATSAPP_TOKEN') else 'LOGGED_LOCAL'
        execute_write(
            'INSERT INTO notification_dispatch_logs (user_id, channel, recipient, subject, body, status) VALUES (?, ?, ?, ?, ?, ?)',
            (user_id, 'whatsapp', phone, title, full_body, status),
        )
        delivered_channels.append('whatsapp')

    return {'deliveredChannels': delivered_channels, 'skippedPromo': False}


def check_low_stock_alert(product_id: int) -> None:
    cfg = get_website_settings()
    product = query_one('SELECT id, name, stock FROM food_products WHERE id = ?', (product_id,))
    if not product or int(product['stock']) > int(cfg['low_stock_threshold']):
        return
    admins = query_all("SELECT id FROM users WHERE role = 'admin' AND is_active = 1")
    for admin in admins:
        existing = query_one(
            "SELECT id FROM notifications WHERE user_id = ? AND type = 'low_stock' AND is_read = 0 AND message LIKE ?",
            (admin['id'], f"%{product['name']}%"),
        )
        if not existing:
            create_notification(
                int(admin['id']),
                'Low Stock Alert',
                f"{product['name']} has only {product['stock']} unit(s) remaining (threshold: {cfg['low_stock_threshold']}).",
                'low_stock',
            )


# ---------------- CART & ORDER HYDRATION ----------------
def get_or_create_cart(user_id: int) -> int:
    row = query_one('SELECT id FROM carts WHERE user_id = ?', (user_id,))
    if row:
        return int(row['id'])
    return execute_write('INSERT INTO carts (user_id) VALUES (?)', (user_id,))


def get_or_create_wishlist(user_id: int) -> int:
    row = query_one('SELECT id FROM wishlists WHERE user_id = ?', (user_id,))
    if row:
        return int(row['id'])
    return execute_write('INSERT INTO wishlists (user_id) VALUES (?)', (user_id,))


def build_cart_response(user_id: int, coupon_code: str | None = None) -> dict:
    cart_id = get_or_create_cart(user_id)
    items = query_all(
        '''
        SELECT ci.id as cart_item_id, ci.quantity, p.id as product_id, p.name, p.slug, p.price,
               p.is_veg, p.stock, p.is_available, p.image_url, c.name as category_name
        FROM cart_items ci
        JOIN food_products p ON p.id = ci.product_id
        JOIN categories c ON c.id = p.category_id
        WHERE ci.cart_id = ?
        ORDER BY ci.id DESC
        ''',
        (cart_id,),
    )
    cfg = get_website_settings()
    subtotal = round(sum(float(it['price']) * int(it['quantity']) for it in items), 2)

    discount_amount = 0.0
    applied_coupon = None
    coupon_error = None

    if coupon_code and coupon_code.strip():
        code = coupon_code.strip().upper()
        coupon = query_one('SELECT * FROM coupons WHERE code = ?', (code,))
        if not coupon or not coupon.get('is_active'):
            coupon_error = 'Coupon code is invalid or inactive.'
        else:
            now_iso = datetime.now(timezone.utc).isoformat()
            if str(coupon['expires_at']) < now_iso:
                coupon_error = 'This coupon has expired.'
            elif int(coupon['used_count']) >= int(coupon['usage_limit']):
                coupon_error = 'Coupon usage limit reached.'
            elif subtotal < float(coupon['min_order_amount']):
                coupon_error = f"Minimum order of ₹{coupon['min_order_amount']} required for {coupon['code']}."
            else:
                if coupon['discount_type'] == 'percentage':
                    discount_amount = min((subtotal * float(coupon['discount_value'])) / 100.0, float(coupon['max_discount']))
                else:
                    discount_amount = min(float(coupon['discount_value']), subtotal)
                discount_amount = round(discount_amount, 2)
                applied_coupon = {'code': coupon['code'], 'description': coupon['description']}

    taxable_amount = round(max(0.0, subtotal - discount_amount), 2)
    gst_rate = float(cfg['gst_rate'])
    gst_amount = round((taxable_amount * gst_rate) / 100.0, 2)
    free_threshold = float(cfg['free_delivery_threshold'])
    delivery_fee = 0.0 if subtotal == 0 or subtotal >= free_threshold else float(cfg['delivery_fee'])
    total_amount = round(taxable_amount + gst_amount + delivery_fee, 2)

    formatted_items = [
        {
            **it,
            'is_veg': bool(it['is_veg']),
            'is_available': bool(it['is_available']),
            'line_total': round(float(it['price']) * int(it['quantity']), 2),
        }
        for it in items
    ]
    return {
        'items': formatted_items,
        'subtotal': subtotal,
        'discount_amount': discount_amount,
        'applied_coupon': applied_coupon,
        'coupon_error': coupon_error,
        'taxable_amount': taxable_amount,
        'gst_rate': gst_rate,
        'gst_amount': gst_amount,
        'delivery_fee': delivery_fee,
        'free_delivery_threshold': free_threshold,
        'total_amount': total_amount,
    }


def hydrate_order(order_id: int) -> dict | None:
    order = query_one(
        '''
        SELECT o.*, u.full_name as customer_name, u.email as customer_email, u.phone as customer_phone,
               d.full_name as delivery_staff_name, d.phone as delivery_staff_phone
        FROM orders o
        JOIN users u ON u.id = o.user_id
        LEFT JOIN users d ON d.id = o.delivery_staff_id
        WHERE o.id = ?
        ''',
        (order_id,),
    )
    if not order:
        return None
    items = query_all('SELECT * FROM order_items WHERE order_id = ?', (order_id,))
    history = query_all('SELECT * FROM order_status_history WHERE order_id = ? ORDER BY id ASC', (order_id,))
    payment = query_one('SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1', (order_id,))
    try:
        address = json.loads(str(order.get('address_snapshot_json') or '{}'))
    except Exception:
        address = {}
    return {**order, 'address': address, 'items': items, 'history': history, 'payment': payment}


# ---------------- MEDIA & FOOD CHATBOT ----------------
def save_base64_upload(data_url: str, filename: str, base_dir: Path, public_prefix: str, allowed_mimes: dict[str, str], max_bytes: int = 4 * 1024 * 1024) -> dict:
    match = re.match(r'^data:([a-zA-Z0-9/+.-]+);base64,(.+)$', data_url or '')
    if not match:
        raise ValueError('Invalid file upload payload.')
    mime = match.group(1).lower()
    ext = allowed_mimes.get(mime)
    if not ext:
        raise ValueError(f'Unsupported file type ({mime}).')
    raw_bytes = base64.b64decode(match.group(2))
    if len(raw_bytes) > max_bytes:
        raise ValueError(f'File must be smaller than {round(max_bytes / (1024 * 1024))}MB.')
    base_dir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r'[^a-zA-Z0-9_-]', '_', Path(filename or 'upload').stem)[:28] or 'file'
    final_name = f'{stem}_{int(datetime.now(timezone.utc).timestamp() * 1000)}_{secrets.token_hex(4)}.{ext}'
    target_path = resolve_safe_path(base_dir, final_name)
    target_path.write_bytes(raw_bytes)
    return {'url': f'{public_prefix}/{final_name}', 'fileName': final_name, 'mime': mime}


def resolve_original_food_photo(name: str = '', category_slug: str = '') -> str:
    slug = (category_slug or '').lower()
    mapping = {
        'biryani': '/src/assets/images/photo_biryani_handi_1797061832948.jpg',
        'pizza': '/src/assets/images/cat_pizza_burgers_1797061015012.jpg',
        'burgers': '/src/assets/images/photo_burger_fries_1797061837352.jpg',
        'breakfast': '/src/assets/images/cat_south_indian_breakfast_1797061019090.jpg',
        'chinese-food': '/src/assets/images/cat_chinese_food_1797061023446.jpg',
        'beverages': '/src/assets/images/cat_beverages_juices_1797061027556.jpg',
        'desserts': '/src/assets/images/cat_desserts_cakes_1797061031522.jpg',
    }
    return mapping.get(slug, '/src/assets/images/cat_indian_biryani_1797061010625.jpg')


_RESTRICTED_CHATBOT_MSG = (
    "I'm here to help with our food shop, including menus, food prices, ingredients, "
    "availability, and order-related questions. Please ask me something about our food services."
)
_NON_FOOD_TOPICS = (
    'python', 'javascript', 'react code', 'programming', 'politics', 'election', 'president',
    'prime minister', 'movie', 'actor', 'cricket', 'football', 'solve equation', 'calculus',
    'algebra', 'quantum', 'weather', 'stock market', 'bitcoin', 'crypto', 'relationship advice',
    'write an essay', 'poem about', 'homework',
)
_FOOD_KEYWORDS = (
    'food', 'menu', 'dish', 'price', 'cost', 'rupee', 'inr', 'ingredient', 'veg', 'non-veg',
    'vegetarian', 'biryani', 'pizza', 'burger', 'dosa', 'idli', 'parotta', 'chapati', 'paneer',
    'chicken', 'fish', 'rice', 'noodle', 'chinese', 'indian', 'snack', 'breakfast', 'lunch',
    'dinner', 'dessert', 'cake', 'ice cream', 'juice', 'coffee', 'tea', 'chai', 'order', 'track',
    'status', 'delivery', 'cart', 'coupon', 'discount', 'offer', 'recommend', 'popular', 'bestseller',
    'available', 'stock', 'spicy', 'sweet', 'eat', 'hungry', 'meal', 'thali', 'fries', 'sandwich',
    'samosa', 'momo', 'hello', 'hi', 'hey', 'help',
)
_STOP_WORDS = {
    'what', 'with', 'have', 'show', 'give', 'tell', 'about', 'under', 'best',
    'some', 'food', 'menu', 'price', 'ingredients', 'please',
}


def _to_chat_card(p: dict) -> dict:
    return {
        'id': int(p['id']),
        'name': p['name'],
        'price': float(p['price']),
        'is_veg': bool(p['is_veg']),
        'is_available': bool(p['is_available']),
        'image_url': p['image_url'],
        'category_name': p['category_name'],
        'ingredients': p['ingredients'],
    }


def handle_food_chatbot_query(message: str, user_id: int | None = None) -> dict:
    lower = (message or '').strip().lower()
    hits_restricted = any(topic in lower for topic in _NON_FOOD_TOPICS)
    hits_food = any(kw in lower for kw in _FOOD_KEYWORDS)

    all_products = query_all(
        '''
        SELECT p.id, p.name, p.price, p.is_veg, p.is_available, p.stock, p.image_url,
               p.ingredients, p.description, p.rating, p.sales_count, c.name as category_name
        FROM food_products p
        JOIN categories c ON c.id = p.category_id
        '''
    )
    tokens = [w for w in re.sub(r'[^a-z0-9\s]', ' ', lower).split() if len(w) >= 3 and w not in _STOP_WORDS]
    matched = [
        p for p in all_products
        if any(t in f"{p['name']} {p['category_name']} {p['ingredients']} {p['description']}".lower() for t in tokens)
    ]

    if hits_restricted or (not hits_food and not matched):
        return {'reply': _RESTRICTED_CHATBOT_MSG, 'products': []}

    if 'order' in lower and any(w in lower for w in ('status', 'track', 'my')):
        if not user_id:
            return {
                'reply': 'Please sign in to your customer account so I can securely look up your order status and delivery updates.',
                'products': [],
            }
        recent_orders = query_all(
            'SELECT order_number, order_status, delivery_status, total_amount, payment_status FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 3',
            (user_id,),
        )
        if not recent_orders:
            return {
                'reply': 'You have not placed any orders yet! Would you like me to recommend our top-rated Chicken Biryani, Masala Dosa, or Margherita Pizza?',
                'products': [_to_chat_card(p) for p in all_products if p['is_available'] == 1][:3],
            }
        lines = [
            f"• {o['order_number']}: {str(o['order_status']).replace('_', ' ')} ({o['delivery_status']}) — ₹{float(o['total_amount']):.0f} [{o['payment_status']}]"
            for o in recent_orders
        ]
        return {'reply': 'Here are your latest orders from our kitchen:\n' + '\n'.join(lines), 'products': []}

    if any(w in lower for w in ('coupon', 'offer', 'discount')):
        coupons = query_all('SELECT code, description FROM coupons WHERE is_active = 1')
        if not coupons:
            return {'reply': 'There are currently no active coupons.', 'products': []}
        lines = [f"• {c['code']}: {c['description']}" for c in coupons]
        return {'reply': 'Active food shop offers you can apply at checkout:\n' + '\n'.join(lines), 'products': []}

    if 'delivery' in lower and 'order' not in lower:
        cfg = get_website_settings()
        return {
            'reply': f"We deliver fresh across Bengaluru! Delivery is ₹{cfg['delivery_fee']} and FREE on orders above ₹{cfg['free_delivery_threshold']}. Applicable GST is {cfg['gst_rate']}%.",
            'products': [],
        }

    candidates = matched if matched else all_products
    if 'veg' in lower and 'non-veg' not in lower and 'non veg' not in lower:
        candidates = [p for p in candidates if int(p['is_veg']) == 1]
    elif 'non-veg' in lower or 'non veg' in lower:
        candidates = [p for p in candidates if int(p['is_veg']) == 0]

    price_match = re.search(r'under\s*(?:rs\.?|₹)?\s*(\d+)', lower)
    if price_match:
        max_p = float(price_match.group(1))
        candidates = [p for p in candidates if float(p['price']) <= max_p]

    available = [p for p in candidates if int(p['is_available']) == 1 and int(p['stock']) > 0]
    pool = available if available else candidates
    top = sorted(pool, key=lambda x: int(x['sales_count']), reverse=True)[:4]

    if not top:
        return {
            'reply': 'I could not find an exact dish matching that filter in our kitchen right now. Try asking for Biryani, Dosa, Pizza, Burgers, Chinese, or Beverages!',
            'products': [],
        }

    if 'ingredient' in lower:
        d = top[0]
        avail_txt = f"Currently in stock ({d['stock']} left)." if d['is_available'] and d['stock'] > 0 else 'Currently out of stock.'
        return {
            'reply': f"{d['name']} (₹{d['price']}, {'Veg' if d['is_veg'] else 'Non-Veg'}) is prepared with: {d['ingredients']}. {avail_txt}",
            'products': [_to_chat_card(d)],
        }

    summary_lines = [
        f"• {p['name']} ({p['category_name']}) — ₹{p['price']} · {'Veg' if p['is_veg'] else 'Non-Veg'} · {'In Stock' if p['stock'] > 0 else 'Out of Stock'}"
        for p in top
    ]
    return {
        'reply': 'Here are fresh dishes from our live menu matching your request:\n' + '\n'.join(summary_lines),
        'products': [_to_chat_card(p) for p in top],
    }
