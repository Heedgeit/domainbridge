# Hosted PostgreSQL setup (Neon or Supabase)

DomainBridge uses SQLite by default for local development. For a hosted app—especially on a service whose local disk can be replaced—set `DATABASE_URL` to a managed PostgreSQL connection URL. The same connection stores learning sessions, member profiles, progress, reminders, buddy invitations, events, and the human-reviewed public-source knowledge library. Existing conversations and local SQLite records are **not** copied automatically; export/restore or a reviewed migration is required before switching a live deployment.

## 1. Create a database and copy its connection URL

- **Neon:** create a project and database, then copy the connection string from the project dashboard. The pooled URL is appropriate for the app's normal web traffic; keep the provider's TLS option enabled.
- **Supabase:** create a project, open **Connect**, and copy a PostgreSQL URI. Use the session pooler if the hosting service uses IPv4 or if direct database connections are restricted. Follow Supabase's displayed TLS guidance.

Provider dashboards sometimes show placeholders such as `[YOUR-PASSWORD]`. Replace them with the database password and URL-encode special characters in credentials (for example `@` becomes `%40`). Do not paste a real URL into source control, issue comments, screenshots, or chat.

A PostgreSQL URL typically looks like:

```text
postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require
```

DomainBridge normalizes `postgres://` URLs too and enforces `sslmode=require` for non-local hosts. Keep the URL private: it grants database access.

## 2. Set the hosting environment variable

In the web service's environment/secrets settings, add:

```text
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require
```

Set the **same** `DATABASE_URL` on the Telegram companion worker if you deploy `python run_telegram.py`; otherwise the web app and bot will use different stores. Do not commit `.env`. `DATABASE_URL` takes precedence over `DB_PATH`; if it is unset, local SQLite remains at `runs/domainbridge.db`.

Install the project dependencies and deploy as usual. The app initializes its tables on startup. The knowledge-source review table is also created automatically in PostgreSQL. Use the same database for a deployment's web process and companion worker, not a different provider URL per process.

## 3. Verify the connection

Start the app and check its startup logs. A valid URL plus an available PostgreSQL service should initialize the storage schema. Try a conversation, restart the web process, and confirm the session remains available; if using community features, also test sign-in and a buddy invite. Test the Telegram worker against the same database before enabling it for learners.

There is no automatic fallback from an invalid hosted URL to SQLite: startup should fail rather than silently write persistent learner data to an ephemeral disk. If the server cannot connect, verify the URL, password encoding, provider network/IP rules, TLS settings, and whether you copied a direct or pooler URL compatible with your host.

## Operational notes

- Configure provider backups, retention, access controls, and billing/usage alerts. A connection URL alone is not a backup or privacy policy.
- Start with a fresh hosted database for a new deployment. The first startup creates tables but does not migrate existing local SQLite rows or copy previously reviewed RAG sources.
- Keep one web worker while the current frontend keeps its active chat sessions in process memory. PostgreSQL persistence does not by itself make in-memory web sessions shared across multiple replicas.
- Do not expose `DATABASE_URL` to browser JavaScript. All database access stays on the server.
- For production changes to table structure, use reviewed migrations rather than manually editing provider tables. The current application performs safe `CREATE TABLE IF NOT EXISTS` initialization; it is not a general migration framework.
