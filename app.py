import os, io, json, subprocess, textwrap, base64, html
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv
from pypdf import PdfReader
from pptx import Presentation
from openai import OpenAI
from PIL import Image, ImageDraw, ImageFont

load_dotenv()
st.set_page_config(page_title="StudyTok", page_icon="🎬", layout="wide")
st.markdown("""
<style>
.stApp {background:#080a10;color:#f5f6fa}
.block-container {max-width:980px;padding-top:1.5rem}
.hero {padding:26px;border:1px solid #292e3a;border-radius:22px;background:linear-gradient(130deg,#171b27,#11131b)}
.hero h1 {font-size:2.8rem;margin:0;color:#fff}
.hero p {color:#b9c0d0;font-size:1.05rem}
.stButton>button {border-radius:12px;font-weight:700}
</style>
<div class="hero"><h1>🎬 StudyTok</h1><p>Twoje materiały w formie krótkich lekcji. Przewijaj w dół jak na TikToku.</p></div>
""", unsafe_allow_html=True)

def extract_text(upload):
    raw=upload.getvalue(); suffix=Path(upload.name).suffix.lower()
    if suffix==".pdf":
        return "\\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)
    if suffix==".pptx":
        prs=Presentation(io.BytesIO(raw)); chunks=[]
        for slide in prs.slides:
            for shape in slide.shapes:
                if hasattr(shape,"text") and shape.text.strip(): chunks.append(shape.text)
        return "\\n".join(chunks)
    raise ValueError("Obsługiwane formaty: PDF i PPTX.")

def make_scripts(source,count=10):
    key=os.getenv("OPENAI_API_KEY","")
    if not key: raise RuntimeError("Dodaj OPENAI_API_KEY w ustawieniach Secrets aplikacji.")
    client=OpenAI(api_key=key)
    prompt=f"""Na podstawie materiału źródłowego przygotuj dokładnie {count} odrębnych mini-lekcji do krótkich filmów edukacyjnych po polsku.
Każda lekcja: chwytliwy tytuł, tekst lektora 80-120 słów, 3-5 krótkich napisów ekranowych.
Trzymaj się materiału, nie dopowiadaj niepotwierdzonych faktów.
Zwróć wyłącznie JSON: {{ "lessons": [{{"title":"...","voiceover":"...","captions":["..."]}}] }}
MATERIAŁ:
{source[:45000]}"""
    r=client.chat.completions.create(model=os.getenv("OPENAI_MODEL","gpt-4o-mini"),
        messages=[{"role":"user","content":prompt}],response_format={"type":"json_object"})
    return json.loads(r.choices[0].message.content)["lessons"]

def render_video(lesson,index):
    key=os.getenv("OPENAI_API_KEY","")
    if not key: raise RuntimeError("Brak OPENAI_API_KEY.")
    client=OpenAI(api_key=key)
    speech=client.audio.speech.create(model="tts-1",voice="nova",input=lesson["voiceover"])
    out=Path("output"); out.mkdir(exist_ok=True)
    mp3=out/f"lesson_{index+1}.mp3"; mp4=out/f"lesson_{index+1}.mp4"; png=out/f"card_{index+1}.png"
    speech.stream_to_file(str(mp3))
    W,H=1080,1920
    img=Image.new("RGB",(W,H),(16,21,34)); d=ImageDraw.Draw(img)
    try:
        regular="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        bold="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        tf=ImageFont.truetype(bold,66); bf=ImageFont.truetype(regular,43); sf=ImageFont.truetype(regular,34)
    except OSError: tf=bf=sf=ImageFont.load_default()
    d.rounded_rectangle((70,180,1010,1740),radius=48,fill=(37,45,64),outline=(104,119,150),width=4)
    d.text((120,250),"STUDYTOK  •  MINI LEKCJA",font=sf,fill=(160,190,255))
    y=360
    for line in textwrap.wrap(lesson.get("title","Mini lekcja"),width=22):
        d.text((120,y),line,font=tf,fill="white"); y+=88
    y+=80
    for cap in lesson.get("captions",[]):
        for line in textwrap.wrap("• "+cap,width=32):
            d.text((130,y),line,font=bf,fill=(230,235,245)); y+=62
        y+=30
        if y>1570: break
    img.save(png)
    cmd=["ffmpeg","-y","-loop","1","-framerate","25","-i",str(png),"-i",str(mp3),
         "-c:v","libx264","-tune","stillimage","-c:a","aac","-b:a","192k",
         "-shortest","-pix_fmt","yuv420p",str(mp4)]
    result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    if result.returncode: raise RuntimeError("FFmpeg: "+result.stderr[-1200:])
    return mp4

def render_feed(lessons,videos):
    cards=[]
    for i,lesson in enumerate(lessons):
        title=html.escape(lesson.get("title",f"Lekcja {i+1}"))
        captions="".join(f"<li>{html.escape(str(c))}</li>" for c in lesson.get("captions",[]))
        voice=html.escape(lesson.get("voiceover",""))
        video_html=""
        p=videos.get(i)
        if p and Path(p).exists():
            b64=base64.b64encode(Path(p).read_bytes()).decode("ascii")
            video_html=f'<video controls playsinline preload="metadata" src="data:video/mp4;base64,{b64}"></video>'
        else:
            video_html=f'<div class="poster"><div class="eyebrow">STUDYTOK • LEKCJA {i+1:02d}/10</div><h2>{title}</h2><ul>{captions}</ul><p class="hint">Film pojawi się tutaj po kliknięciu „Wygeneruj film” w edytorze poniżej.</p></div>'
        cards.append(f'<section class="slide"><div class="frame">{video_html}<div class="meta"><span>{i+1:02d} / {len(lessons):02d}</span><h3>{title}</h3><details><summary>Tekst lektora</summary><p>{voice}</p></details></div></div></section>')
    page="""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}html,body{margin:0;background:#080a10;color:#fff;font-family:Arial,sans-serif}
.feed{height:690px;max-height:78vh;overflow-y:auto;scroll-snap-type:y mandatory;overscroll-behavior:contain;border-radius:20px;background:#090c14;scrollbar-width:thin}
.slide{height:680px;max-height:78vh;min-height:520px;scroll-snap-align:start;display:flex;align-items:center;justify-content:center;padding:12px}
.frame{position:relative;width:min(100%,390px);height:100%;max-height:660px;border-radius:22px;overflow:hidden;background:linear-gradient(145deg,#202a44,#101522);border:1px solid #39445b}
video{width:100%;height:100%;object-fit:contain;background:#080a10}
.poster{height:100%;padding:38px 28px;background:radial-gradient(circle at 85% 15%,#51418a 0,#202a44 32%,#101522 75%);display:flex;flex-direction:column;justify-content:center}
.eyebrow{font-size:12px;letter-spacing:2px;color:#b9c9ff;font-weight:bold}
h2{font-size:34px;line-height:1.12;margin:24px 0}
li{font-size:19px;line-height:1.35;margin:14px 0}
.hint{margin-top:auto;color:#b8c0d1;font-size:13px}
.meta{position:absolute;left:16px;right:16px;bottom:12px;padding:12px 14px;background:linear-gradient(transparent,rgba(0,0,0,.82));font-size:12px;text-shadow:0 1px 3px #000;pointer-events:none}
.meta h3{font-size:15px;margin:6px 0}
.meta details,.meta summary,.meta p{pointer-events:auto}
.meta summary{cursor:pointer}.meta details p{max-height:100px;overflow:auto;line-height:1.4}
.counter{text-align:center;color:#aab3c5;font-size:12px;padding:8px}
</style></head><body><div class="feed">"""+"".join(cards)+"""</div><div class="counter">Przewijaj w dół lub przesuwaj palcem • każda karta to osobna lekcja</div>
<script>document.querySelectorAll('video').forEach(v=>{v.addEventListener('play',()=>{document.querySelectorAll('video').forEach(o=>{if(o!==v)o.pause()})})})</script>
</body></html>"""
    components.html(page,height=730,scrolling=False)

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
videos=st.session_state.get("videos",{})
if lessons:
    st.subheader("📱 Twój feed StudyTok")
    st.caption("To jest widok do przewijania jak w TikToku — jedna lekcja na ekran. Wygenerowane filmy pojawią się w odpowiednich kartach.")
    render_feed(lessons,videos)
    with st.expander("✏️ Edytuj lekcje i generuj filmy",expanded=False):
        for i,lesson in enumerate(lessons):
            st.markdown(f"**{i+1:02d} · {lesson['title']}**")
            lesson["title"]=st.text_input("Tytuł",lesson["title"],key=f"title{i}")
            lesson["voiceover"]=st.text_area("Tekst lektora",lesson["voiceover"],height=120,key=f"voice{i}")
            st.caption("Napisy: "+" · ".join(lesson.get("captions",[])))
            if st.button("🎙️ Wygeneruj film",key=f"video{i}"):
                try:
                    with st.spinner("Generuję lektora i film…"):
                        path=render_video(lesson,i)
                        st.session_state.videos[i]=str(path)
                    st.success("Film gotowy — odśwież feed.")
                    st.rerun()
                except Exception as e: st.error(f"Nie udało się wygenerować filmu: {e}")
            saved_path=st.session_state.get("videos",{}).get(i)
            if saved_path and Path(saved_path).exists():
                st.download_button(
                    "⬇️ Pobierz film MP4",
                    data=Path(saved_path).read_bytes(),
                    file_name=f"StudyTok_lekcja_{i+1:02d}.mp4",
                    mime="video/mp4",
                    key=f"download_video_{i}",
                    use_container_width=True,
                )
            st.divider()

st.caption("StudyTok · Wersja beta. Feed przewijany pionowo; generowanie treści i lektora wymaga klucza API OpenAI. Nie przesyłaj dokumentów z danymi osobowymi.")
