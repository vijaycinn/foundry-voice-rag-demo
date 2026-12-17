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
    [string]$ImageTag = "foundry-voice-rag:v1",
    [string]$ChatDeployment = "gpt-5",
    [string]$EmbeddingDeployment = "text-embedding-3-small",
    [string]$VoiceLiveModel = "gpt-realtime-2.1-datazone",
    [string]$SearchIndex = "foundry-voice-rag-index"
)

$ErrorActionPreference = "Stop"

Write-Host "1/5 Building container image in ACR '$AcrName'..." -ForegroundColor Cyan
az acr build --subscription $SubscriptionId --registry $AcrName --image $ImageTag ./app

$acrLoginServer = az acr show --subscription $SubscriptionId -g $AppResourceGroup -n $AcrName --query loginServer -o tsv
$lawId = az monitor log-analytics workspace show --subscription $SubscriptionId -g $AppResourceGroup -n $LogAnalyticsWorkspaceName --query customerId -o tsv
$lawKey = az monitor log-analytics workspace get-shared-keys --subscription $SubscriptionId -g $AppResourceGroup -n $LogAnalyticsWorkspaceName --query primarySharedKey -o tsv

Write-Host "2/5 Ensuring Container Apps Environment '$ContainerAppEnvName'..." -ForegroundColor Cyan
$envExists = az containerapp env show --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppEnvName 2>$null
if (-not $envExists) {
    az containerapp env create --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppEnvName `
        --location $Location `
        --logs-workspace-id $lawId `
        --logs-workspace-key $lawKey
}

Write-Host "3/5 Creating or updating Container App '$ContainerAppName'..." -ForegroundColor Cyan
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

Write-Host "4/5 Assigning least-privilege Entra ID RBAC roles..." -ForegroundColor Cyan
$acrId = az acr show --subscription $SubscriptionId -g $AppResourceGroup -n $AcrName --query id -o tsv
$foundryId = az cognitiveservices account show --subscription $SubscriptionId -g $AppResourceGroup -n $FoundryAccountName --query id -o tsv
$searchId = az search service show --subscription $SubscriptionId -g $SearchResourceGroup -n $SearchServiceName --query id -o tsv

az role assignment create --subscription $SubscriptionId --assignee-object-id $principalId --assignee-principal-type ServicePrincipal --role "AcrPull" --scope $acrId | Out-Null
az role assignment create --subscription $SubscriptionId --assignee-object-id $principalId --assignee-principal-type ServicePrincipal --role "Cognitive Services User" --scope $foundryId | Out-Null
az role assignment create --subscription $SubscriptionId --assignee-object-id $principalId --assignee-principal-type ServicePrincipal --role "Cognitive Services OpenAI User" --scope $foundryId | Out-Null
az role assignment create --subscription $SubscriptionId --assignee-object-id $principalId --assignee-principal-type ServicePrincipal --role "Search Index Data Reader" --scope $searchId | Out-Null

az containerapp registry set --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName --server $acrLoginServer --identity system

Write-Host "5/5 Deploying image & environment configuration..." -ForegroundColor Cyan
az containerapp update --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName `
    --image "$acrLoginServer/$ImageTag" `
    --set-env-vars `
        "AZURE_FOUNDRY_ENDPOINT=https://$FoundryAccountName.services.ai.azure.com" `
        "AZURE_OPENAI_ENDPOINT=https://$FoundryAccountName.openai.azure.com" `
        "AZURE_FOUNDRY_PROJECT_NAME=$FoundryProjectName" `
        "AZURE_FOUNDRY_REGION=$FoundryRegion" `
        "AZURE_CHAT_DEPLOYMENT=$ChatDeployment" `
        "AZURE_EMBEDDING_DEPLOYMENT=$EmbeddingDeployment" `
        "AZURE_VOICE_LIVE_MODEL=$VoiceLiveModel" `
        "AZURE_SEARCH_ENDPOINT=https://$SearchServiceName.search.windows.net" `
        "AZURE_SEARCH_INDEX=$SearchIndex"

$fqdn = az containerapp show --subscription $SubscriptionId -g $AppResourceGroup -n $ContainerAppName --query properties.configuration.ingress.fqdn -o tsv
Write-Host "`nLive Demo URL: https://$fqdn" -ForegroundColor Green
