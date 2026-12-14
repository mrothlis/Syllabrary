# Databases

Syllabrary keeps everything (syllabi, every published version, settings,
logins, CV PDFs) in one database. It works with four kinds. PostgreSQL is
tested automatically on every change; Microsoft SQL Server 2022 and MySQL 8.4
have passed the full test suite, run by hand; MariaDB uses the MySQL driver
but has not been tested separately.

| Database | Versions | Extra driver to install | `DATABASE_URL` starts with |
|---|---|---|---|
| PostgreSQL | 14 or newer (17 is what the project uses) | none | `postgres://` |
| Microsoft SQL Server, Azure SQL Database | SQL Server 2019 or newer (tested with 2022) | `sqlserver` | `mssql://` |
| MySQL | 8.0.11 or newer (tested with 8.4) | `mysql` | `mysql://` |
| MariaDB | 10.5 or newer | `mysql` | `mysql://` |

You tell Syllabrary which database to use with one setting, `DATABASE_URL`,
written like a web address:

```text
KIND://LOGIN:PASSWORD@SERVER:PORT/DATABASE-NAME
```

> **Passwords with symbols.** Some characters have a special meaning in the
> address, so write them as codes: `@` as `%40`, `:` as `%3A`, `/` as `%2F`,
> `#` as `%23`, `?` as `%3F`, `%` as `%25`, `&` as `%26`. For example, the
> password `Sy@b#1` becomes `Sy%40b%231`. Or ask for a password with only
> letters and numbers.

## What to ask your database team for

> Please create an **empty database** named `syllabrary`, and a **login**
> that owns it (can create and change tables in it). Please allow
> connections from the Syllabrary server's address. Syllabrary needs about
> 1 GB to start; it grows mainly with faculty CV PDFs (5 MB each at most).
> Please include it in your regular database backups.

Keep the database off the public internet: only the Syllabrary server should
reach it.

## PostgreSQL

The Linux guides install PostgreSQL for you; you only need this section for
a PostgreSQL server that IT or a cloud provider runs.

```ini
DATABASE_URL=postgres://LOGIN:PASSWORD@db.example.edu:5432/syllabrary
```

If the server requires encrypted connections (cloud databases usually do),
add `?sslmode=require` to the end.

## Microsoft SQL Server and Azure SQL

Syllabrary uses Microsoft's own Django driver,
[mssql-django](https://pypi.org/project/mssql-django/), with Microsoft's
`mssql-python` connector, which brings its own ODBC driver.

```ini
DATABASE_URL=mssql://LOGIN:PASSWORD@sqlserver.example.edu:1433/syllabrary
```

- **Encryption.** Connections are encrypted by default. If your SQL Server
  uses a certificate your servers don't trust yet (common on internal networks), either
  ask the database team to install a trusted certificate, or add
  `?extra_params=TrustServerCertificate%3Dyes` to the end of the address.
- **Azure SQL Database.** The server name looks like
  `yourserver.database.windows.net`, and the login is a SQL login (not your
  Microsoft account). Allow "Azure services" in its networking settings if
  Syllabrary runs in Azure.
- **Collation.** The default (`SQL_Latin1_General_CP1_CI_AS`) is fine.
- A **named instance** (`SERVER\INSTANCE`) needs its fixed port instead:
  ask the database team which port it listens on.

Install the driver for your setup:

| Setup | How |
|---|---|
| Linux with Docker | Add `DATABASE_DRIVERS=sqlserver` to `.env`, then `sudo ./syllabrary.sh restart` |
| Linux without Docker, Windows | The install script does it when the address starts with `mssql://` |
| Azure, AWS, Google Cloud | Build with `DATABASE_DRIVERS=sqlserver` (each cloud guide shows where) |

## MySQL and MariaDB

```ini
DATABASE_URL=mysql://LOGIN:PASSWORD@mysql.example.edu:3306/syllabrary
```

Ask for the database to use the `utf8mb4` character set, so every language
and symbol is stored correctly:

```sql
CREATE DATABASE syllabrary CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

Install the driver the same way as for SQL Server, using `mysql` in place of
`sqlserver`.

## Checking the connection

After you restart Syllabrary, open `https://YOUR-ADDRESS/healthz`. It says
`ok` when Syllabrary can reach its database, and `database unavailable`
when it can't. If it can't:

- Check the address, login and password (and the symbol codes above).
- Ask the database team whether the Syllabrary server's address is allowed
  through their firewall.
- Look at Syllabrary's log (each install guide's Troubleshooting part says
  where); the database's error message is there.

## Moving to a different database later

Syllabrary can copy everything from one database to another with Django's
standard tools. Ask for help on the project's GitHub page before doing this
on a live site.
