import unittest

from sqlalchemy import create_engine, text

from database import DatabaseCursor


class DatabaseCursorTests(unittest.TestCase):
    def test_lastrowid_works_for_textual_sqlite_inserts(self):
        engine = create_engine("sqlite://")
        connection = engine.connect()
        try:
            connection.execute(text("CREATE TABLE clubes (id INTEGER PRIMARY KEY, nome TEXT)"))
            cursor = DatabaseCursor(connection)
            cursor.execute(
                "INSERT INTO clubes (nome) VALUES (%s)",
                ("Clube de teste",),
            )

            self.assertEqual(cursor.lastrowid, 1)
            cursor.close()
        finally:
            connection.close()
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
