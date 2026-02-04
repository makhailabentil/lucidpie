# Render + Prisma build fix (roundtablex)

Use this when the Render build fails with:

```text
Error: P1001: Can't reach database server at `...:5432`
```

**Cause:** The build runs `prisma db push` and `db:seed`, which need a live DB. Render’s build environment often can’t reach the database.

**Fix:** Don’t run DB operations during build. Run them at release or startup.

---

## 1. Update root `package.json` (roundtablex)

Find the `build:backend` script. Change **from**:

```json
"build:backend": "cd backend && npx prisma generate && npx prisma db push && npm run db:seed && npm run build"
```

**to**:

```json
"build:backend": "cd backend && npx prisma generate && npm run build"
```

(Remove `npx prisma db push` and `npm run db:seed` from the build.)

---

## 2. Run migrations/seed on Render

**Option A – Release Command (recommended)**

1. Render Dashboard → your **Web Service** (roundtablex) → **Settings**.
2. **Release Command** set to:
   ```bash
   cd backend && npx prisma db push && npm run db:seed
   ```
   (Use `npx prisma migrate deploy` if you use migrations instead of `db push`.)
3. Save. Re-deploy.

**Option B – At app startup**

In `backend/package.json`, change the `start` script so it runs migrations/seed before starting the server, e.g.:

```json
"start": "npx prisma db push && npm run db:seed && node dist/index.js"
```

(Adjust paths and entry file to match your backend.)

---

## 3. Check environment

- The **Web Service** must have **Environment** → **DATABASE_URL** set (e.g. from the linked Postgres service’s Internal Database URL).
- Release Command and start script run in the **runtime** environment where the DB is reachable.

After these changes, build will only run `prisma generate` and `npm run build`; DB operations run at release or start.
