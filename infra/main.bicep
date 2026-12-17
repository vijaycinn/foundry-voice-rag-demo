targetScope = 'resourceGroup'

@description('Primary Azure region for Container Apps, Container Registry, and AI Search.')
param location string = resourceGroup().location

@description('Azure region for the Microsoft Foundry (AIServices) resource. Must support Voice Live API (e.g., westus, eastus2, centralus, westus2).')
param foundryLocation string = 'westus'

@description('Short unique prefix for resource names (3-12 lowercase alphanumeric characters).')
@minLength(3)
@maxLength(12)
param prefix string = 'fvrag'

@description('Container image to run initially (overwritten during azd deploy or az acr build).')
param containerImage string = 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'

@description('Chat model deployment name and model version.')
param chatModelName string = 'gpt-5'
param chatModelVersion string = '2025-08-07'

@description('Embedding model deployment name and version.')
param embeddingModelName string = 'text-embedding-3-small'
param embeddingModelVersion string = '1'

@description('Voice Live API model identifier.')
param voiceLiveModel string = 'gpt-realtime-2.1-datazone'

@description('Default Azure HD Neural Voice name.')
param defaultVoiceName string = 'en-US-Ava:DragonHDLatestNeural'

var suffix = uniqueString(resourceGroup().id)
var acrName = toLower('${prefix}acr${take(suffix, 6)}')
var logName = '${prefix}-logs-${take(suffix, 6)}'
var caeName = '${prefix}-cae-${take(suffix, 6)}'
var caName = '${prefix}-app-${take(suffix, 6)}'
var searchName = toLower('${prefix}-srch-${take(suffix, 6)}')
var foundryName = toLower('${prefix}-foundry-${take(suffix, 6)}')
var projectName = '${prefix}-project'

// Built-in Azure RBAC role definition IDs
var roleCognitiveServicesUser = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'a97b65f3-24c7-4388-baec-2e87135dc908')
var roleCognitiveServicesOpenAIUser = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd')
var roleFoundryUser = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '53ca6127-db72-4b80-b1b0-d745d6d5456d')
var roleSearchIndexDataReader = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '1407120a-92aa-4202-b7e9-c0e197c71c8f')
var roleSearchServiceContributor = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7ca78c08-252a-4471-8644-bb5ff32d4ba0')
var roleAcrPull = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource foundry 'Microsoft.CognitiveServices/accounts@2025-04-01-preview' = {
  name: foundryName
  location: foundryLocation
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: foundryName
    allowProjectManagement: true
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource foundryProject 'Microsoft.CognitiveServices/accounts/projects@2025-04-01-preview' = {
  parent: foundry
  name: projectName
  location: foundryLocation
  identity: { type: 'SystemAssigned' }
  properties: {
    displayName: 'Foundry Voice & RAG Demo'
  }
}

resource chatDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: foundry
  name: chatModelName
  sku: {
    name: 'GlobalStandard'
    capacity: 100
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: chatModelName
      version: chatModelVersion
    }
  }
}

resource embeddingDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: foundry
  name: embeddingModelName
  dependsOn: [chatDeployment]
  sku: {
    name: 'Standard'
    capacity: 50
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: embeddingModelName
      version: embeddingModelVersion
    }
  }
}

resource search 'Microsoft.Search/searchServices@2024-06-01-preview' = {
  name: searchName
  location: location
  sku: { name: 'basic' }
  properties: {
    replicaCount: 1
    partitionCount: 1
    semanticSearch: 'free'
    authOptions: {
      aadOrApiKey: {
        aadAuthFailureMode: 'http401WithBearerChallenge'
      }
    }
  }
}

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: caeName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

resource containerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: caName
  location: location
  identity: { type: 'SystemAssigned' }
  tags: {
    'azd-service-name': 'web'
  }
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
      }
      registries: [
        {
          server: acr.properties.loginServer
          identity: 'system'
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: containerImage
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            { name: 'AZURE_FOUNDRY_ENDPOINT', value: 'https://${foundryName}.services.ai.azure.com' }
            { name: 'AZURE_FOUNDRY_PROJECT_NAME', value: projectName }
            { name: 'AZURE_FOUNDRY_AGENT_NAME', value: 'foundry-voice-rag-agent' }
            { name: 'AZURE_FOUNDRY_REGION', value: foundryLocation }
            { name: 'AZURE_VOICE_LIVE_API_VERSION', value: '2026-01-01-preview' }
            { name: 'AZURE_VOICE_NAME', value: defaultVoiceName }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 3
      }
    }
  }
}

resource searchConnection 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = {
  parent: foundryProject
  name: '${searchName}-conn'
  properties: {
    category: 'CognitiveSearch'
    target: 'https://${searchName}.search.windows.net/'
    authType: 'ProjectManagedIdentity'
    isSharedToAll: true
  }
}

resource rbacCogUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, containerApp.id, roleCognitiveServicesUser)
  scope: foundry
  properties: {
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleCognitiveServicesUser
  }
}

resource rbacFoundryUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, containerApp.id, roleFoundryUser)
  scope: foundry
  properties: {
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleFoundryUser
  }
}

resource rbacOpenAIUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, containerApp.id, roleCognitiveServicesOpenAIUser)
  scope: foundry
  properties: {
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleCognitiveServicesOpenAIUser
  }
}

// Foundry Project MI (not Container App) queries Azure AI Search directly
resource rbacProjectSearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, foundryProject.id, roleSearchIndexDataReader)
  scope: search
  properties: {
    principalId: foundryProject.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleSearchIndexDataReader
  }
}

resource rbacProjectSearchContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, foundryProject.id, roleSearchServiceContributor)
  scope: search
  properties: {
    principalId: foundryProject.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleSearchServiceContributor
  }
}

resource rbacAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, containerApp.id, roleAcrPull)
  scope: acr
  properties: {
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: roleAcrPull
  }
}

output AZURE_CONTAINER_REGISTRY_ENDPOINT string = acr.properties.loginServer
output AZURE_FOUNDRY_ENDPOINT string = 'https://${foundryName}.services.ai.azure.com'
output AZURE_OPENAI_ENDPOINT string = 'https://${foundryName}.openai.azure.com'
output AZURE_FOUNDRY_PROJECT_NAME string = projectName
output AZURE_SEARCH_ENDPOINT string = 'https://${searchName}.search.windows.net'
output AZURE_SEARCH_CONNECTION_ID string = searchConnection.id
output MCP_SERVER_URL string = 'https://${containerApp.properties.configuration.ingress.fqdn}/mcp'
output SERVICE_WEB_URI string = 'https://${containerApp.properties.configuration.ingress.fqdn}'
