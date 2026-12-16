import io
import unittest
from unittest.mock import patch

import app as app_module


PNG_IMAGE = b"\x89PNG\r\n\x1a\nexample image data"


class FakeCursor:
    def __init__(self):
        self.result = None
        self.statements = []

    def execute(self, statement, parameters=()):
        self.statements.append((statement, parameters))
        normalized_statement = " ".join(statement.lower().split())
        if normalized_statement.startswith("select id from clubes"):
            self.result = (3,)
        elif normalized_statement.startswith("select id from usuarios"):
            self.result = (5,)
        elif normalized_statement.startswith("insert into"):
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
    def __init__(self):
        self.fake_cursor = FakeCursor()
        self.committed = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def commit(self):
        self.committed = True

    def is_connected(self):
        return True

    def close(self):
        pass


class ImageUploadTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session["usuario_id"] = 5
            session["tipo"] = "responsavel"

    def test_responsible_can_create_club_with_image(self):
        connection = FakeConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/clubes/novo",
                data={
                    "nome": "Clube de ciência",
                    "descricao": "Experimentos e ciência.",
                    "categoria": "Ciência",
                    "local": "Laboratório",
                    "horarios": "14:00",
                    "imagem": (io.BytesIO(PNG_IMAGE), "clube.png"),
                },
            )

        self.assertEqual(response.status_code, 302)
        insert = next(
            (statement, parameters)
            for statement, parameters in connection.fake_cursor.statements
            if statement.lstrip().lower().startswith("insert into clubes")
        )
        self.assertIn("imagem_dados", insert[0])
        self.assertEqual(insert[1][6:], (PNG_IMAGE, "image/png"))
        self.assertTrue(connection.committed)

    def test_responsible_can_publish_image_without_text(self):
        connection = FakeConnection()
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.post(
                "/clubes/3/publicacoes",
                data={"conteudo": "", "imagem": (io.BytesIO(PNG_IMAGE), "post.png")},
            )

        self.assertEqual(response.status_code, 302)
        insert = next(
            (statement, parameters)
            for statement, parameters in connection.fake_cursor.statements
            if statement.lstrip().lower().startswith("insert into publicacoes")
        )
        self.assertEqual(insert[1], ("", 5, 3, PNG_IMAGE, "image/png"))
        self.assertTrue(connection.committed)

    def test_rejects_non_image_upload_without_database_write(self):
        with patch.object(app_module, "get_db_connection") as get_connection:
            response = self.client.post(
                "/clubes/3/publicacoes",
                data={"conteudo": "Novidade", "imagem": (io.BytesIO(b"<svg></svg>"), "imagem.svg")},
            )

        self.assertEqual(response.status_code, 400)
        get_connection.assert_not_called()

    def test_club_image_endpoint_returns_stored_image(self):
        connection = FakeConnection()
        connection.fake_cursor.execute = lambda statement, parameters=(): setattr(
            connection.fake_cursor,
            "result",
            {"imagem_dados": PNG_IMAGE, "imagem_mimetype": "image/png"},
        )
        with patch.object(app_module, "get_db_connection", return_value=connection):
            response = self.client.get("/imagens/clubes/3")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        self.assertEqual(response.data, PNG_IMAGE)


if __name__ == "__main__":
    unittest.main()
