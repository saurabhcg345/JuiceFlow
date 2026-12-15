"""Date-filtered sales, cash collection, and stock reports."""

import pandas as pd
import plotly.express as px
import streamlit as st

from juiceflow.services.reports import ReportsService
from juiceflow.services.settings import SettingsService
from juiceflow.utils.errors import ValidationError
from juiceflow.utils.money import format_money
from juiceflow.utils.quantities import format_quantity


def render_business_reports_page():
    st.markdown("<header class='jf-header'><h1>Business Reports</h1><p>Sales, cash collections, and current stock from your shop records.</p></header>", unsafe_allow_html=True)
    service = ReportsService()
    currency = SettingsService().get_shop_configuration().currency_code
    sales_tab, collections_tab, inventory_tab = st.tabs(['Sales', 'Cash collections', 'Inventory summary'])
    with sales_tab:
        date_range = _date_range(service, 'sales')
        if date_range:
            start, end = date_range
            report = service.sales_report(start, end)
            metrics = st.columns(3)
            metrics[0].metric('Sales', format_money(report['sales_paise'], currency))
            metrics[1].metric('Orders', report['order_count'])
            metrics[2].metric('Average order value', format_money(report['average_order_value_paise'], currency))
            st.caption('Sales use accepted order totals by business date. Cancelled orders are excluded.')
            if report['daily']:
                rows = [{**row, 'sales_label': format_money(row['sales_paise'], currency)} for row in report['daily']]
                figure = px.bar(pd.DataFrame(rows), x='business_date', y='sales_paise', custom_data=['sales_label'], color_discrete_sequence=['#F47B35'])
                _currency_axis(figure, [row['sales_paise'] for row in rows], currency)
                figure.update_traces(hovertemplate='%{x}<br>%{customdata[0]}<extra></extra>')
                figure.update_layout(xaxis_title='', yaxis_title='Sales', showlegend=False)
                st.plotly_chart(figure, use_container_width=True)
            else:
                st.info('No accepted orders in this date range.')
            if report['products']:
                st.subheader('Product sales')
                product_rows = [{
                    'Product': row['product_name'], 'Quantity sold': row['quantity'],
                    'Revenue': format_money(row['revenue_paise'], currency),
                } for row in report['products']]
                st.dataframe(pd.DataFrame(product_rows), hide_index=True, use_container_width=True)
                best = report['products'][:10]
                chart_rows = [{**row, 'revenue_label': format_money(row['revenue_paise'], currency)} for row in best]
                figure = px.bar(pd.DataFrame(chart_rows), x='quantity', y='product_name', orientation='h',
                    custom_data=['revenue_label'], color_discrete_sequence=['#438A58'])
                figure.update_traces(hovertemplate='%{y}<br>%{x} sold<br>Revenue %{customdata[0]}<extra></extra>')
                figure.update_layout(xaxis_title='Quantity sold', yaxis_title='', yaxis={'categoryorder':'total ascending'}, showlegend=False)
                st.subheader('Best-selling products')
                st.plotly_chart(figure, use_container_width=True)

    with collections_tab:
        date_range = _date_range(service, 'collections')
        if date_range:
            start, end = date_range
            report = service.collections_report(start, end)
            metrics = st.columns(4)
            metrics[0].metric('Cash collected', format_money(report['cash_paise'], currency))
            metrics[1].metric('Successful cash payments', report['cash_payment_count'])
            metrics[2].metric('Outstanding on non-cancelled orders', format_money(report['outstanding_paise'], currency))
            metrics[3].metric('Historical non-Cash collections', format_money(report['non_cash_paise'], currency))
            detail = st.columns(3)
            detail[0].metric('All successful payments', report['payment_count'])
            detail[1].metric('Partially paid orders', report['partially_paid_count'])
            detail[2].metric('Unpaid orders', report['unpaid_count'])
            st.caption('Collections use successful payment records by payment date. Historical payment methods are included in the breakdown. Outstanding balances are for non-cancelled orders placed in the selected business-date range.')
            if report['daily']:
                chart_rows = [{
                    **row,
                    'method_label': 'Cash' if row['method'] == 'Cash' else f"Historical {row['method']}",
                    'amount_label': format_money(row['amount_paise'], currency),
                } for row in report['daily']]
                figure = px.bar(pd.DataFrame(chart_rows), x='collection_date', y='amount_paise', color='method_label',
                    custom_data=['amount_label'], barmode='stack',
                    color_discrete_map={'Cash':'#F47B35', 'Historical UPI':'#438A58'})
                _currency_axis(figure, [row['amount_paise'] for row in chart_rows], currency)
                figure.update_traces(hovertemplate='%{x}<br>%{customdata[0]}<extra></extra>')
                figure.update_layout(xaxis_title='', yaxis_title='Collections', legend_title='Method')
                st.plotly_chart(figure, use_container_width=True)
            if report['methods']:
                method_rows = [{
                    'Method': 'Cash' if row['method'] == 'Cash' else f"Historical {row['method']}",
                    'Successful payments': row['payment_count'],
                    'Collected': format_money(row['amount_paise'], currency),
                } for row in report['methods']]
                st.dataframe(pd.DataFrame(method_rows), hide_index=True, use_container_width=True)
            if report['outstanding_orders']:
                st.subheader('Outstanding orders')
                outstanding_rows = [{
                    'Date': row['business_date'], 'Token': f"#{row['daily_token']:03d}",
                    'Status': row['payment_status'], 'Order status': row['status'],
                    'Order total': format_money(row['grand_total_paise'], currency),
                    'Collected': format_money(row['collected_paise'], currency),
                    'Outstanding': format_money(row['outstanding_paise'], currency),
                } for row in report['outstanding_orders']]
                st.dataframe(pd.DataFrame(outstanding_rows), hide_index=True, use_container_width=True)

    with inventory_tab:
        summary = service.inventory_summary()
        active = [row for row in summary['ingredients'] if row['status'] == 'Active']
        metrics = st.columns(3)
        metrics[0].metric('Active ingredients', len(active))
        metrics[1].metric('Low stock', len(summary['low_stock']))
        metrics[2].metric('Out of stock', len(summary['out_of_stock']))
        st.caption('Current quantities come from the existing append-only inventory ledger.')
        inventory_rows = [{
            'Ingredient': row['ingredient_name'], 'Unit': row['base_unit'],
            'Current stock': format_quantity(row['stock_micro'], row['base_unit']),
            'Minimum stock': format_quantity(row['minimum_micro'], row['base_unit']),
            'Stock status': 'Out of stock' if row['stock_micro'] <= 0 else ('Low stock' if row in summary['low_stock'] else 'In stock'),
        } for row in active]
        if inventory_rows:
            st.dataframe(pd.DataFrame(inventory_rows), hide_index=True, use_container_width=True)
        else:
            st.info('No active ingredients are configured.')
        if summary['movements']:
            st.subheader('Recent stock movements')
            movement_rows = [{
                'Date': row['occurred_at'], 'Ingredient': row['ingredient_name_snapshot'],
                'Movement': row['movement_type'], 'Direction': row['direction'],
                'Quantity': f"{format_quantity(row['quantity_micro'], row['base_unit'])} {row['base_unit']}",
                'Reference': row['reference'],
            } for row in summary['movements']]
            st.dataframe(pd.DataFrame(movement_rows), hide_index=True, use_container_width=True)
        else:
            st.info('No stock movements have been recorded.')


def _date_range(service, key):
    today = service.business_today()
    period = st.selectbox('Date range', ['Today', 'This Month', 'Custom Date Range'], key=f'{key}_date_period')
    if period == 'Today':
        return today, today
    if period == 'This Month':
        return today.replace(day=1), today
    left, right = st.columns(2)
    start = left.date_input('Start date', value=today.replace(day=1), key=f'{key}_start_date')
    end = right.date_input('End date', value=today, key=f'{key}_end_date')
    if start > end:
        st.error('Start date must be on or before end date.')
        return None
    return start, end


def _currency_axis(figure, values, currency):
    maximum = max([int(value) for value in values] + [0])
    ticks = [0] if maximum <= 0 else sorted({(maximum * step) // 4 for step in range(5)})
    figure.update_yaxes(tickmode='array', tickvals=ticks,
        ticktext=[format_money(value, currency) for value in ticks], rangemode='tozero')
