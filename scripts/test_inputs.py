"""Быстрые проверки без сервера и рабочих данных."""
from datetime import date
from decimal import Decimal
import unittest

from app.services.catalog import day, money, number
from app.services import orders, reports


class InputTests(unittest.TestCase):
    def test_date(self):
        self.assertEqual(day("2024-02-29"),date(2024,2,29))

    def test_bad_dates(self):
        for value in ("2026-02-29","20261229","2026-W01-1","29.12.2026",""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                day(value)

    def test_money(self):
        for value in ("1500.50","1500,50","1500.5"):
            self.assertEqual(money(value),Decimal("1500.50"))
        self.assertEqual(money("0"),Decimal(0))

    def test_bad_money(self):
        for value in ("1_2","1e3","NaN","-1","1.125","10000000000",""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                money(value)

    def test_stock(self):
        self.assertEqual(number("0",0),0)
        for value in ("0","-1","3.5","2147483648"):
            with self.assertRaises(ValueError):
                number(value)

    def test_order_states(self):
        for role in (orders.MASTER,orders.DESK):
            for status in ("Выдан","Отменён"):
                self.assertEqual(orders.actions(role,status),[])
        self.assertNotIn(orders.ISSUE,orders.actions(orders.MASTER,"Готов к выдаче"))
        self.assertIn(orders.ISSUE,orders.actions(orders.DESK,"Готов к выдаче"))

    def test_report_period(self):
        with self.assertRaises(ValueError):
            reports.generate(None,reports.DURATION,"2026-12-29","2026-12-01","1")

    def test_report_threshold(self):
        with self.assertRaises(ValueError):
            reports.generate(None,reports.FAULTS,"2026-12-01","2026-12-29","0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
