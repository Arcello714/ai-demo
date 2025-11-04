# Webhook Integration Guide

This guide explains how to integrate the AI Receptionist with external tools and services using webhooks.

## Webhook Architecture

The AI Receptionist supports multiple webhook patterns:

1. **Incoming Webhooks**: Receive data from external systems
2. **Outgoing Webhooks**: Send data to external systems
3. **Bidirectional Webhooks**: Exchange data with external systems

## Incoming Webhooks

### Basic Call Handling

Send call data to the AI Receptionist:

```http
POST /webhook
Content-Type: application/json

{
  "name": "John Doe",
  "phone": "+1234567890",
  "audio_base64": "base64_encoded_audio_data",
  "metadata": {
    "department": "sales",
    "priority": "high",
    "custom_field": "value"
  }
}
```

Response:
```json
{
  "reply_text": "Thank you for calling. How can I help you today?",
  "reply_audio_base64": "base64_encoded_audio_response",
  "metadata": {
    "call_id": "uuid",
    "action_taken": "appointment_booked",
    "confidence_score": 0.95
  }
}
```

### Custom Webhook Endpoints

Create custom endpoints for specific integrations:

```python
@app.post("/webhook/{integration_type}")
async def custom_webhook(
    integration_type: str,
    request: WebhookRequest,
    background_tasks: BackgroundTasks
):
    # Process based on integration type
    if integration_type == "crm":
        # CRM-specific processing
        background_tasks.add_task(sync_to_crm, request)
    elif integration_type == "helpdesk":
        # Helpdesk-specific processing
        background_tasks.add_task(create_ticket, request)

    # Standard processing
    return await webhook(request)
```

## Outgoing Webhooks

### Configuration

Configure outgoing webhooks in your environment:

```bash
# Comma-separated list of webhook URLs
WEBHOOK_URLS=https://crm.example.com/webhook,https://analytics.example.com/webhook

# Webhook secret for authentication
WEBHOOK_SECRET=your_secret_here
```

### Webhook Payload

The AI Receptionist sends structured data to configured endpoints:

```json
{
  "event": "call_processed",
  "timestamp": "2025-01-04T15:30:00Z",
  "data": {
    "call_id": "uuid",
    "caller": {
      "name": "John Doe",
      "phone": "+1234567890"
    },
    "transcript": "I would like to schedule an appointment",
    "response": "I'd be happy to help you schedule an appointment",
    "action": "appointment_booked",
    "metadata": {
      "llm_provider": "openai",
      "processing_time": 2.5,
      "confidence": 0.92
    }
  },
  "signature": "sha256_signature"
}
```

### Webhook Events

Supported events:
- `call_received`: New call incoming
- `call_processed`: Call processing completed
- `appointment_booked`: Appointment scheduled
- `error_occurred`: Processing error
- `system_status`: Health check updates

## Integration Examples

### CRM Integration (Salesforce/Zoho)

```python
import requests
from typing import Dict, Any

def sync_to_crm(call_data: Dict[str, Any]):
    """Sync call data to CRM system"""
    crm_payload = {
        "lead": {
            "name": call_data["name"],
            "phone": call_data["phone"],
            "source": "AI Receptionist",
            "notes": f"Call transcript: {call_data.get('transcript', '')}",
            "status": "contacted"
        }
    }

    response = requests.post(
        "https://api.crm.com/leads",
        json=crm_payload,
        headers={"Authorization": f"Bearer {CRM_API_KEY}"}
    )

    if response.status_code == 201:
        print(f"Lead created in CRM: {response.json()['id']}")
```

### Helpdesk Integration (Zendesk/Jira)

```python
def create_support_ticket(call_data: Dict[str, Any]):
    """Create support ticket from call"""
    ticket_data = {
        "ticket": {
            "subject": f"Support Request from {call_data['name']}",
            "description": f"""
Phone: {call_data['phone']}
Transcript: {call_data.get('transcript', '')}
AI Response: {call_data.get('reply_text', '')}

Call logged at: {call_data.get('timestamp', '')}
            """,
            "priority": "normal",
            "requester": {
                "name": call_data["name"],
                "phone": call_data["phone"]
            }
        }
    }

    response = requests.post(
        "https://helpdesk.com/api/tickets",
        json=ticket_data,
        auth=(HELPDESK_USER, HELPDESK_PASS)
    )
```

### Analytics Integration

```python
def send_to_analytics(call_data: Dict[str, Any]):
    """Send call metrics to analytics platform"""
    analytics_event = {
        "event": "ai_call_processed",
        "properties": {
            "call_duration": call_data.get("duration", 0),
            "llm_provider": call_data.get("llm_provider", "unknown"),
            "response_time": call_data.get("processing_time", 0),
            "caller_satisfaction": call_data.get("satisfaction_score", 0),
            "action_taken": call_data.get("action", "unknown")
        },
        "user_id": call_data["phone"]
    }

    requests.post(
        "https://analytics.example.com/track",
        json=analytics_event,
        headers={"X-API-Key": ANALYTICS_KEY}
    )
```

### SMS Integration (Twilio/Vonage)

```python
def send_sms_followup(call_data: Dict[str, Any]):
    """Send SMS follow-up after call"""
    if call_data.get("action") == "appointment_booked":
        message = f"Hi {call_data['name']}, your appointment has been confirmed. Reply 'CANCEL' to cancel."

        sms_payload = {
            "to": call_data["phone"],
            "from": TWILIO_NUMBER,
            "body": message
        }

        requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_SID}/Messages.json",
            data=sms_payload,
            auth=(TWILIO_SID, TWILIO_TOKEN)
        )
```

## Security & Authentication

### API Key Authentication

```python
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

security = HTTPBearer()

@app.post("/webhook")
async def secure_webhook(
    request: WebhookRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    # Verify API key
    if credentials.credentials != WEBHOOK_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")

    return await process_webhook(request)
```

### Webhook Signature Verification

```python
import hmac
import hashlib

def verify_webhook_signature(payload: str, signature: str, secret: str) -> bool:
    """Verify webhook signature"""
    expected_signature = hmac.new(
        secret.encode(),
        payload.encode(),
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(signature, expected_signature)

@app.post("/webhook/callback")
async def webhook_callback(request: Request):
    payload = await request.body()
    signature = request.headers.get("X-Signature")

    if not verify_webhook_signature(payload.decode(), signature, WEBHOOK_SECRET):
        raise HTTPException(status_code=401, detail="Invalid signature")

    # Process webhook
    return {"status": "processed"}
```

## Error Handling & Retries

### Retry Logic

```python
import asyncio
from tenacity import retry, stop_after_attempt, wait_exponential

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))
async def send_webhook_with_retry(url: str, payload: Dict[str, Any]):
    """Send webhook with retry logic"""
    async with httpx.AsyncClient() as client:
        response = await client.post(url, json=payload, timeout=30)
        response.raise_for_status()
        return response.json()
```

### Dead Letter Queue

```python
failed_webhooks = []

async def handle_webhook_failure(url: str, payload: Dict[str, Any], error: Exception):
    """Handle failed webhook deliveries"""
    failed_webhooks.append({
        "url": url,
        "payload": payload,
        "error": str(error),
        "timestamp": datetime.now().isoformat(),
        "retry_count": 0
    })

    # Log to monitoring system
    print(f"Webhook delivery failed: {url} - {error}")
```

## Monitoring & Logging

### Webhook Metrics

```python
webhook_metrics = {
    "total_sent": 0,
    "successful": 0,
    "failed": 0,
    "average_response_time": 0
}

@app.middleware("http")
async def log_webhook_metrics(request: Request, call_next):
    if request.url.path.startswith("/webhook"):
        start_time = time.time()
        response = await call_next(request)
        duration = time.time() - start_time

        webhook_metrics["total_sent"] += 1
        if response.status_code == 200:
            webhook_metrics["successful"] += 1
        else:
            webhook_metrics["failed"] += 1

        # Update average response time
        webhook_metrics["average_response_time"] = (
            webhook_metrics["average_response_time"] + duration
        ) / 2

        return response
```

### Structured Logging

```python
import structlog

logger = structlog.get_logger()

async def log_webhook_event(event: str, data: Dict[str, Any]):
    """Log webhook events with structured data"""
    logger.info(
        "webhook_event",
        event=event,
        caller_name=data.get("name"),
        caller_phone=data.get("phone"),
        processing_time=data.get("processing_time"),
        action_taken=data.get("action")
    )
```

## Rate Limiting

### Global Rate Limiting

```python
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.middleware import SlowAPIMiddleware

limiter = Limiter(key_func=get_remote_address)

app.state.limiter = limiter
app.add_exception_handler(429, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

@app.post("/webhook")
@limiter.limit("10/minute")
async def rate_limited_webhook(request: WebhookRequest):
    return await process_webhook(request)
```

### Per-Integration Limiting

```python
integration_limits = {
    "crm": "100/minute",
    "helpdesk": "50/minute",
    "analytics": "500/minute"
}

def get_integration_limit(integration: str) -> str:
    return integration_limits.get(integration, "10/minute")
```

## Testing Webhooks

### Local Testing with ngrok

```bash
# Install ngrok
npm install -g ngrok

# Expose local server
ngrok http 8000

# Use the ngrok URL in external services
```

### Webhook Testing Tools

```python
# Test webhook delivery
import requests

def test_webhook_delivery():
    test_payload = {
        "name": "Test User",
        "phone": "+1234567890",
        "audio_base64": "dGVzdA=="  # base64 "test"
    }

    response = requests.post(
        "http://localhost:8000/webhook",
        json=test_payload
    )

    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
```

### Mock External Services

```python
from unittest.mock import patch, MagicMock

@patch('requests.post')
def test_crm_integration(mock_post):
    # Mock CRM API response
    mock_post.return_value.status_code = 201
    mock_post.return_value.json.return_value = {"id": "123"}

    # Test integration
    call_data = {"name": "John", "phone": "123"}
    sync_to_crm(call_data)

    mock_post.assert_called_once()
```

## Best Practices

1. **Idempotency**: Ensure webhooks can be safely retried
2. **Timeouts**: Set reasonable timeouts for external calls
3. **Circuit Breakers**: Implement circuit breaker pattern for unreliable services
4. **Data Validation**: Validate all incoming and outgoing data
5. **Monitoring**: Monitor webhook delivery success rates
6. **Documentation**: Document webhook schemas and expected behaviors
7. **Versioning**: Version webhook APIs for backward compatibility
8. **Security**: Use HTTPS and authenticate all webhook communications

## Troubleshooting

### Common Issues

1. **Timeout Errors**: Increase timeout values or optimize processing
2. **Authentication Failures**: Verify API keys and credentials
3. **Rate Limiting**: Implement exponential backoff
4. **Data Format Issues**: Validate JSON schemas
5. **Network Issues**: Check firewall and DNS settings

### Debug Headers

```python
# Add debug information to webhook requests
debug_headers = {
    "X-Webhook-ID": str(uuid.uuid4()),
    "X-Timestamp": datetime.now().isoformat(),
    "X-Source": "ai-receptionist"
}

async def send_debug_webhook(url: str, payload: Dict[str, Any]):
    async with httpx.AsyncClient() as client:
        response = await client.post(
            url,
            json=payload,
            headers=debug_headers,
            timeout=30
        )
        return response
```

This comprehensive webhook integration system allows the AI Receptionist to seamlessly connect with any external tool or service, making it a truly customizable and extensible inbound call assistant.
