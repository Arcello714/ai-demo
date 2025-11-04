# Asterisk Integration Guide

This guide shows how to integrate the AI Receptionist with Asterisk PBX for handling inbound calls.

## Prerequisites

- Asterisk PBX installed and configured
- AI Receptionist backend running and accessible
- Audio recording capabilities in Asterisk

## Asterisk Configuration

### 1. Install Required Modules

Ensure your Asterisk installation has the necessary modules:

```bash
asterisk -rx "module show like curl"
asterisk -rx "module show like func_curl"
```

If not installed, add to `/etc/asterisk/modules.conf`:
```
load => func_curl.so
load => res_curl.so
```

### 2. Configure Dialplan

Add the following to your `/etc/asterisk/extensions.conf`:

```asterisk
[ai-receptionist]
exten => s,1,NoOp(AI Receptionist Call)
    same => n,Set(CALLER_NAME=${CALLERID(name)})
    same => n,Set(CALLER_PHONE=${CALLERID(num)})

    ; Record audio for 10 seconds or until silence
    same => n,Record(/tmp/ai_input.wav,10,60,ap)

    ; Convert to base64
    same => n,System(echo -n "data:audio/wav;base64," > /tmp/ai_request.json)
    same => n,System(base64 /tmp/ai_input.wav >> /tmp/ai_request.json)

    ; Create JSON payload
    same => n,Set(JSON_PAYLOAD={"name":"${CALLER_NAME}","phone":"${CALLER_PHONE}","audio_base64":"$(cat /tmp/ai_request.json)"})

    ; Send to AI Receptionist API
    same => n,Set(CURL_RESULT=${CURL(https://your-server:8000/webhook,${JSON_PAYLOAD})})

    ; Parse response (simplified - you might need more robust JSON parsing)
    same => n,Set(REPLY_AUDIO=${CURL_RESULT})

    ; Play the AI response
    same => n,Playback(/tmp/ai_response)

    ; Clean up
    same => n,System(rm -f /tmp/ai_input.wav /tmp/ai_request.json /tmp/ai_response.wav)

    same => n,Hangup()

; Main context that routes to AI receptionist
[inbound-calls]
exten => _X.,1,NoOp(Inbound call to ${EXTEN})
    same => n,Goto(ai-receptionist,s,1)
```

### 3. Alternative Using AGI Script

For more robust integration, create an AGI script at `/var/lib/asterisk/agi-bin/ai_receptionist.py`:

```python
#!/usr/bin/env python3
import sys
import base64
import json
import requests
import tempfile
import os

def main():
    # Read AGI environment
    env = {}
    for line in sys.stdin:
        line = line.strip()
        if line == '':
            break
        key, value = line.split(':', 1)
        env[key] = value.strip()

    caller_name = env.get('agi_calleridname', 'Unknown')
    caller_phone = env.get('agi_callerid', 'Unknown')

    # Record audio
    with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as temp_file:
        audio_file = temp_file.name

    # AGI command to record
    print(f'RECORD FILE {audio_file} wav # 10 60 a')
    sys.stdin.readline()

    # Read and encode audio
    with open(audio_file, 'rb') as f:
        audio_data = f.read()

    audio_base64 = base64.b64encode(audio_data).decode('utf-8')

    # Send to AI Receptionist
    payload = {
        'name': caller_name,
        'phone': caller_phone,
        'audio_base64': audio_base64
    }

    try:
        response = requests.post('http://localhost:8000/webhook', json=payload, timeout=30)
        result = response.json()

        # Save response audio
        response_audio = base64.b64decode(result['reply_audio_base64'])
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as temp_file:
            response_file = temp_file.name
            temp_file.write(response_audio)

        # Play response
        print(f'STREAM FILE {response_file} ""')
        sys.stdin.readline()

    except Exception as e:
        print(f'VERBOSE "AI Receptionist error: {e}"')
        print('HANGUP')

    finally:
        # Cleanup
        if os.path.exists(audio_file):
            os.unlink(audio_file)
        if 'response_file' in locals() and os.path.exists(response_file):
            os.unlink(response_file)

if __name__ == '__main__':
    main()
```

Make it executable:
```bash
chmod +x /var/lib/asterisk/agi-bin/ai_receptionist.py
```

Update dialplan to use AGI:
```asterisk
[ai-receptionist]
exten => s,1,NoOp(AI Receptionist Call)
    same => n,AGI(ai_receptionist.py)
    same => n,Hangup()
```

### 4. Configure SIP/IAX Trunks

Ensure your inbound calls are routed to the `inbound-calls` context in `sip.conf` or `iax.conf`:

```ini
[general]
context=inbound-calls
```

## Testing the Integration

1. **Test Audio Recording**:
   ```bash
   asterisk -rx "console dial s@inbound-calls"
   ```

2. **Check Asterisk Logs**:
   ```bash
   tail -f /var/log/asterisk/messages
   ```

3. **Monitor API Calls**:
   Check the AI Receptionist logs for incoming webhook requests.

## Troubleshooting

### Common Issues

1. **Audio Quality Issues**:
   - Ensure Asterisk is recording in the correct format (16kHz, mono)
   - Check audio codec compatibility

2. **Network Connectivity**:
   - Verify AI Receptionist server is accessible from Asterisk
   - Check firewall settings

3. **AGI Script Errors**:
   - Ensure Python dependencies are installed
   - Check file permissions on AGI scripts

4. **JSON Parsing Issues**:
   - Use a more robust JSON parsing method in dialplan
   - Consider using external scripts for complex JSON handling

### Debug Commands

```bash
# Enable AGI debugging
asterisk -rx "agi set debug on"

# Check channel variables
asterisk -rx "core show channels verbose"

# Test API connectivity from Asterisk server
curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -d '{"name":"Test","phone":"123","audio_base64":""}'
```

## Advanced Configuration

### Multiple Receptionists

Create different contexts for different departments:

```asterisk
[receptionist-sales]
exten => s,1,Set(DEPT=sales)
    same => n,Goto(ai-receptionist,s,1)

[receptionist-support]
exten => s,1,Set(DEPT=support)
    same => n,Goto(ai-receptionist,s,1)
```

### Call Queuing

Integrate with Asterisk queues:

```asterisk
[call-queue]
exten => s,1,Answer()
    same => n,Queue(support-queue)
    same => n,Goto(ai-receptionist,s,1)
```

### Voicemail Integration

Fallback to voicemail if AI fails:

```asterisk
[ai-receptionist]
exten => s,1,NoOp(AI Receptionist Call)
    same => n,AGI(ai_receptionist.py)
    same => n,GotoIf($["${AGI_STATUS}" = "SUCCESS"]?playback:voicemail)

    same => n(playback),Playback(ai_response)
    same => n,Hangup()

    same => n(voicemail),Voicemail(100@default,u)
    same => n,Hangup()
```

## Security Considerations

1. **API Authentication**: Implement API key authentication for webhook endpoints
2. **Network Security**: Use HTTPS for API communications
3. **Input Validation**: Validate all input data from Asterisk
4. **Rate Limiting**: Implement rate limiting to prevent abuse
5. **Audio Sanitization**: Ensure uploaded audio files are safe

## Performance Tuning

1. **Concurrent Calls**: Adjust Asterisk's concurrent call limits
2. **API Timeouts**: Set appropriate timeouts for API calls
3. **Caching**: Cache frequently used responses
4. **Load Balancing**: Use multiple AI Receptionist instances behind a load balancer

## Monitoring

Set up monitoring for:
- Call success rates
- API response times
- Audio quality metrics
- System resource usage

Use tools like:
- Asterisk's `queue_log`
- Custom monitoring scripts
- Integration with monitoring systems (Nagios, Zabbix, etc.)
