#!/usr/bin/env python3
"""Repost semanal Instagram -> TikTok (Central de Músicos).

Baixa os Reels da conta pela API oficial do Instagram, edita no formato TikTok
com ffmpeg e manda os vídeos prontos (com a legenda) para o Telegram.
A postagem no TikTok é manual, pelo celular, e serve de conferência um a um.
"""
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import textwrap

import requests

ROOT = pathlib.Path(__file__).resolve().parent
STATE_FILE = ROOT / "state.json"
TOKEN_FILE = ROOT / "ig_token.enc"
IG = "https://graph.instagram.com"
BATCH = int(os.environ.get("BATCH_SIZE") or 3)
BOT = os.environ.get("TELEGRAM_BOT_TOKEN", "")

HASHTAGS = "#casamento #musicaaovivo #cerimoniadecasamento #casamentosp #bandaparacasamento"
REFORCO = "Tudo ao vivo"
CTA = "Quer música ao vivo\nno seu casamento?\nCentral de Músicos\nLink na bio"
GANCHO_PADRAO = "Música ao vivo que emociona"
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿←-⇿⬀-⯿️‍]")


# ---------- Instagram ----------
def _openssl(extra, data):
    cmd = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-a", "-A", *extra, "-pass", "env:TOKEN_KEY"]
    return subprocess.run(cmd, input=data, capture_output=True, check=True).stdout


def _token_ok(tok):
    r = requests.get(f"{IG}/me", params={"fields": "id,username", "access_token": tok}, timeout=30)
    return r.ok


def get_token():
    candidates = []
    if TOKEN_FILE.exists() and os.environ.get("TOKEN_KEY"):
        try:
            candidates.append(_openssl(["-d"], TOKEN_FILE.read_bytes()).decode().strip())
        except subprocess.CalledProcessError:
            pass
    if os.environ.get("IG_TOKEN"):
        candidates.append(os.environ["IG_TOKEN"].strip())
    for tok in candidates:
        if _token_ok(tok):
            return refresh(tok)
    sys.exit("Token do Instagram inválido ou vencido: gere um novo e atualize o secret IG_TOKEN.")


def refresh(tok):
    """Renova o token (vale 60 dias) e guarda a versão nova criptografada no repositório."""
    r = requests.get(f"{IG}/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": tok}, timeout=30)
    new = r.json().get("access_token") if r.ok else None
    if not new:
        print("Aviso: token não renovado agora:", r.text[:200])
        return tok
    if os.environ.get("TOKEN_KEY"):
        TOKEN_FILE.write_bytes(_openssl([], new.encode()))
    return new


def list_videos(tok):
    """Vídeos da conta, do mais novo para o mais antigo."""
    url = f"{IG}/me/media"
    params = {"fields": "id,caption,media_type,media_url,permalink,timestamp", "limit": 50, "access_token": tok}
    out = []
    while url:
        r = requests.get(url, params=params, timeout=60)
        r.raise_for_status()
        j = r.json()
        out += [m for m in j.get("data", []) if m.get("media_type") == "VIDEO"]
        url, params = j.get("paging", {}).get("next"), None
    return out


def shortcode(m):
    hit = re.search(r"/(?:reel|reels|p|tv)/([^/?#]+)", m.get("permalink", ""))
    return hit.group(1) if hit else m["id"]


# ---------- Textos ----------
def first_sentence(caption):
    c = re.sub(r"[#@]\S+", "", caption or "").strip()
    return re.split(r"(?<=[.!?])\s|\n", c)[0].strip() if c else ""


def make_hook(caption):
    s = re.sub(r"\s{2,}", " ", EMOJI.sub("", first_sentence(caption))).strip(" .!-–—")
    if len(s) > 60:
        s = s[:60].rsplit(" ", 1)[0] + "…"
    return s or GANCHO_PADRAO


def tiktok_caption(caption):
    s = first_sentence(caption) or "Música ao vivo que emociona 💙"
    if len(s) > 150:
        s = s[:150].rsplit(" ", 1)[0] + "…"
    return f"{s} Música ao vivo pela Central de Músicos. {HASHTAGS}"


# ---------- Edição ----------
def find_font():
    bundled = ROOT / "fonts" / "Montserrat-ExtraBold.ttf"
    if bundled.exists():
        return str(bundled)
    for pattern in ("Montserrat:style=ExtraBold", "Montserrat:bold", "DejaVu Sans:bold"):
        f = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True).stdout
        if f and (pattern.startswith("DejaVu") or "ontserrat" in f):
            return f
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _probe(path, entries, stream=None):
    cmd = ["ffprobe", "-v", "error", "-show_entries", entries, "-of", "csv=p=0", str(path)]
    if stream:
        cmd[3:3] = ["-select_streams", stream]
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()


def _esc(p):
    return re.sub(r"([\\:'\[\],;])", r"\\\1", str(p))


def edit(src, dst, hook, workdir):
    dur = float(_probe(src, "format=duration"))
    ss, T = (dur - 25, 24.5) if dur > 30 else (0, max(1.0, dur - 0.3))
    files = {}
    for name, text in (("hook", textwrap.fill(hook, 22)), ("ref", REFORCO), ("cta", CTA)):
        files[name] = pathlib.Path(workdir) / f"{name}.txt"
        files[name].write_text(text, encoding="utf-8")
    font = _esc(find_font())

    def fade(a):
        return f"alpha='if(lt(t,{a}+0.3),(t-{a})/0.3,1)'"

    base = f"fontfile={font}:fontcolor=white:text_align=C:x=(w-text_w)/2"
    vf = ["scale=1080:1920:force_original_aspect_ratio=increase", "crop=1080:1920", "setsar=1", "fps=30",
          f"drawtext={base}:textfile={_esc(files['hook'])}:fontsize=64:borderw=6:bordercolor=black:"
          f"line_spacing=14:y=h*0.10:enable='between(t,0,4)':{fade(0)}"]
    if T > 13:
        vf.append(f"drawtext={base}:textfile={_esc(files['ref'])}:fontsize=56:borderw=5:bordercolor=black:"
                  f"y=h*0.12:enable='between(t,8,12)':{fade(8)}")
    if T >= 10:
        a = round(T - 5, 2)
        vf.append(f"drawtext={base}:textfile={_esc(files['cta'])}:fontsize=54:line_spacing=12:box=1:"
                  f"boxcolor=0x0A285A@0.78:boxborderw=30:y=h*0.10:enable='between(t,{a},{T})':{fade(a)}")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ss:.2f}", "-i", str(src), "-t", f"{T:.2f}",
           "-vf", ",".join(vf), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p"]
    if _probe(src, "stream=index", "a"):
        cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
    else:
        cmd += ["-an"]
    subprocess.run(cmd + ["-movflags", "+faststart", str(dst)], check=True)
    return ss, T


# ---------- Telegram ----------
def tg(method, **kw):
    r = requests.post(f"https://api.telegram.org/bot{BOT}/{method}", timeout=300, **kw)
    if not r.ok:
        raise RuntimeError(f"Telegram {method}: {r.text[:300]}")
    return r.json()


def chat_id(state):
    cid = os.environ.get("TELEGRAM_CHAT_ID") or state.get("telegram_chat_id")
    if cid:
        return cid
    for u in reversed(tg("getUpdates")["result"]):
        chat = (u.get("message") or {}).get("chat", {})
        if chat.get("type") == "private":
            state["telegram_chat_id"] = chat["id"]
            return chat["id"]
    sys.exit("Mande qualquer mensagem para o bot no Telegram e rode de novo.")


def say(cid, text):
    tg("sendMessage", data={"chat_id": cid, "text": text, "disable_web_page_preview": "true"})


# ---------- Principal ----------
def save(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {"done": {}}
    state.setdefault("done", {})
    tok = get_token()
    cid = chat_id(state)
    save(state)
    pending = [v for v in list_videos(tok) if shortcode(v) not in state["done"]]
    if not pending:
        say(cid, "✅ Repost Instagram → TikTok: todos os Reels já foram enviados. Nada novo esta semana.")
        return
    batch = pending[:BATCH]
    say(cid, f"🎬 Lote da semana: {len(batch)} vídeo(s) para o TikTok da Central. "
             f"Depois deste lote, faltam {len(pending) - len(batch)} Reels.\n\n"
             "Para postar: segure o vídeo → Salvar → TikTok → + → Carregar → cole a legenda. "
             "Público para todos, comentários liberados.")
    today = datetime.date.today().isoformat()
    for i, v in enumerate(batch, 1):
        sc = shortcode(v)
        try:
            if not v.get("media_url"):
                raise RuntimeError("o Instagram não liberou o arquivo deste vídeo")
            with tempfile.TemporaryDirectory() as d:
                src, dst = pathlib.Path(d) / "src.mp4", pathlib.Path(d) / "tiktok.mp4"
                with requests.get(v["media_url"], stream=True, timeout=300) as r:
                    r.raise_for_status()
                    with open(src, "wb") as fh:
                        for chunk in r.iter_content(1 << 20):
                            fh.write(chunk)
                hook = make_hook(v.get("caption"))
                ss, T = edit(src, dst, hook, d)
                cap = tiktok_caption(v.get("caption"))
                with open(dst, "rb") as fh:
                    tg("sendVideo", files={"video": fh}, data={
                        "chat_id": cid, "supports_streaming": "true", "width": 1080, "height": 1920,
                        "caption": f"{i}/{len(batch)} · Legenda para o TikTok:\n\n{cap}\n\nOriginal: {v['permalink']}"[:1024]})
            state["done"][sc] = {"ig_date": v.get("timestamp", "")[:10], "sent": today,
                                 "trecho": f"{ss:.1f}s +{T:.1f}s", "gancho": hook}
            save(state)
        except Exception as e:  # um vídeo com problema não trava o lote
            print(f"Falha em {sc}: {e}", file=sys.stderr)
            say(cid, f"⚠️ Não consegui preparar o Reel {v.get('permalink', sc)}: {e}")
    save(state)


if __name__ == "__main__":
    main()
