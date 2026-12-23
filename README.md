# PathFinder API

Accounts, run history, saved maps and the daily map for [PathFinder](https://github.com/Ashvathram/PathFinder). The web app works without it; signing in only adds places to keep things.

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

The web app is a static site that passes `/api` on to this server, so both share one address and the map works even while the API sleeps.

1. Create a free Postgres database on Neon and copy its connection string.
2. On Render, make a Blueprint from this repository. `render.yaml` describes the service, and Render asks for the settings.
3. Do the same with the web app's repository. If Render changes this service's address, update it in that repository's `render.yaml`.
4. Register a second GitHub OAuth app whose callback URL is the web app's address followed by `/api/auth/callback`.

Database changes are applied each time the server starts. `gunicorn wsgi:app` can also serve the built web app itself, if `WEB_DIST` points to it. It won't start without `SECRET_KEY` and an `https://` `PUBLIC_URL`; `.env.example` lists every setting.

## What is stored

A GitHub account number and username, plus what people choose to keep. No email addresses, passwords or GitHub tokens. Deleting an account deletes everything attached to it.

| File | Contents |
|---|---|
| `auth.py` | GitHub sign-in and sessions |
| `account.py` | Who is signed in, and account deletion |
| `library.py` | The last 50 runs, and up to 100 named maps |
| `daily.py` | The daily map, scoring and leaderboard |
