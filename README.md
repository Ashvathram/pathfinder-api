# PathFinder API

Accounts, run history, saved maps and the daily map for [PathFinder](../pathfinder-frontend). The web app works without it; signing in only adds places to keep things.

## Run it

```
python -m venv venv
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python dev.py
```

Then start the web app with `npm run dev` in `pathfinder-frontend`. It passes `/api` on to this server. `dev.py` offers a test account, which only ever works on your own computer.

To try real GitHub sign-in, register an OAuth app at github.com/settings/developers with the callback URL `http://localhost:5173/api/auth/callback`, copy `.env.example` to `.env`, and fill in the two GitHub values.

`python -m pytest` runs the tests. Set `TEST_DATABASE_URL` to run them against an empty Postgres database.

## In production

`gunicorn wsgi:app` serves both the API and the built web app, so everything lives on one site. Run `flask --app wsgi db upgrade` before each release. It won't start without `SECRET_KEY` and an `https://` `PUBLIC_URL`; `.env.example` lists every setting.

## What is stored

A GitHub account number and username, plus what people choose to keep. No email addresses, passwords or GitHub tokens. Deleting an account deletes everything attached to it.

| File | Contents |
|---|---|
| `auth.py` | GitHub sign-in and sessions |
| `account.py` | Who is signed in, and account deletion |
| `library.py` | The last 50 runs, and up to 100 named maps |
| `daily.py` | The daily map, scoring and leaderboard |
