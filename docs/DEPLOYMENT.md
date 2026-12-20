# Putting MortgageMate on the internet (a public demo)

Goal: a link you can send to anyone. Cost: **nothing** (free plans). Time: about 20 minutes, once.

The demo uses **fake data only**. Visitors sign up themselves; they can upload and scan their own practice
documents, and they only ever see their own files. Messages they approve are previews and are never e-mailed.

## The pieces (and why two accounts)

| Piece | What it does | Where (free) |
|---|---|---|
| The app | The website and the server, packaged as one Docker container | **Render** |
| The database | Keeps accounts, files and messages. The app's own disk is wiped on every restart, so data must live elsewhere | **Neon** (free PostgreSQL) |

## Step 1: the database (Neon)
1. Go to neon.tech and sign up (the "Continue with GitHub" button is quickest).
2. Create a project (any name, for example `mortgagemate`).
3. Open the project's **Connection string** and copy it. It looks like
   `postgresql://someuser:somepassword@ep-something.neon.tech/neondb?sslmode=require`.
   **This contains a password: never paste it into GitHub, a chat, or any file in this project.**
   You will paste it into Render's dashboard in step 2, and nowhere else.

## Step 2: the app (Render)
1. Go to render.com and sign up with your GitHub account. Allow it to see the `mortgagemate-ai` repository.
2. **New > Blueprint**, choose the `mortgagemate-ai` repository. Render reads the file `render.yaml` in it.
3. Render asks for three values (they are asked for, not stored in the repository):
   - `DATABASE_URL`: the Neon connection string from step 1.
   - `MORTGAGEMATE_ADMIN_EMAIL`: your own email. This becomes your administrator login.
   - `MORTGAGEMATE_ADMIN_PASSWORD`: a password you choose (at least 10 characters). Use one you do not use anywhere else.
4. Press deploy. The first build takes several minutes. When it says "Live", Render shows your address, for
   example `https://mortgagemate-xxxx.onrender.com`.

## Step 3: use it
- Open the address. You will see the login page.
- Log in with the admin email and password from step 2. You see all files, including the 120 sample borrowers.
- Anyone else can press "Create an account" and try it with their own files.

## Good to know
- **The free app goes to sleep** after about 15 minutes without visitors. The next visit takes up to a minute to
  wake it. Open the link yourself a few minutes before you show it to someone.
- **No real e-mail is sent** from the demo (`MORTGAGEMATE_MAIL=file`): approved messages are saved inside the
  server. This is on purpose: nobody can make your Gmail send to a stranger.
- **The AI is on** (`MORTGAGEMATE_LLM=on`, provider Groq). It needs your free Groq key, typed into the `GROQ_API_KEY`
  box in Render's dashboard (Environment tab). It is never stored in the repository. All visitors share a budget of
  60 AI calls per hour (`MORTGAGEMATE_LLM_PER_HOUR`); when it is used up the site says "try again later" and falls back
  to showing policy sections, so strangers cannot drain your free quota. Document text sent to Groq has sensitive
  numbers removed first (see docs/LLM_DATA_HANDLING.md). To switch the AI off again, set `MORTGAGEMATE_LLM` to `off`.
- **Never upload real documents** to the public demo.
- **Updating:** push to `main` on GitHub and Render rebuilds by itself.
- **Closing sign-up:** add the setting `MORTGAGEMATE_SIGNUP=off` in Render's dashboard.
- **Forgot the admin password:** you cannot reset it by e-mail yet. Log in to Neon's SQL editor and delete the admin
  row from the `users` table; on the next start the app recreates the admin from the two settings above.

## Running the same container on your own computer (needs Docker Desktop)
```
docker build -t mortgagemate .
docker run -p 8000:8000 -e MORTGAGEMATE_ADMIN_EMAIL=you@example.com -e MORTGAGEMATE_ADMIN_PASSWORD="a long password" mortgagemate
```
Then open http://localhost:8000. (Without `DATABASE_URL` it keeps data in a file inside the container, which is
lost when the container is removed.)

## What the settings mean
| Setting | Meaning |
|---|---|
| `DATABASE_URL` | Where data lives. `postgres://` and `postgresql://` addresses are understood. |
| `MORTGAGEMATE_ADMIN_EMAIL`, `MORTGAGEMATE_ADMIN_PASSWORD`, `MORTGAGEMATE_ADMIN_NAME` | Creates the first administrator on start, only if that email has no account yet. Never changes an existing password. |
| `MORTGAGEMATE_COOKIE_SECURE=on` | The login cookie is only sent over HTTPS. |
| `MORTGAGEMATE_MAIL=file` | Messages are saved, not sent. |
| `MORTGAGEMATE_SIGNUP=off` | Nobody can create their own account. |
| `MORTGAGEMATE_LLM=on` | The AI is on (needs `GROQ_API_KEY`). `off` turns it off. |
| `MORTGAGEMATE_LLM_PER_HOUR=60` | Shared cap on AI calls per hour for all visitors. |
