"""Order preparation queue, status controls, and pickup payment collection."""

from decimal import Decimal, InvalidOperation
import re
from uuid import uuid4

import streamlit as st

from juiceflow.services.orders import OrderService
from juiceflow.services.settings import SettingsService
from juiceflow.utils.errors import ValidationError
from juiceflow.utils.money import format_money


_AMOUNT_RE = re.compile(r'^\d+(?:\.\d{1,2})?$')
_MAX_SQLITE_INTEGER = 9_223_372_036_854_775_807


def _parse_amount(text):
    value = str(text).strip()
    if len(value) > 20 or not _AMOUNT_RE.fullmatch(value):
        raise ValidationError('Enter a payment amount with up to two decimal places.')
    try:
        paise = int(Decimal(value) * 100)
    except InvalidOperation as error:
        raise ValidationError('Enter a valid payment amount.') from error
    if paise <= 0 or paise > _MAX_SQLITE_INTEGER:
        raise ValidationError('Payment amount must be greater than zero and within the supported range.')
    return paise


def _elapsed(seconds):
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}h {minutes}m' if hours else f'{minutes}m {seconds}s'


def render_order_queue_page():
    st.markdown("<header class='jf-header'><h1>Order Queue</h1><p>Keep every juice moving from blender to pickup.</p></header>", unsafe_allow_html=True)
    service = OrderService()
    currency = SettingsService().get_shop_configuration().currency_code
    filters = st.tabs(['Preparing', 'Ready', 'Delivered', 'Cancelled', 'All orders'])
    statuses = ('Preparing', 'Ready', 'Delivered', 'Cancelled', None)
    for tab, status in zip(filters, statuses):
        with tab:
            orders = service.list_orders(status)
            if not orders:
                st.info('No orders in this view yet.')
                continue
            for order in orders:
                token = f"#{order['daily_token']:03d}"
                title = f"{token}  ·  {order['status']}  ·  {format_money(order['grand_total_paise'], currency)}"
                with st.expander(title, expanded=(order['status'] in ('Preparing', 'Ready'))):
                    summary, elapsed = st.columns([3, 1])
                    summary.markdown(f"**{order['order_timestamp']}**  ·  Payment **{order['payment_status']}**")
                    elapsed.metric('Elapsed', _elapsed(order['elapsed_seconds']))
                    st.markdown('**Items**')
                    for item in order['items']:
                        st.write(f"{item['quantity']} × {item['product_name_snapshot']}")
                    st.write(f"Total: **{format_money(order['grand_total_paise'], currency)}**")

                    if order['status'] == 'Preparing':
                        left, right = st.columns(2)
                        if left.button('Mark ready', key=f"queue_ready_{order['order_id']}", type='primary', use_container_width=True):
                            _change_status(service, order['order_id'], 'Ready')
                        reason = st.text_input('Cancellation reason', key=f"queue_cancel_reason_{order['order_id']}")
                        if right.button('Cancel order', key=f"queue_cancel_{order['order_id']}", use_container_width=True):
                            _change_status(service, order['order_id'], 'Cancelled', reason)
                    elif order['status'] == 'Ready':
                        if st.button('Mark delivered', key=f"queue_delivered_{order['order_id']}", type='primary'):
                            _change_status(service, order['order_id'], 'Delivered')

                    if order['payment_choice'] == 'At pickup' and order['status'] != 'Cancelled' and order['outstanding_paise'] > 0:
                        st.markdown(f"**Outstanding: {format_money(order['outstanding_paise'], currency)}**")
                        st.caption('Cash collection')
                        key_name = f"queue_payment_key_{order['order_id']}"
                        result_name = f"queue_payment_result_{order['order_id']}"
                        if result_name in st.session_state:
                            result = st.session_state[result_name]
                            if result['duplicate']:
                                st.info('This payment request was already recorded.')
                            else:
                                st.success(f"Cash payment recorded. Outstanding: {format_money(result['outstanding_paise'], currency)}")
                            if st.button('Record another cash collection', key=f"queue_next_cash_{order['order_id']}"):
                                st.session_state.pop(result_name, None)
                                st.session_state[key_name] = str(uuid4())
                                st.rerun()
                        else:
                            if key_name not in st.session_state:
                                st.session_state[key_name] = str(uuid4())
                            with st.form(f"collect_payment_{order['order_id']}"):
                                amount = st.text_input('Amount collected', value=f"{order['outstanding_paise'] // 100}.{order['outstanding_paise'] % 100:02d}")
                                submitted = st.form_submit_button('Record cash payment', type='primary')
                            if submitted:
                                try:
                                    result = service.collect_payment(
                                        order['order_id'], _parse_amount(amount), st.session_state[key_name],
                                    )
                                    st.session_state[result_name] = result
                                    st.rerun()
                                except ValidationError as error:
                                    st.error(str(error))

                    payment_history = order['payments']
                    if payment_history:
                        st.markdown('**Payment history**')
                        for payment in payment_history:
                            legacy_method = 'Cash' if payment['method'] == 'Cash' else 'Historical method'
                            reference_text = f" · Ref {payment['payment_reference']}" if payment['method'] == 'Cash' and payment['payment_reference'] else ''
                            st.caption(f"{payment['recorded_at']} · {legacy_method} · {format_money(payment['amount_paise'], currency)}{reference_text}")
                    history = service.status_history(order['order_id'])
                    if history:
                        st.markdown('**Status history**')
                        for entry in history:
                            from_text = entry['previous_status'] or 'New order'
                            reason_text = f" · {entry['reason']}" if entry['reason'] else ''
                            st.caption(f"{entry['changed_at']} · {from_text} → {entry['new_status']}{reason_text}")


def _change_status(service, order_id, status, reason=''):
    try:
        service.change_status(order_id, status, reason)
        st.rerun()
    except ValidationError as error:
        st.error(str(error))
