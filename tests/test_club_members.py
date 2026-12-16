import unittest
from unittest.mock import patch

import app as app_module


class FakeCursor:
    def __init__(self, participants):
        self.participants = participants
        self.result = None

    def execute(self, statement, parameters=()):
        normalized_statement = " ".join(statement.lower().split())
        if "from clubes join usuarios" in normalized_statement:
            self.result = {
                "id": 3,
                "nome": "Clube de ciência",
                "descricao": "Experimentos e ciência.",
                "categoria": "Ciência",
                "local": "Laboratório",
                "horarios": "14:00",
                "horario_fim": "16:00",
                "dias_reuniao": "segunda,quarta",
                "responsavel_id": 5,
                "imagem_mimetype": None,
                "responsavel": "Responsável",
            }
        elif "from membros_clubes join usuarios" in normalized_statement:
            self.result = self.participants
        elif "from publicacoes join usuarios" in normalized_statement:
            self.result = []
        elif "from comentarios join usuarios" in normalized_statement:
            self.result = []
        else:
            raise AssertionError(f"Unexpected query: {statement}")

    def fetchone(self):
        result = self.result
        self.result = None
        return result

    def fetchall(self):
        result = self.result
        self.result = None
        return result

    def close(self):
        pass


class FakeConnection:
    def __init__(self, participants):
        self.fake_cursor = FakeCursor(participants)

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def is_connected(self):
        return True

    def close(self):
        pass


class ClubMembersTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def test_club_page_displays_participants(self):
        participants = [{"nome": "Ana"}, {"nome": "Bruno"}]
        connection = FakeConnection(participants)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.get("/clubes/3")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Participantes", response.data)
        self.assertIn(b"2 membros", response.data)
        self.assertIn(b"Ana", response.data)
        self.assertIn(b"Bruno", response.data)

    def test_club_page_shows_empty_state_without_participants(self):
        connection = FakeConnection([])
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.get("/clubes/3")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Ainda não há participantes neste clube.".encode(), response.data)


if __name__ == "__main__":
    unittest.main()
