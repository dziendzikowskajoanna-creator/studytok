import os, io, json, subprocess, textwrap, base64, html, math, random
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
Każda lekcja: chwytliwy tytuł, tekst lektora 250-350 słów (około 2-3 minuty mówienia), 6-8 krótkich napisów ekranowych.
Każda lekcja ma być pełnym, zrozumiałym miniwykładem, a nie skrótem. Dodaj przykłady tylko jeśli wynikają ze źródła.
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
    out=Path("output"); out.mkdir(exist_ok=True)
    mp3=out/f"lesson_{index+1}.mp3"; mp4=out/f"lesson_{index+1}.mp4"
    speech=client.audio.speech.create(model="tts-1",voice="nova",input=lesson["voiceover"])
    speech.stream_to_file(str(mp3))

    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(mp3)],capture_output=True,text=True)
    if probe.returncode: raise RuntimeError("Nie udało się odczytać długości nagrania: "+probe.stderr[-500:])
    total=max(12.0,float(probe.stdout.strip()))
    captions=lesson.get("captions",[]) or [lesson.get("title","Najważniejsze informacje")]
    title=lesson.get("title","Mini lekcja")
    W,H=1080,1920
    try:
        regular="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        bold="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        title_font=ImageFont.truetype(bold,78); body_font=ImageFont.truetype(bold,58); small_font=ImageFont.truetype(regular,32)
    except OSError:
        title_font=body_font=small_font=ImageFont.load_default()
    palettes=[((10,20,42),(36,72,112),(92,72,170)),((27,17,42),(90,40,100),(180,70,100)),((7,38,43),(16,100,95),(62,160,130)),((38,25,10),(120,72,20),(210,145,55)),((20,25,35),(55,65,95),(100,120,180)),((30,15,20),(120,35,55),(210,80,95)),((10,30,35),(20,95,120),(60,170,190)),((25,20,45),(70,55,130),(145,115,220))]
    scene_count=max(5,min(8,len(captions)))
    per_scene=total/scene_count
    clip_paths=[]
    for i in range(scene_count):
        cap=str(captions[i % len(captions)])
        c1,c2,c3=palettes[i % len(palettes)]
        img=Image.new("RGB",(W,H)); pix=img.load()
        for y in range(H):
            t=y/H
            col=tuple(int(c1[k]*(1-t)+c2[k]*t) for k in range(3))
            for x in range(W): pix[x,y]=col
        d=ImageDraw.Draw(img,"RGBA")
        # dynamic graphic motif, different on every scene
        d.ellipse((650-i*25,130,1190-i*25,670),fill=(*c3,95))
        d.ellipse((-230+i*38,1220,470+i*38,1920),fill=(*c3,70))
        d.rounded_rectangle((70,115,1010,1805),radius=55,outline=(255,255,255,80),width=4)
        d.text((120,190),f"STUDYTOK  /  {i+1:02d}",font=small_font,fill=(190,215,255,255))
        if i==0:
            y=440
            for line in textwrap.wrap(title,width=20):
                d.text((115,y),line,font=title_font,fill=(255,255,255,255),stroke_width=1); y+=105
            d.rounded_rectangle((120,1050,960,1064),radius=7,fill=(*c3,255))
            d.text((120,1125),"ZACZYNAMY",font=body_font,fill=(255,255,255,255))
        else:
            d.text((120,420),f"PUNKT {i:02d}",font=small_font,fill=(190,215,255,255))
            wrapped=textwrap.wrap(cap,width=23)
            y=600
            for line in wrapped[:6]:
                d.text((120,y),line,font=body_font,fill=(255,255,255,255),stroke_width=1); y+=82
            # animated-looking accent bars and progress indicator
            d.rounded_rectangle((120,1320,960,1344),radius=12,fill=(255,255,255,65))
            d.rounded_rectangle((120,1320,120+840*(i+1)/scene_count,1344),radius=12,fill=(*c3,255))
            d.text((120,1400),"ZAPAMIĘTAJ TEN ELEMENT",font=small_font,fill=(225,235,255,255))
        d.text((120,1690),"KRÓTKA LEKCJA • TOKSYKOLOGIA",font=small_font,fill=(210,220,240,220))
        image_path=out/f"scene_{index+1}_{i+1}.png"; img.save(image_path)
        clip_path=out/f"scene_{index+1}_{i+1}.mp4"
        frames=max(1,int(round(per_scene*25)))
        zoom_expr="min(zoom+0.0007,1.045)" if i%2==0 else "if(lte(zoom,1.0),1.045,max(1.0,zoom-0.0007))"
        vf=f"zoompan=z='{zoom_expr}':d={frames}:s=1080x1920:fps=25,format=yuv420p"
        cmd=["ffmpeg","-y","-loop","1","-i",str(image_path),"-vf",vf,"-t",f"{per_scene:.3f}","-an","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p",str(clip_path)]
        result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        if result.returncode: raise RuntimeError("FFmpeg scena: "+result.stderr[-1000:])
        clip_paths.append(clip_path)
    concat_file=out/f"concat_{index+1}.txt"
    concat_file.write_text("\n".join(f"file '{x.resolve()}'" for x in clip_paths),encoding="utf-8")
    silent=out/f"silent_{index+1}.mp4"
    r=subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat_file),"-c","copy",str(silent)],capture_output=True,text=True)
    if r.returncode: raise RuntimeError("Łączenie scen: "+r.stderr[-1000:])
    r=subprocess.run(["ffmpeg","-y","-i",str(silent),"-i",str(mp3),"-c:v","copy","-c:a","aac","-b:a","192k","-shortest","-movflags","+faststart",str(mp4)],capture_output=True,text=True)
    if r.returncode: raise RuntimeError("Dodawanie lektora: "+r.stderr[-1000:])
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
    st.caption("To jest widok do przewijania jak w TikToku — jedna lekcja na ekran. Filmy mają kilka zmieniających się scen i delikatny ruch obrazu.")
    render_feed(lessons,videos)
    with st.expander("✏️ Edytuj lekcje i generuj filmy",expanded=False):
        for i,lesson in enumerate(lessons):
            st.markdown(f"**{i+1:02d} · {lesson['title']}**")
            lesson["title"]=st.text_input("Tytuł",lesson["title"],key=f"title{i}")
            lesson["voiceover"]=st.text_area("Tekst lektora",lesson["voiceover"],height=120,key=f"voice{i}")
            st.caption("Napisy: "+" · ".join(lesson.get("captions",[])))
            if st.button("🎙️ Wygeneruj film",key=f"video{i}"):
                try:
                    with st.spinner("Generuję dłuższego lektora i dynamiczny film ze zmieniającymi się scenami…"):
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

st.caption("StudyTok · Wersja beta. Filmy zawierają kilka animowanych scen; generowanie treści i lektora wymaga klucza API OpenAI. Nie przesyłaj dokumentów z danymi osobowymi.")
