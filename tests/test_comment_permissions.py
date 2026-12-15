import unittest
from unittest.mock import patch

import app as app_module


class FakeCursor:
    def __init__(self, is_member):
        self.is_member = is_member
        self.result = None
        self.inserted = False

    def execute(self, statement, parameters=()):
        normalized_statement = " ".join(statement.lower().split())
        if "from publicacoes join clubes" in normalized_statement:
            self.result = (7, 99)
        elif "from membros_clubes" in normalized_statement:
            self.result = (1,) if self.is_member else None
        elif "insert into comentarios" in normalized_statement:
            self.inserted = True
            self.result = None
        else:
            raise AssertionError(f"Unexpected query: {statement}")

    def fetchone(self):
        result = self.result
        self.result = None
        return result

    def close(self):
        pass


class FakeConnection:
    def __init__(self, is_member):
        self.fake_cursor = FakeCursor(is_member)
        self.committed = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def commit(self):
        self.committed = True

    def is_connected(self):
        return True

    def close(self):
        pass


class CommentPermissionTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session["usuario_id"] = 12
            session["tipo"] = "aluno"

    def test_participant_can_comment(self):
        connection = FakeConnection(is_member=True)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/publicacoes/3/comentarios",
                data={"conteudo": "Ótima iniciativa!"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(connection.fake_cursor.inserted)
        self.assertTrue(connection.committed)

    def test_nonparticipant_cannot_comment(self):
        connection = FakeConnection(is_member=False)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/publicacoes/3/comentarios",
                data={"conteudo": "Ótima iniciativa!"},
            )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(connection.fake_cursor.inserted)
        self.assertFalse(connection.committed)


if __name__ == "__main__":
    unittest.main()
