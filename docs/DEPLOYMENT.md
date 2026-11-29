# Deploy Wordle Golf to Azure

GitHub Actions builds the FastAPI image and publishes it to GitHub Container Registry (GHCR). Azure Container Apps runs the image, and FastAPI connects to Azure SQL through the app's system-assigned managed identity. Use the [local setup in the README](../README.md#run-fastapi-locally) for development.

| Setting | Current value |
| --- | --- |
| Azure resource group | `wordle-gwc` |
| Static Web App | `wordle-gwc` |
| Frontend URL | `https://wordle-gwc.com` (also `https://salmon-meadow-02d218400.6.azurestaticapps.net/`) |
| Container App | `wordle-gwc-api` in East Asia |
| API URL | `https://api.wordle-gwc.com` (also `https://wordle-gwc-api.calmfield-966fb40e.eastasia.azurecontainerapps.io`) |
| Public image repository | `ghcr.io/sam-d-beamer/wordle-gwc-api` |
| Azure SQL server | `wordle-gwc.database.windows.net` |
| Azure SQL database | `wordle-gwc` |

## Custom domains

`wordle-gwc.com` uses Cloudflare DNS. Keep every record **DNS-only** (grey cloud) so Azure can validate and renew its certificates. The frontend and API share a registrable domain, so the session cookie is first-party.

| Record | Type | Target |
| --- | --- | --- |
| `@` (apex) | CNAME | `salmon-meadow-02d218400.6.azurestaticapps.net` (Cloudflare flattens it at the apex) |
| `@` (apex) | TXT | The validation token Azure issues for the apex domain |
| `api` | CNAME | `wordle-gwc-api.calmfield-966fb40e.eastasia.azurecontainerapps.io` |
| `asuid.api` | TXT | The Container App's custom domain verification ID |

Both domains use free Azure-managed certificates. To recreate the frontend domain, run `az staticwebapp hostname set -n wordle-gwc -g wordle-gwc --hostname wordle-gwc.com --validation-method dns-txt-token --no-wait`, read the token with `az staticwebapp hostname show -n wordle-gwc -g wordle-gwc --hostname wordle-gwc.com --query validationToken`, add it as the apex TXT record, and add the apex CNAME. Azure can take 10 minutes or more to validate an apex domain. For the API, add the DNS records, then run `az containerapp hostname add` followed by `az containerapp hostname bind --validation-method CNAME` for `api.wordle-gwc.com`. Certificate issuance can take up to 20 minutes.

## Deploy the frontend

Pushes to `main` trigger the [frontend deployment workflow](https://github.com/sam-d-beamer/wordle-gwc/blob/main/.github/workflows/deploy-wordle-gwc.yml). It installs dependencies, runs the Practice tests, builds the Vite app from `frontend` into `frontend/dist`, and uploads the built files to Azure Static Web Apps. Pull requests targeting `main` run the frontend checks. Publishing uses the `AZURE_STATIC_WEB_APPS_API_TOKEN_WORDLE_GWC` GitHub repository secret.

To verify a release, check that the workflow's publish step completed and reported the replacement hostname, then open the [live frontend](https://wordle-gwc.com/) and check that Practice loads. The [first deployment from `main`](https://github.com/sam-d-beamer/wordle-gwc/actions/runs/46122157991) published successfully to this hostname.

The workflow for the legacy Static Web App was retired in [PR #7](https://github.com/sam-d-beamer/wordle-gwc/pull/7). The legacy `world-gwc` resource group still contains the old Static Web App and SQL server. Check whether any data is needed from the old database before deleting the group.

## Publish an API image

Tag the commit you intend to deploy with a new `api-v` version. For example, to publish `0.1.2`, run the following from that commit.

```powershell
git tag api-v0.1.2
git push origin api-v0.1.2
```

The [Publish FastAPI image workflow](../.github/workflows/publish-api-image.yml) builds the tagged commit for `linux/amd64`, tests `/health`, and pushes `ghcr.io/sam-d-beamer/wordle-gwc-api:0.1.2`. Wait for the workflow to succeed before selecting the new image tag in Azure.

## Configure the Container App

For a first deployment, create a Container App using the **Consumption** workload profile and a minimum replica count of `0`. For a release to the existing app, open **Revisions and replicas → Create new revision**, edit the existing container, and select the new image tag.

- For the public GHCR image, select **Docker Hub or other registries** and **Public**. If Azure presents separate registry and image fields, use `ghcr.io` and `sam-d-beamer/wordle-gwc-api:<version>`. If it presents one field, enter the full image reference including `ghcr.io`.
- Enable external HTTP ingress on target port `8000` and keep **Insecure connections** off so the public endpoint uses HTTPS. Use `/health` for HTTP health probes. [Container Apps ingress settings](https://learn.microsoft.com/en-us/azure/container-apps/ingress-how-to)
- In the container's **Environment variables**, set `WORDLE_GWC_DB_SERVER` to `wordle-gwc.database.windows.net`. Save the container settings and create the revision. Confirm the revision is running and serving traffic. [Container App environment variables](https://learn.microsoft.com/en-us/azure/container-apps/environment-variables#add-environment-variables-on-existing-container-apps)
- For Google sign-in, also set `APP_ORIGIN=https://wordle-gwc.com`, `API_ORIGIN=https://api.wordle-gwc.com`, and `GOOGLE_CLIENT_ID`. Store the Google client secret as a Container App secret named `google-client-secret` and expose it as the `GOOGLE_CLIENT_SECRET` environment variable by secret reference. The Google OAuth client needs `https://api.wordle-gwc.com/auth/google/callback` as an authorized redirect URI.

## Set up Azure SQL access

Set up the app's database access once per managed identity and database. A release using the same app identity can reuse it.

The legacy `world-gwc.database.windows.net` server also has a database named `wordle-gwc`. Check that the target server is `wordle-gwc.database.windows.net` before running SQL or changing firewall settings.

1. Open **Container Apps → wordle-gwc-api → Identity → System assigned**. Turn the identity on, save, and copy its **Object (principal) ID**. [Container Apps managed identities](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)
2. Open **SQL servers → wordle-gwc → Networking → Public access**. The current deployment uses **Selected networks** with **Allow Azure services and resources to access this server** enabled. This firewall setting allows resources in other Azure subscriptions to reach the SQL endpoint. Entra authentication and database permissions still control sign-in and access. [Azure SQL network access controls](https://learn.microsoft.com/en-us/azure/azure-sql/database/network-access-controls-overview#allow-azure-services)
3. Open **Query editor** on the `wordle-gwc` database and sign in with the Microsoft Entra admin account. If prompted, allowlist your current public IP temporarily. If the app user is missing, run the following with the Container App's object ID in place of the placeholder. Remove the temporary admin IP rule when finished. [Azure SQL Query Editor](https://learn.microsoft.com/en-us/azure/azure-sql/database/query-editor) · [CREATE USER reference](https://learn.microsoft.com/en-us/sql/t-sql/statements/create-user-transact-sql?view=azuresqldb-current)

   ```sql
   CREATE USER [wordle-gwc-api]
   FROM EXTERNAL PROVIDER
   WITH OBJECT_ID = '<container-app-principal-id>';
   ```

The deployed API uses managed identity and needs no SQL password. The `/ready` endpoint runs `SELECT 1`, so the app needs permission to connect. Sign-in reads and writes the account tables, so also grant the app user table access in Query Editor:

```sql
ALTER ROLE db_datareader ADD MEMBER [wordle-gwc-api];
ALTER ROLE db_datawriter ADD MEMBER [wordle-gwc-api];
```

Grant narrower permissions as the schema grows. Apply [schema migrations](../README.md#apply-the-schema-to-azure-sql) separately.

## Run migrations from a workstation

`migrate.py` can apply migrations to Azure SQL as whoever is signed in to the Azure CLI. That identity needs a database user with `db_ddladmin`, `db_datareader` and `db_datawriter`, created by the Entra admin in Query Editor (`CREATE USER [name] FROM EXTERNAL PROVIDER WITH OBJECT_ID = '<object id>'`, then `ALTER ROLE ... ADD MEMBER`). Allow the workstation's public IP on the SQL server only for the session:

```powershell
$ip = (Invoke-RestMethod https://api.ipify.org)
az sql server firewall-rule create -g wordle-gwc -s wordle-gwc -n release-workstation --start-ip-address $ip --end-ip-address $ip
cd backend
$env:WORDLE_GWC_DB_SERVER = 'wordle-gwc.database.windows.net'
$env:WORDLE_GWC_DB_AUTH = 'ActiveDirectoryDefault'
uv run --locked python migrate.py
az sql server firewall-rule delete -g wordle-gwc -s wordle-gwc -n release-workstation
```

A migration that changes tables the running API uses must be released with the API version that expects it. Publish the image first, apply the migration, then immediately create the new Container App revision:

```powershell
az containerapp update -g wordle-gwc -n wordle-gwc-api --image ghcr.io/sam-d-beamer/wordle-gwc-api:<version>
```

Check `/health` and `/ready` on `https://api.wordle-gwc.com` afterwards, then merge the frontend change to `main`.

## Verify and troubleshoot

| Endpoint | Expected result |
| --- | --- |
| [`/health`](https://wordle-gwc-api.calmfield-966fb40e.eastasia.azurecontainerapps.io/health) | HTTP 200 and `{"status":"ok"}` when FastAPI is running |
| [`/ready`](https://wordle-gwc-api.calmfield-966fb40e.eastasia.azurecontainerapps.io/ready) | HTTP 200 and `{"status":"ready"}` after a successful SQL query |

If `/health` succeeds and `/ready` keeps returning 503 after Azure SQL has had time to resume, verify that the active revision has the correct `WORDLE_GWC_DB_SERVER` value, the app identity is enabled, and the SQL server allows the connection. For a SQL login failure, run this in Query Editor on the target database.

```sql
SELECT DB_NAME() AS database_name, name, type_desc,
       TRY_CONVERT(uniqueidentifier, sid) AS identity_id
FROM sys.database_principals
WHERE name = N'wordle-gwc-api';
```

If it returns zero rows when run as the Entra admin, create the database user as shown above and retry `/ready`. Changes to the database user take effect without deploying a new app revision.

## Cold starts and the database tier

The Container App keeps **one replica always on** (0.25 vCPU, 0.5 GiB, about US$4–6/month at idle rates), so there's normally no cold start. It used to scale to zero after five idle minutes. A new replica then landed on a fresh node, downloaded and unpacked the whole image, and the first request took about 27 seconds. Azure SQL is on the **Basic (5 DTU)** tier (about US$5/month, 2 GB max, locally redundant backups with 7 days of point-in-time restore). It's always on, so there's no database wake-up. A replica still restarts during a release or a platform update, so the frontend still wakes the API before steps that need it: **Sign in** polls `/ready` and shows "Waking up the server…" before redirecting to Google, and loading messages explain a slow first load after four seconds. The API image is built on `python:3.13-slim-bookworm` (about 300 MB instead of 1.6 GB) so a new replica pulls and starts faster.

To check or change the replica settings:

```powershell
az containerapp show -g wordle-gwc -n wordle-gwc-api --query "{min:properties.template.scale.minReplicas, max:properties.template.scale.maxReplicas, cpu:properties.template.containers[0].resources.cpu, memory:properties.template.containers[0].resources.memory}"
# Always on (current):
az containerapp update -g wordle-gwc -n wordle-gwc-api --min-replicas 1 --max-replicas 1 --cpu 0.25 --memory 0.5Gi
# Scale to zero again (no idle cost, about 27 s first request after five idle minutes):
az containerapp update -g wordle-gwc -n wordle-gwc-api --min-replicas 0
```

The API also reuses database connections through the driver's pool (see `backend/database.py`). Opening a new encrypted connection to Azure SQL with a managed-identity token takes about a quarter of a second, which used to be paid on every request.

The database moved from the free serverless offer to Basic because the free offer paused after an hour idle, and resuming took up to a minute. Its monthly allowance would also have paused the database until the next month once used up. To check the tier:

```powershell
az sql db show -g wordle-gwc -s wordle-gwc -n wordle-gwc --query "{sku:currentSku.name, maxSizeBytes:maxSizeBytes, status:status}"
```
