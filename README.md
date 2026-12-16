# IF Clubes

Aplicação Flask com MySQL para desenvolvimento local e PostgreSQL do Supabase para produção.

## Desenvolvimento local

Abra o Prompt de Comando (`cmd`) na pasta do projeto. Crie e ative o ambiente virtual, depois instale as dependências:

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
```

Configure as variáveis locais em `.env`. O padrão usa MySQL local (`localhost`, porta `3306`, usuário `root`, banco `if_clubes`); informe a senha em `DB_PASSWORD`. O `.env` é ignorado pelo Git e não deve ser publicado.

Para preparar ou atualizar as tabelas do banco selecionado:

```bat
flask --app app db upgrade
```

Essa migration também adiciona armazenamento de imagens de clubes e publicações ao banco de dados. Imagens PNG, JPEG, GIF e WebP de até 5 MB são aceitas.


As categorias iniciais são Esporte, Dança e Musical. Novas categorias ficam disponíveis para os próximos cadastros; nomes repetidos por diferenças de maiúsculas, espaços ou acentos são tratados como a mesma categoria. O cadastro de clubes também permite selecionar os dias recorrentes de reunião.

Inicie o servidor local:

```bat
flask --app app run --debug
```

A aplicação ficará em `http://127.0.0.1:5000`. A rota `/health/db` verifica a conexão com o banco.

## Supabase e Vercel

Crie o projeto no Supabase e copie a connection string em **Connect**. Para aplicar migrations a partir do seu computador, use a conexão **Direct** (porta `5432`); se a rede não suportar IPv6, use o **Session pooler**. Coloque temporariamente essa URL em `DATABASE_URL` no `.env` local e rode pelo CMD:

```cmd
flask --app app db upgrade
```

Esse comando cria as tabelas e registra a migration; ele não copia registros existentes do MySQL. Depois, remova `DATABASE_URL` do `.env` ou restaure sua configuração local.

Na Vercel, importe o repositório e configure antes do deploy:

- `DATABASE_URL`: connection string do Supabase em **Transaction pooler** (porta `6543`).
- `SECRET_KEY`: gere uma chave no CMD com `python -c "import secrets; print(secrets.token_hex(32))"` e cadastre o resultado diretamente nas variáveis da Vercel.

O app exige SSL para URLs PostgreSQL e usa `NullPool` na Vercel. O entrypoint `app.py` é detectado automaticamente. Os arquivos estáticos ficam em `public/static/` e continuam disponíveis pelos caminhos `/static/...`.

### Promover o primeiro administrador

Crie normalmente uma conta pelo site e, em seguida, execute pelo CMD na pasta do projeto:

```bat
flask --app app promote-admin seu-email@exemplo.com
```

Esse comando muda diretamente o perfil no banco e não é acessível pelo cadastro público. Faça login novamente para a sessão reconhecer o perfil de administrador.

Após entrar como administrador, o menu principal mostra o link **Painel**. Essa área permite visualizar e editar usuários, alterar responsáveis de clubes, editar ou excluir clubes e gerenciar eventos. O administrador não pode alterar o perfil nem excluir a conta de outro administrador.



