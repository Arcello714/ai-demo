# AI Receptionist Backend

A comprehensive FastAPI-based backend service for a customizable AI voice receptionist that handles phone calls, transcribes audio, generates intelligent responses, manages appointments, and integrates with various tools. Features full Google Workspace integration and a web dashboard for easy configuration and testing.

## Features

- **Speech-to-Text**: Transcribes caller audio using Google Speech-to-Text (Hindi + English, Indian accent support)
- **AI Responses**: Generates polite, contextual replies using multiple LLM providers (OpenAI, Groq, OpenRouter, Gemini, Ollama)
- **Text-to-Speech**: Converts responses back to audio using Google Text-to-Speech (Hindi/English with Indian voices)
- **Google Sheets Integration**: Automatically logs all interactions to Google Sheets with full access
- **Google Calendar Integration**: Creates actual calendar events for appointments with full access
- **RAG Support**: Upload documents (PDF/TXT) for Retrieval-Augmented Generation using Supabase or local FAISS
- **Configurable System Prompt**: Customize receptionist behavior via web dashboard or environment variables
- **Webhook API**: REST API for receiving call data from telephony systems (Asterisk, etc.)
- **Web Dashboard**: Simple UI for testing, configuration, and monitoring
- **Asterisk Integration**: Easy integration examples for Asterisk PBX systems
- **Multi-tool Webhooks**: Support for linking with any external tools via webhooks
- **Test Endpoint**: Test TTS functionality without full webhook processing
- **Docker Support**: Easy containerized deployment

## Requirements

- Python 3.11+
- Google Cloud Project with enabled APIs (optional for local development):
  - Speech-to-Text API
  - Text-to-Speech API
- API keys for chosen LLM provider
- Optional: Supabase account for RAG storage

## Quick Start

1. **Clone and install dependencies:**
   ```bash
   git clone <repository-url>
   cd ai-receptionist-backend
   pip install -r requirements.txt
   ```

2. **Configure environment:**
   ```bash
   cp .env.example .env
   # Edit .env with your API keys
   ```

3. **Run the application:**
   ```bash
   # Development
   uvicorn main:app --reload --host 0.0.0.0 --port 8000

   # Production
   uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
   ```

## Configuration

### Environment Variables

| Variable | Description | Required | Default |
|----------|-------------|----------|---------|
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to Google service account JSON | No | - |
| `LLM_PROVIDER` | LLM provider: openai, groq, openrouter, gemini, ollama | No | openai |
| `LLM_MODEL` | Model name for chosen provider | No | gpt-3.5-turbo |
| `OPENAI_API_KEY` | OpenAI API key | If using OpenAI | - |
| `GROQ_API_KEY` | Groq API key | If using Groq | - |
| `OPENROUTER_API_KEY` | OpenRouter API key | If using OpenRouter | - |
| `GEMINI_API_KEY` | Google Gemini API key | If using Gemini | - |
| `OLLAMA_BASE_URL` | Ollama server URL | If using Ollama | http://localhost:11434 |
| `OLLAMA_MODEL` | Ollama model name | If using Ollama | llama2 |
| `SYSTEM_PROMPT` | Custom system prompt for receptionist | No | Default clinic prompt |
| `SUPABASE_URL` | Supabase project URL | No | - |
| `SUPABASE_KEY` | Supabase anon key | No | - |
| `LOGS_FILE` | Path to interaction logs JSON | No | logs.json |
| `CALENDAR_FILE` | Path to calendar simulation JSON | No | calendar.json |
| `RAG_DOCS_DIR` | Directory for uploaded RAG documents | No | rag_docs |

### System Prompt Example

```bash
SYSTEM_PROMPT=You are a professional AI receptionist for a medical clinic. You handle appointment bookings, cancellations, and inquiries politely and efficiently. Always be helpful, courteous, and ask for clarification when needed. Support both English and Hindi languages.
```

## API Endpoints

### Health Check
```http
GET /health
```

Response:
```json
{
  "status": "healthy",
  "services": {
    "speech_to_text": true,
    "text_to_speech": true,
    "llm": true,
    "rag": false
  }
}
```

### Webhook Endpoint
```http
POST /webhook
Content-Type: application/json

{
  "name": "John Doe",
  "phone": "+1234567890",
  "audio_base64": "base64_encoded_audio_data"
}
```

Response:
```json
{
  "reply_text": "Thank you for calling. I'd be happy to help you schedule an appointment.",
  "reply_audio_base64": "base64_encoded_audio_response"
}
```

### Test TTS Endpoint
```http
POST /test
Content-Type: application/json

{
  "text": "Hello, this is a test message."
}
```

Response:
```json
{
  "reply_text": "Hello, this is a test message.",
  "reply_audio_base64": "base64_encoded_audio_response"
}
```

### RAG Document Upload
```http
POST /rag/upload
Content-Type: multipart/form-data

files: [document.pdf, document.txt]
```

Response:
```json
{
  "message": "Successfully processed 2 documents",
  "documents_processed": 2
}
```

## Architecture

The application processes requests through the following pipeline:

1. **Audio Input**: Receives base64 encoded audio data
2. **Speech Recognition**: Google STT transcribes audio to text (Hindi/English)
3. **RAG Context**: Searches uploaded documents for relevant context
4. **AI Processing**: LLM generates contextual response using system prompt
5. **Text-to-Speech**: Google TTS converts response to audio (Hindi/English)
6. **Logging**: Interaction details logged to local JSON
7. **Calendar**: Appointment actions simulated in local JSON
8. **Response**: Returns both text and audio response

## Local Development vs Production

### Local Development
- Run without Google Cloud credentials (STT/TTS will be disabled)
- Use Ollama for local LLM inference
- All data stored in local JSON files
- Perfect for testing and development

### Production Setup
1. **Google Cloud Setup:**
   - Create Google Cloud Project
   - Enable Speech-to-Text and Text-to-Speech APIs
   - Create Service Account with appropriate permissions
   - Download service account JSON key

2. **LLM Provider Setup:**
   - Choose your preferred LLM provider
   - Obtain API keys
   - Configure in `.env`

3. **Optional Integrations:**
   - Set up Supabase for RAG storage
   - Configure Google Sheets/Calendar for production logging

## Docker Deployment

```bash
# Build the image
docker build -t ai-receptionist .

# Run the container
docker run -p 8000:8000 --env-file .env ai-receptionist
```

## Integration Examples

### With Asterisk PBX
See [Asterisk Integration Guide](asterisk_integration.md) for detailed setup instructions including dialplan configuration, AGI scripts, and troubleshooting.

### With External Tools via Webhooks
See [Webhook Integration Guide](webhook_integration.md) for comprehensive webhook setup including CRM, helpdesk, analytics, and SMS integrations.

### With Zoiper/Jambonz
Configure your telephony system to send POST requests to `/webhook` with call data.

### With n8n/WhatsApp
Use n8n workflows to handle WhatsApp messages and forward to the receptionist API.

## File Structure

```
ai-receptionist-backend/
├── main.py                 # Main FastAPI application
├── requirements.txt        # Python dependencies
├── .env.example           # Environment configuration template
├── Dockerfile             # Docker configuration
├── README.md              # This file
├── logs.json              # Interaction logs (auto-generated)
├── calendar.json          # Calendar simulation (auto-generated)
└── rag_docs/              # Uploaded RAG documents (auto-generated)
```

## Troubleshooting

### Common Issues

1. **Google API Errors**: Check service account permissions and API enablement
2. **Audio Format Issues**: Ensure audio is LINEAR16, 16kHz, base64 encoded
3. **LLM API Errors**: Verify API keys and rate limits
4. **RAG Upload Errors**: Check file formats (PDF/TXT only) and permissions

### Logs
- Application logs are printed to console
- Interaction logs are stored in `logs.json`
- Calendar actions are stored in `calendar.json`

## Future Integrations

- **Google Sheets**: Replace local JSON logging with Google Sheets
- **Google Calendar**: Replace local simulation with actual calendar events
- **Supabase RAG**: Enhanced vector search and document management
- **Additional LLMs**: Support for more LLM providers
- **Multi-language**: Extended language support beyond Hindi/English

## License

MIT License

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## Support

For issues and questions, please create an issue in the repository or contact the maintainers.
