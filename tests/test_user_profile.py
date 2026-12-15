import unittest
from unittest.mock import patch

import app as app_module
from werkzeug.security import generate_password_hash


class FakeCursor:
    def __init__(self, email_exists=False):
        self.user = (
            12,
            "Ana Raquel",
            "ana@example.com",
            generate_password_hash("current-password"),
            "aluno",
        )
        self.email_exists = email_exists
        self.result = None
        self.update_statement = None
        self.update_parameters = None
        self.delete_parameters = None

    def execute(self, statement, parameters=()):
        normalized_statement = " ".join(statement.lower().split())
        if "select id, nome, email, senha_hash, tipo from usuarios where id = %s" in normalized_statement:
            self.result = self.user
        elif "select id from usuarios where email = %s and id <> %s" in normalized_statement:
            self.result = (34,) if self.email_exists else None
        elif normalized_statement.startswith("update usuarios set"):
            self.update_statement = normalized_statement
            self.update_parameters = parameters
        elif "select senha_hash from usuarios where id = %s" in normalized_statement:
            self.result = (self.user[3],)
        elif normalized_statement.startswith("delete from usuarios where id = %s"):
            self.delete_parameters = parameters
        else:
            raise AssertionError(f"Unexpected query: {statement}")

    def fetchone(self):
        result = self.result
        self.result = None
        return result

    def close(self):
        pass


class FakeConnection:
    def __init__(self, email_exists=False):
        self.fake_cursor = FakeCursor(email_exists=email_exists)
        self.committed = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def commit(self):
        self.committed = True

    def is_connected(self):
        return True

    def close(self):
        pass


class UserProfileTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session["usuario_id"] = 12
            session["tipo"] = "aluno"
            session["nome"] = "Ana Raquel"

    def test_profile_displays_only_the_session_user(self):
        connection = FakeConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.get("/perfil")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"ana@example.com", response.data)
        self.assertNotIn(connection.fake_cursor.user[3].encode(), response.data)

    def test_profile_update_uses_session_id_and_ignores_submitted_role(self):
        connection = FakeConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/perfil",
                data={
                    "nome": "Ana Atualizada",
                    "email": "ana.nova@example.com",
                    "usuario_id": "34",
                    "tipo": "administrador",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn("where id = %s", connection.fake_cursor.update_statement)
        self.assertNotIn("tipo", connection.fake_cursor.update_statement)
        self.assertEqual(connection.fake_cursor.update_parameters[-1], 12)
        self.assertTrue(connection.committed)
        with self.client.session_transaction() as session:
            self.assertEqual(session["nome"], "Ana Atualizada")

    def test_duplicate_email_is_rejected(self):
        connection = FakeConnection(email_exists=True)
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/perfil",
                data={"nome": "Ana", "email": "outro@example.com"},
            )

        self.assertEqual(response.status_code, 409)
        self.assertIn("Este e-mail já está cadastrado.".encode(), response.data)
        self.assertIsNone(connection.fake_cursor.update_statement)
        self.assertFalse(connection.committed)

    def test_invalid_email_is_rejected(self):
        connection = FakeConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/perfil",
                data={"nome": "Ana", "email": "not-an-email"},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Informe um e-mail válido.".encode(), response.data)
        self.assertIsNone(connection.fake_cursor.update_statement)
        self.assertFalse(connection.committed)

    def test_password_change_requires_the_current_password(self):
        connection = FakeConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/perfil",
                data={
                    "nome": "Ana",
                    "email": "ana@example.com",
                    "senha_atual": "wrong-password",
                    "nova_senha": "new-password",
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("A senha atual está incorreta.".encode(), response.data)
        self.assertIsNone(connection.fake_cursor.update_statement)
        self.assertFalse(connection.committed)

    def test_account_deletion_is_limited_to_the_session_user(self):
        connection = FakeConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/perfil/excluir",
                data={
                    "senha_confirmacao": "current-password",
                    "confirmar_exclusao": "sim",
                    "usuario_id": "34",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn("conta_excluida=1", response.location)
        self.assertEqual(connection.fake_cursor.delete_parameters, (12,))
        self.assertTrue(connection.committed)
        with self.client.session_transaction() as session:
            self.assertNotIn("usuario_id", session)

    def test_account_deletion_requires_the_current_password(self):
        connection = FakeConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/perfil/excluir",
                data={
                    "senha_confirmacao": "wrong-password",
                    "confirmar_exclusao": "sim",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn("erro=senha", response.location)
        self.assertIsNone(connection.fake_cursor.delete_parameters)
        self.assertFalse(connection.committed)


if __name__ == "__main__":
    unittest.main()
