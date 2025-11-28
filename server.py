import io
import os
import time
from typing import Optional

from fastapi import FastAPI, Form
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from gtts import gTTS
from langdetect import detect, DetectorFactory

# ==== Constants & Config ====
DetectorFactory.seed = 0

app = FastAPI()

# ==== Core Logic ====

def detect_lang_for_tts(text: str) -> str:
    try:
        code = detect(text)
    except Exception:
        return "en"
    if code in ("ko", "en", "sv", "no", "it", "es"):
        return code
    if code in ("nb", "nn"):
        return "no"
    return "en"

def create_audio_bytes(text: str, tts_lang: str, tld: str = "com") -> bytes:
    """Generate TTS audio and return as bytes"""
    tts = gTTS(text=text, lang=tts_lang, tld=tld)
    fp = io.BytesIO()
    tts.write_to_fp(fp)
    fp.seek(0)
    return fp.read()

def create_silence_mp3(duration_ms: int) -> bytes:
    """Create a silent MP3 segment"""
    # Simple approach: create very short silence using gTTS with a space
    # For production, you might want to use actual silent MP3 files
    tts = gTTS(text=" ", lang="en")
    fp = io.BytesIO()
    tts.write_to_fp(fp)
    fp.seek(0)
    return fp.read()

def combine_audio_files(audio_list: list) -> bytes:
    """Combine multiple audio byte arrays into one"""
    # Simple concatenation - works for MP3 files
    combined = io.BytesIO()
    for audio_bytes in audio_list:
        combined.write(audio_bytes)
    combined.seek(0)
    return combined.read()

# ==== API Endpoints ====

@app.post("/generate")
async def generate_audio(
    text: str = Form(...), 
    tld: str = Form("com"),
    target_lang: str = Form("none")
):
    lines = text.splitlines()
    if not any(line.strip() for line in lines):
        return {"error": "No text provided"}

    # Translation Logic
    from deep_translator import GoogleTranslator
    
    translated_lines = []
    original_lines = []
    translation_pairs = []  # Store (original, translated) pairs
    
    if target_lang != "none":
        translator = GoogleTranslator(source='auto', target=target_lang)
        for line in lines:
            if not line.strip():
                continue
            original_lines.append(line.strip())
            try:
                trans_text = translator.translate(line)
                translated_lines.append(trans_text)
                translation_pairs.append({"original": line.strip(), "translated": trans_text})
            except Exception as e:
                print(f"Translation failed for '{line}': {e}")
                translated_lines.append(line)
                translation_pairs.append({"original": line.strip(), "translated": line.strip()})
    else:
        translated_lines = lines

    try:
        audio_parts = []
        
        if target_lang != "none" and original_lines:
            # Create audio with Korean first, then translation
            for idx, (korean, translated) in enumerate(zip(original_lines, translated_lines)):
                # Korean audio (once)
                try:
                    korean_audio = create_audio_bytes(korean, "ko", tld=tld)
                    audio_parts.append(korean_audio)
                except Exception as e:
                    print(f"Failed to create Korean audio for '{korean}': {e}")
                
                # Small delay between Korean and translation
                time.sleep(0.5)
                
                # Translated audio (3 times for practice)
                try:
                    trans_audio = create_audio_bytes(translated, target_lang, tld=tld)
                    audio_parts.append(trans_audio)
                    time.sleep(0.3)
                    audio_parts.append(trans_audio)
                    time.sleep(0.3)
                    audio_parts.append(trans_audio)
                except Exception as e:
                    print(f"Failed to create translated audio for '{translated}': {e}")
                
                # Pause between sentences
                if idx < len(original_lines) - 1:
                    time.sleep(0.8)
        else:
            # No translation - generate audio for each line
            for idx, line in enumerate(translated_lines):
                line_text = line.strip()
                if not line_text:
                    continue
                
                lang_code = target_lang if target_lang != "none" else detect_lang_for_tts(line_text)
                
                try:
                    audio = create_audio_bytes(line_text, lang_code, tld=tld)
                    
                    if lang_code == "ko":
                        audio_parts.append(audio)
                    else:
                        # Repeat 3 times for non-Korean
                        audio_parts.append(audio)
                        time.sleep(0.3)
                        audio_parts.append(audio)
                        time.sleep(0.3)
                        audio_parts.append(audio)
                except Exception as e:
                    print(f"Failed to create audio for '{line_text}': {e}")
                
                if idx < len(translated_lines) - 1:
                    time.sleep(0.8)
        
        # Combine all audio parts
        final_audio = combine_audio_files(audio_parts)
        
        # Return as streaming response with translation info in headers
        headers = {
            "Content-Disposition": "attachment; filename=generated.mp3",
            "X-Translation-Result": "\n".join([p["translated"] for p in translation_pairs]) if translation_pairs else ""
        }
        
        return StreamingResponse(
            io.BytesIO(final_audio), 
            media_type="audio/mpeg", 
            headers=headers
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"error": str(e)}

# Serve static files (Frontend)
app.mount("/", StaticFiles(directory="static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
