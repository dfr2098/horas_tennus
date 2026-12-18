"""Formato de teléfonos sin base de datos: python -m unittest tests.test_phones"""
import unittest

from fastapi import HTTPException

from app.directory import phone_number


class PhoneNumberTests(unittest.TestCase):
    def test_accepted_formats(self):
        for raw in ("5512345678", "55 1234 5678", "(55) 1234-5678", "+52 55 1234 5678", "525512345678",
                    "+52 1 55 1234 5678", "521.55.1234.5678"):
            self.assertEqual(phone_number(raw), "+525512345678", raw)

    def test_rejected_formats(self):
        for raw in ("", "123", "55123456789", "0512345678", "1512345678", "+1 555 123 4567", "55-1234-567x",
                    "+53 55 1234 5678"):
            with self.assertRaises(HTTPException, msg=raw):
                phone_number(raw)

    def test_error_does_not_echo_input(self):
        with self.assertRaises(HTTPException) as error:
            phone_number("999")
        self.assertNotIn("999", error.exception.detail)


if __name__ == "__main__":
    unittest.main()
