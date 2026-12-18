"""Keyword maps used to infer KPI codes and chart ids from a question."""

from __future__ import annotations

KPI_DISPLAY_NAMES = {
    'revenue': 'Revenue',
    'gross_margin': 'Gross Margin',
    'net_margin': 'Net Margin',
    'operating_expenses': 'Operating Expenses',
    'cash_flow': 'Cash Flow',
    'burn_rate': 'Burn Rate',
    'runway': 'Runway',
    'dso': 'Days Sales Outstanding',
    'dpo': 'Days Payable Outstanding',
    'budget_vs_actual': 'Budget vs Actual',
}

KPI_KEYWORDS = {
    'revenue': ['revenue', 'sales', 'income'],
    'gross_margin': ['gross margin', 'gross profit margin'],
    'net_margin': ['net margin', 'net profit margin', 'profit margin'],
    'operating_expenses': ['operating expense', 'opex', 'operating cost'],
    'cash_flow': ['cash flow', 'cashflow'],
    'burn_rate': ['burn rate', 'burn'],
    'runway': ['runway'],
    'dso': ['dso', 'days sales outstanding'],
    'dpo': ['dpo', 'days payable outstanding'],
    'budget_vs_actual': ['budget vs actual', 'budget variance', 'variance'],
}

CHART_KEYWORDS = {
    'revenue_trend': ['revenue trend', 'revenue over time', 'revenue history'],
    'margin_trend': ['margin trend', 'margin over time', 'profitability trend'],
    'cash_flow_comparison': ['cash flow comparison', 'cash flow vs'],
    'expense_comparison': ['expense comparison', 'expenses vs', 'cost comparison'],
    'burn_comparison': ['burn comparison', 'burn rate vs'],
    'runway_comparison': ['runway comparison', 'runway vs'],
    'collection_periods': ['collection period', 'dso dpo', 'days sales payable'],
    'budget_variance': ['budget variance', 'budget vs actual chart'],
    'revenue_breakdown': ['revenue breakdown', 'revenue by category', 'revenue split'],
}
