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

VOICE_PRESETS = {
    "Męski, ciepły narrator dokumentalny (polecany)": ("echo", "Mów po polsku ciepłym, pełnym, naturalnym męskim głosem. Brzmij jak profesjonalny narrator filmu edukacyjnego lub dokumentalnego. Prowadź narrację dynamicznie, ale bez pośpiechu: zmieniaj intonację zgodnie ze znaczeniem zdań, delikatnie podkreślaj kluczowe informacje, ożywiaj głos przy ciekawostkach i ważnych faktach, a przy wyjaśnieniach zwalniaj. Rób krótkie, naturalne pauzy między myślami. Zachowaj przyjemną, niewymuszoną barwę i wyraźną polską dykcję. Nie brzmi monotonnie, nie czytaj jak automat ani jak prezenter reklamowy."),
    "Męski, niski i spokojny": ("onyx", "Mów po polsku niskim, ciepłym, spokojnym męskim głosem. Zachowaj naturalną dynamikę intonacji, wyraźną dykcję i krótkie pauzy. Podkreślaj ważne informacje bez przesadnej teatralności."),
    "Męski, naturalny i energiczniejszy": ("echo", "Mów po polsku naturalnym, ciepłym męskim głosem. Prowadź narrację żywo i angażująco, ze zmienną intonacją, wyraźnym akcentowaniem najważniejszych pojęć i naturalnymi pauzami. Nie przyspieszaj nadmiernie i unikaj monotonii."),
    "Neutralny, spokojny": ("alloy", "Mów po polsku spokojnie i naturalnie, z wyraźną dykcją, umiarkowanym tempem i subtelną zmianą intonacji.")
}
selected_voice = st.selectbox("🎙️ Głos lektora", list(VOICE_PRESETS.keys()), index=0, help="Polecany jest ciepły, dynamiczny narrator dokumentalny. Zmień głos przed generowaniem filmu.")
voice_name, voice_instructions = VOICE_PRESETS[selected_voice]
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

def render_video(lesson,index,voice_name,voice_instructions):
    """Render a minimalist, motion-led educational short in the reference style."""
    key=os.getenv("OPENAI_API_KEY","")
    if not key: raise RuntimeError("Brak OPENAI_API_KEY.")
    client=OpenAI(api_key=key)
    out=Path("output"); out.mkdir(exist_ok=True)
    mp3=out/f"lesson_{index+1}.mp3"; mp4=out/f"lesson_{index+1}.mp4"
    speech=client.audio.speech.create(model="gpt-4o-mini-tts",voice=voice_name,instructions=voice_instructions,input=lesson["voiceover"])
    speech.stream_to_file(str(mp3))
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(mp3)],capture_output=True,text=True)
    if probe.returncode: raise RuntimeError("Nie udało się odczytać długości nagrania: "+probe.stderr[-500:])
    total=max(12.0,float(probe.stdout.strip()))
    captions=[str(x) for x in lesson.get("captions",[]) if str(x).strip()] or [lesson.get("title","Najważniejsze informacje")]
    title=str(lesson.get("title","Mini lekcja"))
    W,H=1080,1920
    try:
        regular="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        bold="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        title_font=ImageFont.truetype(bold,82); body_font=ImageFont.truetype(bold,66)
        small_font=ImageFont.truetype(bold,28); tiny_font=ImageFont.truetype(regular,25)
    except OSError:
        title_font=body_font=small_font=tiny_font=ImageFont.load_default()

    def centered(draw,text,y,font,fill=(15,15,15,255),max_width=850):
        lines=[]
        words=str(text).split(); line=""
        for word in words:
            test=(line+" "+word).strip()
            if draw.textbbox((0,0),test,font=font)[2] <= max_width: line=test
            else:
                if line: lines.append(line)
                line=word
        if line: lines.append(line)
        line_h=draw.textbbox((0,0),"Ag",font=font)[3]+18
        for ln in lines[:5]:
            box=draw.textbbox((0,0),ln,font=font); x=(W-(box[2]-box[0]))//2
            draw.text((x,y),ln,font=font,fill=fill); y+=line_h
        return y

    def draw_person(d,cx,cy,scale=1.0):
        # Minimal human pictogram with a faint floor ellipse for a dimensional stage.
        r=int(42*scale); d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=(12,12,12,255))
        sw=max(12,int(28*scale)); d.rounded_rectangle((cx-sw//2,cy+r,cx+sw//2,cy+int(300*scale)),radius=sw//2,fill=(12,12,12,255))
        d.line((cx,cy+int(100*scale),cx-int(85*scale),cy+int(230*scale)),fill=(12,12,12,255),width=max(10,int(22*scale)))
        d.line((cx,cy+int(100*scale),cx+int(85*scale),cy+int(230*scale)),fill=(12,12,12,255),width=max(10,int(22*scale)))
        d.line((cx,cy+int(290*scale),cx-int(65*scale),cy+int(450*scale)),fill=(12,12,12,255),width=max(12,int(26*scale)))
        d.line((cx,cy+int(290*scale),cx+int(65*scale),cy+int(450*scale)),fill=(12,12,12,255),width=max(12,int(26*scale)))
        d.ellipse((cx-int(180*scale),cy+int(440*scale),cx+int(180*scale),cy+int(480*scale)),outline=(110,110,110,130),width=4)

    def draw_visual(d,kind,phase):
        ink=(12,12,12,255); grey=(130,130,130,180); cx=540; cy=940
        # thin perspective floor grid, matching the clean monochrome reference
        for off in range(-500,501,125):
            d.line((cx+off,1450,cx+off//4,1200),fill=(0,0,0,18),width=2)
        for yy in (1260,1320,1390,1470): d.line((120,yy,960,yy),fill=(0,0,0,18),width=2)
        if any(k in kind.lower() for k in ["alkohol","człowiek","organizm","pacjent","objaw","zatruc"]):
            draw_person(d,cx,cy-250,0.82)
            # moving path / particles around the figure
            for j in range(9):
                x=300+(j*91+phase*37)%480; y=600+(j*137+phase*61)%720
                d.ellipse((x-9,y-9,x+9,y+9),fill=ink)
            d.arc((260,620,820,1280),190,345,fill=grey,width=5)
        elif any(k in kind.lower() for k in ["neuron","nerw","mózg","methemoglob","krew","transport"]):
            pts=[(260,850),(420,720),(580,880),(760,690),(850,950),(620,1080),(390,1050)]
            for a,b in zip(pts,pts[1:]+pts[:1]): d.line((*a,*b),fill=ink,width=8)
            for j,(x,y) in enumerate(pts):
                rr=35 if j==0 else 24; d.ellipse((x-rr,y-rr,x+rr,y+rr),fill=ink)
            for j in range(7):
                x=300+(j*97+phase*28)%480; d.ellipse((x-8,790+(j%3)*95,x+8,806+(j%3)*95),fill=ink)
        elif any(k in kind.lower() for k in ["lek","dawk","tablet","farmak","odtrut"]):
            d.rounded_rectangle((320,800,760,1030),radius=115,outline=ink,width=12)
            d.line((540,805,540,1025),fill=ink,width=10)
            d.arc((340,820,740,1010),180,360,fill=grey,width=5)
            for j in range(6):
                x=330+j*85; y=1120+(j%2)*70
                d.ellipse((x-18,y-18,x+18,y+18),fill=ink)
        elif any(k in kind.lower() for k in ["wykres","stęż","poziom","czas","dawka","krzyw"]):
            d.line((230,1120,230,680),fill=ink,width=9); d.line((230,1120,860,1120),fill=ink,width=9)
            pts=[(250,1060),(360,980),(470,780),(580,730),(690,900),(820,1030)]
            d.line(pts,fill=ink,width=12,joint="curve")
            for x,y in pts: d.ellipse((x-12,y-12,x+12,y+12),fill=ink)
        else:
            # abstract molecule / toxic particles
            pts=[(350,820),(510,700),(700,820),(650,1040),(430,1080),(800,1080)]
            for a,b in zip(pts,pts[1:]+pts[:1]): d.line((*a,*b),fill=ink,width=8)
            for j,(x,y) in enumerate(pts):
                r=46 if j%2==0 else 30; d.ellipse((x-r,y-r,x+r,y+r),fill=ink)
            d.ellipse((475,865,645,1035),outline=grey,width=5)

    scene_count=max(6,min(10,len(captions)))
    per_scene=total/scene_count
    clip_paths=[]
    for i in range(scene_count):
        cap=captions[i % len(captions)]
        img=Image.new("RGB",(W,H),(246,246,243)); d=ImageDraw.Draw(img,"RGBA")
        # Soft off-white background, black editorial typography and pill labels.
        d.rounded_rectangle((95,105,985,185),radius=38,fill=(255,255,255,235),outline=(20,20,20,30),width=2)
        d.text((135,128),f"STUDYTOK     /     {i+1:02d}",font=small_font,fill=(15,15,15,255))
        if i==0:
            centered(d,title,300,title_font)
            d.line((220,560,860,560),fill=(20,20,20,255),width=4)
            draw_visual(d,title,0)
            centered(d,"ZACZNIJMY OD PODSTAW",1510,small_font)
        else:
            draw_visual(d,cap,i)
            # Caption appears as a compact editorial subtitle near the bottom.
            d.rounded_rectangle((95,1450,985,1770),radius=28,fill=(255,255,255,245),outline=(20,20,20,35),width=2)
            centered(d,cap,1510,body_font,max_width=800)
        d.text((130,1810),"KRÓTKA LEKCJA  •  ZAPAMIĘTAJ",font=tiny_font,fill=(80,80,80,255))
        image_path=out/f"scene_{index+1}_{i+1}.png"; img.save(image_path)
        clip_path=out/f"scene_{index+1}_{i+1}.mp4"
        frames=max(1,int(round(per_scene*25)))
        # Gentle camera drift/zoom creates continuous motion; visual changes at every scene cut.
        if i%2==0: zoom="min(zoom+0.00055,1.035)"
        else: zoom="if(lte(zoom,1.0),1.035,max(1.0,zoom-0.00055))"
        vf=f"zoompan=z='{zoom}':d={frames}:s=1080x1920:fps=25,format=yuv420p"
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
                        path=render_video(lesson,i,voice_name,voice_instructions)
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

st.caption("StudyTok · Wersja beta. Filmy zawierają kilka animowanych scen; głos lektora wybierasz z listy. Generowanie treści i lektora wymaga klucza API OpenAI. Nie przesyłaj dokumentów z danymi osobowymi.")
