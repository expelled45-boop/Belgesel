import os
import re
import time
import random
import asyncio
import subprocess
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont, ImageEnhance
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

GEMINI_KEY = os.environ["GEMINI_API_KEY"]
PIXABAY_KEY = os.environ["PIXABAY_API_KEY"]
CLIENT_ID = os.environ["YT_CLIENT_ID"]
CLIENT_SECRET = os.environ["YT_CLIENT_SECRET"]
DIL = os.environ.get("HEDEF_DIL", "en").lower().strip()
MANUEL_TEST = os.environ.get("GITHUB_EVENT_NAME", "") == "workflow_dispatch"

client = genai.Client(api_key=GEMINI_KEY)

DIL_AYARLARI = {
    "en": {
        "ad": "US English",
        "ses": "en-US-AndrewMultilingualNeural",
        "cta": "Subscribe for more hidden stories behind everyday objects.",
        "etiketler": ["documentary", "history", "storytelling", "hiddenhistory", "facts"],
        "konu_iste": "Generate a brand new, fascinating historical or micro-history documentary topic in English about an everyday object, forgotten inventor, bizarre trade war, or impossible engineering gamble.",
    },
    "de": {
        "ad": "German (Deutsch)",
        "ses": "de-DE-FlorianMultilingualNeural",
        "cta": "Abonniere für mehr unglaubliche Geschichten hinter alltäglichen Dingen.",
        "etiketler": ["dokumentation", "geschichte", "fakten", "wissen", "unglaublich"],
        "konu_iste": "Erfinde ein brandneues, faszinierendes Mikro-Geschichts- oder Dokumentations-Thema auf Deutsch über einen Alltagsgegenstand, einen vergessenen Erfinder oder ein unmögliches historisches Wagnis.",
    },
    "es": {
        "ad": "Spanish (Español)",
        "ses": "es-ES-AlvaroNeural",
        "cta": "Suscríbete para más historias ocultas detrás de objetos cotidianos.",
        "etiketler": ["documental", "historia", "curiosidades", "datos", "increible"],
        "konu_iste": "Crea un tema nuevo y fascinante de microhistoria o documental en español sobre un objeto cotidiano, un inventor olvidado o una apuesta histórica imposible.",
    },
    "pt": {
        "ad": "Portuguese (Português Brasileiro)",
        "ses": "pt-BR-AntonioNeural",
        "cta": "Inscreva-se para mais histórias ocultas por trás de coisas do dia a dia.",
        "etiketler": ["documentario", "historia", "curiosidades", "fatos", "incrivel"],
        "konu_iste": "Crie um tema inédito e fascinante de micro-história ou documentário em português sobre um objeto cotidiano, um inventor esquecido ou uma aposta histórica impossível.",
    },
    "tr": {
        "ad": "Turkish (Türkçe)",
        "ses": "tr-TR-AhmetNeural",
        "cta": "Her gün gördüğün şeylerin bilinmeyen hikâyeleri için abone ol.",
        "etiketler": ["belgesel", "tarih", "hikaye", "bilgi", "ilgincbilgiler"],
        "konu_iste": "Günlük hayatta kullandığımız sıradan bir nesnenin, unutulmuş bir mucidin veya tarihteki çılgın bir ticaret/mühendislik girişiminin şaşırtıcı arka plan hikâyesi hakkında yepyeni bir Türkçe belgesel konusu bul.",
    },
}

TEMALAR = [
    "forgotten invention behind a common kitchen item",
    "19th century global trade monopoly or shipping gamble",
    "accidental discovery that changed modern daily life",
    "bankrupt inventor who created a billion-dollar industry",
    "secret ingredient or material war in history",
    "impossible engineering feat people thought was a joke",
    "hidden dark origin of a harmless everyday habit",
    "forgotten catastrophe that forced the world to change rules",
    "obsessed outsider who defeated giant monopolies",
    "strange history of how time, money, or measurement was standardized",
    "rejected military project that ended up in every home",
    "luxury item reserved for kings that became cheap for everyone",
    "bizarre medical or scientific mistake with a happy ending",
    "forgotten city or factory that powered the entire world",
    "high-stakes ocean voyage that risked everything on one cargo",
    "everyday sound, symbol, or design with a crazy true story",
]


def gemini_cagir(prompt):
    modeller = ["gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.5-flash-lite"]
    for deneme in range(6):
        secilen_model = modeller[deneme % len(modeller)]
        try:
            res = client.models.generate_content(model=secilen_model, contents=prompt)
            if res and res.text:
                return res.text.strip()
        except Exception as e:
            print(f"Gemini deneme {deneme+1} ({secilen_model}) bekleniyor: {e}")
            time.sleep(10)
    raise RuntimeError("Gemini API yanıt vermedi.")


def gecmis_konulari_oku(dil_kodu):
    dosya = f"gecmis_konular_{dil_kodu}.txt"
    if not os.path.exists(dosya):
        return []
    with open(dosya, "r", encoding="utf-8") as f:
        return [s.strip() for s in f.readlines() if s.strip()]


def gecmis_konu_kaydet(dil_kodu, baslik):
    dosya = f"gecmis_konular_{dil_kodu}.txt"
    with open(dosya, "a", encoding="utf-8") as f:
        f.write(baslik.strip() + "\n")


def senaryo_ve_meta_uret(dil_kodu):
    ayar = DIL_AYARLARI.get(dil_kodu, DIL_AYARLARI["en"])
    tema = random.choice(TEMALAR)
    gecmis = gecmis_konulari_oku(dil_kodu)[-40:]
    yasakli_liste = "\n".join(f"- {g}" for g in gecmis) if gecmis else "None"

    prompt = f"""You are an elite documentary writer like Vox, Johnny Harris, and Acayiphane.
Write an immersive, cinematic 8-to-9 minute mini-documentary script in {ayar['ad']} based on this theme:
"{tema}"

Previously covered topics (DO NOT repeat any of these):
{yasakli_liste}

Structure & Storytelling Rules:
1. Divide the documentary into EXACTLY 5 chapters using this marker format:
   [BOLUM: Short Chapter Title in {ayar['ad']} | MOOD: tension]
   Allowed MOOD values: tension, wonder, action
   - Chapter 1: Cold open in the middle of a vivid historical moment using second-person immersion ("Imagine standing on...", "Picture yourself in...").
   - Chapter 2: The world before this existed and the obsessed protagonist's crazy idea.
   - Chapter 3: The first humiliating disaster, bankruptcy, or seemingly fatal setback.
   - Chapter 4: The clever secret breakthrough and the ultimate high-stakes test.
   - Chapter 5: The global impact and closing connection back to an object in the viewer's home right now, ending with a sharp question.
2. Total spoken length: 1,150 to 1,350 words across the 5 chapters (strictly enough for 8-9 minutes).
3. Natural Human Narration:
   - Short, rhythmic, spoken sentences.
   - Use "..." occasionally where a real narrator pauses for dramatic breath.
   - NO emojis, NO bullet points, NO stage directions inside the narration.

At the very end after Chapter 5, output EXACTLY these 5 metadata lines:
BASLIK: (Curiosity-driven 5-8 word YouTube title in {ayar['ad']})
KAPAK: (2 to 4 bold UPPERCASE words in {ayar['ad']} for the thumbnail, max 24 chars)
SAHNELER: (28 distinct 2-word English stock video search queries separated by | matching the chronological visuals, e.g., wooden ship | ocean storm | frozen lake | antique map | old factory)
ETIKETLER: (12 comma-separated SEO keywords in {ayar['ad']})
YORUM: (An engaging pinned comment question in {ayar['ad']} tied to the final scene)"""

    ham_metin = gemini_cagir(prompt)

    baslik = "The Hidden Story You Never Knew"
    kapak_metni = "IMPOSSIBLE GAMBLE"
    sahneler = [
        "sailing ship", "ocean storm", "frozen lake", "old library", "antique compass",
        "steam engine", "mountain mist", "candle light", "vintage clock", "harbor fog",
    ] * 3
    etiketler = ayar["etiketler"]
    yorum = "Which everyday object's history should we uncover next?"

    for satir in ham_metin.splitlines():
        if satir.startswith("BASLIK:"):
            baslik = satir.replace("BASLIK:", "").strip()[:95]
        elif satir.startswith("KAPAK:"):
            kapak_metni = satir.replace("KAPAK:", "").strip().upper()[:26]
        elif satir.startswith("SAHNELER:"):
            parcalar = [s.strip() for s in satir.replace("SAHNELER:", "").split("|") if s.strip()]
            if len(parcalar) >= 10:
                sahneler = parcalar[:30]
        elif satir.startswith("ETIKETLER:"):
            ham_et = satir.replace("ETIKETLER:", "").strip()
            etiketler = [e.strip() for e in ham_et.split(",") if e.strip()][:12]
        elif satir.startswith("YORUM:"):
            yorum = satir.replace("YORUM:", "").strip()

    govde = ham_metin.split("BASLIK:")[0].strip()
    bolum_deseni = re.compile(r"\[BOLUM:\s*(.*?)\s*\|\s*MOOD:\s*(tension|wonder|action)\s*\]", re.IGNORECASE)
    parcalar = bolum_deseni.split(govde)

    bolumler = []
    if len(parcalar) >= 4:
        for i in range(1, len(parcalar), 3):
            b_baslik = parcalar[i].strip()
            b_mood = parcalar[i + 1].strip().lower()
            b_metin = parcalar[i + 2].strip()
            if b_metin:
                bolumler.append({"baslik": b_baslik, "mood": b_mood, "metin": b_metin})
    else:
        temiz_govde = re.sub(r"\[.*?\]", "", govde).strip()
        bolumler = [{"baslik": baslik, "mood": "wonder", "metin": temiz_govde}]

    return bolumler, baslik, kapak_metni, sahneler, etiketler, yorum


def video_saglam_mi(dosya_yolu):
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", dosya_yolu
        ]).decode().strip()
        return float(out) >= 4.0
    except Exception:
        return False


def akilli_sahne_indir_ve_normalize_et(sahneler, hedef_sure):
    klip_suresi = 16.0
    gecis_suresi = 0.4
    net_klip_suresi = klip_suresi - gecis_suresi
    gereken_klip_sayisi = max(14, int(hedef_sure / net_klip_suresi) + 2)

    genis_sahneler = []
    while len(genis_sahneler) < gereken_klip_sayisi:
        genis_sahneler.extend(sahneler)
    genis_sahneler = genis_sahneler[:gereken_klip_sayisi]

    hazir_klipler = []
    kullanilan_id = set()

    for i, sorgu in enumerate(genis_sahneler):
        sayfa = random.randint(1, 2)
        url = f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q={requests.utils.quote(sorgu)}&orientation=horizontal&per_page=15&page={sayfa}"
        r = requests.get(url, timeout=30).json()
        videolar = r.get("hits", [])

        if not videolar:
            r = requests.get(
                f"https://pixabay.com/api/videos/?key={PIXABAY_KEY}&q=vintage+cinema+dark&orientation=horizontal&per_page=15",
                timeout=30,
            ).json()
            videolar = r.get("hits", [])

        random.shuffle(videolar)
        ham_ad = f"ham_{i}.mp4"
        norm_ad = f"norm_{i}.mp4"
        basarili = False

        for vid in videolar[:6]:
            if vid["id"] in kullanilan_id and len(videolar) > 3:
                continue
            video_bilgi = vid["videos"].get("large") or vid["videos"]["medium"]
            icerik = requests.get(video_bilgi["url"], timeout=60).content
            with open(ham_ad, "wb") as f:
                f.write(icerik)
            if video_saglam_mi(ham_ad):
                kullanilan_id.add(vid["id"])
                basarili = True
                break

        if not basarili:
            if hazir_klipler:
                subprocess.run(["cp", hazir_klipler[-1], norm_ad], check=True)
                hazir_klipler.append(norm_ad)
                continue
            raise RuntimeError(f"Sahne {i} indirilemedi.")

        # Sabit 30 FPS + Akici Zoom + Sinematik Vignette (Kose Karartma)
        zoom_yonu = "zoom+'0.0004'" if i % 2 == 0 else "if(eq(on,1),1.14,max(1.0,zoom-'0.0004'))"
        vf_norm = (
            f"scale=2112:1188:force_original_aspect_ratio=increase,"
            f"crop=2112:1188,"
            f"zoompan=z='{zoom_yonu}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(klip_suresi*30)}:s=1920x1080:fps=30,"
            f"eq=brightness=-0.06:contrast=1.09:saturation=1.08,"
            f"vignette=PI/4.5,"
            f"format=yuv420p"
        )

        subprocess.run([
            "ffmpeg", "-y", "-i", ham_ad,
            "-t", str(klip_suresi),
            "-vf", vf_norm,
            "-an", "-r", "30", "-g", "30", "-keyint_min", "30",
            "-video_track_timescale", "15360",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            norm_ad
        ], check=True)

        hazir_klipler.append(norm_ad)
        if os.path.exists(ham_ad):
            os.remove(ham_ad)

    grup_boyutu = 8
    ara_videolar = []
    for g_idx in range(0, len(hazir_klipler), grup_boyutu):
        grup = hazir_klipler[g_idx:g_idx + grup_boyutu]
        ara_ad = f"ara_{g_idx // grup_boyutu}.mp4"
        if len(grup) == 1:
            subprocess.run(["cp", grup[0], ara_ad], check=True)
        else:
            cmd = ["ffmpeg", "-y"]
            for k in grup:
                cmd.extend(["-i", k])
            filtre_parcalari = []
            onceki = "[0:v]"
            for idx in range(1, len(grup)):
                offset = round(idx * (klip_suresi - gecis_suresi), 2)
                cikis = f"[v{idx}]" if idx < len(grup) - 1 else "[vout]"
                filtre_parcalari.append(
                    f"{onceki}[{idx}:v]xfade=transition=fade:duration={gecis_suresi}:offset={offset}{cikis}"
                )
                onceki = cikis
            cmd.extend([
                "-filter_complex", ";".join(filtre_parcalari),
                "-map", "[vout]", "-r", "30", "-g", "30",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-pix_fmt", "yuv420p", ara_ad
            ])
            subprocess.run(cmd, check=True)
        ara_videolar.append(ara_ad)

    if len(ara_videolar) == 1:
        os.rename(ara_videolar[0], "arka_plan_1080p.mp4")
    else:
        cmd = ["ffmpeg", "-y"]
        sureler = []
        for a in ara_videolar:
            cmd.extend(["-i", a])
            s = float(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", a
            ]).decode().strip())
            sureler.append(s)

        filtre_parcalari = []
        onceki = "[0:v]"
        toplam_offset = 0.0
        for idx in range(1, len(ara_videolar)):
            toplam_offset = round(toplam_offset + sureler[idx - 1] - gecis_suresi, 2)
            cikis = f"[v{idx}]" if idx < len(ara_videolar) - 1 else "[vout]"
            filtre_parcalari.append(
                f"{onceki}[{idx}:v]xfade=transition=fade:duration={gecis_suresi}:offset={toplam_offset}{cikis}"
            )
            onceki = cikis

        cmd.extend([
            "-filter_complex", ";".join(filtre_parcalari),
            "-map", "[vout]", "-r", "30", "-g", "30",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", "arka_plan_1080p.mp4"
        ])
        subprocess.run(cmd, check=True)


def ass_zaman(saniye):
    saat = int(saniye // 3600)
    dakika = int((saniye % 3600) // 60)
    sn = int(saniye % 60)
    cs = int((saniye % 1) * 100)
    return f"{saat}:{dakika:02d}:{sn:02d}.{cs:02d}"


def yt_zaman_damgasi(saniye):
    dakika = int(saniye // 60)
    sn = int(saniye % 60)
    return f"{dakika:02d}:{sn:02d}"


def ass_temizle(metin):
    temiz = re.sub(r"[^\w\s'\-?!.,:;’]", "", metin)
    return temiz.replace("{", "").replace("}", "").replace("\\", "").strip()


async def dinamik_ses_ve_bolumler_uret(bolumler, dil_kodu):
    ayar = DIL_AYARLARI.get(dil_kodu, DIL_AYARLARI["en"])
    mood_ayarlari = {
        "tension": ("-4%", "-3Hz"),
        "wonder": ("-2%", "-2Hz"),
        "action": ("+1%", "+0Hz"),
    }

    ses_parcalari = []
    cumle_zamanlari = []
    bolum_kartlari = []
    youtube_chapters = []
    mevcut_zaman = 0.0

    for idx, b in enumerate(bolumler):
        hiz, pitch = mood_ayarlari.get(b["mood"], ("-2%", "-2Hz"))
        islenmis_metin = re.sub(r"\n+", " ... ", b["metin"]).strip()
        ham_parca = f"ses_bolum_{idx}.mp3"

        communicate = edge_tts.Communicate(
            islenmis_metin,
            ayar["ses"],
            rate=hiz,
            pitch=pitch,
        )

        aktif_kelimeler = []
        cumle_baslangic = None
        son_bitis = 0.0

        with open(ham_parca, "wb") as f:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    bas = mevcut_zaman + (chunk["offset"] / 10_000_000)
                    bit = bas + (chunk["duration"] / 10_000_000)
                    kelime = chunk["text"]
                    if cumle_baslangic is None:
                        cumle_baslangic = bas
                    aktif_kelimeler.append(kelime)
                    son_bitis = bit

                    if len(aktif_kelimeler) >= 7 or kelime.endswith((".", "!", "?", ":")):
                        cumle_zamanlari.append((cumle_baslangic, bit + 0.14, " ".join(aktif_kelimeler)))
                        aktif_kelimeler = []
                        cumle_baslangic = None

        if aktif_kelimeler and cumle_baslangic is not None:
            cumle_zamanlari.append((cumle_baslangic, son_bitis + 0.25, " ".join(aktif_kelimeler)))

        parca_sure = float(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", ham_parca
        ]).decode().strip())

        youtube_chapters.append(f"{yt_zaman_damgasi(mevcut_zaman)} {b['baslik']}")
        bolum_kartlari.append((mevcut_zaman + 0.3, mevcut_zaman + 4.8, f"0{idx+1}  |  {b['baslik'].upper()}"))

        ses_parcalari.append(ham_parca)
        mevcut_zaman += parca_sure

    with open("ses_liste.txt", "w") as f:
        for p in ses_parcalari:
            f.write(f"file '{p}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "ses_liste.txt",
        "-c:a", "libmp3lame", "-q:a", "2", "ham_ses.mp3"
    ], check=True)

    # Studyo Kondenser Mikrofon & De-Esser Zinciri
    subprocess.run([
        "ffmpeg", "-y", "-i", "ham_ses.mp3",
        "-af", (
            "highpass=f=75,"
            "equalizer=f=120:width_type=o:width=1.5:g=3.5,"
            "equalizer=f=3200:width_type=o:width=1.2:g=1.5,"
            "equalizer=f=6500:width_type=o:width=1.0:g=-2.8,"
            "acompressor=threshold=-19dB:ratio=2.8:attack=8:release=80,"
            "loudnorm=I=-15:TP=-1.5"
        ),
        "ses.mp3"
    ], check=True)

    toplam_sure = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", "ses.mp3"
    ]).decode().strip())

    ass_baslik = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: DocSub,DejaVu Sans,50,&H00F5F5F5,&H00F5F5F5,&H00000000,&HAA000000,-1,0,0,0,100,100,0.5,0,3,14,0,2,150,150,70,1
Style: ChapterCard,DejaVu Sans,36,&H0032DCFF,&H0032DCFF,&H00000000,&HCC000000,-1,0,0,0,100,100,2,0,3,16,0,7,80,80,65,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    olaylar = []
    for k_bas, k_bit, k_metin in bolum_kartlari:
        olaylar.append(
            f"Dialogue: 1,{ass_zaman(k_bas)},{ass_zaman(k_bit)},ChapterCard,,0,0,0,,{{\\fad(350,350)}}{ass_temizle(k_metin)}"
        )

    for idx, (bas, bit, satir) in enumerate(cumle_zamanlari):
        if idx + 1 < len(cumle_zamanlari) and bit > cumle_zamanlari[idx + 1][0]:
            bit = cumle_zamanlari[idx + 1][0] - 0.02
        temiz_satir = ass_temizle(satir)
        if temiz_satir:
            olaylar.append(f"Dialogue: 0,{ass_zaman(bas)},{ass_zaman(bit)},DocSub,,0,0,0,,{temiz_satir}")

    with open("altyazi.ass", "w", encoding="utf-8") as f:
        f.write(ass_baslik + "\n".join(olaylar) + "\n")

    return toplam_sure, "\n".join(youtube_chapters)


def belgesel_render_ve_pro_kapak(toplam_sure, kapak_metni):
    final_sure = toplam_sure + 1.2

    vf_filtre = "[0:v]ass=altyazi.ass,format=yuv420p[vout]"
    af_filtre = (
        "[2:a]lowpass=f=130,volume=0.20[amb];"
        "[1:a][amb]amix=inputs=2:duration=first:dropout_transition=3[aout]"
    )

    subprocess.run([
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", "arka_plan_1080p.mp4",
        "-i", "ses.mp3",
        "-f", "lavfi", "-i", "anoisesrc=color=brown:amplitude=0.012",
        "-t", str(final_sure),
        "-filter_complex", f"{vf_filtre};{af_filtre}",
        "-map", "[vout]", "-map", "[aout]",
        "-r", "30", "-g", "30",
        "-c:v", "libx264", "-preset", "fast", "-crf", "21",
        "-c:a", "aac", "-b:a", "192k",
        "belgesel_1080p.mp4"
    ], check=True)

    # Pro Yuksek Kontrastli Thumbnail Uretimi
    subprocess.run([
        "ffmpeg", "-y", "-ss", "8", "-i", "arka_plan_1080p.mp4",
        "-vframes", "1", "-q:v", "2", "ham_kapak.jpg"
    ], check=True)

    img = Image.open("ham_kapak.jpg").convert("RGB").resize((1280, 720))
    img = ImageEnhance.Contrast(img).enhance(1.42)
    img = ImageEnhance.Color(img).enhance(1.22)
    img = ImageEnhance.Brightness(img).enhance(0.62)
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 88)
    except Exception:
        font = ImageFont.load_default()

    kelimeler = kapak_metni.split()
    if len(kelimeler) >= 3:
        orta = len(kelimeler) // 2
        satirlar = [" ".join(kelimeler[:orta]), " ".join(kelimeler[orta:])]
    else:
        satirlar = [kapak_metni]

    toplam_yukseklik = len(satirlar) * 105
    baslangic_y = (720 - toplam_yukseklik) // 2

    for idx, satir in enumerate(satirlar):
        bbox = draw.textbbox((0, 0), satir, font=font)
        w = bbox[2] - bbox[0]
        x = (1280 - w) // 2
        y = baslangic_y + idx * 105
        renk = (255, 225, 45) if idx == 0 else (255, 255, 255)
        draw.text((x + 6, y + 6), satir, font=font, fill=(0, 0, 0))
        draw.text((x, y), satir, font=font, fill=renk)

    img.save("kapak.jpg", quality=94)


def youtube_yukle(dil_kodu, baslik, ozet_metin, chapters_metni, etiketler, yorum_metni):
    ayar = DIL_AYARLARI.get(dil_kodu, DIL_AYARLARI["en"])
    refresh_token = os.environ["YT_REFRESH_TOKEN"]
    creds = Credentials(
        None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )
    youtube = build("youtube", "v3", credentials=creds)

    tam_aciklama = (
        f"{ozet_metin}\n\n"
        f"{ayar['cta']}\n\n"
        f"CHAPTERS:\n{chapters_metni}\n\n"
        f"#documentary #history #story"
    )

    body = {
        "snippet": {
            "title": baslik,
            "description": tam_aciklama[:4900],
            "tags": etiketler,
            "categoryId": "27",
            "defaultLanguage": dil_kodu,
            "defaultAudioLanguage": dil_kodu,
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload("belgesel_1080p.mp4", chunksize=1024 * 1024 * 8, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response["id"]
    print(f"[{dil_kodu.upper()}] Pro Belgesel YouTube'a yüklendi! Video ID: {video_id}")

    try:
        youtube.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload("kapak.jpg", mimetype="image/jpeg"),
        ).execute()
        print("Pro Thumbnail başarıyla atandı.")
    except Exception as e:
        print(f"Kapak fotoğrafı atlandı: {e}")

    try:
        time.sleep(5)
        youtube.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {"snippet": {"textOriginal": yorum_metni}},
                }
            },
        ).execute()
        print("Sabitlenmeye hazır yorum atıldı.")
    except Exception as e:
        print(f"Yorum adımı atlandı: {e}")


def dailymotion_yukle(dil_kodu, baslik, ozet_metin, chapters_metni, etiketler):
    api_key = os.environ.get("DM_API_KEY")
    api_secret = os.environ.get("DM_API_SECRET")
    username = os.environ.get("DM_USERNAME")
    password = os.environ.get("DM_PASSWORD")

    if not all([api_key, api_secret, username, password]):
        return

    try:
        token_res = requests.post(
            "https://api.dailymotion.com/oauth/token",
            data={
                "grant_type": "password",
                "client_id": api_key,
                "client_secret": api_secret,
                "username": username,
                "password": password,
                "scope": "manage_videos",
            },
            timeout=30,
        ).json()
        access_token = token_res.get("access_token")
        if not access_token:
            return

        headers = {"Authorization": f"Bearer {access_token}"}
        upload_url = requests.get("https://api.dailymotion.com/file/upload", headers=headers, timeout=30).json().get("upload_url")

        with open("belgesel_1080p.mp4", "rb") as f:
            file_url = requests.post(upload_url, files={"file": f}, timeout=900).json().get("url")

        if file_url:
            pub_res = requests.post(
                "https://api.dailymotion.com/me/videos",
                headers=headers,
                data={
                    "url": file_url,
                    "title": baslik[:250],
                    "description": f"{ozet_metin}\n\n{chapters_metni}"[:2900],
                    "tags": ",".join(etiketler[:10]),
                    "channel": "school",
                    "language": dil_kodu,
                    "published": "true",
                    "is_created_for_kids": "false",
                },
                timeout=60,
            ).json()
            print(f"[{dil_kodu.upper()}] Dailymotion'a da yüklendi! ID: {pub_res.get('id')}")
    except Exception as e:
        print(f"Dailymotion adımı atlandı: {e}")


if __name__ == "__main__":
    if not MANUEL_TEST:
        bekleme = random.randint(60, 480)
        print(f"Spam koruması: {bekleme} saniye bekleniyor...")
        time.sleep(bekleme)

    bolumler, baslik, kapak_metni, sahneler, etiketler, yorum = senaryo_ve_meta_uret(DIL)
    ozet_metin = " ".join(bolumler[0]["metin"].split()[:45]) + "..."
    toplam_sure, chapters_metni = asyncio.run(dinamik_ses_ve_bolumler_uret(bolumler, DIL))
    akilli_sahne_indir_ve_normalize_et(sahneler, toplam_sure)
    belgesel_render_ve_pro_kapak(toplam_sure, kapak_metni)
    youtube_yukle(DIL, baslik, ozet_metin, chapters_metni, etiketler, yorum)
    dailymotion_yukle(DIL, baslik, ozet_metin, chapters_metni, etiketler)
    gecmis_konu_kaydet(DIL, baslik)
