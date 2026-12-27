# Contributing

Thanks for helping. Bookend is a small project, so a short note first saves everyone time.

## Before you start

- **Bugs**: open an issue with the bug form: what you did, what you saw, your Bookend version and
  your Audiobookshelf version.
- **Ideas**: open an issue with the feature form before writing code, so we can agree it fits.
- **Security problems**: email, don't open an issue. See [SECURITY.md](SECURITY.md).

## Working on the code

The server is Python (FastAPI) in `backend/`; the website is React (Vite) in `frontend/`. You need
Python 3.11 or newer and Node 22.22 or newer.

```sh
cd backend && pip install -e '.[dev]'
cd frontend && npm ci
```

- `npm run dev` in `frontend/` serves the website on http://localhost:5173 and sends `/api` to a
  Bookend on port 7990.
- No Audiobookshelf of your own? Build the website (`npm run build`), then run
  `python ../scripts/demo_server.py` from `backend/`: a Bookend with made-up books on
  http://127.0.0.1:7991 (sign in as Robin, password "root password 1").
- The tests never reach a real server: `backend/tests/fake_abs.py` and `fake_kavita.py` stand in.

## Before you send a pull request

Run the same checks as CI:

```sh
cd backend
ruff check bookend tests
ruff format --check bookend tests
pytest

cd ../frontend
npm run lint
npm audit --audit-level=moderate
npm test
npm run build
```

- Add tests for what you change, and always for anything about sign-in, keys or who may see what.
- If you change a route that `docs/openapi.json` describes, run `python scripts/export_openapi.py`
  from the top folder.
- Keep the words on screen plain and short, like the rest of the app.
- Add a line under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md).
- Never put your own server addresses, keys or names in the code, tests or screenshots. Settings
  belong in `.env`, which git ignores; screenshots come from the demo server.

## License

Bookend is GPL-3.0-or-later. By sending a change you agree it's released under the same license.
