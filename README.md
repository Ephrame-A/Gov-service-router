# Tequami

Tequami helps people in Addis Ababa find a relevant public service from a short description of what they need. Results show the institution, office details when available, and documents to check before visiting. Service information is submitted by officers and reviewed by an administrator before it appears in citizen search.

This is a developing project. Always confirm requirements with the relevant office before relying on a result.

## Run locally

You need Docker, Python 3.11+, and Node.js 18+.

1. Copy `.env.example` to `.env`. Set a unique `NEXTAUTH_SECRET` of at least 32 characters. Add a Gemini API key if you want LLM-assisted matching.
2. Start PostgreSQL: `docker compose up postgres -d`.
3. In `backend/`, create and activate a virtual environment, install `requirements.txt`, then run `alembic upgrade head`.
4. On a **new, disposable database only**, run `python -m app.db.seed` and `python -m app.agent.generate_embeddings`. The seed command deletes existing catalog data and users.
5. Create your administrator account from `backend/` with `python -m app.db.create_admin your-email@example.com`. The command asks for a password without putting it in shell history.
6. Start the API from `backend/`: `uvicorn app.main:app --reload --port 8000`.
7. In `frontend/`, create `.env.local` with the same `NEXTAUTH_SECRET`, `NEXTAUTH_URL=http://localhost:3000`, and `NEXT_PUBLIC_API_URL=http://localhost:8000`. Run `npm install` and `npm run dev`.

Open `http://localhost:3000` for citizen search, `http://localhost:3000/admin/login` for the administrator, and `http://localhost:3000/officer/login` for officers.

## Staff workflow

Officer account requests are handled outside the app for now. The administrator verifies the person through an official channel, creates the account, and shares a temporary password privately. Officers can change their password from the staff portal. New or revised services wait for administrator review before becoming searchable. The administrator can add or update an institution's office address.

## Security and deployment

- The repository contains no production credentials. Never commit `.env` or `.env.local`.
- Older revisions of this repository contained predictable local demo credentials. Remove or rotate any such accounts before deployment; deleting text from this README does not remove it from Git history.
- Set a unique signing secret in both services, exact HTTPS origins in `CORS_ORIGINS`, and the deployed API and frontend URLs in the frontend environment.
- Add rate limits to the public search and login endpoints before opening the service to the internet.
- Run `alembic upgrade head` during deployment. Do not run the seed script against a populated database.

For backend tests, install `backend/requirements-dev.txt` and run `pytest -q` from `backend/`. For the frontend, run `npm run build` from `frontend/`.
