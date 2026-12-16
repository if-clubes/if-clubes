import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import app as app_module


class FakeCursor:
    def __init__(self, clubs):
        self.clubs = clubs
        self.rows = None
        self.insert_parameters = None

    def execute(self, statement, parameters=()):
        normalized_statement = " ".join(statement.lower().split())
        if normalized_statement.startswith("select id, nome from clubes"):
            self.rows = self.clubs
        elif normalized_statement.startswith("insert into eventos"):
            self.insert_parameters = parameters
        else:
            raise AssertionError(f"Unexpected query: {statement}")

    def fetchall(self):
        rows = self.rows
        self.rows = None
        return rows

    def close(self):
        pass


class FakeConnection:
    def __init__(self, clubs):
        self.fake_cursor = FakeCursor(clubs)
        self.committed = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def commit(self):
        self.committed = True

    def is_connected(self):
        return True

    def close(self):
        pass


class EventCreationTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session["usuario_id"] = 5
            session["tipo"] = "responsavel"
        event_start = datetime.now() + timedelta(days=2)
        self.event_data = {
            "nome": "Mostra cultural",
            "descricao": "Atividade aberta à comunidade.",
            "data_hora": event_start.strftime("%Y-%m-%dT%H:%M"),
            "data_hora_fim": (event_start + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "local": "Auditório",
        }

    def test_responsible_can_create_event_for_external_organization(self):
        connection = FakeConnection([])
        data = {
            **self.event_data,
            "tipo_vinculo": "organizacao",
            "organizacao": "Grêmio estudantil",
        }
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/eventos/novo", data=data)

        self.assertEqual(response.status_code, 302)
        self.assertGreater(
            connection.fake_cursor.insert_parameters[3],
            connection.fake_cursor.insert_parameters[2],
        )
        self.assertEqual(
            connection.fake_cursor.insert_parameters[5:],
            (None, "Grêmio estudantil", 5),
        )
        self.assertTrue(connection.committed)

    def test_responsible_can_create_event_for_their_club(self):
        connection = FakeConnection([{"id": 8, "nome": "Clube de música"}])
        data = {
            **self.event_data,
            "tipo_vinculo": "clube",
            "clube_id": "8",
        }
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/eventos/novo", data=data)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(connection.fake_cursor.insert_parameters[5:], (8, None, 5))
        self.assertTrue(connection.committed)

    def test_external_organization_name_is_required(self):
        connection = FakeConnection([])
        data = {**self.event_data, "tipo_vinculo": "organizacao", "organizacao": ""}
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/eventos/novo", data=data)

        self.assertEqual(response.status_code, 400)
        self.assertIsNone(connection.fake_cursor.insert_parameters)
        self.assertFalse(connection.committed)

    def test_event_end_must_be_after_start(self):
        connection = FakeConnection([])
        data = {
            **self.event_data,
            "data_hora_fim": self.event_data["data_hora"],
            "tipo_vinculo": "organizacao",
            "organizacao": "Grêmio estudantil",
        }
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/eventos/novo", data=data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("O término do evento deve ser depois do início.".encode(), response.data)
        self.assertIsNone(connection.fake_cursor.insert_parameters)


if __name__ == "__main__":
    unittest.main()
