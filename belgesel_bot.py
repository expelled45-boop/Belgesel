import os
import re
import json
import time
import random
import asyncio
import subprocess
import requests
import edge_tts
from gtts import gTTS
from PIL import Image, ImageDraw, ImageFont
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# ==========================================
# 1. YAPILANDIRMA VE DİL AYARLARI
# ==========================================
def temiz_deger(val):
    if not val:
        return ""
    s = str(val).strip()
    m = re.search(r'\((https?://[^)]+)\)', s)
    if m:
        s = m.group(1)
    return s.strip("[]() \"'")

GEMINI_API_KEY = temiz_deger(os.environ.get("GEMINI_API_KEY"))
PIXABAY_API_KEY = temiz_deger(os.environ.get("PIXABAY_API_KEY"))
YT_CLIENT_ID = temiz_deger(os.environ.get("YT_CLIENT_ID"))
YT_CLIENT_SECRET = temiz_deger(os.environ.get("YT_CLIENT_SECRET"))
YT_REFRESH_TOKEN = temiz_deger(os.environ.get("YT_REFRESH_TOKEN"))
HEDEF_DIL = (os.environ.get("HEDEF_DIL") or "en").lower().strip()

DIL_AYARLARI = {
    "en": {
        "ad": "English",
        "ses": "en-US-AndrewMultilingualNeural",
        "gtts": "en",
        "kategori_id": "27",
        "etiketler": ["documentary", "history", "mystery", "science", "unseen story", "mini documentary"],
        "bolum_etiketi": "Chapters",
    },
    "de": {
        "ad": "German",
        "ses": "de-DE-KillianNeural",
        "gtts": "de",
        "kategori_id": "27",
        "etiketler": ["dokumentation", "geschichte", "wissenschaft", "rätsel", "unseen story", "doku"],
        "bolum_etiketi": "Kapitel",
    },
    "es": {
        "ad": "Spanish",
        "ses": "es-ES-AlvaroNeural",
        "gtts": "es",
        "kategori_id": "27",
        "etiketler": ["documental", "historia", "ciencia", "misterio", "unseen story", "minidocumental"],
        "bolum_etiketi": "Capítulos",
    },
    "pt": {
        "ad": "Portuguese",
        "ses": "pt-BR-AntonioNeural",
        "gtts": "pt",
        "kategori_id": "27",
        "etiketler": ["documentario", "historia", "ciencia", "misterio", "unseen story", "minidocumentario"],
        "bolum_etiketi": "Capítulos",
    },
    "tr": {
        "ad": "Turkish",
        "ses": "tr-TR-AhmetNeural",
        "gtts": "tr",
        "kategori_id": "27",
        "etiketler": ["belgesel", "tarih", "bilim", "gizem", "unseen story", "mini belgesel"],
        "bolum_etiketi": "Bölümler",
    },
}

AYAR = DIL_AYARLARI.get(HEDEF_DIL, DIL_AYARLARI["en"])
HAFIZA_DOSYASI = f"gecmis_konular_{HEDEF_DIL}.txt"
CALISMA_KLASORU = f"temp_{HEDEF_DIL}"
os.makedirs(CALISMA_KLASORU, exist_ok=True)


# ==========================================
# 2. YARDIMCI FONKSİYONLAR
# ==========================================
def gecmis_konulari_oku():
    if not os.path.exists(HAFIZA_DOSYASI):
        return []
    with open(HAFIZA_DOSYASI, "r", encoding="utf-8") as f:
        return [satir.strip() for satir in f if satir.strip()]


def konuyu_hafizaya_ekle(baslik):
    with open(HAFIZA_DOSYASI, "a", encoding="utf-8") as f:
        f.write(baslik.strip() + "\n")


def sure_al(dosya_yolu):
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", dosya_yolu
    ]
    sonuc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        return float(sonuc.stdout.strip())
    except Exception:
        return 10.0


def saniye_to_timestamp(saniye):
    toplam = int(saniye)
    dk = toplam // 60
    sn = toplam % 60
    return f"{dk:02d}:{sn:02d}"


def json_temizle_ve_yukle(ham_metin):
    metin = ham_metin.strip()
    if metin.startswith("```"):
        satirlar = metin.splitlines()
        if satirlar[0].startswith("```"):
            satirlar = satirlar[1:]
        if satirlar and satirlar[-1].startswith("```"):
            satirlar = satirlar[:-1]
        metin = "\n".join(satirlar).strip()
    ilk = metin.find("{")
    son = metin.rfind("}")
    if ilk != -1 and son != -1:
        metin = metin[ilk:son + 1]
    return json.loads(metin)


# ==========================================
# 3. GEMINI İLE BELGESEL SENARYOSU ÜRETİMİ
# ==========================================
def aktif_gemini_modellerini_bul(client):
    oncelikli = [
        "gemini-3.5-flash-lite",
        "gemini-3-flash-preview",
        "gemini-3.1-pro-preview",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.5-pro",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
        "gemini-1.5-flash",
        "gemini-1.5-pro",
    ]
    bulunanlar = []
    try:
        for m in client.models.list():
            ad = getattr(m, "name", "") or ""
            ad_temiz = ad.replace("models/", "").strip()
            if not ad_temiz:
                continue
            if "gemini" in ad_temiz.lower() and not any(
                x in ad_temiz.lower() for x in ["embedding", "imagen", "veo", "aqa", "tts", "audio", "robotics"]
            ):
                if ad_temiz not in bulunanlar:
                    bulunanlar.append(ad_temiz)
    except Exception as e:
        print(f"[Uyarı] Model listesi çekilemedi: {e}")

    sirali_liste = []
    for p in oncelikli:
        if p in bulunanlar or not bulunanlar:
            sirali_liste.append(p)
    for b in bulunanlar:
        if b not in sirali_liste:
            sirali_liste.append(b)
    return sirali_liste


def senaryo_uret():
    client = genai.Client(api_key=GEMINI_API_KEY)
    gecmis = gecmis_konulari_oku()
    gecmis_metni = ", ".join(gecmis[-40:]) if gecmis else "None"

    kategoriler = [
        "Forgotten historical turning points and lost empires",
        "Deep ocean mysteries and unexplained natural phenomena",
        "Hidden psychology, mind experiments, and human survival",
        "Space anomalies, cosmic mysteries, and future science",
        "Secret engineering marvels, abandoned megastructures, and ancient technology",
    ]
    secilen_tema = random.choice(kategoriler)

    prompt = f"""
You are an award-winning documentary scriptwriter for the YouTube channel "UnseenStory {HEDEF_DIL.upper()}".
Write a captivating, deeply researched, 8-to-10 minute mini-documentary script in {AYAR['ad']}.

Theme focus: {secilen_tema}
Previously covered topics (DO NOT REPEAT THESE): {gecmis_metni}

Requirements:
1. Create 14 distinct scenes so the total spoken duration is around 8 to 10 minutes (roughly 1100-1400 words total).
2. Each scene must have:
   - "chapter": Short cinematic chapter title in {AYAR['ad']} (3-5 words).
   - "mood": One of ["dramatic", "mysterious", "energetic", "calm"].
   - "narration": Engaging, natural documentary voiceover in {AYAR['ad']} (80-110 words per scene). Do not use markdown, brackets, or stage directions inside narration.
   - "search_query": 2-3 simple English keywords for stock video search on Pixabay (e.g., "ancient ruins fog", "deep ocean dark", "galaxy stars space").
3. Also provide a high-CTR YouTube "title" (max 70 chars) and an SEO-rich "description" in {AYAR['ad']}.

Return ONLY valid JSON with this exact schema:
{{
  "title": "...",
  "description": "...",
  "scenes": [
    {{
      "chapter": "...",
      "mood": "dramatic",
      "narration": "...",
      "search_query": "..."
    }}
  ]
}}
"""

    modeller = aktif_gemini_modellerini_bul(client)

    for model_adi in modeller:
        for json_modu in (True, False):
            try:
                print(f"[{HEDEF_DIL.upper()}] Senaryo üretiliyor ({model_adi}, json={json_modu})...")
                if json_modu:
                    response = client.models.generate_content(
                        model=model_adi,
                        contents=prompt,
                        config={"response_mime_type": "application/json"},
                    )
                else:
                    response = client.models.generate_content(
                        model=model_adi,
                        contents=prompt,
                    )

                veri = json_temizle_ve_yukle(response.text)
                if "scenes" in veri and len(veri["scenes"]) >= 6:
                    print(f"[{HEDEF_DIL.upper()}] Başarılı model: {model_adi}")
                    return veri
            except Exception as e:
                print(f"[Uyarı] {model_adi} (json={json_modu}) geçildi: {e}")
                time.sleep(2)

    raise RuntimeError("Hesaptaki hiçbir Gemini modeli senaryo üretemedi.")


# ==========================================
# 4. ZIRHLI SESLENDİRME MOTORU (EDGE-TTS + GTTS YEDEK)
# ==========================================
async def _edge_tts_dene(metin, cikti_yolu, ses_adi, hiz, perde):
    for deneme in range(1, 5):
        try:
            communicate = edge_tts.Communicate(metin, ses_adi, rate=hiz, pitch=perde)
            await communicate.save(cikti_yolu)
            if os.path.exists(cikti_yolu) and os.path.getsize(cikti_yolu) > 1000:
                return True
        except Exception as e:
            print(f"[Uyarı] Edge-TTS deneme {deneme}/4 başarısız: {e}")
            await asyncio.sleep(deneme * 3)
    return False


def ses_uret_ve_isle(metin, ham_yol, islenmis_yol, mood="calm"):
    ruh_hali = {
        "dramatic": ("-4%", "-3Hz"),
        "mysterious": ("-6%", "-4Hz"),
        "energetic": ("+3%", "+1Hz"),
        "calm": ("+0%", "-1Hz"),
    }
    hiz, perde = ruh_hali.get(mood, ("+0%", "-1Hz"))

    basarili = asyncio.run(_edge_tts_dene(metin, ham_yol, AYAR["ses"], hiz, perde))

    if not basarili:
        print(f"[Yedek Motor] {HEDEF_DIL} için gTTS yedeğine geçiliyor...")
        tts = gTTS(text=metin, lang=AYAR["gtts"], slow=False)
        tts.save(ham_yol)

    cmd = [
        "ffmpeg", "-y", "-i", ham_yol,
        "-af", "equalizer=f=140:t=q:w=1.2:g=3,equalizer=f=6500:t=q:w=2.0:g=-3,loudnorm=I=-16:TP=-1.5:LRA=11",
        "-ar", "44100", "-ac", "2", islenmis_yol
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return sure_al(islenmis_yol)


# ==========================================
# 5. PIXABAY VİDEO İNDİRME + YEDEK ARKA PLAN
# ==========================================
def yedek_arka_plan_uret(hedef_yol, sure=12.0):
    renkler = ["0x0d1b2a", "0x1b263b", "0x14213d", "0x1f1d2b", "0x0f2027"]
    secilen_renk = random.choice(renkler)
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c={secilen_renk}:s=1920x1080:r=30:d={sure:.2f}",
        "-vf", "noise=alls=8:allf=t+u,vignette=PI/4",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        hedef_yol
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def stok_video_indir(sorgu, hedef_yol, kullanilan_idler, sure=12.0):
    pixabay_endpoint = "".join(["https", "://", "pixabay.com", "/api/videos/"])
    yedek_sorgular = [sorgu, "nature landscape dark", "space stars nebula", "ocean waves"]

    if PIXABAY_API_KEY:
        for q in yedek_sorgular:
            try:
                parametreler = {
                    "key": PIXABAY_API_KEY,
                    "q": q,
                    "per_page": 15,
                    "orientation": "horizontal",
                }
                r = requests.get(pixabay_endpoint, params=parametreler, timeout=20).json()
                hits = r.get("hits", [])
                random.shuffle(hits)
                for hit in hits:
                    vid_id = hit.get("id")
                    if vid_id in kullanilan_idler:
                        continue
                    videos = hit.get("videos", {})
                    secim = videos.get("medium") or videos.get("large") or videos.get("small")
                    if secim and secim.get("url"):
                        vid_url = temiz_deger(secim["url"])
                        v_data = requests.get(vid_url, timeout=60).content
                        with open(hedef_yol, "wb") as f:
                            f.write(v_data)
                        if os.path.getsize(hedef_yol) > 50000:
                            kullanilan_idler.add(vid_id)
                            return True
            except Exception as e:
                print(f"[Uyarı] Pixabay arama hatası ({q}): {e}")

    print("[Bilgi] Sinematik koyu arka plan üretiliyor...")
    yedek_arka_plan_uret(hedef_yol, sure)
    return True


def baslik_overlay_olustur(metin, png_yolu):
    genislik, yukseklik = 1920, 1080
    img = Image.new("RGBA", (genislik, yukseklik), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 46)
    except Exception:
        font = ImageFont.load_default()

    kutu_y1, kutu_y2 = 910, 995
    draw.rectangle([(60, kutu_y1), (1100, kutu_y2)], fill=(10, 12, 18, 175))
    draw.rectangle([(60, kutu_y1), (72, kutu_y2)], fill=(220, 50, 47, 255))
    draw.text((95, 926), metin.upper(), font=font, fill=(245, 245, 245, 255))
    img.save(png_yolu)


# ==========================================
# 6. SAHNE İŞLEME (SABİT 30 FPS + XFADE MONTAJ)
# ==========================================
def sahne_videosu_hazirla(ham_video, ses_dosyasi, overlay_png, cikti_video, hedef_sure):
    vf = (
        "scale=1920:1080:force_original_aspect_ratio=increase,"
        "crop=1920:1080,fps=30,format=yuv420p,vignette=PI/5"
    )
    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", ham_video,
        "-i", overlay_png,
        "-i", ses_dosyasi,
        "-filter_complex",
        f"[0:v]{vf}[bg];[bg][1:v]overlay=0:0:enable='between(t,0.5,5.5)'[v]",
        "-map", "[v]", "-map", "2:a",
        "-t", f"{hedef_sure:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        cikti_video
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def sahneleri_birlestir(sahne_dosyalari, sureler, final_video):
    if len(sahne_dosyalari) == 1:
        os.replace(sahne_dosyalari[0], final_video)
        return

    gecis_suresi = 0.6
    inputs = []
    for d in sahne_dosyalari:
        inputs.extend(["-i", d])

    filter_parts = []
    onceki_v = "[0:v]"
    onceki_a = "[0:a]"
    toplam_offset = 0.0

    for i in range(1, len(sahne_dosyalari)):
        toplam_offset += sureler[i - 1] - gecis_suresi
        yeni_v = f"[v{i}]" if i < len(sahne_dosyalari) - 1 else "[vout]"
        yeni_a = f"[a{i}]" if i < len(sahne_dosyalari) - 1 else "[aout]"
        filter_parts.append(
            f"{onceki_v}[{i}:v]xfade=transition=fade:duration={gecis_suresi}:offset={toplam_offset:.2f}{yeni_v}"
        )
        filter_parts.append(
            f"{onceki_a}[{i}:a]acrossfade=d={gecis_suresi}{yeni_a}"
        )
        onceki_v = yeni_v
        onceki_a = yeni_a

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-c:a", "aac", "-b:a", "192k",
        final_video
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


# ==========================================
# 7. YOUTUBE YÜKLEME
# ==========================================
def youtube_yukle(video_yolu, baslik, aciklama):
    google_token_uri = "".join(["https", "://", "oauth2.googleapis.com", "/token"])
    creds = Credentials(
        token=None,
        refresh_token=YT_REFRESH_TOKEN,
        token_uri=google_token_uri,
        client_id=YT_CLIENT_ID,
        client_secret=YT_CLIENT_SECRET,
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": baslik[:95],
            "description": aciklama[:4900],
            "tags": AYAR["etiketler"],
            "categoryId": AYAR["kategori_id"],
            "defaultLanguage": HEDEF_DIL,
            "defaultAudioLanguage": HEDEF_DIL,
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_yolu, chunksize=1024 * 1024 * 4, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"[{HEDEF_DIL.upper()}] Yükleniyor: %{int(status.progress() * 100)}")

    print(f"[{HEDEF_DIL.upper()}] Yayınlandı! Video ID: {response.get('id')}")


# ==========================================
# 8. ANA AKIŞ
# ==========================================
def main():
    print(f"=== UnseenStory {HEDEF_DIL.upper()} Belgesel Üretimi Başlıyor ===")
    senaryo = senaryo_uret()
    baslik = senaryo["title"]
    print(f"Konu: {baslik}")

    sahne_dosyalari = []
    sahne_sureleri = []
    bolum_listesi = []
    kullanilan_idler = set()
    gecen_zaman = 0.0

    for idx, sahne in enumerate(senaryo["scenes"]):
        print(f"[{HEDEF_DIL.upper()}] Sahne {idx + 1}/{len(senaryo['scenes'])} hazırlanıyor...")
        ham_ses = os.path.join(CALISMA_KLASORU, f"raw_{idx}.mp3")
        temiz_ses = os.path.join(CALISMA_KLASORU, f"clean_{idx}.wav")
        ham_vid = os.path.join(CALISMA_KLASORU, f"stock_{idx}.mp4")
        ov_png = os.path.join(CALISMA_KLASORU, f"ov_{idx}.png")
        hazir_sahne = os.path.join(CALISMA_KLASORU, f"scene_{idx}.mp4")

        sure = ses_uret_ve_isle(
            sahne["narration"], ham_ses, temiz_ses, sahne.get("mood", "calm")
        )
        stok_video_indir(sahne["search_query"], ham_vid, kullanilan_idler, sure + 1.0)

        bolum_adi = sahne.get("chapter", f"Part {idx + 1}")
        bolum_listesi.append(f"{saniye_to_timestamp(gecen_zaman)} - {bolum_adi}")
        gecen_zaman += max(0.0, sure - 0.6)

        baslik_overlay_olustur(bolum_adi, ov_png)
        sahne_videosu_hazirla(ham_vid, temiz_ses, ov_png, hazir_sahne, sure)

        sahne_dosyalari.append(hazir_sahne)
        sahne_sureleri.append(sure)

    final_video = os.path.join(CALISMA_KLASORU, f"final_{HEDEF_DIL}.mp4")
    print(f"[{HEDEF_DIL.upper()}] Sahneler pürüzsüz xfade geçişleriyle birleştiriliyor...")
    sahneleri_birlestir(sahne_dosyalari, sahne_sureleri, final_video)

    tam_aciklama = (
        f"{senaryo['description']}\n\n"
        f"{AYAR['bolum_etiketi']}:\n" + "\n".join(bolum_listesi)
    )

    youtube_yukle(final_video, baslik, tam_aciklama)
    konuyu_hafizaya_ekle(baslik)
    print(f"=== UnseenStory {HEDEF_DIL.upper()} Başarıyla Tamamlandı! ===")


if __name__ == "__main__":
    main()
