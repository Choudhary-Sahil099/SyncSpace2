$ErrorActionPreference = "Stop"
function New-HexSecret {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return -join ($bytes | ForEach-Object { $_.ToString("x2") })
}
kubectl apply -f "$PSScriptRoot/namespace.yaml"
if ($LASTEXITCODE -ne 0) { throw "Namespace creation failed" }
$existing = kubectl -n syncspace get secret syncspace-secrets --ignore-not-found -o name
if ($LASTEXITCODE -ne 0) { throw "Could not check existing Secret" }
if ($existing) {
    Write-Host "Existing syncspace-secrets retained."
    exit 0
}
$pg = New-HexSecret
$jwt = New-HexSecret
$s3 = New-HexSecret
$database = "postgresql+asyncpg://syncspace:${pg}@postgres:5432/syncspace"
kubectl -n syncspace create secret generic syncspace-secrets `
    "--from-literal=POSTGRES_PASSWORD=$pg" `
    "--from-literal=DATABASE_URL=$database" `
    "--from-literal=JWT_SECRET=$jwt" `
    "--from-literal=S3_ACCESS_KEY=syncspaceadmin" `
    "--from-literal=S3_SECRET_KEY=$s3"
if ($LASTEXITCODE -ne 0) { throw "Secret creation failed" }
