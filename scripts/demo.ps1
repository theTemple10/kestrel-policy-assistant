# Demo for Windows PowerShell 5.1+ / PowerShell 7. Start the service first:  python -m app
#   .\scripts\demo.ps1 [-BaseUrl http://localhost:8000]
param([string]$BaseUrl = "http://localhost:8000")

function Show-Step($title) { Write-Host ""; Write-Host "=== $title ===" -ForegroundColor Cyan }

function Invoke-Ask($question, $path = "/ask") {
    Write-Host "Q: '$question'" -ForegroundColor Yellow
    $body = @{ question = $question } | ConvertTo-Json -Compress
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
    try {
        $r = Invoke-RestMethod -Method Post -Uri "$BaseUrl$path" -ContentType "application/json; charset=utf-8" -Body $bytes -TimeoutSec 60
        Write-Host "HTTP 200" -ForegroundColor Green
        $r | ConvertTo-Json -Depth 6
    } catch {
        $status = $_.Exception.Response.StatusCode.value__
        Write-Host "HTTP $status" -ForegroundColor Red
        $_.ErrorDetails.Message
    }
}

Show-Step "1. Health check"
Invoke-RestMethod -Uri "$BaseUrl/health" -TimeoutSec 10 | ConvertTo-Json

Show-Step "2. Straightforward question"
Invoke-Ask "How much paternity leave do I get?"

Show-Step "3. Multi-document question with arithmetic (Q12)"
Invoke-Ask "The company paid NGN 300,000 for my certification. If I resign 8 months after finishing it, what do I owe, and what happens to my unused annual leave?"

Show-Step "4. Refusal: not covered by the policies (Q14)"
Invoke-Ask "Can I bring my dog to the office?"

Show-Step "5. Validation error: whitespace-only question -> 422"
Invoke-Ask "   "
