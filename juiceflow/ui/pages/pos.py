"""Quick billing screen."""

from html import escape
from pathlib import Path
import re
from uuid import uuid4

import streamlit as st

from juiceflow.services.orders import OrderService
from juiceflow.services.settings import SettingsService
from juiceflow.utils.errors import ValidationError
from juiceflow.utils.money import format_money


_PRODUCT_IMAGE_DIRECTORY = Path(__file__).resolve().parents[2] / "assets" / "products"


def _product_image_path(product_name):
    slug = re.sub(r"[^a-z0-9]+", "-", str(product_name).casefold()).strip("-")
    for suffix in (".png", ".webp", ".jpg", ".jpeg", ".svg"):
        candidate = _PRODUCT_IMAGE_DIRECTORY / f"{slug}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def _add(product_id):
    cart = st.session_state.setdefault('pos_cart', {})
    cart[product_id] = cart.get(product_id, 0) + 1


def _adjust(product_id, change):
    cart = st.session_state.get('pos_cart', {})
    quantity = cart.get(product_id, 0) + change
    if quantity <= 0:
        cart.pop(product_id, None)
    else:
        cart[product_id] = quantity


def render_pos_page():
    st.markdown("<header class='jf-header'><h1>Quick Billing</h1><p>Fresh orders, ready for the blender.</p></header>", unsafe_allow_html=True)
    service = OrderService()
    if 'pos_order_request_key' not in st.session_state:
        st.session_state['pos_order_request_key'] = str(uuid4())
    if st.session_state.get('pos_success'):
        order = st.session_state['pos_success']
        st.success('Order accepted — sent to preparation.')
        st.markdown(f"<section class='welcome-card' style='text-align:center'><div class='eyebrow'>YOUR PICKUP TOKEN</div><h1 style='font-size:4rem;color:#F47B35;margin:.2rem'>#{order['daily_token']:03d}</h1><h3>{format_money(order['total_paise'])}</h3><p>Order #{order['order_id']} · {order['status']} · Payment {order['payment_status']}</p></section>", unsafe_allow_html=True)
        for item in order['items']:
            st.write(f"{item['quantity']} × {item['name']}")
        if st.button('Start next order', type='primary'):
            st.session_state.pop('pos_success', None)
            st.session_state['pos_cart'] = {}
            st.session_state['pos_order_request_key'] = str(uuid4())
            st.rerun()
        return
    products, categories = service.catalog()
    currency = SettingsService().get_shop_configuration().currency_code
    if 'pos_cart' not in st.session_state:
        st.session_state['pos_cart'] = {}
    cart = st.session_state['pos_cart']
    menu, bill = st.columns([1.8, 1], gap='large')
    with menu:
        search = st.text_input('Search juices', placeholder='Try mango, orange…', key='pos_search')
        cat_names = ['All categories'] + [x['category_name'] for x in categories]
        chosen = st.selectbox('Category', cat_names, key='pos_category')
        shown = [p for p in products if (not search or search.casefold() in p['product_name'].casefold()) and (chosen == 'All categories' or p['category_name'] == chosen)]
        grid = st.columns(3, gap='medium')
        for index, product in enumerate(shown):
            with grid[index % 3]:
                product_name_html = escape(str(product['product_name']))
                image_path = _product_image_path(product['product_name'])
                if image_path:
                    st.image(str(image_path), width="stretch")
                else:
                    st.markdown(
                        "<div style='width:100%;aspect-ratio:1 / 1;display:grid;place-items:center;background:linear-gradient(135deg,#fff2d8,#e3f4df);"
                        "border:1px solid #f0e8dc;border-radius:18px;font-size:3.5rem' role='img' aria-label='Juice image unavailable'>🥤</div>",
                        unsafe_allow_html=True,
                    )
                st.markdown(
                    f"<div style='height:6rem;box-sizing:border-box;display:flex;flex-direction:column;"
                    f"justify-content:space-between;padding:.7rem 1rem .45rem;background:white;border:1px solid #f0e8dc;"
                    f"border-radius:18px;box-shadow:0 6px 18px #503d200c'>"
                    f"<b style='line-height:1.3;max-height:2.6em;overflow:hidden;display:-webkit-box;"
                    f"-webkit-line-clamp:2;-webkit-box-orient:vertical'>{product_name_html}</b>"
                    f"<span style='color:#438A58;font-weight:700'>{format_money(product['selling_price_paise'], currency)}</span></div>",
                    unsafe_allow_html=True,
                )
                if product['orderable']:
                    st.button('＋ Add', key=f"pos_add_{product['product_id']}", use_container_width=True, on_click=_add, args=(product['product_id'],))
                else:
                    st.button(product['unavailable_reason'], key=f"pos_off_{product['product_id']}", disabled=True, use_container_width=True)
        if not shown:
            st.info('No juices match those filters.')
    with bill:
        st.subheader('Your order')
        indexed = {p['product_id']:p for p in products}
        subtotal = 0
        for product_id, quantity in list(cart.items()):
            product = indexed.get(product_id)
            if not product:
                continue
            line = quantity * product['selling_price_paise']
            subtotal += line
            st.markdown(f"**{product['product_name']}**  ·  {format_money(product['selling_price_paise'], currency)} each")
            a,b,c,d = st.columns([1,1,1,1.4])
            a.button('−', key=f'pos_dec_{product_id}', on_click=_adjust, args=(product_id,-1), use_container_width=True)
            b.write(f"**{quantity}**")
            c.button('+', key=f'pos_inc_{product_id}', on_click=_adjust, args=(product_id,1), use_container_width=True)
            d.write(format_money(line, currency))
            if st.button('Remove', key=f'pos_rm_{product_id}'):
                cart.pop(product_id, None)
                st.rerun()
        st.divider()
        st.write(f"Subtotal　**{format_money(subtotal, currency)}**")
        st.markdown(f"### Total　{format_money(subtotal, currency)}")
        pay_choice = st.radio('Payment', ['Immediate', 'At pickup'], format_func=lambda x: 'Pay now' if x=='Immediate' else 'Pay at pickup', horizontal=True, key='pos_pay_choice')
        st.caption('Payment method: Cash')
        if st.button('Clear cart', disabled=not cart, key='pos_clear'):
            st.session_state['pos_clear_confirm'] = True
        if st.session_state.get('pos_clear_confirm'):
            st.warning('Clear all items from this cart?')
            yes,no = st.columns(2)
            if yes.button('Confirm clear', key='pos_clear_yes'):
                cart.clear(); st.session_state['pos_clear_confirm']=False; st.session_state['pos_order_request_key']=str(uuid4()); st.rerun()
            if no.button('Keep cart', key='pos_clear_no'):
                st.session_state['pos_clear_confirm']=False; st.rerun()
        if st.button('Place order', type='primary', use_container_width=True, disabled=not cart, key='pos_place'):
            try:
                st.session_state['pos_success'] = service.place_order(
                    cart, pay_choice, SettingsService().get_shop_configuration().timezone,
                    st.session_state['pos_order_request_key'],
                )
                st.session_state['pos_cart'] = {}
                st.rerun()
            except ValidationError as error:
                st.error(str(error))
