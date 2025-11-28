import io
import os
import shutil
from typing import Optional

from fastapi import FastAPI, Form
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from gtts import gTTS
from langdetect import detect, DetectorFactory
from pydub import AudioSegment
import imageio_ffmpeg

# ==== ffmpeg setup (same as tts.py) ====
ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
ffmpeg_dir = os.path.dirname(ffmpeg_exe)
os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")
AudioSegment.converter = ffmpeg_exe
ffprobe_exe = shutil.which("ffprobe") or os.path.join(ffmpeg_dir, "ffprobe.exe")
AudioSegment.ffprobe = ffprobe_exe if (ffprobe_exe and os.path.exists(ffprobe_exe)) else None

# ==== Constants & Config ====
DetectorFactory.seed = 0
LONG_SILENCE_MS = 1500
SHORT_SILENCE_MS = 800

app = FastAPI()

# ==== Core Logic (Ported from tts.py) ====

def detect_lang_for_tts(text: str) -> str:
    try:
        code = detect(text)
    except Exception:
        return "en"
    if code in ("ko", "en", "sv", "no"):
        return code
    if code in ("nb", "nn"):
        return "no"
    return "en"

def create_audio_segment(text: str, tts_lang: str, tld: str = "com") -> AudioSegment:
    tts = gTTS(text=text, lang=tts_lang, tld=tld)
    fp = io.BytesIO()
    tts.write_to_fp(fp)
    fp.seek(0)
    return AudioSegment.from_file(fp, format="mp3")

def build_audio_from_lines(lines, tld: str = "com", force_lang: Optional[str] = None):
    final_audio = AudioSegment.silent(duration=0)
    silence_long = AudioSegment.silent(duration=LONG_SILENCE_MS)
    silence_short = AudioSegment.silent(duration=SHORT_SILENCE_MS)

    first_block = True

    for raw in lines:
        text = raw.strip()
        if not text:
            continue

        if force_lang:
            lang_code = force_lang
        else:
            lang_code = detect_lang_for_tts(text)

        if not first_block:
            final_audio += silence_long

        try:
            seg = create_audio_segment(text, lang_code, tld=tld)
        except Exception:
            # Fallback to English if TTS fails for specific lang
            seg = create_audio_segment(text, "en", tld=tld)
        
        # Logic: Korean once, others 3 times
        if lang_code == "ko":
            final_audio += seg
        else:
            final_audio += seg + silence_short + seg + silence_short + seg

        first_block = False

    return final_audio

# ==== API Endpoints ====

@app.post("/generate")
async def generate_audio(
    text: str = Form(...), 
    tld: str = Form("com"),
    target_lang: str = Form("none")  # "none" means no translation
):
    lines = text.splitlines()
    if not any(line.strip() for line in lines):
        return {"error": "No text provided"}

    # Translation Logic
    from deep_translator import GoogleTranslator
    
    translated_lines = []
    original_lines = []
    
    if target_lang != "none":
        translator = GoogleTranslator(source='auto', target=target_lang)
        for line in lines:
            if not line.strip():
                continue
            original_lines.append(line.strip())
            try:
                # Translate
                trans_text = translator.translate(line)
                translated_lines.append(trans_text)
            except Exception as e:
                print(f"Translation failed for '{line}': {e}")
                translated_lines.append(line) # Fallback to original
    else:
        translated_lines = lines

    try:
        # Build audio with both Korean and translated text
        if target_lang != "none" and original_lines:
            # Create audio with Korean first, then translation
            final_audio = AudioSegment.silent(duration=0)
            silence_long = AudioSegment.silent(duration=LONG_SILENCE_MS)
            silence_short = AudioSegment.silent(duration=SHORT_SILENCE_MS)
            
            for idx, (korean, translated) in enumerate(zip(original_lines, translated_lines)):
                if idx > 0:
                    final_audio += silence_long
                
                # Korean audio (once)
                try:
                    korean_seg = create_audio_segment(korean, "ko", tld=tld)
                    final_audio += korean_seg
                except Exception as e:
                    print(f"Failed to create Korean audio for '{korean}': {e}")
                
                # Short pause between Korean and translation
                final_audio += silence_short
                
                # Translated audio (3 times for practice)
                try:
                    trans_seg = create_audio_segment(translated, target_lang, tld=tld)
                    final_audio += trans_seg + silence_short + trans_seg + silence_short + trans_seg
                except Exception as e:
                    print(f"Failed to create translated audio for '{translated}': {e}")
        else:
            # No translation, use original logic
            force_lang = target_lang if target_lang != "none" else None
            final_audio = build_audio_from_lines(translated_lines, tld=tld, force_lang=force_lang)
        
        # Export to memory
        out_fp = io.BytesIO()
        final_audio.export(out_fp, format="mp3")
        out_fp.seek(0)
        
        return StreamingResponse(out_fp, media_type="audio/mpeg", headers={"Content-Disposition": "attachment; filename=generated.mp3"})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"error": str(e)}

# Serve static files (Frontend)
app.mount("/", StaticFiles(directory="static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    # Listen on all interfaces so mobile devices can connect
    uvicorn.run(app, host="0.0.0.0", port=8000)
