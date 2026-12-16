import re
from datetime import datetime

from sqlalchemy import text


def datetime_mapping(row):
    if row is None:
        return None

    values = dict(row)
    for column in ("data_hora", "criado_em", "confirmado_em"):
        value = values.get(column)
        if isinstance(value, str):
            values[column] = datetime.fromisoformat(value)
    return values


class DatabaseCursor:
    def __init__(self, connection, dictionary=False):
        self.connection = connection
        self.dictionary = dictionary
        self.result = None

    def execute(self, statement, parameters=()):
        if isinstance(parameters, dict):
            bindings = parameters
        else:
            bindings = {}

            def replace_parameter(_match):
                name = f"param_{len(bindings)}"
                bindings[name] = parameters[len(bindings)]
                return f":{name}"

            statement = re.sub(r"%s", replace_parameter, statement)

        if self.connection.dialect.name in ("postgresql", "sqlite") and re.match(
            r"\s*INSERT\s+IGNORE\s+INTO", statement, flags=re.IGNORECASE
        ):
            statement = re.sub(
                r"^\s*INSERT\s+IGNORE\s+INTO",
                "INSERT INTO",
                statement,
                count=1,
                flags=re.IGNORECASE,
            ).rstrip().rstrip(";")
            statement += " ON CONFLICT DO NOTHING"

        self.result = self.connection.execute(text(statement), bindings)
        return self

    def fetchone(self):
        if self.dictionary:
            return datetime_mapping(self.result.mappings().fetchone())
        return self.result.fetchone()

    def fetchall(self):
        if self.dictionary:
            return [datetime_mapping(row) for row in self.result.mappings().fetchall()]
        return self.result.fetchall()

    @property
    def rowcount(self):
        return self.result.rowcount

    @property
    def lastrowid(self):
        if self.connection.dialect.name == "mysql":
            return getattr(self.result, "lastrowid", None)
        inserted_primary_key = getattr(self.result, "inserted_primary_key", None)
        if inserted_primary_key:
            return inserted_primary_key[0]
        return None

    def close(self):
        if self.result is not None:
            self.result.close()


class DatabaseConnection:
    def __init__(self, connection):
        self.connection = connection

    def cursor(self, dictionary=False):
        return DatabaseCursor(self.connection, dictionary=dictionary)

    def commit(self):
        self.connection.commit()

    def is_connected(self):
        return not self.connection.closed

    def close(self):
        self.connection.close()