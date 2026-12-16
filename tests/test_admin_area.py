import unittest
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import app as app_module


class AdminCursor:
    def __init__(self, target_type=None):
        self.target_type = target_type
        self.result = None
        self.rowcount = 1
        self.updated = False
        self.deleted = False
        self.statements = []

    def execute(self, statement, parameters=()):
        normalized = " ".join(statement.lower().split())
        self.statements.append((normalized, parameters))
        if normalized.startswith("select tipo from usuarios where id = %s"):
            self.result = (self.target_type,) if self.target_type is not None else None
        elif "select id from usuarios where id in" in normalized:
            self.result = [(value,) for value in parameters]
        elif normalized.startswith("update usuarios set tipo = %s"):
            self.updated = True
        elif normalized.startswith("delete from usuarios where id = %s and tipo <> %s"):
            self.deleted = self.target_type != "administrador"
            self.rowcount = 1 if self.deleted else 0
        elif normalized.startswith("update clubes set responsavel_id"):
            self.updated = True
        elif normalized.startswith("delete from responsaveis_clubes"):
            self.updated = True
        elif normalized.startswith("insert ignore into responsaveis_clubes"):
            self.updated = True

    def fetchone(self):
        result = self.result
        self.result = None
        return result

    def fetchall(self):
        result = self.result
        self.result = None
        return result or []

    def close(self):
        pass


class AdminConnection:
    def __init__(self, target_type=None):
        self.fake_cursor = AdminCursor(target_type)
        self.committed = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def commit(self):
        self.committed = True

    def is_connected(self):
        return True

    def close(self):
        pass


class AdminAreaTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def test_public_registration_rejects_administrator_profile(self):
        response = self.client.post(
            "/cadastro",
            data={
                "nome": "Pessoa",
                "email": "pessoa@example.com",
                "senha": "senha-segura",
                "tipo": "administrador",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "Perfil administrativo não pode ser criado pelo cadastro público.".encode("utf-8"),
            response.data,
        )

    def test_admin_area_rejects_non_administrators(self):
        with self.client.session_transaction() as session:
            session["usuario_id"] = 12
            session["tipo"] = "aluno"

        response = self.client.get("/admin")

        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_change_another_administrator_profile(self):
        with self.client.session_transaction() as session:
            session["usuario_id"] = 12
            session["tipo"] = "administrador"

        connection = AdminConnection(target_type="administrador")
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/admin/usuarios/34/tipo",
                data={"tipo": "responsavel"},
            )

        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response.location).query)
        self.assertEqual(
            query["erro"],
            ["Não é possível alterar o perfil de outro administrador."],
        )
        self.assertFalse(connection.fake_cursor.updated)
        self.assertFalse(connection.committed)

    def test_admin_can_change_non_administrator_profile(self):
        with self.client.session_transaction() as session:
            session["usuario_id"] = 12
            session["tipo"] = "administrador"

        connection = AdminConnection(target_type="aluno")
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/admin/usuarios/34/tipo",
                data={"tipo": "responsavel"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(connection.fake_cursor.updated)
        self.assertTrue(connection.committed)

    def test_admin_cannot_delete_another_administrator(self):
        with self.client.session_transaction() as session:
            session["usuario_id"] = 12
            session["tipo"] = "administrador"

        connection = AdminConnection(target_type="administrador")
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/admin/usuarios/34/excluir")

        query = parse_qs(urlparse(response.location).query)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            query["erro"],
            ["Não é possível excluir outro administrador."],
        )
        self.assertFalse(connection.fake_cursor.deleted)
        self.assertFalse(connection.committed)

    def test_admin_can_delete_non_administrator(self):
        with self.client.session_transaction() as session:
            session["usuario_id"] = 12
            session["tipo"] = "administrador"

        connection = AdminConnection(target_type="aluno")
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post("/admin/usuarios/34/excluir")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(connection.fake_cursor.deleted)
        self.assertTrue(connection.committed)

    def test_admin_can_assign_multiple_club_responsibles(self):
        with self.client.session_transaction() as session:
            session["usuario_id"] = 12
            session["tipo"] = "administrador"

        connection = AdminConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/admin/clubes/8/responsavel",
                data={"responsavel_ids": ["34", "35"]},
            )

        self.assertEqual(response.status_code, 302)
        updates = [
            statement
            for statement, _parameters in connection.fake_cursor.statements
            if statement.startswith("insert ignore into responsaveis_clubes")
        ]
        self.assertEqual(len(updates), 2)
        self.assertTrue(connection.committed)


if __name__ == "__main__":
    unittest.main()
