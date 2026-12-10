# Turning on Auth0

The backend has two identity modes, chosen automatically at startup:

- **Dev-login fallback** (default) — no Auth0 vars set. Identity comes from the
  `X-Dev-User-Email` header (or `TISPELL_DEV_USER_EMAIL`), so local dev and the
  test suite need no tenant. This is what's running now.
- **Auth0** — active only when **`AUTH0_DOMAIN`**, **`AUTH0_CLIENT_ID`**,
  **`AUTH0_CLIENT_SECRET`** *and* a session secret are all set. Then `/login`,
  `/callback`, and `/logout` are mounted and the app uses real sign-in.

In **both** modes, who is an admin is derived from **`TISPELL_ADMIN_EMAILS`**
(comma-separated), re-checked on every request — no database editing.

## 1. Create the Auth0 application

In the [Auth0 dashboard](https://manage.auth0.com) → **Applications → Create
Application** → **Regular Web Application** (server-side; *not* SPA/Native).

From its **Settings** tab, copy **Domain**, **Client ID**, **Client Secret**.

Still in Settings, set these (use your real origin; examples use
`https://tispell.example.com`, and the dev row assumes the Vite server on 5173):

| Field | Value |
| --- | --- |
| Allowed Callback URLs | `https://tispell.example.com/callback`, `http://localhost:5173/callback` |
| Allowed Logout URLs | `https://tispell.example.com/`, `http://localhost:5173/` |
| Allowed Web Origins | `https://tispell.example.com`, `http://localhost:5173` |

Save.

## 2. Set the backend environment

| Variable | Value |
| --- | --- |
| `AUTH0_DOMAIN` | e.g. `your-tenant.us.auth0.com` (no `https://`) |
| `AUTH0_CLIENT_ID` | from the app settings |
| `AUTH0_CLIENT_SECRET` | from the app settings — **a secret; set it in the host's env, never in git** |
| `AUTH0_CALLBACK_URL` | the exact callback URL registered above, e.g. `https://tispell.example.com/callback` |
| `SESSION_SECRET` | a long random string — `python -c "import secrets;print(secrets.token_urlsafe(32))"` |
| `TISPELL_ADMIN_EMAILS` | comma-separated admin emails, e.g. `you@example.com` |
| `AUTH0_LOGOUT_RETURN_URL` | *(optional)* where Auth0 returns after logout; defaults to the app root |

Redeploy the backend. On boot it logs nothing special — verify by hitting the app:
an anonymous visit now shows **"Log in with Auth0"** instead of the dev-login box.

> **Why `AUTH0_CALLBACK_URL` matters in dev:** the Vite proxy forwards `/login`,
> `/callback`, `/logout` to the backend with `changeOrigin`, so the backend can't
> reliably derive the browser-facing callback URL. Set `AUTH0_CALLBACK_URL`
> explicitly to the URL the browser uses (the Vite origin in dev), and register
> that same URL in Auth0.

## 3. How it flows

1. Browser hits **`GET /login`** → 302 to Auth0 Universal Login.
2. User signs in; Auth0 redirects to **`GET /callback?code=…`**.
3. Backend exchanges the code, reads the verified **email**, stores it in the
   signed session cookie, and redirects to `/`.
4. Every request resolves identity from that cookie; the role is `admin` if the
   email is in `TISPELL_ADMIN_EMAILS`, else `annotator`.
5. **`GET /logout`** clears the cookie and bounces through Auth0's logout.

## 4. Verify

- `GET /api/me` while signed out → **401** (the frontend reads this as "Auth0
  mode, anonymous" and shows the Auth0 button).
- After signing in → `GET /api/me` returns your email, role, and
  `"auth0_enabled": true`.

To go back to dev mode, unset the three `AUTH0_*` vars and redeploy.
