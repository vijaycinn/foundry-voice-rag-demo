<#
.SYNOPSIS
    Deploys the Foundry Voice & RAG Assistant container app using existing Microsoft Foundry,
    Azure AI Search, Azure Container Registry, and Log Analytics resources.
#>
param(
    [Parameter(Mandatory = $true)] [string]$SubscriptionId,
    [Parameter(Mandatory = $true)] [string]$AppResourceGroup,
    [Parameter(Mandatory = $true)] [string]$SearchResourceGroup,
    [Parameter(Mandatory = $true)] [string]$FoundryAccountName,
    [Parameter(Mandatory = $true)] [string]$FoundryProjectName,
    [Parameter(Mandatory = $true)] [string]$SearchServiceName,
    [Parameter(Mandatory = $true)] [string]$AcrName,
    [Parameter(Mandatory = $true)] [string]$LogAnalyticsWorkspaceName,
    [string]$Location = "eastus2",
    [string]$FoundryRegion = "westus",
    [string]$ContainerAppEnvName = "cae-foundry-voice-demo",
    [string]$ContainerAppName = "ca-foundry-voice-demo",
    [string]$ImageTag = "foundry-voice-rag:latest",
    [string]$AgentName = "foundry-voice-rag-agent",
    [string]$SearchConnectionName = "",
    [string]$SearchIndex = "foundry-voice-rag-index"
)

$ErrorActionPreference = "Stop"

Write-Host "1/6 Building container image in ACR '$AcrName'..." -ForegroundColor Cyan
az acr build --subscription $SubscriptionId --registry $AcrName --image $ImageTag ./app

$acrLoginServer = az acr show --subscription $SubscriptionId -g $AppResourceGroup -n $AcrName --query loginServer -o tsv
$lawId = az monitor log-analytics workspace show --subscription $SubscriptionId -g $AppResourceGroup -n $LogAnalyticsWorkspaceName --query customerId -o tsv
$lawKey = az monitor log-analytics workspace get-shared-keys --subscription $SubscriptionId -g $AppResourceGroup -n $LogAnalyticsWorkspaceName --query primarySharedKey -o tsv

Write-Host "2/6 Ensuring Container Apps Environment '$ContainerAppEnvName'..." -ForegroundColor Cyan
$envExists = az containerapp env show --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppEnvName 2>$null
if (-not $envExists) {
    az containerapp env create --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppEnvName `
        --location $Location `
        --logs-workspace-id $lawId `
        --logs-workspace-key $lawKey
}

Write-Host "3/6 Creating or updating Container App '$ContainerAppName'..." -ForegroundColor Cyan
$appExists = az containerapp show --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName 2>$null
if (-not $appExists) {
    az containerapp create --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName `
        --environment $ContainerAppEnvName `
        --image "mcr.microsoft.com/azuredocs/containerapps-helloworld:latest" `
        --ingress external --target-port 8000 `
        --cpu 0.5 --memory 1.0Gi --min-replicas 1 --max-replicas 3 `
        --system-assigned
}

$principalId = az containerapp show --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName --query identity.principalId -o tsv

Write-Host "4/6 Assigning least-privilege Entra ID RBAC roles (Pattern 1)..." -ForegroundColor Cyan
$acrId = az acr show --subscription $SubscriptionId -g $AppResourceGroup -n $AcrName --query id -o tsv
$foundryId = az cognitiveservices account show --subscription $SubscriptionId -g $AppResourceGroup -n $FoundryAccountName --query id -o tsv
$searchId = az search service show --subscription $SubscriptionId -g $SearchResourceGroup -n $SearchServiceName --query id -o tsv
$projectMi = az rest --method GET --uri "https://management.azure.com/subscriptions/$SubscriptionId/resourceGroups/$AppResourceGroup/providers/Microsoft.CognitiveServices/accounts/$FoundryAccountName/projects/$FoundryProjectName?api-version=2025-04-01-preview" --query identity.principalId -o tsv

# Container App only needs AcrPull + Foundry invocation roles (zero direct AI Search access)
az role assignment create --subscription $SubscriptionId --assignee-object-id $principalId --assignee-principal-type ServicePrincipal --role "AcrPull" --scope $acrId | Out-Null
az role assignment create --subscription $SubscriptionId --assignee-object-id $principalId --assignee-principal-type ServicePrincipal --role "Cognitive Services User" --scope $foundryId | Out-Null
az role assignment create --subscription $SubscriptionId --assignee-object-id $principalId --assignee-principal-type ServicePrincipal --role "Cognitive Services OpenAI User" --scope $foundryId | Out-Null
az role assignment create --subscription $SubscriptionId --assignee-object-id $principalId --assignee-principal-type ServicePrincipal --role "53ca6127-db72-4b80-b1b0-d745d6d5456d" --scope $foundryId | Out-Null

# Foundry Project MI queries Azure AI Search directly
az role assignment create --subscription $SubscriptionId --assignee-object-id $projectMi --assignee-principal-type ServicePrincipal --role "Search Index Data Reader" --scope $searchId | Out-Null
az role assignment create --subscription $SubscriptionId --assignee-object-id $projectMi --assignee-principal-type ServicePrincipal --role "Search Service Contributor" --scope $searchId | Out-Null

az containerapp registry set --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName --server $acrLoginServer --identity system

Write-Host "5/6 Deploying Pattern 1 container image & configuration..." -ForegroundColor Cyan
az containerapp update --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName `
    --image "$acrLoginServer/$ImageTag" `
    --set-env-vars `
        "AZURE_FOUNDRY_ENDPOINT=https://$FoundryAccountName.services.ai.azure.com" `
        "AZURE_FOUNDRY_PROJECT_NAME=$FoundryProjectName" `
        "AZURE_FOUNDRY_AGENT_NAME=$AgentName" `
        "AZURE_FOUNDRY_REGION=$FoundryRegion" `
        "AZURE_VOICE_LIVE_API_VERSION=2026-01-01-preview" `
        "AZURE_VOICE_NAME=en-US-Ava:DragonHDLatestNeural"

$fqdn = az containerapp show --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName --query properties.configuration.ingress.fqdn -o tsv

if ($SearchConnectionName) {
    Write-Host "6/6 Syncing Foundry Agent '$AgentName' into '$FoundryProjectName'..." -ForegroundColor Cyan
    $env:AZURE_FOUNDRY_ENDPOINT = "https://$FoundryAccountName.services.ai.azure.com"
    $env:AZURE_FOUNDRY_PROJECT_NAME = $FoundryProjectName
    $env:AZURE_SEARCH_CONNECTION_ID = "/subscriptions/$SubscriptionId/resourceGroups/$AppResourceGroup/providers/Microsoft.CognitiveServices/accounts/$FoundryAccountName/projects/$FoundryProjectName/connections/$SearchConnectionName"
    $env:AZURE_SEARCH_INDEX = $SearchIndex
    $env:MCP_SERVER_URL = "https://$fqdn/mcp"
    python scripts/sync_foundry_agent.py
}

Write-Host "`nLive Demo URL: https://$fqdn" -ForegroundColor Green
