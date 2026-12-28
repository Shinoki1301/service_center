"""Вызовы функций PostgreSQL через SQLAlchemy 2."""

from sqlalchemy import func, select


def calculate_order_total(session, order_id):
    return session.scalar(select(func.public.calculate_order_total(order_id)))


def get_available_quantity(session, part_id):
    return session.scalar(select(func.public.get_available_quantity(part_id)))


def is_warranty_valid(session, warranty_id, check_date):
    return session.scalar(select(func.public.is_warranty_valid(warranty_id, check_date)))
