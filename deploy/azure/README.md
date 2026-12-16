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

What it creates, what it costs, and how updates work are in the guide. The
template is checked for consistency by `tests/test_azure_template.py`; it has
not yet been deployed on a real subscription (see the guide's testing
status). The default `syllabraryVersion` is moved to each new release in the
release pull request (the test fails until it is).
