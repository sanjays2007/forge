"""AEGIS invoice-processing AI agent package.

The agent reads supplier invoices (PDF text, scanned PDF, or image), extracts
invoice fields, normalises values, reports uncertainty, and proposes a
payment draft as data only. It never executes a payment.
"""

__version__ = "1.0.0"
