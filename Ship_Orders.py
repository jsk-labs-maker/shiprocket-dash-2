"""
Ship Orders Dashboard — Full Automated Pipeline
=================================================
1. Fetch new orders
2. Ship orders (assign AWB)
3. Schedule pickup
4. Generate manifest
5. Download labels
6. Sort labels by Courier + SKU (Shiprocket Dash 2.0)
7. Detect duplicate contacts
8. Output final ZIP with everything

Built by JSK Labs — Shiprocket Dash 2.0
"""

import streamlit as st
import sys
import os
import io
import re
import csv
import time
import zipfile
import requests
from datetime import datetime, timedelta
from collections import defaultdict, Counter
from pypdf import PdfReader, PdfWriter

# Ensure root directory is in path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from shiprocket_api import ShiprocketAPI

st.set_page_config(
    page_title="Ship Orders | Shiprocket Dash 2.0",
    page_icon="🚀",
    layout="wide"
)

# --- Custom CSS ---
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&family=JetBrains+Mono:wght@400;500&display=swap');
    .stApp { font-family: 'DM Sans', sans-serif; }
    
    .hero-container {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #334155 100%);
        border-radius: 16px; padding: 2rem 2.5rem; margin-bottom: 1.5rem; border: 1px solid #334155;
    }
    .hero-title { font-size: 2rem; font-weight: 700; color: #f8fafc; margin: 0 0 0.3rem 0; }
    .hero-subtitle { font-size: 0.95rem; color: #94a3b8; margin: 0; }
    .hero-badge {
        display: inline-block; background: linear-gradient(135deg, #10b981, #059669);
        color: white; padding: 0.2rem 0.7rem; border-radius: 20px;
        font-size: 0.7rem; font-weight: 700; letter-spacing: 0.5px;
        text-transform: uppercase; margin-bottom: 0.7rem;
    }
    .metric-card {
        background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px;
        padding: 1.2rem 1.5rem; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,0.04);
    }
    .metric-value {
        font-family: 'JetBrains Mono', monospace; font-size: 2rem;
        font-weight: 700; color: #0f172a; line-height: 1; margin-bottom: 0.3rem;
    }
    .metric-label {
        font-size: 0.8rem; color: #64748b; font-weight: 500;
        text-transform: uppercase; letter-spacing: 0.5px;
    }
    .metric-value.text-indigo { color: #6366f1; }
    .metric-value.text-emerald { color: #10b981; }
    .metric-value.text-amber { color: #f59e0b; }
    .metric-value.text-rose { color: #f43f5e; }
    
    .step-card {
        border-radius: 12px; padding: 1rem 1.5rem; margin: 0.5rem 0;
        border: 1px solid #e2e8f0;
    }
    .step-active { background: #eff6ff; border-color: #6366f1; }
    .step-done { background: #f0fdf4; border-color: #10b981; }
    .step-error { background: #fef2f2; border-color: #f43f5e; }
    .step-waiting { background: #f8fafc; border-color: #e2e8f0; opacity: 0.6; }
    .step-title { font-weight: 700; font-size: 0.95rem; margin-bottom: 0.2rem; }
    .step-detail { font-size: 0.8rem; color: #64748b; }
    
    .result-success {
        background: #d1fae5; border: 1px solid #10b981; border-radius: 8px;
        padding: 0.4rem 1rem; margin: 0.2rem 0; font-size: 0.82rem; color: #065f46;
    }
    .result-fail {
        background: #fee2e2; border: 1px solid #f43f5e; border-radius: 8px;
        padding: 0.4rem 1rem; margin: 0.2rem 0; font-size: 0.82rem; color: #991b1b;
    }
    
    .section-header {
        font-size: 1.1rem; font-weight: 700; color: #0f172a;
        margin: 1.5rem 0 0.8rem 0; padding-bottom: 0.5rem; border-bottom: 2px solid #e2e8f0;
    }
    
    .wallet-card {
        background: linear-gradient(135deg, #10b981, #059669);
        border-radius: 12px; padding: 1rem 1.5rem; color: white; text-align: center;
    }
    .wallet-amount { font-family: 'JetBrains Mono', monospace; font-size: 1.8rem; font-weight: 700; }
    .wallet-label { font-size: 0.75rem; opacity: 0.8; text-transform: uppercase; letter-spacing: 0.5px; }
    
    .pipeline-step {
        background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px;
        padding: 0.8rem 1.2rem; margin: 0.4rem 0;
    }
    .pipeline-done { background: #f0fdf4; border-color: #10b981; }
    .pipeline-active { background: #eff6ff; border-color: #6366f1; }
    .pipeline-error { background: #fef2f2; border-color: #f43f5e; }
    
    .footer { text-align: center; padding: 2rem 0 1rem 0; color: #94a3b8; font-size: 0.8rem; }
    
    .courier-badge {
        display: inline-block; padding: 0.15rem 0.6rem; border-radius: 6px;
        font-size: 0.75rem; font-weight: 600;
    }
    .courier-ekart { background: #dbeafe; color: #1e40af; }
    .courier-delhivery { background: #fce7f3; color: #9d174d; }
    .courier-xpressbees { background: #d1fae5; color: #065f46; }
    .courier-shadowfax { background: #ede9fe; color: #5b21b6; }
    .courier-bluedart { background: #e0f2fe; color: #075985; }
</style>
""", unsafe_allow_html=True)


# ============================================================
# LABEL SORTER FUNCTIONS (embedded from app.py)
# ============================================================

def normalize_sku(sku_raw: str) -> str:
    return re.sub(r'[^\w\-]', '', sku_raw.replace(' ', '-'))[:50]

def extract_label_info(page_text: str) -> dict:
    info = {
        'courier': 'Unknown', 'sku': 'Unknown',
        'date': datetime.now().strftime('%Y-%m-%d'),
        'order_id': None, 'phone': None, 'customer_name': None,
    }
    for pattern, name in [(r'Ekart', 'Ekart'), (r'Delhivery', 'Delhivery'),
        (r'Xpressbees', 'Xpressbees'), (r'BlueDart', 'BlueDart'), (r'DTDC', 'DTDC'),
        (r'Shadowfax', 'Shadowfax'), (r'Ecom\s*Express', 'EcomExpress')]:
        if re.search(pattern, page_text, re.IGNORECASE):
            info['courier'] = name; break
    
    sku_block = re.search(r'Item\nSKU\nQty\nPrice\nTotal\n(.+?)\n(\d+)\n₹', page_text, re.DOTALL)
    if sku_block:
        lines = sku_block.group(1).strip().split('\n')
        sku_lines = []
        for line in reversed(lines):
            s = line.strip()
            if '...' in s or len(s) > 40 or '|' in s: break
            sku_lines.insert(0, s)
        if sku_lines:
            info['sku'] = normalize_sku(' '.join(sku_lines))
    
    dm = re.search(r'Invoice Date:\s*(\d{2}/\d{2}/\d{4})', page_text)
    if dm:
        try: info['date'] = datetime.strptime(dm.group(1), '%d/%m/%Y').strftime('%Y-%m-%d')
        except: pass
    else:
        dm = re.search(r'Invoice Date:\s*(\d{4}-\d{2}-\d{2})', page_text)
        if dm: info['date'] = dm.group(1)
    
    om = re.search(r'Order#:\s*(\d+)', page_text)
    if om: info['order_id'] = om.group(1).strip()
    
    stb = re.search(r'Ship To\n(.+?)Dimensions:', page_text, re.DOTALL)
    if stb:
        pm = re.search(r'\b(\d{10})\b', stb.group(1))
        if pm and pm.group(1)[0] in '6789':
            info['phone'] = pm.group(1)
    
    nm = re.search(r'Ship To\n([^\n]+)', page_text)
    if nm and not nm.group(1).strip().isdigit():
        info['customer_name'] = nm.group(1).strip()
    
    return info


def sort_labels_from_pdf_bytes(pdf_bytes: bytes, filter_duplicates: bool = True):
    """Sort labels from PDF bytes. Returns (zip_bytes, results, total, dup_info)."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)
    
    all_labels = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ''
        info = extract_label_info(text)
        info['page_index'] = i
        all_labels.append(info)
    
    # Detect duplicates by phone
    phone_map = defaultdict(list)
    for idx, label in enumerate(all_labels):
        if label['phone']:
            phone_map[label['phone']].append(idx)
    duplicate_phones = {p: idx for p, idx in phone_map.items() if len(idx) > 1}
    
    # Filter
    dup_pages = set()
    if filter_duplicates and duplicate_phones:
        for phone, indices in duplicate_phones.items():
            for di in indices[1:]:
                dup_pages.add(all_labels[di]['page_index'])
    
    # Group
    groups = defaultdict(list)
    for label in all_labels:
        if label['page_index'] not in dup_pages:
            key = (label['date'], label['courier'], label['sku'])
            groups[key].append(label['page_index'])
    
    # Build result PDFs
    sorted_pdfs = {}
    results = []
    for (date, courier, sku), page_indices in sorted(groups.items()):
        filename = f"{date}_{courier}_{sku}.pdf"
        writer = PdfWriter()
        for idx in page_indices:
            writer.add_page(reader.pages[idx])
        buf = io.BytesIO()
        writer.write(buf)
        sorted_pdfs[filename] = buf.getvalue()
        results.append({'file': filename, 'date': date, 'courier': courier, 'sku': sku, 'labels': len(page_indices)})
    
    # Duplicate orders PDF
    dup_pdf_bytes = None
    if dup_pages:
        dw = PdfWriter()
        for pi in sorted(dup_pages):
            dw.add_page(reader.pages[pi])
        dbuf = io.BytesIO()
        dw.write(dbuf)
        dup_pdf_bytes = dbuf.getvalue()
    
    # Duplicate contacts CSV
    dup_csv = None
    if duplicate_phones:
        csv_buf = io.StringIO()
        w = csv.writer(csv_buf)
        w.writerow(['Phone Number', 'Occurrences', 'Order IDs', 'Customer Names', 'SKUs', 'Couriers'])
        for phone, indices in sorted(duplicate_phones.items(), key=lambda x: len(x[1]), reverse=True):
            labels = [all_labels[i] for i in indices]
            w.writerow([
                phone, len(indices),
                ', '.join(filter(None, [l.get('order_id', '') for l in labels])),
                ', '.join(filter(None, [l.get('customer_name', '') for l in labels])),
                ', '.join(set(filter(None, [l.get('sku', '') for l in labels]))),
                ', '.join(set(filter(None, [l.get('courier', '') for l in labels]))),
            ])
        dup_csv = csv_buf.getvalue()
    
    return sorted_pdfs, results, total_pages, {
        'dup_phone_count': len(duplicate_phones),
        'dup_removed': len(dup_pages),
        'dup_phones': duplicate_phones,
        'all_labels': all_labels,
        'dup_pdf_bytes': dup_pdf_bytes,
        'dup_csv': dup_csv,
    }


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def get_api():
    if 'shiprocket_api' not in st.session_state: return None
    return st.session_state['shiprocket_api']

def extract_orders_list(data):
    if isinstance(data, dict):
        d = data.get('data', data)
        if isinstance(d, list): return d
        if isinstance(d, dict) and 'data' in d:
            return d['data'] if isinstance(d['data'], list) else []
    return []

def extract_shipment_id(order):
    s = order.get('shipments', {})
    if isinstance(s, list) and s: return s[0].get('id')
    if isinstance(s, dict): return s.get('id')
    return None

def get_order_display(order):
    return {
        'order_id': order.get('id', order.get('order_id', '—')),
        'channel_order_id': order.get('channel_order_id', '—'),
        'customer': order.get('customer_name', '—'),
        'phone': order.get('customer_phone', order.get('customer_phone_number', '—')),
        'city': order.get('customer_city', '—'),
        'state': order.get('customer_state', '—'),
        'pincode': order.get('customer_pincode', '—'),
        'amount': order.get('total', order.get('sub_total', '—')),
        'payment': order.get('payment_method', '—'),
        'shipment_id': extract_shipment_id(order),
        'date': order.get('created_at', order.get('order_date', '—')),
    }


# ============================================================
# UI
# ============================================================

st.markdown("""
<div class="hero-container">
    <div class="hero-badge">Automated Pipeline</div>
    <h1 class="hero-title">🚀 Ship Orders</h1>
    <p class="hero-subtitle">Ship → Pickup → Manifest → Labels → Sort → Duplicate Check — All in one click</p>
</div>
""", unsafe_allow_html=True)

# --- Login Dialog ---
@st.dialog("🔐 Login to Shiprocket")
def login_dialog():
    st.markdown("""
    <div style="text-align:center; margin-bottom: 1rem;">
        <div style="font-size: 2.5rem;">📦</div>
        <p style="color: #64748b; font-size: 0.85rem;">Enter your Shiprocket account credentials</p>
    </div>
    """, unsafe_allow_html=True)
    
    email = st.text_input("Email", placeholder="your-email@company.com")
    password = st.text_input("Password", type="password", placeholder="••••••••")
    
    st.markdown("")
    
    col1, col2 = st.columns(2)
    with col1:
        login_btn = st.button("🚀 Login", type="primary", use_container_width=True)
    with col2:
        cancel_btn = st.button("Cancel", use_container_width=True)
    
    if login_btn:
        if email and password:
            try:
                with st.spinner("Authenticating..."):
                    api = ShiprocketAPI(email=email, password=password)
                    api.authenticate()
                    st.session_state['shiprocket_api'] = api
                    st.session_state['sr_email'] = email
                    st.session_state['sr_password'] = password
                    st.session_state['logged_in'] = True
                st.success("✅ Logged in successfully!")
                time.sleep(0.5)
                st.rerun()
            except Exception as e:
                st.error(f"❌ Login failed: {str(e)}")
        else:
            st.warning("Please enter both email and password")
    
    if cancel_btn:
        st.rerun()

# --- Sidebar (only when logged in) ---
with st.sidebar:
    if st.session_state.get('logged_in'):
        st.markdown(f"### 👤 {st.session_state.get('sr_email', '')}")
        
        # Wallet Balance
        try:
            api = get_api()
            if api:
                bal = api.get_wallet_balance()
                balance = bal.get('data', {}).get('balance_amount', 'N/A')
                st.markdown(f"""
                <div class="wallet-card">
                    <div class="wallet-label">Wallet Balance</div>
                    <div class="wallet-amount">₹{balance}</div>
                </div>
                """, unsafe_allow_html=True)
        except: pass
        
        st.markdown("---")
        st.markdown("### ⚙️ Settings")
        days_back = st.slider("Orders from last N days", 1, 30, 7)
        per_page = st.selectbox("Orders per page", [20, 50, 100], index=1)
        filter_dupes = st.toggle("🔍 Remove duplicate contacts", value=True,
                                  help="Same phone number in multiple orders → remove extras")
        
        st.markdown("---")
        if st.button("🚪 Logout", use_container_width=True):
            for key in ['shiprocket_api', 'logged_in', 'new_orders', 'sr_email', 'sr_password']:
                st.session_state.pop(key, None)
            st.rerun()
    else:
        days_back = 7
        per_page = 50
        filter_dupes = True


# --- Main Content ---
api = get_api()

if not st.session_state.get('logged_in'):
    st.markdown("")
    
    # Login prompt
    st.markdown("""
    <div style="text-align: center; padding: 2rem 0;">
        <div style="font-size: 4rem; margin-bottom: 1rem;">🔐</div>
        <h3 style="color: #0f172a; margin-bottom: 0.5rem;">Login to Shiprocket</h3>
        <p style="color: #64748b; margin-bottom: 1.5rem;">Connect your Shiprocket account to start shipping orders</p>
    </div>
    """, unsafe_allow_html=True)
    
    login_col1, login_col2, login_col3 = st.columns([1, 1, 1])
    with login_col2:
        if st.button("🔑  Login with Shiprocket", type="primary", use_container_width=True):
            login_dialog()
    
    st.markdown("")
    st.markdown("")
    
    # Pipeline overview
    st.markdown('<div class="section-header">⚡ Automated Pipeline — What happens in one click</div>', unsafe_allow_html=True)
    
    steps = [
        ("1️⃣", "Ship Orders", "Assign AWB to all selected orders using auto courier"),
        ("2️⃣", "Schedule Pickup", "Request courier pickup for all shipped orders"),
        ("3️⃣", "Generate Manifest", "Create manifest document for the shipments"),
        ("4️⃣", "Download Labels", "Download label PDFs from Shiprocket"),
        ("5️⃣", "Sort Labels", "Sort by Date + Courier + SKU using Shiprocket Dash 2.0"),
        ("6️⃣", "Detect Duplicates", "Find duplicate contact numbers across orders"),
    ]
    
    cols = st.columns(3)
    for i, (icon, title, desc) in enumerate(steps):
        with cols[i % 3]:
            st.markdown(f"""
            <div class="metric-card" style="margin-bottom: 0.8rem;">
                <div style="font-size: 1.5rem; margin-bottom: 0.3rem;">{icon}</div>
                <div style="font-weight: 700; font-size: 0.9rem;">{title}</div>
                <div style="font-size: 0.75rem; color: #64748b; margin-top: 0.3rem;">{desc}</div>
            </div>
            """, unsafe_allow_html=True)
    
    st.markdown("")
    st.markdown("""
    <div class="metric-card">
        <div style="font-size: 1.5rem; margin-bottom: 0.3rem;">📥</div>
        <div style="font-weight: 700;">Final Output: One ZIP with everything</div>
        <div style="font-size: 0.8rem; color: #64748b; margin-top: 0.3rem;">
            Sorted label PDFs · Duplicate orders PDF · Duplicate contacts CSV · Manifest · Shipping results CSV
        </div>
    </div>
    """, unsafe_allow_html=True)

else:
    # ===== LOGGED IN =====
    
    # --- Step 1: Fetch Orders ---
    st.markdown('<div class="section-header">📦 Step 1 — Fetch New Orders</div>', unsafe_allow_html=True)
    
    col_fetch, col_space = st.columns([1, 3])
    with col_fetch:
        fetch_btn = st.button("🔄 Fetch New Orders", type="primary", use_container_width=True)
    
    if fetch_btn:
        try:
            with st.spinner("Fetching new orders..."):
                resp = api.get_orders(status="NEW", per_page=per_page, days=days_back)
                orders = extract_orders_list(resp)
                st.session_state['new_orders'] = orders
        except Exception as e:
            st.error(f"❌ {str(e)}")
    
    orders = st.session_state.get('new_orders', [])
    
    if orders:
        # Metrics
        m1, m2, m3, m4 = st.columns(4)
        cod_count = sum(1 for o in orders if str(o.get('payment_method', '')).upper() == 'COD')
        total_val = sum(float(o.get('total', o.get('sub_total', 0)) or 0) for o in orders)
        
        with m1: st.markdown(f'<div class="metric-card"><div class="metric-value text-indigo">{len(orders)}</div><div class="metric-label">Total Orders</div></div>', unsafe_allow_html=True)
        with m2: st.markdown(f'<div class="metric-card"><div class="metric-value text-amber">{cod_count}</div><div class="metric-label">COD</div></div>', unsafe_allow_html=True)
        with m3: st.markdown(f'<div class="metric-card"><div class="metric-value text-emerald">{len(orders) - cod_count}</div><div class="metric-label">Prepaid</div></div>', unsafe_allow_html=True)
        with m4: st.markdown(f'<div class="metric-card"><div class="metric-value">₹{total_val:,.0f}</div><div class="metric-label">Total Value</div></div>', unsafe_allow_html=True)
        
        st.markdown("")
        
        # Order list with checkboxes
        select_all = st.checkbox("☑️ Select all orders", value=True)
        
        selected = []
        for idx, order in enumerate(orders):
            d = get_order_display(order)
            c1, c2, c3, c4 = st.columns([0.3, 3, 2, 1.2])
            with c1:
                sel = st.checkbox("", value=select_all, key=f"ord_{idx}", label_visibility="collapsed")
                if sel: selected.append(order)
            with c2:
                products = order.get('products', [])
                items = " · ".join(p.get('name', '')[:35] for p in products[:2]) if products else ""
                st.markdown(f"**{d['customer']}** — {d['phone']}")
                st.caption(f"#{d['channel_order_id']} · {items}")
            with c3:
                st.markdown(f"📍 {d['city']}, {d['state']} — {d['pincode']}")
            with c4:
                st.markdown(f"**₹{d['amount']}** · {d['payment']}")
        
        # --- Step 2: SHIP ALL ---
        st.markdown("")
        st.markdown("---")
        
        if selected:
            st.markdown(f'<div class="section-header">🚀 Step 2 — Ship {len(selected)} Orders (Full Pipeline)</div>', unsafe_allow_html=True)
            
            st.markdown("""
            Clicking the button below will automatically:
            **Ship orders → Schedule pickup → Generate manifest → Download labels → Sort labels → Detect duplicates**
            """)
            
            run_pipeline = st.button(
                f"⚡ Ship & Process {len(selected)} Orders",
                type="primary", use_container_width=True
            )
            
            if run_pipeline:
                # Collect shipment IDs
                shipment_ids = []
                order_map = {}  # sid -> order
                for order in selected:
                    sid = extract_shipment_id(order)
                    if sid:
                        shipment_ids.append(sid)
                        order_map[sid] = order
                
                if not shipment_ids:
                    st.error("❌ No shipment IDs found. Orders may need to be processed first in Shiprocket dashboard.")
                else:
                    pipeline_status = st.empty()
                    progress = st.progress(0, text="Starting pipeline...")
                    
                    total_steps = len(shipment_ids) + 4  # ship each + pickup + manifest + labels + sort
                    current_step = 0
                    
                    # ========== STEP 2A: SHIP ORDERS ==========
                    st.markdown('<div class="section-header">🚀 Shipping Orders</div>', unsafe_allow_html=True)
                    
                    ship_results = []
                    shipped_sids = []
                    
                    for i, sid in enumerate(shipment_ids):
                        current_step += 1
                        progress.progress(current_step / total_steps, text=f"Shipping order {i+1}/{len(shipment_ids)}...")
                        
                        try:
                            result = api.assign_awb(sid)
                            success = result.get('awb_assign_status') == 1
                            
                            awb = '—'
                            courier = '—'
                            if success:
                                resp_data = result.get('response', {}).get('data', {})
                                awb = resp_data.get('awb_code', '—')
                                courier = resp_data.get('courier_name', '—')
                                shipped_sids.append(sid)
                                st.markdown(f'<div class="result-success">✅ #{sid} → AWB: {awb} · {courier}</div>', unsafe_allow_html=True)
                            else:
                                msg = result.get('message', 'Unknown error')
                                st.markdown(f'<div class="result-fail">❌ #{sid} → {msg}</div>', unsafe_allow_html=True)
                            
                            ship_results.append({
                                'shipment_id': sid, 'success': success,
                                'awb': awb, 'courier': courier,
                                'customer': get_order_display(order_map.get(sid, {})).get('customer', '—'),
                            })
                        except Exception as e:
                            ship_results.append({'shipment_id': sid, 'success': False, 'awb': '—', 'courier': '—', 'error': str(e)})
                            st.markdown(f'<div class="result-fail">❌ #{sid} → {str(e)}</div>', unsafe_allow_html=True)
                        
                        time.sleep(0.5)
                    
                    success_count = sum(1 for r in ship_results if r.get('success'))
                    fail_count = len(ship_results) - success_count
                    
                    sc1, sc2 = st.columns(2)
                    with sc1: st.markdown(f'<div class="metric-card"><div class="metric-value text-emerald">{success_count}</div><div class="metric-label">Shipped</div></div>', unsafe_allow_html=True)
                    with sc2:
                        clr = "text-rose" if fail_count > 0 else "text-emerald"
                        st.markdown(f'<div class="metric-card"><div class="metric-value {clr}">{fail_count}</div><div class="metric-label">Failed</div></div>', unsafe_allow_html=True)
                    
                    # ========== STEP 2B: SCHEDULE PICKUP ==========
                    pickup_result = None
                    if shipped_sids:
                        current_step += 1
                        progress.progress(current_step / total_steps, text="Scheduling pickup...")
                        st.markdown('<div class="section-header">📞 Scheduling Pickup</div>', unsafe_allow_html=True)
                        
                        try:
                            pickup_date = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
                            pickup_result = api.request_pickup(shipped_sids, pickup_date)
                            st.markdown(f'<div class="result-success">✅ Pickup scheduled for {pickup_date} — {len(shipped_sids)} shipments</div>', unsafe_allow_html=True)
                        except Exception as e:
                            st.markdown(f'<div class="result-fail">❌ Pickup scheduling failed: {str(e)}</div>', unsafe_allow_html=True)
                    
                    # ========== STEP 2C: GENERATE MANIFEST ==========
                    manifest_result = None
                    if shipped_sids:
                        current_step += 1
                        progress.progress(current_step / total_steps, text="Generating manifest...")
                        st.markdown('<div class="section-header">📋 Generating Manifest</div>', unsafe_allow_html=True)
                        
                        try:
                            manifest_result = api.get_manifest(shipped_sids)
                            manifest_url = manifest_result.get('manifest_url', '')
                            if manifest_url:
                                st.markdown(f'<div class="result-success">✅ Manifest generated</div>', unsafe_allow_html=True)
                            else:
                                st.markdown(f'<div class="result-success">✅ Manifest request sent (may take a moment to generate)</div>', unsafe_allow_html=True)
                        except Exception as e:
                            st.markdown(f'<div class="result-fail">⚠️ Manifest: {str(e)}</div>', unsafe_allow_html=True)
                    
                    # ========== STEP 2D: DOWNLOAD LABELS ==========
                    label_pdf_bytes = None
                    if shipped_sids:
                        current_step += 1
                        progress.progress(current_step / total_steps, text="Downloading labels...")
                        st.markdown('<div class="section-header">🏷️ Downloading Labels</div>', unsafe_allow_html=True)
                        
                        try:
                            # Download in batches of 50
                            all_label_bytes = []
                            for batch_start in range(0, len(shipped_sids), 50):
                                batch = shipped_sids[batch_start:batch_start+50]
                                batch_bytes = api.generate_label(batch)
                                if isinstance(batch_bytes, bytes):
                                    all_label_bytes.append(batch_bytes)
                                time.sleep(1)
                            
                            if all_label_bytes:
                                # Merge all label PDFs
                                if len(all_label_bytes) == 1:
                                    label_pdf_bytes = all_label_bytes[0]
                                else:
                                    merger = PdfWriter()
                                    for lb in all_label_bytes:
                                        reader = PdfReader(io.BytesIO(lb))
                                        for page in reader.pages:
                                            merger.add_page(page)
                                    merge_buf = io.BytesIO()
                                    merger.write(merge_buf)
                                    label_pdf_bytes = merge_buf.getvalue()
                                
                                page_count = len(PdfReader(io.BytesIO(label_pdf_bytes)).pages)
                                st.markdown(f'<div class="result-success">✅ Downloaded {page_count} label pages</div>', unsafe_allow_html=True)
                            else:
                                st.markdown(f'<div class="result-fail">⚠️ No label data returned</div>', unsafe_allow_html=True)
                        except Exception as e:
                            st.markdown(f'<div class="result-fail">❌ Label download failed: {str(e)}</div>', unsafe_allow_html=True)
                    
                    # ========== STEP 2E: SORT LABELS + DUPLICATE CHECK ==========
                    sorted_pdfs = {}
                    sort_results = []
                    dup_info = {}
                    
                    if label_pdf_bytes:
                        current_step += 1
                        progress.progress(current_step / total_steps, text="Sorting labels & checking duplicates...")
                        st.markdown('<div class="section-header">📦 Sorting Labels & Detecting Duplicates</div>', unsafe_allow_html=True)
                        
                        try:
                            sorted_pdfs, sort_results, total_labels, dup_info = sort_labels_from_pdf_bytes(
                                label_pdf_bytes, filter_duplicates=filter_dupes
                            )
                            
                            st.markdown(f'<div class="result-success">✅ Sorted {total_labels} labels into {len(sort_results)} files</div>', unsafe_allow_html=True)
                            
                            if dup_info.get('dup_phone_count', 0) > 0:
                                st.markdown(f'<div class="result-fail">⚠️ Found {dup_info["dup_phone_count"]} duplicate contact(s) — {dup_info["dup_removed"]} labels removed</div>', unsafe_allow_html=True)
                            
                            # Show sorted file summary
                            for r in sort_results:
                                badge_class = f"courier-{r['courier'].lower()}"
                                st.markdown(f"""
                                <div class="pipeline-done" style="display:flex; justify-content:space-between; align-items:center;">
                                    <div><span class="courier-badge {badge_class}">{r['courier']}</span> <strong>{r['sku'].replace('-',' ')}</strong></div>
                                    <div><span style="font-family:'JetBrains Mono'; font-size:0.85rem;">{r['labels']} labels</span> · {r['date']}</div>
                                </div>
                                """, unsafe_allow_html=True)
                        except Exception as e:
                            st.markdown(f'<div class="result-fail">❌ Sorting failed: {str(e)}</div>', unsafe_allow_html=True)
                    
                    progress.progress(1.0, text="✅ Pipeline complete!")
                    
                    # ========== BUILD FINAL ZIP ==========
                    st.markdown('<div class="section-header">📥 Final Output</div>', unsafe_allow_html=True)
                    
                    final_zip = io.BytesIO()
                    with zipfile.ZipFile(final_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
                        # Sorted label PDFs
                        for filename, pdf_data in sorted_pdfs.items():
                            zf.writestr(f"sorted_labels/{filename}", pdf_data)
                        
                        # Duplicate orders PDF
                        if dup_info.get('dup_pdf_bytes'):
                            zf.writestr("_DUPLICATE_ORDERS.pdf", dup_info['dup_pdf_bytes'])
                        
                        # Duplicate contacts CSV
                        if dup_info.get('dup_csv'):
                            zf.writestr("_DUPLICATE_CONTACTS.csv", dup_info['dup_csv'])
                        
                        # Original merged labels PDF
                        if label_pdf_bytes:
                            zf.writestr("_ALL_LABELS_RAW.pdf", label_pdf_bytes)
                        
                        # Manifest PDF (download if URL available)
                        if manifest_result and manifest_result.get('manifest_url'):
                            try:
                                m_resp = requests.get(manifest_result['manifest_url'])
                                if m_resp.status_code == 200:
                                    zf.writestr("_MANIFEST.pdf", m_resp.content)
                            except: pass
                        
                        # Ship results CSV
                        csv_buf = io.StringIO()
                        w = csv.writer(csv_buf)
                        w.writerow(['Shipment ID', 'Success', 'AWB', 'Courier', 'Customer'])
                        for r in ship_results:
                            w.writerow([r.get('shipment_id'), r.get('success'), r.get('awb'), r.get('courier'), r.get('customer', '')])
                        zf.writestr("_SHIPPING_RESULTS.csv", csv_buf.getvalue())
                    
                    final_zip.seek(0)
                    
                    # Summary metrics
                    st.markdown("")
                    f1, f2, f3, f4 = st.columns(4)
                    with f1: st.markdown(f'<div class="metric-card"><div class="metric-value text-emerald">{success_count}</div><div class="metric-label">Orders Shipped</div></div>', unsafe_allow_html=True)
                    with f2: st.markdown(f'<div class="metric-card"><div class="metric-value text-indigo">{len(sort_results)}</div><div class="metric-label">Sorted Files</div></div>', unsafe_allow_html=True)
                    with f3:
                        dc = dup_info.get('dup_phone_count', 0)
                        clr = "text-rose" if dc > 0 else "text-emerald"
                        st.markdown(f'<div class="metric-card"><div class="metric-value {clr}">{dc}</div><div class="metric-label">Duplicate Contacts</div></div>', unsafe_allow_html=True)
                    with f4: st.markdown(f'<div class="metric-card"><div class="metric-value text-amber">{fail_count}</div><div class="metric-label">Failed</div></div>', unsafe_allow_html=True)
                    
                    st.markdown("")
                    
                    # Download button
                    dl1, dl2, dl3 = st.columns([1, 2, 1])
                    with dl2:
                        st.download_button(
                            label="📥  Download Everything (ZIP)",
                            data=final_zip,
                            file_name=f"shipped_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip",
                            mime="application/zip",
                            type="primary",
                            use_container_width=True
                        )
                    
                    st.markdown("")
                    st.caption("""
                    **ZIP contents:** `sorted_labels/` (PDFs by Courier+SKU) · `_DUPLICATE_ORDERS.pdf` · `_DUPLICATE_CONTACTS.csv` · 
                    `_MANIFEST.pdf` · `_SHIPPING_RESULTS.csv` · `_ALL_LABELS_RAW.pdf`
                    """)
        else:
            st.caption("Select orders above to run the pipeline")
    
    elif st.session_state.get('new_orders') is not None:
        st.info("No new orders found. Try increasing the date range in sidebar settings.")

# --- Footer ---
st.markdown('<div class="footer">Built with ❤️ by <strong>JSK Labs</strong> · Shiprocket Dash 2.0</div>', unsafe_allow_html=True)
