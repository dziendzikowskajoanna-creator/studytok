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
    "Męski, ciepły narrator dokumentalny (polecany)": ("echo", "Mów po polsku jak rodzimy użytkownik języka polskiego z Polski. Używaj naturalnej polskiej wymowy i polskiej melodii zdania. Bez angielskiego akcentu, bez angielskiej intonacji, bez anglicyzowania samogłosek i spółgłosek. Ciepły, pełny, naturalny męski głos. Brzmij jak profesjonalny narrator filmu edukacyjnego lub dokumentalnego. Prowadź narrację dynamicznie, ale bez pośpiechu: zmieniaj intonację zgodnie ze znaczeniem zdań, delikatnie podkreślaj kluczowe informacje, ożywiaj głos przy ciekawostkach i ważnych faktach, a przy wyjaśnieniach zwalniaj. Rób krótkie, naturalne pauzy między myślami. Zachowaj przyjemną, niewymuszoną barwę i wyraźną polską dykcję. Nie brzmi monotonnie, nie czytaj jak automat ani jak prezenter reklamowy."),
    "Męski, niski i spokojny (domyślny)": ("onyx", "Mów wyłącznie po polsku, jak rodzimy lektor z Polski. Używaj naturalnej polskiej fonetyki, polskiego akcentu wyrazowego i polskiej melodii zdań. Unikaj angielskiej intonacji, angielskiej artykulacji samogłosek i spółgłosek oraz obcego akcentu. Głos męski, wyraźnie niski, pełny, ciepły i spokojny; nie wymuszaj sztucznego basu. Tempo umiarkowane, wyraźna dykcja, naturalne pauzy. Brzmij jak dojrzały narrator filmu dokumentalnego, nie jak lektor reklamowy."),
    "Męski, naturalny i energiczniejszy": ("echo", "Mów po polsku jak rodzimy użytkownik języka polskiego z Polski, z naturalną polską wymową i intonacją; bez angielskiego akcentu. Naturalnym, ciepłym męskim głosem. Prowadź narrację żywo i angażująco, ze zmienną intonacją, wyraźnym akcentowaniem najważniejszych pojęć i naturalnymi pauzami. Nie przyspieszaj nadmiernie i unikaj monotonii."),
    "Neutralny, spokojny": ("alloy", "Mów po polsku z naturalną polską wymową i intonacją, bez angielskiego akcentu. Spokojnie i naturalnie, z wyraźną dykcją, umiarkowanym tempem i subtelną zmianą intonacji.")
}
selected_voice = st.selectbox("🎙️ Głos lektora", list(VOICE_PRESETS.keys()), index=1, help="Domyślnie: niższy, spokojny głos męski. Możesz zmienić głos przed generowaniem filmów.")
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
        """Draw a different editorial medical illustration for each scene."""
        import hashlib
        ink=(12,12,12,255); grey=(125,125,125,170); pale=(225,225,220,255)
        cx=540; cy=940
        seed=int(hashlib.sha256(f"{title}|{kind}|{phase}|{index}".encode()).hexdigest()[:8],16)
        rng=random.Random(seed)
        # Subtle perspective grid, varied per scene so the background is not identical.
        grid_y=1380 + (phase%3)*28
        for off in range(-500,501,125):
            d.line((cx+off,grid_y,cx+off//4,grid_y-230),fill=(0,0,0,15),width=2)
        for yy in (grid_y-180,grid_y-120,grid_y-60,grid_y):
            d.line((110,yy,970,yy),fill=(0,0,0,14),width=2)

        topic=kind.lower()
        archetypes=["molecule","timeline","bars","person","organ","pills","warning","network","wave","flow"]
        if any(k in topic for k in ["alkohol","etanol","wódka","napój"]):
            archetypes += ["bottle","liver","stomach"]
        if any(k in topic for k in ["oddech","tlen","co","czad","gaz"]):
            archetypes += ["lungs","lungs","gas"]
        if any(k in topic for k in ["serc","krąż","krew","hemoglob"]):
            archetypes += ["heart","blood"]
        if any(k in topic for k in ["lek","dawk","tablet","farmak","odtrut"]):
            archetypes += ["pills","capsule"]
        art=archetypes[(phase + rng.randrange(len(archetypes))) % len(archetypes)]

        def node(x,y,r=24,fill=ink): d.ellipse((x-r,y-r,x+r,y+r),fill=fill)
        if art in ("person","liver","stomach","lungs","heart","blood"):
            # Central human silhouette with a topic-specific organ highlighted.
            head=58; d.ellipse((cx-head,570-head,cx+head,570+head),fill=ink)
            d.rounded_rectangle((cx-72,635,cx+72,1010),radius=65,fill=ink)
            d.line((cx-42,970,cx-145,1250),fill=ink,width=45); d.line((cx+42,970,cx+145,1250),fill=ink,width=45)
            d.line((cx-55,700,cx-220,900),fill=ink,width=38); d.line((cx+55,700,cx+220,900),fill=ink,width=38)
            if art=="liver":
                d.rounded_rectangle((cx+12,790,cx+190,910),radius=55,fill=(30,30,30,255)); d.arc((cx+25,790,cx+180,900),180,330,fill=(245,245,240,255),width=5)
            elif art=="stomach":
                d.arc((cx-20,760,cx+180,1030),260,100,fill=(20,20,20,255),width=48)
            elif art=="lungs":
                d.line((cx,720,cx,870),fill=(245,245,245,255),width=16)
                d.ellipse((cx-155,770,cx-15,1010),outline=(245,245,245,255),width=17); d.ellipse((cx+15,770,cx+155,1010),outline=(245,245,245,255),width=17)
            elif art=="heart":
                d.polygon([(cx,920),(cx-105,820),(cx-145,875),(cx-125,950),(cx,1060),(cx+125,950),(cx+145,875),(cx+105,820)],fill=(245,245,245,255))
            elif art=="blood":
                for j in range(13):
                    x=rng.randint(280,800); y=rng.randint(760,1130)
                    d.ellipse((x-14,y-25,x+14,y+25),outline=ink,width=6)
        elif art in ("bottle","capsule","pills"):
            if art=="bottle":
                d.rounded_rectangle((390,690,690,1190),radius=70,outline=ink,width=14)
                d.rectangle((455,620,625,700),outline=ink,width=12)
                d.rounded_rectangle((425,870,655,1030),radius=18,fill=ink)
                d.text((462,920),"EtOH",font=body_font,fill=(255,255,255,255))
            elif art=="capsule":
                d.rounded_rectangle((290,820,790,1030),radius=105,outline=ink,width=14)
                d.line((540,830,540,1020),fill=ink,width=12)
                d.pieslice((300,830,520,1020),90,270,fill=ink)
            else:
                for j in range(5):
                    x=330+(j%3)*210; y=820+(j//3)*210
                    d.rounded_rectangle((x,y,x+155,y+78),radius=38,outline=ink,width=9)
                    d.line((x+78,y+5,x+78,y+73),fill=ink,width=6)
        elif art in ("timeline","bars","wave"):
            d.line((210,1170,870,1170),fill=ink,width=9); d.line((210,1170,210,680),fill=ink,width=9)
            if art=="bars":
                for j,h in enumerate([130,250,390,300,470]):
                    x=300+j*110; d.rounded_rectangle((x,1170-h,x+62,1170),radius=15,fill=ink)
            elif art=="wave":
                pts=[]
                for x in range(230,880,8): pts.append((x,930+int(145*math.sin((x-230)/38))))
                d.line(pts,fill=ink,width=12)
            else:
                for j in range(5):
                    x=280+j*135; d.line((x,860,x,1170),fill=ink,width=8); node(x,860,22)
                    d.rounded_rectangle((x-48,720,x+48,800),radius=18,outline=ink,width=5)
        elif art in ("network","molecule","gas","warning","flow"):
            pts=[(rng.randint(300,780),rng.randint(720,1130)) for _ in range(7)]
            for a,b in zip(pts,pts[1:]+pts[:1]): d.line((*a,*b),fill=ink,width=8)
            for x,y in pts: node(x,y,rng.randint(22,44))
            if art=="warning":
                d.polygon([(540,650),(830,1160),(250,1160)],outline=ink,fill=(246,246,243,255))
                d.text((505,850),"!",font=title_font,fill=ink)
            elif art=="flow":
                for j in range(3):
                    y=720+j*180; d.rounded_rectangle((300,y,780,y+105),radius=28,outline=ink,width=8)
                    if j<2: d.line((540,y+105,540,y+165),fill=ink,width=8); d.polygon([(520,y+145),(560,y+145),(540,y+170)],fill=ink)
        # Small floating particles, with a different constellation every time.
        for _ in range(18):
            x=rng.randint(170,910); y=rng.randint(570,1320); r=rng.randint(4,11)
            d.ellipse((x-r,y-r,x+r,y+r),fill=(20,20,20,rng.randint(70,170)))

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

def render_combined_video(videos):
    """Łączy gotowe filmy w kolejności lekcji — bez generowania nowej treści."""
    out = Path("output")
    out.mkdir(exist_ok=True)
    target = out / "StudyTok_calosc.mp4"
    concat_file = out / "all_lessons.txt"
    paths = [Path(videos[i]).resolve() for i in sorted(videos)]
    if not paths or any(not p.exists() for p in paths):
        raise RuntimeError("Brakuje któregoś z gotowych filmów.")
    lines = ["file '" + str(p).replace("'", "'\\''") + "'" for p in paths]
    concat_file.write_text("\\n".join(lines) + "\\n", encoding="utf-8")
    result = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(target)],
        capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError("Łączenie filmów nie powiodło się: " + result.stderr[-1200:])
    return target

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
    st.markdown("### ⚡ Generowanie automatyczne")
    st.caption("Jedno kliknięcie uruchamia kolejno wszystkie lekcje. Gotowe filmy są pomijane, więc po przerwaniu możesz wznowić generowanie.")
    if st.button("🚀 Wygeneruj wszystkie brakujące filmy", type="primary", use_container_width=True):
        pending = [i for i in range(len(lessons))
                   if not (st.session_state.get("videos", {}).get(i)
                           and Path(st.session_state["videos"][i]).exists())]
        if not pending:
            st.success("Wszystkie filmy są już gotowe.")
        else:
            progress = st.progress(0, text="Przygotowuję generowanie…")
            failures = []
            for n, i in enumerate(pending, start=1):
                lesson = lessons[i]
                progress.progress((n-1)/len(pending),
                                  text=f"Generuję lekcję {i+1}/{len(lessons)}: {lesson['title']}")
                try:
                    path = render_video(lesson, i, voice_name, voice_instructions)
                    st.session_state.videos[i] = str(path)
                except Exception as e:
                    failures.append((i+1, str(e)))
                    # Stop on first failure to avoid repeatedly hitting an API/quota error.
                    break
                progress.progress(n/len(pending),
                                  text=f"Gotowe: {n}/{len(pending)} nowych filmów")
            if failures:
                st.error(f"Zatrzymano przy lekcji {failures[0][0]}. Błąd: {failures[0][1]}")
                st.info("Wygenerowane wcześniej filmy zostają zapisane. Po rozwiązaniu problemu kliknij ponownie — aplikacja pominie gotowe materiały.")
            else:
                st.success("Wszystkie filmy zostały wygenerowane!")
            st.rerun()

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


    st.markdown("### 🎞️ Cały materiał w jednym filmie")
    st.caption("Połączone zostaną te same gotowe filmy, w kolejności lekcji — bez nowego skryptu, dodatkowego lektora ani nowych scen.")
    if len(videos) == len(lessons) and len(lessons) > 0:
        if st.button("🔗 Połącz wszystkie lekcje w jeden długi film", use_container_width=True):
            try:
                with st.spinner("Łączę gotowe filmy w jeden materiał…"):
                    combined_path = render_combined_video(videos)
                    st.session_state.combined_video = str(combined_path)
                st.success("Gotowy jest jeden długi film!")
                st.rerun()
            except Exception as e:
                st.error(f"Nie udało się połączyć filmów: {e}")
        combined_path = st.session_state.get("combined_video")
        if combined_path and Path(combined_path).exists():
            st.download_button(
                "⬇️ Pobierz cały materiał MP4",
                data=Path(combined_path).read_bytes(),
                file_name="StudyTok_calosc.mp4",
                mime="video/mp4",
                use_container_width=True,
                key="download_combined_video",
            )
    else:
        st.info(f"Najpierw wygeneruj wszystkie filmy: {len(videos)} z {len(lessons)} gotowych.")

st.caption("StudyTok · Wersja beta. Filmy zawierają kilka animowanych scen; głos lektora wybierasz z listy. Generowanie treści i lektora wymaga klucza API OpenAI. Nie przesyłaj dokumentów z danymi osobowymi.")
