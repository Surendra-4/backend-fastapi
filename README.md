# backend-fastapi

A REST API for a small posts-and-votes app. Users sign up, then log in to get a JWT, and with that token they can post and vote. Every post comes back with its vote count. It's FastAPI on top of PostgreSQL.

This is a learning project. I built it in July and August 2026 while following a FastAPI tutorial, about one feature per commit, so `git log` shows the order everything went in. Earlier versions of the app from along the way are still sitting in `reference/`. There's no frontend, so the docs page FastAPI generates at `/docs` is the closest thing to a UI.

## Stack

- FastAPI, served by Uvicorn locally and by Gunicorn with Uvicorn workers on a server
- PostgreSQL through SQLAlchemy 2.0's ORM and the psycopg 3 driver
- Alembic for migrations
- Pydantic v2 for request and response schemas, plus pydantic-settings for config
- PyJWT for tokens and pwdlib for password hashing
- pytest with FastAPI's `TestClient`

## Running it locally

You need PostgreSQL and Python. The pinned psycopg (3.3.4) needs Python 3.10 or newer.

```bash
git clone https://github.com/Surendra-4/backend-fastapi.git
cd backend-fastapi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install alembic pytest
```

`requirements.txt` pins everything the app itself imports, transitive packages included, but it leaves out Alembic and pytest even though the repo uses both. That's why there's a second `pip install`.

Then make two empty databases:

```bash
createdb fastapi
createdb fastapi_test
```

The main one can have any name. The test one has to be that name plus `_test`, because that's what the tests connect to. Add `-U` and `-h` if your Postgres setup needs them.

### Configuration

`app/config.py` reads eight settings, either from environment variables or from a `.env` file in the folder you run commands from. The names aren't case sensitive. All eight are required, and the app fails at import if one is missing. `.env` is gitignored and the repo doesn't ship an example, so create one at the repo root:

```
DATABASE_HOSTNAME=localhost
DATABASE_PORT=5432
DATABASE_NAME=fastapi
DATABASE_USERNAME=postgres
DATABASE_PASSWORD=your-postgres-password
SECRET_KEY=a-long-random-string
ALGORITHM=HS256
TOKEN_EXPIRATION_MIN=30
```

| Variable | What it's for |
|---|---|
| `DATABASE_HOSTNAME` | Postgres host |
| `DATABASE_PORT` | Postgres port |
| `DATABASE_NAME` | main database, and the tests add `_test` to it |
| `DATABASE_USERNAME` | Postgres user |
| `DATABASE_PASSWORD` | that user's password |
| `SECRET_KEY` | signs the JWTs |
| `ALGORITHM` | JWT signing algorithm, passed straight to PyJWT |
| `TOKEN_EXPIRATION_MIN` | how many minutes a token lasts |

`openssl rand -hex 32` gives you a good `SECRET_KEY`, and `HS256` is the normal choice for `ALGORITHM` with a shared secret. The repo has no default for the expiry, so 30 is just my pick. One catch with the password: the app and Alembic both build the database URL with an f-string and don't escape anything, so a password with an `@` in it breaks the connection string.

### Migrate and run

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the Swagger UI. Create a user with `POST /users/` first. After that, click Authorize and put your email in the `username` box. Swagger then logs in through `/login` for you and attaches the token to every request.

Or do the same from a terminal:

```bash
curl -X POST http://127.0.0.1:8000/users/ \
  -H "Content-Type: application/json" \
  -d '{"email": "me@example.com", "password": "my-password"}'

curl -X POST http://127.0.0.1:8000/login \
  -d "username=me@example.com&password=my-password"

# copy access_token from the login response
export TOKEN=paste-it-here

curl -X POST http://127.0.0.1:8000/posts/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title": "first post", "content": "hello"}'

curl -X POST http://127.0.0.1:8000/vote/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"post_id": 1, "direction": 1}'

curl "http://127.0.0.1:8000/posts/?search=first&limit=5" \
  -H "Authorization: Bearer $TOKEN"
```

Mind the trailing slashes. `/users/`, `/posts/` and `/vote/` are declared with one, and without it FastAPI answers with a 307 redirect. Browsers and the test client follow that, but curl only does with `-L`.

## Endpoints

Eleven routes across four routers. "Login" means the route wants an `Authorization: Bearer <token>` header.

| Method | Path | Login | What it does |
|---|---|---|---|
| POST | `/users/` | no | Sign up with an email and password. Returns the new user with a 201. |
| GET | `/users/{id}` | no | Look up a user by id. Returns their email and signup time. |
| POST | `/login` | no | Form fields `username` (your email) and `password`. Returns a bearer token. |
| GET | `/posts/` | yes | All posts with vote counts. Takes `search`, `limit` (default 10) and `skip` (default 0). |
| POST | `/posts/` | yes | Create a post owned by you. `title` and `content` are required, `published` defaults to true. |
| GET | `/posts/user` | yes | Your own posts with vote counts. |
| GET | `/posts/latest` | yes | Your newest post. |
| GET | `/posts/{id}` | yes | One post with its vote count. |
| PUT | `/posts/{id}` | yes | Replace a post's fields. Owner only. |
| DELETE | `/posts/{id}` | yes | Delete a post. Owner only. Returns 204 with no body. |
| POST | `/vote/` | yes | `{"post_id": 1, "direction": 1}` adds your vote, and direction 0 takes it back. |

The four routes that read posts wrap each one with its count:

```json
{
  "Post": {
    "title": "first post",
    "content": "hello",
    "published": true,
    "id": 1,
    "created_at": "2026-08-04T21:09:39.619298+05:30",
    "owner_id": 1,
    "owner": {
      "id": 1,
      "email": "me@example.com",
      "created_at": "2026-08-04T21:09:39.392961+05:30"
    }
  },
  "votes": 1
}
```

That capital `P` comes from SQLAlchemy. The query returns `(Post, votes)` rows and the response schema reads them by attribute, so the field has to carry the model's class name.

`PUT` replaces all three editable fields, so `title` and `content` are required and a missing `published` goes back to true. Editing or deleting a post you don't own gets a 403. Voting twice on the same post gets a 409, and taking back a vote you never gave gets a 404. Nothing stops you voting on your own post, though.

## How login works

Signup hashes the password with pwdlib's `PasswordHash.recommended()`, which is Argon2, and only the hash goes into the database. `bcrypt` and `passlib` are pinned in `requirements.txt` as well, but nothing in the code imports them.

`POST /login` uses OAuth2's password flow through FastAPI's `OAuth2PasswordRequestForm`, so it expects form data and the email goes in a field called `username`. Send JSON and you get a 422. When the password checks out against the stored hash, the response is:

```json
{"access_token": "eyJhbGciOiJIUzI1NiIs...", "token_type": "bearer"}
```

That token is a JWT signed with `SECRET_KEY` using `ALGORITHM`. Its payload holds the email and an `exp` claim set `TOKEN_EXPIRATION_MIN` minutes ahead.

Protected routes depend on `get_current_user` in `app/oauth2.py`. It pulls the bearer token from the header and decodes it with PyJWT, which also rejects expired tokens. Then it loads the user whose email is in the payload. With no token you get a 401 `Not authenticated`. An expired token, or one signed with a different key, gets a 401 `Invalid credentials`.

There's no refresh token and no logout. A token works until it expires, and rotating `SECRET_KEY` is the only way to cut them all off early.

## Data model

Three tables. `app/models.py` defines them, and the migrations build the same schema.

```
users   id PK | email (unique) | password (the hash) | created_at
posts   id PK | title | content | published (default true) | created_at | owner_id -> users.id
votes   post_id -> posts.id | user_id -> users.id | PK (post_id, user_id)
```

Every column is `NOT NULL`, and every `created_at` is a `timestamptz` that defaults to `NOW()`. All the foreign keys cascade on delete, so deleting a post takes its votes with it. Deleting a user would take their posts and votes too, but there's no endpoint for that, so it only happens if you do it in SQL.

`votes` has no id column. Its primary key is the `(post_id, user_id)` pair, so the database won't accept a second vote from the same user on the same post even if the API's own check somehow missed it. `Post.owner` is a SQLAlchemy relationship, and that's where the `owner` object in post responses comes from.

## Migrations

Six Alembic revisions in one straight line:

| Revision | Change |
|---|---|
| `8ecfc99924f9` | creates `posts` with just `id` and `title` |
| `0b100fc76448` | adds `content` |
| `843ff92ebc77` | creates `users` |
| `93d06ee1c0a5` | adds `owner_id` and the `posts_users_fkey` foreign key |
| `a47d96f8e37a` | adds `published` and `created_at` to `posts` |
| `14388ca36192` | creates `votes` (this is head) |

The first five are hand-written. The last one came out of `alembic revision --autogenerate`. `alembic/env.py` builds the database URL from the same settings as the app, so the placeholder URL in `alembic.ini` never gets used. It also hands `Base.metadata` to autogenerate to compare against. On a freshly migrated database `alembic check` finds nothing new, so the models and the migrations agree.

The app doesn't create tables when it starts. The docstring at the top of `models.py` still says it does, but the `create_all` call it describes came out of `main.py` when Alembic went in. So run the migrations before starting the server, or every query fails.

Run these from the repo root, where `alembic.ini` lives:

```bash
alembic upgrade head    # build or update the schema
alembic current         # show which revision the database is on
alembic downgrade -1    # undo the last revision
```

## Tests

There's one test. `tests/test_users.py` signs up a user through the API and checks for a 201 and the right email in the response.

`tests/test_base.py` does the setup. It points the app at a second database, named after `DATABASE_NAME` with `_test` on the end, and creates the tables there with `Base.metadata.create_all`. Alembic isn't involved. Then it overrides the `get_db` dependency so every request in the test uses that database.

So the test needs a running Postgres with the `_test` database already created, plus the same settings as the app. The setup can make tables but it can't make the database itself. Without it, pytest stops during collection with `database "fastapi_test" does not exist`.

```bash
pytest
```

It passes once. Nothing cleans up afterward, so the next run tries to sign up the same email again and fails with an `IntegrityError` from the unique constraint. Recreate the test database before each run:

```bash
dropdb fastapi_test && createdb fastapi_test && pytest
```

You'll also see some deprecation warnings, about the class-based `Config` in the Pydantic models and the old `declarative_base` import in `database.py`. Nothing breaks because of them yet.

The two pytest practice files in `reference/` are named `no_test_*.py`, so pytest skips them. To run them anyway:

```bash
python -m pytest reference/no_test_bank.py reference/no_test_calculations.py
```

It has to be `python -m pytest` there, because they import `reference.bank` and `reference.calculations`, which only resolve with the repo root on the path.

## Deployment

`gunicorn.service` is a systemd unit for a Linux server. It starts Gunicorn with four Uvicorn worker processes listening on `0.0.0.0:8000`. Gunicorn runs as the user `surendra` out of `/home/surendra/app/src/`, with `PATH` set to just the virtualenv's `bin` folder in `/home/surendra/app/venv`. Environment variables come from the file named in `EnvironmentFile`, and once the unit is enabled it starts on boot.

Fix the unit before you use it. `EnvironmentFile` points at `/home/sanjeev/.env`, which doesn't match the `surendra` paths everywhere else in the file, and systemd refuses to start a unit whose `EnvironmentFile` is missing. Point it at your real `.env`, and change the other paths to match where the code and the venv live on your server.

Gunicorn isn't in `requirements.txt` either, so install it into the venv. Then copy the unit in and enable it:

```bash
pip install gunicorn
sudo cp gunicorn.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now gunicorn
```

`uvicorn.workers.UvicornWorker` still ships with Uvicorn, but it's deprecated in favor of the separate `uvicorn-worker` package. The unit doesn't run migrations, so do `alembic upgrade head` on the server yourself. There's no reverse proxy or HTTPS setup in the repo, and Gunicorn listens on every interface.

## Project layout

```
app/
  main.py          creates the app and wires up CORS and the routers
  config.py        Settings, read from the environment or .env
  database.py      engine, session factory, get_db dependency
  models.py        SQLAlchemy models for posts, users and votes
  schemas.py       Pydantic request and response models
  oauth2.py        JWT creation and checking, get_current_user
  utils.py         password hashing and verification
  routers/
    auth.py        POST /login
    user.py        /users routes
    post.py        /posts routes
    vote.py        /vote route
alembic/           migration environment and the six revisions
alembic.ini        Alembic config (the URL in it is a placeholder)
tests/             TestClient setup and the one test
reference/         earlier versions of the app, pytest practice
temp.py            scratch file, not used by the app
gunicorn.service   systemd unit for a server
requirements.txt   pinned dependencies
```

## `reference/` and `temp.py`

Leftovers from learning. The app doesn't import any of them.

- `main_no_db.py` keeps posts in a Python list. It still connects to Postgres before it'll start, though, and retries forever if it can't.
- `main_psycopg.py` swaps the list for raw SQL through a psycopg cursor.
- `main_sqlalchemy.py` is the first ORM version.
- `temp_auth.py` and `temp_oauth2.py` are first drafts of the login route and the JWT code.
- `bank.py` and `calculations.py` are toy code for practicing pytest, and the `no_test_*.py` files test them. `BankAccount.interest()` works out 10% of the balance and then throws the number away. No test calls it.

Some of these won't even import anymore, because they point at modules from before the code moved into `app/`. `temp.py` at the root is more of the same, a scratch copy of the early single-file app with a half-done `PUT` route that would crash on its first request. The real app reads all its secrets from the environment.

## What's missing or broken

- No Docker and no CI, so nothing runs the test on push.
- `GET /posts/{id}` never checks whether the post exists, so an unknown id gives a 500 instead of a 404. `GET /posts/latest` does the same for a user with no posts.
- Signing up with an email that's already taken is a 500 too. The unique constraint blocks the duplicate, but nothing turns that database error into a clean response.
- `/login` gives the same 403 for an unknown email and a wrong password, so it won't tell anyone which emails are registered. `GET /users/{id}` will, to anyone, no login needed.
- No password rules. An empty string is a valid password.
- `published` gets stored and returned, but nothing filters on it, so unpublished posts show up in everyone's feed.
- `search` is a case-sensitive substring match on the title, so `hello` won't find "Hello World".
- CORS allows exactly one origin, `http://localhost:8000`, which is where the API itself runs. Same-origin requests never needed CORS, so the list lets in nobody new. Add your frontend's origin to `origins` in `app/main.py` before pointing a browser app at it.
- `POST /posts/` returns 200 where 201 would make more sense, and `POST /vote/` returns 201 even when it's removing a vote.
