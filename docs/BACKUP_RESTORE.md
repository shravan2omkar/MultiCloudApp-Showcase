# Backup & Restore Guide

The application stores all durable state in PostgreSQL (Supabase in the
recommended deployment): users, sessions, encrypted provider credentials,
instance cache, create plans, operations, audit logs and rate-limit events.
Nothing durable lives in the container filesystem, so redeploying or restarting
the service does not lose data.

> **Critical secret:** `CREDENTIAL_MASTER_KEY` encrypts stored cloud
> credentials with AES-256-GCM. A database backup without the matching master
> key cannot decrypt credentials. Back up the key separately in a password
> manager / secret manager — never in the same repository or database backup.

## 1. What to back up

| Item | Where | Frequency | Notes |
| --- | --- | --- | --- |
| PostgreSQL database | Supabase (or your Postgres host) | Daily minimum; before every release/migration | Contains all application state. |
| `CREDENTIAL_MASTER_KEY` | Secret manager / password manager | On creation and rotation | Required to decrypt credentials. |
| `FLASK_SECRET_KEY` | Secret manager | On rotation | Rotating invalidates nothing stored (sessions are random tokens hashed in DB), but keep it consistent across instances. |
| Environment variables | Secret manager / Render dashboard export | On change | Do not commit. |
| OAuth client secrets | Provider consoles + secret manager | On rotation | |

Supabase free tier provides automated daily backups with a short retention
window. For a self-managed or free-tier database without point-in-time
recovery, schedule your own logical backups.

## 2. Taking a logical backup

Use `pg_dump` from a trusted machine with network access to the database. Use
the session pooler connection string (or direct connection if IPv4 is
available). Prefer a custom-format dump so it can be restored selectively.

```bash
# Read the URL from an environment variable or secret manager; never hardcode it.
export DATABASE_URL="postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require"

pg_dump --format=custom --no-owner --no-privileges --file="multicloud-$(date +%Y%m%d-%H%M%S).dump" "$DATABASE_URL"
```

Store dumps encrypted (for example `age` or `gpg`) in a location with restricted
access. Dumps contain encrypted credential ciphertext, session hashes and audit
logs; treat them as sensitive. Do not commit dumps to Git.

## 3. Restoring

1. **Stop writes**: put the service in maintenance (Render → suspend, or scale
   to zero if available) or accept that writes during restore are lost.
2. **Create/verify the target database** (a fresh Supabase project or a new
   database in the same project).
3. **Restore the dump**:

   ```bash
   psql "$TARGET_DATABASE_URL" --set ON_ERROR_STOP=1 -c 'CREATE SCHEMA IF NOT EXISTS public;'
   pg_restore --no-owner --no-privileges --clean --if-exists --dbname="$TARGET_DATABASE_URL" multicloud-YYYYMMDD-HHMMSS.dump
   ```

   If restoring into an empty database, omit `--clean --if-exists`.
4. **Verify schema version**: the container runs `alembic upgrade head` on
   start. If you restore an older dump, start the app (or run `alembic upgrade
   head` manually) to bring it to the current revision.
5. **Point the app at the restored database**: update `DATABASE_URL` in Render
   and redeploy/restart.
6. **Restore the matching `CREDENTIAL_MASTER_KEY`** if the target environment
   uses a different secret. With the wrong key, credentials fail to decrypt and
   users must reconnect providers.
7. **Verify**:
   - `GET /ready` → `200`, `ready: true`, `schema.status: "ok"`.
   - Sign in and confirm `/api/auth/me` works.
   - Check `/api/instances` and `/api/audit-logs` return expected tenant data.
   - Confirm a stored credential can still be used (or reconnect if the key
     changed).

## 4. Point-in-time / provider backups

- **Supabase**: Project Settings → Database → Backups. Restore via the
  dashboard to a new project or in place (availability depends on plan).
- **Render PostgreSQL** (if you create one yourself): use the provider's backup
  and restore controls. Note that `render.yaml` does **not** create a database.

## 5. Testing restores

A backup is only trustworthy once restored. Periodically restore the latest dump
into a scratch database, run `alembic upgrade head`, start the app against it,
and check `/ready` plus a sign-in. Record the date and result in your operations
log. Do not test restores against the production database.

## 6. Disaster recovery summary

| Scenario | Recovery |
| --- | --- |
| Bad app deploy | Render rollback to previous deploy. |
| Bad migration | Restore latest backup to a new database, point `DATABASE_URL` at it, redeploy previous image. |
| Lost database | Restore latest dump/backup; restore matching `CREDENTIAL_MASTER_KEY`; verify `/ready`. |
| Lost `CREDENTIAL_MASTER_KEY` | Data rows remain, but stored credentials cannot be decrypted. Generate a new key, update Render, and have users delete and re-add provider credentials. |
| Leaked `CREDENTIAL_MASTER_KEY` or DB dump | Rotate `CREDENTIAL_MASTER_KEY` (new key + reconnect credentials), rotate DB password, rotate OAuth secrets, review audit logs. |
| Compromised cloud credential | Revoke it in the provider console, delete the credential in the app, review provider audit logs. |
