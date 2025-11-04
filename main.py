import os
import base64
import json
import asyncio
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from pathlib import Path
import uuid

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv

# Google Cloud imports
from google.cloud import speech, texttospeech
from googleapiclient.discovery import build
from google.oauth2 import service_account
from googleapiclient.errors import HttpError

# LLM imports
from openai import AsyncOpenAI
import httpx
import google.generativeai as genai
import ollama

# RAG imports
from supabase import create_client, Client
import faiss
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.embeddings import HuggingFaceEmbeddings
from langchain.vectorstores import FAISS
from langchain.document_loaders import PyPDFLoader, TextLoader
from sentence_transformers import SentenceTransformer
import numpy as np

# Load environment variables
load_dotenv()

app = FastAPI(title="AI Receptionist Backend", version="1.0.0")

# Pydantic models
class WebhookRequest(BaseModel):
    name: str
    phone: str
    audio_base64: str

class WebhookResponse(BaseModel):
    reply_text: str
    reply_audio_base64: str

class TestRequest(BaseModel):
    text: str

class RAGUploadResponse(BaseModel):
    message: str
    documents_processed: int

class ConfigRequest(BaseModel):
    system_prompt: str
    llm_provider: str

class ConfigResponse(BaseModel):
    system_prompt: str
    llm_provider: str

# Global variables
speech_client = None
tts_client = None
sheets_client = None
calendar_client = None
llm_config = None
supabase_client = None
embeddings_model = None
vector_store = None
logs_file = os.getenv("LOGS_FILE", "logs.json")
calendar_file = os.getenv("CALENDAR_FILE", "calendar.json")
rag_docs_dir = os.getenv("RAG_DOCS_DIR", "rag_docs")

def init_google_clients():
    """Initialize Google Cloud clients"""
    global speech_client, tts_client

    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if creds_path and os.path.exists(creds_path):
        credentials = service_account.Credentials.from_service_account_file(creds_path)
        speech_client = speech.SpeechClient(credentials=credentials)
        tts_client = texttospeech.TextToSpeechClient(credentials=credentials)
    else:
        print("Warning: Google credentials not found, STT/TTS will not work")

def init_llm_client():
    """Initialize LLM client based on provider"""
    global llm_config

    provider = os.getenv("LLM_PROVIDER", "openai").lower()
    model = os.getenv("LLM_MODEL", "gpt-3.5-turbo")

    llm_config = {"provider": provider, "model": model}

    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY not set for OpenAI provider")
        llm_config["client"] = AsyncOpenAI(api_key=api_key)
    elif provider == "groq":
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY not set for Groq provider")
        llm_config["api_key"] = api_key
    elif provider == "openrouter":
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY not set for OpenRouter provider")
        llm_config["api_key"] = api_key
    elif provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY not set for Gemini provider")
        genai.configure(api_key=api_key)
        llm_config["client"] = genai.GenerativeModel(model)
    elif provider == "ollama":
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        llm_config["base_url"] = base_url
        llm_config["model"] = os.getenv("OLLAMA_MODEL", "llama2")
    else:
        raise ValueError(f"Unsupported LLM provider: {provider}")

def init_google_sheets():
    """Initialize Google Sheets client"""
    global sheets_client

    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    spreadsheet_id = os.getenv("GOOGLE_SHEETS_SPREADSHEET_ID")

    if creds_path and os.path.exists(creds_path) and spreadsheet_id:
        try:
            credentials = service_account.Credentials.from_service_account_file(creds_path)
            scoped_credentials = credentials.with_scopes(['https://www.googleapis.com/auth/spreadsheets'])
            sheets_client = build('sheets', 'v4', credentials=scoped_credentials)
            print("Google Sheets client initialized")
        except Exception as e:
            print(f"Failed to initialize Google Sheets: {e}")
    else:
        print("Google Sheets credentials or spreadsheet ID not configured")

def init_google_calendar():
    """Initialize Google Calendar client"""
    global calendar_client

    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    calendar_id = os.getenv("GOOGLE_CALENDAR_ID", "primary")

    if creds_path and os.path.exists(creds_path):
        try:
            credentials = service_account.Credentials.from_service_account_file(creds_path)
            scoped_credentials = credentials.with_scopes(['https://www.googleapis.com/auth/calendar'])
            calendar_client = build('calendar', 'v3', credentials=scoped_credentials)
            print("Google Calendar client initialized")
        except Exception as e:
            print(f"Failed to initialize Google Calendar: {e}")
    else:
        print("Google Calendar credentials not configured")

def init_rag():
    """Initialize RAG system with Supabase or FAISS fallback"""
    global supabase_client, embeddings_model, vector_store

    # Try Supabase first
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_KEY")

    if supabase_url and supabase_key:
        supabase_client = create_client(supabase_url, supabase_key)
        print("Using Supabase for RAG")
    else:
        # Fallback to local FAISS
        embeddings_model = SentenceTransformer('all-MiniLM-L6-v2')
        vector_store = None  # Will be initialized when documents are uploaded
        print("Using local FAISS for RAG")

    # Create RAG docs directory
    Path(rag_docs_dir).mkdir(exist_ok=True)

@app.on_event("startup")
async def startup_event():
    """Initialize clients on startup"""
    try:
        init_google_clients()
        init_google_sheets()
        init_google_calendar()
        init_llm_client()
        init_rag()
        print("All services initialized successfully")
    except Exception as e:
        print(f"Failed to initialize services: {e}")
        # Don't raise exception, allow partial functionality

async def transcribe_audio(audio_data: bytes) -> str:
    """Transcribe audio using Google Speech-to-Text with Hindi/English support"""
    if not speech_client:
        raise HTTPException(status_code=500, detail="Speech-to-Text client not initialized")

    audio = speech.RecognitionAudio(content=audio_data)
    config = speech.RecognitionConfig(
        encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
        sample_rate_hertz=16000,
        language_code="en-IN",  # Indian English
        alternative_language_codes=["hi-IN"],  # Hindi support
    )

    response = await asyncio.get_event_loop().run_in_executor(
        None, speech_client.recognize, config, audio
    )

    if not response.results:
        return ""

    return response.results[0].alternatives[0].transcript

async def generate_reply(transcript: str, caller_name: str) -> str:
    """Generate polite reply using configured LLM with system prompt"""
    system_prompt = os.getenv("SYSTEM_PROMPT", """You are a professional AI receptionist for a medical clinic. You handle appointment bookings, cancellations, and inquiries politely and efficiently. Always be helpful, courteous, and ask for clarification when needed. Support both English and Hindi languages.""")

    user_prompt = f"Caller name: {caller_name}\nTranscript: {transcript}\n\nPlease provide a polite response as the receptionist."

    provider = llm_config["provider"]

    try:
        if provider == "openai":
            response = await llm_config["client"].chat.completions.create(
                model=llm_config["model"],
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=150,
                temperature=0.7
            )
            return response.choices[0].message.content.strip()

        elif provider == "groq":
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {llm_config['api_key']}"},
                    json={
                        "model": llm_config["model"],
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt}
                        ],
                        "max_tokens": 150,
                        "temperature": 0.7
                    }
                )
                result = response.json()
                return result["choices"][0]["message"]["content"].strip()

        elif provider == "openrouter":
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {llm_config['api_key']}"},
                    json={
                        "model": llm_config["model"],
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt}
                        ],
                        "max_tokens": 150,
                        "temperature": 0.7
                    }
                )
                result = response.json()
                return result["choices"][0]["message"]["content"].strip()

        elif provider == "gemini":
            response = llm_config["client"].generate_content(
                f"{system_prompt}\n\n{user_prompt}",
                generation_config=genai.types.GenerationConfig(
                    max_output_tokens=150,
                    temperature=0.7
                )
            )
            return response.text.strip()

        elif provider == "ollama":
            response = ollama.chat(
                model=llm_config["model"],
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                options={"num_predict": 150, "temperature": 0.7}
            )
            return response["message"]["content"].strip()

        else:
            raise ValueError(f"Unsupported LLM provider: {provider}")

    except Exception as e:
        print(f"LLM generation failed: {e}")
        return "I'm sorry, I'm having trouble processing your request. Please try again."

async def text_to_speech(text: str) -> str:
    """Convert text to speech using Google Text-to-Speech with Hindi/English support"""
    if not tts_client:
        raise HTTPException(status_code=500, detail="Text-to-Speech client not initialized")

    # Detect language (simple heuristic)
    if any(char in text for char in "अआइईउऊएऐओऔकखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह"):
        language_code = "hi-IN"
        voice_name = "hi-IN-Neural2-D"  # Indian Hindi voice
    else:
        language_code = "en-IN"
        voice_name = "en-IN-Neural2-D"  # Indian English voice

    synthesis_input = texttospeech.SynthesisInput(text=text)
    voice = texttospeech.VoiceSelectionParams(
        language_code=language_code,
        name=voice_name,
        ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL,
    )
    audio_config = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.LINEAR16,
        speaking_rate=0.9,  # Slightly slower for clarity
    )

    response = await asyncio.get_event_loop().run_in_executor(
        None, tts_client.synthesize_speech,
        synthesis_input, voice, audio_config
    )

    return base64.b64encode(response.audio_content).decode('utf-8')

def log_interaction_to_sheets(name: str, phone: str, transcript: str, reply: str):
    """Log interaction to Google Sheets"""
    if not sheets_client:
        return False

    try:
        spreadsheet_id = os.getenv("GOOGLE_SHEETS_SPREADSHEET_ID")
        sheet_name = os.getenv("GOOGLE_SHEETS_SHEET_NAME", "Calls")

        # Prepare the data to append
        values = [[
            datetime.now().isoformat(),
            name,
            phone,
            transcript[:500],  # Limit transcript length
            reply[:500],  # Limit reply length
            "processed"
        ]]

        # Check if sheet exists and create header if needed
        try:
            result = sheets_client.spreadsheets().values().get(
                spreadsheetId=spreadsheet_id,
                range=f"{sheet_name}!A1"
            ).execute()
        except HttpError:
            # Create header row
            header = [["Timestamp", "Name", "Phone", "Transcript", "Reply", "Action"]]
            sheets_client.spreadsheets().values().update(
                spreadsheetId=spreadsheet_id,
                range=f"{sheet_name}!A1",
                valueInputOption="RAW",
                body={"values": header}
            ).execute()

        # Append the data
        sheets_client.spreadsheets().values().append(
            spreadsheetId=spreadsheet_id,
            range=f"{sheet_name}!A:A",
            valueInputOption="RAW",
            body={"values": values}
        ).execute()

        print(f"Interaction logged to Google Sheets for {name}")
        return True

    except Exception as e:
        print(f"Failed to log to Google Sheets: {e}")
        return False

def log_interaction(name: str, phone: str, transcript: str, reply: str):
    """Log interaction to Google Sheets or fallback to local JSON file"""
    # Try Google Sheets first
    if log_interaction_to_sheets(name, phone, transcript, reply):
        return

    # Fallback to local JSON
    try:
        # Load existing logs
        if os.path.exists(logs_file):
            with open(logs_file, 'r', encoding='utf-8') as f:
                logs = json.load(f)
        else:
            logs = []

        # Add new log entry
        log_entry = {
            "id": str(uuid.uuid4()),
            "timestamp": datetime.now().isoformat(),
            "name": name,
            "phone": phone,
            "transcript": transcript,
            "reply": reply,
            "action": "processed"
        }

        logs.append(log_entry)

        # Save logs
        with open(logs_file, 'w', encoding='utf-8') as f:
            json.dump(logs, f, indent=2, ensure_ascii=False)

        print(f"Interaction logged to local file for {name}")

    except Exception as e:
        print(f"Failed to log interaction: {e}")

def create_calendar_event(caller_name: str, phone: str, description: str, event_time: datetime = None):
    """Create event in Google Calendar"""
    if not calendar_client:
        return False

    try:
        calendar_id = os.getenv("GOOGLE_CALENDAR_ID", "primary")

        if event_time is None:
            event_time = datetime.now() + timedelta(days=1)  # Default to tomorrow

        event = {
            'summary': f'Appointment: {caller_name}',
            'description': f'Phone: {phone}\n{description}',
            'start': {
                'dateTime': event_time.isoformat(),
                'timeZone': 'Asia/Kolkata',
            },
            'end': {
                'dateTime': (event_time + timedelta(hours=1)).isoformat(),
                'timeZone': 'Asia/Kolkata',
            },
        }

        created_event = calendar_client.events().insert(calendarId=calendar_id, body=event).execute()
        print(f"Calendar event created for {caller_name}: {created_event.get('htmlLink')}")
        return True

    except Exception as e:
        print(f"Failed to create calendar event: {e}")
        return False

def handle_calendar_action(reply_text: str, caller_name: str, phone: str):
    """Handle calendar actions using Google Calendar or fallback to local JSON"""
    # Simple keyword detection for calendar actions
    reply_lower = reply_text.lower()
    action_type = None

    if "book" in reply_lower or "schedule" in reply_lower or "appointment" in reply_lower:
        action_type = "book"
    elif "cancel" in reply_lower:
        action_type = "cancel"
    elif "reschedule" in reply_lower:
        action_type = "reschedule"

    if action_type == "book":
        # Try Google Calendar first
        if create_calendar_event(caller_name, phone, reply_text):
            return

    # Fallback to local JSON for all actions
    try:
        # Load existing calendar
        if os.path.exists(calendar_file):
            with open(calendar_file, 'r', encoding='utf-8') as f:
                calendar = json.load(f)
        else:
            calendar = []

        # Create calendar entry
        event = {
            "id": str(uuid.uuid4()),
            "timestamp": datetime.now().isoformat(),
            "action": action_type or "processed",
            "caller_name": caller_name,
            "caller_phone": phone,
            "description": reply_text,
            "event_time": (datetime.now() + timedelta(days=1)).isoformat(),
            "status": "simulated"
        }

        calendar.append(event)

        # Save calendar
        with open(calendar_file, 'w', encoding='utf-8') as f:
            json.dump(calendar, f, indent=2, ensure_ascii=False)

        print(f"Calendar action '{action_type or 'processed'}' logged locally for {caller_name}")

    except Exception as e:
        print(f"Failed to handle calendar action: {e}")

async def search_rag_context(query: str, top_k: int = 3) -> str:
    """Search RAG context for relevant information"""
    try:
        if supabase_client:
            # Use Supabase for vector search
            response = supabase_client.rpc('similarity_search', {
                'query': query,
                'top_k': top_k
            }).execute()
            results = response.data
            return "\n".join([r['content'] for r in results]) if results else ""

        elif vector_store:
            # Use local FAISS
            docs = vector_store.similarity_search(query, k=top_k)
            return "\n".join([doc.page_content for doc in docs])

        return ""

    except Exception as e:
        print(f"RAG search failed: {e}")
        return ""

@app.post("/webhook", response_model=WebhookResponse)
async def webhook(request: WebhookRequest):
    """Main webhook endpoint for handling receptionist calls"""
    try:
        # Decode audio data
        audio_data = base64.b64decode(request.audio_base64)

        # Transcribe audio
        transcript = await transcribe_audio(audio_data)

        # Search RAG context if available
        rag_context = await search_rag_context(transcript)
        if rag_context:
            transcript = f"Context: {rag_context}\n\nUser: {transcript}"

        # Generate reply
        reply_text = await generate_reply(transcript, request.name)

        # Convert reply to speech
        reply_audio_base64 = await text_to_speech(reply_text)

        # Log interaction
        log_interaction(request.name, request.phone, transcript, reply_text)

        # Handle calendar actions
        handle_calendar_action(reply_text, request.name, request.phone)

        return WebhookResponse(reply_text=reply_text, reply_audio_base64=reply_audio_base64)

    except Exception as e:
        print(f"Webhook error: {e}")
        raise HTTPException(status_code=500, detail=f"Error processing request: {str(e)}")

@app.post("/test", response_model=WebhookResponse)
async def test_tts(request: TestRequest):
    """Test endpoint for text-to-speech functionality"""
    try:
        # Convert text to speech
        audio_base64 = await text_to_speech(request.text)

        return WebhookResponse(reply_text=request.text, reply_audio_base64=audio_base64)

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing test request: {str(e)}")

@app.post("/rag/upload", response_model=RAGUploadResponse)
async def upload_rag_documents(files: List[UploadFile] = File(...)):
    """Upload documents for RAG system"""
    try:
        documents_processed = 0
        all_texts = []

        for file in files:
            file_path = Path(rag_docs_dir) / file.filename

            # Save uploaded file
            with open(file_path, "wb") as f:
                content = await file.read()
                f.write(content)

            # Process document
            if file.filename.lower().endswith('.pdf'):
                loader = PyPDFLoader(str(file_path))
                documents = loader.load()
            elif file.filename.lower().endswith('.txt'):
                loader = TextLoader(str(file_path))
                documents = loader.load()
            else:
                continue

            # Split text
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=200
            )
            texts = text_splitter.split_documents(documents)
            all_texts.extend(texts)
            documents_processed += 1

        if supabase_client and all_texts:
            # Store in Supabase
            for text in all_texts:
                embedding = embeddings_model.encode(text.page_content).tolist()
                supabase_client.table('documents').insert({
                    'content': text.page_content,
                    'embedding': embedding,
                    'metadata': text.metadata
                }).execute()

        elif embeddings_model and all_texts:
            # Store in local FAISS
            global vector_store
            if vector_store is None:
                embeddings = [embeddings_model.encode(text.page_content) for text in all_texts]
                embeddings = np.array(embeddings)
                dimension = embeddings.shape[1]
                index = faiss.IndexFlatIP(dimension)
                index.add(embeddings)
                vector_store = FAISS.from_documents(all_texts, HuggingFaceEmbeddings())

        return RAGUploadResponse(
            message=f"Successfully processed {documents_processed} documents",
            documents_processed=documents_processed
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error uploading documents: {str(e)}")

@app.get("/config", response_model=ConfigResponse)
async def get_config():
    """Get current configuration"""
    system_prompt = os.getenv("SYSTEM_PROMPT", "")
    llm_provider = llm_config["provider"] if llm_config else "openai"
    return ConfigResponse(system_prompt=system_prompt, llm_provider=llm_provider)

@app.post("/config")
async def update_config(request: ConfigRequest):
    """Update system configuration"""
    try:
        # Update environment variables (in a real app, you'd save to a config file)
        os.environ["SYSTEM_PROMPT"] = request.system_prompt
        os.environ["LLM_PROVIDER"] = request.llm_provider

        # Reinitialize LLM client with new provider
        global llm_config
        init_llm_client()

        return {"message": "Configuration updated successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to update configuration: {str(e)}")

@app.get("/logs/recent")
async def get_recent_logs(limit: int = 10):
    """Get recent call logs"""
    try:
        if os.path.exists(logs_file):
            with open(logs_file, 'r', encoding='utf-8') as f:
                logs = json.load(f)
            # Sort by timestamp and get most recent
            logs.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
            return logs[:limit]
        return []
    except Exception as e:
        print(f"Failed to read logs: {e}")
        return []

@app.get("/")
async def serve_dashboard():
    """Serve the dashboard HTML"""
    return FileResponse("static/index.html", media_type="text/html")

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "services": {
            "speech_to_text": speech_client is not None,
            "text_to_speech": tts_client is not None,
            "sheets": sheets_client is not None,
            "calendar": calendar_client is not None,
            "llm": llm_config is not None,
            "rag": supabase_client is not None or vector_store is not None
        }
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
