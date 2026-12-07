import os, re, io, json, tempfile, subprocess, textwrap
from pathlib import Path
import streamlit as st
from dotenv import load_dotenv
from pypdf import PdfReader
from pptx import Presentation
from openai import OpenAI
from PIL import Image, ImageDraw, ImageFont

load_dotenv()
st.set_page_config(page_title="StudyTok", page_icon="🎬", layout="wide")
st.markdown("""
<style>
.stApp {background:#0b0d12;color:#f5f6fa}
.block-container {max-width:1100px;padding-top:2rem}
.hero {padding:30px;border:1px solid #292e3a;border-radius:22px;background:linear-gradient(130deg,#171b27,#11131b)}
.hero h1 {font-size:3rem;margin:0;color:#fff}
.hero p {color:#b9c0d0;font-size:1.05rem}
div[data-testid="stFileUploader"] {border:1px dashed #69738a;border-radius:16px;padding:12px}
.stButton>button {border-radius:12px;font-weight:700}
.video-card {background:#171b27;border:1px solid #303747;border-radius:18px;padding:20px;margin:10px 0}
</style>
<div class="hero"><h1>🎬 StudyTok</h1><p>Zamień prezentację w krótkie lekcje, które przewijasz jak TikToka.</p></div>
""", unsafe_allow_html=True)

def extract_text(upload):
    suffix = Path(upload.name).suffix.lower()
    raw = upload.getvalue()
    if suffix == ".pdf":
        reader = PdfReader(io.BytesIO(raw))
        return "\n".join(p.extract_text() or "" for p in reader.pages)
    if suffix == ".pptx":
        prs = Presentation(io.BytesIO(raw))
        chunks=[]
        for slide in prs.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    chunks.append(shape.text)
        return "\n".join(chunks)
    raise ValueError("Obsługiwane formaty: PDF i PPTX.")

def make_scripts(source, count=10):
    key=os.getenv("OPENAI_API_KEY","")
    if not key:
        raise RuntimeError("Dodaj OPENAI_API_KEY w ustawieniach Secrets aplikacji.")
    client=OpenAI(api_key=key)
    prompt=f"""Na podstawie materiału źródłowego przygotuj dokładnie {count} odrębnych mini-lekcji do filmów edukacyjnych po polsku.
Każda lekcja: chwytliwy tytuł, tekst lektora 80-120 słów, 3-5 krótkich napisów ekranowych.
Trzymaj się materiału, nie dopowiadaj niepotwierdzonych faktów. Jeśli źródło jest niejasne, zaznacz to.
Zwróć wyłącznie JSON: {{ "lessons": [{{"title":"...","voiceover":"...","captions":["..."]}}] }}
MATERIAŁ:
{source[:45000]}"""
    response=client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL","gpt-4o-mini"),
        messages=[{"role":"user","content":prompt}],
        response_format={"type":"json_object"}
    )
    return json.loads(response.choices[0].message.content)["lessons"]

def render_video(lesson, index):
    # Render a robust portrait title/caption card, then mux the generated voiceover.
    key=os.getenv("OPENAI_API_KEY","")
    if not key: raise RuntimeError("Brak OPENAI_API_KEY.")
    client=OpenAI(api_key=key)
    audio=client.audio.speech.create(model="tts-1",voice="nova",input=lesson["voiceover"])
    outdir=Path("output"); outdir.mkdir(exist_ok=True)
    mp3=outdir/f"lesson_{index+1}.mp3"
    mp4=outdir/f"lesson_{index+1}.mp4"
    png=outdir/f"card_{index+1}.png"
    audio.stream_to_file(str(mp3))

    # Create the visual with Pillow instead of FFmpeg drawtext (avoids filter/font/path errors).
    W,H=1080,1920
    img=Image.new("RGB",(W,H),(16,21,34))
    draw=ImageDraw.Draw(img)
    font_path="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    bold_path="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    try:
        title_font=ImageFont.truetype(bold_path,66)
        body_font=ImageFont.truetype(font_path,43)
        small_font=ImageFont.truetype(font_path,34)
    except OSError:
        title_font=body_font=small_font=ImageFont.load_default()
    draw.rounded_rectangle((70,180,1010,1740),radius=48,fill=(37,45,64),outline=(104,119,150),width=4)
    draw.text((120,250),"STUDYTOK  •  MINI LEKCJA",font=small_font,fill=(160,190,255))
    title=lesson.get("title","Mini lekcja")
    y=360
    for line in textwrap.wrap(title,width=22):
        draw.text((120,y),line,font=title_font,fill=(255,255,255))
        y += 88
    y += 90
    for caption in lesson.get("captions",[]):
        wrapped=textwrap.wrap("• "+caption,width=32)
        for line in wrapped:
            draw.text((130,y),line,font=body_font,fill=(230,235,245))
            y += 62
        y += 35
        if y > 1570: break
    img.save(png)
    cmd=["ffmpeg","-y","-loop","1","-framerate","25","-i",str(png),"-i",str(mp3),
         "-c:v","libx264","-tune","stillimage","-c:a","aac","-b:a","192k",
         "-shortest","-pix_fmt","yuv420p",str(mp4)]
    result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    if result.returncode != 0:
        raise RuntimeError("FFmpeg nie utworzył MP4: "+result.stderr[-1800:])
    return mp4

st.write("")
uploaded=st.file_uploader("📄 Wrzuć prezentację lub skrypt",type=["pdf","pptx"])
if uploaded:
    st.success(f"Plik dodany: {uploaded.name}")
    if st.button("✨ Wygeneruj 10 lekcji",type="primary",use_container_width=True):
        try:
            with st.spinner("Czytam materiał i układam lekcje…"):
                source=extract_text(uploaded)
                if len(source.strip())<80: st.error("Nie udało się odczytać tekstu. Jeśli PDF jest skanem, potrzebne będzie OCR.")
                else:
                    st.session_state.lessons=make_scripts(source)
                    st.session_state.videos={}
                    st.success(f"Gotowe: {len(st.session_state.lessons)} lekcji.")
        except Exception as e: st.error(str(e))

lessons=st.session_state.get("lessons",[])
if lessons:
    st.subheader("Twoje lekcje")
    st.caption("Możesz poprawić tytuł i tekst przed wygenerowaniem filmu.")
    for i, lesson in enumerate(lessons):
        with st.expander(f"{i+1:02d} · {lesson['title']}",expanded=(i==0)):
            lesson["title"]=st.text_input("Tytuł",lesson["title"],key=f"title{i}")
            lesson["voiceover"]=st.text_area("Tekst lektora",lesson["voiceover"],height=150,key=f"voice{i}")
            st.write("Napisy:", " · ".join(lesson.get("captions",[])))
            if st.button("🎙️ Wygeneruj film",key=f"video{i}"):
                try:
                    with st.spinner("Generuję lektora i film…"):
                        path=render_video(lesson,i)
                        st.session_state.videos[i]=str(path)
                    st.success("Film gotowy.")
                except Exception as e: st.error(f"Nie udało się wygenerować filmu: {e}")
            if i in st.session_state.get("videos",{}):
                p=st.session_state.videos[i]
                st.video(p)
                st.download_button("Pobierz MP4",Path(p).read_bytes(),file_name=Path(p).name,mime="video/mp4",key=f"dl{i}")

st.divider()
st.caption("StudyTok · Wersja beta. Wymaga klucza API OpenAI i FFmpeg na serwerze. Nie przesyłaj dokumentów zawierających dane osobowe.")
