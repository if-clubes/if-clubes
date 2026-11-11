import os

from sqlalchemy.engine import URL, make_url


def get_database_uri():
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)
        url = make_url(database_url)
        if url.drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg2")
        if url.drivername.startswith("postgresql") and "sslmode" not in url.query:
            url = url.update_query_dict({"sslmode": "require"})
        return url.render_as_string(hide_password=False)

    database_type = os.getenv("CURRENT_DATABASE", "mysql").strip().lower()
    username = os.getenv("DB_USERNAME") or os.getenv("DB_USER", "root")
    password = os.getenv("DB_PASSWORD", "")
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "3306" if database_type == "mysql" else "6543"))
    database_name = os.getenv("DB_NAME", "if_clubes" if database_type == "mysql" else "postgres")

    if database_type == "sqlite":
        database_path = os.getenv("SQLITE_DATABASE_PATH", "instance/if_clubes.db")
        return URL.create("sqlite", database=os.path.abspath(database_path)).render_as_string(
            hide_password=False
        )
    if database_type == "postgresql":
        drivername = "postgresql+psycopg2"
    elif database_type == "mysql":
        drivername = "mysql+mysqlconnector"
    else:
        raise ValueError("CURRENT_DATABASE deve ser mysql, postgresql ou sqlite.")

    url = URL.create(
        drivername,
        username=username,
        password=password,
        host=host,
        port=port,
        database=database_name,
    )
    if database_type == "postgresql":
        url = url.update_query_dict({"sslmode": "require"})
    return url.render_as_string(hide_password=False)