from datetime import datetime, timedelta
from io import BytesIO
import os
import re
import unicodedata

import mysql.connector
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, send_file, session, url_for
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.pool import NullPool
from werkzeug.security import check_password_hash, generate_password_hash

from config import get_database_uri
from database import DatabaseConnection
from extensions import db, migrate
from models import (
    Comentario,
    Clube,
    Evento,
    MembroClube,
    PresencaEvento,
    Publicacao,
    ResponsavelClube,
    Usuario,
)


DATABASE_ERRORS = (SQLAlchemyError, mysql.connector.Error)
INTEGRITY_ERRORS = (IntegrityError, mysql.connector.IntegrityError)
MAX_IMAGE_SIZE = 5 * 1024 * 1024
CREATE_CATEGORY_VALUE = "__criar_categoria__"
MEETING_DAYS = (
    ("segunda", "Segunda-feira"),
    ("terca", "Terça-feira"),
    ("quarta", "Quarta-feira"),
    ("quinta", "Quinta-feira"),
    ("sexta", "Sexta-feira"),
    ("sabado", "Sábado"),
    ("domingo", "Domingo"),
)
ALLOWED_IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)

load_dotenv()

app = Flask(__name__, static_folder="public/static", static_url_path="/static")
secret_key = os.getenv("SECRET_KEY")
if not secret_key and os.getenv("VERCEL") == "1":
    raise RuntimeError("Configure SECRET_KEY nas variáveis de ambiente da Vercel.")
app.config["SECRET_KEY"] = secret_key or os.urandom(32)
app.config["SQLALCHEMY_DATABASE_URI"] = get_database_uri()
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
if os.getenv("VERCEL") == "1":
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"poolclass": NullPool}
else:
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
db.init_app(app)
migrate.init_app(app, db)


def get_uploaded_image(field_name):
    image = request.files.get(field_name)
    if image is None or not image.filename:
        return None, None, None

    image_data = image.stream.read(MAX_IMAGE_SIZE + 1)
    if len(image_data) > MAX_IMAGE_SIZE:
        return None, None, "A imagem deve ter no máximo 5 MB."

    mimetype = next(
        (content_type for signature, content_type in ALLOWED_IMAGE_SIGNATURES if image_data.startswith(signature)),
        None,
    )
    if mimetype is None and image_data.startswith(b"RIFF") and image_data[8:12] == b"WEBP":
        mimetype = "image/webp"
    if mimetype is None:
        return None, None, "Envie uma imagem válida nos formatos PNG, JPEG, GIF ou WebP."

    return image_data, mimetype, None


@app.errorhandler(413)
def request_entity_too_large(_error):
    return "O arquivo enviado é grande demais. O limite é de 5 MB por imagem.", 413


def get_db_connection():
    return DatabaseConnection(db.engine.connect())


def is_unique_violation(error):
    original_error = getattr(error, "orig", error)
    return (
        getattr(original_error, "errno", None) == 1062
        or getattr(original_error, "pgcode", None) == "23505"
        or getattr(original_error, "sqlstate", None) == "23505"
        or getattr(original_error, "sqlite_errorname", None)
        in ("SQLITE_CONSTRAINT_UNIQUE", "SQLITE_CONSTRAINT_PRIMARYKEY")
    )


def normalize_category_name(name):
    decomposed = unicodedata.normalize("NFKD", name).casefold()
    without_accents = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return " ".join(without_accents.split())


def get_club_categories(cursor):
    cursor.execute("SELECT nome FROM categorias ORDER BY nome")
    return [row["nome"] for row in cursor.fetchall()]


def resolve_club_category(cursor, selected_category, new_category):
    if selected_category == CREATE_CATEGORY_VALUE:
        category_name = " ".join(new_category.split())
        if not category_name or len(category_name) > 80:
            return None, "Informe uma nova categoria com até 80 caracteres."
        normalized_name = normalize_category_name(category_name)
        if not normalized_name or len(normalized_name) > 320:
            return None, "Informe um nome válido para a categoria."
        cursor.execute(
            "INSERT IGNORE INTO categorias (nome, nome_normalizado) VALUES (%s, %s)",
            (category_name, normalized_name),
        )
    else:
        if not selected_category:
            return None, "Selecione uma categoria."
        normalized_name = normalize_category_name(selected_category)

    cursor.execute(
        "SELECT nome FROM categorias WHERE nome_normalizado = %s",
        (normalized_name,),
    )
    category = cursor.fetchone()
    if category is None:
        if selected_category == CREATE_CATEGORY_VALUE:
            return None, "Não foi possível registrar a nova categoria."
        return None, "Selecione uma categoria disponível ou crie uma nova."
    return category["nome"], None


def normalize_meeting_days(selected_days):
    valid_days = {code for code, _label in MEETING_DAYS}
    if not selected_days or any(day not in valid_days for day in selected_days):
        return ""
    selected = set(selected_days)
    return ",".join(code for code, _label in MEETING_DAYS if code in selected)


def is_valid_time_range(start_time, end_time):
    try:
        start = datetime.strptime(start_time, "%H:%M")
        end = datetime.strptime(end_time, "%H:%M")
    except ValueError:
        return False
    return end > start


def selected_meeting_days(value):
    selected = set((value or "").split(","))
    return [code for code, _label in MEETING_DAYS if code in selected]


def label_meeting_days(value):
    selected = set((value or "").split(","))
    return ", ".join(label for code, label in MEETING_DAYS if code in selected)


def is_admin():
    return session.get("usuario_id") is not None and session.get("tipo") == "administrador"


def is_club_responsible(cursor, club_id):
    user_id = session.get("usuario_id")
    if not user_id:
        return False
    cursor.execute(
        "SELECT 1 FROM responsaveis_clubes "
        "WHERE clube_id = %s AND usuario_id = %s",
        (club_id, user_id),
    )
    if cursor.fetchone() is not None:
        return True
    cursor.execute(
        "SELECT 1 FROM clubes WHERE id = %s AND responsavel_id = %s",
        (club_id, user_id),
    )
    return cursor.fetchone() is not None


def is_event_responsible(cursor, event_id):
    if is_admin():
        return True
    user_id = session.get("usuario_id")
    if not user_id:
        return False
    cursor.execute(
        "SELECT responsavel_id, clube_id FROM eventos WHERE id = %s",
        (event_id,),
    )
    event = cursor.fetchone()
    if event is None:
        return False
    if isinstance(event, dict):
        responsible_id = event["responsavel_id"]
        club_id = event["clube_id"]
    else:
        responsible_id = event[0]
        club_id = event[1]
    if user_id == responsible_id:
        return True
    return club_id is not None and is_club_responsible(cursor, club_id)


def require_admin():
    if not session.get("usuario_id"):
        return redirect(url_for("login"))
    if not is_admin():
        return "Acesso restrito a administradores.", 403
    return None


@app.get("/")
def index():
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    error_message = None
    success_message = (
        "Sua conta foi excluída com sucesso."
        if request.args.get("conta_excluida") == "1"
        else None
    )
    email = request.form.get("email", "").strip().lower()

    if request.method == "POST":
        password = request.form.get("senha", "")
        if not email or not password:
            error_message = "Informe seu e-mail e sua senha."
        else:
            connection = None
            cursor = None
            try:
                connection = get_db_connection()
                cursor = connection.cursor()
                cursor.execute(
                    "SELECT id, nome, email, senha_hash, tipo "
                    "FROM usuarios WHERE email = %s",
                    (email,),
                )
                user = cursor.fetchone()
                if user and check_password_hash(user[3], password):
                    session.clear()
                    session["usuario_id"] = user[0]
                    session["nome"] = user[1]
                    session["tipo"] = user[4]
                    return redirect(url_for("index"))
                error_message = "E-mail ou senha incorretos."
            except DATABASE_ERRORS:
                app.logger.exception("Falha ao autenticar usuário")
                error_message = "Não foi possível conectar ao banco de dados."
            finally:
                if cursor is not None:
                    cursor.close()
                if connection is not None and connection.is_connected():
                    connection.close()

    status_code = 200 if request.method == "GET" else 400
    if error_message == "E-mail ou senha incorretos.":
        status_code = 401
    if error_message == "Não foi possível conectar ao banco de dados.":
        status_code = 503
    return render_template(
        "login.html",
        error_message=error_message,
        success_message=success_message,
        email=email,
    ), status_code


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/perfil", methods=["GET", "POST"])
def user_profile():
    user_id = session.get("usuario_id")
    if not user_id:
        return redirect(url_for("login"))

    is_post = request.method == "POST"
    name = request.form.get("nome", "").strip() if is_post else ""
    email = request.form.get("email", "").strip().lower() if is_post else ""
    current_password = request.form.get("senha_atual", "") if is_post else ""
    new_password = request.form.get("nova_senha", "") if is_post else ""
    delete_errors = {
        "senha": "A senha atual está incorreta.",
        "confirmacao": "Confirme que deseja excluir sua conta.",
    }
    error_message = None if is_post else delete_errors.get(request.args.get("erro"))
    status_code = 200
    user = None
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT id, nome, email, senha_hash, tipo FROM usuarios WHERE id = %s",
            (user_id,),
        )
        user = cursor.fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("login"))

        if is_post:
            if not name or len(name) > 120:
                error_message = "Informe um nome com até 120 caracteres."
            elif len(email) > 254 or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is None:
                error_message = "Informe um e-mail válido."
            elif new_password and len(new_password) < 8:
                error_message = "A nova senha deve ter pelo menos 8 caracteres."
            elif new_password and (
                not current_password or not check_password_hash(user[3], current_password)
            ):
                error_message = "A senha atual está incorreta."

            if error_message is None:
                cursor.execute(
                    "SELECT id FROM usuarios WHERE email = %s AND id <> %s",
                    (email, user_id),
                )
                if cursor.fetchone() is not None:
                    error_message = "Este e-mail já está cadastrado."
                    status_code = 409
                elif new_password:
                    cursor.execute(
                        "UPDATE usuarios SET nome = %s, email = %s, senha_hash = %s "
                        "WHERE id = %s",
                        (name, email, generate_password_hash(new_password), user_id),
                    )
                else:
                    cursor.execute(
                        "UPDATE usuarios SET nome = %s, email = %s WHERE id = %s",
                        (name, email, user_id),
                    )

                if error_message is None:
                    connection.commit()
                    session["nome"] = name
                    session["perfil_atualizado"] = True
                    return redirect(url_for("user_profile"))
        else:
            name = user[1]
            email = user[2]
    except INTEGRITY_ERRORS:
        if is_unique_violation(error):
            error_message = "Este e-mail já está cadastrado."
            status_code = 409
        else:
            app.logger.exception("Falha ao atualizar perfil do usuário")
            error_message = "Não foi possível atualizar seu perfil agora."
            status_code = 503
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao carregar ou atualizar perfil do usuário")
        error_message = "Não foi possível carregar ou atualizar seu perfil agora."
        status_code = 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()

    if is_post and error_message and status_code == 200:
        status_code = 400

    role_labels = {
        "aluno": "Aluno",
        "responsavel": "Responsável por clube",
        "administrador": "Administrador",
    }
    role = user[4] if user is not None else session.get("tipo")
    success_message = session.pop("perfil_atualizado", False)
    return render_template(
        "perfil.html",
        error_message=error_message,
        success_message=success_message,
        nome=name,
        email=email,
        tipo_label=role_labels.get(role, "Não informado"),
    ), status_code


@app.post("/perfil/excluir")
def delete_own_account():
    user_id = session.get("usuario_id")
    if not user_id:
        return redirect(url_for("login"))
    if request.form.get("confirmar_exclusao") != "sim":
        return redirect(url_for("user_profile", erro="confirmacao"))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT senha_hash FROM usuarios WHERE id = %s",
            (user_id,),
        )
        user = cursor.fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("login"))
        if not check_password_hash(user[0], request.form.get("senha_confirmacao", "")):
            return redirect(url_for("user_profile", erro="senha"))

        cursor.execute("DELETE FROM usuarios WHERE id = %s", (user_id,))
        connection.commit()
        session.clear()
        return redirect(url_for("login", conta_excluida="1"))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao excluir conta do usuário")
        return "Não foi possível excluir sua conta agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


def serve_image(table_name, image_id):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            f"SELECT imagem_dados, imagem_mimetype FROM {table_name} WHERE id = %s",
            (image_id,),
        )
        image = cursor.fetchone()
        if image is None or image["imagem_dados"] is None:
            return "Imagem não encontrada.", 404
        return send_file(
            BytesIO(image["imagem_dados"]),
            mimetype=image["imagem_mimetype"],
        )
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao carregar imagem")
        return "Não foi possível carregar a imagem agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.get("/imagens/clubes/<int:club_id>")
def club_image(club_id):
    return serve_image("clubes", club_id)


@app.get("/imagens/publicacoes/<int:post_id>")
def post_image(post_id):
    return serve_image("publicacoes", post_id)


@app.get("/clubes/<int:club_id>")
def club_detail(club_id):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT clubes.id, clubes.nome, clubes.descricao, clubes.categoria, "
            "clubes.local, clubes.horarios, clubes.horario_fim, clubes.dias_reuniao, "
            "clubes.responsavel_id, clubes.imagem_mimetype, "
            "usuarios.nome AS responsavel "
            "FROM clubes JOIN usuarios ON usuarios.id = clubes.responsavel_id "
            "WHERE clubes.id = %s",
            (club_id,),
        )
        club = cursor.fetchone()
        if club is None:
            return "Clube não encontrado.", 404
        club["dias_reuniao_texto"] = label_meeting_days(club["dias_reuniao"])

        cursor.execute(
            "SELECT usuarios.nome "
            "FROM membros_clubes JOIN usuarios ON usuarios.id = membros_clubes.usuario_id "
            "WHERE membros_clubes.clube_id = %s ORDER BY usuarios.nome",
            (club_id,),
        )
        participants = cursor.fetchall()

        user_is_member = False
        if session.get("usuario_id"):
            cursor.execute(
                "SELECT 1 FROM membros_clubes WHERE clube_id = %s AND usuario_id = %s",
                (club_id, session["usuario_id"]),
            )
            user_is_member = cursor.fetchone() is not None

        cursor.execute(
            "SELECT publicacoes.id, publicacoes.conteudo, publicacoes.criado_em, "
            "publicacoes.imagem_mimetype, "
            "usuarios.nome AS autor "
            "FROM publicacoes JOIN usuarios ON usuarios.id = publicacoes.autor_id "
            "WHERE publicacoes.clube_id = %s ORDER BY publicacoes.criado_em DESC",
            (club_id,),
        )
        posts = cursor.fetchall()
        cursor.execute(
            "SELECT comentarios.publicacao_id, comentarios.conteudo, "
            "comentarios.criado_em, usuarios.nome AS autor "
            "FROM comentarios JOIN usuarios ON usuarios.id = comentarios.autor_id "
            "JOIN publicacoes ON publicacoes.id = comentarios.publicacao_id "
            "WHERE publicacoes.clube_id = %s ORDER BY comentarios.criado_em",
            (club_id,),
        )
        comments_by_post = {post["id"]: [] for post in posts}
        for comment in cursor.fetchall():
            comments_by_post[comment["publicacao_id"]].append(comment)

        return render_template(
            "clube_detalhe.html",
            clube=club,
            participantes=participants,
            publicacoes=posts,
            comentarios_por_publicacao=comments_by_post,
            usuario_participa=user_is_member,
        )
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao carregar página do clube")
        return "Não foi possível carregar o clube agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/clubes/<int:club_id>/publicacoes")
def create_post(club_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))
    if session.get("tipo") != "responsavel":
        return "Somente responsáveis podem publicar no clube.", 403

    content = request.form.get("conteudo", "").strip()
    image_data, image_mimetype, image_error = get_uploaded_image("imagem")
    if image_error:
        return image_error, 400
    if len(content) > 5000 or (not content and image_data is None):
        return "Informe um texto de até 5000 caracteres ou adicione uma imagem.", 400

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT id FROM clubes WHERE id = %s AND responsavel_id = %s",
            (club_id, session["usuario_id"]),
        )
        if cursor.fetchone() is None:
            return "Clube não encontrado.", 404
        cursor.execute(
            "INSERT INTO publicacoes "
            "(conteudo, autor_id, clube_id, imagem_dados, imagem_mimetype) "
            "VALUES (%s, %s, %s, %s, %s)",
            (content, session["usuario_id"], club_id, image_data, image_mimetype),
        )
        connection.commit()
        return redirect(url_for("club_detail", club_id=club_id))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao criar publicação")
        return "Não foi possível publicar agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/publicacoes/<int:post_id>/comentarios")
def create_comment(post_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))

    content = request.form.get("conteudo", "").strip()
    if not content or len(content) > 1500:
        return "O comentário deve ter entre 1 e 1500 caracteres.", 400

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT publicacoes.clube_id, clubes.responsavel_id "
            "FROM publicacoes JOIN clubes ON clubes.id = publicacoes.clube_id "
            "WHERE publicacoes.id = %s",
            (post_id,),
        )
        post = cursor.fetchone()
        if post is None:
            return "Publicação não encontrada.", 404
        club_id, responsible_id = post
        if session["usuario_id"] != responsible_id:
            cursor.execute(
                "SELECT 1 FROM membros_clubes WHERE clube_id = %s AND usuario_id = %s",
                (club_id, session["usuario_id"]),
            )
            if cursor.fetchone() is None:
                return "Somente participantes do clube podem comentar.", 403
        cursor.execute(
            "INSERT INTO comentarios (conteudo, autor_id, publicacao_id) "
            "VALUES (%s, %s, %s)",
            (content, session["usuario_id"], post_id),
        )
        connection.commit()
        return redirect(url_for("club_detail", club_id=club_id))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao criar comentário")
        return "Não foi possível comentar agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.get("/eventos")
def list_events():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT eventos.id, eventos.nome, eventos.descricao, eventos.data_hora, "
            "eventos.data_hora_fim, "
            "eventos.local, COALESCE(eventos.organizacao, clubes.nome) AS organizacao, "
            "eventos.responsavel_id, eventos.clube_id, "
            "(SELECT COUNT(*) FROM presencas_eventos "
            "WHERE presencas_eventos.evento_id = eventos.id) AS total_confirmados, "
            "EXISTS (SELECT 1 FROM presencas_eventos "
            "WHERE presencas_eventos.evento_id = eventos.id "
            "AND presencas_eventos.usuario_id = %s) AS usuario_confirmou "
            "FROM eventos LEFT JOIN clubes ON clubes.id = eventos.clube_id "
            "ORDER BY eventos.data_hora",
            (session.get("usuario_id", 0),),
        )
        events = cursor.fetchall()
        for event in events:
            event["pode_ver_confirmados"] = is_event_responsible(cursor, event["id"])
            event["confirmados"] = []
            if event["pode_ver_confirmados"]:
                cursor.execute(
                    "SELECT usuarios.id, usuarios.nome, usuarios.email "
                    "FROM presencas_eventos "
                    "JOIN usuarios ON usuarios.id = presencas_eventos.usuario_id "
                    "WHERE presencas_eventos.evento_id = %s "
                    "ORDER BY usuarios.nome",
                    (event["id"],),
                )
                event["confirmados"] = cursor.fetchall()
        return render_template("eventos.html", eventos=events)
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao consultar eventos")
        return render_template(
            "eventos.html",
            eventos=[],
            error_message="Não foi possível carregar os eventos. Confira se as migrations foram aplicadas.",
        ), 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.route("/eventos/novo", methods=["GET", "POST"])
def create_event():
    if not session.get("usuario_id"):
        return redirect(url_for("login"))
    if not is_admin() and session.get("tipo") != "responsavel":
        return "Somente responsáveis ou administradores podem cadastrar eventos.", 403

    connection = None
    cursor = None
    event_name = request.form.get("nome", "").strip()
    description = request.form.get("descricao", "").strip()
    event_date = request.form.get("data_hora", "").strip()
    event_end_date = request.form.get("data_hora_fim", "").strip()
    location = request.form.get("local", "").strip()
    selected_club = request.form.get("clube_id", "").strip()
    event_type = request.form.get("tipo_vinculo", "").strip()
    organization_name = request.form.get("organizacao", "").strip()
    error_message = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        if is_admin():
            cursor.execute("SELECT id, nome FROM clubes ORDER BY nome")
        else:
            cursor.execute(
                "SELECT id, nome FROM clubes "
                "WHERE responsavel_id = %s "
                "OR EXISTS ("
                "SELECT 1 FROM responsaveis_clubes "
                "WHERE responsaveis_clubes.clube_id = clubes.id "
                "AND responsaveis_clubes.usuario_id = %s"
                ") ORDER BY nome",
                (session["usuario_id"], session["usuario_id"]),
            )
        clubes = cursor.fetchall()
        owned_club_ids = {str(club["id"]) for club in clubes}
        if not event_type:
            event_type = "clube" if clubes else "organizacao"
        if not selected_club and clubes and request.method == "GET":
            selected_club = str(clubes[0]["id"])

        if request.method == "POST":
            if not event_name or len(event_name) > 120:
                error_message = "Informe um nome com até 120 caracteres."
            elif not description or len(description) > 5000:
                error_message = "Informe uma descrição com até 5000 caracteres."
            elif not location or len(location) > 180:
                error_message = "Informe um local com até 180 caracteres."
            elif event_type == "clube" and selected_club not in owned_club_ids:
                error_message = (
                    "Selecione um clube válido."
                    if is_admin()
                    else "Selecione um clube que você administra."
                )
            elif event_type == "organizacao" and (
                not organization_name or len(organization_name) > 180
            ):
                error_message = "Informe uma organização com até 180 caracteres."
            elif event_type not in ("clube", "organizacao"):
                error_message = "Selecione um clube ou uma organização externa."
            else:
                try:
                    parsed_date = datetime.strptime(event_date, "%Y-%m-%dT%H:%M")
                    if parsed_date <= datetime.now():
                        error_message = "A data do evento deve estar no futuro."
                    parsed_end_date = datetime.strptime(
                        event_end_date, "%Y-%m-%dT%H:%M"
                    )
                    if parsed_end_date <= parsed_date:
                        error_message = "O término do evento deve ser depois do início."
                except ValueError:
                    error_message = "Informe as datas e horários de início e término."

            if request.method == "POST" and not error_message:
                cursor.execute(
                    "INSERT INTO eventos "
                    "(nome, descricao, data_hora, data_hora_fim, local, clube_id, organizacao, responsavel_id) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        event_name,
                        description,
                        parsed_date,
                        parsed_end_date,
                        location,
                        int(selected_club) if event_type == "clube" else None,
                        organization_name if event_type == "organizacao" else None,
                        session["usuario_id"],
                    ),
                )
                connection.commit()
                return redirect(url_for("list_events"))

        status_code = 400 if error_message else 200
        return render_template(
            "evento_novo.html",
            clubes=clubes,
            sem_clubes=not clubes,
            error_message=error_message,
            nome=event_name,
            descricao=description,
            data_hora=event_date,
            data_hora_fim=event_end_date,
            local=location,
            clube_selecionado=selected_club,
            modo_evento=event_type,
            organizacao=organization_name,
        ), status_code
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao cadastrar evento")
        return "Não foi possível carregar ou salvar o evento no banco de dados.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.route("/eventos/<int:event_id>/editar", methods=["GET", "POST"])
def edit_event(event_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))
    if not is_admin() and session.get("tipo") != "responsavel":
        return "Somente responsáveis ou administradores podem editar eventos.", 403

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        if is_admin():
            cursor.execute(
                "SELECT id, nome, descricao, data_hora, data_hora_fim, local, organizacao, clube_id "
                "FROM eventos WHERE id = %s",
                (event_id,),
            )
        else:
            cursor.execute(
                "SELECT id, nome, descricao, data_hora, data_hora_fim, local, organizacao, clube_id, responsavel_id "
                "FROM eventos WHERE id = %s",
                (event_id,),
            )
        event = cursor.fetchone()
        if event is None:
            return "Evento não encontrado.", 404
        if not is_admin() and not is_event_responsible(cursor, event_id):
            return "Você não pode editar eventos de outro responsável.", 403

        if is_admin():
            cursor.execute("SELECT id, nome FROM clubes ORDER BY nome")
        else:
            cursor.execute(
                "SELECT id, nome FROM clubes "
                "WHERE responsavel_id = %s "
                "OR EXISTS ("
                "SELECT 1 FROM responsaveis_clubes "
                "WHERE responsaveis_clubes.clube_id = clubes.id "
                "AND responsaveis_clubes.usuario_id = %s"
                ") ORDER BY nome",
                (session["usuario_id"], session["usuario_id"]),
            )
        clubs = cursor.fetchall()

        event_name = request.form.get("nome", event["nome"]).strip()
        description = request.form.get("descricao", event["descricao"]).strip()
        event_date = (
            request.form.get("data_hora", "").strip()
            if request.method == "POST"
            else event["data_hora"].strftime("%Y-%m-%dT%H:%M")
        )
        event_end_date = (
            request.form.get("data_hora_fim", "").strip()
            if request.method == "POST"
            else (event["data_hora_fim"] or event["data_hora"] + timedelta(hours=1))
            .strftime("%Y-%m-%dT%H:%M")
        )
        location = request.form.get("local", event["local"]).strip()
        event_type = request.form.get(
            "tipo_vinculo",
            "clube" if event["clube_id"] is not None else "organizacao",
        ).strip()
        organization_name = request.form.get(
            "organizacao",
            event["organizacao"] or "",
        ).strip()
        selected_club = request.form.get(
            "clube_id",
            str(event["clube_id"]) if event["clube_id"] is not None else "",
        ).strip()
        error_message = None

        if request.method == "POST":
            allowed_club_ids = {str(club["id"]) for club in clubs}
            if not event_name or len(event_name) > 120:
                error_message = "Informe um nome com até 120 caracteres."
            elif not description or len(description) > 5000:
                error_message = "Informe uma descrição com até 5000 caracteres."
            elif not location or len(location) > 180:
                error_message = "Informe um local com até 180 caracteres."
            elif event_type == "clube" and selected_club not in allowed_club_ids:
                error_message = "Selecione um clube válido."
            elif event_type == "organizacao" and (
                not organization_name or len(organization_name) > 180
            ):
                error_message = "Informe uma organização com até 180 caracteres."
            elif event_type not in ("clube", "organizacao"):
                error_message = "Selecione um clube ou uma organização externa."
            else:
                try:
                    parsed_date = datetime.strptime(event_date, "%Y-%m-%dT%H:%M")
                    if parsed_date <= datetime.now():
                        error_message = "A data do evento deve estar no futuro."
                    parsed_end_date = datetime.strptime(
                        event_end_date, "%Y-%m-%dT%H:%M"
                    )
                    if parsed_end_date <= parsed_date:
                        error_message = "O término do evento deve ser depois do início."
                except ValueError:
                    error_message = "Informe as datas e horários de início e término."

            if not error_message:
                cursor.execute(
                    "UPDATE eventos SET nome = %s, descricao = %s, data_hora = %s, "
                    "data_hora_fim = %s, "
                    "local = %s, clube_id = %s, organizacao = %s "
                    "WHERE id = %s",
                    (
                        event_name,
                        description,
                        parsed_date,
                        parsed_end_date,
                        location,
                        int(selected_club) if event_type == "clube" else None,
                        organization_name if event_type == "organizacao" else None,
                        event_id,
                    ),
                )
                connection.commit()
                if is_admin():
                    return redirect(url_for("admin_dashboard", sucesso="Evento atualizado."))
                return redirect(url_for("list_events"))

        return render_template(
            "evento_novo.html",
            clubes=clubs,
            sem_clubes=not clubs,
            error_message=error_message,
            nome=event_name,
            descricao=description,
            data_hora=event_date,
            data_hora_fim=event_end_date,
            local=location,
            clube_selecionado=selected_club,
            modo_evento=event_type,
            organizacao=organization_name,
            evento_id=event_id,
        ), 400 if error_message else 200
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao editar evento")
        return "Não foi possível carregar ou salvar o evento.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/eventos/<int:event_id>/confirmar")
def confirm_event_presence(event_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT id FROM eventos WHERE id = %s", (event_id,))
        if cursor.fetchone() is None:
            return "Evento não encontrado.", 404
        cursor.execute(
            "INSERT IGNORE INTO presencas_eventos (usuario_id, evento_id) "
            "VALUES (%s, %s)",
            (session["usuario_id"], event_id),
        )
        connection.commit()
        return redirect(url_for("list_events"))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao confirmar presença no evento")
        return "Não foi possível confirmar presença agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/eventos/<int:event_id>/cancelar-presenca")
def cancel_event_presence(event_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM presencas_eventos WHERE usuario_id = %s AND evento_id = %s",
            (session["usuario_id"], event_id),
        )
        connection.commit()
        return redirect(url_for("list_events"))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao cancelar presença no evento")
        return "Não foi possível cancelar presença agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/eventos/<int:event_id>/excluir")
def delete_event(event_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))
    if not is_admin() and session.get("tipo") != "responsavel":
        return "Somente responsáveis ou administradores podem excluir eventos.", 403

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT id, responsavel_id FROM eventos WHERE id = %s",
            (event_id,),
        )
        event = cursor.fetchone()
        if event is None:
            return "Evento não encontrado.", 404
        if not is_admin() and session["usuario_id"] != event[1]:
            return "Você não pode excluir eventos de outro clube.", 403

        cursor.execute("DELETE FROM eventos WHERE id = %s", (event_id,))
        if cursor.rowcount == 0:
            return "Evento não encontrado.", 404
        connection.commit()
        return redirect(url_for("list_events"))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao excluir evento")
        return "Não foi possível excluir o evento agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.get("/clubes")
def list_clubs():
    connection = None
    cursor = None
    search_term = request.args.get("q", "").strip()
    selected_category = request.args.get("categoria", "").strip()
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        query = (
            "SELECT clubes.id, clubes.responsavel_id, clubes.nome, clubes.descricao, clubes.categoria, "
            "clubes.imagem_mimetype, "
            "clubes.local, clubes.horarios, clubes.horario_fim, clubes.dias_reuniao, "
            "usuarios.nome AS responsavel, "
            "(SELECT COUNT(*) FROM membros_clubes "
            "WHERE membros_clubes.clube_id = clubes.id) AS total_membros, "
            "EXISTS (SELECT 1 FROM membros_clubes "
            "WHERE membros_clubes.clube_id = clubes.id AND membros_clubes.usuario_id = %s) "
            "AS usuario_participa "
            "FROM clubes JOIN usuarios ON usuarios.id = clubes.responsavel_id "
        )
        parameters = [session.get("usuario_id", 0)]
        filters = []
        if search_term:
            filters.append(
                "(clubes.nome LIKE %s OR clubes.descricao LIKE %s "
                "OR clubes.categoria LIKE %s)"
            )
            search_pattern = f"%{search_term}%"
            parameters.extend([search_pattern, search_pattern, search_pattern])
        if selected_category:
            filters.append("clubes.categoria = %s")
            parameters.append(selected_category)
        if filters:
            query += "WHERE " + " AND ".join(filters) + " "
        query += "ORDER BY clubes.nome"
        cursor.execute(query, tuple(parameters))
        clubs = cursor.fetchall()
        for club in clubs:
            club["dias_reuniao_texto"] = label_meeting_days(club["dias_reuniao"])
        categories = get_club_categories(cursor)
        return render_template(
            "clubes.html",
            clubes=clubs,
            categorias=categories,
            termo=search_term,
            categoria_selecionada=selected_category,
        )
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao consultar clubes")
        return render_template(
            "clubes.html",
            clubes=[],
            categorias=[],
            termo=search_term,
            categoria_selecionada=selected_category,
            error_message="Não foi possível carregar os clubes. Confira se as migrations foram aplicadas.",
        ), 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/clubes/<int:club_id>/participar")
def join_club(club_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT id FROM clubes WHERE id = %s", (club_id,))
        if cursor.fetchone() is None:
            return "Clube não encontrado.", 404
        cursor.execute(
            "INSERT IGNORE INTO membros_clubes (usuario_id, clube_id) "
            "VALUES (%s, %s)",
            (session["usuario_id"], club_id),
        )
        connection.commit()
        return redirect(url_for("list_clubs"))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao participar do clube")
        return "Não foi possível participar do clube agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/clubes/<int:club_id>/sair")
def leave_club(club_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM membros_clubes WHERE usuario_id = %s AND clube_id = %s",
            (session["usuario_id"], club_id),
        )
        connection.commit()
        return redirect(url_for("list_clubs"))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao sair do clube")
        return "Não foi possível sair do clube agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.route("/clubes/<int:club_id>/editar", methods=["GET", "POST"])
def edit_club(club_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))
    if not is_admin() and session.get("tipo") != "responsavel":
        return "Somente responsáveis ou administradores podem editar clubes.", 403

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        if is_admin():
            cursor.execute(
                "SELECT nome, descricao, categoria, local, horarios, horario_fim, dias_reuniao, imagem_mimetype "
                "FROM clubes WHERE id = %s",
                (club_id,),
            )
        else:
            cursor.execute(
                "SELECT nome, descricao, categoria, local, horarios, horario_fim, dias_reuniao, imagem_mimetype "
                "FROM clubes WHERE id = %s",
                (club_id,),
            )
        club = cursor.fetchone()
        if club is None:
            return "Clube não encontrado.", 404
        if not is_admin() and not is_club_responsible(cursor, club_id):
            return "Você não pode editar este clube.", 403

        categories = get_club_categories(cursor)
        name = request.form.get("nome", club["nome"]).strip()
        description = request.form.get("descricao", club["descricao"]).strip()
        category = request.form.get("categoria", club["categoria"]).strip()
        new_category = request.form.get("nova_categoria", "").strip()
        location = request.form.get("local", club["local"]).strip()
        schedule = request.form.get("horarios", club["horarios"]).strip()
        schedule_end = request.form.get(
            "horario_fim", club["horario_fim"] or ""
        ).strip()
        selected_days = (
            request.form.getlist("dias_reuniao")
            if request.method == "POST"
            else selected_meeting_days(club["dias_reuniao"])
        )
        meeting_days = (
            normalize_meeting_days(selected_days)
            if request.method == "POST"
            else club["dias_reuniao"]
        )
        image_data, image_mimetype, error_message = (
            get_uploaded_image("imagem") if request.method == "POST" else (None, None, None)
        )
        remove_image = request.form.get("remover_imagem") == "sim"

        if request.method == "POST":
            if not error_message:
                if not name or len(name) > 120:
                    error_message = "Informe um nome com até 120 caracteres."
                elif not description or len(description) > 5000:
                    error_message = "Informe uma descrição com até 5000 caracteres."
                elif not category:
                    error_message = "Selecione uma categoria."
                elif not location or len(location) > 180:
                    error_message = "Informe um local com até 180 caracteres."
                elif not schedule or len(schedule) > 180:
                    error_message = "Informe o horário de início."
                elif not schedule_end:
                    error_message = "Informe o horário de término das reuniões."
                elif not is_valid_time_range(schedule, schedule_end):
                    error_message = "O término das reuniões deve ser depois do início."
                elif not meeting_days:
                    error_message = "Selecione ao menos um dia para as reuniões."

            if not error_message:
                category, error_message = resolve_club_category(
                    cursor, category, new_category
                )

            if not error_message:
                image_update = ""
                image_parameters = []
                if image_data is not None:
                    image_update = ", imagem_dados = %s, imagem_mimetype = %s"
                    image_parameters.extend((image_data, image_mimetype))
                elif remove_image:
                    image_update = ", imagem_dados = NULL, imagem_mimetype = NULL"

                if is_admin():
                    cursor.execute(
                        "UPDATE clubes SET nome = %s, descricao = %s, categoria = %s, "
                        "local = %s, horarios = %s, horario_fim = %s, dias_reuniao = %s"
                        + image_update
                        + " WHERE id = %s",
                        (
                            name,
                            description,
                            category,
                            location,
                            schedule,
                            schedule_end,
                            meeting_days,
                            *image_parameters,
                            club_id,
                        ),
                    )
                else:
                    cursor.execute(
                        "UPDATE clubes SET nome = %s, descricao = %s, categoria = %s, "
                        "local = %s, horarios = %s, horario_fim = %s, dias_reuniao = %s" + image_update
                        + " WHERE id = %s",
                        (
                            name,
                            description,
                            category,
                            location,
                            schedule,
                            schedule_end,
                            meeting_days,
                            *image_parameters,
                            club_id,
                        ),
                    )
                connection.commit()
                return redirect(url_for("list_clubs") if not is_admin() else url_for("admin_dashboard", sucesso="Clube atualizado."))

        return render_template(
            "clube_novo.html",
            error_message=error_message,
            nome=name,
            descricao=description,
            categoria=category,
            local=location,
            horarios=schedule,
            horario_fim=schedule_end,
            dias_da_semana=MEETING_DAYS,
            dias_selecionados=selected_days,
            clube_id=club_id,
            tem_imagem=bool(club["imagem_mimetype"]),
            categorias=categories,
            nova_categoria=new_category,
        ), 400 if error_message else 200
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao editar clube")
        return "Não foi possível carregar ou salvar o clube.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/clubes/<int:club_id>/excluir")
def delete_club(club_id):
    if not session.get("usuario_id"):
        return redirect(url_for("login"))
    if not is_admin() and session.get("tipo") != "responsavel":
        return "Somente responsáveis ou administradores podem excluir clubes.", 403

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        if is_admin():
            cursor.execute("DELETE FROM clubes WHERE id = %s", (club_id,))
        else:
            if not is_club_responsible(cursor, club_id):
                return "Você não pode excluir este clube.", 403
            cursor.execute("DELETE FROM clubes WHERE id = %s", (club_id,))
        if cursor.rowcount == 0:
            return "Clube não encontrado.", 404
        connection.commit()
        if is_admin():
            return redirect(url_for("admin_dashboard", sucesso="Clube excluído."))
        return redirect(url_for("list_clubs"))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao excluir clube")
        return "Não foi possível excluir o clube agora.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.route("/clubes/novo", methods=["GET", "POST"])
def create_club():
    if not session.get("usuario_id"):
        return redirect(url_for("login"))
    if not is_admin() and session.get("tipo") != "responsavel":
        return "Somente responsáveis ou administradores podem cadastrar clubes.", 403

    error_message = None
    name = request.form.get("nome", "").strip()
    description = request.form.get("descricao", "").strip()
    category = request.form.get("categoria", "").strip()
    new_category = request.form.get("nova_categoria", "").strip()
    location = request.form.get("local", "").strip()
    schedule = request.form.get("horarios", "").strip()
    schedule_end = request.form.get("horario_fim", "").strip()
    selected_days = request.form.getlist("dias_reuniao") if request.method == "POST" else []
    meeting_days = normalize_meeting_days(selected_days)
    responsible_ids = request.form.getlist("responsavel_ids")
    responsible_id = responsible_ids[0] if responsible_ids else request.form.get("responsavel_id", "").strip()
    image_data, image_mimetype, error_message = (
        get_uploaded_image("imagem") if request.method == "POST" else (None, None, None)
    )

    connection = None
    cursor = None
    responsibles = []
    categories = []
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        categories = get_club_categories(cursor)

        if is_admin():
            cursor.execute(
                "SELECT id, nome FROM usuarios "
                "WHERE tipo IN ('responsavel', 'administrador') ORDER BY nome"
            )
            responsibles = cursor.fetchall()
            if not responsible_ids:
                responsible_ids = [str(session["usuario_id"])]
            responsible_id = responsible_ids[0]
        else:
            responsible_id = str(session["usuario_id"])
            responsible_ids = [responsible_id]

        if request.method == "POST":
            if not error_message:
                if not name or len(name) > 120:
                    error_message = "Informe um nome com até 120 caracteres."
                elif not description or len(description) > 5000:
                    error_message = "Informe uma descrição com até 5000 caracteres."
                elif not category:
                    error_message = "Selecione uma categoria."
                elif not location or len(location) > 180:
                    error_message = "Informe um local com até 180 caracteres."
                elif not schedule:
                    error_message = "Informe o horário de início."
                elif not schedule_end:
                    error_message = "Informe o horário de término das reuniões."
                elif not is_valid_time_range(schedule, schedule_end):
                    error_message = "O término das reuniões deve ser depois do início."
                elif not meeting_days:
                    error_message = "Selecione ao menos um dia para as reuniões."

            if not error_message and is_admin():
                placeholders = ",".join(["%s"] * len(responsible_ids))
                cursor.execute(
                    "SELECT id FROM usuarios "
                    "WHERE id IN (" + placeholders + ") "
                    "AND tipo IN ('responsavel', 'administrador')",
                    tuple(responsible_ids),
                )
                valid_ids = {str(row["id"]) for row in cursor.fetchall()}
                if len(valid_ids) != len(set(responsible_ids)):
                    error_message = "Selecione responsáveis válidos."

            if not error_message:
                category, error_message = resolve_club_category(
                    cursor, category, new_category
                )

            if not error_message:
                insert_club_statement = (
                    "INSERT INTO clubes "
                    "(nome, descricao, categoria, local, horarios, horario_fim, dias_reuniao, responsavel_id, "
                    "imagem_dados, imagem_mimetype) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                )
                insert_parameters = (
                    name,
                    description,
                    category,
                    location,
                    schedule,
                    schedule_end,
                    meeting_days,
                    responsible_id,
                    image_data,
                    image_mimetype,
                )
                if db.engine.dialect.name == "postgresql":
                    cursor.execute(
                        insert_club_statement + " RETURNING id",
                        insert_parameters,
                    )
                    inserted_club = cursor.fetchone()
                    club_id = inserted_club["id"] if inserted_club else None
                else:
                    cursor.execute(insert_club_statement, insert_parameters)
                    club_id = getattr(cursor, "lastrowid", None)
                if club_id is not None:
                    for responsible_user_id in responsible_ids:
                        cursor.execute(
                            "INSERT IGNORE INTO responsaveis_clubes (usuario_id, clube_id) "
                            "VALUES (%s, %s)",
                            (responsible_user_id, club_id),
                        )
                connection.commit()
                if is_admin():
                    return redirect(url_for("admin_dashboard", sucesso="Clube criado com sucesso."))
                return redirect(url_for("list_clubs"))

        status_code = 400 if error_message else 200
        if error_message == "Não foi possível salvar o clube no banco de dados.":
            status_code = 503
        return render_template(
            "clube_novo.html",
            error_message=error_message,
            nome=name,
            descricao=description,
            categoria=category,
            local=location,
            horarios=schedule,
            horario_fim=schedule_end,
            dias_da_semana=MEETING_DAYS,
            dias_selecionados=selected_days,
            responsavel_id=responsible_id,
            responsaveis=responsibles,
            categorias=categories,
            nova_categoria=new_category,
            clube_id=None,
        ), status_code
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao cadastrar clube")
        return render_template(
            "clube_novo.html",
            error_message="Não foi possível salvar o clube no banco de dados.",
            nome=name,
            descricao=description,
            categoria=category,
            local=location,
            horarios=schedule,
            horario_fim=schedule_end,
            dias_da_semana=MEETING_DAYS,
            dias_selecionados=selected_days,
            responsavel_id=responsible_id,
            responsaveis=responsibles,
            categorias=categories,
            nova_categoria=new_category,
            clube_id=None,
        ), 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.route("/cadastro", methods=["GET", "POST"])
def register_user():
    error_message = None
    success_message = None
    name = request.form.get("nome", "").strip()
    email = request.form.get("email", "").strip().lower()
    user_type = request.form.get("tipo", "aluno").strip()

    if request.method == "POST":
        password = request.form.get("senha", "")
        if not name or len(name) > 120:
            error_message = "Informe um nome com até 120 caracteres."
        elif not email or len(email) > 254 or "@" not in email:
            error_message = "Informe um e-mail válido."
        elif len(password) < 8:
            error_message = "A senha deve ter pelo menos 8 caracteres."
        elif user_type not in ("aluno", "responsavel"):
            error_message = "Perfil administrativo não pode ser criado pelo cadastro público."
        else:
            connection = None
            cursor = None
            try:
                connection = get_db_connection()
                cursor = connection.cursor()
                cursor.execute(
                    "INSERT INTO usuarios (nome, email, senha_hash, tipo) "
                    "VALUES (%s, %s, %s, %s)",
                    (name, email, generate_password_hash(password), user_type),
                )
                connection.commit()
                success_message = "Cadastro realizado com sucesso."
                name = ""
                email = ""
                user_type = "aluno"
            except INTEGRITY_ERRORS as error:
                if is_unique_violation(error):
                    error_message = "Este e-mail já está cadastrado."
                else:
                    app.logger.exception("Falha ao cadastrar usuário")
                    error_message = "Não foi possível concluir o cadastro agora."
            except DATABASE_ERRORS:
                app.logger.exception("Falha ao cadastrar usuário")
                error_message = "Não foi possível conectar ao banco de dados."
            finally:
                if cursor is not None:
                    cursor.close()
                if connection is not None and connection.is_connected():
                    connection.close()

    status_code = 400 if error_message else 200
    if error_message == "Este e-mail já está cadastrado.":
        status_code = 409
    elif error_message == "Não foi possível conectar ao banco de dados.":
        status_code = 503

    return render_template(
        "cadastro.html",
        error_message=error_message,
        success_message=success_message,
        nome=name,
        email=email,
        tipo=user_type,
    ), status_code


@app.get("/admin")
def admin_dashboard():
    denied = require_admin()
    if denied:
        return denied

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT id, nome, email, tipo, criado_em "
            "FROM usuarios ORDER BY nome"
        )
        users = cursor.fetchall()
        cursor.execute(
            "SELECT clubes.id, clubes.nome, clubes.categoria, clubes.local, clubes.responsavel_id, "
            "usuarios.nome AS responsavel "
            "FROM clubes JOIN usuarios ON usuarios.id = clubes.responsavel_id "
            "ORDER BY clubes.nome"
        )
        clubs = cursor.fetchall()
        for club in clubs:
            club["responsavel_ids"] = [club["responsavel_id"]]
            try:
                cursor.execute(
                    "SELECT usuarios.id, usuarios.nome "
                    "FROM responsaveis_clubes "
                    "JOIN usuarios ON usuarios.id = responsaveis_clubes.usuario_id "
                    "WHERE responsaveis_clubes.clube_id = %s "
                    "ORDER BY usuarios.nome",
                    (club["id"],),
                )
                club["responsaveis"] = cursor.fetchall()
                if club["responsaveis"]:
                    club["responsavel_ids"] = [
                        responsible["id"] for responsible in club["responsaveis"]
                    ]
            except DATABASE_ERRORS:
                app.logger.warning(
                    "A tabela responsaveis_clubes ainda não está disponível."
                )
        cursor.execute(
            "SELECT eventos.id, eventos.nome, eventos.data_hora, eventos.data_hora_fim, eventos.local, "
            "eventos.organizacao, eventos.clube_id, clubes.nome AS clube "
            "FROM eventos LEFT JOIN clubes ON clubes.id = eventos.clube_id "
            "ORDER BY eventos.data_hora DESC"
        )
        events = cursor.fetchall()
        return render_template(
            "admin.html",
            usuarios=users,
            clubes=clubs,
            eventos=events,
            responsaveis=[
                user for user in users if user["tipo"] in ("responsavel", "administrador")
            ],
            success_message=request.args.get("sucesso"),
            error_message=request.args.get("erro"),
        )
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao carregar o painel administrativo")
        return "Não foi possível carregar o painel administrativo.", 503
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/admin/usuarios/<int:user_id>/tipo")
def admin_update_user_role(user_id):
    denied = require_admin()
    if denied:
        return denied

    new_role = request.form.get("tipo", "").strip()
    if new_role not in ("aluno", "responsavel", "administrador"):
        return redirect(url_for("admin_dashboard", erro="Perfil inválido."))
    if user_id == session.get("usuario_id"):
        return redirect(url_for("admin_dashboard", erro="Não é possível alterar seu próprio perfil."))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT tipo FROM usuarios WHERE id = %s",
            (user_id,),
        )
        target_user = cursor.fetchone()
        if target_user is None:
            return redirect(url_for("admin_dashboard", erro="Usuário não encontrado."))
        if target_user[0] == "administrador":
            return redirect(url_for("admin_dashboard", erro="Não é possível alterar o perfil de outro administrador."))
        cursor.execute(
            "UPDATE usuarios SET tipo = %s WHERE id = %s",
            (new_role, user_id),
        )
        if cursor.rowcount == 0:
            return redirect(url_for("admin_dashboard", erro="Usuário não encontrado."))
        connection.commit()
        return redirect(url_for("admin_dashboard", sucesso="Perfil do usuário atualizado."))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao atualizar perfil administrativo")
        return redirect(url_for("admin_dashboard", erro="Não foi possível atualizar o usuário."))
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/admin/usuarios/<int:user_id>/excluir")
def admin_delete_user(user_id):
    denied = require_admin()
    if denied:
        return denied
    if user_id == session.get("usuario_id"):
        return redirect(url_for("admin_dashboard", erro="Não é possível excluir sua própria conta."))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM usuarios WHERE id = %s AND tipo <> %s",
            (user_id, "administrador"),
        )
        if cursor.rowcount == 0:
            cursor.execute(
                "SELECT tipo FROM usuarios WHERE id = %s",
                (user_id,),
            )
            target_user = cursor.fetchone()
            if target_user is not None and target_user[0] == "administrador":
                return redirect(
                    url_for(
                        "admin_dashboard",
                        erro="Não é possível excluir outro administrador.",
                    )
                )
            return redirect(url_for("admin_dashboard", erro="Usuário não encontrado."))
        connection.commit()
        return redirect(url_for("admin_dashboard", sucesso="Usuário excluído."))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao excluir usuário")
        return redirect(url_for("admin_dashboard", erro="Não foi possível excluir o usuário."))
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/admin/clubes/<int:club_id>/responsavel")
def admin_change_club_owner(club_id):
    denied = require_admin()
    if denied:
        return denied

    responsible_ids = request.form.getlist("responsavel_ids")
    if not responsible_ids:
        return redirect(url_for("admin_dashboard", erro="Selecione ao menos um responsável."))

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        placeholders = ",".join(["%s"] * len(responsible_ids))
        cursor.execute(
            "SELECT id FROM usuarios "
            "WHERE id IN (" + placeholders + ") "
            "AND tipo IN ('responsavel', 'administrador')",
            tuple(responsible_ids),
        )
        valid_rows = cursor.fetchall()
        valid_ids = {str(row["id"]) if isinstance(row, dict) else str(row[0]) for row in valid_rows}
        if len(valid_ids) != len(set(responsible_ids)):
            return redirect(url_for("admin_dashboard", erro="Responsável inválido."))
        cursor.execute(
            "UPDATE clubes SET responsavel_id = %s WHERE id = %s",
            (responsible_ids[0], club_id),
        )
        if cursor.rowcount == 0:
            return redirect(url_for("admin_dashboard", erro="Clube não encontrado."))
        cursor.execute(
            "DELETE FROM responsaveis_clubes WHERE clube_id = %s",
            (club_id,),
        )
        for responsible_id in responsible_ids:
            cursor.execute(
                "INSERT IGNORE INTO responsaveis_clubes (usuario_id, clube_id) "
                "VALUES (%s, %s)",
                (responsible_id, club_id),
            )
        connection.commit()
        return redirect(url_for("admin_dashboard", sucesso="Responsável do clube atualizado."))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao alterar responsável do clube")
        return redirect(url_for("admin_dashboard", erro="Não foi possível alterar o responsável."))
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.post("/admin/clubes/<int:club_id>/excluir")
def admin_delete_club(club_id):
    denied = require_admin()
    if denied:
        return denied

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("DELETE FROM clubes WHERE id = %s", (club_id,))
        if cursor.rowcount == 0:
            return redirect(url_for("admin_dashboard", erro="Clube não encontrado."))
        connection.commit()
        return redirect(url_for("admin_dashboard", sucesso="Clube excluído."))
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao excluir clube como administrador")
        return redirect(url_for("admin_dashboard", erro="Não foi possível excluir o clube."))
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.cli.command("promote-admin")
@__import__("click").argument("email")
def promote_admin(email):
    """Promove uma conta existente a administrador. Use apenas pelo terminal."""
    connection = get_db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("UPDATE usuarios SET tipo = 'administrador' WHERE email = %s", (email.strip().lower(),))
        if cursor.rowcount == 0:
            print("Usuário não encontrado.")
            return
        connection.commit()
        print("Usuário promovido a administrador.")
    except DATABASE_ERRORS:
        print("Não foi possível promover o usuário.")
    finally:
        cursor.close()
        if connection.is_connected():
            connection.close()


@app.get("/health/db")
def database_health():
    connection = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        cursor.close()
        return jsonify(status="ok", database="connected")
    except DATABASE_ERRORS:
        app.logger.exception("Falha ao verificar a conexão com o banco de dados")
        return jsonify(status="error", message="Não foi possível conectar ao banco de dados."), 503
    finally:
        if connection is not None and connection.is_connected():
            connection.close()


if __name__ == "__main__":
    app.run(debug=True)