# Deploy Syllabrary to Azure

`azuredeploy.json` is an Azure Resource Manager template that sets up
Syllabrary on Azure Container Apps with Azure Database for PostgreSQL: no
server to run or patch. Use the **Deploy to Azure** button in
[docs/install/azure.md](../../docs/install/azure.md#the-one-click-way), or
from Cloud Shell:

```bash
az deployment group create --resource-group YOUR-GROUP \
  --template-file azuredeploy.json \
  --parameters adminEmail=you@example.edu adminPassword='a-long-password' timeZone=America/Chicago
```

The database starts with the `AllowAzureServices` firewall rule
(0.0.0.0), so the container app can reach it from any subscription: other
Azure customers' servers can also reach the port, and the generated
password is then the only lock. For a production site, move the database to
*private access* in a virtual network and delete that rule (see the
guide's security section).

What it creates, what it costs, and how updates work are in the guide. The
template is checked for consistency by `tests/test_azure_template.py`; it has
not yet been deployed on a real subscription (see the guide's testing
status). The default `syllabraryVersion` is moved to each new release in the
release pull request (the test fails until it is).
