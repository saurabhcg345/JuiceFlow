"""Owner dashboard for sales, collections, order activity, and stock alerts."""

import pandas as pd
import plotly.express as px
import streamlit as st

from juiceflow.services.reports import ReportsService
from juiceflow.services.settings import SettingsService
from juiceflow.utils.money import format_money
from juiceflow.utils.quantities import format_quantity


def render_dashboard_page():
    st.markdown("<header class='jf-header'><h1>Good day, shop owner</h1><p>Your shop at a glance.</p></header>", unsafe_allow_html=True)
    service = ReportsService()
    data = service.dashboard()
    currency = SettingsService().get_shop_configuration().currency_code
    st.caption(f"Business date: {data['business_date']}")

    metrics = st.columns(4)
    metrics[0].metric("Today's sales", format_money(data['sales_paise'], currency))
    metrics[1].metric("Today's cash collected", format_money(data['cash_collected_paise'], currency))
    metrics[2].metric("Outstanding payments", format_money(data['outstanding_paise'], currency))
    metrics[3].metric("Orders today", data['orders_today'])
    st.caption("Sales are accepted order value excluding cancellations. Collections are successful Cash payments received. Outstanding is the balance on non-cancelled orders.")
    state_metrics = st.columns(3)
    state_metrics[0].metric("Preparing", data['preparing'])
    state_metrics[1].metric("Ready for pickup", data['ready'])
    state_metrics[2].metric("Delivered", data['delivered'])

    left, right = st.columns([1.2, 1], gap='large')
    with left:
        st.subheader('Sales · last 7 days')
        rows = data['sales_trend']
        if rows:
            chart_rows = [{**row, 'sales_label': format_money(row['sales_paise'], currency)} for row in rows]
            figure = px.bar(pd.DataFrame(chart_rows), x='business_date', y='sales_paise', custom_data=['sales_label'], color_discrete_sequence=['#F47B35'])
            _currency_axis(figure, [row['sales_paise'] for row in rows], currency)
            figure.update_traces(hovertemplate='%{x}<br>%{customdata[0]}<extra></extra>')
            figure.update_layout(xaxis_title='', yaxis_title='Sales', showlegend=False)
            st.plotly_chart(figure, use_container_width=True)
        else:
            st.info('No accepted sales in the last 7 days.')
    with right:
        st.subheader('Recent orders')
        if data['recent_orders']:
            recent = [{
                'Token': f"#{row['daily_token']:03d}",
                'Time': row['order_timestamp'],
                'Items': ', '.join(f"{item['quantity']} × {item['product_name_snapshot']}" for item in row['items']),
                'Total': format_money(row['grand_total_paise'], currency),
                'Status': row['status'],
                'Payment': row['payment_status'],
            } for row in data['recent_orders']]
            st.dataframe(pd.DataFrame(recent), hide_index=True, use_container_width=True)
        else:
            st.info('No orders have been placed yet.')

    st.subheader('Inventory alerts')
    inventory = data['inventory']
    alerts = inventory['out_of_stock'] + inventory['low_stock']
    if alerts:
        alert_rows = [{
            'Ingredient': row['ingredient_name'],
            'Current stock': f"{format_quantity(row['stock_micro'], row['base_unit'])} {row['base_unit']}",
            'Minimum stock': f"{format_quantity(row['minimum_micro'], row['base_unit'])} {row['base_unit']}",
            'Alert': 'Out of stock' if row['stock_micro'] <= 0 else 'Low stock',
        } for row in alerts]
        st.dataframe(pd.DataFrame(alert_rows), hide_index=True, use_container_width=True)
    else:
        st.success('No low-stock ingredients.')


def _currency_axis(figure, values, currency):
    maximum = max([int(value) for value in values] + [0])
    if maximum <= 0:
        ticks = [0]
    else:
        ticks = sorted({(maximum * step) // 4 for step in range(5)})
    figure.update_yaxes(tickmode='array', tickvals=ticks, ticktext=[format_money(value, currency) for value in ticks], rangemode='tozero')
    figure.update_traces(hovertemplate='%{x}<br>%{y:,} paise<extra></extra>')
