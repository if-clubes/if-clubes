import unittest
from unittest.mock import patch

import app as app_module


class FakeCursor:
    def __init__(self, responsible_id, event_exists=True):
        self.responsible_id = responsible_id
        self.event_exists = event_exists
        self.result = None
        self.deleted = False

    def execute(self, statement, parameters=()):
        normalized_statement = " ".join(statement.lower().split())
        if normalized_statement.startswith("select id, responsavel_id from eventos"):
            self.result = (parameters[0], self.responsible_id) if self.event_exists else None
        elif normalized_statement.startswith("delete from eventos"):
            self.deleted = True
        else:
            raise AssertionError(f"Unexpected query: {statement}")

    def fetchone(self):
        result = self.result
        self.result = None
        return result

    @property
    def rowcount(self):
        return 1 if self.deleted else 0

    def close(self):
        pass


class FakeConnection:
    def __init__(self, responsible_id, event_exists=True):
        self.fake_cursor = FakeCursor(responsible_id, event_exists)
        self.committed = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def commit(self):
        self.committed = True

    def is_connected(self):
        return True

    def close(self):
        pass


class PresenceCursor:
    def __init__(self, responsible_id, current_user_id):
        self.responsible_id = responsible_id
        self.current_user_id = current_user_id
        self.result = None

    def execute(self, statement, parameters=()):
        normalized = " ".join(statement.lower().split())
        if "select eventos.id, eventos.nome" in normalized:
            self.result = [{
                "id": 4,
                "nome": "Feira",
                "descricao": "Descrição",
                "data_hora": __import__("datetime").datetime(2027, 1, 1, 14, 0),
                "data_hora_fim": __import__("datetime").datetime(2027, 1, 1, 16, 0),
                "local": "Auditório",
                "organizacao": "IFRN",
                "responsavel_id": self.responsible_id,
                "clube_id": None,
                "total_confirmados": 1,
                "usuario_confirmou": False,
            }]
        elif normalized.startswith("select responsavel_id, clube_id from eventos"):
            self.result = (self.responsible_id, None)
        elif "from presencas_eventos join usuarios" in normalized:
            self.result = [{
                "id": 7,
                "nome": "Ana Participante",
                "email": "ana@example.com",
            }]
        else:
            raise AssertionError(f"Unexpected query: {statement}")

    def fetchall(self):
        result = self.result
        self.result = None
        return result or []

    def fetchone(self):
        result = self.result
        self.result = None
        if isinstance(result, list):
            return result[0] if result else None
        return result

    def close(self):
        pass


class PresenceConnection:
    def __init__(self, responsible_id, current_user_id):
        self.fake_cursor = PresenceCursor(responsible_id, current_user_id)

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def is_connected(self):
        return True

    def close(self):
        pass


class EventDeletionPermissionTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def set_user(self, user_id, role):
        with self.client.session_transaction() as session:
            session["usuario_id"] = user_id
            session["tipo"] = role

    def test_responsible_can_delete_event_of_their_club(self):
        self.set_user(7, "responsavel")
        connection = FakeConnection(responsible_id=7)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/eventos/4/excluir")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(connection.fake_cursor.deleted)
        self.assertTrue(connection.committed)

    def test_responsible_cannot_delete_event_of_another_club(self):
        self.set_user(7, "responsavel")
        connection = FakeConnection(responsible_id=9)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/eventos/4/excluir")

        self.assertEqual(response.status_code, 403)
        self.assertFalse(connection.fake_cursor.deleted)
        self.assertFalse(connection.committed)

    def test_admin_can_delete_any_event(self):
        self.set_user(1, "administrador")
        connection = FakeConnection(responsible_id=9)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/eventos/4/excluir")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(connection.fake_cursor.deleted)
        self.assertTrue(connection.committed)

    def test_missing_event_returns_not_found(self):
        self.set_user(7, "responsavel")
        connection = FakeConnection(responsible_id=7, event_exists=False)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/eventos/4/excluir")

        self.assertEqual(response.status_code, 404)
        self.assertFalse(connection.fake_cursor.deleted)
        self.assertFalse(connection.committed)


class EventPresenceListTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def test_event_responsible_sees_confirmed_participants(self):
        with self.client.session_transaction() as session:
            session["usuario_id"] = 7
            session["tipo"] = "responsavel"

        connection = PresenceConnection(responsible_id=7, current_user_id=7)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.get("/eventos")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Confirmaram presença (1)".encode("utf-8"), response.data)
        self.assertIn(b"Ana Participante", response.data)
        self.assertIn(b"ana@example.com", response.data)

    def test_other_responsavel_cannot_see_confirmed_participants(self):
        with self.client.session_transaction() as session:
            session["usuario_id"] = 9
            session["tipo"] = "responsavel"

        connection = PresenceConnection(responsible_id=7, current_user_id=9)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.get("/eventos")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Confirmaram presença".encode("utf-8"), response.data)
        self.assertNotIn(b"Ana Participante", response.data)


if __name__ == "__main__":
    unittest.main()
